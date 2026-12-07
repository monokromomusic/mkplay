<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/mkplay-logo-white.png">
  <img src="docs/img/mkplay-logo-black.png" width="440" alt="MKPLAY">
</picture>
</p>

<p align="center"><b>Un reproductor para DJ en la palma de tu mano.</b><br>
Un deck completo en la TrimUI Brick, por <a href="https://github.com/monokromomusic">Monokromo</a>.</p>

<p align="center"><img src="docs/img/deck.png" width="720" alt="MKPLAY en la pantalla de la Brick"></p>

<p align="center"><a href="https://monokromomusic.github.io/mkplay/"><b>▶ Pruébalo en tu navegador</b></a> · versión 0.5.0 alpha</p>

---

MKPLAY es un reproductor para DJ que cabe en la palma de tu mano: convierte una consola (TrimUI Brick con Knulli) en un deck, cargas una rola, ves su BPM y su key, y la mezclas con CUE, hotcues, loops y pitch. La idea viene de Ruckus en PSP: con dos consolas tienes dos CDJs. Todo se controla con los botones de la consola y la pantalla dice qué botón hace cada cosa, para que lo pueda usar cualquiera.

Este repositorio tiene el **prototipo web**, que dibuja exactamente la pantalla de la Brick (1024×768), y el **port para la Brick** en Python.

> **Estado: alpha.** Las funciones todavía cambian y puede romperse. Ve las [fases](#fases).

## Pruébalo

1. Abre **[monokromomusic.github.io/mkplay](https://monokromomusic.github.io/mkplay/)** en **Chrome o Edge**.
2. Presiona cualquier tecla.
3. Toca **Shift** para ir a **Música** y arrastra tus rolas a la ventana. Las analiza solas, en tu compu: no se sube nada.
4. Elige con las flechas, carga con **L** y dale play con **Enter**.

También puedes descargar [`docs/index.html`](docs/index.html) y abrirlo con doble clic: funciona sin internet.

## Qué hace

- **Key lock de verdad** (time-stretch WSOLA): cambias la velocidad y el tono se queda igual. Sin key lock, modo vinilo.
- **BPM con decimales y grid pegado a los golpes**: el primer beat del grid es el primer golpe de la rola y cada línea cae en el ataque del golpe (en pruebas, a menos de 1 ms). **Key** en Camelot (o en nota, o Open Key), con corrección de afinación para discos que no están en 440. La key se mueve si cambias el pitch sin key lock.
- **CUE estilo CDJ** (mantén CUE para escuchar y presiona PLAY para dejarlo sonando), 4 **hotcues** (con o sin gate), **loops** de 1/4 a 32 beats, **salto de beats**, **reversa**, **pitch bend**, **tap tempo**.
- **Cuantizar**: el CUE, los hotcues, los loops y los saltos caen en el golpe.
- **INICIO**: regresa al primer golpe de la rola (si está sonando, hay que mantener el botón para no reiniciar sin querer).
- Recuerda el CUE y los hotcues de cada rola.

<p align="center">
<img src="docs/img/shift.png" width="32%" alt="SHIFT"> <img src="docs/img/musica.png" width="32%" alt="Música"> <img src="docs/img/ajustes.png" width="32%" alt="Ajustes">
</p>

## Controles

Cada botón de la pantalla tiene escrita la tecla de la Brick que lo acciona. Mantén **SELECT** para el SHIFT; tócalo una vez para cambiar de pantalla (Deck → Música → Ajustes → Acerca de).

| Brick | Solo | Con SHIFT | Teclado |
|---|---|---|---|
| START | Play / pausa | (en la Brick: salir) | Enter / Espacio |
| A | CUE | Hotcue 1 | L |
| B | Loop | Hotcue 2 | K |
| X | Reversa | Hotcue 3 | I |
| Y | Inicio (sonando: mantener) | Hotcue 4 | J |
| ← → (mantener) | Pitch bend | Rebobinar / adelantar | Flechas / A D |
| ↑ ↓ | Pitch | Zoom | Flechas / W S |
| L1 / R1 | Loop ÷2 / ×2 | Saltar beats | Q / O |
| L2 | Tap (mantener = BPM automático) | Mantener + letra = borrar hotcue | 1 |
| R2 | Key lock | Pitch a 0 | 0 |
| SELECT | Cambiar de pantalla | (mantener = SHIFT) | Shift / Tab |

También funciona con un control USB o Bluetooth.

### Consolas con dos sticks (R36S y parecidas) · en pruebas

<p align="center"><img src="docs/img/r36s-deck.png" width="480" alt="MKPLAY en 640×480 con controles de dos sticks"></p>

Con dos sticks casi no hace falta el SHIFT:

| Control | Función |
|---|---|
| Flechas ← ↑ → ↓ | Hotcues 1-4 (SELECT + flecha = borrar) |
| Stick izquierdo ↔ | Buscar (más lejos = más rápido) |
| Stick izquierdo ↕ | Zoom de la onda |
| Stick derecho ↕ | Pitch (más lejos = más rápido) |
| Stick derecho ↔ | Pitch bend (empujar) |
| R3 (apretar el stick derecho) | Pitch a 0 |
| A, B, X, Y, L1, R1, L2, R2, START | Igual que en la Brick |

La app elige sola el modo si tu consola tiene sticks; también se cambia en Ajustes → Controles.

## Estructura

```
docs/        demo de GitHub Pages (index.html) y capturas
web/         prototipo web
  src/       app.js (pantallas y botones), core_deck.js (audio y key lock),
             analysis.js (BPM, grid, key), worklet.js, index.html
  assets/    fuentes y logo
  test/      pruebas de key lock, BPM/key, grid y de la app en Chrome
  build.py   arma todo en un solo HTML
brick/       versión para consolas (Python + pygame + numpy), con el mismo diseño que la web
portmaster/  paquete para PortMaster: lanzador, port.json, gameinfo.xml y build.py
```

Para armar el HTML: `python3 web/build.py` (escribe `web/dist/` y `docs/index.html`).
Pruebas: `node web/test/test_deck.js` (key lock), `node web/test/test_analysis.js` (BPM y key) y `node web/test/test_grid.js` (grid).

## En la Brick

1. Copia `brick/mkplay/` a `/userdata/roms/ports/mkplay/` y `brick/MKPLAY.sh` a `/userdata/roms/ports/`. Hace falta numpy para ARM64 en `mkplay/libs/`; ver [`brick/mkplay/README.md`](brick/mkplay/README.md).
2. Abre MKPLAY desde **Ports**.

### Pasar música (sin código)

**Con la microSD, como una memoria:** apaga la Brick, saca la tarjeta y métela a tu compu (Knulli la deja en exFAT, así que Mac y Windows la abren sin instalar nada). Arrastra tus canciones a la carpeta `music`, expulsa la tarjeta y regrésala.

**Por Wi-Fi, sin sacar nada:**

1. En la Brick: **Ajustes del sistema → Servicios → SAMBA** encendido.
2. Mac: **Finder → Ir → Conectarse al servidor** → `smb://KNULLI` (o `smb://` + la IP de la Brick). Windows: escribe `\\KNULLI` en el Explorador.
3. Usuario `root`; la contraseña sale en **Ajustes del sistema → Seguridad**.
4. Abre `share` → `music` y arrastra tus canciones (MP3, WAV, FLAC, AIFF, M4A, OGG). En MKPLAY, presiona X en Música para actualizar.

Si todavía no hay rolas, la pantalla de Música de MKPLAY muestra las dos formas, con la IP de la Brick.

## Con PortMaster (R36S y otras) · en pruebas

`python3 portmaster/build.py` arma `dist/mkplay.zip` (Python 3.11 de PortMaster + pygame, numpy y miniaudio para ARM64).
Descomprímelo en la carpeta `ports` de tu consola y pon tus canciones en `ports/mkplay/music`. Sin ffmpeg lee MP3, FLAC, WAV y OGG.

## Fases

Las versiones van como **0.x** hasta la **1.0**.

- **Alpha (ahora):** se siguen agregando y cambiando funciones.
- **Beta:** ya no entran funciones nuevas, solo arreglos. Pasa a beta cuando la versión de la Brick tenga todo lo de la web y suene, aguante una hora sin trabarse, el BPM salga bien en 27 de 30 rolas reales, la key coincida con Mixed In Key/rekordbox en 24 de 30, el grid caiga en los golpes, el key lock suene limpio a ±8 % y todos los botones respondan.
- **1.0:** la beta aguanta un set real con dos Bricks.

## Créditos y licencia

© 2026 Monokromo. Todos los derechos reservados: el código se puede ver, pero no copiar, modificar ni distribuir sin permiso. Ver [LICENSE](LICENSE).
Las tipografías Rubik y Righteous son de sus autores y van con la SIL Open Font License; ver [THIRD_PARTY.md](THIRD_PARTY.md).
MKPLAY no está afiliado a TrimUI.
