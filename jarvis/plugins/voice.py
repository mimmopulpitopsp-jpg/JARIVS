"""Voice Engine: TTS (locale o ElevenLabs), STT da microfono, turno conversazionale."""
import time
from jarvis.http import request
from jarvis.plugin_base import BasePlugin, tool, PluginError


class Plugin(BasePlugin):
    name = "voice"; category = "ai"; version = "1.0.0"
    description = "Sintesi vocale (pyttsx3 / ElevenLabs), riconoscimento vocale, conversazione"
    permissions = ["voice.speak", "voice.listen"]
    dependencies = {"python": [("pyttsx3", "pyttsx3"), ("speech_recognition", "SpeechRecognition")], "plugins": []}
    docs = ("tts_provider = local | elevenlabs. La clonazione vocale NON e' implementata: richiede consenso del proprietario della voce "
            "(voice_clone_consent). Wake-word e interruzione in tempo reale: da completare lato client.")
    _engine = None
    _loop = None
    _speaking = False

    def _provider(self):
        return self.cfg.get("voice", "tts_provider", "local")

    def health(self):
        h = super().health()
        # solo il provider scelto richiede la sua chiave
        if self._provider() == "elevenlabs":
            h["missing_keys"] = self.cfg.missing({"voice": ["elevenlabs_api_key", "elevenlabs_voice_id"]})
        h["ok"] = not (h["missing_python"] or h["missing_keys"] or h["missing_plugins"]); return h

    @tool("Pronuncia un testo ad alta voce", {"text": {"type": "string"}}, ["text"], permission="voice.speak")
    def speak(self, text):
        if self._provider() == "elevenlabs":
            vid = self.cfg.get("voice", "elevenlabs_voice_id")
            audio = request("POST", f"https://api.elevenlabs.io/v1/text-to-speech/{vid}", raw=True, headers={"xi-api-key": self.cfg.get("voice", "elevenlabs_api_key")},
                            json_body={"text": text, "model_id": "eleven_multilingual_v2"})
            out = self.cfg.data_dir / f"tts_{int(time.time())}.mp3"; out.write_bytes(audio)
            return {"audio_file": str(out), "note": "riproduci il file con il lettore del client"}
        import pyttsx3
        self._engine = pyttsx3.init()
        for v in self._engine.getProperty("voices"):
            if "it" in (str(v.languages) + v.id).lower():
                self._engine.setProperty("voice", v.id); break
        self._engine.say(text); self._engine.runAndWait(); return {"spoken": True}

    @tool("Interrompe la risposta vocale in corso", permission="voice.speak")
    def stop_speaking(self):
        if self._engine: self._engine.stop()
        return {"stopped": True}

    @tool("Ascolta dal microfono e restituisce il testo", {"timeout": {"type": "integer"}}, permission="voice.listen", sensitive=True, external=True)
    def listen(self, timeout=8):
        import speech_recognition as sr
        r = sr.Recognizer()
        try:
            with sr.Microphone() as src:
                r.adjust_for_ambient_noise(src, 0.5)        # gestione del rumore
                audio = r.listen(src, timeout=timeout, phrase_time_limit=15)
        except OSError as e:
            raise PluginError(f"microfono non disponibile: {e}")
        return r.recognize_google(audio, language=self.cfg.get("voice", "language", "it-IT"))

    @tool("Un turno di conversazione: ascolta, risponde con JARVIS, parla", permission="voice.listen", sensitive=True)
    def converse_once(self):
        heard = self.listen(); reply = self.ctx.brain.ask(heard, session="voice"); self.speak(reply)
        return {"heard": heard, "reply": reply}

    # ---- conversazione continua con parola di attivazione -----------------------
    def _listen_phrase(self, timeout):
        import speech_recognition as sr
        r = sr.Recognizer()
        try:
            with sr.Microphone() as src:
                r.adjust_for_ambient_noise(src, 0.3)
                audio = r.listen(src, timeout=timeout, phrase_time_limit=10)
            return r.recognize_google(audio, language=self.cfg.get("voice", "language", "it-IT"))
        except (sr.WaitTimeoutError, sr.UnknownValueError):
            return None

    def _speak_async(self, text):
        def run():
            self._speaking = True
            try: self.speak(text)
            finally: self._speaking = False
        self._speaking = True
        import threading; threading.Thread(target=run, daemon=True).start()

    def build_loop(self, listen=None, speak_async=None, stop_speak=None, is_speaking=None):
        from jarvis.voice_loop import VoiceLoop
        return VoiceLoop(listen or self._listen_phrase, speak_async or self._speak_async, stop_speak or self.stop_speaking,
                         is_speaking or (lambda: self._speaking), lambda t: self.ctx.brain.ask(t, session="voice"),
                         wake_word=self.cfg.get("voice", "wake_word", "jarvis"),
                         on_event=lambda k, v: self.ctx.security.audit("voice", f"loop:{k}", {"v": str(v)[:200]}))

    @tool("Avvia l'ascolto continuo: attivazione con la parola 'jarvis', 'basta' interrompe la risposta", permission="voice.listen", sensitive=True)
    def start_loop(self):
        if not self._loop: self._loop = self.build_loop()
        return {"started": self._loop.start(), "wake_word": self._loop.wake}

    @tool("Ferma l'ascolto continuo", permission="voice.listen")
    def stop_loop(self):
        if self._loop: self._loop.stop()
        return {"stopped": True}

    @tool("Stato dell'ascolto continuo", permission="voice.listen")
    def loop_status(self):
        return {"running": bool(self._loop and self._loop.running), "last_error": self._loop.last_error if self._loop else None}

    def on_disable(self):
        if self._loop: self._loop.stop()
