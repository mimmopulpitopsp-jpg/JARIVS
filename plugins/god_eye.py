from plugins import gods_eye_view

PLUGIN = {
    "name": "god_eye",
    "description": (
        "Apre God's Eye View: il globo 3D pubblico per dati Earth, voli, navi, "
        "satelliti, meteo e telecamere. Non usare per cercare biglietti (flight_finder)."
    ),
    "parameters": {"type": "OBJECT", "properties": {}},
}

def run(parameters: dict, player=None, session_memory=None) -> str:
    return gods_eye_view.run(parameters, player=player, session_memory=session_memory)
