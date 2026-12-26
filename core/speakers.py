"""Local voice matching for the current utterance. Never grants permissions."""
import asyncio
import json
import os
import re
import threading
import time
from concurrent.futures import Future
from functools import lru_cache

import numpy as np
from core import inputlock, secretstore
from core.paths import data, resource

DB = data("data", "speakers.json")
RATE = 16000
_LOCK = threading.RLock()
_profiles = None
_revision = 0


@lru_cache(maxsize=1)
def _model():
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    return ort.InferenceSession(str(resource("models","speaker","ecapa.onnx")), options,
                                providers=["CPUExecutionProvider"])


def unit(x):
    norm = np.linalg.norm(x)
    if not np.isfinite(norm) or norm < 1e-6:
        raise ValueError("Campione non valido. Riprova.")
    return x/norm


def embedding(audio, *, short=False):
    signal = np.frombuffer(audio, np.int16).astype(np.float32)
    if signal.size < (RATE*.32 if short else RATE):
        raise ValueError("Parla un po’ più a lungo.")
    signal -= signal.mean()
    levels = np.sqrt(np.mean(signal[:len(signal)//320*320].reshape(-1,320)**2, axis=1))
    voice = np.flatnonzero(levels > max(100, np.percentile(levels,95)*.12))
    if len(voice)<(13 if short else 40) or np.percentile(levels,95)<(140 if short else 220):
        raise ValueError("Voce troppo debole o breve. Avvicinati al microfono.")
    if np.mean(np.abs(signal)>32500)>.02:
        raise ValueError("Volume troppo alto. Allontanati leggermente.")
    signal = signal[max(0,voice[0]-5)*320:(voice[-1]+6)*320]/32768.
    value = _model().run(None, {"waveform":signal[None,:].astype(np.float32)})[0]
    return unit(value.reshape(192))


def profiles():
    global _profiles
    with _LOCK:
        if _profiles is None:
            rows = {}
            if DB.is_file():
                raw = secretstore.reveal(DB.read_text("utf8"), "speaker_profiles",cache=False)
                if not raw:
                    raise ValueError("Profili non leggibili con questo account.")
                rows = {k:unit(np.asarray(v,np.float32)) for k,v in json.loads(raw).items()}
            _profiles = rows
        return _profiles.copy()


def save(name, samples=None):
    global _profiles, _revision
    name = " ".join(name.split())
    if not name or len(name)>32:
        raise ValueError("Inserisci un nome di massimo 32 caratteri.")
    with _LOCK:
        rows = profiles()
        if samples is None:
            rows.pop(name,None)
        else:
            if len(samples)!=3 or np.min(np.asarray(samples)@np.asarray(samples).T)<.36:
                raise ValueError("I campioni sono troppo diversi. Ripeti in un ambiente tranquillo.")
            enrolled = unit(np.mean(samples,axis=0))
            if any(k != name and (k.casefold()==name.casefold() or float(enrolled @ v) >= .78)
                   for k,v in rows.items()):
                raise ValueError("Nome o voce già presenti. Aggiorna il profilo esistente o registra l’altra persona.")
            rows[name] = enrolled
        if inputlock.held():
            raise ValueError("Sblocca Jarvis e riprova.")
        if rows:
            text = json.dumps({k:v.tolist() for k,v in rows.items()})
            value = secretstore.protect(text,"speaker_profiles")
            if not secretstore.is_protected(value):
                raise ValueError("Protezione locale non disponibile. Profilo non salvato.")
            DB.parent.mkdir(exist_ok=True)
            tmp = DB.with_suffix(".json.tmp")
            tmp.write_text(value,"utf8")
            os.replace(tmp, DB)
        else:
            DB.unlink(missing_ok=True)
        _profiles = rows
        _revision += 1


def identify(vector, rows, *, brief=False):
    scores = sorted(((float(vector @ v), k) for k,v in rows.items()), reverse=True)
    # Short questions provide less speech. Require a clearer lead over the
    # next candidate and never force a choice between similar voices.
    minimum = .44 if brief and len(rows)>1 else .52
    if not scores or scores[0][0]<minimum or (len(scores)>1 and scores[0][0]-scores[1][0]<(.14 if brief else .09)):
        return ""
    return scores[0][1]


def identity_question(text):
    words = re.sub(r"[^a-zà-ÿ]+", "", text.casefold())
    return bool(re.fullmatch(
        r"(?:(?:ciao|ehi|hey|scusa)?(?:jarvis|giarvis)?)?"
        r"(?:dimmi|puoidirmi|sai|riconosci|riesciacapire|secondote)?"
        r"(?:chisono(?:io)?|comemichiamo(?:io)?|qual[èe]ilmionome|"
        r"chistaparlando(?:adesso|ora)?|chitistaparlando|conchistaiparlando|"
        r"miriconosci|riconoscilamiavoce|dichièquestavoce|whoami|whatismyname)"
        r"(?:jarvis|adesso|ora)?", words))


def match_voice(audio):
    """Same decision for live questions and the profile panel's test button."""
    rows = profiles()
    if not rows:
        return "", "Non ci sono profili vocali. Ne registri uno in Profili vocali."
    try:
        vector = embedding(audio, short=True)
    except ValueError:
        return "", "Ho sentito poco. Provi a dire «Jarvis, riconosci la mia voce?»."
    active = np.frombuffer(audio, np.int16).astype(np.float32)
    blocks = active[:len(active)//320*320].reshape(-1,320)
    brief = np.count_nonzero(np.mean(blocks*blocks, axis=1)>140**2) < 52
    name = identify(vector, rows, brief=brief)
    if not name:
        return "", "Non riconosco la voce con sicurezza. Provi con una frase più lunga."
    return name, f"Riconosco la voce di {name}."


class Capture:
    """Tap the selected PC mic while the wizard owns it. Suppress Live entirely."""
    session = None
    recording = None
    limit = RATE*8

    def begin(self, owner):
        self.session = owner
        self.recording = None

    def end(self, owner):
        if self.session is owner:
            self.recording = None
            self.session = None

    def feed(self, pcm):
        if self.session is None:
            return False
        buf = self.recording
        if buf is not None and len(buf)<self.limit:
            buf.extend(pcm.tobytes())
        return True


capture = Capture()


class Recognizer:
    """One bounded utterance at a time. Inference never runs on PortAudio."""
    def __init__(self, display):
        self.display = display
        self.worker = threading.Lock()
        self.reset()
        try:
            profiles()
        except Exception:
            pass

    def reset(self):
        self.buffer = bytearray()
        self.quiet = 0
        self.current = None
        self.last_voice = 0
        self.revision = _revision

    async def answer(self):
        """Only use fresh PC speech, never the label left by a previous person."""
        fallback = ("", "Non ho sentito abbastanza. Ripeta la domanda vicino al microfono.")
        if not _profiles:
            return "", "Non ci sono profili vocali disponibili. Controlli Profili vocali."
        if self.revision!=_revision or not self.last_voice or time.monotonic()-self.last_voice>5:
            return fallback
        current = self.current
        revision = _revision
        try:
            if current is None:
                audio = bytes(self.buffer)
                result = await asyncio.to_thread(match_voice, audio)
            else:
                result = await asyncio.shield(asyncio.wrap_future(current))
            if revision!=_revision or inputlock.held() or capture.session is not None:
                return fallback
            return result
        except Exception:
            return fallback

    def feed(self, pcm):
        if self.revision!=_revision:
            self.reset()
        if not _profiles:
            return
        level = np.mean(pcm.astype(np.float32)**2)
        if level>140**2:
            if not self.buffer:
                self.current = None
                self.display("")
            self.last_voice = time.monotonic()
            self.quiet = 0
        elif self.buffer:
            self.quiet += pcm.size
        else:
            return
        self.buffer.extend(pcm.tobytes())
        if self.quiet < RATE*.32 and len(self.buffer)<RATE*6:
            return
        self.finish()

    def finish(self):
        if not self.buffer:
            return
        audio = bytes(self.buffer)
        valid = len(audio)//2-self.quiet>=RATE*.32
        self.buffer = bytearray()
        self.quiet = 0
        if not valid or not self.worker.acquire(blocking=False):
            return
        current = self.current = Future()
        revision = _revision
        def match():
            try:
                result = match_voice(audio)
            except Exception:
                result = ("", "Riconoscimento locale non disponibile. Controlli Profili vocali.")
            finally:
                self.worker.release()
            if revision!=_revision or self.current is not current or inputlock.held() or capture.session is not None:
                result = ("", "Ripeta la domanda vicino al microfono.")
            current.set_result(result)
            if self.current is current and result[0]:
                self.display(result[0])
        threading.Thread(target=match,name="speaker-label",daemon=True).start()
