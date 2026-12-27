"""Gráficos de Plotly del dashboard."""

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from f1_dashboard.fastest import deleted_laps
from f1_dashboard.stewards import describe
from f1_dashboard.stints import pit_stops
from f1_dashboard.weather import rain_periods

INK = "#e8e8ea"
MUTED = "#a0a0a8"
GRID = "#2c2c34"
SURFACE = "#17171c"
VISIBLE_DRIVERS = 10
VISIBLE_TIMES = 3
PIT_COLOUR = "#7aa7f0"
FASTEST = "#c04cff"  # el morado de la vuelta rápida en F1
MAX_LAP_TIME = 600  # segundos
# Márgenes laterales comunes, para que las vueltas de ambos gráficos queden alineadas
MARGIN = {"l": 60, "r": 90, "autoexpand": False}

# Colores de Pirelli; la inicial en la barra evita depender solo del color
COMPOUNDS = {
    "SOFT": ("Blando", "S", "#e8413c"),
    "MEDIUM": ("Medio", "M", "#f2c230"),
    "HARD": ("Duro", "H", "#e8e8ea"),
    "INTERMEDIATE": ("Intermedio", "I", "#3fae49"),
    "WET": ("Lluvia", "W", "#3f86e0"),
    "UNKNOWN": ("Desconocido", "?", "#8a8a92"),
}


# Etiqueta y color de cada fase neutralizada
PHASES = {"SC": ("SC", "#f2b824"), "VSC": ("VSC", "#5aa9e6"), "RED": ("ROJA", "#ef5a5f")}
AXIS = {"gridcolor": GRID, "zeroline": False, "tickfont": {"color": MUTED}}


def format_time(seconds: float) -> str:
    """87.345 -> 1:27.345"""
    minutes, milliseconds = divmod(round(seconds * 1000), 60_000)
    return f"{minutes}:{milliseconds / 1000:06.3f}"


def _as_date(seconds: float | None) -> str | None:
    """Tiempo como fecha: así Plotly rotula el eje en minutos y segundos con cualquier zoom."""
    return None if seconds is None else f"1970-01-01 00:{format_time(seconds).zfill(9)}"


def _fill_laps(driver: dict, values: list) -> list:
    """Valores de todas las vueltas; None corta la línea donde faltan datos."""
    by_lap = dict(zip(driver["laps"], values))
    return [by_lap.get(lap) for lap in range(driver["laps"][0], driver["laps"][-1] + 1)]


def _lap_range(race: dict) -> list:
    return [0, max(driver["laps"][-1] for driver in race["drivers"]) + 0.5]


def _base_layout(**margin) -> dict:
    return {
        "template": "none",
        "paper_bgcolor": SURFACE,
        "plot_bgcolor": SURFACE,
        "font": {"family": "system-ui, sans-serif", "color": INK},
        "margin": {**MARGIN, **margin},
        "hoverlabel": {"bgcolor": SURFACE, "bordercolor": GRID, "font": {"color": INK}},
    }


def _driver_lines(race: dict, y: str, customdata: str, hovertemplate: str, visible: int) -> go.Figure:
    """Una línea por piloto a lo largo de las vueltas.

    Los compañeros de equipo comparten color: el segundo va en discontinua.
    Al inicio se ven los `visible` primeros; el resto se activa en la leyenda.
    """
    figure = go.Figure()
    teams = set()
    for index, driver in enumerate(race["drivers"]):
        figure.add_scatter(
            x=list(range(driver["laps"][0], driver["laps"][-1] + 1)),
            y=_fill_laps(driver, driver[y]),
            customdata=_fill_laps(driver, driver[customdata]),
            name=driver["code"],
            mode="lines",
            line={
                "color": f"#{driver['colour']}",
                "width": 2,
                "dash": "dash" if driver["team"] in teams else "solid",
            },
            visible=True if index < visible else "legendonly",
            hovertemplate=hovertemplate,
        )
        teams.add(driver["team"])
    figure.update_layout(
        **_base_layout(t=64, b=50),
        hovermode="x unified",
        xaxis={
            **AXIS,
            "title": "Vuelta",
            "range": _lap_range(race),
            "hoverformat": "d",
            "unifiedhovertitle": {"text": "Vuelta %{x}"},
        },
    )
    _add_phases(figure, race)
    return figure


def _add_phases(figure: go.Figure, race: dict) -> None:
    """Franjas verticales con etiqueta para SC, VSC y bandera roja."""
    # Las etiquetas muy juntas se reparten en varias alturas para que no se tapen
    min_distance = _lap_range(race)[1] * 0.12
    last_in_row = [float("-inf")] * 3
    for phase in race["phases"]:
        label, colour = PHASES[phase["kind"]]
        figure.add_vrect(
            x0=phase["start"], x1=phase["end"], fillcolor=colour, opacity=0.22, line_width=0, layer="below"
        )
        centre = (phase["start"] + phase["end"]) / 2
        row = next(
            (i for i, last in enumerate(last_in_row) if centre - last >= min_distance),
            last_in_row.index(min(last_in_row)),
        )
        last_in_row[row] = centre
        figure.add_annotation(
            x=centre,
            y=1,
            yref="paper",
            yanchor="bottom",
            yshift=2 + 20 * row,
            showarrow=False,
            text=f"<b>{label}</b>",
            font={"size": 11, "color": SURFACE},
            bgcolor=colour,
            borderpad=2,
        )


def gaps_figure(race: dict) -> go.Figure:
    """Diferencia con el líder por vuelta."""
    figure = _driver_lines(
        race, "gaps", "positions", "<b>+%{y:.1f} s</b> · P%{customdata}", VISIBLE_DRIVERS
    )
    # Una parada larga o una bandera roja no debe aplastar el resto del gráfico
    gaps = sorted(gap for driver in race["drivers"] for gap in driver["gaps"])
    top = max(gaps[int(len(gaps) * 0.97)], 10) * 1.05
    figure.update_yaxes(**AXIS, title="Segundos tras el líder", range=[top, -top * 0.02])
    return figure


def positions_figure(race: dict) -> go.Figure:
    """Posición por vuelta desde la parrilla (vuelta 0), con las paradas y los abandonos.

    Un punto marca la vuelta de entrada a boxes y un aspa, el abandono.
    """
    drivers = [
        driver
        | {"laps": [0, *driver["laps"]], "positions": [driver["grid"], *driver["positions"]]}
        for driver in race["drivers"]
    ]
    # Quien abandonó en la primera vuelta solo tiene su puesto en la parrilla
    drivers += [
        driver | {"laps": [0], "positions": [driver["grid"]], "dnf": True, "stints": [], "times": []}
        for driver in race["early"]
        if driver["started"]
    ]
    for driver in drivers:
        stops = pit_stops(driver, race["phases"])
        driver["symbols"] = {lap: ("circle", 8) for lap in stops}
        if driver["dnf"]:
            driver["symbols"][driver["laps"][-1]] = ("x", 9)
        notes = {
            lap: f" · Boxes: {COMPOUNDS[old][0].lower()} → {COMPOUNDS[new][0].lower()}"
            for lap, (old, new) in stops.items()
        }
        driver["notes"] = [notes.get(lap, "") for lap in driver["laps"]]

    figure = _driver_lines(
        race | {"drivers": drivers}, "positions", "notes", "<b>P%{y}</b>%{customdata}", len(drivers)
    )
    for trace, driver in zip(figure.data, drivers):
        symbols = [driver["symbols"].get(lap, ("circle", 0)) for lap in trace.x]
        trace.update(
            mode="lines+markers",
            marker={
                "symbol": [symbol for symbol, _ in symbols],
                "size": [size for _, size in symbols],
                "opacity": 1,
                "line": {"color": SURFACE, "width": 1},
            },
            cliponaxis=False,
        )
    last = max(max(p for p in driver["positions"] if p) for driver in drivers)
    figure.update_yaxes(
        **AXIS,
        title="Posición",
        tick0=1,
        dtick=1,
        ticklabelstandoff=8,
        range=[last + 0.5, 0.5],
        fixedrange=True,
    )
    return figure


def times_figure(race: dict) -> go.Figure:
    """Tiempo de cada vuelta."""
    drivers = [
        driver
        | {
            # Una vuelta con bandera roja puede durar más de una hora: no es un tiempo real
            "dates": [_as_date(t if t and t < MAX_LAP_TIME else None) for t in driver["times"]],
            "labels": [format_time(t) if t else None for t in driver["times"]],
        }
        for driver in race["drivers"]
    ]
    figure = _driver_lines(
        race | {"drivers": drivers}, "dates", "labels", "<b>%{customdata}</b>", VISIBLE_TIMES
    )
    times = sorted(t for driver in race["drivers"] for t in driver["times"] if t)
    fastest, typical = times[0], times[len(times) // 2]
    figure.update_yaxes(
        **AXIS,
        title="Tiempo de vuelta",
        type="date",
        tickformat="%-M:%S.%1f",
        range=[_as_date(fastest - 0.5), _as_date(typical * 1.1)],
    )
    return figure


def weather_figure(race: dict) -> go.Figure:
    """Temperaturas, humedad y viento por vuelta, con franjas donde llovió."""
    weather = race["weather"]
    figure = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.5, 0.25, 0.25]
    )
    for column, name, colour, unit, row in (
        ("track", "Pista", "#f08a3c", "°C", 1),
        ("air", "Aire", "#4fb3d9", "°C", 1),
        ("humidity", "Humedad", "#8f9bff", "%", 2),
        ("wind", "Viento", "#9fc27a", "km/h", 3),
    ):
        figure.add_scatter(
            x=weather["laps"],
            y=weather[column],
            name=name,
            mode="lines",
            line={"color": colour, "width": 2},
            showlegend=row == 1,
            hovertemplate=f"<b>%{{y}} {unit}</b>",
            row=row,
            col=1,
        )
    for start, end in rain_periods(weather):
        figure.add_shape(
            type="rect",
            x0=start,
            x1=end,
            y0=0,
            y1=1,
            yref="paper",
            fillcolor="#3f86e0",
            opacity=0.28,
            line_width=0,
            layer="below",
        )
    figure.update_layout(
        **_base_layout(t=40, b=50),
        hovermode="x unified",
        legend={"orientation": "h", "x": 0, "y": 1, "yanchor": "bottom"},
    )
    figure.update_xaxes(
        **AXIS, range=_lap_range(race), hoverformat=".0f", unifiedhovertitle={"text": "Vuelta %{x}"}
    )
    figure.update_xaxes(title="Vuelta", row=3, col=1)
    for row, title in enumerate(("Temperatura (°C)", "Humedad (%)", "Viento (km/h)"), start=1):
        figure.update_yaxes(**AXIS, title={"text": title, "font": {"size": 12}}, row=row, col=1)
    figure.update_yaxes(rangemode="tozero", row=3, col=1)
    return figure


def pace_figure(race: dict, pace: list[dict]) -> go.Figure:
    """Reparto de los tiempos de las vueltas limpias de cada piloto, del más rápido al más lento."""
    colours = {driver["code"]: driver["colour"] for driver in race["drivers"]}
    codes = [driver["code"] for driver in pace]
    figure = go.Figure()
    for driver in pace:
        low, q1, middle, q3, high = map(_as_date, driver["box"])
        figure.add_box(
            lowerfence=[low],
            q1=[q1],
            median=[middle],
            q3=[q3],
            upperfence=[high],
            y=[driver["code"]],
            name=driver["code"],
            orientation="h",
            line={"color": f"#{colours[driver['code']]}", "width": 2},
            hoverinfo="x",
        )
    figure.update_layout(
        **_base_layout(t=16, b=64),
        showlegend=False,
        boxgap=0.35,
        xaxis={
            **AXIS,
            "title": "Tiempo de vuelta",
            "type": "date",
            "tickformat": "%-M:%S.%1f",
            "hoverformat": "%-M:%S.%3f",
        },
        yaxis=_driver_axis(codes),
    )
    return figure


def _place(turn: str) -> str:
    return "entrada a boxes" if turn == "boxes" else f"curva {turn}"


def stewards_figure(race: dict) -> go.Figure:
    """Vueltas anuladas, advertencias y sanciones de cada piloto a lo largo de la carrera."""
    decisions = describe(race["stewards"])
    involved = {item["code"] for items in decisions.values() for item in items}
    order = [driver["code"] for driver in race["drivers"] + race["early"]]
    codes = [code for code in order if code in involved]
    figure = go.Figure()
    for key, name, symbol, size, colour in (
        ("limits", "Vuelta anulada por límites de pista", "circle", 9, "#4fb3d9"),
        ("warnings", "Bandera blanca y negra", "diamond", 12, "#e8e8ea"),
        ("penalties", "Sanción", "triangle-up", 14, "#ef5a5f"),
    ):
        items = [item for item in decisions[key] if item["code"] in codes]
        figure.add_scatter(
            x=[item["lap"] for item in items],
            y=[item["code"] for item in items],
            customdata=[
                f"Vuelta anulada: {_place(item['turn'])}" if key == "limits" else f"{item['label']}: {item['reason']}"
                for item in items
            ],
            name=name,
            mode="markers",
            marker={
                "symbol": symbol,
                "size": size,
                "color": colour,
                "opacity": 1,
                "line": {"color": SURFACE, "width": 1},
            },
            cliponaxis=False,
            hovertemplate="<b>%{y} · vuelta %{x}</b><br>%{customdata}<extra></extra>",
        )
    figure.update_layout(
        **_base_layout(t=60, b=50),
        # Una fila por piloto implicado: la altura depende de cuántos haya
        height=130 + 26 * max(len(codes), 3),
        legend={"orientation": "h", "x": 0, "y": 1, "yanchor": "bottom"},
        xaxis={**AXIS, "title": "Vuelta", "range": _lap_range(race)},
        yaxis=_driver_axis(codes) | {"showgrid": True},
    )
    return figure


def _pit_limit(values: list[float]) -> float:
    """Final del eje: una reparación de varios minutos no debe aplastar el resto."""
    return min(max(values), 2.5 * sorted(values)[len(values) // 2]) if values else 1


def pit_total_figure(race: dict) -> go.Figure:
    """Tiempo total de cada piloto en el pit lane, en orden de llegada."""
    drivers = [driver for driver in race["drivers"] if driver["pits"]]
    codes = [driver["code"] for driver in drivers]
    totals = [round(sum(stop["lane"] for stop in driver["pits"]), 1) for driver in drivers]
    counts = [len(driver["pits"]) for driver in drivers]
    figure = go.Figure()
    figure.add_bar(
        orientation="h",
        y=codes,
        x=totals,
        customdata=counts,
        text=[f"<b>{total:.1f} s</b> · {count}" for total, count in zip(totals, counts)],
        textposition="inside",
        insidetextanchor="start",
        textangle=0,
        textfont={"color": SURFACE},
        marker={"color": PIT_COLOUR},
        hovertemplate="<b>%{y} · %{x:.1f} s</b><br>Pasos por boxes: %{customdata}<extra></extra>",
    )
    figure.update_layout(
        **_base_layout(t=16, b=64),
        bargap=0.25,
        showlegend=False,
        xaxis={**AXIS, "title": "Segundos en total", "range": [0, _pit_limit(totals) * 1.03]},
        yaxis=_driver_axis(codes),
    )
    return figure


def pit_passes_figure(race: dict) -> go.Figure:
    """Duración de cada paso por el pit lane, numerados en orden."""
    drivers = [driver for driver in race["drivers"] if driver["pits"]]
    codes = [driver["code"] for driver in drivers]
    passes = [
        (driver["code"], number, stop)
        for driver in drivers
        for number, stop in enumerate(driver["pits"], start=1)
    ]
    lanes = [stop["lane"] for _, _, stop in passes]
    details = [
        f"Paso {number}, vuelta {stop['lap']}"
        + ("" if stop["stop"] is None else f"<br>Detenido: {stop['stop']:.1f} s")
        + ("" if stop["tyres"] else "<br>Sin cambio de neumáticos")
        for _, number, stop in passes
    ]
    figure = go.Figure()
    figure.add_scatter(
        x=lanes,
        y=[code for code, _, _ in passes],
        customdata=details,
        text=[f"<b>{number}</b>" for _, number, _ in passes],
        mode="markers+text",
        textfont={"color": SURFACE, "size": 11},
        marker={"color": PIT_COLOUR, "size": 18, "opacity": 1, "line": {"color": SURFACE, "width": 2}},
        hovertemplate="<b>%{y} · %{x:.1f} s</b><br>%{customdata}<extra></extra>",
    )
    margin = (_pit_limit(lanes) - min(lanes, default=0)) * 0.05 + 0.5
    figure.update_layout(
        **_base_layout(t=16, b=64),
        showlegend=False,
        xaxis={
            **AXIS,
            "title": "Segundos en cada paso",
            "range": [min(lanes, default=0) - margin, _pit_limit(lanes) + margin],
        },
        yaxis=_driver_axis(codes) | {"showgrid": True},
    )
    return figure


def _driver_axis(codes: list[str]) -> dict:
    """Eje con una fila por piloto, de arriba abajo."""
    return {
        **AXIS,
        "showgrid": False,
        "categoryorder": "array",
        "categoryarray": codes,
        "range": [len(codes) - 0.5, -0.5],
        "tickmode": "array",
        "tickvals": codes,
        "fixedrange": True,
    }


def stints_figure(race: dict) -> go.Figure:
    """Neumáticos de cada piloto a lo largo de la carrera, en orden de llegada.

    Los neumáticos usados (con vueltas previas al montarlos) van rayados.
    """
    figure = go.Figure()
    for compound, (name, initial, colour) in COMPOUNDS.items():
        stints = [
            (driver["code"], stint)
            for driver in race["drivers"]
            for stint in driver["stints"]
            if stint["compound"] == compound
        ]
        new = [item for item in stints if item[1]["age"] == 0]
        used = [item for item in stints if item[1]["age"] > 0]
        for group, pattern, condition in (
            (new, "", "Nuevo"),
            (used, "/", "Usado: %{customdata[2]} vueltas previas"),
        ):
            if not group:
                continue
            figure.add_bar(
                orientation="h",
                name=f"{name} ({initial})",
                legendgroup=compound,
                showlegend=group is new or not new,
                y=[code for code, _ in group],
                # La vuelta n va de n-1 a n: así el cambio coincide con la parada en el otro gráfico
                base=[stint["start"] - 1 for _, stint in group],
                x=[stint["end"] - stint["start"] + 1 for _, stint in group],
                customdata=[[stint["start"], stint["end"], stint["age"]] for _, stint in group],
                text=f"<b>{initial}</b>",
                textposition="inside",
                insidetextanchor="middle",
                textangle=0,
                textfont={"color": SURFACE},
                marker={
                    "color": colour,
                    "line": {"color": SURFACE, "width": 2},
                    "pattern": {
                        "shape": pattern,
                        "fillmode": "overlay",
                        "fgcolor": SURFACE,
                        "fgopacity": 0.45,
                        "size": 7,
                        "solidity": 0.25,
                    },
                },
                hovertemplate=(
                    f"<b>%{{y}} · {name}</b><br>Vueltas %{{customdata[0]}}–%{{customdata[1]}} (%{{x}})"
                    f"<br>{condition}<extra></extra>"
                ),
            )

    codes = [driver["code"] for driver in race["drivers"]]
    figure.update_layout(
        **_base_layout(t=60, b=50),
        barmode="overlay",
        bargap=0.2,
        showlegend=True,
        legend={"orientation": "h", "x": 0, "y": 1, "yanchor": "bottom"},
        xaxis={**AXIS, "title": "Vuelta", "range": _lap_range(race)},
        yaxis=_driver_axis(codes),
    )
    return figure


def _step_line(laps: list[int], times: list[float], notes: list[str], **trace) -> dict:
    """Escalones con un punto en cada mejora."""
    improved = [i == 0 or time < times[i - 1] for i, time in enumerate(times)]
    return {
        "x": laps,
        "y": [_as_date(time) for time in times],
        "customdata": notes,
        "mode": "lines+markers",
        "marker": {"size": [8 if new else 0 for new in improved], "opacity": 1},
        "hovertemplate": "<b>%{customdata}</b>",
        **trace,
    }


def _line_styles(race: dict) -> dict[str, dict]:
    """Color del equipo. La página lo cambia si se eligen pilotos con colores parecidos."""
    return {driver["code"]: {"color": f"#{driver['colour']}", "width": 2} for driver in race["drivers"]}


def records_figure(race: dict, fastest: dict) -> go.Figure:
    """Evolución de la vuelta rápida de carrera y de la mejor vuelta personal de cada piloto.

    Las líneas personales llevan el piloto en `meta`: la página muestra las elegidas.
    """
    figure = go.Figure()
    last = max(driver["laps"][-1] for driver in race["drivers"])
    records = fastest["records"]
    laps, times, notes = [], [], []
    for lap in range(records[0]["race_lap"], last + 1):
        record = [r for r in records if r["race_lap"] <= lap][-1]
        laps.append(lap)
        times.append(record["time"])
        notes.append(f"{format_time(record['time'])} · {record['code']}, vuelta {record['lap']}")
    figure.add_scatter(
        **_step_line(laps, times, notes, name="Carrera", line={"color": FASTEST, "width": 4, "shape": "hv"})
    )
    deleted = deleted_laps(race)
    styles = _line_styles(race)
    for driver in race["drivers"]:
        code = driver["code"]
        best, best_lap = None, None
        laps, times, notes = [], [], []
        for lap, time in zip(driver["laps"], driver["times"]):
            if time is not None and (code, lap) not in deleted and (best is None or time < best):
                best, best_lap = time, lap
            if best is not None:
                laps.append(lap)
                times.append(best)
                notes.append(f"{format_time(best)} · vuelta {best_lap}")
        line = {**styles[code], "shape": "hv"}
        figure.add_scatter(**_step_line(laps, times, notes, name=code, meta=code, line=line, visible=False))
    # Las primeras vueltas, muy lentas si hay bandera roja o safety car, no deben aplastar el resto
    fast = records[-1]["time"]
    settled = min(r["time"] for r in records if r["race_lap"] <= max(5, last // 10, records[0]["race_lap"]))
    margin = max(settled - fast, fast * 0.03) * 0.08
    figure.update_layout(
        **_base_layout(t=64, b=50),
        hovermode="x unified",
        showlegend=False,
        xaxis={
            **AXIS,
            "title": "Vuelta",
            "range": _lap_range(race),
            "hoverformat": "d",
            "unifiedhovertitle": {"text": "Vuelta %{x}"},
        },
        yaxis={
            **AXIS,
            "title": "Mejor tiempo hasta el momento",
            "type": "date",
            "tickformat": "%-M:%S.%1f",
            "range": [_as_date(fast - margin), _as_date(max(settled, fast * 1.03) + margin)],
        },
    )
    _add_phases(figure, race)
    return figure


def telemetry_figure(race: dict, fastest: dict) -> go.Figure:
    """Lecturas del coche en la mejor vuelta de cada piloto según los metros recorridos.

    Cada línea lleva el piloto en `meta`: la página muestra las elegidas.
    """
    channels = (
        ("speed", "Velocidad (km/h)", "%{y} km/h", 0.36, None),
        ("throttle", "Acelerador (%)", "%{y} %", 0.17, [-5, 105]),
        ("brake", "Freno", "%{customdata}", 0.09, [-0.15, 1.15]),
        ("gear", "Marcha", "%{y}.ª marcha", 0.17, [0.5, 8.5]),
        ("rpm", "Rpm", "%{y} rpm", 0.21, None),
    )
    figure = go.Figure()
    laps = [lap for lap in fastest["best"] if lap["telemetry"]]
    styles = _line_styles(race)
    axes = {}
    top = 1
    for row, (key, title, label, height, limits) in enumerate(channels, start=1):
        suffix = "" if row == 1 else row
        axes[f"yaxis{suffix}"] = {
            **AXIS,
            "title": {"text": title, "font": {"size": 12}},
            "domain": [round(max(top - height + 0.025, 0), 4), round(top, 4)],
            "fixedrange": True,
            **({"range": limits} if limits else {}),
        }
        top -= height
        for lap in laps:
            telemetry = lap["telemetry"]
            values = telemetry[key]
            figure.add_scatter(
                x=telemetry["distance"],
                y=values,
                customdata=["Pisado" if value else "Sin pisar" for value in values] if key == "brake" else None,
                yaxis=f"y{suffix}",
                name=lap["code"],
                meta=lap["code"],
                mode="lines",
                # El freno y la marcha saltan de un valor a otro
                line={**styles[lap["code"]], "shape": "hv" if key in ("brake", "gear") else "linear"},
                visible=False,
                hovertemplate=f"<b>{label}</b>",
            )
    axes["yaxis3"] |= {"tickvals": [0, 1], "ticktext": ["No", "Sí"]}
    axes["yaxis4"] |= {"tickvals": [2, 4, 6, 8]}
    axes["yaxis5"] |= {"tickformat": "d"}
    length = max((lap["telemetry"]["distance"][-1] for lap in laps), default=1)
    figure.update_layout(
        **_base_layout(t=16, b=50),
        hovermode="x unified",
        showlegend=False,
        xaxis={
            **AXIS,
            "title": "Metros desde la línea de meta",
            "range": [0, length],
            "anchor": "y5",
            "tickformat": "d",
            "hoverformat": "d",
            "unifiedhovertitle": {"text": "%{x} m"},
        },
        **axes,
    )
    return figure
