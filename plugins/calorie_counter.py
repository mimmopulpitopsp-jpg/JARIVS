"""
JARVIS plugin — Calorie Counter (webcam vision).

Hold food up to the camera and ask "how many calories is this?" —
JARVIS switches the HUD to the live camera with an animated scan bar,
photographs the food, analyzes it with Gemini, speaks a short summary
in your language and shows the full nutrition breakdown in the
content panel.

The plugin uses only thread-safe camera methods on the JarvisUI object.
"""

import threading
import time

PLUGIN = {
    "name": "calorie_counter",
    "description": (
        "Analyzes FOOD through the WEBCAM and reports calories and nutrition "
        "(carbs, sugar, fiber, protein, fat). Use whenever the user asks about "
        "the calories or nutritional value of food they are physically holding "
        "or showing right now — e.g. 'bu elimdeki tabak kaç kalori', 'how many "
        "calories is this', 'şunun besin değeri ne'. This tool takes its OWN "
        "camera photo — NEVER use screen_process for food-calorie questions. "
        "Pass the user's exact spoken words in 'query'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "query": {
                "type": "STRING",
                "description": "The user's exact request, verbatim, in their own language.",
            }
        },
        "required": ["query"],
    },
}

_LIVE_SCAN_SECONDS = 1.8     # live preview before the photo is taken
_FPS               = 25
_ANIM_MAX_SECONDS  = 25      # animator safety stop
_SCAN_COLOR        = (255, 190, 40)    # JARVIS cyan-blue (BGR)
_SCAN_CORE         = (255, 235, 130)   # bright core line (BGR)
_scan_lock = threading.Lock()


def _open_camera():
    import cv2
    import platform
    from memory.config_manager import load_api_keys

    try:
        camera_index = int(load_api_keys().get("camera_index", 0))
    except (TypeError, ValueError):
        camera_index = 0
    try:
        backend = cv2.CAP_DSHOW if platform.system() == "Windows" else cv2.CAP_ANY
    except AttributeError:
        backend = 0
    cap = cv2.VideoCapture(camera_index, backend)
    if not cap.isOpened():
        cap.release()
        cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        cap.release()
        return None
    for _ in range(6):  # warm-up frames
        cap.read()
    return cap


# ── scan-bar rendering ───────────────────────────────────────────────────────

def _draw_scan_bar(frame, phase: float):
    """Return a copy of the BGR frame with an animated scan bar sweeping
    bottom → top → bottom (triangle wave on `phase`)."""
    import cv2
    import numpy as np

    h, w = frame.shape[:2]
    pos = phase % 2.0
    pos = pos if pos <= 1.0 else 2.0 - pos
    y    = int((1.0 - pos) * (h - 1))
    band = max(6, h // 14)

    out = frame.copy()
    y0, y1 = max(0, y - band), min(h, y + band)
    if y1 > y0:
        region = out[y0:y1].astype(np.float32)
        falloff = 1.0 - (np.abs(np.arange(y0, y1) - y).astype(np.float32) / band)
        alpha = falloff[:, None, None] * 0.55
        glow = np.empty_like(region)
        glow[:] = _SCAN_COLOR
        out[y0:y1] = np.clip(region * (1 - alpha) + glow * alpha, 0, 255).astype(np.uint8)
    cv2.line(out, (0, y), (w, y), _SCAN_CORE, 2)
    return out


def _emit_frame(player, frame) -> None:
    import cv2

    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
    if ok and player:
        player.show_camera_stream_frame(buf.tobytes())


# ── Gemini ───────────────────────────────────────────────────────────────────

def _analyze(photo, query: str) -> dict:
    import cv2
    from core import gemini
    from google.genai import types as gtypes

    # match screen_processor's upload size: max 1280 wide
    h, w = photo.shape[:2]
    if w > 1280:
        photo = cv2.resize(photo, (1280, int(h * 1280 / w)), interpolation=cv2.INTER_AREA)
    ok, jpg = cv2.imencode(".jpg", photo, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise RuntimeError("could not encode photo")

    prompt = (
        "You are a nutrition analysis engine. Look at the food in this photo.\n"
        f'User\'s request (respond in the SAME language as this request): "{query}"\n'
        "Return ONLY minified JSON — no markdown fences, no extra text — with keys:\n"
        ' "food": short name of the dish/foods (null if NO food is visible),\n'
        ' "portion": estimated portion size as short text,\n'
        ' "calories_kcal": number (total estimate),\n'
        ' "carbs_g", "sugar_g", "fiber_g", "protein_g", "fat_g": numbers,\n'
        ' "panel_text": multi-line plain-text nutrition breakdown in the user\'s'
        " language — food name, portion, total calories, then one line per macro"
        " (carbs, sugar, fiber, protein, fat) with units; if several foods are"
        " visible add a short per-item calorie list; max 25 lines,\n"
        ' "spoken_summary": 1-2 conversational sentences in the user\'s language'
        " naming the food and total calories, mentioning it is an estimate."
        " If no food is visible, politely say so instead."
    )

    response = gemini.call(
        [
            gtypes.Part.from_bytes(data=jpg.tobytes(), mime_type="image/jpeg"),
            prompt,
        ],
        tier=gemini.SMART,
        timeout_ms=60_000,
        vision=True,
    )
    if response is None:
        raise RuntimeError("the configured model did not return an analysis")
    data = gemini.parse_json(getattr(response, "text", "") or "", default=None)
    if not isinstance(data, dict):
        raise RuntimeError("the model returned an invalid nutrition analysis")
    return data


def _scan(query: str, player) -> None:
    cap = _open_camera()
    if cap is None:
        raise RuntimeError(
            "I couldn't access the camera; it may be in use by another application."
        )

    photo = None
    stop_anim = threading.Event()
    animator = None
    stream_open = False
    try:
        player.set_camera_stream(True)
        stream_open = True
        player.write_log("JARVIS: Nutrition scan started.")

        # Phase 1 — live preview with scan bar (user positions the food)
        t0 = time.time()
        last = None
        while time.time() - t0 < _LIVE_SCAN_SECONDS:
            ok, frm = cap.read()
            if ok and frm is not None:
                last = frm
                _emit_frame(player, _draw_scan_bar(frm, (time.time() - t0) * 1.2))
            time.sleep(1.0 / _FPS)
        ok, frm = cap.read()
        photo = frm if ok and frm is not None else last
    finally:
        try:
            cap.release()   # release BEFORE anything else — avoid device conflicts
        except Exception:
            pass

    if photo is None:
        raise RuntimeError("I couldn't capture a picture.")

    # Phase 2 — freeze frame, keep the scan bar sweeping while Gemini analyzes
    try:
        def _animate():
            a0 = time.time()
            while (not stop_anim.wait(1.0 / _FPS)
                   and time.time() - a0 < _ANIM_MAX_SECONDS):
                _emit_frame(player, _draw_scan_bar(photo, (time.time() - a0) * 1.2))
        animator = threading.Thread(
            target=_animate, daemon=True, name="calorie-scan-anim"
        )
        animator.start()

        data = _analyze(photo, query)
    finally:
        stop_anim.set()
        if animator:
            animator.join(timeout=1)
        if stream_open:
            player.set_camera_stream(False)

    spoken = str(data.get("spoken_summary") or "").strip()
    panel = str(data.get("panel_text") or "").strip()
    if panel:
        player.show_content("NUTRITION SCAN", panel)
    if spoken:
        say = getattr(player, "request_say", None)
        if callable(say):
            say(spoken)
    player.write_log(
        "JARVIS: Nutrition scan completed"
        + (f" — {data.get('food')}" if data.get("food") else ".")
    )
    if not spoken:
        raise RuntimeError("the model returned no spoken summary")


def _worker(query: str, player) -> None:
    try:
        _scan(query, player)
    except Exception as exc:
        message = f"Nutrition scan failed: {exc}"
        try:
            player.set_camera_stream(False)
            player.show_content("NUTRITION SCAN", message)
            player.write_log(f"JARVIS: {message}")
            say = getattr(player, "request_say", None)
            if callable(say):
                say(message)
        except Exception as display_exc:
            print(f"[calorie_counter] Could not display scan error: {display_exc}")
    finally:
        _scan_lock.release()


def run(parameters: dict, player=None, session_memory=None) -> str:
    query = str(
        (parameters or {}).get("query") or "How many calories is this food?"
    ).strip()
    if player is None:
        return "The nutrition scan needs the JARVIS desktop camera panel."
    if not _scan_lock.acquire(blocking=False):
        return "A nutrition scan is already in progress."
    try:
        threading.Thread(
            target=_worker,
            args=(query, player),
            daemon=True,
            name="calorie-counter",
        ).start()
    except Exception as exc:
        _scan_lock.release()
        return f"Could not start the nutrition scan: {exc}"
    return "Starting the nutrition scan; hold the food in view of the camera."
