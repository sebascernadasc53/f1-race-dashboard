"""Datos de una carrera segundo a segundo, para seguirla mientras se ve repetida.

Todas las horas son segundos desde la salida (0 = se apagan los semáforos).
"""

import math
import re

import numpy as np
import pandas as pd
import requests

from f1_dashboard.gaps import lap_ends
from f1_dashboard.overtake import overtake_mode
from f1_dashboard.phases import race_phases
from f1_dashboard.stewards import DELETED, REINSTATED, describe, stewards_decisions
from f1_dashboard.stints import driver_stints

BEFORE = 30  # segundos de posiciones en pista antes de la salida
AFTER = 60  # y después de que llegue el último
STOPPED = 2  # m/s: por debajo, el coche está parado
RETIRED_STOP = 45  # segundos parado a partir de los cuales es un abandono, no una parada
RESTART_WAIT = 90  # segundos como mucho entre la salida parada y la apertura del pit lane
UNDONE_OVERTAKE = 2  # segundos: si se deshace antes, es ruido de las posiciones
HELD_PLACE = 8  # segundos que dura un cambio de posición para darlo por bueno si OpenF1 no lo explica
SAME_CHANGE = 10  # segundos como mucho entre dos avisos del mismo cambio
SUMMARY_NAMES = 3  # pilotos que más ganan y que más pierden en el resumen de una salida
SHORTEST_LAP = 50  # segundos: ninguna vuelta completa dura menos
STRAGGLERS = 30  # segundos tras el primero que se espera a los demás para resumir una salida
STOPPED_SHOWN = (30, 120)  # segundos, mínimo y máximo, que se señala en el mapa un coche parado
IN_PIT_LANE = 12  # metros: a menos distancia del recorrido de otros por boxes, el coche está en boxes
CHAIN_LENGTH = 4  # adelantamientos seguidos a un mismo piloto que se cuentan como uno
CHAIN_GAP = 3  # segundos como mucho entre ellos
PIT_EXIT_MARGIN = 5  # segundos que tarda en actualizarse la posición tras salir de boxes
PROFILE_LAPS = 5  # vueltas rápidas con las que se calcula el tiempo en cada punto de la pista
PROFILE_POINTS = 200
INVESTIGATION = re.compile(
    r"^FIA STEWARDS: .*INCIDENT INVOLVING CARS? (?P<cars>.+?) "
    r"(?P<status>UNDER INVESTIGATION|REVIEWED|NO FURTHER|WILL BE INVESTIGATED)"
)
TIME_OF_DAY = re.compile(r"\((\d\d:\d\d:\d\d)\)$")
STEWARDS_MESSAGES = ("FIA STEWARDS", "TRACK LIMITS", "REINSTATED", "BLACK AND WHITE")
PHASE_NAMES = {"SC": "Safety car en pista", "VSC": "Safety car virtual", "RED": "Bandera roja"}


def fetch_circuit(url: str) -> dict:
    """Trazado con curvas y sectores de comisarios (el enlace lo da OpenF1 en /meetings)."""
    # El servidor rechaza el User-Agent por defecto de requests
    response = requests.get(url, headers={"User-Agent": "race-replay/1.0"}, timeout=60)
    response.raise_for_status()
    return response.json()


class Track:
    """Trazado en metros, para situar los coches a lo largo de la vuelta."""

    def __init__(self, circuit: dict):
        # Las coordenadas vienen en decímetros
        x = np.array([*circuit["x"], circuit["x"][0]], float) / 10
        y = np.array([*circuit["y"], circuit["y"][0]], float) / 10
        metres = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
        self.length = float(metres[-1])
        self.metres = np.linspace(0, self.length, int(self.length // 5), endpoint=False)
        self.x = np.interp(self.metres, metres, x)
        self.y = np.interp(self.metres, metres, y)

    def locate(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Metros desde la meta del punto del trazado más cercano a cada posición."""
        distance = (self.x - np.asarray(x)[:, None]) ** 2 + (self.y - np.asarray(y)[:, None]) ** 2
        return self.metres[distance.argmin(axis=1)]


def build_replay(
    tables: dict[str, pd.DataFrame],
    locations: dict[int, pd.DataFrame],
    circuit: dict,
    overtake_lines: tuple[int, int, int] | None = None,
) -> dict:
    """`tables` son los endpoints de OpenF1 por nombre; `locations`, /location por piloto.

    `overtake_lines` son las líneas del modo overtake; sin ellas no se calcula.
    """
    laps = tables["laps"]
    start = pd.to_datetime(laps["date_start"], format="ISO8601", utc=True).min()

    def seconds(dates: pd.Series) -> pd.Series:
        dates = pd.to_datetime(dates, format="ISO8601", utc=True)
        return (dates - start).dt.total_seconds()

    race_control = tables["race_control"].assign(t=seconds(tables["race_control"]["date"])).sort_values("t")
    race_control["message"] = race_control["message"].fillna("").str.split().str.join(" ")
    drivers = tables["drivers"].drop_duplicates("driver_number").set_index("driver_number")
    codes = drivers["name_acronym"].to_dict()
    results = tables["session_result"].set_index("driver_number")

    ends = lap_ends(laps)
    phases = [
        {"kind": phase["kind"], "from": phase["from"] - start.timestamp(), "to": phase["to"] - start.timestamp()}
        for phase in race_phases(race_control, ends, start)
    ]
    laps = laps.merge(ends, on=["driver_number", "lap_number"], how="left").assign(
        start=lambda rows: seconds(rows["date_start"]), end=lambda rows: seconds(rows["end"])
    )
    laps = laps[laps["driver_number"].isin(codes)].sort_values(["driver_number", "lap_number"])
    finish = race_control.loc[race_control["message"] == "CHEQUERED FLAG", "t"]
    finish = float(finish.iloc[-1]) if len(finish) else float(laps["end"].max())
    end = math.ceil(laps["end"].max()) + AFTER

    locations = {
        number: data.assign(t=seconds(data["date"]))
        for number, data in locations.items()
        if number in codes and not data.empty
    }
    paths = {number: _path(data, end) for number, data in locations.items()}
    _mark_restarts(phases, race_control, paths)

    deletions = _deletions(race_control, laps, codes)
    lap_rows = _laps(laps, deletions, codes)
    pits = _pits(tables["pit"], seconds, phases)
    out = _retirements(laps, results, paths)
    tyres = _tyres(tables["stints"], laps, pits)
    track = Track(circuit)
    _pit_retirements(pits, out, paths, track)
    overtake = None
    if overtake_lines:
        overtake = overtake_mode(locations, track, overtake_lines, race_control, pits, out)
    positions = tables["position"].assign(t=seconds(tables["position"]["date"])).sort_values("t")
    intervals = tables["intervals"].assign(t=seconds(tables["intervals"]["date"])).sort_values("t")

    places = {
        number: _readings(positions[positions["driver_number"] == number], ["position"]) for number in codes
    }
    sectors = _sector_flags(race_control)
    shape = _circuit(circuit, track)

    result = []
    for number, driver in drivers.iterrows():
        code = driver["name_acronym"]
        rows = lap_rows.get(code, [])
        result.append(
            {
                "code": code,
                "name": driver["full_name"],
                "team": driver["team_name"],
                "colour": driver["team_colour"] or "9A9AA2",
                "positions": places[number],
                "gaps": _readings(
                    intervals[intervals["driver_number"] == number], ["gap_to_leader", "interval"]
                ),
                "laps": rows,
                "tyres": tyres.get(number, []),
                "pits": [[pit["in"], pit["out"]] for pit in pits.get(number, [])],
                "out": out.get(number),
                "stopped": _stopped(number, out, pits, paths, track, shape["sectors"], sectors),
                "overtake": None
                if overtake is None
                else [[round(since, 1), round(min(until, end), 1)] for since, until in overtake.get(number, [])],
                "finish": next((row["end"] for row in rows if row["end"] and row["end"] >= finish - 1), None),
                "path": _encode(paths.get(number)),
            }
        )

    stewards = _stewards(race_control, lap_rows)
    messages = race_control[(race_control["t"] >= 0) & (race_control["flag"] != "BLUE")]
    return {
        "laps": int(laps["lap_number"].max()),
        "end": end,
        "finish": round(finish, 1),
        "pathStart": -BEFORE,
        "drivers": result,
        "phases": [
            {key: round(value, 1) if isinstance(value, float) else value for key, value in phase.items()}
            for phase in phases
        ],
        "sectors": sectors,
        "messages": [
            {
                "t": round(row.t, 1),
                "text": row.message,
                "flag": row.flag if isinstance(row.flag, str) else None,
            }
            for row in messages.itertuples()
        ],
        "stewards": stewards,
        "weather": _weather(tables["weather"].assign(t=seconds(tables["weather"]["date"]))),
        "events": _events(
            tables.get("overtakes", pd.DataFrame()), seconds, codes, lap_rows, deletions, pits, tyres, out,
            phases, stewards, finish, places,
        ),
        "circuit": shape | {"profile": _profile(laps, paths, track, phases)},
    }


def _path(data: pd.DataFrame, end: float) -> np.ndarray:
    """Posición en metros en cada segundo, desde BEFORE segundos antes de la salida."""
    data = data[(data["x"] != 0) | (data["y"] != 0)].drop_duplicates("t").sort_values("t")
    times = np.arange(-BEFORE, end + 1)
    if data.empty:
        return np.zeros((0, 2))
    return np.column_stack([np.interp(times, data["t"], data[axis] / 10) for axis in ("x", "y")])


def _encode(path: np.ndarray | None) -> list[list[int]]:
    """Coordenadas como diferencias con el segundo anterior: ocupa la mitad."""
    if path is None or not len(path):
        return [[], []]
    return [np.diff(np.round(path[:, axis]).astype(int), prepend=0).tolist() for axis in (0, 1)]


def _speeds(path: np.ndarray) -> np.ndarray:
    return np.hypot(*np.diff(path, axis=0).T)


def _mark_restarts(phases: list[dict], race_control: pd.DataFrame, paths: dict[int, np.ndarray]) -> None:
    """Añade a las banderas rojas cuándo se vuelve a competir (`green`).

    Al reanudarse la sesión aún queda al menos una vuelta detrás del safety car.
    """
    for phase in phases:
        if phase["kind"] != "RED":
            continue
        after = race_control[race_control["t"].between(phase["to"], phase["to"] + 900)]
        rolling = after.loc[after["message"] == "ROLLING START", "t"]
        opened = after.loc[after["message"] == "PIT EXIT OPEN", "t"]
        phase["green"] = phase["to"]
        if len(rolling):
            phase["green"] = float(rolling.iloc[0])
        elif len(opened):
            # Salida parada: el último segundo en que la mayoría está quieta
            phase["green"] = float(opened.iloc[0])
            first = max(int(phase["green"] - RESTART_WAIT + BEFORE), 0)
            last = int(phase["green"] + BEFORE)
            speeds = [_speeds(path)[first:last] for path in paths.values() if len(path)]
            if speeds:
                still = np.flatnonzero(np.median(speeds, axis=0) < STOPPED)
                if len(still):
                    phase["green"] = float(first + still[-1] + 1 - BEFORE)


def _deletions(race_control: pd.DataFrame, laps: pd.DataFrame, codes: dict[int, str]) -> dict:
    """Vueltas anuladas por límites de pista: hora del aviso, por piloto y vuelta."""
    times = {
        (codes[lap.driver_number], round(lap.lap_duration, 3)): int(lap.lap_number)
        for lap in laps.dropna(subset="lap_duration").itertuples()
    }

    def key(match: re.Match) -> tuple[str, int | None]:
        if match["lap"]:
            return match["code"], int(match["lap"])
        if match["time"]:
            minutes, rest = match["time"].split(":")
            return match["code"], times.get((match["code"], round(int(minutes) * 60 + float(rest), 3)))
        return match["code"], None

    result = {}
    for row in race_control.itertuples():
        if match := DELETED.match(row.message):
            result.setdefault(key(match), round(row.t, 1))
        elif match := REINSTATED.match(row.message):
            result.pop(key(match), None)
    return result


def _laps(laps: pd.DataFrame, deletions: dict, codes: dict[int, str]) -> dict[str, list[dict]]:
    """Vueltas de cada piloto. `mark` indica si al acabarla era la mejor de carrera o suya."""

    def number(value: float, digits: int) -> float | None:
        return None if pd.isna(value) else round(float(value), digits)

    result = {}
    for lap in laps.itertuples():
        code = codes[lap.driver_number]
        result.setdefault(code, []).append(
            {
                "lap": int(lap.lap_number),
                "start": number(lap.start, 1),
                "end": number(lap.end, 3),
                "time": number(lap.lap_duration, 3),
                "deleted": deletions.get((code, int(lap.lap_number))),
                "mark": None,
            }
        )
    done = []
    timed = [(row["end"], code, row) for code, rows in result.items() for row in rows if row["end"] and row["time"]]
    for finished, code, row in sorted(timed, key=lambda item: item[0]):
        # Solo cuentan las que en ese momento no estaban anuladas
        valid = [(c, r["time"]) for c, r in done if not r["deleted"] or r["deleted"] > finished]
        if row["time"] < min((time for _, time in valid), default=math.inf):
            row["mark"] = "race"
        elif row["time"] < min((time for c, time in valid if c == code), default=math.inf):
            row["mark"] = "own"
        done.append((code, row))
    return result


def _pits(pits: pd.DataFrame, seconds, phases: list[dict]) -> dict[int, list[dict]]:
    """Entrada y salida del pit lane en cada paso, y si coincidió con bandera roja."""
    result = {}
    if pits.empty:
        return result
    pits = pits.assign(t=seconds(pits["date"])).dropna(subset=["t", "lane_duration"]).sort_values("t")
    for row in pits[pits["t"] > 0].itertuples():
        entry = row.t - row.lane_duration
        result.setdefault(row.driver_number, []).append(
            {
                "in": round(entry, 1),
                "out": round(row.t, 1),
                "stop": None if pd.isna(row.stop_duration) else round(row.stop_duration, 1),
                "red": any(p["kind"] == "RED" and entry < p["to"] and row.t > p["from"] for p in phases),
            }
        )
    return result


def _retirements(laps: pd.DataFrame, results: pd.DataFrame, paths: dict[int, np.ndarray]) -> dict[int, float]:
    """Momento en que se para cada piloto que abandona."""
    result = {}
    for number in results.index[results["dnf"] | results["dns"]]:
        rows = laps[laps["driver_number"] == number]
        if rows.empty or number not in paths or not len(paths[number]):
            result[int(number)] = 0.0
            continue
        last = float(rows["start"].max())
        still = _speeds(paths[number]) < STOPPED
        run = 0
        for index in range(max(int(last) + BEFORE, 0), len(still)):
            run = run + 1 if still[index] else 0
            if run == RETIRED_STOP:
                result[int(number)] = float(index - RETIRED_STOP + 1 - BEFORE)
                break
        else:
            result[int(number)] = round(float(rows["end"].max() if rows["end"].notna().any() else last), 1)
    return result


def _pit_retirements(pits: dict, out: dict[int, float], paths: dict[int, np.ndarray], track: Track) -> None:
    """Añade la entrada en boxes de quien se retira allí: OpenF1 solo da los pasos con salida."""
    passes = [
        (paths[number][round(pit["in"]) + BEFORE : round(pit["out"]) + BEFORE + 1])
        for number, rows in pits.items()
        if number in paths
        for pit in rows
        if pit["out"] - pit["in"] < 120
    ]
    passes = [path for path in passes if len(path)]
    if not passes:
        return
    lane = np.concatenate(passes)
    entry = np.median([path[0] for path in passes], axis=0)
    for number, t in out.items():
        path = paths.get(number)
        if t <= 0 or path is None or not len(path):
            continue
        stop = path[round(t) + BEFORE]
        to_lane = np.hypot(*(lane - stop).T).min()
        to_track = np.hypot(track.x - stop[0], track.y - stop[1]).min()
        if to_lane > IN_PIT_LANE or to_track < to_lane:
            continue
        # Entró la última vez que pasó por donde empieza el pit lane
        since = max(round(t) - 90, 0)
        approach = path[since + BEFORE : round(t) + BEFORE + 1]
        entered = since + int(np.hypot(*(approach - entry).T).argmin())
        if not any(pit["in"] <= t <= pit["out"] for pit in pits.get(number, [])):
            pits.setdefault(number, []).append(
                {"in": float(entered), "out": t + 10, "stop": None, "red": False, "retired": True}
            )


def _stopped(number, out, pits, paths, track, marshal_sectors, flags) -> list[float] | None:
    """Desde cuándo y hasta cuándo se señala en el mapa a quien se queda parado en la pista.

    Hasta que se retira la bandera amarilla de su sector, dentro de unos límites.
    """
    t = out.get(number)
    path = paths.get(number)
    if not t or path is None or not len(path) or any(pit.get("retired") for pit in pits.get(number, [])):
        return None
    shortest, longest = STOPPED_SHOWN
    until = t + shortest
    x, y = path[round(t) + BEFORE]
    metres = track.locate(np.array([x]), np.array([y]))[0]
    if marshal_sectors:
        starts = sorted(marshal_sectors, key=lambda sector: sector["from"])
        sector = next((s for s in reversed(starts) if s["from"] <= metres), starts[-1])["number"]
        yellow = False
        for change in flags:
            if change["t"] > t + longest:
                break
            if change["sector"] in (sector, None):
                if yellow and change["kind"] == "clear" and change["t"] > until:
                    until = change["t"]
                yellow = change["kind"] in ("yellow", "double")
        if yellow:
            until = t + longest
    return [t, round(until, 1)]


def _tyres(stints: pd.DataFrame, laps: pd.DataFrame, pits: dict[int, list[dict]]) -> dict[int, list[dict]]:
    """Neumáticos de cada piloto y desde cuándo los lleva."""
    result = {}
    for number, rows in driver_stints(stints).items():
        own = laps[laps["driver_number"] == number].set_index("lap_number")
        for index, stint in enumerate(rows):
            time = None
            if index and stint["start"] in own.index:
                time = own.loc[stint["start"], "start"]
                before = own["start"].get(stint["start"] - 1, time)
                after = own.loc[stint["start"], "end"]
                after = math.inf if pd.isna(after) else after
                # El cambio se ve al salir de boxes, no al empezar la vuelta
                time = next((p["out"] for p in pits.get(number, []) if before <= p["out"] <= after), time)
            if index and (time is None or pd.isna(time)):
                continue
            result.setdefault(number, []).append(
                {
                    "t": round(float(time), 1) if index else -BEFORE,
                    "compound": stint["compound"] if isinstance(stint["compound"], str) else "UNKNOWN",
                    "age": stint["age"],
                    "lap": stint["start"],
                }
            )
    return result


def _readings(rows: pd.DataFrame, columns: list[str]) -> list[list]:
    """Lecturas como [hora, valores...], sin repetir y con solo la última antes de la salida."""
    result = []
    for t, *values in rows[["t", *columns]].itertuples(index=False):
        values = [
            value if isinstance(value, str) else None if pd.isna(value) else round(float(value), 3)
            for value in values
        ]
        values = [int(v) if isinstance(v, float) and v.is_integer() else v for v in values]
        if t <= 0:
            result = [[-BEFORE, *values]]
        elif not result or result[-1][1:] != values:
            result.append([round(t, 1), *values])
    return result


def _sector_flags(race_control: pd.DataFrame) -> list[dict]:
    """Cambios de bandera por sector de comisarios; `sector` nulo es toda la pista."""
    result = []
    for row in race_control.itertuples():
        kind = None
        sector = None if pd.isna(row.sector) else int(row.sector)
        if slippery := re.match(r"TRACK SURFACE SLIPPERY IN TRACK SECTOR (\d+)", row.message):
            kind, sector = "slippery", int(slippery[1])
        elif row.flag in ("YELLOW", "DOUBLE YELLOW") and sector:
            kind = "double" if row.flag == "DOUBLE YELLOW" else "yellow"
        elif row.flag in ("CLEAR", "GREEN") and (sector or row.scope == "Track"):
            kind = "clear"
        if kind:
            result.append({"t": round(row.t, 1), "sector": sector, "kind": kind})
    return result


def _stewards(race_control: pd.DataFrame, lap_rows: dict[str, list[dict]]) -> list[dict]:
    """Sanciones, advertencias, límites e investigaciones abiertas tras cada mensaje que las cambia."""
    lap_times = {code: {row["lap"]: row["time"] for row in rows} for code, rows in lap_rows.items()}
    result = []
    previous = None
    investigations = {}
    for index, row in enumerate(race_control.itertuples(), 1):
        if not any(text in row.message for text in STEWARDS_MESSAGES):
            continue
        incident = TIME_OF_DAY.search(row.message)
        reason = re.sub(r"\s*\([\d:]+\)$", "", row.message.partition(" - ")[2])
        cars = re.findall(r"\(([A-Z]{3})\)", row.message)
        match = INVESTIGATION.match(row.message)
        if match and match["status"] == "UNDER INVESTIGATION":
            investigations[incident[1] if incident else reason] = (cars, reason)
        elif row.message.startswith("FIA STEWARDS") or row.message.startswith("BLACK AND WHITE"):
            # La decisión no siempre repite la hora del incidente: entonces vale el motivo
            for key, (involved, why) in list(investigations.items()):
                if (incident and key == incident[1]) or (
                    not incident and set(cars) & set(involved) and why == reason
                ):
                    del investigations[key]
        state = describe(stewards_decisions(race_control.iloc[:index], lap_times))
        limits = {}
        for limit in state["limits"]:
            limits[limit["code"]] = limits.get(limit["code"], 0) + 1
        state = {
            "penalties": [
                {key: item[key] for key in ("code", "kind", "seconds", "label", "reason", "served")}
                for item in state["penalties"]
            ],
            "warnings": [{"code": item["code"], "reason": item["reason"]} for item in state["warnings"]],
            "limits": limits,
            "investigated": sorted({code for involved, _ in investigations.values() for code in involved}),
        }
        if state != previous:
            result.append({"t": round(row.t, 1), **state})
            previous = state
    return result


def _weather(weather: pd.DataFrame) -> list[dict]:
    weather = weather.sort_values("t")
    before = weather[weather["t"] <= 0].tail(1)
    return [
        {
            "t": round(row.t),
            "air": row.air_temperature,
            # 0 °C en pista es un fallo del sensor
            "track": row.track_temperature if row.track_temperature > 0 else None,
            "humidity": row.humidity,
            "wind": round(row.wind_speed * 3.6),
            "from": int(row.wind_direction),
            "rain": bool(row.rainfall > 0),
        }
        for row in pd.concat([before, weather[weather["t"] > 0]]).itertuples()
    ]


def _place(places: dict[int, list[list]], number: int, t: float) -> int | None:
    """Posición de un piloto en un instante."""
    return next((place for since, place in reversed(places.get(number, [])) if since <= t), None)


def _place_changes(places: dict[int, list[list]], until: float) -> list[tuple]:
    """Cambios de orden entre dos pilotos que duran, como (hora, gana, pierde, posición)."""
    times = np.arange(0, int(until) + 1)
    order = {}
    for number, readings in places.items():
        if readings:
            since = np.array([reading[0] for reading in readings])
            values = np.array([reading[1] for reading in readings])
            order[number] = values[np.maximum(np.searchsorted(since, times, side="right") - 1, 0)]
    result = []
    for a, ahead in order.items():
        for b, behind in order.items():
            if a == b:
                continue
            leads = ahead < behind
            for t in np.flatnonzero(leads[1:] & ~leads[:-1]) + 1:
                if leads[t : t + HELD_PLACE].all() and not leads[max(t - HELD_PLACE, 0) : t].any():
                    result.append((float(t), a, b, int(ahead[t])))
    return result


def _overtakes(overtakes: pd.DataFrame, seconds, codes, pits, out, phases, finish, places, starts) -> list[dict]:
    """Cambios de posición en pista: sin paradas, abandonos ni los que se deshacen al momento.

    Los que se deben a una parada se cuentan al salir de boxes, y los de las salidas (`starts`), resumidos.
    """
    rows = []
    if not overtakes.empty:
        rows = [
            (t, int(a), int(b), int(position))
            for t, a, b, position in zip(
                seconds(overtakes["date"]),
                overtakes["overtaking_driver_number"],
                overtakes["overtaken_driver_number"],
                overtakes["position"],
            )
            if a in codes and b in codes
        ]

    def within(t: float, kinds: tuple) -> bool:
        return any(p["kind"] in kinds and p["from"] <= t <= p.get("green", p["to"]) for p in phases)

    def in_pits(number: int, t: float) -> bool:
        return any(pit["in"] <= t <= pit["out"] + PIT_EXIT_MARGIN for pit in pits.get(number, []))

    def valid(row: tuple) -> bool:
        t, a, b, _ = row
        return (
            0 < t <= finish + 120
            # Un segundo de margen: las posiciones se miran segundo a segundo
            and not any(since <= t <= until + 1 for _, since, until in starts)
            and not within(t, ("RED",))
            and not in_pits(a, t)
            and not in_pits(b, t)
            and not (b in out and t >= out[b] - RETIRED_STOP)
        )

    held = _place_changes(places, finish)
    kept = []
    for row in sorted(row for row in rows if valid(row) and not within(row[0], ("SC", "VSC"))):
        t, a, b, _ = row
        undone = next(
            (k for k in reversed(kept) if t - k[0] <= UNDONE_OVERTAKE and k[1] == b and k[2] == a), None
        )
        if undone:
            kept.remove(undone)
        else:
            kept.append(row)
    # OpenF1 no da todos los cambios: el resto sale de las propias posiciones
    kept += [
        row
        for row in held
        if valid(row) and not any(abs(row[0] - k[0]) <= SAME_CHANGE and row[1:3] == k[1:3] for k in kept)
    ]
    neutral = [row for row in kept if within(row[0], ("SC", "VSC"))]
    return _group_overtakes(sorted(row for row in kept if row not in neutral), codes) + [
        {"t": t, "kind": "overtake", "code": codes[a], "text": f"gana la posición a {codes[b]} y es P{position}"}
        for t, a, b, position in neutral
    ]


def _starts(lap_rows: dict[str, list[dict]], phases: list[dict]) -> list[tuple[str, float, float]]:
    """Primera vuelta tras la salida y tras cada bandera roja, como (nombre, desde, hasta)."""
    begins = [("Primera vuelta", 0.0)]
    begins += [("Reanudación", phase["green"]) for phase in phases if "green" in phase]
    result = []
    for title, since in begins:
        # Vuelta en la que se da la salida: la que acaba primero con tiempo de haberla recorrido
        ends = [
            next((row["end"] for row in rows if row["end"] and row["end"] > since + SHORTEST_LAP), None)
            for rows in lap_rows.values()
        ]
        ends = [end for end in ends if end]
        if ends:
            # Quien tarda mucho más ha tenido un problema: no se le espera
            limit = min(ends) + STRAGGLERS
            result.append((title, since, max(end for end in ends if end <= limit)))
    return result


def _start_summary(places, codes, out, title: str, since: float, until: float) -> list[dict]:
    """Quiénes ganan y pierden más posiciones en la primera vuelta tras una salida."""
    changes = []
    for number, code in codes.items():
        before, after = _place(places, number, since), _place(places, number, until)
        if before and after and before != after and not (number in out and out[number] <= until):
            changes.append((before - after, code, after))
    events = []
    for verb, sign in (("ganan", 1), ("pierden", -1)):
        best = sorted((c for c in changes if c[0] * sign > 0), key=lambda c: (-abs(c[0]), c[2]))[:SUMMARY_NAMES]
        if best:
            names = ", ".join(f"{code} {'+' if n > 0 else '−'}{abs(n)} (P{place})" for n, code, place in best)
            text = f"{title}, los que más {verb}: {names}"
            events.append({"t": until, "kind": "overtake", "code": None, "text": text})
    return events


def _new_leaders(places, codes, overtakes: list[dict], phases, finish: float) -> list[dict]:
    """Cambios de líder que no se ven ya como adelantamiento."""
    changes = {}
    for t, a, _, place in _place_changes(places, finish):
        if place == 1 and not any(p["kind"] == "RED" and p["from"] <= t <= p["green"] for p in phases):
            changes[t] = codes[a]
    return [
        {"t": t, "kind": "race", "code": code, "text": "es el nuevo líder"}
        for t, code in changes.items()
        if not any(
            e["code"] == code and e["text"].endswith("es P1") and abs(e["t"] - t) <= SAME_CHANGE for e in overtakes
        )
    ]


def _group_overtakes(rows: list[tuple], codes: dict[int, str]) -> list[dict]:
    """Reúne en un solo evento los cambios seguidos de un piloto que pierde o gana muchas posiciones."""
    events = []
    # Primero quien es adelantado por muchos (se ha quedado parado) y luego quien adelanta a muchos
    for loser in (True, False):
        chains = {}
        for row in rows:
            chain = chains.setdefault(row[2] if loser else row[1], [[]])
            if chain[-1] and row[0] - chain[-1][-1][0] > (CHAIN_GAP if loser else 0.5):
                chain.append([])
            chain[-1].append(row)
        for number, groups in chains.items():
            for group in groups:
                if len(group) < CHAIN_LENGTH:
                    continue
                rows = [row for row in rows if row not in group]
                places = [row[3] for row in group]
                # `position` es la de quien adelanta: el adelantado queda justo detrás
                verb, place = ("pierde", max(places) + 1) if loser else ("gana", min(places))
                text = f"{verb} {len(group)} posiciones y es P{place}"
                events.append({"t": group[-1][0], "kind": "overtake", "code": codes[number], "text": text})
    return events + [
        {"t": t, "kind": "overtake", "code": codes[a], "text": f"adelanta a {codes[b]} y es P{position}"}
        for t, a, b, position in rows
    ]


def _events(overtakes, seconds, codes, lap_rows, deletions, pits, tyres, out, phases, stewards, finish, places):
    names = {"SOFT": "blandos", "MEDIUM": "medios", "HARD": "duros", "INTERMEDIATE": "intermedios", "WET": "de lluvia"}
    # Tras una salida hay demasiados cambios: solo se resumen al acabar la vuelta
    starts = _starts(lap_rows, phases)
    events = _overtakes(overtakes, seconds, codes, pits, out, phases, finish, places, starts)
    events += _new_leaders(places, codes, events, phases, finish)
    for start in starts:
        events += _start_summary(places, codes, out, *start)
    events.append({"t": 0, "kind": "race", "code": None, "text": "¡Salida!"})
    events.append({"t": finish, "kind": "race", "code": None, "text": "Bandera a cuadros"})

    for code, rows in lap_rows.items():
        for row in rows:
            # La primera vuelta siempre sería vuelta rápida
            if row["mark"] == "race" and row["lap"] > 1:
                minutes, rest = divmod(row["time"], 60)
                text = f"vuelta rápida: {int(minutes)}:{rest:06.3f}"
                events.append({"t": row["end"], "kind": "fastest", "code": code, "text": text})
            if row["mark"] == "race" and row["deleted"]:
                text = f"pierde la vuelta rápida de la vuelta {row['lap']}: límites de pista"
                events.append({"t": row["deleted"], "kind": "fastest", "code": code, "text": text})

    for number, passes in pits.items():
        if number not in codes:
            continue
        for pit in passes:
            if pit["red"]:
                continue
            events.append({"t": pit["in"], "kind": "pit", "code": codes[number], "text": "entra en boxes"})
            if pit.get("retired"):
                continue
            tyre = next((t for t in tyres.get(number, [])[1:] if t["t"] == pit["out"]), None)
            before = _place(places, number, pit["in"])
            after = _place(places, number, pit["out"] + PIT_EXIT_MARGIN)
            parts = ["sale de boxes"]
            if before and after:
                parts.append(f" y pasa de P{before} a P{after}" if before != after else f" y sigue P{after}")
            if tyre:
                used = "usados" if tyre["age"] else "nuevos"
                parts.append(f", con {names.get(tyre['compound'], 'neumáticos')} {used}")
            parts.append(f" ({pit['out'] - pit['in']:.1f} s".replace(".", ","))
            if pit["stop"]:
                parts.append(f", parado {pit['stop']} s".replace(".", ","))
            parts.append(")")
            events.append({"t": pit["out"], "kind": "pit", "code": codes[number], "text": "".join(parts)})

    for number, t in out.items():
        if number in codes:
            text = "se retira en boxes" if any(p.get("retired") for p in pits.get(number, [])) else "se retira"
            events.append({"t": t + 10, "kind": "out", "code": codes[number], "text": text})

    for phase in phases:
        events.append({"t": phase["from"], "kind": "race", "code": None, "text": PHASE_NAMES[phase["kind"]]})
        if "green" in phase:
            events.append({"t": phase["green"], "kind": "race", "code": None, "text": "Se reanuda la carrera"})
        elif not any(phase["from"] < other["from"] <= phase["to"] + 1 for other in phases):
            events.append({"t": phase["to"], "kind": "race", "code": None, "text": "Pista libre"})

    seen = {"penalties": 0, "warnings": 0}
    for state in stewards:
        for key, kind in (("penalties", "penalty"), ("warnings", "penalty")):
            for item in state[key][seen[key] :]:
                label = item.get("label", "Bandera blanca y negra")
                events.append(
                    {"t": state["t"], "kind": kind, "code": item["code"], "text": f"{label}: {item['reason']}"}
                )
            seen[key] = len(state[key])
    return [
        event | {"t": round(float(event["t"]), 1)} for event in sorted(events, key=lambda event: event["t"])
    ]


def _circuit(circuit: dict, track: Track) -> dict:
    """Trazado en metros, curvas, y metro en que empieza cada sector de comisarios."""

    def point(item: dict) -> list[int]:
        return [round(item["trackPosition"]["x"] / 10), round(item["trackPosition"]["y"] / 10)]

    sectors = circuit.get("marshalSectors", [])
    places = np.array([point(item) for item in sectors], float).reshape(-1, 2)
    return {
        "rotation": circuit["rotation"],
        "length": round(track.length),
        "x": np.round(track.x, 1).tolist(),
        "y": np.round(track.y, 1).tolist(),
        "corners": [
            {"label": f"{item['number']}{item.get('letter') or ''}", "at": point(item)}
            for item in circuit.get("corners", [])
        ],
        "sectors": [
            {"number": item["number"], "from": round(metres)}
            for item, metres in zip(sectors, track.locate(places[:, 0], places[:, 1]))
        ],
    }


def _profile(laps: pd.DataFrame, paths: dict[int, np.ndarray], track: Track, phases: list[dict]) -> list[float]:
    """Segundos desde la meta en puntos equidistantes del trazado, a ritmo de carrera.

    Sirve para que las distancias del esquema circular sean tiempo y no metros.
    """
    grid = np.linspace(0, track.length, PROFILE_POINTS + 1)
    best = laps.dropna(subset=["lap_duration", "start"]).sort_values("lap_duration")
    best = best[best["driver_number"].isin(paths)].drop_duplicates("driver_number").head(PROFILE_LAPS)
    profiles = []
    for lap in best.itertuples():
        path = paths[lap.driver_number]
        times = np.arange(lap.start, lap.start + lap.lap_duration, 0.5)
        x, y = (np.interp(times + BEFORE, np.arange(len(path)), path[:, axis]) for axis in (0, 1))
        metres = track.locate(x, y)
        metres = np.unwrap(metres, period=track.length)
        metres = np.maximum.accumulate(metres - round(metres[0] / track.length) * track.length)
        elapsed = np.interp(grid, metres, times - lap.start)
        profiles.append(elapsed / elapsed[-1] * lap.lap_duration if elapsed[-1] else elapsed)
    if not profiles:
        return [0.0, 90.0]
    mean = np.mean(profiles, axis=0)
    return np.round(mean - mean[0], 2).tolist()
