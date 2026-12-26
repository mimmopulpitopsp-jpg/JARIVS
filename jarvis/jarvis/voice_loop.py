"""Loop vocale: parola di attivazione, conversazione continua e interruzione (barge-in a parola chiave).
Le funzioni di ascolto/parlato sono iniettate: il motore e' testabile senza microfono."""
from __future__ import annotations
import threading, time

STOP_WORDS = ("basta", "stop", "zitto", "fermati")


class VoiceLoop:
    def __init__(self, listen, speak_async, stop_speak, is_speaking, ask, wake_word="jarvis", on_event=None, follow_up_turns=3):
        self.listen, self.speak_async, self.stop_speak, self.is_speaking, self.ask = listen, speak_async, stop_speak, is_speaking, ask
        self.wake, self.on_event, self.follow = wake_word.lower(), on_event or (lambda *a: None), follow_up_turns
        self.conversation_turns_left = 0
        self._stop = threading.Event(); self.thread = None; self.last_error = None

    def _say(self, text):
        self.speak_async(text)
        # barge-in: mentre parla, ascolta brevemente se l'utente dice "basta"
        while self.is_speaking():
            heard = self.listen(1)
            if heard and any(w in heard.lower() for w in STOP_WORDS):
                self.stop_speak(); self.on_event("barge_in", heard); return "interrotto"
        return "ok"

    def step(self) -> str:
        heard = self.listen(4)
        if not heard:
            if self.conversation_turns_left: self.conversation_turns_left -= 1
            return "idle"
        low = heard.lower()
        if self.conversation_turns_left == 0:                      # modalita' attesa: serve la parola di attivazione
            if self.wake not in low: return "ignored"
            cmd = low.split(self.wake, 1)[1].strip(" ,.!?")
            if not cmd:
                self._say("Dimmi."); self.conversation_turns_left = self.follow; return "woke"
            self.conversation_turns_left = self.follow
        else:
            cmd = heard
        if any(w == cmd.strip(" .!").lower() for w in STOP_WORDS + ("arrivederci", "a dopo")):
            self.conversation_turns_left = 0; self._say("A presto."); return "sleep"
        self.on_event("command", cmd)
        reply = self.ask(cmd)
        self._say(reply); return "replied"

    def start(self):
        if self.thread and self.thread.is_alive(): return False
        self._stop.clear()
        def run():
            while not self._stop.is_set():
                try: self.step()
                except Exception as e:
                    self.last_error = str(e); self.on_event("error", str(e)); time.sleep(2)
        self.thread = threading.Thread(target=run, daemon=True); self.thread.start(); return True

    def stop(self):
        self._stop.set(); self.stop_speak()

    @property
    def running(self): return bool(self.thread and self.thread.is_alive() and not self._stop.is_set())
