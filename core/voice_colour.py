"""Streaming mono PCM16 voice colour. One filter per playback session."""
import numpy as np


DELIVERY = (
    "Use a smooth, clear male mid-register with light forward resonance. Speak English "
    "with precise contemporary British Received Pronunciation, clipped consonants, short "
    "pauses, a measured pace and a gently falling finish. In Italian keep the English "
    "cadence and restraint. Address the listener occasionally as sir or signore. "
    "Use understated dry wit. No theatrical bass, radio announcer voice or sing-song delivery. "
    "For routine tasks give only the outcome in one short clause. Skip spoken plans. "
    "Give detail when asked or necessary for clarity or safety."
)


class VoiceColour:
    def __init__(self, rate):
        # Linear-phase EQ for body and presence. Preserve the waveform across
        # packet boundaries, including the very short fragments from Live.
        hz = np.fft.rfftfreq(1024, 1 / rate)
        db = np.interp(hz, [0, 65, 155, 290, 550, 1200, 2850, 4800, 8600, 12000],
                       [-24, -9, 2.5, 1.3, -2.4, -.4, 3.2, 1.8, -3, -12])
        impulse = np.fft.fftshift(np.fft.irfft(10 ** (db / 20)))
        self.kernel = (impulse[384:641] * np.hanning(257)).astype(np.float32)
        self.delay = round(rate * .012)
        self.history = np.zeros(len(self.kernel) - 1 + self.delay, dtype=np.float32)

    def reset(self):
        self.history.fill(0)

    def process(self, pcm):
        if not len(pcm):
            return pcm
        source = np.concatenate((self.history, pcm.astype(np.float32) / 32768))
        self.history[:] = source[-len(self.history):]
        filtered = np.convolve(source, self.kernel, mode="valid")
        # Two close reflections give consonants a narrow electronic shimmer.
        echo = self.delay // 2
        out = (filtered[self.delay:] * .99 - filtered[echo:echo+len(pcm)] * .115
               + filtered[:len(pcm)] * .075)
        peaks = np.abs(out) > .78
        out[peaks] = np.sign(out[peaks]) * (.78 + .218 * np.tanh((np.abs(out[peaks]) - .78) / .218))
        return np.rint(out * 32767).astype(np.int16)
