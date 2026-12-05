# MKPLAY 1.5 — port a TrimUI Brick (Knulli)

Port de la versión web `mkplay_1.5.html` a Python + pygame (SDL2).
Pantalla de 1024×768 (lienzo de 512×384 escalado ×2, pixel perfect) y audio con numpy.

## Archivos

| Archivo | Qué es |
|---|---|
| `mkplay.py` | App: pantalla, controles, menú, browser de LOAD |
| `engine.py` | Motor de audio: pitch, reverse, loops, bend, key lock (WSOLA) |
| `analysis.py` | Decodificación (ffmpeg), BPM, key, waveform |
| `controls.py` | Botones virtuales + mapeo de la Brick |
| `brick_probe` | Revisa qué tiene instalado tu Brick (`sh brick_probe`) |
| `audio_test.py` | Prueba las salidas de sonido con un beep |
| `libs/` | numpy para Python 3.12 ARM64 (Knulli no lo trae) |
| `../MKPLAY.sh` | Launcher; va suelto en `ports/`, fuera de esta carpeta |
| `fonts/VT323-Regular.ttf` | Tipografía (licencia OFL, incluida) |

## Paso 1 — Probe (antes de instalar)

1. Copia la carpeta `mkplay/` a `/userdata/roms/ports/mkplay/` (por SMB o SCP).
2. Entra por SSH a la Brick y corre:
   ```
   sh /userdata/roms/ports/mkplay/brick_probe
   ```
3. Pásame el archivo `mkplay_probe.txt` que se genera en esa carpeta.

El probe revisa la versión de Python, si numpy y pygame están instalados, si hay
ffmpeg, cuál es la tarjeta de audio, qué driver de video usa SDL y cómo aparece
el gamepad. Si falta numpy o pygame, con ese reporte armo una carpeta `libs/`
con las versiones exactas para tu Python y procesador.

## Paso 2 — Instalar y abrir

1. Copia `MKPLAY.sh` a `/userdata/roms/ports/` (suelto, no dentro de `mkplay/`;
   la carpeta no debe tener archivos `.sh` para que EmulationStation no la muestre como otro juego).
2. Pon tu música en `/userdata/music/` (MP3, WAV, FLAC, OGG, M4A, AIFF).
3. En EmulationStation: *Update gamelists* → PORTS → MKPLAY.
4. La primera vez aparece **MAP CONTROLS**: presiona cada botón que te pide
   (14 en total). Se guarda en `controls.json`. Puedes repetirlo desde el menú.

Si algo falla, el error queda en `/userdata/roms/ports/mkplay/mkplay.log`.

## Controles

| Botón | Acción |
|---|---|
| A | PLAY / PAUSE |
| B | CUE (estilo CDJ; mantener = preview) |
| X | LOOP de N beats ON/OFF |
| Y | TAP BPM |
| ← → (mantener) | PITCH BEND −/+ |
| ↑ ↓ | PITCH fader (mantener = continuo) |
| L2 / R2 | Loop ÷2 / ×2 (sin loop activo: cambia el tamaño 1/2…16) |
| R1 + ← ↑ → ↓ / Y X A B | HOT CUES 1–8 (ir a, o guardar si está vacío) |
| L1 + R1 + botón | Borrar ese hot cue |
| SELECT | LOAD (browser de archivos) |
| START | MENÚ |
| SELECT + START | Salir |

**L1 = SHIFT:**

| Combo | Acción |
|---|---|
| L1 + ← → (mantener) | SEEK |
| L1 + ↑ ↓ | ZOOM waveform |
| L1 + A | REVERSE |
| L1 + B | PITCH a 0 |
| L1 + X | LOOP CLEAR |
| L1 + Y | AUTO BPM |
| L1 + L2 / R2 | LOOP IN / LOOP OUT manual |
| L1 + SELECT | EJECT |

**Menú (START):** Key Lock, rango de pitch (±8/16/50/100), pitch reset, reverse,
tiempo elapsed/remain, zoom 1:1, auto BPM, eject, map controls, about, quit.

**En computadora:** flechas, Espacio = A, C = B, V = X, T = Y, Q = L1, E = R1,
`[` `]` = L2/R2, Tab = SELECT, Enter = START, 1–8 = hot cues, Esc = salir.
```
pip install pygame numpy
python3 mkplay.py --music ~/Music
```

## Cambios respecto a la 1.5 web

- **Key Lock ya funciona**: el `detune` del navegador se reemplazó por un
  algoritmo WSOLA. Con Key Lock ON, el tempo se queda en 1.0 y el pitch se mueve
  1% = 1 semitono, igual que en la 1.5.
- Reverse ya no crea una copia invertida del track: el motor lee hacia atrás.
- Se agregó un browser mínimo dentro de LOAD, porque en la consola no hay
  selector de archivos del sistema.
- Los botones en pantalla ahora son indicadores que se encienden con los botones
  físicos. Abajo hay una barra con ayuda que cambia con SHIFT y con R1.

## config.json (opcional)

```json
{ "music_dir": "/userdata/music", "fullscreen": true, "scanlines": true,
  "glow": true, "audio_chunk": 1024 }
```
Si se escucha entrecortado, sube `audio_chunk` a 2048.

Audio: Knulli en la Brick no tiene audio USB, así que la salida va por el jack
de 3.5 mm o por las bocinas.
