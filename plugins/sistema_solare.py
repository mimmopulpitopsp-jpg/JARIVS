from plugins._holo import server

PLUGIN = {"name": "sistema_solare", "description": "Apre il Sistema Solare 3D olografico con le posizioni dei pianeti di oggi.", "parameters": {"type": "OBJECT", "properties": {}}}

def run(parameters: dict, player=None) -> str:
    try:
        server.open_page("solar.html")
        return "Sistema Solare online."
    except Exception as e:
        return f"Errore sistema_solare: {e}"
