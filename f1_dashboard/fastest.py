"""Vuelta rápida: evolución durante la carrera y telemetría de la mejor vuelta de cada piloto."""

from statistics import median

import numpy as np
import pandas as pd

MARGIN = pd.Timedelta(seconds=1)  # lecturas de más a cada lado, para interpolar los extremos
MAX_GAP = 3  # segundos sin lecturas a partir de los cuales se descarta la telemetría
MAX_LENGTH_ERROR = 0.1  # respecto a la longitud del circuito
MAX_SPEED_ERROR = 25  # km/h de diferencia típica entre un piloto y el resto
CHANNELS = ("speed", "throttle", "brake", "gear", "rpm")


def deleted_laps(race: dict) -> set[tuple[str, int]]:
    """Vueltas anuladas por límites de pista: no cuentan como vuelta rápida."""
    return {(limit["code"], limit["lap"]) for limit in race["stewards"]["limits"]}


def valid_laps(laps: pd.DataFrame, race: dict, codes: dict[int, str]) -> pd.DataFrame:
    """Vueltas con tiempo válido, por orden de llegada a meta.

    `race_lap` es la vuelta que había completado el líder en ese momento.
    """
    laps = laps.assign(
        code=laps["driver_number"].map(codes),
        start=pd.to_datetime(laps["date_start"], format="ISO8601", utc=True),
    ).dropna(subset=["code", "start", "lap_duration"])
    laps["end"] = laps["start"] + pd.to_timedelta(laps["lap_duration"], unit="s")
    laps = laps.sort_values("end")
    laps["race_lap"] = laps["lap_number"].cummax()
    deleted = deleted_laps(race)
    keep = [key not in deleted for key in zip(laps["code"], laps["lap_number"])]
    return laps[keep]


def race_records(laps: pd.DataFrame) -> list[dict]:
    """Cada mejora de la vuelta rápida de carrera."""
    previous = laps["lap_duration"].cummin().shift(fill_value=float("inf"))
    return [
        {
            "code": lap.code,
            "lap": int(lap.lap_number),
            "race_lap": int(lap.race_lap),
            "time": round(lap.lap_duration, 3),
        }
        for lap in laps[laps["lap_duration"] < previous].itertuples()
    ]


def best_laps(laps: pd.DataFrame) -> pd.DataFrame:
    """La mejor vuelta de cada piloto, de la más rápida a la más lenta."""
    return laps.sort_values(["lap_duration", "end"]).drop_duplicates("code")


def lap_telemetry(car_data: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> dict | None:
    """Lecturas del coche durante una vuelta según los metros recorridos.

    OpenF1 no da la distancia: se obtiene sumando la velocidad. Devuelve None
    si faltan lecturas.
    """
    if car_data.empty:
        return None
    data = car_data.rename(columns={"n_gear": "gear"})
    data["date"] = pd.to_datetime(data["date"], format="ISO8601", utc=True)
    data = data.drop_duplicates("date").set_index("date").sort_index()[list(CHANNELS)].dropna()
    inside = data[(data.index > start) & (data.index < end)]
    times = pd.Series([start, *inside.index, end])
    if times.diff().dt.total_seconds().max() > MAX_GAP:
        return None
    limits = pd.DatetimeIndex([start, end])
    data = data.reindex(data.index.union(limits))
    # La velocidad y las rpm cambian de forma continua; el resto conserva la última lectura
    smooth = ["speed", "rpm"]
    data[smooth] = data[smooth].interpolate("time").bfill()
    data = data.ffill().bfill().loc[start:end]
    seconds = data.index.to_series().diff().dt.total_seconds().fillna(0)
    speed = data["speed"] / 3.6
    metres = ((speed + speed.shift(fill_value=speed.iloc[0])) / 2 * seconds).cumsum()
    return {
        "distance": metres.tolist(),
        "speed": data["speed"].round().astype(int).tolist(),
        "throttle": data["throttle"].clip(0, 100).round().astype(int).tolist(),
        "brake": (data["brake"] > 0).astype(int).tolist(),
        "gear": data["gear"].astype(int).tolist(),
        "rpm": data["rpm"].round(-1).astype(int).tolist(),
    }


def same_length(telemetry: list[dict | None]) -> list[dict | None]:
    """Ajusta todas las vueltas a la misma longitud, para que las curvas coincidan.

    Descarta las que se quedan cortas: son abandonos en la primera vuelta.
    """
    lengths = [item["distance"][-1] for item in telemetry if item]
    length = median(lengths) if lengths else 0
    result = []
    for item in telemetry:
        if item is None or abs(item["distance"][-1] - length) > length * MAX_LENGTH_ERROR:
            result.append(None)
            continue
        scale = length / item["distance"][-1]
        result.append(item | {"distance": [round(metres * scale) for metres in item["distance"]]})
    return result


def is_consistent(telemetry: list[dict | None]) -> bool:
    """Si los pilotos aceleran y frenan en los mismos sitios.

    En alguna carrera la telemetría de OpenF1 no corresponde a las vueltas.
    """
    laps = [item for item in telemetry if item]
    if not laps:
        return True
    metres = np.linspace(0, laps[0]["distance"][-1], 300)
    speeds = np.array([np.interp(metres, lap["distance"], lap["speed"]) for lap in laps])
    errors = np.sqrt(((speeds - np.median(speeds, axis=0)) ** 2).mean(axis=1))
    return float(np.median(errors)) <= MAX_SPEED_ERROR


def fastest_laps(laps: pd.DataFrame, race: dict, codes: dict[int, str], fetch_car) -> dict:
    """Evolución de la vuelta rápida y mejor vuelta de cada piloto con su telemetría.

    `fetch_car(driver_number, start, end)` descarga las lecturas del coche.
    """
    laps = valid_laps(laps, race, codes)
    best = []
    for lap in best_laps(laps).itertuples():
        car_data = fetch_car(lap.driver_number, lap.start - MARGIN, lap.end + MARGIN)
        best.append(
            {
                "code": lap.code,
                "lap": int(lap.lap_number),
                "time": round(lap.lap_duration, 3),
                "telemetry": lap_telemetry(car_data, lap.start, lap.end),
            }
        )
    telemetry = same_length([lap["telemetry"] for lap in best])
    consistent = is_consistent(telemetry)
    for lap, item in zip(best, telemetry):
        lap["telemetry"] = item if consistent else None
    return {"records": race_records(laps), "best": best}


def fastest_table(race: dict, fastest: dict) -> dict:
    """Datos de las tablas: mejor vuelta de cada piloto y mejoras de la de carrera."""
    stints = {driver["code"]: driver["stints"] for driver in race["drivers"]}
    best = []
    for lap in fastest["best"]:
        stint = next((s for s in stints.get(lap["code"], []) if s["start"] <= lap["lap"] <= s["end"]), None)
        best.append(
            {
                "code": lap["code"],
                "lap": lap["lap"],
                "time": lap["time"],
                "compound": stint and stint["compound"],
                "tyre_laps": stint and stint["age"] + lap["lap"] - stint["start"],
                "top_speed": lap["telemetry"] and max(lap["telemetry"]["speed"]),
            }
        )
    return {"best": best, "records": fastest["records"]}
