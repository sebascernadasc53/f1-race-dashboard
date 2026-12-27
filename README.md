# f1-race-dashboard
F1 race dashboard 

## Requisitos

- Python 3.13.15

## Instalación

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Uso

```powershell
python build.py
python -m http.server -d site
```

La página se abre en http://localhost:8000. `build.py` solo descarga los datos que falten en `data/`.

Cada push a `main` genera la página y la publica en GitHub Pages. Además, cada lunes se descargan las carreras nuevas, se guardan en `data/` y se publica la página actualizada.

## Estructura

- `build.py`: genera la página estática en `site/`
- `templates/index.html`: plantilla de la página
- `.github/workflows/pages.yml`: actualización semanal y publicación en GitHub Pages
- `f1_dashboard/api.py`: cliente de la API de [OpenF1](https://openf1.org)
- `f1_dashboard/gaps.py`: cálculo de diferencias vuelta a vuelta
- `f1_dashboard/stints.py`: stints de neumáticos
- `f1_dashboard/phases.py`: fases con SC, VSC y bandera roja
- `f1_dashboard/pace.py`: tiempos por vuelta y ritmo
- `f1_dashboard/fastest.py`: evolución de la vuelta rápida y telemetría
- `f1_dashboard/pits.py`: tiempo en boxes
- `f1_dashboard/stewards.py`: sanciones y límites de pista
- `f1_dashboard/weather.py`: meteorología
- `f1_dashboard/charts.py`: gráficos
- `data/races/`: datos ya calculados de cada carrera
- `data/telemetry/`: vuelta rápida y telemetría de la mejor vuelta de cada piloto
