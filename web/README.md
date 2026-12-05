# MKPLAY web — código fuente

Prototipo web de MKPLAY con la pantalla exacta de la Brick (512×384 lógicos a 2x = 1024×768),
el mismo sistema visual de AcidGen. Sirve para diseñar y probar antes de portar a la Brick.

## Armar el HTML
    python3 build.py        # -> dist/mkplay_<versión>.html (un solo archivo, funciona sin internet)

## Archivos
- `src/app.js` — app: pantallas, botones, deck, MIDI, Link, SYNC
- `src/core_deck.js` — motor de audio (key lock con WSOLA, loops, fades); corre en el AudioWorklet
- `src/worklet.js` — envoltura del AudioWorklet
- `src/analysis.js` — BPM, grid, key (Open Key / Camelot); corre en un Web Worker
- `src/index.html` — plantilla
- `assets/` — Rubik y Righteous (SIL OFL), carita y logo de Monokromo
- `link_bridge.py` — puente Ableton Link ↔ MKPLAY (WebSocket en ws://localhost:17000)
- `test/` — pruebas: `node test/test_deck.js` (key lock), `node test/test_analysis.js` (BPM/key);
  `ui_test.py`, `func_test.py`, `sync_test.py` corren la app en Chrome con Playwright

## Ableton Link
    python3 -m pip install --user aalink
    python3 link_bridge.py          # deja la terminal abierta
En MKPLAY: Ajustes → Ableton Link → Seguir (o Guiar).
