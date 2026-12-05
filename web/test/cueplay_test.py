"""Splash / Música / Info y CUE + PLAY tipo CDJ."""
import asyncio, sys
from playwright.async_api import async_playwright
URL = 'file://' + sys.argv[1]; OUT = '/tmp/shots/'

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--autoplay-policy=no-user-gesture-required'])
        pg = await b.new_page(viewport={'width': 1100, 'height': 900})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        await pg.goto(URL); await pg.wait_for_timeout(900)
        scr = pg.locator('#scr')
        await scr.screenshot(path=OUT + 'n0_splash.png')
        await pg.keyboard.press('Enter'); await pg.wait_for_timeout(500)
        await pg.keyboard.press('Tab'); await pg.wait_for_timeout(200)
        await pg.set_input_files('#files', ['/tmp/music/Monokromo - Prueba Acid House.wav'])
        await pg.wait_for_timeout(5000)
        await scr.screenshot(path=OUT + 'n1_musica.png')
        await pg.keyboard.press('l'); await pg.wait_for_timeout(2500)   # cargar
        # en pausa y en el cue: mantener CUE -> suena; START -> sigue; soltar CUE -> sigue sonando
        await pg.keyboard.down('l'); await pg.wait_for_timeout(500)
        a = await pg.evaluate('[MK.st.playing, MK.st.cuePreview]')
        await pg.keyboard.press('Enter'); await pg.wait_for_timeout(200)
        await pg.keyboard.up('l'); await pg.wait_for_timeout(800)
        bb = await pg.evaluate('[MK.st.playing, MK.st.cuePreview, MK.posNow()]')
        print('mantener CUE', a, '-> START y soltar', bb)
        # sin START: mantener CUE y soltar regresa al cue en pausa
        await pg.keyboard.press('l'); await pg.wait_for_timeout(300)   # tocando: CUE regresa y pausa
        await pg.keyboard.down('l'); await pg.wait_for_timeout(400); await pg.keyboard.up('l'); await pg.wait_for_timeout(300)
        c = await pg.evaluate('[MK.st.playing, MK.posNow(), MK.st.cue]')
        print('solo CUE', c)
        for _ in range(3): await pg.keyboard.press('Tab'); await pg.wait_for_timeout(150)
        await scr.screenshot(path=OUT + 'n2_info.png')
        print('errores', errs)
        await b.close()
asyncio.run(main())
