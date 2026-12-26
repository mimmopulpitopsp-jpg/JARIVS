"""Last-mile guard for GUI delegation. Keep models out of routine actions."""
import re
from .connectors import development_intent


_APP_SEQUENCE = re.compile(
    r"^\s*(?:apri|avvia|lancia|open|launch)\s+(.+?)\s+(?:e|poi|and|then)\s+(.+)$",
    re.I,
)
_DESKTOP_FOLLOW_UP = re.compile(
    r"\b(?:scrivi|digita|inserisci|compila|clicca|seleziona|premi|"
    r"write|type|enter|fill|click|select|press)\b",
    re.I,
)


def split_app_task(goal):
    match = _APP_SEQUENCE.fullmatch(" ".join(str(goal or "").split()))
    if not match or not _DESKTOP_FOLLOW_UP.search(match[2]):
        return None
    return match[1].strip(), match[2].strip()


def _goal(goal):
    # Naming a driver must never turn a simple action into a desktop session.
    text = " ".join(str(goal or "").split())
    text = re.sub(r"^(?:hey |ehi )?jarvis[,\s]+(?!dive\b)", "", text, flags=re.I)
    driver = r"(?:open\s*sky\s*dive|jarvis[\s_-]*dive|modalit[àa]\s+dive|dive)"
    text = re.sub(rf"^(?:usa\s+)?{driver}\b[,: ]*(?:anche )?(?:per )?", "", text, flags=re.I)
    text = re.sub(rf"\s+con {driver}[.!]?$", "", text, flags=re.I)
    return re.sub(r"^aprire ", "apri ", text, flags=re.I)


def route(goal):
    text = _goal(goal).lower()
    if development_intent(text) or re.search(r"\b(refactor|(?:modifica|migliora|correggi|sviluppa|fix).*(?:codex|sorgent[ei]|\.py))\b", text):
        return "background_tasks"
    if re.match(r"^(?:come (?:si |faccio|funziona|posso)|perch[ée]|cosa |che cos|quali |spiega|calcola|che ora|quanto fa|quando|che tempo)", text):
        return "risposta diretta"
    for pattern, tool in (
        (r"\b(promemoria|sveglia|timer|ricordami|reminder|alarm)\b", "reminder"),
        (r"\b(agenda|calendario|calendar)\b", "calendar_control"),
        (r"\b(spotify|playlist)\b", "spotify_control"),
        (r"\b(home assistant|presa smart)\b", "home_assistant"),
        (r"\bgmail\b", "gmail_control"),
        (r"\bgoogle drive\b", "google_drive_control"),
        (r"\bnotion\b", "notion_control"),
        (r"\btrello\b", "trello_control"),
        (r"\bjira\b", "jira_control"),
        (r"\b(routine|automazione)\b", "routines"),
        (r"\b(leggi|consulta|riassumi|analizza|apri)\b.{0,30}\b(documento|pdf|file)\b", "file_processor"),
    ):
        if re.search(pattern, text):
            return tool
    if split_app_task(text) or re.search(r"\b(?:gioca|giocare|play)\b.{0,60}\b2048\b", text):
        return "openskydive"
    if re.search(r"\b(compila|riempi|clicca|click|seleziona|scorri|trascina|fill|"
                 r"premi|spunta|navigate|select|drag|doppio clic|fai clic|esporta|export)\b", text) or (
            re.search(r"\b(scrivi|digita|inserisci|completa|esegui|write|type|enter|complete)\b", text)
            and re.search(r"\b(campo|finestra|modulo|form|schermata|casella|wizard|procedura|menu|field|dialog|window)\b", text)):
        return "openskydive"
    if re.search(r"^(?:apri|avvia|lancia|open|launch)\b", text):
        return "open_app"
    return "strumento nativo o risposta diretta"


def direct_request(goal, tool):
    """Translate only operations with an unambiguous schema."""
    goal = _goal(goal)
    if tool == "background_tasks":
        return {"action":"start", "agent":development_intent(goal) or "development", "task":goal}
    if tool == "spotify_control" and re.fullmatch(r"(?:metti in pausa|pausa|pause) spotify[.!]?", goal, re.I):
        return {"action":"pause"}
    if tool == "reminder":
        from datetime import datetime, timedelta
        match = re.fullmatch(r"(?:metti|imposta|crea) (?:una |la )?sveglia (domani )?alle (\d{1,2})(?:[:.](\d{2}))?[.!]?", goal, re.I)
        if match and int(match[2]) < 24 and int(match[3] or 0) < 60:
            now = datetime.now()
            when = now.replace(hour=int(match[2]), minute=int(match[3] or 0), second=0, microsecond=0)
            if match[1] or when <= now:
                when += timedelta(days=1)
            return dict(kind="alarm", date=when.strftime("%Y-%m-%d"), time=when.strftime("%H:%M"))
    if tool == "open_app":
        match = re.fullmatch(r"(?:apri|avvia|lancia|open|launch) ([\w -]{1,60})[.!]?", goal, re.I)
        if match and not re.search(r"\b(e|poi|and|then|sito|browser)\b", match[1], re.I):
            return {"app_name":match[1]}
