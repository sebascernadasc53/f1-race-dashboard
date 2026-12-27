"""Genera la página estática en site/: python build.py"""

import hashlib
import json
from pathlib import Path

import pandas as pd
from plotly.offline import get_plotlyjs

from f1_dashboard.api import fetch, get_races
from f1_dashboard.charts import gaps_figure, stints_figure
from f1_dashboard.gaps import lap_gaps
from f1_dashboard.stints import driver_stints

ROOT = Path(__file__).parent
RACES = ROOT / "data" / "races"
SITE = ROOT / "site"
YEARS = [2023, 2024, 2025, 2026]
COLUMNS = [
    "session_key",
    "year",
    "circuit_short_name",
    "location",
    "country_name",
    "date_start",
]


def finished_races() -> pd.DataFrame:
    """Carreras ya disputadas, sin las canceladas."""
    races = pd.concat([get_races(year) for year in YEARS], ignore_index=True)
    ended = pd.to_datetime(races["date_end"], format="ISO8601", utc=True) < pd.Timestamp.now("UTC")
    return races.loc[ended & ~races["is_cancelled"], COLUMNS]


def process_race(
    laps: pd.DataFrame,
    intervals: pd.DataFrame,
    positions: pd.DataFrame,
    drivers: pd.DataFrame,
    stints: pd.DataFrame,
) -> dict:
    """Diferencias por vuelta y stints de cada piloto, en orden de llegada."""
    gaps = lap_gaps(laps, intervals, positions)
    info = drivers.drop_duplicates("driver_number").set_index("driver_number")
    tyres = driver_stints(stints)
    result = []
    for number, rows in gaps.groupby("driver_number"):
        driver = info.loc[number]
        result.append(
            {
                "code": driver["name_acronym"],
                "name": driver["full_name"],
                "team": driver["team_name"],
                "colour": driver["team_colour"] or "9A9AA2",
                "laps": rows["lap_number"].tolist(),
                "gaps": rows["gap"].tolist(),
                "positions": rows["position"].astype(int).tolist(),
                "stints": tyres.get(number, []),
            }
        )
    # Primero quien completó más vueltas; a igualdad, por posición final
    result.sort(key=lambda d: (-d["laps"][-1], d["positions"][-1]))
    return {"drivers": result}


def load_race(session_key: int) -> dict:
    """Lee una carrera de data/races/ o la descarga si aún no está."""
    path = RACES / f"{session_key}.json"
    if not path.exists():
        print(f"Descargando la carrera {session_key}")
        endpoints = ("laps", "intervals", "position", "drivers", "stints")
        race = process_race(*(fetch(name, session_key=session_key) for name in endpoints))
        RACES.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(race, ensure_ascii=False), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    races = finished_races()
    charts = SITE / "charts"
    charts.mkdir(parents=True, exist_ok=True)
    versions = []
    for session_key in races["session_key"]:
        race = load_race(session_key)
        figures = {
            "gaps": gaps_figure(race).to_plotly_json(),
            "stints": stints_figure(race).to_plotly_json(),
        }
        content = json.dumps(figures)
        (charts / f"{session_key}.json").write_text(content, encoding="utf-8")
        versions.append(hashlib.sha256(content.encode()).hexdigest()[:8])
    # Va en la URL de cada carrera, para que el navegador no use una copia antigua
    races = races.assign(version=versions)

    # Se escapa "<" para que los datos no puedan cerrar la etiqueta <script>
    data = races.to_json(orient="records").replace("<", "\\u003c")
    template = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    (SITE / "index.html").write_text(template.replace("__RACES__", data), encoding="utf-8")
    (SITE / "plotly.min.js").write_text(get_plotlyjs(), encoding="utf-8")
    print(f"Página generada en site/ con {len(races)} carreras")


if __name__ == "__main__":
    main()
