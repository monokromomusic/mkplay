"""CUE estilo CDJ, hotcue con gate, reversa, key lock en vivo, borrar hotcue y fluidez."""
import asyncio, sys, json
from playwright.async_api import async_playwright
URL = 'file://' + sys.argv[1]
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--autoplay-policy=no-user-gesture-required'])
        pg = await b.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(600); await pg.keyboard.press('Enter'); await pg.wait_for_timeout(400)
        await pg.set_input_files('#files', ['/tmp/music/Monokromo - Prueba Acid House.wav']); await pg.wait_for_timeout(300)
        await pg.evaluate("MK.loadTrack(MK.st.lib[0])"); await pg.wait_for_timeout(2500)
        P = lambda: pg.evaluate('MK.posNow()')
        out = {}
        # CUE: pausado lejos del cue -> pone cue; mantener -> preview; soltar -> regresa
        await pg.evaluate("seek(10)"); await pg.wait_for_timeout(200)
        await pg.keyboard.press('l'); await pg.wait_for_timeout(200)
        out['cue_puesto'] = await pg.evaluate('MK.st.cue')
        await pg.keyboard.down('l'); await pg.wait_for_timeout(1000); out['preview_pos'] = await P(); out['preview_sonando'] = await pg.evaluate('MK.st.playing')
        await pg.keyboard.up('l'); await pg.wait_for_timeout(300); out['tras_soltar'] = [await P(), await pg.evaluate('MK.st.playing')]
        # play, CUE mientras suena -> regresa al cue y pausa
        await pg.keyboard.press('Enter'); await pg.wait_for_timeout(1200); await pg.keyboard.press('l'); await pg.wait_for_timeout(300)
        out['cue_en_play'] = [await P(), await pg.evaluate('MK.st.playing')]
        # hotcue con gate
        await pg.evaluate("cfg.hotGate = true; MK.st.hot[1] = 20")
        await pg.keyboard.down('Shift'); await pg.keyboard.down('k'); await pg.wait_for_timeout(800)
        out['gate_mantenido'] = [await P(), await pg.evaluate('MK.st.playing')]
        await pg.keyboard.up('k'); await pg.keyboard.up('Shift'); await pg.wait_for_timeout(300)
        out['gate_soltado'] = [await P(), await pg.evaluate('MK.st.playing')]
        # borrar hotcue: Shift + 1 (L2) + K (B)
        await pg.keyboard.down('Shift'); await pg.keyboard.down('1'); await pg.keyboard.press('k'); await pg.keyboard.up('1'); await pg.keyboard.up('Shift')
        out['hot_B_borrado'] = await pg.evaluate('MK.st.hot[1]')
        # reversa + key lock en vivo
        await pg.keyboard.press('Enter'); await pg.wait_for_timeout(500)
        a = await P(); await pg.keyboard.press('i'); await pg.wait_for_timeout(1000); bpos = await P()
        out['reversa_avanza_hacia_atras'] = bpos < a
        await pg.keyboard.press('0'); await pg.wait_for_timeout(400); await pg.keyboard.press('0'); await pg.keyboard.press('i')
        # fluidez: tiempo por cuadro
        ft = await pg.evaluate("() => new Promise(r => { const t = []; let last = performance.now(); function f(){ const n = performance.now(); t.push(n - last); last = n; if (t.length < 120) requestAnimationFrame(f); else { t.sort((a,b)=>a-b); r([t[60], t[114]]); } } requestAnimationFrame(f); })")
        out['frame_ms_mediana_p95'] = ft
        out['modo_audio'] = await pg.evaluate('audioMode')
        print(json.dumps(out, indent=1)); print('errores', errs)
        await b.close()
asyncio.run(main())
