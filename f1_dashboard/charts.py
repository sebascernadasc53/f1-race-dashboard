"""Gráficos de Plotly del dashboard."""

import plotly.graph_objects as go

INK = "#e8e8ea"
MUTED = "#a0a0a8"
GRID = "#2c2c34"
SURFACE = "#17171c"
VISIBLE_DRIVERS = 10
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


def _fill_laps(driver: dict, column: str) -> list:
    """Valores de todas las vueltas; None corta la línea donde faltan datos."""
    values = dict(zip(driver["laps"], driver[column]))
    return [values.get(lap) for lap in range(driver["laps"][0], driver["laps"][-1] + 1)]


def _lap_range(race: dict) -> list:
    return [0, max(driver["laps"][-1] for driver in race["drivers"]) + 0.5]


def gaps_figure(race: dict) -> go.Figure:
    """Diferencia con el líder por vuelta, con una línea por piloto.

    Los compañeros de equipo comparten color: el segundo va en discontinua.
    Al inicio se ven los diez primeros; el resto se activa en la leyenda.
    """
    figure = go.Figure()
    teams = set()
    for index, driver in enumerate(race["drivers"]):
        figure.add_scatter(
            x=list(range(driver["laps"][0], driver["laps"][-1] + 1)),
            y=_fill_laps(driver, "gaps"),
            customdata=_fill_laps(driver, "positions"),
            name=driver["code"],
            mode="lines",
            line={
                "color": f"#{driver['colour']}",
                "width": 2,
                "dash": "dash" if driver["team"] in teams else "solid",
            },
            visible=True if index < VISIBLE_DRIVERS else "legendonly",
            hovertemplate="<b>+%{y:.1f} s</b> · P%{customdata}",
        )
        teams.add(driver["team"])

    # Una parada larga o una bandera roja no debe aplastar el resto del gráfico
    gaps = sorted(gap for driver in race["drivers"] for gap in driver["gaps"])
    top = max(gaps[int(len(gaps) * 0.97)], 10) * 1.05
    axis = {"gridcolor": GRID, "zeroline": False, "tickfont": {"color": MUTED}}
    figure.update_layout(
        template="none",
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font={"family": "system-ui, sans-serif", "color": INK},
        margin={**MARGIN, "t": 16, "b": 50},
        hovermode="x unified",
        hoverlabel={"bgcolor": SURFACE, "bordercolor": GRID, "font": {"color": INK}},
        xaxis={**axis, "title": "Vuelta", "range": _lap_range(race), "hoverformat": "d", "unifiedhovertitle": {"text": "Vuelta %{x}"}},
        yaxis={**axis, "title": "Segundos tras el líder", "range": [top, -top * 0.02]},
    )
    return figure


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
    axis = {"gridcolor": GRID, "zeroline": False, "tickfont": {"color": MUTED}}
    figure.update_layout(
        template="none",
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font={"family": "system-ui, sans-serif", "color": INK},
        margin={**MARGIN, "t": 60, "b": 50},
        barmode="overlay",
        bargap=0.2,
        showlegend=True,
        legend={"orientation": "h", "x": 0, "y": 1, "yanchor": "bottom"},
        hoverlabel={"bgcolor": SURFACE, "bordercolor": GRID, "font": {"color": INK}},
        xaxis={**axis, "title": "Vuelta", "range": _lap_range(race)},
        yaxis={
            **axis,
            "showgrid": False,
            "categoryorder": "array",
            "categoryarray": codes,
            "range": [len(codes) - 0.5, -0.5],
            "tickmode": "array",
            "tickvals": codes,
            "fixedrange": True,
        },
    )
    return figure
