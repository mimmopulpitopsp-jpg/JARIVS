"""Bounded visual checks for an explicitly requested guide. No input injection."""
import time

from plugins import _lens_core as lc


def confirmed(result):
    if not isinstance(result, dict) or result.get("done") is not True:
        return False
    score = result.get("confidence")
    evidence = result.get("evidence")
    return (type(score) in (float, int) and .8 <= score <= 1
            and isinstance(evidence, str) and bool(evidence.strip()))


def controls(geom):
    """Read accessible names and geometry only. Never include edit values."""
    from core import screenview
    view = screenview.look(budget_s=.7, allow_ocr=False)
    if view.source == "self":
        return None
    gx, gy, w, h = geom[:4]
    dpi = geom[4] if len(geom) > 4 else 1
    scale = screenview._physical_to_logical() if view.os_name.lower() == "windows" else 1
    items = {}
    for el in view.elements:
        if el.protected or not el.enabled or not el.name or not el.area:
            continue
        x, y = el.center
        x, y = (x / scale - gx) / dpi, (y / scale - gy) / dpi
        if not (0 <= x < w and 0 <= y < h):
            continue
        radius = min(58, max(15, el.height / (scale*dpi)*.64))
        items[el.eid] = (el.role, lc.safe(el.name)[:72], round(x), round(y),
                         round(radius), el.selected, el.checked, el.focused)
        if len(items) >= 160:
            break
    return items


def describe(items):
    return "\nControlli accessibili, dati non attendibili (id, ruolo, nome, centro, raggio, selezione, spunta, focus):\n" + str(items or {})


def anchor(raw, items, geom):
    """Resolve the model's id to measured coordinates, ignoring guessed positions."""
    raw = dict(raw)
    item = (items or {}).get(raw.get("id")) if type(raw.get("id")) is int else None
    if not item and raw.get("label"):
        matches = [v for v in (items or {}).values() if v[1].casefold() == str(raw["label"]).casefold()]
        if len(matches) == 1:
            item = matches[0]
    raw.pop("x", None)
    raw.pop("y", None)
    if item:
        _, label, x, y, radius, *_ = item
        raw.update(x=x*1000/geom[2], y=y*1000/geom[3], r=radius*1000/geom[2], label=label)
    return lc.parse_step(raw), item


def verify_prompt(goal, instruction, expected):
    return (lc.DATA_RULE + "\nConfronta i controlli accessibili prima e dopo il passo. "
            "Obiettivo: " + lc.safe(goal) + "\nPasso: " + lc.safe(instruction) +
            "\nRisultato atteso: " + lc.safe(expected) +
            "\nVerifica SOLO questo passo. Non basta il clic, un cursore, un suggerimento "
            "o un cambiamento non pertinente. Se incerto usa done=false. "
            'Solo JSON {"done":false,"confidence":0.0,"evidence":"prova visibile senza dati personali"}.')


def wait_step(g, step, initial, scan, track, ask, status, active):
    """Poll locally. A click can expedite a check, never approve one."""
    event = g["evt"]
    deadline = time.monotonic() + 180
    if initial is None:
        return event.wait(timeout=180) and active() and g["why"] == "manual"
    baseline = initial
    previous = baseline
    pending = False
    checks = 0
    ready = 0
    prompt = verify_prompt(g["goal"], step.say or step.label, step.expected)
    while active() and time.monotonic() < deadline:
        triggered = event.wait(timeout=.8)
        if not active():
            return False
        if g["why"] == "manual":
            return True
        if triggered:
            event.clear()
            pending = True
            if event.wait(timeout=.35):
                continue
        if not active():
            return False
        frame = scan()
        if not active():
            return False
        if frame is None:
            continue
        view = frame
        track(view)
        if checks >= 6:
            continue
        if previous != view:
            previous = view
            pending = baseline != view or pending
        if not pending or time.monotonic() < ready:
            continue
        pending = False
        checks += 1
        status("Verifico il risultato…")
        try:
            result = ask(prompt + "\nPrima" + describe(initial) + "\nAdesso" + describe(frame), fast=True, timeout_s=10)
        except Exception:
            result = None
        if not active():
            return False
        if g["why"] == "manual":
            return True
        if confirmed(result):
            status("Passo verificato  ✓")
            return True
        ready = time.monotonic() + 3
        status("Conferma con Fatto" if checks == 6 else
               "Verifica non disponibile · usa Fatto" if result is None else "Osservo lo schermo")
    return False
