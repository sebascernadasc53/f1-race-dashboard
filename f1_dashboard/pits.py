"""Tiempo de cada piloto en el pit lane."""

import pandas as pd

# Entrar justo antes de la bandera roja y salir poco después es una parada normal
RED_FLAG_MARGIN = 60  # segundos


def pit_passes(
    pits: pd.DataFrame,
    ends: pd.DataFrame,
    start: pd.Timestamp,
    phases: list[dict],
    race_control: pd.DataFrame,
    tyre_changes: dict[int, set[int]],
) -> tuple[dict[int, list[dict]], dict[str, int]]:
    """Pasos por boxes de cada piloto y cuántos se han descartado, por motivo.

    Descarta los pasos con bandera roja y los que se hacen detrás del safety car
    cuando este lleva a todos por el pit lane, salvo que se cambien neumáticos.
    `tyre_changes` son las vueltas en las que cada piloto acaba un stint.
    """
    passes = {}
    excluded = {"red": 0, "sc": 0}
    if pits.empty:
        return passes, excluded

    red_flags = [(phase["from"], phase["to"]) for phase in phases if phase["kind"] == "RED"]
    diversions = _diversions(race_control, phases)
    ends_by_driver = {number: rows["end"] for number, rows in ends.groupby("driver_number")}
    for row in pits.dropna(subset="lane_duration").sort_values("date").itertuples():
        # `date` es la hora de salida del pit lane
        exit_date = pd.Timestamp(row.date)
        if exit_date <= start or row.driver_number not in ends_by_driver:
            continue
        exit_time = exit_date.timestamp()
        entry_time = exit_time - row.lane_duration
        if any(
            entry_time < finished
            and exit_time > started
            and not (entry_time < started and exit_time <= started + RED_FLAG_MARGIN)
            for started, finished in red_flags
        ):
            excluded["red"] += 1
            continue

        # `lap_number` no es fiable en todas las carreras: la vuelta sale de la hora
        entry_date = exit_date - pd.Timedelta(seconds=row.lane_duration)
        lap = int((ends_by_driver[row.driver_number] < entry_date).sum()) + 1
        changes = tyre_changes.get(row.driver_number, set())
        # Según el circuito, la meta está antes o después de la entrada a boxes
        nearby = (lap, lap - 1, lap + 1, lap - 2, lap + 2)
        change = next((near for near in nearby if near in changes), None)
        if change is None and any(a <= exit_time and entry_time <= b for a, b in diversions):
            excluded["sc"] += 1
            continue
        passes.setdefault(row.driver_number, []).append(
            {
                "lap": lap if change is None else change,
                "lane": round(row.lane_duration, 1),
                "stop": None if pd.isna(row.stop_duration) else round(row.stop_duration, 1),
                "tyres": change is not None,
            }
        )
    return passes, excluded


def _diversions(race_control: pd.DataFrame, phases: list[dict]) -> list[tuple[float, float]]:
    """Periodos en los que el safety car lleva a todos por el pit lane."""
    messages = race_control["message"].fillna("")
    result = []
    for date in race_control.loc[messages.str.endswith("THROUGH THE PIT LANE"), "date"]:
        started = pd.Timestamp(date).timestamp()
        for phase in phases:
            if phase["kind"] == "SC" and phase["from"] <= started <= phase["to"]:
                result.append((started, phase["to"]))
    return result
