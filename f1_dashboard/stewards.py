"""Sanciones y límites de pista, a partir de los mensajes de dirección de carrera."""

import re

import pandas as pd

# Motivo y hora del incidente, ambos opcionales
DETAIL = r"(?: -\s*(?P<reason>.+?))?(?:\s*\((?P<incident>\d\d:\d\d:\d\d)\))?$"
CAR = r"CAR \d+ \((?P<code>\w+)\)"
DELETED = re.compile(
    rf"^{CAR} (?:TIME (?P<time>[\d:.]+)|LAP) DELETED - TRACK LIMITS AT "
    r"(?P<place>TURN \d+|PIT ENTRY)(?: LAP (?P<lap>\d+))?"
)
REINSTATED = re.compile(rf"^{CAR} (?:TIME (?P<time>[\d:.]+)|LAP (?P<lap>\d+)) WILL BE REINSTATED")
PENALTY = re.compile(
    r"^FIA STEWARDS: (?P<served>PENALTY SERVED - )?(?:LAP \d+ TURN \d+ INCIDENT )?"
    r"(?:(?P<seconds>\d+) SECOND )?"
    r"(?P<kind>TIME PENALTY|DRIVE THROUGH PENALTY|STOP/GO PENALTY|STOP-AND-GO PENALTY|REPRIMAND)"
    rf"(?: \(\w+\))? FOR {CAR}{DETAIL}"
)
WARNING = re.compile(rf"^BLACK AND WHITE FLAG FOR {CAR}{DETAIL}")
INCIDENT = re.compile(rf"INCIDENT INVOLVING .+?{DETAIL}")
KINDS = {
    "TIME PENALTY": "time",
    "DRIVE THROUGH PENALTY": "drive",
    "STOP/GO PENALTY": "stop",
    "STOP-AND-GO PENALTY": "stop",
    "REPRIMAND": "reprimand",
}


# Traducción de los motivos, por el comienzo del mensaje
REASONS = {
    "TRACK LIMITS": "Límites de pista",
    "MULTIPLE TRACK LIMITS": "Límites de pista",
    "7 TRACK LIMITS": "Límites de pista",
    "CAUSING A COLLIS": "Provocar una colisión",
    "SPEEDING IN THE PIT LANE": "Exceso de velocidad en el pit lane",
    "LEAVING THE TRACK AND GAINING": "Salirse de la pista y obtener ventaja",
    "FORCING ANOTHER": "Echar a otro coche de la pista",
    "FALSE START": "Salida en falso",
    "YELLOW FLAG": "Infracción con bandera amarilla",
    "FAILING TO SLOW UNDER YELLOW": "No frenar con bandera amarilla",
    "MORE THAN ONE CHANGE OF DIRECTION": "Más de un cambio de dirección al defenderse",
    "DRIVING ERRATICALLY": "Conducción errática",
    "UNSAFE RELEASE": "Salida insegura de boxes",
    "UNSAFE CONDITION": "Coche en condiciones inseguras",
    "RELEASING IN UNSAFE CONDITION": "Coche en condiciones inseguras",
    "SAFETY CAR INFRINGEMENT": "Infracción con safety car",
    "VSC INFRINGEMENT": "Infracción con VSC",
    "VIRTUAL SAFETY CAR INFRINGEMENT": "Infracción con VSC",
    "MOVING UNDER BRAKING": "Moverse en la frenada",
    "WEAVING": "Zigzaguear en recta",
    "FAILING TO SERVE": "Cumplir mal una sanción",
    "SERVING": "Cumplir mal una sanción",
    "FAILING TO FOLLOW RACE DIRECTORS INSTRUCTIONS": "No seguir las instrucciones de dirección de carrera",
    "STARTING PROCEDURE": "Infracción en el procedimiento de salida",
    "INCORRECT STARTING LOCATION": "Mala colocación en la parrilla",
    "INACCURATE GRID POSITION": "Mala colocación en la parrilla",
    "IGNORING BLUE FLAGS": "Ignorar banderas azules",
    "REJOINING UNSAFELY": "Reincorporación insegura",
    "UNSAFE REJOIN": "Reincorporación insegura",
    "UNSPORTSMANLIKE": "Conducta antideportiva",
    "IMPEDING": "Estorbar a otro piloto",
}


def describe(decisions: dict) -> dict:
    """Añade a sanciones y advertencias un texto en español (`label` y `reason`)."""

    def reason(text: str) -> str:
        for prefix, translation in REASONS.items():
            if text.startswith(prefix):
                return translation
        return text.capitalize() or "Sin especificar"

    def label(penalty: dict) -> str:
        seconds = penalty["seconds"]
        return {
            "time": f"{seconds} segundos",
            "drive": "Drive-through",
            "stop": f"Stop & go de {seconds} segundos" if seconds else "Stop & go",
            "reprimand": "Reprimenda",
        }[penalty["kind"]]

    return {
        "limits": decisions["limits"],
        "warnings": [
            item | {"label": "Bandera blanca y negra", "reason": reason(item["reason"])}
            for item in decisions["warnings"]
        ],
        "penalties": [
            item | {"label": label(item), "reason": reason(item["reason"])}
            for item in decisions["penalties"]
        ],
    }


def stewards_decisions(race_control: pd.DataFrame, lap_times: dict[str, dict[int, float]]) -> dict:
    """Vueltas anuladas por límites de pista, advertencias y sanciones, en orden.

    `lap_times` son los tiempos de cada piloto por vuelta: identifican la vuelta
    anulada cuando el mensaje solo da su tiempo.
    """
    deleted = {}
    warnings = []
    penalties = []
    incidents = {}  # motivo de cada incidente, por hora
    for row in race_control.sort_values("date").itertuples():
        message = " ".join((row.message or "").split())
        lap = None if pd.isna(row.lap_number) else int(row.lap_number)
        if match := DELETED.match(message):
            place = match["place"].replace("TURN ", "")
            key = (match["code"], _lap(match, lap_times) or lap)
            # Una misma vuelta puede anularse en dos mensajes
            deleted.setdefault(key, "boxes" if place == "PIT ENTRY" else place)
        elif match := REINSTATED.match(message):
            deleted.pop((match["code"], _lap(match, lap_times)), None)
        elif match := WARNING.match(message):
            warnings.append({"code": match["code"], "lap": lap, "reason": match["reason"] or ""})
        elif match := PENALTY.match(message):
            penalty = {
                "code": match["code"],
                "lap": lap,
                "kind": KINDS[match["kind"]],
                "seconds": int(match["seconds"]) if match["seconds"] else None,
                "reason": match["reason"] or incidents.get(match["incident"], ""),
                "served": None,
            }
            if match["served"]:
                _mark_served(penalties, penalty)
            else:
                penalties.append(penalty)
        elif (match := INCIDENT.search(message)) and match["incident"] and match["reason"]:
            incidents[match["incident"]] = match["reason"]
    limits = [{"code": code, "lap": lap, "turn": turn} for (code, lap), turn in deleted.items()]
    return {"limits": limits, "warnings": warnings, "penalties": penalties}


def _lap(match: re.Match, lap_times: dict[str, dict[int, float]]) -> int | None:
    if match["lap"]:
        return int(match["lap"])
    if match["time"]:
        minutes, seconds = match["time"].split(":")
        time = int(minutes) * 60 + float(seconds)
        for lap, lap_time in lap_times.get(match["code"], {}).items():
            if lap_time is not None and abs(lap_time - time) < 0.0015:
                return lap
    return None


def _mark_served(penalties: list[dict], served: dict) -> None:
    for penalty in penalties:
        same = all(penalty[key] == served[key] for key in ("code", "kind", "seconds"))
        # El aviso de sanción cumplida no siempre repite el motivo
        if same and penalty["served"] is None and served["reason"] in ("", penalty["reason"]):
            penalty["served"] = served["lap"]
            return
