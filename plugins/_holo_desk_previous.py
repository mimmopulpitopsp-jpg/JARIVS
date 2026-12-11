from plugins._holo import server

PLUGIN = {"name": "holo_desk", "description": "Apre Holo Desk: scrivania olografica con webcam e controllo a gesti delle mani (menu circolari, pannelli).", "parameters": {"type": "OBJECT", "properties": {}}}

def run(parameters: dict, player=None) -> str:
    try:
        server.open_page("desk.html")
        return "Holo Desk avviato."
    except Exception as e:
        return f"Errore holo_desk: {e}"
