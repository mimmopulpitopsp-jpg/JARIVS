"""Supervised desktop loop shared by voice, HUD and the paired dashboard."""
from __future__ import annotations

import hashlib
import re
import threading
import time

from core import confirm
from plugins import _sky_model as model
from plugins._screen_agent import is_sensitive
from plugins._sky_window import Driver, Unavailable, select

# The model is advisory. It never supplies code, coordinates, a window handle,
# arbitrary keystrokes or text from a different application.
_MANUAL = re.compile(
    r"\b(invia\w*|send|submit|pubbli\w*|post|publish|condividi|share|acquista\w*|compra\w*|buy|order|"
    r"pag[ao]\w*|checkout|pay|delete|elimina\w*|cancella\w*|remove|rimuovi|formatta|conferma\w*|confirm|"
    r"salva|save|installa\w*|install|autorizza\w*|allow|consenti|accedi|login|sign in|password|"
    r"privilegi|permessi|sicurezza|esegui|run|terminale|powershell|cmd|indirizzo e ricerca|address and search)\b", re.I)
_ARROW_KEYS = {"up": "freccia su", "down": "freccia giù", "left": "freccia sinistra", "right": "freccia destra"}
_GAME_REQUEST = re.compile(r"\b(?:2048|gioc\w*|videogioc\w*|game|play)\b", re.I)
_CHESS_REQUEST = re.compile(r"\b(?:scacchi|chess)\b", re.I)
_CHESS_MOVE = re.compile(
    r"(?<![a-z0-9])([a-h][1-8])\s*(?:-|–|—|→|->|\b(?:a|to)\b)\s*([a-h][1-8])(?![a-z0-9])",
    re.I,
)
_CHESS_ORDERED_MOVE = re.compile(
    r"\bprima\b.{0,120}?\b([a-h][1-8])\b.{0,120}?\bpoi\b.{0,80}?\b([a-h][1-8])\b",
    re.I,
)
_CHESS_SQUARE = re.compile(r"(?<![a-z0-9])([a-h][1-8])(?![a-z0-9])", re.I)
_CHESS_PIECE = re.compile(
    r"\b(?:pedone|pawn|cavallo|knight|alfiere|bishop|torre|rook|regina|queen|re|king)\b",
    re.I,
)
_CHESS_BOARD_CONTROL = re.compile(
    r"\b(?:scacchiera|board|casella|square|pedone|pawn|cavallo|knight|alfiere|bishop|"
    r"torre|rook|regina|queen|re|king)\b",
    re.I,
)


def allowed():
    from core import inputlock
    from core.security_center import is_plugin_action_allowed
    from memory.config_manager import get_plugin_enabled
    if inputlock.held() or not get_plugin_enabled("openskydive") or not is_plugin_action_allowed("openskydive"):
        raise Unavailable("PC bloccato o plugin non autorizzato.")


def prepare(hint, local, prefer_foreground=False):
    from core import gemini
    allowed()
    window = select(hint, prefer_foreground=prefer_foreground)
    return window, model.LOCAL if local or not gemini.api_key() else model.DEFAULT


def check_step(reply, rows, goal):
    if not isinstance(reply, dict):
        raise Unavailable("Risposta del modello non valida.")
    action, idx, value, evidence = (reply.get(k) for k in ("action", "target", "value", "evidence"))
    if (type(idx) is not int or not isinstance(value, str) or not isinstance(evidence, str)
            or len(evidence) > 250 or len(value) > 180):
        raise Unavailable("Risposta del modello incompleta.")
    if action == "help":
        if _is_chess_task(goal) and not _accessible_chess_squares(rows):
            raise Unavailable(
                "Non trovo controlli accessibili separati con le coordinate delle caselle in questa finestra. "
                "Per evitare mosse sbagliate, Dive si è fermato senza cliccare."
            )
        raise Unavailable("Serve il tuo intervento. Controlla la finestra.")
    if action == "done":
        if idx or value or len(evidence.strip()) < 4 or not any(
                evidence.strip().casefold() in r["name"].casefold() for r in rows if r["role"] == "Text"):
            raise Unavailable("Il risultato proposto non compare nel testo della finestra. Verifica manualmente.")
        return evidence.strip()
    if action == "key":
        key = value.casefold()
        if idx != 0 or key not in _ARROW_KEYS or not _GAME_REQUEST.search(goal):
            raise Unavailable("Sono ammesse solo frecce direzionali per un gioco richiesto esplicitamente.")
        return "Premi " + _ARROW_KEYS[key]
    row = next((r for r in rows if r["id"] == idx), None)
    if not row or not row["enabled"] or not row["name"] or not row["name"].isprintable():
        raise Unavailable("Controllo non disponibile o senza etichetta. Usa la modalità guidata esterna.")
    name = row["name"]
    if is_sensitive(name) or _MANUAL.search(name):
        raise Unavailable("Passaggio riservato a te. Completa l'operazione manualmente.")
    if action == "type" and row["role"] == "Edit" and row.get("empty"):
        if (value.strip() and value.isprintable() and value in goal and not is_sensitive(value)
                and not re.search(r"://|^(?:=|@|\+|-)|\b(?:file|javascript|data):", value, re.I)):
            return f'Scrivi «{value}» in «{name}»'
    elif action == "click" and not value and row["role"] in (
            "Button", "RadioButton", "CheckBox", "TabItem", "ListItem", "Hyperlink", "ComboBox", "MenuItem"):
        return f'Seleziona «{name}»'
    raise Unavailable("Il passaggio proposto non corrisponde a un comando consentito.")


def _chess_move(text):
    ordered = _CHESS_ORDERED_MOVE.search(str(text or ""))
    if ordered:
        return ordered.group(1).lower(), ordered.group(2).lower()
    matches = list(_CHESS_MOVE.finditer(str(text or "")))
    if len(matches) != 1:
        return None
    return matches[0].group(1).lower(), matches[0].group(2).lower()


def _is_chess_task(goal):
    return bool(_CHESS_REQUEST.search(goal) or (_CHESS_PIECE.search(goal) and _CHESS_SQUARE.search(goal)))


def _chess_square(name):
    matches = _CHESS_SQUARE.findall(str(name or ""))
    return matches[0].lower() if len(matches) == 1 else None


def _accessible_chess_squares(rows):
    clickable = ("Button", "RadioButton", "TabItem", "ListItem")
    return any(
        row.get("enabled") and row.get("role") in clickable and _chess_square(row.get("name"))
        for row in rows
    )


def _guard_chess_step(reply, rows, goal, move, stage):
    if not _is_chess_task(goal):
        return move, stage, ""
    action = reply["action"]
    if stage == 2:
        if action == "done":
            return move, stage, ""
        raise Unavailable(
            "Ho inviato i clic della mossa, ma non posso verificare il risultato; "
            "non eseguo altri clic sulla scacchiera."
        )
    if action in ("key", "type"):
        raise Unavailable("Per gli scacchi non invio tasti o testo: usa una mossa con caselle accessibili.")
    if action != "click":
        return move, stage, ""

    row = next((item for item in rows if item["id"] == reply["target"]), None)
    square = _chess_square(row["name"]) if row else None
    if square is None:
        if stage or (row and _CHESS_BOARD_CONTROL.search(row["name"])):
            raise Unavailable(
                "Controllo della scacchiera non identificabile come casella. Nessun clic eseguito."
            )
        return move, stage, ""

    proposed = _chess_move(reply.get("evidence"))
    if move is None:
        move = proposed
    elif proposed and proposed != move:
        raise Unavailable("La spiegazione propone una mossa diversa da quella richiesta. Nessun clic eseguito.")
    if move is None:
        raise Unavailable(
            "Non clicco una casella senza una mossa esplicita, per esempio «d2-d4». Nessun clic eseguito."
        )

    expected = move[stage]
    if square != expected:
        raise Unavailable(
            f"Clic annullato: per la mossa {move[0]}-{move[1]} era prevista la casella "
            f"{expected}, non {square}."
        )
    return move, stage + 1, f"Seleziona {square} per la mossa {move[0]}-{move[1]}"


def _model_unavailable(selected, exc):
    detail = " ".join(str(exc).split())
    detail = re.sub(
        r"(?i)(api[_ -]?key|authorization|bearer)(\s*[:=]\s*)\S+",
        r"\1\2[omesso]", detail)
    detail = re.sub(r"\b(?:AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z_-]{20,})\b",
                    "[credenziale omessa]", detail)[:160]
    diagnostic = type(exc).__name__ + (f": {detail}" if detail else "")
    return Unavailable(f"Errore con il modello {selected} ({diagnostic}).")


class Cancelled(Exception):
    pass


class Reobserve(Exception):
    pass


class Session:
    def __init__(self, window, selected, goal, mode, publish, driver=None):
        self.window, self.model, self.goal, self.mode = window, selected, goal, mode
        self.driver = driver or Driver(window)
        self.publish = publish
        self.stopped = threading.Event()
        self.paused = threading.Event()
        self.revision = 0
        self.steps = []
        self.waited = 0.0
        self.deadline = time.monotonic() + 600
        self.key = f"jarvis-dive-step-{id(self)}"

    def pause(self):
        self.revision += 1
        self.paused.set()
        confirm.withdraw(self.key)

    def resume(self):
        self.paused.clear()

    def stop(self):
        self.stopped.set()
        confirm.withdraw(self.key)

    def _guard(self, revision=None):
        if self.stopped.is_set():
            raise Cancelled
        if time.monotonic() >= self.deadline:
            raise Unavailable("Limite di dieci minuti raggiunto.")
        if revision is not None and (self.paused.is_set() or self.revision != revision):
            raise Reobserve
        allowed()

    def _wait(self):
        start = time.monotonic()
        while self.paused.is_set():
            self._guard()
            self.stopped.wait(.15)
        self.waited += time.monotonic() - start

    def run(self):
        # UI Automation needs a COM apartment on the worker thread.
        import pythoncom
        pythoncom.CoInitialize()
        try:
            self._loop()
        except Cancelled:
            self.publish(phase="stopped", summary="Procedura interrotta.")
        except Unavailable as exc:
            self.publish(phase="failed", failure=str(exc), summary="")
        except Exception as exc:
            self.publish(phase="failed", failure=f"Controllo interrotto ({type(exc).__name__}). Verifica l'app.", summary="")
        finally:
            confirm.withdraw(self.key)
            pythoncom.CoUninitialize()

    def _loop(self):
        seen = set()
        last_input = None
        chess_move = _chess_move(self.goal) if _is_chess_task(self.goal) else None
        chess_stage = 0
        while True:
            self._wait()
            revision = self.revision
            signature = None
            try:
                self._guard(revision)
                self.publish(phase="working", summary="Analisi della finestra autorizzata")
                stamp = self.driver.input_stamp()
                if last_input is not None and stamp != last_input:
                    seen.clear()
                last_input = stamp
                rows, png, token = self.driver.observe()
                self._guard(revision)
                try:
                    reply = model.decide(self.model, self.goal, rows, png, self.steps)
                except Exception as exc:
                    self._guard(revision)
                    fallback = model.fallback_for(self.model, exc)
                    if fallback is None:
                        raise _model_unavailable(self.model, exc) from None
                    self.model = fallback
                    self.publish(
                        model=fallback,
                        summary=f"{model.DEFAULT} sovraccarico; passo a {fallback}.",
                    )
                    try:
                        reply = model.decide(self.model, self.goal, rows, png, self.steps)
                    except Exception as fallback_exc:
                        self._guard(revision)
                        raise _model_unavailable(self.model, fallback_exc) from None
                self._guard(revision)
                if self.driver.input_stamp() != stamp:
                    self.pause()
                    self.publish(phase="paused", summary="Rilevato input personale. Di’ «Riprendi l’attività».")
                    continue
                title = check_step(reply, rows, self.goal)
                chess_move, chess_stage, chess_title = _guard_chess_step(
                    reply, rows, self.goal, chess_move, chess_stage
                )
                if chess_title:
                    title = chess_title
                if reply["action"] == "done":
                    self.publish(phase="done", summary=title, verdict="Testo riscontrato nella finestra")
                    return
                if self.mode == "dry":
                    self.publish(phase="done", summary=title, verdict="Anteprima del prossimo passo")
                    return
                state = hashlib.sha256(png).digest() if reply["action"] == "key" else str(rows)
                signature = (state, title)
                if signature in seen:
                    raise Unavailable("Passaggio già proposto su una schermata invariata. Controlla l'app.")
                seen.add(signature)
                if self.mode == "guide":
                    self.pause()
                    self.steps.append(title)
                    self.publish(phase="paused", steps=list(self.steps), summary=title + ". Poi di’ «Riprendi l’attività».")
                    continue
                stamp = self.driver.input_stamp()

                def guard():
                    self._guard(revision)
                    if self.driver.input_stamp() != stamp:
                        self.pause()
                        self.publish(phase="paused", summary="Input personale. Riprendi per riesaminare.")
                        raise Reobserve

                guard()
                self.driver.perform(token, reply["action"], reply["target"], reply["value"], guard)
                last_input = stamp
                self.steps.append(title)
                self.publish(phase="working", steps=list(self.steps), summary="Verifico l'esito")
                self.stopped.wait(.45)
            except Reobserve:
                seen.discard(signature)
                continue
