# MKPLAY web — código fuente

Prototipo web de MKPLAY con la pantalla exacta de la Brick (512×384 lógicos a 2x = 1024×768),
el mismo sistema visual de AcidGen. Sirve para diseñar y probar antes de portar a la Brick.

## Armar el HTML
    python3 build.py        # -> dist/mkplay_<versión>.html (un solo archivo, funciona sin internet)

## Archivos
- `src/app.js` — app: pantallas, botones, deck
- `src/core_deck.js` — motor de audio (key lock con WSOLA, loops, fades); corre en el AudioWorklet
- `src/worklet.js` — envoltura del AudioWorklet
- `src/analysis.js` — BPM, grid pegado a los golpes, key (Open Key / Camelot); corre en un Web Worker
- `src/index.html` — plantilla
- `assets/` — Rubik y Righteous (SIL OFL), carita y logo de Monokromo
- `test/` — pruebas: `node test/test_deck.js` (key lock), `node test/test_analysis.js` (BPM/key),
  `node test/test_grid.js` (grid); `ui_test.py`, `func_test.py`, `grid_ui_test.py` corren la app en Chrome con Playwright
