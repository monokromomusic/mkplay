#!/usr/bin/env python3
"""Puente Ableton Link <-> MKPLAY.

El navegador no puede hablar Link directamente (Link usa UDP multicast en la red),
así que este programita se une a la sesión Link por WiFi y se la pasa a MKPLAY
por un WebSocket local (ws://localhost:17000).

Instalar una vez:   python3 -m pip install --user aalink
Correr:             python3 link_bridge.py            (solo esta compu)
                    python3 link_bridge.py --lan      (acepta otras compus/Bricks de la red)

Mensajes (JSON):
  puente -> app   {"t":"state","tempo":124.0,"beat":512.37,"phase":0.37,"peers":1,"playing":false,"quantum":4}
  app -> puente   {"t":"tempo","bpm":124.0}
"""
import asyncio, base64, hashlib, json, struct, sys

try:
    from aalink import Link
except ImportError:
    sys.exit("Falta aalink. Instálalo con:  python3 -m pip install --user aalink")

PORT = 17000
GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
clients = set()


async def handshake(reader, writer):
    data = await reader.readuntil(b"\r\n\r\n")
    key = None
    for line in data.decode("latin-1").split("\r\n"):
        if line.lower().startswith("sec-websocket-key:"):
            key = line.split(":", 1)[1].strip().encode()
    if not key:
        writer.close()
        return False
    accept = base64.b64encode(hashlib.sha1(key + GUID).digest())
    writer.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                 b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
    await writer.drain()
    return True


def frame(payload, opcode=1):
    n = len(payload)
    head = bytes([0x80 | opcode])
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack(">H", n)
    else:
        head += bytes([127]) + struct.pack(">Q", n)
    return head + payload


async def read_frame(reader):
    b1, b2 = await reader.readexactly(2)
    opcode, n = b1 & 0x0F, b2 & 0x7F
    if n == 126:
        n = struct.unpack(">H", await reader.readexactly(2))[0]
    elif n == 127:
        n = struct.unpack(">Q", await reader.readexactly(8))[0]
    mask = await reader.readexactly(4) if b2 & 0x80 else b"\0\0\0\0"
    data = bytearray(await reader.readexactly(n))
    for i in range(n):
        data[i] ^= mask[i % 4]
    return opcode, bytes(data)


async def client(reader, writer, link):
    try:
        if not await handshake(reader, writer):
            return
        clients.add(writer)
        print("MKPLAY conectado")
        while True:
            op, data = await read_frame(reader)
            if op == 8:          # cerrar
                break
            if op == 9:          # ping
                writer.write(frame(data, 10))
                continue
            if op == 1:
                try:
                    m = json.loads(data)
                    if m.get("t") == "tempo":
                        bpm = float(m["bpm"])
                        if 20 <= bpm <= 999:
                            link.tempo = bpm
                except (ValueError, KeyError):
                    pass
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        clients.discard(writer)
        writer.close()
        print("MKPLAY desconectado")


async def broadcast(link):
    last_peers = -1
    while True:
        st = {"t": "state", "tempo": round(link.tempo, 4), "beat": link.beat, "phase": link.phase,
              "peers": link.num_peers, "playing": link.playing, "quantum": link.quantum}
        if st["peers"] != last_peers:
            last_peers = st["peers"]
            print(f"Link: {last_peers} equipo(s) en la sesión, {st['tempo']:.2f} BPM")
        msg = frame(json.dumps(st).encode())
        for w in list(clients):
            try:
                w.write(msg)
                await w.drain()
            except ConnectionError:
                clients.discard(w)
        await asyncio.sleep(0.05)


async def main():
    host = "0.0.0.0" if "--lan" in sys.argv else "127.0.0.1"
    link = Link(120)
    link.quantum = 4
    link.enabled = True
    server = await asyncio.start_server(lambda r, w: client(r, w, link), host, PORT)
    print(f"Puente Link listo en ws://{'<ip-de-esta-compu>' if host == '0.0.0.0' else 'localhost'}:{PORT}  (Ctrl+C para salir)")
    async with server:
        await asyncio.gather(server.serve_forever(), broadcast(link))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
