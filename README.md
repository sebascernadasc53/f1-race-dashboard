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

### Modo reproducción

`site/replay.html` reproduce una carrera segundo a segundo para seguirla mientras se ve repetida, sin adelantar nada de lo que aún no ha pasado. Solo incluye las carreras preparadas antes, porque hay que descargar la posición de cada coche en pista (un par de minutos por carrera):

```powershell
python build.py --replay 2026 Monza
```

Pulsa reproducir (o espacio) cuando se apaguen los semáforos. Si el vídeo y los datos no van a la vez, ajústalo con las teclas `,` y `.` (medio segundo) o `←` y `→` (cinco segundos).

Cada push a `main` genera la página y la publica en GitHub Pages. Además, cada lunes se descargan las carreras nuevas, se guardan en `data/` y se publica la página actualizada.

## Estructura

- `build.py`: genera la página estática en `site/`
- `templates/index.html`: plantilla de la página
- `.github/workflows/pages.yml`: actualización semanal y publicación en GitHub Pages
- `templates/replay.html`: plantilla del modo reproducción
- `f1_dashboard/api.py`: cliente de la API de [OpenF1](https://openf1.org)
- `f1_dashboard/gaps.py`: cálculo de diferencias vuelta a vuelta
- `f1_dashboard/stints.py`: stints de neumáticos
- `f1_dashboard/phases.py`: fases con SC, VSC y bandera roja
- `f1_dashboard/pace.py`: tiempos por vuelta y ritmo
- `f1_dashboard/fastest.py`: evolución de la vuelta rápida y telemetría
- `f1_dashboard/pits.py`: tiempo en boxes
- `f1_dashboard/stewards.py`: sanciones y límites de pista
- `f1_dashboard/weather.py`: meteorología
- `f1_dashboard/replay.py`: datos segundo a segundo del modo reproducción
- `f1_dashboard/overtake.py`: modo overtake disponible, con las líneas de detección de cada circuito
- `f1_dashboard/charts.py`: gráficos
- `data/races/`: datos ya calculados de cada carrera
- `data/telemetry/`: vuelta rápida y telemetría de la mejor vuelta de cada piloto
- `data/circuits/`: trazados de los circuitos que faltan en la fuente habitual (de momento, Madring)
- `data/replays/`: datos del modo reproducción de las carreras preparadas
