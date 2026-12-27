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

La página se abre en http://localhost:8000. `build.py` solo descarga las carreras que falten en `data/races/`.

Cada push a `main` genera la página y la publica en GitHub Pages.

## Estructura

- `build.py`: genera la página estática en `site/`
- `templates/index.html`: plantilla de la página
- `.github/workflows/pages.yml`: publicación en GitHub Pages
- `f1_dashboard/api.py`: cliente de la API de [OpenF1](https://openf1.org)
- `f1_dashboard/gaps.py`: cálculo de diferencias vuelta a vuelta
- `f1_dashboard/stints.py`: stints de neumáticos
- `f1_dashboard/charts.py`: gráficos
- `data/races/`: diferencias y stints ya calculados de cada carrera
