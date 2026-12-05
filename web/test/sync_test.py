"""SYNC con Link (puente real) y clock MIDI OUT (puerto falso) en Chrome headless."""
import asyncio, sys, json, subprocess, time
from playwright.async_api import async_playwright
URL = 'file://' + sys.argv[1]
async def main():
    br = subprocess.Popen([sys.executable, 'link_bridge.py'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.2)
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--autoplay-policy=no-user-gesture-required'])
        pg = await b.new_page()
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(700)
        await pg.keyboard.press('Enter'); await pg.wait_for_timeout(500)
        await pg.set_input_files('#files', ['/tmp/music/Monokromo - Prueba Acid House.wav'])
        await pg.wait_for_timeout(500)
        await pg.evaluate("MK.loadTrack(MK.st.lib[0])"); await pg.wait_for_timeout(3000)
        # puerto MIDI falso para medir el clock
        await pg.evaluate("""() => {
          window.SENT = [];
          const port = { name: 'Falso', send: (m, at) => SENT.push([m[0], at === undefined ? performance.now() : at]) };
          midi = { inputs: new Map(), outputs: new Map([['f', port]]) };
          cfg.midiOut = '*';
          cfg.link = 'seguir'; linkConnect();
        }""")
        await pg.wait_for_timeout(800)
        # otro "equipo" pone la sesión a 126
        await pg.evaluate("() => new Promise(r => { const w = new WebSocket('ws://localhost:17000'); w.onopen = () => { w.send(JSON.stringify({t:'tempo', bpm:126})); setTimeout(() => { w.close(); r(); }, 300); }; })")
        await pg.wait_for_timeout(400)
        await pg.keyboard.press('Enter')   # play
        await pg.wait_for_timeout(500)
        await pg.keyboard.press('j')       # SYNC
        await pg.wait_for_timeout(4000)
        r = await pg.evaluate("""() => {
          const m = master(); let err = m.beat - beatIdx(posNow()); err -= Math.round(err);
          const ticks = SENT.filter(s => s[0] === 0xF8).map(s => s[1]);
          const iv = []; for (let i = 1; i < ticks.length; i++) iv.push(ticks[i] - ticks[i-1]);
          iv.sort((a,b)=>a-b); const p10 = iv[Math.floor(iv.length*0.1)], p90 = iv[Math.floor(iv.length*0.9)];
          const start = SENT.find(s => s[0] === 0xFA);
          return { sync: st.sync, pitch: st.pitch, want: (126/124 - 1) * 100, bpmNow: bpmNow(), phaseErrBeats: err, linkPeers: lk.peers, linkOk: lk.ok,
                   ticks: ticks.length, medianTickMs: iv[iv.length>>1], p10, p90, expectTickMs: 60000 / bpmNow() / 24, hasStart: !!start, toast: st.toast, nudge: st.nudge, expectWithNudge: 60000 / (bpmBase() * rate() * st.nudge) / 24 };
        }""")
        print(json.dumps(r, indent=1, ensure_ascii=False))
        print('errores', errs)
        await b.close()
    br.terminate()
asyncio.run(main())
