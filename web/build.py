#!/usr/bin/env python3
"""Arma MKPLAY en un solo HTML (fuentes, carita, logo y código adentro, funciona sin internet).
uso: python3 build.py  ->  dist/mkplay_<version>.html"""
import base64, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
rd = lambda p: open(os.path.join(HERE, p), encoding='utf-8').read()
b64 = lambda p: base64.b64encode(open(os.path.join(HERE, p), 'rb').read()).decode()

app = rd('src/app.js')
version = re.search(r"VERSION = '([^']+)', PHASE = '([^']+)'", app)
tag = f"{version.group(1)}-{version.group(2)}"
core, analysis = rd('src/core_deck.js'), rd('src/analysis.js')
worklet = core + '\n' + rd('src/worklet.js')
worker = analysis + "\nonmessage = e => { postMessage(MKA.analyze(e.data.x, e.data.sr, { env: e.data.env, envRate: e.data.envRate })); };\n"
for s in (worklet, worker, app, analysis):
    assert '</script' not in s.lower()

html = rd('src/index.html')
for k, v in {
    '__VERSION__': tag, '__RUBIK_M__': b64('assets/Rubik-Medium.woff'), '__RUBIK_B__': b64('assets/Rubik-Bold.woff'),
    '__RIGHTEOUS__': b64('assets/Righteous.woff'), '__FACE__': b64('assets/carita.png'), '__LOGO__': b64('assets/logo.png'), '__MKLOGO__': b64('assets/mkplay-logo.png'),
    '__WORKLET__': worklet, '__WORKER__': worker, '__ANALYSIS__': analysis, '__CORE__': core, '__APP__': app,
}.items():
    html = html.replace(k, v)
os.makedirs(os.path.join(HERE, 'dist'), exist_ok=True)
out = os.path.join(HERE, 'dist', f'mkplay_{tag}.html')
open(out, 'w', encoding='utf-8').write(html)
print(out, f'{len(html) / 1024:.0f} KB')
# la demo de GitHub Pages
docs = os.path.join(HERE, '..', 'docs', 'index.html')
if os.path.isdir(os.path.dirname(docs)):
    open(docs, 'w', encoding='utf-8').write(html)
    print(os.path.normpath(docs))
