import time
from core import gemini
from plugins._holo import server

MUSCLES = "petto, dorso, spalle, bicipiti, tricipiti, addome, glutei, quadricipiti, femorali, polpacci"
S, N = {"type": "STRING"}, {"type": "NUMBER"}
PLUGIN = {
    "name": "body_lab",
    "description": ("Corpo umano 3D olografico: registra serie di allenamento che l'utente comunica "
                    "(action=log), risponde a domande di anatomia (action=ask) o apre la vista (action=open)."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "open, log oppure ask"},
        "exercise": S, "muscle": {"type": "STRING", "description": "Muscolo principale: " + MUSCLES},
        "sets": N, "reps": N, "weight_kg": N, "heart_rate": N,
        "question": {"type": "STRING", "description": "Domanda di anatomia"}}, "required": ["action"]},
}

def run(parameters: dict, player=None) -> str:
    try:
        a, m = parameters.get("action", "open"), str(parameters.get("muscle", "")).lower()
        if a == "log":
            if m not in MUSCLES.split(", "):
                return "Per quale muscolo? Scegli tra: " + MUSCLES
            row = {k: parameters.get(k, 0) for k in ("exercise", "sets", "reps", "weight_kg", "heart_rate")}
            row.update(sets=int(row["sets"]), reps=int(row["reps"]), weight_kg=float(row["weight_kg"]))
            if row["sets"] <= 0 or row["reps"] <= 0 or row["weight_kg"] < 0:
                raise ValueError("Valori allenamento non validi")
            row.update(muscle=m, time=time.time())
            server.append_workout(row)
            server.focus.update(muscle=m)
            return f"Registrato: {row['exercise']}, {row['sets']}x{row['reps']} a {row['weight_kg']} kg."
        if a == "ask":
            ans = gemini.text("Rispondi in italiano, massimo 80 parole, da esperto di anatomia: "
                              + str(parameters.get("question", "")), tier=gemini.FAST)
            server.focus.update(muscle=m, answer=ans, n=server.focus["n"] + 1)
            return ans
        server.open_page("body.html")
        return "Body Lab aperto."
    except Exception as e:
        return f"Errore Body Lab: {e}"
