"""Local handclap detection for the desktop startup gesture."""
from datetime import datetime
from pathlib import Path
import os
import subprocess
import webbrowser

import numpy as np


def intro_mode():
    from memory.config_manager import load_api_keys
    mode = load_api_keys().get("intro_clap_mode")
    return mode if mode in ("off", "normal", "sensitive") else "normal"


class DoubleClap:
    # Times in 10 ms frames. Wait for silence after the pair to reject applause.
    MIN_GAP = 18
    MAX_GAP = 75

    def __init__(self, rate=16000, *, sensitive=False):
        self.rate = rate
        self.scale = .55 if sensitive else 1.
        self.width = rate // 100
        self.reset()

    def reset(self):
        self.tail = np.empty(0, dtype=np.int16)
        self.noise = 100.
        self.quiet = self.tick = 0
        self.first = self.pending = None
        self.event = []

    def _clap_level(self):
        # A clap has a fast attack, several ms of energy and a fading tail.
        x = np.concatenate(self.event)
        peak = np.max(np.abs(x))
        if peak < max(2100*self.scale, self.noise * 10):
            return 0
        width = self.width // 5
        blocks = x[:len(x)//width*width].reshape(-1, width)
        levels = np.sqrt(np.mean(blocks**2, axis=1))
        level = levels.max()
        strong = np.flatnonzero(levels > .22 * level)
        if levels.argmax() > 9 or level < max(820*self.scale, self.noise*5) or strong.size < 3:
            return 0
        # Measure decay inside the sound, excluding the trailing silent frames.
        active = levels[strong[0]:strong[-1] + 1]
        half = len(active) // 2
        if active[-half:].mean() > .78 * active[:half].mean():
            return 0

        # Reject tonal sounds and bass-heavy knocks.
        power = np.abs(np.fft.rfft(x))**2
        freq = np.fft.rfftfreq(len(x), 1 / self.rate)
        total = power.sum()
        if (power.max() > .12 * total or power[freq < 600].sum() > .4 * total
                or power[(freq >= 1800) & (freq <= 7000)].sum() < .28 * total):
            return 0
        return float(level)

    def _frame(self, frame):
        self.tick += 1
        rms = float(np.sqrt(frame @ frame / self.width))
        if not self.event:
            if rms < max(350*self.scale, 2 * self.noise):
                self.quiet += 1
                self.noise = .96 * self.noise + .04 * min(rms, 800)
                return self.pending is not None and self.tick - self.pending > 60
            if (self.pending is not None or self.quiet < 8
                    or rms < max(480*self.scale, 4 * self.noise)):
                self.first = self.pending = None
                self.quiet = 0
                self.noise = .96 * self.noise + .04 * min(rms, 800)
                return False
            self.start = self.tick
            self.quiet = 0

        self.event.append(frame.copy())
        self.quiet = self.quiet + 1 if rms < max(450*self.scale, 2 * self.noise) else 0
        if self.quiet < 2 and len(self.event) < 13:
            return False
        level = self._clap_level() if self.quiet >= 2 else 0
        self.event.clear()
        previous, self.first = self.first, None
        if level:
            if previous is None or self.start - previous[0] > self.MAX_GAP:
                self.first = (self.start, level)
            elif self.start - previous[0] >= self.MIN_GAP and .4 <= level / previous[1] <= 2.5:
                self.pending = self.start
        return False

    def feed(self, pcm, *, await_phrase=False):
        samples = np.concatenate((self.tail, pcm.reshape(-1)))
        end = samples.size // self.width * self.width
        self.tail = samples[end:].copy()
        for frame in samples[:end].reshape(-1, self.width).astype(np.float32):
            if self._frame(frame) or (await_phrase and self.pending is not None):
                self.gesture_noise = self.noise
                self.reset()
                return True
        return False


INTRO_FILE = Path(__file__).resolve().parents[1] / "memory" / "startup_intro.flac"


class IntroGate:
    """Hold only the short command after two claps, never send it to the cloud."""
    def __init__(self, mode="normal"):
        self.mode = mode
        self.detector = DoubleClap(sensitive=mode=="sensitive")
        self.reset()

    def reset(self):
        self.detector.reset()
        self.audio = None
        self.voiced = self.silent = 0
        self.ticket = None

    def feed(self, pcm, submit):
        if self.mode=="off":
            return False
        if self.ticket is not None:
            return True
        if self.audio is None:
            if not self.detector.feed(pcm, await_phrase=True):
                return False
            # Use the background measured just before the gesture. A fan or
            # microphone boost should not extend the utterance to the timeout.
            self.speech_floor = min(650., max(125., self.detector.gesture_noise*2.7))
            self.audio = bytearray()
            return True
        if len(self.audio) < 22400:
            self.detector.feed(pcm)
            if self.detector.first is not None:
                # Another impulse before the command: discard the entire gesture.
                self.reset()
                return True
        self.audio.extend(pcm.tobytes())
        if np.mean(pcm.astype(np.float32)**2) > self.speech_floor**2:
            self.voiced += pcm.size
            self.silent = 0
        else:
            self.silent += pcm.size
        # 16 kHz mono. Leave time for the pause after "wake up".
        if len(self.audio) >= 160000 or (self.voiced >= 3840 and self.silent >= 11200):
            if self.voiced >= 3840:
                self.ticket = object()
                submit(self.ticket, bytes(self.audio))
            else:
                self.reset()
        return True


def matches_phrase(audio, *, stop=False):
    command = Path(__file__).with_name("intro_phrase.ps1").read_text("ascii")
    command = ("$stopOnly=$true\n" if stop else "$stopOnly=$false\n")+command
    pcm = np.frombuffer(audio,np.int16).astype(np.float32)
    if not pcm.size or np.max(np.abs(pcm))<300:
        return False
    # Ignore DC offset and give the offline engine enough trailing silence
    # to finalize the last word even in a short stop-command recording.
    pcm -= pcm.mean()
    peak = np.max(np.abs(pcm))
    if peak < 300:
        return False
    pcm *= min(8,26000/peak)
    pcm = np.pad(pcm, (800, 6400))
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        input=pcm.astype(np.int16).tobytes(), capture_output=True, timeout=5, check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return int(result.stdout.strip()) >= (72 if stop else 50)


def check_gesture(pcm, mode="normal"):
    """Run the actual gate on a short setup recording, without launching anything."""
    gate=IntroGate(mode)
    captured=[]
    claps=False
    for offset in range(0,len(pcm),320):
        gate.feed(pcm[offset:offset+320],lambda _,data:captured.append(data))
        claps |= gate.audio is not None
        if captured:
            break
    if not claps:
        return "Non ho rilevato due battiti distinti. Prova con mezzo secondo di distanza e sensibilità alta."
    if not captured:
        return "Due battiti rilevati. Di’ la frase subito dopo e lascia un secondo di silenzio."
    if matches_phrase(captured[0]):
        return "Riconosciuti due battiti e la frase. Prova completata senza avviare le app."
    return "Due battiti rilevati. Ripeti “Wake up, Daddy’s home” senza una lunga pausa."


def greeting_text(memory, routines, now):
    name = memory.get("identity", {}).get("name", "")
    if isinstance(name, dict):
        name = name.get("value", "")
    greeting = "Buongiorno" if now.hour < 14 else "Buon pomeriggio" if now.hour < 18 else "Buonasera"
    if name:
        greeting += ", " + str(name).strip()[:40]
    text = f"{greeting}. Sono le {now:%H:%M}."
    times = [r["next_ts"] for r in routines if isinstance(r, dict) and r.get("enabled") and not r.get("system")
             and r.get("kind") in ("say", "task", "prompt")
             and (r.get("next_ts") or 0) > now.timestamp()]
    if times and (at := datetime.fromtimestamp(min(times))).date() == now.date():
        return text + f" Il prossimo impegno è alle {at:%H:%M}."
    return text + " Nessun’altra attività programmata per oggi in Jarvis."


def speak_greeting(routines):
    import pythoncom
    import win32com.client
    from memory.memory_manager import load_memory

    text = greeting_text(load_memory() or {}, routines, datetime.now())
    pythoncom.CoInitialize()
    try:
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        voices = speaker.GetVoices("Language=410")
        if voices.Count:
            speaker.Voice = voices.Item(0)
        speaker.Speak(text, 16)  # SVSFIsNotXML: memory values are plain text
        del voices, speaker
    finally:
        pythoncom.CoUninitialize()


def _open_browser():
    from actions.browser_control import _detect_default_browser, _resolve_browser
    browser = _resolve_browser(_detect_default_browser())
    if browser and browser.get("exe"):
        subprocess.Popen([browser["exe"]])
    elif not webbrowser.open("about:blank"):
        raise OSError("Browser non disponibile")


def _open_discord():
    if os.name == "nt":
        try:
            os.startfile("discord://-/channels/@me")
            return
        except OSError:
            updater = os.path.join(os.environ["LOCALAPPDATA"], "Discord", "Update.exe")
            subprocess.Popen([updater, "--processStart", "Discord.exe"])
    elif not webbrowser.open("https://discord.com/app"):
        raise OSError("Discord non disponibile")


def _open_spotify():
    if os.name == "nt":
        os.startfile("spotify:")
    elif not webbrowser.open("https://open.spotify.com/"):
        raise OSError("Spotify non disponibile")


def open_essentials():
    errors = []
    for name, launch in (("Browser", _open_browser), ("Discord", _open_discord), ("Spotify", _open_spotify)):
        try:
            launch()
        except Exception as exc:
            errors.append(f"{name}: {exc}")
    return errors


def intro_samples(path=INTRO_FILE):
    import soundfile as sf

    with sf.SoundFile(path) as source:
        rate = source.samplerate
        audio = source.read(rate * 15, dtype="float32", always_2d=True)
    # Keep speech intelligible and leave the system mixer untouched.
    audio *= .18
    fade = min(rate * 4, len(audio))
    if fade:
        audio[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None] ** 2
    return audio, rate


def play_intro():
    import sounddevice as sd

    audio, rate = intro_samples()
    with sd.OutputStream(samplerate=rate, channels=audio.shape[1], dtype="float32") as output:
        output.write(audio)
