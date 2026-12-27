"""Meteorología a lo largo de la carrera."""

import numpy as np
import pandas as pd

from f1_dashboard.phases import leader_clock


def race_weather(weather: pd.DataFrame, ends: pd.DataFrame, start: pd.Timestamp) -> dict:
    """Lecturas durante la carrera (una por minuto), situadas en vueltas del líder."""
    times, laps = leader_clock(ends, start)
    dates = pd.to_datetime(weather["date"], format="ISO8601", utc=True)
    weather = weather.assign(time=[date.timestamp() for date in dates]).sort_values("time")
    weather = weather[weather["time"].between(times[0], times[-1])]
    # 0 °C en pista es un fallo del sensor
    track = [value if value > 0 else None for value in weather["track_temperature"].tolist()]
    return {
        "laps": np.interp(weather["time"], times, laps).round(2).tolist(),
        "track": track,
        "air": weather["air_temperature"].tolist(),
        "humidity": weather["humidity"].tolist(),
        "wind": (weather["wind_speed"] * 3.6).round(1).tolist(),  # de m/s a km/h
        "rain": (weather["rainfall"] > 0).tolist(),
    }


def rain_periods(weather: dict) -> list[tuple[float, float]]:
    """Tramos con lluvia, en vueltas del líder."""
    laps = weather["laps"]
    periods = []
    for index, raining in enumerate(weather["rain"]):
        if not raining:
            continue
        end = laps[min(index + 1, len(laps) - 1)]
        if periods and periods[-1][1] >= laps[index]:
            periods[-1] = (periods[-1][0], end)
        else:
            periods.append((laps[index], end))
    return periods
