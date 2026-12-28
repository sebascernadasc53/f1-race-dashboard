"""Genera la página estática en site/: python build.py

Para preparar antes el modo reproducción de una carrera: python build.py --replay 2026 Monza
"""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import pandas as pd
from plotly.offline import get_plotlyjs

from f1_dashboard.api import fetch, get_races
from f1_dashboard.charts import (
    gaps_figure,
    pace_figure,
    pit_passes_figure,
    pit_total_figure,
    positions_figure,
    records_figure,
    stewards_figure,
    stints_figure,
    telemetry_figure,
    times_figure,
    weather_figure,
)
from f1_dashboard.fastest import fastest_laps, fastest_table
from f1_dashboard.gaps import lap_ends, lap_gaps, starting_grid
from f1_dashboard.overtake import overtake_lines
from f1_dashboard.pace import lap_times, race_pace
from f1_dashboard.phases import race_phases
from f1_dashboard.pits import pit_passes
from f1_dashboard.replay import build_replay, fetch_circuit
from f1_dashboard.stewards import describe, stewards_decisions
from f1_dashboard.stints import driver_stints, pit_stops
from f1_dashboard.weather import race_weather, rain_periods

ROOT = Path(__file__).parent
RACES = ROOT / "data" / "races"
TELEMETRY = ROOT / "data" / "telemetry"
REPLAYS = ROOT / "data" / "replays"
CIRCUITS = ROOT / "data" / "circuits"
SITE = ROOT / "site"
FIRST_YEAR = 2023  # OpenF1 no tiene datos anteriores
LAST_WITHOUT_PITS = 9094  # OpenF1 no tiene /pit de las primeras carreras de 2023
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
    now = pd.Timestamp.now("UTC")
    years = range(FIRST_YEAR, now.year + 1)
    races = pd.concat([get_races(year) for year in years], ignore_index=True)
    ended = pd.to_datetime(races["date_end"], format="ISO8601", utc=True) < now
    return races.loc[ended & ~races["is_cancelled"], COLUMNS]


def process_race(
    laps: pd.DataFrame,
    intervals: pd.DataFrame,
    positions: pd.DataFrame,
    drivers: pd.DataFrame,
    stints: pd.DataFrame,
    race_control: pd.DataFrame,
    results: pd.DataFrame,
    weather: pd.DataFrame,
    pits: pd.DataFrame,
) -> dict:
    """Datos por vuelta y stints de cada piloto, en orden de llegada, y fases de carrera."""
    ends = lap_ends(laps)
    start = pd.to_datetime(laps["date_start"], format="ISO8601", utc=True).min()
    phases = race_phases(race_control, ends, start)
    times = lap_times(laps, ends, phases)
    gaps = lap_gaps(laps, intervals, positions).merge(times, on=["driver_number", "lap_number"])
    info = drivers.drop_duplicates("driver_number").set_index("driver_number")
    grid = starting_grid(positions, start)
    results = results.set_index("driver_number")
    tyres = driver_stints(stints)
    changes = {number: {stint["end"] for stint in rows[:-1]} for number, rows in tyres.items()}
    passes, excluded = pit_passes(pits, ends, start, phases, race_control, changes)
    result = []

    def identity(number: int) -> dict:
        driver = info.loc[number]
        return {
            "code": driver["name_acronym"],
            "name": driver["full_name"],
            "team": driver["team_name"],
            "colour": driver["team_colour"] or "9A9AA2",
            "grid": grid.get(number),
        }

    for number, rows in gaps.groupby("driver_number"):
        result.append(
            {
                **identity(number),
                "dnf": number in results.index and bool(results.loc[number, "dnf"]),
                "laps": rows["lap_number"].tolist(),
                "gaps": rows["gap"].tolist(),
                "positions": rows["position"].astype(int).tolist(),
                "times": [None if pd.isna(time) else time for time in rows["time"]],
                "neutral": rows.loc[rows["neutral"], "lap_number"].tolist(),
                "stints": tyres.get(number, []),
                "pits": passes.get(number, []),
            }
        )
    # Primero quien completó más vueltas; a igualdad, por posición final
    result.sort(key=lambda d: (-d["laps"][-1], d["positions"][-1]))
    marks = [{key: phase[key] for key in ("kind", "start", "end")} for phase in phases]
    # Pilotos inscritos que no completaron ninguna vuelta
    without_laps = results[~results.index.isin(gaps["driver_number"]) & results.index.isin(info.index)]
    early = [
        {**identity(number), "started": not without_laps.loc[number, "dns"]}
        for number in without_laps.index
    ]
    return {
        "drivers": result,
        "early": early,
        "phases": marks,
        "weather": race_weather(weather, ends, start),
        "stewards": stewards_decisions(
            race_control,
            {driver["code"]: dict(zip(driver["laps"], driver["times"])) for driver in result},
        ),
        "pits": {"available": not pits.empty, "excluded": excluded},
    }


def load_race(session_key: int) -> dict | None:
    """Lee una carrera de data/races/ o la descarga si aún no está.

    Devuelve None si OpenF1 todavía no tiene todos sus datos.
    """
    path = RACES / f"{session_key}.json"
    if not path.exists():
        print(f"Descargando la carrera {session_key}")
        endpoints = (
            "laps",
            "intervals",
            "position",
            "drivers",
            "stints",
            "race_control",
            "session_result",
            "weather",
            "pit",
        )
        tables = {name: fetch(name, session_key=session_key) for name in endpoints}
        missing = [name for name, table in tables.items() if table.empty]
        if session_key <= LAST_WITHOUT_PITS and "pit" in missing:
            missing.remove("pit")
        if missing:
            print(f"Carrera {session_key} omitida, sin datos de: {', '.join(missing)}")
            return None
        race = process_race(*tables.values())
        RACES.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(race, ensure_ascii=False), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def load_fastest(session_key: int, race: dict) -> dict:
    """Lee las vueltas rápidas de data/telemetry/ o las descarga si aún no están."""
    path = TELEMETRY / f"{session_key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    print(f"Descargando la telemetría de la carrera {session_key}")
    drivers = fetch("drivers", session_key=session_key).drop_duplicates("driver_number")
    received = []

    def fetch_car(number: int, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        dates = {"date>": start.isoformat(), "date<": end.isoformat()}
        data = fetch("car_data", session_key=session_key, driver_number=number, **dates)
        received.append(not data.empty)
        return data

    fastest = fastest_laps(
        fetch("laps", session_key=session_key),
        race,
        dict(zip(drivers["driver_number"], drivers["name_acronym"])),
        fetch_car,
    )
    # Si no ha llegado ninguna lectura no se guarda: puede que OpenF1 aún no las haya publicado
    if any(received):
        TELEMETRY.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(fastest, separators=(",", ":")), encoding="utf-8")
    return fastest


def download_replay(year: int, circuit: str) -> None:
    """Descarga las posiciones en pista y el resto de datos del modo reproducción."""
    races = get_races(year)
    names = races[["circuit_short_name", "location"]].apply(lambda column: column.str.casefold())
    found = races[names.eq(circuit.casefold()).any(axis=1) & ~races["is_cancelled"]]
    if found.empty:
        raise SystemExit(f"No hay ninguna carrera en {circuit}. Circuitos: {', '.join(races['circuit_short_name'])}")
    race = found.iloc[0]
    session_key = int(race["session_key"])
    print(f"Descargando el modo reproducción de la carrera {session_key} (un par de minutos)")
    endpoints = (
        "laps",
        "intervals",
        "position",
        "drivers",
        "stints",
        "race_control",
        "session_result",
        "weather",
        "pit",
        "overtakes",
    )
    tables = {name: fetch(name, session_key=session_key) for name in endpoints}
    missing = [name for name, table in tables.items() if table.empty and name not in ("pit", "overtakes")]
    if missing:
        raise SystemExit(f"OpenF1 no tiene datos de: {', '.join(missing)}")
    start = pd.to_datetime(tables["laps"]["date_start"], format="ISO8601", utc=True).min()
    since = {"date>": (start - pd.Timedelta(minutes=2)).isoformat()}
    locations = {
        int(number): fetch("location", session_key=session_key, driver_number=int(number), **since)
        for number in tables["drivers"]["driver_number"].unique()
    }
    if all(data.empty for data in locations.values()):
        raise SystemExit("OpenF1 no tiene las posiciones en pista de esta carrera")
    meeting = fetch("meetings", meeting_key=int(race["meeting_key"])).iloc[0]
    lines = overtake_lines(year, race["circuit_short_name"])
    if year >= 2026 and lines is None:
        print("Sin modo overtake: faltan las líneas de este circuito en f1_dashboard/overtake.py")
    # Trazados propios, para los circuitos que faltan en el servidor al que enlaza OpenF1
    own = CIRCUITS / f"{race['circuit_short_name']}.json"
    shape = json.loads(own.read_text(encoding="utf-8")) if own.exists() else fetch_circuit(meeting["circuit_info_url"])
    replay = build_replay(tables, locations, shape, lines)
    REPLAYS.mkdir(parents=True, exist_ok=True)
    content = json.dumps(replay, ensure_ascii=False, separators=(",", ":"))
    (REPLAYS / f"{session_key}.json").write_text(content, encoding="utf-8")


def write_replays(races: pd.DataFrame) -> None:
    """Copia a site/ el modo reproducción con las carreras que haya en data/replays/."""
    folder = SITE / "replays"
    folder.mkdir(parents=True, exist_ok=True)
    available = []
    for race in races.sort_values("date_start", ascending=False).itertuples():
        path = REPLAYS / f"{race.session_key}.json"
        if not path.exists():
            continue
        shutil.copyfile(path, folder / path.name)
        version = hashlib.sha256(path.read_bytes()).hexdigest()[:8]
        name = f"{race.circuit_short_name} {race.year}"
        available.append({"key": race.session_key, "name": name, "version": version})
    data = json.dumps(available, ensure_ascii=False).replace("<", "\\u003c")
    template = (ROOT / "templates" / "replay.html").read_text(encoding="utf-8")
    (SITE / "replay.html").write_text(template.replace("__REPLAYS__", data), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera la página estática en site/")
    parser.add_argument(
        "--replay", nargs=2, metavar=("AÑO", "CIRCUITO"), help="descarga antes el modo reproducción de esa carrera"
    )
    options = parser.parse_args()
    if options.replay:
        year, circuit = options.replay
        download_replay(int(year), circuit)

    races = finished_races()
    charts = SITE / "charts"
    charts.mkdir(parents=True, exist_ok=True)
    versions = {}
    for session_key in races["session_key"]:
        race = load_race(session_key)
        if race is None:
            continue
        fastest = load_fastest(session_key, race)
        pace = race_pace(race)
        figures = {
            "gaps": gaps_figure(race).to_plotly_json(),
            "stints": stints_figure(race).to_plotly_json(),
            "positions": positions_figure(race).to_plotly_json(),
            "times": times_figure(race).to_plotly_json(),
            "weather": weather_figure(race).to_plotly_json(),
            "pace": pace_figure(race, pace).to_plotly_json(),
            "paceTable": pace,
            "records": records_figure(race, fastest).to_plotly_json(),
            "telemetry": telemetry_figure(race, fastest).to_plotly_json(),
            "fastest": fastest_table(race, fastest),
            "pitTotal": pit_total_figure(race).to_plotly_json(),
            "pitPasses": pit_passes_figure(race).to_plotly_json(),
            "pits": race["pits"]
            | {
                "drivers": [
                    {
                        "code": driver["code"],
                        "passes": driver["pits"],
                        "missing": len(
                            pit_stops(driver, race["phases"]).keys()
                            - {stop["lap"] for stop in driver["pits"]}
                        ),
                    }
                    for driver in race["drivers"]
                ]
            },
            "stewards": stewards_figure(race).to_plotly_json(),
            "decisions": describe(race["stewards"]),
            "phases": race["phases"],
            "rain": rain_periods(race["weather"]),
            "early": [{key: driver[key] for key in ("code", "started")} for driver in race["early"]],
        }
        content = json.dumps(figures)
        (charts / f"{session_key}.json").write_text(content, encoding="utf-8")
        versions[session_key] = hashlib.sha256(content.encode()).hexdigest()[:8]
    # Va en la URL de cada carrera, para que el navegador no use una copia antigua
    races = races.assign(version=races["session_key"].map(versions)).dropna(subset="version")

    # Se escapa "<" para que los datos no puedan cerrar la etiqueta <script>
    data = races.to_json(orient="records").replace("<", "\\u003c")
    template = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    (SITE / "index.html").write_text(template.replace("__RACES__", data), encoding="utf-8")
    (SITE / "plotly.min.js").write_text(get_plotlyjs(), encoding="utf-8")
    write_replays(races)
    print(f"Página generada en site/ con {len(races)} carreras")


if __name__ == "__main__":
    main()
