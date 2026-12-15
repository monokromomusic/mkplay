# MKPLAY 0.5.4 alpha — TrimUI Brick (Knulli)

Un reproductor para DJ en la palma de tu mano. Misma pantalla y controles que la versión web:
lienzo de 512×384 a 2x (1024×768). Python + pygame + numpy.

## Archivos
| Archivo | Qué es |
|---|---|
| `mkplay.py` | App: pantallas, botones, dibujo |
| `engine.py` | Audio: key lock (WSOLA), loops, reversa, bend; sale por ALSA "default" (PipeWire) con cola de SDL |
| `analysis.py` | Decodifica con ffmpeg; BPM, grid pegado a los golpes y key (Camelot) |
| `controls.py` | Botones de la Brick (mapeo en `controls.json`) |
| `assets/` | Rubik y Righteous (OFL), logo de MKPLAY, carita y logo de Monokromo |
| `libs/` | numpy para Python 3.12 ARM64 (Knulli no lo trae) |
| `../MKPLAY.sh` | Launcher; va suelto en `ports/` |

En Música, **Y** vuelve a analizar la rola elegida; en Ajustes está **Analizar todo otra vez** y **Key** (del análisis, o de la etiqueta del archivo si la trae). El análisis corre en un proceso aparte con prioridad baja y, mientras suena una rola, espera (Ajustes → Analizar mientras suena). El audio se prepara unos ms adelante en la cola de SDL, así una pausa de Python no lo traba.

Se crean solos: `config.json` (ajustes), `cache.json` (BPM, key, CUE y hotcues de cada rola), `mkplay.log`.

## Instalar
- `mkplay/` → `/userdata/roms/ports/mkplay/` · `MKPLAY.sh` → `/userdata/roms/ports/`
- Música en `/userdata/music/` (con subcarpetas). Las rolas se analizan solas en segundo plano.
- numpy (Knulli no lo trae), desde la compu, dentro de `mkplay/`:
  `pip install --target libs --platform manylinux2014_aarch64 --python-version 3.12 --only-binary=:all: numpy`
  y copia la carpeta `libs/` junto con lo demás. `audio_test.py` y `brick_probe` sirven para revisar audio, video y botones.

## Pasar música (sin código)
**Con la microSD, como una memoria:** apaga la Brick, saca la tarjeta y métela a tu compu. Knulli la deja en exFAT,
así que Mac y Windows la abren sin instalar nada. Arrastra tus canciones a la carpeta `music` (puedes usar subcarpetas),
expulsa la tarjeta antes de sacarla y regrésala a la Brick. Los archivos ocultos `._` que deja la Mac se ignoran solos.

**Por Wi-Fi, sin sacar nada:**

1. En la Brick: **Ajustes del sistema → Servicios → SAMBA** encendido (desde Knulli Gladiator II viene apagado).
2. En la Mac: **Finder → Ir → Conectarse al servidor** y escribe `smb://KNULLI` o `smb://<IP de la Brick>`.
   En Windows: escribe `\\KNULLI` o `\\<IP>` en la barra del Explorador.
3. Si pide usuario: `root` y la contraseña que sale en **Ajustes del sistema → Seguridad**.
4. Abre `share` → `music` y arrastra tus canciones. En MKPLAY, presiona **X** en Música para actualizar.

Si todavía no hay rolas, la pantalla de Música muestra las dos formas, con la IP de la Brick.

## Controles (Deck)
| Botón | Solo | Con SHIFT (mantener SELECT) |
|---|---|---|
| START | Play / pausa (mientras mantienes CUE: lo deja sonando, como un CDJ) | SELECT + START = salir |
| A | CUE | Hotcue 1 |
| B | Loop | Hotcue 2 |
| X | Reversa | Hotcue 3 |
| Y | Inicio (sonando: mantener) | Hotcue 4 |
| ← → (mantener) | Pitch bend | Rebobinar / adelantar |
| ↑ ↓ | Pitch | Zoom |
| L1 / R1 | Loop ÷2 / ×2 | Saltar beats |
| L2 | Tap (mantener = BPM automático) | Mantener + letra = borrar hotcue |
| R2 | Key lock | Pitch a 0 |
| SELECT (toque) | Siguiente pantalla: Deck → Música → Ajustes → Acerca de | |

Con dos sticks (R36S): flechas = hotcues 1-4 (SELECT + flecha borra), stick izquierdo ↔ buscar ↕ zoom,
stick derecho ↕ pitch ↔ empujar, R3 = pitch 0. Se elige solo, o en Ajustes → Controles.

En la compu: `python3 mkplay.py --music ~/Music` (`--size 640x480` para verla como en la R36S) (flechas, Espacio = A, C = B, V = X, T = Y,
Q/E = L1/R1, [ ] = L2/R2, Tab = SELECT, Enter = START).
