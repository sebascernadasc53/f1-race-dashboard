"""Genera la página estática en site/: python build.py"""

from pathlib import Path

import pandas as pd

from f1_dashboard.api import get_races

ROOT = Path(__file__).parent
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


def main() -> None:
    races = finished_races()
    # Se escapa "<" para que los datos no puedan cerrar la etiqueta <script>
    data = races.to_json(orient="records").replace("<", "\\u003c")
    template = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")

    site = ROOT / "site"
    site.mkdir(exist_ok=True)
    (site / "index.html").write_text(template.replace("__RACES__", data), encoding="utf-8")
    print(f"site/index.html generado con {len(races)} carreras")


if __name__ == "__main__":
    main()
