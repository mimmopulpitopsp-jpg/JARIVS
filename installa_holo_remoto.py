"""Eseguire una volta dalla cartella di JARVIS: aggiunge Holo Remote alla dashboard (con backup .bak)."""
from pathlib import Path

def patch(path, marker, block, mark="/ws/holo"):
    p = Path(__file__).parent / path
    raw = p.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    if mark in raw:
        return print("Già installato:", path)
    if marker not in raw:
        raise SystemExit(f"Punto di inserimento non trovato in {path}: file diverso, nulla modificato qui.")
    p.with_name(p.name + ".bak").write_bytes(raw.encode("utf-8"))
    p.write_bytes(raw.replace(marker, block.replace("\n", nl) + marker, 1).encode("utf-8"))
    print("Aggiornato:", path)

patch("dashboard/server.py", '        @app.websocket("/ws")', '''        @app.get("/holo", response_class=HTMLResponse)
        async def holo_page():
            return HTMLResponse((Path(__file__).parent.parent / "plugins" / "_holo" / "phone.html").read_text("utf-8"))

        @app.websocket("/ws/holo")
        async def holo_ws(websocket: WebSocket, token: str = ""):
            if not _valid(token.strip()):
                await websocket.close(code=4001)
                return
            await websocket.accept()
            from plugins._holo import server as holo
            try:
                while True:
                    msg = await websocket.receive_json()
                    if not _valid(token.strip()):
                        await websocket.close(code=4001)
                        return
                    holo.from_phone(msg)
            except WebSocketDisconnect:
                pass

''')
patch("dashboard/static/app.html", "  </header>", '    <a href="/holo" style="color:#36c8ff;margin-left:8px">Holo Desk</a>\n', mark='href="/holo"')

import json
cfg = Path(__file__).parent / "config" / "api_keys.json"
if cfg.exists():
    data = json.loads(cfg.read_text("utf-8"))
    if not data.get("dashboard_https"):
        data["dashboard_https"] = True
        cfg.write_text(json.dumps(data, indent=4), "utf-8")
    print("HTTPS attivo: sul telefono accetta l'avviso del certificato.")
else:
    print('config/api_keys.json non trovato: aggiungi "dashboard_https": true')
