"""Tiempos por vuelta y ritmo de carrera de cada piloto."""

from statistics import median, quantiles

import pandas as pd

MIN_LAPS = 5  # con menos vueltas limpias no se calcula el ritmo
SLOW_LAP = 1.07  # respecto a la mediana de todos los pilotos en esa vuelta
# Respecto a la mediana de la carrera: descarta resalidas tras bandera roja, no la lluvia
RESTART_LAP = 1.3


def lap_times(laps: pd.DataFrame, ends: pd.DataFrame, phases: list[dict]) -> pd.DataFrame:
    """Tiempo de cada vuelta y si coincidió con SC, VSC o bandera roja."""
    times = laps.assign(
        date_start=pd.to_datetime(laps["date_start"], format="ISO8601", utc=True)
    ).merge(ends, on=["driver_number", "lap_number"])
    times["time"] = times["lap_duration"].round(3)
    times["neutral"] = False
    for phase in phases:
        started = pd.Timestamp(phase["from"], unit="s", tz="UTC")
        finished = pd.Timestamp(phase["to"], unit="s", tz="UTC")
        times["neutral"] |= (times["date_start"] < finished) & (times["end"] > started)
    return times[["driver_number", "lap_number", "time", "neutral"]]


def clean_laps(race: dict) -> dict[str, dict[int, float]]:
    """Vueltas representativas del ritmo de cada piloto.

    Descarta la primera, las de entrada y salida de boxes, las neutralizadas y
    las muy lentas para lo que rodaba el resto en esa misma vuelta.
    """
    result = {}
    by_lap = {}
    for driver in race["drivers"]:
        stints = driver["stints"]
        excluded = {1, *driver["neutral"]}
        excluded.update(stint["end"] for stint in stints[:-1])
        excluded.update(stint["start"] for stint in stints[1:])
        laps = {
            lap: time
            for lap, time in zip(driver["laps"], driver["times"])
            if time is not None and lap not in excluded
        }
        result[driver["code"]] = laps
        for lap, time in laps.items():
            by_lap.setdefault(lap, []).append(time)
    every_time = [time for times in by_lap.values() for time in times]
    ceiling = median(every_time) * RESTART_LAP if every_time else 0
    limits = {lap: min(median(times) * SLOW_LAP, ceiling) for lap, times in by_lap.items()}
    return {
        code: {lap: time for lap, time in laps.items() if time <= limits[lap]}
        for code, laps in result.items()
    }


def race_pace(race: dict) -> list[dict]:
    """Resumen del ritmo de cada piloto, de la mediana más rápida a la más lenta."""
    clean = clean_laps(race)
    result = []
    for driver in race["drivers"]:
        laps = clean[driver["code"]]
        if len(laps) < MIN_LAPS:
            continue
        times = list(laps.values())
        compounds = {}
        for stint in driver["stints"]:
            stint_times = [t for lap, t in laps.items() if stint["start"] <= lap <= stint["end"]]
            compounds.setdefault(stint["compound"], []).extend(stint_times)
        cuts = quantiles(times, n=20, method="inclusive")  # percentiles 5, 10, ..., 95
        result.append(
            {
                "code": driver["code"],
                "laps": len(laps),
                "box": [cuts[0], cuts[4], median(times), cuts[14], cuts[18]],
                "median": median(times),
                "best": min(times),
                "spread": cuts[14] - cuts[4],
                "compounds": {
                    name: median(values)
                    for name, values in compounds.items()
                    if len(values) >= MIN_LAPS
                },
            }
        )
    result.sort(key=lambda pace: pace["median"])
    for pace in result:
        pace["delta"] = pace["median"] - result[0]["median"]
    return result
