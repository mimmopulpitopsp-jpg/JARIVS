"""One-off spoken reminders and alarms."""
import sys
from datetime import datetime


def reminder(
    parameters: dict,
    response=None,
    player=None,
    session_memory=None,
) -> str:

    if parameters.get("kind")=="timer" or parameters.get("seconds"):
        from core.alerts import create
        try:
            key=create(dict(kind="timer",seconds=parameters.get("seconds"),text=parameters.get("message")))
            return f"Timer avviato per {parameters['seconds']} secondi (alert-{key})."
        except (ValueError,TypeError,OverflowError):
            return "Indica una durata positiva in secondi."
    date_str = parameters.get("date", "").strip()
    time_str = parameters.get("time", "").strip()
    message = (parameters.get("message") or "").strip() or (
        "È ora di svegliarsi." if parameters.get("kind") == "alarm" else "Promemoria")

    if not date_str or not time_str:
        return "Per impostare un avviso mi servono data e ora."

    try:
        target_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    except ValueError:
        return "Usa il formato AAAA-MM-GG e HH:MM."

    if target_dt <= datetime.now():
        return "L’orario è già passato. Scegli un orario futuro."

    from core.alerts import schedule
    kind = "alarm" if parameters.get("kind") == "alarm" else "reminder"
    try:
        schedule(target_dt.timestamp(), message, kind)
    except Exception as exc:
        return f"Impossibile salvare il promemoria: {exc}"
    if player:
        player.write_log(f"SYS: {date_str} {time_str} · {message[:80]}")
    from core.phone_agenda import SECRET
    delivery = (" Prima di spegnere il PC verifica in Agenda che l’iPhone sia sincronizzato."
                if SECRET.is_file() else " Lascia JARVIS aperto per l’avviso locale.")
    return (f"Avviso vocale salvato per {date_str} alle {time_str}." + delivery
            + _mirror_to_cloud(message, target_dt))


def _mirror_to_cloud(message: str, target_dt: datetime) -> str:
    """Also schedule the reminder on the cloud body, so it reaches the phone
    over Telegram even if this computer is off at that time.

    Deterministic on purpose: which of two reminder tools a model happens to
    pick must not decide whether the phone hears about it. Returns a sentence
    to append to the result, or "" when no cloud is paired — in which case this
    costs one config read and changes nothing."""
    try:
        from memory.config_manager import get_plugin_config, get_plugin_enabled
        if not (str(get_plugin_config("cloud_agent").get("pair_code") or "").strip()
                and get_plugin_enabled("cloud_agent")):
            return ""
        agent = sys.modules.get("plugins.cloud_agent")
        if agent is None or not hasattr(agent, "mirror_reminder"):
            return ""
        ok, detail = agent.mirror_reminder(message, target_dt.strftime("%Y-%m-%d %H:%M"))
    except Exception as e:
        ok, detail = False, str(e)
    if ok:
        return " It will also be sent to the user's phone over Telegram at that time."
    return f" The phone copy could not be set ({detail}) — check the separate Web Push settings."


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "reminder",
    "description": "Start a countdown timer using kind=timer and seconds, or schedule a spoken reminder or alarm using date and time. Include a message for reminders.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "kind": {"type": "STRING", "enum": ["reminder", "alarm", "timer"]},
            "seconds":{"type":"INTEGER","description":"Duration for a timer in seconds. No date or time for timers."},
            "date": {
                "type": "STRING",
                "description": "Date in YYYY-MM-DD format"
            },
            "time": {
                "type": "STRING",
                "description": "Time in HH:MM format (24h)"
            },
            "message": {
                "type": "STRING",
                "description": "Reminder message text"
            }
        },
        "required": ["kind"]
    },
    "handler": reminder,
}
