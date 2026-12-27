"""Stints de neumáticos de cada piloto."""

import pandas as pd

RED_FLAG_LAP = 500  # segundos: una vuelta más larga incluye la carrera detenida


def driver_stints(stints: pd.DataFrame) -> dict[int, list[dict]]:
    """Stints de cada piloto, en orden, por número de piloto."""
    # Un cambio en parrilla o con bandera roja deja un stint sin vueltas
    stints = stints[stints["lap_start"] <= stints["lap_end"]].sort_values("lap_start")
    result = {}
    for number, rows in stints.groupby("driver_number"):
        merged = []
        for row in rows.itertuples():
            stint = {
                "compound": row.compound,
                "start": int(row.lap_start),
                "end": int(row.lap_end),
                "age": int(row.tyre_age_at_start),
            }
            if merged and _same_set(merged[-1], stint, first=len(merged) == 1):
                merged[-1]["end"] = stint["end"]
            else:
                merged.append(stint)
        result[number] = merged
    return result


def _same_set(old: dict, new: dict, first: bool) -> bool:
    """Si el stint sigue con el mismo juego: pasó por boxes sin cambiar neumáticos."""
    if old["compound"] != new["compound"] or new["age"] == 0:
        return False
    extra = new["age"] - (old["age"] + old["end"] - old["start"] + 1)
    # En el primer stint puede contar también la vuelta de formación
    return extra == 0 or (first and extra == 1)


def pit_stops(driver: dict, phases: list[dict]) -> dict[int, tuple[str, str]]:
    """Paradas de un piloto: vuelta en la que entra y compuestos que quita y pone.

    Se deducen de los cambios de neumáticos, porque /pit no tiene todas las
    carreras. Los cambios con bandera roja no cuentan como paradas.
    """
    times = dict(zip(driver["laps"], driver["times"]))

    def stopped(lap: int) -> bool:
        time = times.get(lap)
        if time is not None:
            return time > RED_FLAG_LAP
        return any(
            phase["kind"] == "RED" and phase["start"] < lap and lap - 1 < phase["end"]
            for phase in phases
        )

    stints = driver["stints"]
    return {
        old["end"]: (old["compound"], new["compound"])
        for old, new in zip(stints, stints[1:])
        if not stopped(old["end"]) and not stopped(new["start"])
    }
