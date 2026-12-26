"""Private connection to the independent iPhone notification scheduler."""
import hashlib
import re
import json
import asyncio
import time
from core.paths import data_dir

ORIGIN = "https://jarvis-agenda-f94533b0.pulpitocosimoalessandro.workers.dev"
SECRET = data_dir() / "config" / "agenda_private.json"


def pc_token():
    return json.loads(SECRET.read_text("utf8"))["PC_TOKEN"]


def request(operation, payload=None):
    import requests
    token = pc_token()
    response = requests.post(ORIGIN+"/api/"+operation, json=payload or {},
                             headers={"Authorization":"Bearer "+token},
                             timeout=(4, 9), allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError(f"Agenda iPhone HTTP {response.status_code}")
    return response.json()




_wake = None


def notify_change():
    """Wake the single uploader after the SQLite transaction commits."""
    current = _wake
    if current:
        loop, event = current
        try:
            loop.call_soon_threadsafe(event.set)
        except RuntimeError:
            pass


# Only structured memories shown by the desktop memory panel. Never upload
# files, configuration, chat logs, credentials or session material.
_PRIVATE = re.compile(
    r"password|passphrase|passwd|passcode|token|credenzial|api[\s_-]*key|"
    r"chiave[\s_-]*(?:api|privata)|\bpin\b|codice (?:di accesso|segreto)|"
    r"secret|private[\s_-]*key|otp\b|cookie|bearer |AIza[\w-]+|sk-[\w-]{15,}|"
    r"\b(?:iban|cvv|cvc|codice fiscale|recovery code|codice di recupero)\b|"
    r"[a-z0-9_-]{36,}|https?://\S+[?#]|[a-z]:[\\/]|file://", re.I)


def memory_snapshot():
    from memory.config_manager import get_user_name
    from memory.memory_manager import all_entries_for_ui
    facts = []
    name = get_user_name().strip()
    if name and not _PRIVATE.search(name):
        facts.append(["identity", "user_name", name])
    # Keep identity first even if the collection grows past the Worker limit.
    size = len(json.dumps(facts, ensure_ascii=False).encode())
    for row in sorted(all_entries_for_ui(), key=lambda r: r["category"] != "identity"):
        fact = [row["category"], row["key"], row["value"]]
        if fact[0] not in ("identity", "preferences", "projects", "relationships", "wishes", "notes"):
            continue
        raw = " ".join(fact)
        if _PRIVATE.search(raw) or _PRIVATE.search(raw.replace("_", " ")):
            continue
        cost = len(json.dumps(fact, ensure_ascii=False).encode()) + 2
        if size + cost <= 103000 and fact not in facts:
            facts.append(fact)
            size += cost
    return facts


def sync_memory(status):
    from memory.config_manager import share_dashboard_memory
    if status.get("paused") or not share_dashboard_memory():
        return
    facts = memory_snapshot()
    revision = hashlib.sha256(json.dumps(facts, ensure_ascii=False).encode()).hexdigest()
    if revision != status.get("revision"):
        result = request("pc-memory", {"facts": facts, "revision": revision})
        if not result.get("ok"):
            raise RuntimeError("Copia memoria non confermata")


_look_revision = None
_look_edit = None
on_appearance = None


def appearance_changed(look):
    global _look_edit
    if _look_revision:
        scene = look.get("orb","plasma")
        _look_edit = dict(revision=_look_revision,scene="sfera" if scene=="brain" else scene,
                          motion=look.get("motion","full"),glow=int(look.get("glow",70)))


def presence():
    global _look_edit, _look_revision
    from core import alerts
    with alerts._open() as db:
        # Ignore uploads still in flight when this snapshot started.
        known = {tag for (tag,) in db.execute(
            "SELECT tag FROM ios_state WHERE id NOT IN (SELECT id FROM ios_outbox)")}
    edit = _look_edit
    answer = request("presence",{"appearance":edit}) if edit else request("presence")
    if answer.get("ok"):
        appearance = answer.get("appearance",{})
        revision = appearance.get("revision") if appearance.get("enabled") else None
        if _look_edit is edit or not revision:
            _look_edit = None
            if revision and revision!=_look_revision and on_appearance:
                on_appearance(appearance)
        else:
            _look_edit = dict(_look_edit,revision=revision)
        _look_revision = revision
        missing = known.difference(answer.get("tags", known))
        alerts.update_subscription(answer.get("subscribed"), missing)
        if "memory" in answer:
            sync_memory(answer["memory"])


def sync():
    """Prioritise cancellations, then imminent alerts. Preserve concurrent edits."""
    from core import alerts
    if not SECRET.is_file() or alerts.DB != data_dir()/"data"/"alerts.sqlite3":
        return
    with alerts._open() as db:
        row = db.execute("SELECT id,tag,op,due,text,kind FROM ios_outbox "
                         "ORDER BY op='delete' DESC,due,id LIMIT 1").fetchone()
    if not row:
        return
    key, tag, op, due, text, kind = row
    if op == "save" and due <= time.time()-3600:
        # Keep the same grace period as the cloud push retry queue.
        answer = {"ok": True, "expired": True}
    elif op == "save":
        answer = request(op, dict(id=tag, due=round(due*1000), text=text, kind=kind))
    else:
        answer = request("delete", dict(id=tag))
    if not answer.get("ok"):
        raise RuntimeError("Sincronizzazione non confermata")
    with alerts._open() as db:
        if db.execute("DELETE FROM ios_outbox WHERE id=? AND op=? AND tag=?", (key,op,tag)).rowcount:
            if answer.get("expired"):
                db.execute("DELETE FROM ios_state WHERE id=? AND tag=?", (key,tag))
            elif op=="save" and "subscribed" in answer:
                db.execute("UPDATE ios_state SET status=? WHERE id=?",
                           ("Sincronizzato" if answer.get("subscribed") else "Attiva le notifiche su iPhone",key))
    return True


async def run():
    global _wake
    event = asyncio.Event()
    _wake = (asyncio.get_running_loop(), event)
    delay = 1
    async def heartbeat():
        while True:
            try:
                await asyncio.to_thread(presence)
            except Exception as exc:
                print(f"[Dashboard] {type(exc).__name__}")
            await asyncio.sleep(30)

    pulse = asyncio.create_task(heartbeat())
    try:
        while True:
            event.clear()
            try:
                sent = await asyncio.to_thread(sync)
                delay = .05 if sent else 2
            except Exception as exc:
                from core.diagnostics import incident
                incident("agenda_sync")
                print(f"[Agenda iPhone] {type(exc).__name__}")
                delay = min(30, max(2,delay*2))
            try:
                await asyncio.wait_for(event.wait(), delay)
            except TimeoutError:
                pass
    finally:
        _wake = None
        pulse.cancel()
        await asyncio.gather(pulse, return_exceptions=True)
