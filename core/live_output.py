"""Playback of Live PCM and matching captions, including buffered tool turns."""
from __future__ import annotations

import re


# 80 ms of 24 kHz mono PCM16. Count samples, not packets or wall-clock time.
START_BYTES = 3840

# Delay likely action requests until the tool has had a chance to run. This
# only affects playback timing, never tool selection or consent.
_ACTION = re.compile(
    r"\b(?:apr\w*|avvi\w*|inizi\w*|configur\w*|crea\w*|mett\w*|impost\w*|"
    r"ricord\w*|promemoria|sveglia|timer|agenda|calendario|profil[oi] vocal[ei]|"
    r"riconoscimento vocale|accend\w*|spegn\w*|chiud\w*|cerc\w*|"
    r"scriv\w*|invi\w*|mand\w*|chiam\w*|cancell\w*|elimin\w*|spost\w*|"
    r"salv\w*|controll\w*|verific\w*|mostr\w*|riprodu\w*|modific\w*|"
    r"scaric\w*|caric\w*|esegu\w*|acquist\w*|prenot\w*|ordin\w*|"
    r"open|start|set|send|run|play|call|delete|schedule|remind|search|check)\b",
    re.IGNORECASE,
)


def can_stream(request: str) -> bool:
    return bool(request.strip()) and not _ACTION.search(request)


def publish(audio: bytearray, transcript: list[str], audio_queue, ui, visemes,
            *, spoken: int = 0) -> int:
    """Drain only new PCM and phonemes. Retain the full transcript for logging."""
    for offset in range(0, len(audio), 2400):
        audio_queue.put_nowait(bytes(audio[offset:offset + 2400]))
    audio.clear()
    if len(transcript) > spoken:
        if hasattr(ui, "stream_caption"):
            ui.stream_caption(" ".join(transcript[-48:]))
        visemes.feed_text(" ".join(transcript[spoken:]))
    return len(transcript)


def finish_turn(audio: bytearray, transcript: list[str], audio_queue, ui, visemes,
                *, discard: bool, spoken: int = 0) -> None:
    if discard:
        audio.clear()
        transcript.clear()
        return

    publish(audio, transcript, audio_queue, ui, visemes, spoken=spoken)
