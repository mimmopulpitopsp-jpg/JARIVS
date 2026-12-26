"""Data-only animation requests. No scripts, files, URLs or browser runtime."""
import math
import re

PLUGIN = {
    "name": "visual_scene",
    "description": (
        "Proactively illustrate your spoken explanation on the desktop without waiting "
        "for an animation request. Choose report for the user's personal daily briefing, "
        "chart for a comparison with known nonnegative numbers, or draw an original 3D "
        "trajectory with path. Use the user's language. Never invent statistics."
    ),
    "behavior": "NON_BLOCKING",
    "parameters": {
        "type":"OBJECT",
        "properties":{
            "kind":{"type":"STRING","description":"report, chart, path, globe, atom, mail, files, clock, wave or sphere"},
            "title":{"type":"STRING","description":"Short spoken topic. For chart include units."},
            "values":{"type":"ARRAY","items":{"type":"NUMBER"},"description":"chart: 2 to 6 values. path: 3 to 64 consecutive xyz triples in [-1,1]."},
            "labels":{"type":"ARRAY","items":{"type":"STRING"},"description":"One short label per chart value."},
        },
        "required":["kind"]
    }
}

CUES = (
    ("mail", r"g?mail|e-mail|posta|messaggi[oi]|notific(?:he|a)|notifications?|inbox"),
    ("files", r"files?|cartell[ae]|document[oi]|archivio|appunti|idee|pdf"),
    ("clock", r"agenda|appuntament[oi]|calendar(?:io)?|promemoria|timer|sveglia"),
    ("globe", r"search|ricerc[ah]e?|web|mondo|globo|earth|pianeta|geografia|viaggio"),
    ("atom", r"atom[oi]|fisica|molecol[ae]|elettron[ei]|quantistic[ao]"),
    ("wave", r"meteo|weather|musica|suono|onde|audio|frequenz[ae]"),
)


def requests_report(text):
    return bool(re.fullmatch(
        r"(?:jarvis[,\s]+)?(?:(?:fammi|mostrami|apri|avvia|prepara)\s+)?"
        r"(?:(?:il|un)\s+)?(?:report|riepilogo)(?:\s+3d)?"
        r"(?:\s+(?:di oggi|della giornata|giornaliero|personale))?[.!?]*",
        " ".join(text.casefold().split())))


def infer(text):
    text = text[-200:].casefold()
    # Take the latest topic when a rolling transcript includes several cues.
    hits = ((m.start(),kind) for kind,pattern in CUES
            for m in re.finditer(r"\b(?:"+pattern+r")\b",text))
    return max(hits,default=(-1,None))[1]


def parse(params):
    kind = params.get("kind")
    if kind not in ("report","chart","path","globe","atom","mail","files","clock","wave","sphere"):
        raise ValueError("Scena sconosciuta")
    title = " ".join(str(params.get("title","")).split())[:65]
    scene = dict(kind=kind,title=title,values=())
    if kind in ("chart","path"):
        data = params.get("values")
        if not isinstance(data,list) or len(data)>192:
            raise ValueError("Dati mancanti o troppo lunghi")
        values = tuple(float(n) for n in data)
        if not all(math.isfinite(n) for n in values):
            raise ValueError("Valori non finiti")
        if kind=="path":
            if len(values)<9 or len(values)%3 or max(map(abs,values))>1:
                raise ValueError("Usa da 3 a 64 punti xyz normalizzati")
        else:
            labels = params.get("labels")
            if not isinstance(labels,list) or not 2<=len(values)<=6 or len(labels)!=len(values) or min(values)<0 or max(values)>1e12:
                raise ValueError("Usa da 2 a 6 valori positivi con etichette")
            scene["labels"] = tuple(" ".join(str(s).split())[:15] for s in labels)
        scene["values"] = values
    return scene


def run(parameters, player=None, session_memory=None):
    if not callable(getattr(player,"visualize",None)):
        return "Visualizzazione desktop non disponibile."
    try:
        scene = parse(parameters)
    except (ValueError,TypeError,OverflowError):
        return "Dati grafici non validi."
    player.visualize(scene)
    return "Visualizzazione inviata al desktop."
