"""Stints de neumáticos de cada piloto."""

import pandas as pd


def driver_stints(stints: pd.DataFrame) -> dict[int, list[dict]]:
    """Stints de cada piloto, en orden, por número de piloto."""
    # Un cambio en parrilla o con bandera roja deja un stint sin vueltas
    stints = stints[stints["lap_start"] <= stints["lap_end"]].sort_values("lap_start")
    return {
        number: [
            {
                "compound": row.compound,
                "start": int(row.lap_start),
                "end": int(row.lap_end),
                "age": int(row.tyre_age_at_start),
            }
            for row in rows.itertuples()
        ]
        for number, rows in stints.groupby("driver_number")
    }
