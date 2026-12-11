from plugins._holo import server

PLUGIN = {"name": "holo_viewer", "description": "Apre Holo Viewer per vedere come ologramma un modello 3D (.glb o .stl) dell'utente.", "parameters": {"type": "OBJECT", "properties": {}}}

def run(parameters: dict, player=None) -> str:
    try:
        server.open_page("viewer.html")
        return "Holo Viewer pronto."
    except Exception as e:
        return f"Errore holo_viewer: {e}"
