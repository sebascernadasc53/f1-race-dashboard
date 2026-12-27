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
streamlit run app.py
```

## Estructura

- `app.py`: aplicación de Streamlit
- `f1_dashboard/api.py`: cliente de la API de [OpenF1](https://openf1.org)
- `f1_dashboard/gaps.py`: cálculo de diferencias vuelta a vuelta (pendiente)
- `f1_dashboard/charts.py`: gráficos (pendiente)
- `data/`: datos descargados (no se suben al repositorio)
