"""Cliente de la API de OpenF1 (https://openf1.org)."""

import time

import pandas as pd
import requests

API_URL = "https://api.openf1.org/v1"
MIN_INTERVAL = 2.05  # segundos entre peticiones, para no superar el límite gratuito
ATTEMPTS = 4

_last_request = float("-inf")


def fetch(endpoint: str, **params) -> pd.DataFrame:
    """Descarga un endpoint de OpenF1 y lo devuelve como DataFrame, vacío si no hay datos."""
    global _last_request
    for attempt in range(1, ATTEMPTS + 1):
        time.sleep(max(0, _last_request + MIN_INTERVAL - time.monotonic()))
        _last_request = time.monotonic()
        response = requests.get(f"{API_URL}/{endpoint}", params=params, timeout=60)
        # Límite de peticiones o fallo puntual del servidor: se espera y se reintenta
        if attempt < ATTEMPTS and (response.status_code == 429 or response.status_code >= 500):
            time.sleep(10 * attempt)
            continue
        break
    if response.status_code == 404:
        return pd.DataFrame()
    response.raise_for_status()
    return pd.DataFrame(response.json())


def get_races(year: int) -> pd.DataFrame:
    """Carreras de una temporada, con su session_key."""
    return fetch("sessions", year=year, session_name="Race")
