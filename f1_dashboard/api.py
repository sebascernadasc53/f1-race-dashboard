"""Cliente de la API de OpenF1 (https://openf1.org)."""

import pandas as pd
import requests

API_URL = "https://api.openf1.org/v1"


def fetch(endpoint: str, **params) -> pd.DataFrame:
    """Descarga un endpoint de OpenF1 y lo devuelve como DataFrame."""
    response = requests.get(f"{API_URL}/{endpoint}", params=params, timeout=30)
    response.raise_for_status()
    return pd.DataFrame(response.json())


def get_races(year: int) -> pd.DataFrame:
    """Carreras de una temporada, con su session_key."""
    return fetch("sessions", year=year, session_name="Race")
