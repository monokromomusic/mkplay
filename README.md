<p align="center"><img src="docs/img/deck.png" width="720" alt="MKPLAY"></p>

<h1 align="center">MKPLAY</h1>
<p align="center"><b>Un deck de bolsillo. Dos Bricks son dos CDJs. Hecho para jugar.</b><br>
Reproductor DJ de un solo deck para la TrimUI Brick, por <a href="https://github.com/monokromomusic">Monokromo</a>.</p>

<p align="center"><a href="https://monokromomusic.github.io/mkplay/"><b>▶ Pruébalo en tu navegador</b></a> · versión 0.3.0 alpha</p>

---

MKPLAY convierte una consola de mano (TrimUI Brick con Knulli) en un deck de DJ: cargas una rola, ves su BPM y su key, y la mezclas con CUE, hotcues, loops, pitch y sync. La idea viene de Ruckus en PSP: con dos consolas tienes dos CDJs. Todo se controla con los botones de la consola y la pantalla dice qué botón hace cada cosa, para que lo pueda usar cualquiera.

Este repositorio tiene el **prototipo web**, que dibuja exactamente la pantalla de la Brick (1024×768), y el **port para la Brick** en Python.

> **Estado: alpha.** Las funciones todavía cambian y puede romperse. Ve las [fases](#fases).

## Pruébalo

1. Abre **[monokromomusic.github.io/mkplay](https://monokromomusic.github.io/mkplay/)** en **Chrome o Edge** (Safari no tiene MIDI).
2. Presiona cualquier tecla.
3. Toca **Shift** para ir a **Música** y arrastra tus rolas a la ventana. Las analiza solas, en tu compu: no se sube nada.
4. Elige con las flechas, carga con **L** y dale play con **Enter**.

También puedes descargar [`docs/index.html`](docs/index.html) y abrirlo con doble clic: funciona sin internet.

## Qué hace

- **Key lock de verdad** (time-stretch WSOLA): cambias la velocidad y el tono se queda igual. Sin key lock, modo vinilo.
- **BPM con decimales y grid** con el 1 del compás. **Key** en Open Key, Camelot o clásica, con corrección de afinación para discos que no están en 440. La key se mueve si cambias el pitch sin key lock.
- **CUE estilo CDJ**, 4 **hotcues** (con o sin gate), **loops** de 1/4 a 32 beats, **salto de beats**, **reversa**, **pitch bend**, **tap tempo**.
- **Cuantizar**: el CUE, los hotcues, los loops y los saltos caen en el beat.
- **SYNC** con **MIDI clock** por USB‑C o con **Ableton Link** por WiFi (tempo y fase).
- **MIDI clock OUT** (24 ppqn) pegado al beat de la rola, para que tu caja de ritmos o tu 303 toquen a tempo con el deck.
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
| Y | SYNC | Hotcue 4 | J |
| ← → (mantener) | Pitch bend | Rebobinar / adelantar | Flechas / A D |
| ↑ ↓ | Pitch | Zoom | Flechas / W S |
| L1 / R1 | Loop ÷2 / ×2 | Saltar beats | Q / O |
| L2 | Tap (mantener = BPM automático) | Mantener + letra = borrar hotcue | 1 |
| R2 | Key lock | Pitch a 0 | 0 |
| SELECT | Cambiar de pantalla | (mantener = SHIFT) | Shift / Tab |

También funciona con un control USB o Bluetooth.

## Sync

**MIDI (USB‑C):** en Ajustes elige el puerto de *MIDI clock IN* para seguir a otro equipo (presiona **Y** = SYNC) o de *MIDI clock OUT* para mandarle el tempo.

**Ableton Link (WiFi):** el navegador no puede hablar Link directamente, así que hay un puente chiquito:

```
python3 -m pip install --user aalink
python3 web/link_bridge.py
```

Luego en Ajustes → Ableton Link: **Seguir** (con SYNC el deck se pega a la sesión) o **Guiar** (la sesión toma el tempo del deck).

## Estructura

```
docs/        demo de GitHub Pages (index.html) y capturas
web/         prototipo web
  src/       app.js (pantallas y botones), core_deck.js (audio y key lock),
             analysis.js (BPM, grid, key), worklet.js, index.html
  assets/    fuentes y logo
  test/      pruebas de key lock, análisis y de la app en Chrome
  build.py   arma todo en un solo HTML
  link_bridge.py   puente Ableton Link
brick/       port a la TrimUI Brick (Python + pygame), todavía con el diseño 0.2
```

Para armar el HTML: `python3 web/build.py` (escribe `web/dist/` y `docs/index.html`).
Pruebas: `node web/test/test_deck.js` (key lock) y `node web/test/test_analysis.js` (BPM y key).

## Fases

Las versiones van como **0.x** hasta la **1.0**.

- **Alpha (ahora):** se siguen agregando y cambiando funciones.
- **Beta:** ya no entran funciones nuevas, solo arreglos. Pasa a beta cuando la versión de la Brick tenga todo lo de la web y suene, aguante una hora sin trabarse, el BPM salga bien en 27 de 30 rolas reales, la key coincida con Mixed In Key/rekordbox en 24 de 30, el key lock suene limpio a ±8 %, el clock MIDI se mantenga en fase 10 minutos y todos los botones respondan.
- **1.0:** la beta aguanta un set real con dos Bricks sincronizadas.

## Créditos y licencia

© 2026 Monokromo. Todos los derechos reservados: el código se puede ver, pero no copiar, modificar ni distribuir sin permiso. Ver [LICENSE](LICENSE).
Las tipografías Rubik, Righteous y VT323 son de sus autores y van con la SIL Open Font License; ver [THIRD_PARTY.md](THIRD_PARTY.md).
Ableton y Link son marcas de Ableton AG. MKPLAY no está afiliado a Ableton ni a TrimUI.
