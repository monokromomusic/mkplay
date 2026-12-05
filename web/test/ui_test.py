"""Prueba de la app en Chrome headless: pantallas, carga, análisis, key lock, hotcues, loop."""
import asyncio, sys, json
from playwright.async_api import async_playwright

URL = 'file://' + sys.argv[1]
OUT = '/tmp/shots/'

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome',
                                    args=['--autoplay-policy=no-user-gesture-required'])
        pg = await b.new_page(viewport={'width': 1100, 'height': 900})
        errs = []
        pg.on('console', lambda m: errs.append(m.type + ': ' + m.text) if m.type in ('error', 'warning') else None)
        pg.on('pageerror', lambda e: errs.append('pageerror: ' + str(e)))
        await pg.goto(URL)
        await pg.wait_for_timeout(900)
        scr = pg.locator('#scr')
        await scr.screenshot(path=OUT + '0_splash.png')
        await pg.keyboard.press('Enter')
        await pg.wait_for_timeout(600)
        await scr.screenshot(path=OUT + '1_deck_vacio.png')
        await pg.keyboard.press('Tab')   # SELECT tap -> Música
        await pg.wait_for_timeout(200)
        await scr.screenshot(path=OUT + '2_musica_vacia.png')
        await pg.set_input_files('#files', ['/tmp/music/Monokromo - Prueba Acid House.wav', '/tmp/music/Tribalia - Groove Test.mp3'])
        await pg.wait_for_timeout(6000)
        await scr.screenshot(path=OUT + '3_musica.png')
        await pg.keyboard.press('l')     # A = cargar
        await pg.wait_for_timeout(2500)
        st = await pg.evaluate("({bpm: MK.st.track && MK.st.track.bpmRaw, key: MK.st.track && MK.st.track.key, off: MK.st.track && MK.st.track.offset, cue: MK.st.cue, screen: MK.st.screen})")
        print('tras cargar', st)
        await pg.keyboard.press('Enter')  # play
        await pg.wait_for_timeout(1500)
        # hotcue A (Shift + L)
        await pg.keyboard.down('Shift'); await pg.keyboard.press('l'); await pg.keyboard.up('Shift')
        await pg.wait_for_timeout(1200)
        await pg.keyboard.press('k')      # loop
        for _ in range(6): await pg.keyboard.press('ArrowUp')  # pitch +
        await pg.wait_for_timeout(700)
        await scr.screenshot(path=OUT + '4_deck_tocando.png')
        pos1 = await pg.evaluate('MK.posNow()')
        await pg.wait_for_timeout(1500)
        pos2 = await pg.evaluate('MK.posNow()')
        st2 = await pg.evaluate("({loop: MK.st.loop, hot: MK.st.hot, pitch: MK.st.pitch, playing: MK.st.playing})")
        print('pos', pos1, pos2, st2)
        # SHIFT mantenido -> vista de shift
        await pg.keyboard.down('Shift'); await pg.wait_for_timeout(300)
        await scr.screenshot(path=OUT + '5_deck_shift.png')
        await pg.keyboard.up('Shift')
        await pg.keyboard.press('k')      # loop fuera
        # hotcue: disparar A mientras toca debe saltar al hotcue (no re-guardar)
        h = await pg.evaluate('MK.st.hot[0]')
        await pg.wait_for_timeout(1500)
        await pg.keyboard.down('Shift'); await pg.keyboard.press('l'); await pg.keyboard.up('Shift')
        await pg.wait_for_timeout(300)
        after = await pg.evaluate('[MK.st.hot[0], MK.posNow()]')
        print('hotcue guardado', h, '-> tras disparar', after)
        # pantallas
        await pg.keyboard.press('Tab'); await pg.wait_for_timeout(200); await scr.screenshot(path=OUT + '6_musica_cargada.png')
        await pg.keyboard.press('Tab'); await pg.wait_for_timeout(200)
        for _ in range(3): await pg.keyboard.press('ArrowDown')
        await pg.wait_for_timeout(150); await scr.screenshot(path=OUT + '7_ajustes.png')
        await pg.keyboard.press('Tab'); await pg.wait_for_timeout(200); await scr.screenshot(path=OUT + '8_info.png')
        await pg.keyboard.press('j'); await pg.keyboard.down('q'); await pg.wait_for_timeout(150); await scr.screenshot(path=OUT + '9_test.png'); await pg.keyboard.up('q')
        print('ERRORES:', json.dumps(errs, indent=1, ensure_ascii=False))
        await b.close()

asyncio.run(main())
