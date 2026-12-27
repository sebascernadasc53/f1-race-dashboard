"""Fases de carrera neutralizada: SC, VSC y bandera roja."""

import math

import numpy as np
import pandas as pd


def leader_clock(ends: pd.DataFrame, start: pd.Timestamp) -> tuple[list[float], list[int]]:
    """Hora a la que el primero completa cada vuelta, para situar otros datos en vueltas."""
    leader = ends.groupby("lap_number")["end"].min()
    return [start.timestamp(), *(end.timestamp() for end in leader)], [0, *leader.index]


def race_phases(race_control: pd.DataFrame, ends: pd.DataFrame, start: pd.Timestamp) -> list[dict]:
    """Fases con sus horas (`from`, `to`) y su posición en vueltas del líder (`start`, `end`).

    `ends` es el resultado de lap_ends(); `start`, la hora de salida. La posición
    lleva decimales: 11.5 es la mitad de la vuelta 12.
    """
    times, laps = leader_clock(ends, start)

    phases = []
    current = None
    started = False

    def close(lap: float, time: float) -> None:
        nonlocal current
        # Tras "SAFETY CAR IN THIS LAP" la fase ya tiene un final previsto
        lap = min(lap, current.get("end", lap))
        time = min(time, current.get("to", time))
        if current["kind"] == "RED" and started and lap == 0:
            # OpenF1 solo da los tiempos desde la segunda salida: se marca al principio
            lap = 0.5
        if lap > current["start"]:
            phases.append({**current, "end": round(lap, 2), "to": time})
        current = None

    events = race_control.assign(
        date=pd.to_datetime(race_control["date"], format="ISO8601", utc=True)
    ).sort_values("date")
    for event in events.itertuples():
        message = event.message or ""
        time = event.date.timestamp()
        lap = float(np.interp(time, times, laps))
        if message == "SESSION ABORTED" or event.flag == "RED" or message.startswith("RED FLAG"):
            kind = "RED"
        elif message in ("VSC DEPLOYED", "VIRTUAL SAFETY CAR DEPLOYED"):
            kind = "VSC"
        elif message == "SAFETY CAR DEPLOYED":
            kind = "SC"
        else:
            kind = None

        if kind:
            if current and current["kind"] == kind and "end" not in current:
                continue
            if current:
                close(lap, time)
            current = {"kind": kind, "start": round(lap, 2), "from": time}
        elif current and message == "SAFETY CAR IN THIS LAP":
            # Se retira al acabar la vuelta en curso
            current["end"] = float(min(math.floor(lap) + 1, laps[-1]))
            current["to"] = float(np.interp(current["end"], laps, times))
        elif current and (
            message == "SESSION FINISHED"
            or (message == "SESSION STARTED" and current["kind"] == "RED")
            or (message in ("VSC ENDING", "VIRTUAL SAFETY CAR ENDING") and current["kind"] == "VSC")
        ):
            close(lap, time)
        if message == "SESSION STARTED":
            started = True
        elif message == "SESSION FINISHED":
            break
    if current:
        close(laps[-1], times[-1])
    return phases
