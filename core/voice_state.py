"""Session state and bounded microphone handoff on the asyncio thread."""
import asyncio
from enum import Enum
import time


class Voice(Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    SPEAKING = "SPEAKING"
    RECOVERING = "RECOVERING"


class VoiceState:
    def __init__(self, display):
        self.state = Voice.IDLE
        self.display = display
        self.since = time.monotonic()
        self.mic_failed = False

    def change(self, state, *, muted=False, asleep=False):
        if asleep and state is not Voice.RECOVERING:
            state = Voice.IDLE
        if state is Voice.LISTENING:
            if asleep or muted:
                state = Voice.IDLE
            elif self.mic_failed:
                state = Voice.RECOVERING
        if state != self.state:
            self.since = time.monotonic()
            self.state = state
        self.display("SLEEPING" if asleep else "MUTED" if muted and state is Voice.IDLE else state.value)


def offer_audio(channel, message):
    """Drop stale frames under pressure. Preserve an end marker for PTT."""
    if "data" in message:
        message = {**message, "captured_at": time.monotonic()}
    try:
        channel.put_nowait(message)
    except asyncio.QueueFull:
        from core.diagnostics import incident
        incident("audio_queue")
        # Rare path. Keep turn boundaries in order when replacing the oldest audio.
        pending = [channel.get_nowait() for _ in range(channel.qsize())]
        for i, frame in enumerate(pending):
            if not frame.get("audio_stream_end"):
                pending.pop(i)
                pending.append(message)
                break
        for frame in pending:
            channel.task_done()
            channel.put_nowait(frame)
