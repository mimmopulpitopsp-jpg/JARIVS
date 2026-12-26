import time
from core import gemini
from plugins._holo import server

MUSCLES = ", ".join(server.MUSCLES)
ALIASES = {"schiena": "dorso", "pettorali": "petto", "addominali": "addome",
           "dorsali": "dorso", "deltoidi": "spalle", "ischiocrurali": "femorali"}
EXERCISES = {"panca piana": "petto", "piegamenti": "petto", "flessioni": "petto",
             "trazioni": "dorso", "rematore": "dorso", "squat": "quadricipiti",
             "curl": "bicipiti", "plank": "addome", "crunch": "addome",
             "hip thrust": "glutei", "leg curl": "femorali", "alzate laterali": "spalle"}
S, N = {"type": "STRING"}, {"type": "NUMBER"}
PLUGIN = {
    "name": "body_lab",
    "description": ("Allenamento: per i 7 km salva il tempo totale in secondi (run), leggi record e passo (record), "
                    "apri scheda Muay Thai (muay_thai) o vista corsa (running). Corpo 3D: registra serie "
                    "(action=log), riepiloga gli ultimi 7 giorni (summary), ricorda l’ultima serie (last), risponde a domande di anatomia (action=ask) o apre la vista (action=open)."),
    "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "enum": ["open", "log", "ask", "summary", "last", "run", "record", "muay_thai", "running"]},
        "seconds": {"type": "NUMBER", "description": "Tempo complessivo sui 7 km, pause incluse, in secondi"},
        "day": {"type": "STRING", "description": "Data della corsa YYYY-MM-DD, predefinita oggi"},
        "exercise": S, "muscle": {"type": "STRING", "description": "Muscolo principale: " + MUSCLES},
        "sets": N, "reps": N, "weight_kg": N, "heart_rate": N,
        "question": {"type": "STRING", "description": "Domanda di anatomia"}}, "required": ["action"]},
}

def run(parameters: dict, player=None) -> str:
    try:
        a = str(parameters.get("action", "open")).strip().lower()
        if a in ("muay_thai", "running"):
            server.open_page("body.html#" + a)
            return "Scheda Muay Thai aperta." if a == "muay_thai" else "Corsa 7 km aperta."
        if a in ("run", "record"):
            prefix = ""
            if a == "run":
                if not parameters.get("seconds"):
                    return "In quanto tempo hai completato i 7 km?"
                prefix = "Corsa salvata. " if server.save_run(parameters) else "Corsa già presente. "
            entries = server.runs()
            if not entries:
                return "Nessun tempo registrato sui 7 km."
            best = min(r["seconds"] for r in entries)
            last = entries[-1]["seconds"]
            def stamp(t):
                return f"{t // 60}:{t % 60:02d}"
            return (prefix + f"Ultima corsa in {stamp(last)}, passo {stamp(round(last/7))} al km. "
                    f"Miglior tempo sui 7 km: {stamp(best)}.")
        m = str(parameters.get("muscle") or "").strip().lower()
        m = ALIASES.get(m, m)
        exercise = " ".join(str(parameters.get("exercise") or "").split())
        if m and m not in server.MUSCLES:
            return "Quale gruppo muscolare? " + MUSCLES
        if a == "log":
            m = m or EXERCISES.get(exercise.lower())
            if not m:
                return "Per quale muscolo? " + MUSCLES
            row = server.save_workout(m, parameters.get("reps", 0), parameters.get("weight_kg", 0),
                                      parameters.get("sets", 1), exercise, parameters.get("heart_rate", 0))
            return f"Registrato: {row['exercise']}, {row['sets']}×{row['reps']} a {row['weight_kg']:g} kg."
        if a in ("summary", "last"):
            now = time.time()
            rows = [r for r in server.workouts() if (not m or r.get("muscle") == m)
                    and (not exercise or str(r.get("exercise")).casefold() == exercise.casefold())
                    and 0 <= now - r.get("time", 0) <= (604800 if a == "summary" else now)]
            if not rows:
                return "Nessuna serie trovata per questa selezione."
            if a == "last":
                r = max(rows, key=lambda x: x["time"])
                return f"Ultima serie registrata: {r['exercise']}, {r['sets']}×{r['reps']} a {r['weight_kg']:g} kg."
            volume = sum(r["sets"] * r["reps"] * r["weight_kg"] for r in rows)
            reps = sum(r["sets"] * r["reps"] for r in rows)
            return f"Ultimi 7 giorni: {sum(r['sets'] for r in rows)} serie, {reps} ripetizioni, {volume:g} kg di volume."
        if a == "ask":
            question = str(parameters.get("question") or "").strip()
            if not question:
                return "Che cosa vuoi sapere sul corpo umano?"
            ans = gemini.text("Rispondi in italiano, massimo 80 parole, da esperto di anatomia: "
                              + question, tier=gemini.FAST)
            if not ans:
                return "Risposta di anatomia non disponibile al momento."
            server.set_focus(m, ans)
            return ans
        if a != "open":
            return "Azione Body Lab non riconosciuta."
        server.set_focus(m)
        server.open_page("body.html#strength" if m else "body.html")
        return "Body Lab aperto."
    except Exception as e:
        return f"Errore Body Lab: {e}"
