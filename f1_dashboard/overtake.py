"""Modo overtake (2026): quién lo tiene disponible en cada momento.

OpenF1 no lo publica. Se deduce con la regla del reglamento (artículo B7.2.3): lo tiene
desde la línea de activación quien pasó por la de detección a menos de un segundo de
otro coche, y lo pierde en la siguiente activación si ya no iba tan cerca.
"""

import re

import numpy as np
import pandas as pd

DETECTION_GAP = 1.0  # segundos, el mismo en todos los circuitos
NEARBY = 400  # metros alrededor de cada línea en los que se buscan los pasos
MAX_READING_GAP = 2  # segundos sin lecturas a partir de los cuales no se calcula el paso
ENABLED_MARGIN = 2  # segundos: el aviso se envía justo al pasar el líder por la detección

# Metro de detección, metro de activación y longitud oficial del circuito, según el documento
# "Power Unit Information" que publica la FIA en cada carrera de 2026:
# https://api.fia.com/system/files/decision-document/2026_italian_grand_prix_-_power_unit_information.pdf
# Faltan Zandvoort (sin documento) y Madring (publicado sin las líneas).
LINES = {
    "Melbourne": (4650, 4713, 5278),
    "Shanghai": (5130, 5250, 5451),
    "Suzuka": (5480, 5562, 5807),
    "Miami": (4908, 5057, 5412),
    "Montreal": (3870, 3982, 4361),
    "Monte Carlo": (2805, 2950, 3337),
    "Catalunya": (4047, 4271, 4657),
    "Spielberg": (3936, 4088, 4236),
    "Silverstone": (5560, 5631, 5891),
    "Spa-Francorchamps": (6745, 6885, 7004),
    "Hungaroring": (3974, 4121, 4381),
    "Monza": (5050, 5249, 5793),
    "Baku": (4177, 4270, 6003),
    "Kuala Lumpur": (5110, 5160, 5543),
    "Singapore": (4350, 4430, 4927),
    "Austin": (5326, 5420, 5513),
    "Mexico City": (3871, 4051, 4304),
    "Interlagos": (3250, 3411, 4309),
    "Las Vegas": (5299, 5400, 6201),
    "Lusail": (5020, 5078, 5419),
    "Yas Marina Circuit": (5052, 5109, 5281),
}


def overtake_lines(year: int, circuit: str) -> tuple[int, int, int] | None:
    return LINES.get(circuit) if year == 2026 else None


def overtake_mode(
    locations: dict[int, pd.DataFrame],
    track,
    lines: tuple[int, int, int],
    race_control: pd.DataFrame,
    pits: dict[int, list[dict]],
    out: dict[int, float],
) -> dict[int, list[list[float]]]:
    """Periodos [desde, hasta] en los que cada piloto tiene disponible el modo overtake.

    `locations` son las lecturas de /location con su hora en segundos (`t`).
    """
    detection, activation, length = lines
    # El trazado mide algo distinto que la longitud oficial
    scale = track.length / length

    def in_pits(number: int, t: float) -> bool:
        return any(pit["in"] <= t <= pit["out"] for pit in pits.get(number, []))

    detections = {}
    activations = {}
    for number, data in locations.items():
        for passes, metre in ((detections, detection), (activations, activation)):
            passes[number] = [t for t in _crossings(data, track, metre * scale) if t > 0 and not in_pits(number, t)]

    # Vale cualquier coche que vaya delante en pista, aunque sea un doblado
    everyone = sorted((t, number) for number, times in detections.items() for t in times)
    close = {}
    for (before, _), (t, number) in zip(everyone, everyone[1:]):
        close.setdefault(number, []).append((t, t - before < DETECTION_GAP))

    enabled = _enabled_periods(race_control)
    result = {}
    for number, passes in close.items():
        limits = sorted(activations[number])
        periods = []
        for index, start in enumerate(limits):
            detected = next(((t, near) for t, near in reversed(passes) if t <= start), None)
            # La detección tiene que ser la de esta misma vuelta
            if not detected or not detected[1] or (index and detected[0] < limits[index - 1]):
                continue
            window = next((p for p in enabled if p[0] - ENABLED_MARGIN <= detected[0] and start <= p[1]), None)
            if window is None:
                continue
            following = limits[index + 1] if index + 1 < len(limits) else float("inf")
            stop = min([following, window[1], out.get(number, float("inf"))])
            stop = min([stop, *(pit["in"] for pit in pits.get(number, []) if pit["in"] > start)])
            if periods and start - periods[-1][1] < 0.2:
                periods[-1][1] = stop
            else:
                periods.append([start, stop])
        result[number] = periods
    return result


def _crossings(data: pd.DataFrame, track, metre: float) -> list[float]:
    """Horas a las que un coche pasa por un punto del trazado."""
    data = data[(data["x"] != 0) | (data["y"] != 0)].drop_duplicates("t").sort_values("t")
    if data.empty:
        return []
    t, x, y = data["t"].to_numpy(), data["x"].to_numpy(float) / 10, data["y"].to_numpy(float) / 10
    point = int(np.abs(track.metres - metre).argmin())
    near = np.flatnonzero(np.hypot(x - track.x[point], y - track.y[point]) < NEARBY)
    if not len(near):
        return []
    # Metros que faltan (negativos) o sobran respecto al punto, por el camino más corto
    ahead = track.locate(x[near], y[near]) - metre
    ahead = (ahead + track.length / 2) % track.length - track.length / 2
    result = []
    for i in range(len(near) - 1):
        a, b = near[i], near[i + 1]
        if b != a + 1 or t[b] - t[a] > MAX_READING_GAP:
            continue
        if ahead[i] < 0 <= ahead[i + 1] and ahead[i + 1] - ahead[i] < NEARBY:
            result.append(float(t[a] + (t[b] - t[a]) * -ahead[i] / (ahead[i + 1] - ahead[i])))
    return result


def _enabled_periods(race_control: pd.DataFrame) -> list[tuple[float, float]]:
    """Periodos en los que dirección de carrera lo tiene habilitado."""
    periods = []
    since = None
    for row in race_control.sort_values("t").itertuples():
        if re.match(r"OVERTAKE ENABLED", row.message):
            since = row.t if since is None else since
        elif since is not None and (
            re.match(r"OVERTAKE DISABLED", row.message) or row.message == "CHEQUERED FLAG"
        ):
            periods.append((since, row.t))
            since = None
    if since is not None:
        periods.append((since, float("inf")))
    return periods
