"""
core/audio_devices.py — pick which microphone and which speakers JARVIS uses.

WHY
    Both audio streams in main.py were opened without a `device=` argument, so
    they always took whatever the operating system called "default". On a laptop
    with a built-in mic, a webcam mic and a headset that is a coin toss — and on
    Windows the default *moves on its own* the moment you plug a headset in.
    "JARVIS can't hear me" almost always means "JARVIS is listening to the
    monitor's microphone".

WHY NAMES, NOT INDICES
    sounddevice identifies devices by integer index, and those indices shift
    whenever a device appears or disappears. Storing index 3 means that after
    unplugging a USB interface the saved setting silently points at something
    else. We store the device *name* and resolve it to an index at open time.

WHY THIS IS CACHED
    `sd.query_devices()` talks to the host audio API and can take a few hundred
    milliseconds on a Windows machine with many endpoints. Mark LV learned this
    lesson the expensive way — a 2.1-second `openwakeword` import on the Qt
    thread made the settings drawer look like it was broken. So the list is
    fetched once on a background thread at startup and served from cache.
"""

from __future__ import annotations

import threading
import time
import re
import unicodedata
from typing import Optional

# The label shown for "let the OS decide", and the value stored in config for
# it. Empty string, so an untouched install and a deliberately-default install
# are the same thing — nothing changes for anyone who never opens the picker.
DEFAULT_LABEL = "System default"
DEFAULT_VALUE = ""

_cache: dict[str, list[str]] | None = None
_cache_lock = threading.Lock()

# Which host API each direction settled on, so resolve() opens the same endpoint
# the picker listed. Filled in by _query().
_chosen_api: dict = {"input": None, "output": None}


# ── Why the raw list is unusable, and what is filtered out ───────────────────
#
# `sd.query_devices()` returns one entry per (device × host API), not one per
# device. Measured on a normal Windows machine: 41 entries for what the Windows
# sound settings show as 4 microphones and 4 speakers. The same Realtek
# microphone appears four times — once each under MME, DirectSound, WASAPI and
# WDM-KS — and none of the four is labelled to say which is which.
#
# Handing that to a person is not a choice, it is a quiz. So the list is reduced
# the way the operating system's own settings panel does it:
#
#   1. ONE host API per direction — chosen by measurement, not by reasoning.
#      See the preference note below.
#   2. No pseudo-devices. "Microsoft Sound Mapper", "Primary Sound Driver",
#      ALSA's "default"/"sysdefault"/"dmix" are aliases for "whatever the OS
#      picks" — which is precisely the "System default" entry already at the top
#      of the list. Offering them again as if they were hardware is noise.
#   3. No zero-channel or unnamed entries (WASAPI reports one of each).
#   4. Deduplicated by name.
#
# Nothing is hidden that a person could actually want: the same hardware is
# still there, listed once, under the name their operating system uses for it.

# ── Preference order, which is only a starting point ─────────────────────────
#
# Two earlier versions of this file were wrong in the same way: they decided
# which host API to use by reasoning about it instead of measuring it.
#
#   v1 ranked APIs by how clean their device names were and picked WASAPI.
#      WASAPI in shared mode cannot open every hardware format at the app's
#      16/24 kHz rates.
#
#   v2 added a rate check and picked DirectSound, which passes that check on
#      both sides. PortAudio's DirectSound output can be a silent sink: the
#      stream opens and writes return immediately.
#
# The app resamples at the boundary and prefers the device's native rate.
# WDM-KS also requires callback streams and stereo on some Realtek endpoints;
# probing and using that same mode is what makes those devices actually work.
# The order remains a preference, not a promise: _usable() and
# _transport_works() verify each direction independently.
_PREFERRED_APIS = {
    "Windows": ("wdm-ks", "wasapi", "mme", "directsound"),
    # macOS has only Core Audio, so there is nothing to disambiguate.
    "Darwin":  ("core audio",),
    # PulseAudio/PipeWire present one clean endpoint per device; raw ALSA
    # presents dozens of routing permutations of the same card.
    "Linux":   ("pulse", "pipewire", "jack", "alsa"),
}

# ── "It opens" is not "it works" ─────────────────────────────────────────────
#
# Each direction is probed **the way main.py actually uses it**. In particular,
# WDM-KS requires callback streams, and some microphone endpoints only deliver
# frames when opened in stereo even though the app sends mono to the model.
_PROBE_SECONDS = {"output": 0.6, "input": 0.35}

# Cache: {(api_name_or_None, kind): bool}
_probe_results: dict = {}


def _transport_works(idx: int, kind: str, api_key) -> bool:
    """Does this host API actually move audio, or only pretend to?

    Probed once per API per direction and cached. Output writes silence, so the
    probe is inaudible; input reads and discards."""
    if api_key in _probe_results:
        return _probe_results[api_key]

    ok = False
    st = None
    try:
        import sounddevice as sd
        rate = _RATES.get(kind, 16000)
        secs = _PROBE_SECONDS.get(kind, 0.5)

        # Each direction is probed the way main.py actually uses it. That is not
        # a detail: DirectSound input passes a callback stream and fails a
        # blocking read, so probing the wrong mode rejected a microphone that
        # works perfectly in the app.
        frames = [0]

        def _cb(data, count, *_args):
            frames[0] += count
            if kind == "output":
                data.fill(0)

        channels = _channels(idx, kind)
        factory = sd.OutputStream if kind == "output" else sd.InputStream
        for hz, latency in stream_options(idx, kind, rate):
            try:
                st = factory(samplerate=hz, channels=channels, dtype="int16",
                             blocksize=0, device=idx, latency=latency, callback=_cb)
                rate = hz
                break
            except Exception:
                continue
        if st is None:
            return False
        st.start()
        time.sleep(secs)
        ok = frames[0] > rate * secs * 0.3
        if not ok:
            print(f"[Audio] {kind}: host API delivered {frames[0]} frames in "
                  f"{secs*1000:.0f} ms — skipping it")
    except Exception as e:
        print(f"[Audio] {kind} transport probe failed: {e}")
        ok = False
    finally:
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass

    _probe_results[api_key] = ok
    return ok


def _display_name(name: str, devices) -> str:
    """MME truncates device names to 31 characters, so the API that actually
    carries the audio may not be the one that can spell. If another host API
    knows a longer name that starts with this one, show that instead — the user
    reads 'Realtek HD Audio 2nd output (Realtek(R) Audio)' while the stream runs
    on the endpoint called 'Realtek HD Audio 2nd output (Re'."""
    if len(name) < 30:
        return name
    best = name
    for dev in devices:
        other = (dev.get("name") or "").strip()
        if len(other) > len(best) and other.startswith(name):
            best = other
    return best

# The rates the app opens its streams at. Defaults match main.py; main.py calls
# configure() at startup with its own constants so the two can never drift apart
# and silently reintroduce the bug above.
_RATES = {"input": 44100, "output": 44100}


def configure(input_rate: int, output_rate: int) -> None:
    """Tell this module the hardware sample rates the audio streams will use, so the
    picker can rule out devices that cannot be opened at them.

    Drops any cached list: which devices are usable depends on the rate, so a
    list built under the old rates would be stale."""
    global _cache
    _RATES["input"]  = int(input_rate)
    _RATES["output"] = int(output_rate)
    with _cache_lock:
        _cache = None


def _channels(device, kind: str) -> int:
    """Use stereo when the endpoint requires it; callers can downmix/duplicate."""
    try:
        import sounddevice as sd
        info = sd.query_devices(device, kind)
        maximum = info.get("max_input_channels" if kind == "input"
                           else "max_output_channels", 0)
        return 2 if maximum >= 2 else 1
    except Exception:
        return 1


def input_channels(device) -> int:
    return _channels(device, "input")


def output_channels(device) -> int:
    return _channels(device, "output")


def stream_options(device, kind, rate):
    """Prefer a responsive stream. Retry with conservative buffering on older drivers."""
    try:
        import sounddevice as sd
        native = int(sd.query_devices(device, kind)["default_samplerate"])
    except Exception:
        native = rate
    for hz in dict.fromkeys((native, rate)):
        if hz > 0:
            yield hz, "low"
            yield hz, "high"


def live_endpoint(name, kind):
    """Keep the saved device, or use the shared Windows default before MME."""
    device = resolve(name, kind)
    if device is not None and device >= 0:
        return device
    try:
        import sounddevice as sd
        for api in sd.query_hostapis():
            if "wasapi" in api["name"].lower():
                default = api[f"default_{kind}_device"]
                if default >= 0 and _usable(default, kind):
                    return default
    except Exception as exc:
        print(f"[Audio] {kind} default: {exc}")
    return None


def microphone_mono(samples):
    """Avoid cancelling a stereo microphone wired in opposite polarity."""
    import numpy as np
    if samples.ndim == 1 or samples.shape[1] == 1:
        return samples.reshape(-1)
    a, b = samples[:, 0].astype(np.float32), samples[:, 1].astype(np.float32)
    left, right = a @ a, b @ b
    if left > 16 * right or (a @ b) < -.25 * (left + right):
        return samples[:, 0]
    if right > 16 * left:
        return samples[:, 1]
    return ((a+b)*.5).astype(np.int16)


def output_frame_wall_time(
    wall_now: float,
    stream_now: float,
    dac_time: float,
    frame_offset: int,
    sample_rate: int,
) -> float:
    """Map a frame in the current output callback to the system wall clock."""
    if sample_rate <= 0:
        raise ValueError("Sample rate must be positive.")
    return wall_now + dac_time - stream_now + frame_offset / sample_rate


def _usable(idx: int, kind: str) -> bool:
    """Can the device deliver callback audio at the configured sample rate?"""
    st = None
    try:
        import sounddevice as sd
        rate = _RATES.get(kind, 44100)
        channels = _channels(idx, kind)
        frames = [0]

        def _callback(data, frame_count, *_args):
            frames[0] += frame_count
            if kind == "output":
                data.fill(0)

        factory = sd.InputStream if kind == "input" else sd.OutputStream
        for hz, latency in stream_options(idx, kind, rate):
            try:
                st = factory(samplerate=hz, channels=channels, dtype="int16",
                             blocksize=0, device=idx, latency=latency, callback=_callback)
                break
            except Exception:
                continue
        if st is None:
            return False
        st.start()
        deadline = time.monotonic() + 0.1
        while frames[0] == 0 and time.monotonic() < deadline:
            time.sleep(0.005)
        return frames[0] > 0
    except Exception:
        return False
    finally:
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass


class MicrophoneInput:
    """Keep energy above the speech bandwidth out of the 16 kHz signal."""

    def __init__(self, rate, target=16000):
        import numpy as np
        self.rate = rate
        self.target = target
        self.kernel = None
        if rate > target:
            # At 48 kHz, simple decimation folds e.g. 13 kHz onto 3 kHz.
            # A causal windowed sinc adds under 1 ms at common device rates.
            half = max(16, round(rate * .0009))
            taps = np.arange(-half, half + 1)
            kernel = np.sinc(.86 * target / rate * taps) * np.hamming(taps.size)
            self.kernel = (kernel / kernel.sum()).astype(np.float32)
        self.reset()

    def reset(self):
        import numpy as np
        self.converter = PCM16Resampler(self.rate, self.target)
        if self.kernel is not None:
            self.history = np.zeros(len(self.kernel) - 1, np.float32)

    def process(self, samples):
        import numpy as np
        mono = microphone_mono(samples)
        if self.kernel is not None and mono.size:
            signal = np.concatenate((self.history, mono))
            self.history[:] = signal[-self.history.size:]
            mono = np.convolve(signal, self.kernel, mode="valid")
            mono = np.rint(mono).clip(-32768, 32767).astype(np.int16)
        return self.converter.process(mono)


class SpeechGain:
    """Smooth gain for quiet speech without lifting room noise between phrases."""
    def __init__(self):
        self.gain = 1.
        self.floor = 70.

    def apply(self, pcm):
        import numpy as np
        x = pcm.astype(np.float32)
        rms = float(np.sqrt(np.mean(x*x)))
        dt = len(x)/16000
        if rms < max(200., self.floor*2):
            self.floor += (min(rms,400.)-self.floor)*min(1.,dt*2)
        target = min(3., max(1., 2400./max(1.,rms))) if rms > max(130.,self.floor*2.6) else 1.
        # A loud syllable immediately after quiet speech needs headroom from
        # its very first sample. Limiting only the target clips the attack.
        limit = 30900./max(1.,float(np.max(np.abs(x))))
        target = min(target, limit)
        start = min(self.gain, limit)
        self.gain = start + (target-start)*min(1.,dt*(30 if target<start else 8))
        if start==self.gain==1.:
            return pcm
        x *= np.linspace(start,self.gain,len(x),dtype=np.float32)
        return np.clip(x,-32768,32767).astype(np.int16)


class PCM16Resampler:
    """Continuously resample signed 16-bit mono audio with linear interpolation."""

    def __init__(self, input_rate: int, output_rate: int):
        if input_rate <= 0 or output_rate <= 0:
            raise ValueError("Sample rates must be positive.")
        self.input_rate = int(input_rate)
        self.output_rate = int(output_rate)
        self._input_count = 0
        self._output_count = 0
        self._last_sample = None

    def process(self, samples):
        import numpy as np

        source = np.asarray(samples, dtype=np.int16).reshape(-1)
        if source.size == 0:
            return source
        if self.input_rate == self.output_rate:
            return source

        if self._last_sample is None:
            buffered = source
            buffer_start = 0
        else:
            buffered = np.concatenate((
                np.asarray([self._last_sample], dtype=np.int16), source
            ))
            buffer_start = self._input_count - 1

        last_input_index = self._input_count + source.size - 1
        last_output_index = (
            last_input_index * self.output_rate // self.input_rate
        )
        if last_output_index < self._output_count:
            output = np.empty(0, dtype=np.int16)
        else:
            indexes = np.arange(
                self._output_count, last_output_index + 1, dtype=np.int64
            )
            positions = indexes.astype(np.float64) * (
                self.input_rate / self.output_rate
            )
            local = positions - buffer_start
            lower = np.floor(local).astype(np.int64)
            upper = np.minimum(lower + 1, buffered.size - 1)
            fraction = local - lower
            values = (
                buffered[lower].astype(np.float64) * (1.0 - fraction)
                + buffered[upper].astype(np.float64) * fraction
            )
            output = np.rint(values).clip(-32768, 32767).astype(np.int16)
            self._output_count = last_output_index + 1

        self._input_count += source.size
        self._last_sample = int(source[-1])
        return output


def _name_tokens(name: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    tokens = set(re.findall(r"[a-z0-9]+", plain))
    tokens.discard("r")
    aliases = {
        "altoparlanti": "speaker",
        "speakers": "speaker",
        "speaker": "speaker",
        "microfono": "microphone",
        "microphone": "microphone",
        "mic": "microphone",
        "cuffie": "headset",
        "headphones": "headset",
        "headset": "headset",
    }
    return {aliases.get(token, token) for token in tokens}


def _name_similarity(wanted: str, candidate: str) -> float:
    left, right = _name_tokens(wanted), _name_tokens(candidate)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left)

# Aliases for "the default device" and internal routing endpoints. Matched
# case-insensitively as substrings against the device name.
_PSEUDO_DEVICES = (
    "sound mapper",        # Windows MME
    "primary sound",       # Windows DirectSound ("Primary Sound Capture Driver")
    "driver audio principale",  # Italian Windows DirectSound alias
    "sysdefault",          # ALSA
    "default",             # ALSA / PulseAudio alias
    "dmix", "dsnoop",      # ALSA software mixing plugins
    "surround",            # ALSA channel-layout permutations of one card
    "samplerate", "speexrate", "upmix", "vdownmix", "null",
)


def _is_pseudo(name: str) -> bool:
    low = name.lower()
    return any(tok in low for tok in _PSEUDO_DEVICES)


def _query() -> dict[str, list[str]]:
    """Return {'input': [names...], 'output': [names...]}. Never raises.

    Only real, selectable devices — see the note above."""
    out: dict[str, list[str]] = {"input": [], "output": []}
    try:
        import platform
        import sounddevice as sd

        devices = list(sd.query_devices())
        try:
            apis = [a.get("name", "") for a in sd.query_hostapis()]
        except Exception:
            apis = []

        preferred = _PREFERRED_APIS.get(platform.system(), ())

        def _collect(api_filter, kind) -> list[tuple[int, str]]:
            """(index, name) for named, non-pseudo devices on one side that can
            be opened at the rate that side runs at."""
            chan = "max_input_channels" if kind == "input" else "max_output_channels"
            found, seen = [], set()
            for idx, dev in enumerate(devices):
                name = (dev.get("name") or "").strip()
                if not name or _is_pseudo(name) or name in seen:
                    continue
                if dev.get(chan, 0) <= 0:
                    continue
                if api_filter is not None:
                    api = apis[dev["hostapi"]].lower() if dev.get("hostapi", -1) < len(apis) else ""
                    if api_filter not in api:
                        continue
                if not _usable(idx, kind):
                    continue
                seen.add(name)
                found.append((idx, name))
            return found

        # Each direction picks its own host API. They are genuinely different
        # problems — on Windows the microphone works on DirectSound while the
        # speakers only work on MME — and a single global choice cannot be right
        # for both.
        for kind in ("input", "output"):
            order = list(preferred)
            # Use the shared Windows mic so the stop recognizer and other
            # applications can use the same endpoint while we are listening.
            if kind == "input" and "wasapi" in order:
                order.remove("wasapi")
                order.insert(0, "wasapi")
            for api_filter in order + [None]:
                found = _collect(api_filter, kind)
                if not found:
                    continue
                # One probe per API per direction, cached, on this thread.
                if not _transport_works(found[0][0], kind, (api_filter, kind)):
                    continue
                _chosen_api[kind] = api_filter
                out[kind] = [_display_name(n, devices) for _i, n in found]
                break
            # On Windows, WDM-KS can expose an HDMI endpoint with an
            # unhelpful name such as "Output (AMD HD Audio HDMI out #0)",
            # while WASAPI exposes it as "1 - SAMSUNG (...)".
            # Keep WDM-KS as the playback transport, but merge usable
            # Windows endpoint names so the TV remains selectable by name.
            if kind == "output" and platform.system() == "Windows":
                merged: list[str] = []
                seen_names: set[str] = set()
                for api_filter in ("wasapi", "wdm-ks", "mme", "directsound", None):
                    for _idx, raw_name in _collect(api_filter, kind):
                        name = _display_name(raw_name, devices)
                        key = name.strip().casefold()
                        if not key or key in seen_names:
                            continue
                        seen_names.add(key)
                        merged.append(name)
                if merged:
                    out[kind] = merged
            if out[kind]:
                print(f"[Audio] {kind}: using "
                      f"{_chosen_api[kind] or 'any host API'} "
                      f"({len(out[kind])} devices)")
        return out

    except Exception as e:
        print(f"[Audio] Device enumeration failed: {e}")
    return out


def prefetch() -> None:
    """Warm the cache on a background thread. Called once at startup so the
    settings drawer never pays for enumeration on the Qt thread."""
    def _work():
        print(f"[Audio] {len(list_devices('input'))} input / "
              f"{len(list_devices('output'))} output devices found")
    threading.Thread(target=_work, daemon=True, name="audio-devices").start()


def list_devices(kind: str, refresh: bool = False) -> list[str]:
    """Device names for 'input' or 'output'. Falls back to a synchronous query
    if the prefetch has not landed yet — correctness over the cache."""
    global _cache
    # Startup prefetch, mic and speaker workers can arrive at once. A second
    # simultaneous probe can make an exclusive device appear unavailable.
    with _cache_lock:
        if refresh or _cache is None:
            _cache = _query()
        return list(_cache.get(kind, []))


def resolve(name: str, kind: str):
    """Turn a saved device name into something sounddevice accepts.

    Returns None for "system default" — which is also what we return when the
    saved device is gone, because a missing headset must degrade to the built-in
    speakers, not to a crash on startup.

    Candidates are walked in the same host-API order the picker used, so a name
    the user chose from the WASAPI list resolves to the WASAPI endpoint. Without
    that ordering a full name would fall through to MME's truncated copy of the
    same device — which happens to work, but means the setting quietly refers to
    a different endpoint than the one on screen."""
    wanted = (name or "").strip()
    if not wanted or wanted == DEFAULT_LABEL:
        return None

    try:
        import platform
        import sounddevice as sd

        devices = list(sd.query_devices())
        try:
            apis = [a.get("name", "") for a in sd.query_hostapis()]
        except Exception:
            apis = []

        want_in  = (kind == "input")
        chan_key = "max_input_channels" if want_in else "max_output_channels"

        def _candidates(api_filter):
            for idx, dev in enumerate(devices):
                if dev.get(chan_key, 0) <= 0:
                    continue
                if api_filter is not None:
                    api = apis[dev["hostapi"]].lower() if dev.get("hostapi", -1) < len(apis) else ""
                    if api_filter not in api:
                        continue
                yield idx, (dev.get("name") or "").strip()

        # The API the picker settled on for this direction comes first — the
        # endpoint that was listed must be the endpoint that gets opened, or the
        # setting means something different from what it says. list_devices()
        # populates it; calling it here is a no-op once the cache is warm.
        list_devices(kind)
        chosen = _chosen_api.get(kind)
        orders = ([chosen] if chosen is not None else []) \
            + [a for a in _PREFERRED_APIS.get(platform.system(), ()) if a != chosen] \
            + [None]

        # A candidate only counts if it can be opened at the rate this side runs
        # at. The prefix match matters because the API that carries the audio is
        # not always the one that can spell: MME truncates names to 31 characters
        # while DirectSound and WASAPI do not, so the name shown in the picker
        # can be longer than the name of the endpoint it actually opens.
        best_match = None
        best_score = 0.0
        second_score = 0.0
        seen_indices = set()
        for api_filter in orders:
            for idx, dev_name in _candidates(api_filter):
                if not isinstance(idx, int) or idx < 0:
                    continue
                if idx in seen_indices:
                    continue
                seen_indices.add(idx)
                if dev_name == wanted:
                    if _usable(idx, kind):
                        return idx
                    continue
                score = _name_similarity(wanted, dev_name)
                if score > second_score and _usable(idx, kind):
                    if score > best_score:
                        second_score = best_score
                        best_score = score
                        best_match = (idx, dev_name)
                    else:
                        second_score = score

        if best_match and best_score >= 0.65 and best_score - second_score >= 0.1:
            idx, dev_name = best_match
            print(f"[Audio] Saved {kind} device '{wanted}' now appears as "
                  f"'{dev_name}' — using the matching endpoint")
            return idx

        print(f"[Audio] Saved {kind} device '{wanted}' cannot be opened at "
              f"{_RATES.get(kind)} Hz on any host API — using system default")
        return None
    except Exception as e:
        print(f"[Audio] resolve({kind}) failed: {e} — using system default")
        return None


# ─────────────────────────────────────────────────────────────────────────────
#  The one question automation cannot answer: is it hearing YOU?
# ─────────────────────────────────────────────────────────────────────────────
#
# Everything above decides whether a device can be OPENED and whether it moves
# audio, and it does that with silence so it can run at startup without anyone
# noticing. That is not the same question as "is my microphone picking up my
# voice", and it never will be: a muted mic, a level slider at zero, a headset
# boom pointing at the ceiling and a privacy shutter all pass every automated
# probe in this file and deliver nothing but a flat line.
#
# Only a person can answer that, by speaking. These two functions are what a
# TEST button in the settings panel calls — measure what actually arrives, and
# play something the user can confirm they heard.
#
# This began life as `ses_testi.py`, a loose script in the project root that
# nobody would ever find. It is here because the moment somebody needs it is
# the moment they have opened AUDIO DEVICES wondering why JARVIS cannot hear
# them.

# Below this peak, nothing usable arrived; below the second, speech is present
# but so quiet that recognition will struggle. Both are int16 sample values,
# taken from the levels a normal speaking voice produces at arm's length.
_SILENT_PEAK = 100
_QUIET_PEAK = 1500


def measure_input(name: str, seconds: float = 3.0, on_level=None) -> dict:
    """Record from one microphone and report what actually arrived.

    -> {"ok", "peak", "level", "verdict"} — `level` is 0.0-1.0 for a meter,
    `verdict` a short sentence for the panel. Never raises: a device
    that cannot be opened is a result, not an exception, because the user is
    standing in front of the panel waiting for an answer either way.

    `on_level(0.0-1.0)` is called as the audio arrives, roughly twenty times a
    second, so the caller can move a meter WHILE the user is speaking.

    THE METER IS NOT DECORATION.
        The first version recorded for three seconds and then printed a
        verdict. Reported as "I saw no sign of anything, no level, no
        movement" — which is exactly right: three seconds of a static label
        reading "Speak now" is indistinguishable from a test that has hung.
        A person needs to see the thing respond to their voice to believe it
        is listening, and that is the entire point of the button.
    """
    idx = live_endpoint(name, "input")
    peak_seen = [0]
    levels = []
    clipping = 0
    try:
        import numpy as np
        import sounddevice as sd

        rate, _ = next(stream_options(idx, "input", _RATES["input"]))
        channels = input_channels(idx)
        mic = MicrophoneInput(rate)

        def _cb(indata, _frames, _t, _status):
            nonlocal clipping
            raw = np.frombuffer(indata, dtype="int16").reshape(-1, channels)
            samples = mic.process(raw).astype(np.float32)
            if not samples.size:
                return
            clipping += int(np.mean(np.abs(raw.astype(np.float32)) >= 32760) > .005)
            levels.append(float(np.sqrt(np.mean(samples*samples))))
            block = int(np.abs(samples).max())
            if block > peak_seen[0]:
                peak_seen[0] = block
            if on_level is not None:
                try:
                    on_level(min(1.0, block / 12000.0))
                except Exception:
                    pass

        stream = sd.RawInputStream(samplerate=rate, channels=channels, dtype="int16",
                                   blocksize=int(rate / 20), device=idx,
                                   callback=_cb)
        with stream:
            time.sleep(max(0.5, float(seconds)))
        peak = peak_seen[0]
    except Exception as e:
        return {"ok": False, "peak": 0, "level": 0.0,
                "verdict": f"Microfono non disponibile. {e}"}

    strong = sum(level >= 140 for level in levels)
    ok = False
    if peak < _SILENT_PEAK:
        verdict = "Nessun segnale. Controlla il tasto muto e l’ingresso selezionato."
    elif clipping >= 2:
        verdict = "Suono distorto. Abbassa il livello del microfono in Windows."
    elif peak < _QUIET_PEAK or strong < 4:
        verdict = "Segnale debole o troppo breve. Avvicinati e leggi una frase intera."
    elif np.percentile(levels, 20) > 250 and np.percentile(levels, 90) < 2 * np.percentile(levels, 20):
        verdict = "Rumore continuo. Riduci il rumore di fondo e riprova."
    else:
        ok = True
        verdict = "Livello adatto alla conversazione."

    return {"ok": ok, "peak": peak,
            "level": min(1.0, peak / 12000.0), "verdict": verdict}


def play_tone(name: str, seconds: float = 0.6) -> dict:
    """Play a short tone through one output so the user can confirm they hear it.

    -> {"ok", "verdict"}. There is no way to check this from software — the
    silent-sink probe above proves audio was CONSUMED, not that a speaker made
    a sound — so the answer comes from the person, and this only makes the
    sound for them to answer about.
    """
    idx = resolve(name, "output")
    try:
        import numpy as np
        import sounddevice as sd

        rate, _ = next(stream_options(idx, "output", _RATES["output"]))
        t = np.linspace(0, seconds, int(rate * seconds), endpoint=False)
        # 660 Hz, well inside every speaker's range and unmistakable against
        # room noise. Quiet enough not to startle somebody wearing headphones.
        tone = (np.sin(2 * np.pi * 660 * t) * 6000).astype(np.int16)
        channels = output_channels(idx)
        if channels > 1:
            tone = np.repeat(tone[:, None], channels, axis=1)
        sd.play(tone, samplerate=rate, device=idx)
        sd.wait()
    except Exception as e:
        return {"ok": False, "verdict": f"This output could not be played: {e}"}
    return {"ok": True, "verdict": "Tone played. Did you hear it?"}


# ─────────────────────────────────────────────────────────────────────────────
#  Output volume, so the panel can set it where the device is chosen
# ─────────────────────────────────────────────────────────────────────────────
#
# Choosing "Realtek(R) Audio" in this panel and then finding it far too quiet
# means going to the system sound settings, finding the same endpoint again and
# moving a slider there — reported as exactly that annoyance. The volume
# belongs beside the device it applies to.
#
# These delegate to actions/computer_settings, which already owns the
# per-platform volume plumbing and had a real bug in it (see
# _win_endpoint_volume there). One implementation, not two.

def _endpoint_for(name: str):
    """The Windows volume interface for ONE named output, or None.

    WHY THIS IS NOT JUST THE DEFAULT DEVICE
        The first version set the system's default endpoint, so moving the
        slider in this panel changed the volume of whichever output Windows
        happened to consider default — not the one chosen two lines above it.

        That is wrong in a way that matters to how people actually use this:
        somebody puts the assistant on their speakers and keeps everything else
        in their headphones, and a slider labelled with one device silently
        moving the other is worse than having no slider.

        It also explains a complaint that looked separate. The selected output
        here was sitting at 10% while the default endpoint was at 100% — so the
        assistant was almost inaudible, and the slider "fixed" it by turning up
        something the user could not hear either.

    Matching is by the name Windows itself reports, which is the same string
    sounddevice lists, folded so case and punctuation cannot separate them.
    """
    if _platform_is() != "Windows" or not name:
        return None
    try:
        from pycaw.pycaw import AudioUtilities
        wanted = _fold(name)
        if not wanted:
            return None

        # Collect first, decide after. An earlier version returned the first
        # candidate that matched on a PREFIX, which meant a loosely-similar
        # name could win over the exact one simply by coming first in the
        # enumeration — and the slider then moved a device the user had not
        # chosen. Exact wins, always; the prefix pass exists only because MME
        # truncates long names to 31 characters.
        exact, partial = None, None
        for dev in AudioUtilities.GetAllDevices():
            # ONLY ACTIVE ENDPOINTS, AND THIS IS NOT A TIDINESS FILTER.
            #
            # Windows keeps a record of hardware that is no longer here, and it
            # keeps the SAME FRIENDLY NAME. Measured on this machine, two
            # devices answered to "Hoparlör (Realtek(R) Audio)": one
            # NotPresent sitting at 100%, and the real one, Active, at 10%.
            # Matching by name alone returned whichever came first — so the
            # panel read 100% for a speaker that was actually at 10%, and
            # setting it moved a device that does not exist.
            try:
                if str(getattr(dev, "state", "")) != "AudioDeviceState.Active":
                    continue
            except Exception:
                continue
            try:
                # Reading this property activates a COM interface and raises
                # for devices that are unplugged or disabled — normal, and not
                # worth a line in the log for each one.
                endpoint = dev.EndpointVolume
            except Exception:
                continue
            if endpoint is None:
                continue
            try:
                friendly = _fold(getattr(dev, "FriendlyName", "") or "")
            except Exception:
                continue
            if not friendly:
                continue
            if friendly == wanted:
                exact = endpoint
                break
            if partial is None and (friendly.startswith(wanted[:24])
                                    or wanted.startswith(friendly[:24])):
                partial = endpoint
        return exact or partial
    except Exception as e:
        print(f"[Audio] per-device volume unavailable: {e}")
    return None


def _platform_is() -> str:
    import platform
    return platform.system()


def _fold(text: str) -> str:
    """Same reduction core/appidentity uses for application names — imported
    lazily so this module keeps working if that one is ever absent."""
    try:
        from core.appidentity import fold
        return fold(text)
    except Exception:
        return "".join(c for c in str(text or "").lower() if c.isalnum())


def get_output_volume(name: str = "") -> Optional[int]:
    """Volume 0-100 of ONE output, or of the system default when unnamed.

    None where the platform will not report it — macOS and Linux have no
    per-device volume through this plumbing, so a name there falls back to the
    master level rather than silently answering about the wrong device.
    """
    endpoint = _endpoint_for(name)
    if endpoint is not None:
        try:
            return max(0, min(100, round(
                endpoint.GetMasterVolumeLevelScalar() * 100)))
        except Exception as e:
            print(f"[Audio] could not read '{name}' volume: {e}")
    try:
        from actions.computer_settings import volume_get
        return volume_get()
    except Exception as e:
        print(f"[Audio] could not read the output volume: {e}")
        return None


def set_output_volume(percent: int, name: str = "") -> bool:
    """Set ONE output's volume 0-100. -> did it take.

    Falls back to the system master only when the named device cannot be
    reached, and says so, because silently moving a different device's volume
    is the bug this function exists to fix.
    """
    percent = max(0, min(100, int(percent)))
    endpoint = _endpoint_for(name)
    if endpoint is not None:
        try:
            endpoint.SetMasterVolumeLevelScalar(percent / 100.0, None)
            return True
        except Exception as e:
            print(f"[Audio] could not set '{name}' volume: {e}")
    if name:
        print(f"[Audio] '{name}' has no separate volume control here — "
              f"setting the system level instead.")
    try:
        from actions.computer_settings import volume_set, volume_get
        volume_set(percent)
        now = volume_get()
        return now is None or abs(now - percent) <= 3
    except Exception as e:
        print(f"[Audio] could not set the output volume: {e}")
        return False
