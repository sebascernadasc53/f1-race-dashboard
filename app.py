"""Punto de entrada del dashboard: streamlit run app.py"""

import streamlit as st

from f1_dashboard.api import get_races

st.set_page_config(page_title="F1 Race Dashboard", layout="wide")
st.title("F1 Race Dashboard")

load_races = st.cache_data(get_races)

year = st.sidebar.selectbox("Temporada", [2026, 2025, 2024, 2023])
races = load_races(year)
labels = races.set_index("session_key")["circuit_short_name"].to_dict()
session_key = st.sidebar.selectbox("Carrera", list(labels), format_func=labels.get)

st.write(f"session_key: {session_key}")
