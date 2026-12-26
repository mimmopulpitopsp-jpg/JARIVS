"""Windows speech recognizer restricted to the explicit stop command."""
from __future__ import annotations

import asyncio
import platform
import re
import threading
from typing import Callable


def _is_stop_phrase(text: str) -> bool:
    return re.fullmatch(r"\s*(?:jarvis[, ]+)?stop(?:[ ,]+stop)?[.!?,;:]*\s*", text, re.IGNORECASE) is not None


class StopWindow:
    """Collect a short command from the selected input while playback is active."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.audio = bytearray()
        self.voice = self.silence = 0

    def feed(self, frame, voiced):
        self.audio.extend(frame)
        if voiced:
            self.voice += len(frame)
            self.silence = 0
        elif self.voice:
            self.silence += len(frame)
        else:
            del self.audio[:-3840]
        if len(self.audio)>41600 or self.silence>=5440:
            data = bytes(self.audio) if 2560<=self.voice<=32000 else None
            self.reset()
            return data


class WindowsStopListener:
    """Listen for only "stop", and only while the caller enables it."""

    def __init__(self, on_stop: Callable[[], None], log: Callable[[str], None]):
        self._on_stop = on_stop
        self._log = log
        self._active = threading.Event()
        self._shutdown = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if platform.system() != "Windows" or self._thread is not None:
            return
        self._shutdown.clear()
        self._thread = threading.Thread(
            target=self._thread_main, name="windows-stop-listener", daemon=True)
        self._thread.start()

    def set_active(self, active: bool) -> None:
        if active:
            self._active.set()
        else:
            self._active.clear()

    def stop(self) -> None:
        self._active.clear()
        self._shutdown.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def _thread_main(self) -> None:
        try:
            asyncio.run(self._listen())
        except Exception as exc:
            self._report_error(f"{type(exc).__name__}: {exc}")

    async def _listen(self) -> None:
        from winsdk.windows.media.speechrecognition import (
            SpeechRecognitionConfidence,
            SpeechRecognitionListConstraint,
            SpeechRecognitionResultStatus,
            SpeechRecognizer,
        )

        recognizer = SpeechRecognizer()
        recognizer.constraints.append(
            SpeechRecognitionListConstraint(["stop","jarvis stop","stop stop"], "stop-only"))
        compilation = await recognizer.compile_constraints_async()
        if compilation.status != SpeechRecognitionResultStatus.SUCCESS:
            recognizer.close()
            raise RuntimeError(
                f"Windows could not compile the stop command "
                f"(status {compilation.status}). Check the installed speech language."
            )

        session = recognizer.continuous_recognition_session
        listening = False

        def on_text(text: str) -> None:
            if not self._active.is_set() or not _is_stop_phrase(text):
                return
            try:
                self._on_stop()
            except Exception as exc:
                self._report_error(f"stop callback failed: {type(exc).__name__}: {exc}")

        def on_result(_sender, args) -> None:
            result = args.result
            # A stop-only grammar guesses 'stop' for unrelated fragments and
            # sometimes for the speaker echo. Don't cut playback on guesses.
            if (result.status == SpeechRecognitionResultStatus.SUCCESS
                    and result.confidence in (SpeechRecognitionConfidence.HIGH,
                                              SpeechRecognitionConfidence.MEDIUM)):
                on_text(result.text)

        session.add_result_generated(on_result)
        self._report("SYS: Windows stop-word recognition ready.")

        try:
            while not self._shutdown.is_set():
                active = self._active.is_set()
                if active and not listening:
                    await session.start_async()
                    listening = True
                elif not active and listening:
                    await session.stop_async()
                    listening = False
                await asyncio.sleep(0.025)
        finally:
            self._active.clear()
            if listening:
                await session.stop_async()
            recognizer.close()

    def _report(self, message: str) -> None:
        try:
            self._log(message)
        except Exception as exc:
            print(f"[StopListener] log failed: {exc}")

    def _report_error(self, message: str) -> None:
        self._report(f"ERR: Windows stop recognition — {message}")
