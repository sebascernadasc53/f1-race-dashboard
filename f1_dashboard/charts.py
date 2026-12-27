"""Gráficos de Plotly del dashboard."""

import plotly.graph_objects as go

INK = "#e8e8ea"
MUTED = "#a0a0a8"
GRID = "#2c2c34"
SURFACE = "#17171c"
VISIBLE_DRIVERS = 10


def _fill_laps(driver: dict, column: str) -> list:
    """Valores de todas las vueltas; None corta la línea donde faltan datos."""
    values = dict(zip(driver["laps"], driver[column]))
    return [values.get(lap) for lap in range(driver["laps"][0], driver["laps"][-1] + 1)]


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
        margin={"l": 60, "r": 16, "t": 16, "b": 50},
        hovermode="x unified",
        hoverlabel={"bgcolor": SURFACE, "bordercolor": GRID, "font": {"color": INK}},
        xaxis={**axis, "title": "Vuelta", "hoverformat": "d", "unifiedhovertitle": {"text": "Vuelta %{x}"}},
        yaxis={**axis, "title": "Segundos tras el líder", "range": [top, -top * 0.02]},
    )
    return figure
