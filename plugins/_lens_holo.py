"""Grafica della lente: ologramma fluttuante, tentacolo e disegni animati (solo QPainter)."""
import math
from gui.style import px_font
from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient

CYAN, ORANGE = QColor("#5ee7ff"), QColor("#ff9a2e")
STEP = 1.1   # secondi per disegnare una forma

def col(c, a):
    return QColor(c.red(), c.green(), c.blue(), max(0, min(255, int(a))))

def mix(a, b, k):
    return QColor(*(int(x + (y - x) * k) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))

def pen(qp, c, a, w):
    p = QPen(col(c, a), w); p.setCapStyle(Qt.PenCapStyle.RoundCap); p.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    qp.setPen(p); qp.setBrush(Qt.BrushStyle.NoBrush)

def orb(qp, x, y, t, level, c):
    """A miniature of the TV core, with two independently precessing bands."""
    from gui.plasma import paint
    qp.save()
    qp.translate(x,y)
    radius = 27 + 1.1*math.sin(t*1.7)
    for front in (False,True):
        for i in range(2):
            qp.save()
            qp.rotate((-32 if i else 35)+15*math.sin(t*.6+i))
            width, height = 41 + level*2, 11+4*math.sin(t*.9+i)
            rect = QRectF(-width,-height,2*width,2*height)
            for w,a in ((6,24),(1.4,210 if front else 108)):
                pen(qp,c,a,w)
                qp.drawArc(rect,180*16 if front else 0,180*16)
            angle = (t*(1.25+i*.27)+i*math.pi)%math.tau
            if (angle>math.pi) == front:
                pt = QPointF(width*math.cos(angle),-height*math.sin(angle))
                pen(qp,c,80,8)
                qp.drawPoint(pt)
                pen(qp,QColor("white"),250,3.8)
                qp.drawPoint(pt)
            qp.restore()
        if not front:
            paint(qp,0,0,radius,t,level,compact=True)
            pen(qp,QColor("white"),166,1.8)
            qp.drawArc(QRectF(-23,-23,46,46),92*16,51*16)
    qp.restore()
    return QPointF(x-radius,y)


def tentacle(qp, a, b, k, t, c):
    """One curved stroke with three light pulses flowing towards the target."""
    k = 1 - (1 - max(0., min(1., k))) ** 3
    if not k:
        return
    delta = b - a
    d = math.hypot(delta.x(), delta.y()) or 1
    normal = QPointF(-delta.y(), delta.x()) * min(.14, 108 / d)
    tip = a + delta * k
    path = QPainterPath(a)
    path.cubicTo(a + delta * (.32*k) + normal * (k * (1 + .26*math.sin(t*2))),
                 a + delta * (.72*k) - normal * (k * (.82 + .25*math.cos(t*2))), tip)
    for width, opacity in ((13, 25), (6, 58), (2, 215)):
        pen(qp, c, opacity, width)
        qp.drawPath(path)
    for sign in (-1, 1):
        ribbon = QPainterPath(a)
        for j in range(1,37):
            v = j/36
            offset = math.sin(math.pi*v)*math.sin(t*4-v*10)*sign
            ribbon.lineTo(path.pointAtPercent(v)+normal*(.32*offset))
        pen(qp,c,125,1.1)
        qp.drawPath(ribbon)
    for phase in (0, .33, .66):
        u = (t * .62 + phase) % 1
        for i in range(6):
            pos = path.pointAtPercent(max(0., u - i*.008))
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(col(QColor("white"), (230 - 34*i) * math.sin(math.pi*u)))
            qp.drawEllipse(pos, 2.6-i*.28, 2.6-i*.28)
    pen(qp, c, 210, 1.4)
    qp.setBrush(col(c, 68))
    qp.drawEllipse(tip, 8, 8)
    qp.setBrush(QColor("white"))
    qp.drawEllipse(tip, 3, 3)

def outline(s, W, H):
    """Punti del tratto di una forma (coordinate modello 0-1000)."""
    x, y, w, h = s["x"] * W / 1000, s["y"] * H / 1000, s["w"] * W / 1000, s["h"] * H / 1000
    kind = s["type"]
    if kind == "text":
        return []
    if kind == "circle":
        return [QPointF(x + w / 2 + math.cos(i / 40 * 6.5 - 1.6) * w / 2,
                        y + h / 2 + math.sin(i / 40 * 6.5 - 1.6) * h / 2) for i in range(41)]
    if kind in ("arrow", "underline"):
        x2, y2 = s["x2"] * W / 1000, s["y2"] * H / 1000
        pts = [QPointF(x + (x2 - x) * i / 20, y + (y2 - y) * i / 20) for i in range(21)]
        if kind == "arrow":
            ang = math.atan2(y2 - y, x2 - x)
            for da in (2.6, -2.6):
                pts += [QPointF(x2 + 16 * math.cos(ang + da), y2 + 16 * math.sin(ang + da)), QPointF(x2, y2)]
        return pts
    c = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    return [QPointF(ax + (bx - ax) * i / 10, ay + (by - ay) * i / 10) for (ax, ay), (bx, by) in zip(c, c[1:]) for i in range(11)]

def _text_strokes(s, W, H):
    text = " ".join(str(s.get("label") or "").split())[:120]
    if not text:
        return []
    x, y = s["x"] * W / 1000, s["y"] * H / 1000
    w, h = s["w"] * W / 1000, s["h"] * H / 1000
    font = px_font(99, QFont.Weight.DemiBold)
    path = QPainterPath(); path.addText(QPointF(0, 0), font, text)
    bounds = path.boundingRect()
    if bounds.width() <= 0 or bounds.height() <= 0:
        return []
    scale = min(max(1, w - 16) / bounds.width(), max(1, h - 12) / bounds.height())
    if not math.isfinite(scale) or scale <= 0:
        return []
    left = x + (w - bounds.width() * scale) / 2
    top = y + (h - bounds.height() * scale) / 2
    return [
        [QPointF(left + (p.x() - bounds.left()) * scale, top + (p.y() - bounds.top()) * scale) for p in poly]
        for poly in path.toSubpathPolygons() if len(poly) > 1
    ]

def _shape_duration(s):
    if s.get("type") == "text":
        return max(STEP, min(10.0, len(str(s.get("label") or "").strip()) * .25))
    return STEP

def sketch_duration(shapes):
    return sum(_shape_duration(s) for s in shapes) + .1

def _stroke_length(points):
    return sum(math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in zip(points, points[1:]))

def _partial_stroke(points, distance):
    shown = [points[0]]
    for a, b in zip(points, points[1:]):
        length = math.hypot(b.x() - a.x(), b.y() - a.y())
        if length <= 0:
            continue
        if distance >= length:
            shown.append(b); distance -= length
        else:
            k = max(0.0, distance / length)
            shown.append(QPointF(a.x() + (b.x() - a.x()) * k, a.y() + (b.y() - a.y()) * k))
            return shown, False
    return shown, True

def _draw_stroke(qp, points, c):
    if len(points) < 2:
        return
    path = QPainterPath(points[0])
    for p in points[1:]:
        path.lineTo(p)
    for wdt, al in ((12, 45), (3, 255)):
        pen(qp, c, al, wdt); qp.drawPath(path)

def sketch(qp, shapes, age, W, H, c):
    """Disegna le forme una dopo l'altra. Ritorna la punta della 'penna' mentre disegna."""
    tip, elapsed = None, age
    labels, occupied = [], []
    for shape in shapes:
        x, y = shape["x"] * W / 1000, shape["y"] * H / 1000
        if shape["type"] in ("arrow", "underline"):
            dx, dy = shape["x2"] * W / 1000 - x, shape["y2"] * H / 1000 - y
            # Reserve short segments, leaving space beside diagonal arrows.
            for j in range(10):
                occupied.append(QRectF(x + dx*j/10, y + dy*j/10, dx/10, dy/10)
                                .normalized().adjusted(-4, -4, 4, 4))
        else:
            occupied.append(QRectF(x, y, shape["w"] * W / 1000, shape["h"] * H / 1000))
    for i, s in enumerate(shapes):
        duration = _shape_duration(s)
        k = elapsed / (duration * .8)
        if k <= 0:
            break
        if s["type"] == "text":
            strokes = _text_strokes(s, W, H)
            remaining = sum(_stroke_length(points) for points in strokes) * min(1, k)
            for points in strokes:
                length = _stroke_length(points)
                shown, complete = _partial_stroke(points, remaining)
                _draw_stroke(qp, shown, c)
                if not complete:
                    tip = shown[-1]
                    break
                remaining -= length
            if k < 1:
                break
            elapsed -= duration
            continue
        pts = outline(s, W, H)
        shown, _ = _partial_stroke(pts, _stroke_length(pts) * min(1, k))
        path = QPainterPath(shown[0])
        for p in shown[1:]:
            path.lineTo(p)
        if s["type"] in ("box", "circle") and k >= 1:
            qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(col(c, 26)); qp.drawPath(path)
        for wdt, al in ((8, 100), (4.6, 170), (2.5, 255)):
            pen(qp, QColor("#04090d") if wdt == 4.6 else c, al, wdt); qp.drawPath(path)
        if k < 1:
            tip = shown[-1]
            break
        elif s.get("label"):
            labels.append(s)
        elapsed -= duration
    for number, shape in enumerate(labels, 1):
        label(qp, shape, number, W, H, c, occupied)
    return tip

def label(qp, s, n, W, H, c, occupied):
    x, y = s["x"] * W / 1000, s["y"] * H / 1000
    bottom = y + s["h"] * H / 1000
    if s["type"] in ("arrow", "underline"):
        x, y = (x + s["x2"] * W / 1000) / 2, (y + s["y2"] * H / 1000) / 2; bottom = y
    qp.setFont(px_font(14, QFont.Weight.Medium))
    text = f'{n:02d}   /   {s["label"]}'
    tr = qp.fontMetrics().boundingRect(QRect(0, 0, 250, 400), Qt.TextFlag.TextWordWrap, text)
    bw, bh = tr.width() + 26, tr.height() + 18
    candidates = []
    for left, top in ((x, bottom + 10), (x, y - bh - 10),
                      (x - bw - 10, y), (x + s["w"] * W / 1000 + 10, y)):
        candidates.append(QRectF(max(8, min(W - bw - 8, left)),
                                 max(8, min(H - bh - 8, top)), bw, bh))

    def overlap(rect):
        area = 0
        for other in occupied:
            intersection = rect.intersected(other)
            area += intersection.width() * intersection.height()
        return area

    r = min(candidates, key=overlap)
    occupied.append(r.adjusted(-4, -4, 4, 4))
    pen(qp, c, 190, 1.2); qp.setBrush(QColor(7, 14, 30, 240)); qp.drawRoundedRect(r, 11, 11)
    qp.setPen(QColor("#f1f9ff")); qp.drawText(r.adjusted(13, 9, -10, -6), int(Qt.TextFlag.TextWordWrap), text)

def clean_shapes(raw):
    """Valida le forme del modello: numeri nel range 0-1000, massimo 12."""
    out = []
    for s in (raw if isinstance(raw, list) else [])[:12]:
        if not isinstance(s, dict) or s.get("type") not in ("box", "circle", "arrow", "underline", "text"):
            continue
        try:
            n = {k: max(0.0, min(1000.0, float(s.get(k, d)))) for k, d in (("x", None), ("y", None), ("w", 120), ("h", 70), ("x2", 0), ("y2", 0))}
        except (TypeError, ValueError):
            continue
        out.append({**n, "type": s["type"], "label": str(s.get("label") or "")[:120]})
    return out
