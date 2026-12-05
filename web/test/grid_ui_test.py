"""En Chrome: el grid cae en los golpes, el hotcue se guarda justo en el golpe y Y reinicia."""
import asyncio, sys, json
from playwright.async_api import async_playwright
URL = 'file://' + sys.argv[1]
WAV = sys.argv[2] if len(sys.argv) > 2 else '/tmp/music/Prueba - Grid.wav'
FIRST = float(sys.argv[3]) if len(sys.argv) > 3 else 6.327735186836346
T = 60 / (float(sys.argv[4]) if len(sys.argv) > 4 else 123.37)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--autoplay-policy=no-user-gesture-required'])
        pg = await b.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(600); await pg.keyboard.press('Enter'); await pg.wait_for_timeout(400)
        await pg.set_input_files('#files', [WAV]); await pg.wait_for_timeout(300)
        await pg.evaluate("MK.loadTrack(MK.st.lib[0])"); await pg.wait_for_timeout(3500)
        r = await pg.evaluate("({bpm: MK.st.track.bpmRaw, off: MK.st.track.offset, cue: MK.st.cue})")
        out = {'bpm': r['bpm'], 'primer_beat_error_ms': (r['off'] - FIRST) * 1000, 'cue_en_primer_golpe_ms': (r['cue'] - FIRST) * 1000}
        # hotcue: presionar 25 ms después del golpe 12 → debe quedar en el golpe
        target = FIRST + 12 * T
        await pg.evaluate(f"seek({target - 1.0})"); await pg.wait_for_timeout(200)
        await pg.keyboard.press('Enter')
        await pg.wait_for_function(f"MK.posNow() >= {target + 0.025}", polling=1)
        await pg.keyboard.down('Shift'); await pg.keyboard.press('l'); await pg.keyboard.up('Shift')
        h = await pg.evaluate('MK.st.hot[0]')
        out['hotcue_error_ms'] = (h - target) * 1000
        # Y: toque corto sonando no reinicia; mantener sí
        await pg.keyboard.press('j'); await pg.wait_for_timeout(200)
        out['toque_corto_no_reinicia'] = await pg.evaluate('MK.posNow()') > 8
        await pg.keyboard.down('j'); await pg.wait_for_timeout(700); await pg.keyboard.up('j'); await pg.wait_for_timeout(150)
        out['mantener_reinicia_pos'] = await pg.evaluate('MK.posNow()')
        await pg.keyboard.press('Enter'); await pg.wait_for_timeout(300)
        await pg.evaluate("seek(20)"); await pg.wait_for_timeout(200)
        await pg.keyboard.press('j'); await pg.wait_for_timeout(300)
        out['parado_reinicia_pos'] = await pg.evaluate('MK.posNow()')
        await pg.evaluate(f"seek({max(0, FIRST - 1.2)})"); await pg.wait_for_timeout(300)
        await pg.locator('#scr').screenshot(path='/tmp/shots/grid.png')
        print(json.dumps(out, indent=1)); print('errores', errs)
        await b.close()
asyncio.run(main())
