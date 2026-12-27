"""Reconstrucción de las diferencias vuelta a vuelta."""

import pandas as pd

# /intervals se actualiza cada ~4 s, pero se congela mientras el piloto está en boxes
# (segundos). Con más retraso no es una parada, sino una bandera roja o un error en los
# tiempos de /laps, y el cruce de meta no sirve
PIT_READING_AGE = (8, 120)


def _parse_dates(data: pd.DataFrame, column: str) -> pd.DataFrame:
    dates = pd.to_datetime(data[column], format="ISO8601", utc=True)
    return data.assign(**{column: dates}).dropna(subset=column).sort_values(column)


def lap_ends(laps: pd.DataFrame) -> pd.DataFrame:
    """Momento en que cada piloto completa cada vuelta (columna `end`)."""
    laps = laps.assign(
        date_start=pd.to_datetime(laps["date_start"], format="ISO8601", utc=True)
    ).sort_values(["driver_number", "lap_number"])
    by_driver = laps.groupby("driver_number")
    # Una vuelta acaba cuando empieza la siguiente; la última, según su duración
    next_start = by_driver["date_start"].shift(-1)
    consecutive = by_driver["lap_number"].shift(-1) == laps["lap_number"] + 1
    by_duration = laps["date_start"] + pd.to_timedelta(laps["lap_duration"], unit="s")
    laps["end"] = next_start.where(consecutive).fillna(by_duration)
    return laps.dropna(subset="end")[["driver_number", "lap_number", "end"]]


def starting_grid(positions: pd.DataFrame, start: pd.Timestamp) -> dict[int, int]:
    """Posición de cada piloto justo antes de la salida, por número de piloto."""
    readings = _parse_dates(positions, "date")
    before = readings[readings["date"] <= start]
    return before.groupby("driver_number")["position"].last().astype(int).to_dict()


def lap_gaps(
    laps: pd.DataFrame, intervals: pd.DataFrame, positions: pd.DataFrame
) -> pd.DataFrame:
    """Diferencia con el líder y posición de cada piloto al acabar cada vuelta.

    Toma la última lectura de /intervals y /position antes de cruzar la meta.
    Usa el tiempo entre el cruce del primero en esa vuelta y el del piloto si:
    - no hay diferencia en segundos (los doblados traen "+1 LAP"), o
    - la lectura es antigua por una parada en boxes.
    """
    ends = lap_ends(laps)
    first = ends.groupby("lap_number")["end"].transform("min")
    ends["crossing_gap"] = (ends["end"] - first).dt.total_seconds()
    ends = ends.sort_values("end")

    for readings, date in ((intervals, "interval_date"), (positions, "position_date")):
        ends = pd.merge_asof(
            ends,
            _parse_dates(readings, "date").rename(columns={"date": date}),
            left_on="end",
            right_on=date,
            by="driver_number",
            suffixes=("", f"_{date}"),
        )

    gap = pd.to_numeric(ends["gap_to_leader"], errors="coerce")
    age = (ends["end"] - ends["interval_date"]).dt.total_seconds()
    in_pits = age.between(*PIT_READING_AGE)
    ends["gap"] = gap.mask(in_pits | gap.isna(), ends["crossing_gap"]).round(3)
    return ends.sort_values(["driver_number", "lap_number"]).reset_index(drop=True)
