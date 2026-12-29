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
- `data/circuits/`: trazados de los circuitos que faltan en la fuente habitual (de momento, Madring y Sepang)
- `data/replays/`: datos del modo reproducción de las carreras preparadas

## Procedencia de los datos

| Datos | Fuente |
|---|---|
| Vueltas, posiciones, diferencias, neumáticos, paradas, mensajes de dirección de carrera, meteorología, telemetría y posición de los coches en pista | [OpenF1](https://openf1.org), con licencia [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.es) |
| Trazado, curvas y sectores de comisarios de los circuitos | API de [MultiViewer](https://multiviewer.app), enlazada desde OpenF1 |
| Trazado de Madring | Elaboración propia con las posiciones de OpenF1 y el [plano del circuito](https://www.fia.com/system/files/decision-document/2026_madrid_event_-_circuit_map_-_madrid_2026.pdf) publicado por la FIA |
| Trazado de Sepang | Elaboración propia con las posiciones de OpenF1 y el [plano del circuito](https://www.fia.com/system/files/decision-document/2026_bahrain_grand_prix_in_malaysia_-_competition_notes_-_circuit_map_pit_lane_drawing_emergency_exits_map_and_red_zone.pdf) publicado por la FIA |
| Líneas de detección y activación del modo overtake | Documentos «Power Unit Information» que publica la [FIA](https://www.fia.com) en cada carrera de 2026 |

Los datos de `data/` no son una copia literal de las fuentes: están filtrados, corregidos y transformados. Algunos no los publica nadie y se deducen, así que son aproximados:

- **Modo overtake disponible:** se calcula con la regla del reglamento y el paso de cada coche por las líneas de detección.
- **Adelantamientos:** se descartan los cambios de posición que se deshacen al momento y se completan los que faltan a partir de las posiciones.
- **Entrada en boxes de quien se retira allí y coches parados en pista:** se deducen de la posición de los coches.

Los datos pueden contener errores u omisiones y no sustituyen a los resultados oficiales. Los obtenidos de OpenF1 y sus derivados se comparten con su misma licencia, que exige citar la fuente y no permite el uso comercial.

## Aviso legal

Este es un proyecto personal, no oficial y sin ánimo de lucro, hecho por afición y con fines informativos y educativos. No está asociado, afiliado, patrocinado ni respaldado por Formula 1, Formula One Management, la FIA ni ningún equipo, piloto u organizador.

F1, FORMULA ONE, FORMULA 1, FIA FORMULA ONE WORLD CHAMPIONSHIP, GRAND PRIX y las marcas relacionadas son marcas registradas de Formula One Licensing B.V. El resto de marcas y nombres pertenecen a sus respectivos propietarios y solo se usan para identificar aquello a lo que se refieren.

Este proyecto no incluye ni distribuye imágenes, audio ni vídeo de las retransmisiones, ni pretende sustituir a ningún producto o servicio oficial. Si eres titular de algún derecho y crees que algún contenido no debería estar aquí, abre una *issue* en este repositorio y se revisará.
