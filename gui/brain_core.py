"""Effetti orbitali e particelle condivisi dai centri HUD."""
import json
import math
from pathlib import Path
from PyQt6.QtCore import QPointF, QLineF, QRectF, Qt
from PyQt6.QtGui import QColor, QPen, QRadialGradient

MARK = Path.home() / ".jarvis_brain_centre"
EXTRA = ("brain", "vortice")
_TICKS = [QLineF(1.15 * math.cos(a), 1.15 * math.sin(a), d * math.cos(a), d * math.sin(a))
          for i in range(120) for a, d in [(math.tau * i / 120, 1.195 if i % 5 == 0 else 1.166)]]
MEMORY = Path(__file__).resolve().parent.parent / "memory" / "long_term.json"

def saved():
    try:
        s = MARK.read_text().strip()
        if s in EXTRA:
            return s
        MARK.unlink(missing_ok=True)
        return None
    except OSError:
        return None

def choose(style):
    try:
        MARK.write_text(style) if style in EXTRA else MARK.unlink(missing_ok=True)
    except OSError:
        pass

def memory_notes():
    """Le cose che JARVIS ha salvato in memory/long_term.json, se il file esiste."""
    try:
        data = json.loads(MEMORY.read_text("utf-8"))
        out = []
        for group, items in data.items():
            for key, val in (items.items() if isinstance(items, dict) else []):
                val = val.get("value", val) if isinstance(val, dict) else val
                out.append({"name": str(key), "group": "JARVIS " + str(group), "text": str(val), "deg": 2})
        return out
    except (OSError, ValueError, AttributeError):
        return []

def _a(c, a):
    return QColor(c.red(), c.green(), c.blue(), max(0, min(255, int(a))))

def aura(p, cx, cy, r, col, t, energy):
    """Archi e particelle in orbita attorno al centro; energy sale quando parla."""
    if r <= 0:
        return
    halo = QRadialGradient(cx, cy, r * 1.52)
    halo.setColorAt(0, _a(col, 32 + 28 * energy))
    halo.setColorAt(.55, _a(col, 12))
    halo.setColorAt(.67, _a(col, 34 + 20 * energy))
    halo.setColorAt(1, _a(col, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(halo)
    p.drawEllipse(QPointF(cx, cy), r * 1.52, r * 1.52)
    p.save()
    p.translate(cx, cy)
    p.rotate((t * 3) % 360)
    p.scale(r, r)
    p.setPen(QPen(_a(col, 108), 1.1 / r))
    p.drawLines(_TICKS)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    for i, k in enumerate((1.12, 1.24)):
        p.setPen(QPen(_a(col, 70 + 100 * energy), 1.4))
        box = QRectF(cx - r * k, cy - r * k, 2 * r * k, 2 * r * k)
        start = t * (24 + 40 * energy) * (1 if i else -1)
        for off in (0, 180):
            p.drawArc(box, int(((start + off) % 360) * 16), 46 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(48):
        ang = i * 2.39996 + t * (.08 + (i % 5) * .02)
        d = r * (1.08 + (i % 7) * .05 + energy * .05 * math.sin(t * 9 + i))
        p.setBrush(_a(col, 60 + (i % 4) * 45))
        p.drawEllipse(QPointF(cx + math.cos(ang) * d, cy + math.sin(ang) * d * .94), 1.3, 1.3)

class Brain3D:
    def __init__(self):
        from plugins.obsidian_brain import scan, layout, icosphere, load_cfg
        self._scan, self._layout, self._load = scan, layout, load_cfg
        self.verts, self.edges = icosphere()
        self.yaw, self.pitch, self.zoom = .4, -.25, 1.0
        self.sel, self.screen = None, []
        self.reload()

    def reload(self):
        v = self._load()["vault"]
        self.notes, self.links = self._scan(v, 350) if v and Path(v).is_dir() else ([], [])
        self.notes = self.notes + memory_notes()
        self.pos, self.sel, self.screen = self._layout(self.notes), None, []

    def click(self, x, y):
        best = min(((math.hypot(q.x() - x, q.y() - y), i) for i, q in enumerate(self.screen)), default=(99, None))
        self.sel = best[1] if best[0] < 14 else None

    def paint(self, p, cx, cy, r, col, t, energy, *, glass=False):
        S = r * .66 * self.zoom
        dim = 1 / max(1.0, self.zoom) ** 1.3       # da vicino la rete si attenua
        yaw = self.yaw + (0 if self.sel is not None else t * .12)
        ca, sa, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(self.pitch), math.sin(self.pitch)
        def proj(v, k0=1.0):
            x, y, z = (c * k0 for c in v)
            x, z = x * ca + z * sa, -x * sa + z * ca
            y, z = y * cp - z * sp, y * sp + z * cp
            k = 4 / (4 - z)
            return QPointF(cx + x * S * k, cy + y * S * k), z
        g = QRadialGradient(cx, cy, S * 1.5)
        g.setColorAt(0, _a(col, 12 * dim)); g.setColorAt(.66, _a(col, (45 + 25 * energy) * dim)); g.setColorAt(1, _a(col, 0))
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(g); p.drawEllipse(QPointF(cx, cy), S * 1.5, S * 1.5)
        pts = [proj(v, 1 + (.02 + .07 * energy) * math.sin(v[0] * 6 + t * 3) * math.sin(v[1] * 5 - t * 2)) for v in self.verts]
        near, far = [], []
        for a, b in self.edges:
            (near if pts[a][1] + pts[b][1] > 0 else far).append(QLineF(pts[a][0], pts[b][0]))
        p.setPen(QPen(_a(col, (12 if glass else 30) * dim), .7)); p.drawLines(far)
        p.setPen(QPen(_a(col, (38 if glass else 80) * dim), .8)); p.drawLines(near)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(3 if self.zoom < 1.4 and not glass else 0):
            k = (t * .35 + i / 3) % 1
            p.setPen(QPen(_a(col, (60 + 90 * energy) * (1 - k)), 1.5))
            p.drawEllipse(QPointF(cx, cy), S * (1 + k * .8), S * (1 + k * .8))
        # Keep the interactive points just inside the glass surface, including
        # notes whose cluster centre is unusually far from the origin.
        q = [proj(v, min(.68, .99 / max(.001, math.hypot(*v))) if glass else 1.) for v in self.pos]
        self.screen = [pt for pt, _ in q]
        for i, (a, b) in enumerate(self.links):
            hot = self.sel in (a, b)
            p.setPen(QPen(_a(col.lighter(150), 230 if hot else 65), 1.8 if hot else .8))
            p.drawLine(q[a][0], q[b][0])
            if i % 4 == 0:                                   # impulsi di dati
                k = (t * .5 + i * .13) % 1
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(255, 255, 255, 200))
                p.drawEllipse(q[a][0] + (q[b][0] - q[a][0]) * k, 1.8, 1.8)
        hue = {n: QColor.fromHsv((col.hue() + (i*13) % 40 - 12) % 360 if glass else (165 + i * 61) % 360,
                                 95 if glass else 120, 255)
               for i, n in enumerate(sorted({n["group"] for n in self.notes}))}
        p.setPen(Qt.PenStyle.NoPen)
        for note, (pt, z) in zip(self.notes, q):
            c, s = hue[note["group"]], (1.8 + min(4, note["deg"] * .4)) * min(2.0, max(1.0, self.zoom ** .5))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_a(c, 45)); p.drawEllipse(pt, s * 3, s * 3)
            p.setBrush(_a(c, 180 + 60 * z)); p.drawEllipse(pt, s, s)
        if self.zoom > 1.8 and self.sel is None:             # nomi senza sovrapposizioni, prima i più vicini
            used = []
            for i in sorted(range(len(self.notes)), key=lambda i: -q[i][1]):
                if q[i][1] <= 0:
                    break
                name = self.notes[i]["name"].replace("_", " ")[:30]
                box = QRectF(q[i][0].x() + 9, q[i][0].y() - 11, p.fontMetrics().horizontalAdvance(name) + 14, 22)
                if any(box.intersects(u) for u in used):
                    continue
                used.append(box)
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(5, 9, 18, 205)); p.drawRoundedRect(box, 11, 11)
                p.setPen(QColor("white")); p.drawText(box, Qt.AlignmentFlag.AlignCenter, name)
        if self.sel is not None:
            n, pt = self.notes[self.sel], self.screen[self.sel]
            p.setPen(QPen(QColor("white"), 1.5)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(pt, 11, 11)
            dev = p.device()
            w = min(340, dev.width() - 20)
            body = f'{n["name"].replace("_", " ")}\n{n["group"]}\n\n{n["text"][:900]}'
            need = p.fontMetrics().boundingRect(0, 0, int(w - 28), 2000, int(Qt.TextFlag.TextWordWrap), body).height()
            box = QRectF(dev.width() - w - 10, 10, w, min(need + 30, dev.height() - 20))
            p.setBrush(QColor(6, 12, 24)); p.setPen(QPen(_a(col, 200), 1.2)); p.drawRoundedRect(box, 14, 14)
            p.save(); p.setClipRect(box.adjusted(14, 12, -14, -12))
            p.setPen(QColor("white"))
            p.drawText(box.adjusted(14, 12, -14, -12), int(Qt.TextFlag.TextWordWrap),
                       body)
            p.restore()
        if not self.notes and not glass:
            p.setPen(QColor("white"))
            p.drawText(QRectF(cx - r, cy - 12, 2 * r, 24), Qt.AlignmentFlag.AlignCenter, "Doppio clic per scegliere il vault")

def vortex(p, cx, cy, r, col, t, energy):
    from gui.orbit import particles
    particles(p, cx, cy, r, col, t, energy)

def particle_sphere(p, cx, cy, r, col, t, energy):
    """Sfera di particelle luminose, senza centro 3D Brain."""
    g = QRadialGradient(cx, cy, r)
    g.setColorAt(0, _a(col, 170 + int(60 * energy)))
    g.setColorAt(.55, _a(col, 45))
    g.setColorAt(1, _a(col, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), r, r)
    ay = t * .32
    ax = -.38 + math.sin(t * .2) * .08
    cyy, syy = math.cos(ay), math.sin(ay)
    cxx, sxx = math.cos(ax), math.sin(ax)
    points = []
    for i in range(950):
        y = 1 - i / 949 * 2
        rr = math.sqrt(max(0.0, 1 - y * y))
        th = i * 2.399963
        x = math.cos(th) * rr
        z = math.sin(th) * rr
        x1 = x * cyy + z * syy
        z1 = -x * syy + z * cyy
        y1 = y * cxx - z1 * sxx
        z2 = y * sxx + z1 * cxx
        k = 1 + energy * .16 * math.sin(i * .37 + t * 7)
        points.append((cx + x1 * r * k * (2.6 / (2.6 - z2 * .9)),
                       cy + y1 * r * k * (2.6 / (2.6 - z2 * .9)),
                       z2))
    for x, y, z in sorted(points, key=lambda q: q[2]):
        d = (z + 1) / 2
        p.setBrush(_a(QColor("white") if z > .6 else col, int(30 + 220 * d)))
        size = .8 + 1.9 * d
        p.drawEllipse(QPointF(x, y), size, size)

def particle_face(p, avatar, cx, cy, r, col, t, energy):
    """La testa 3D di JARVIS fatta di particelle, con fascio di scansione."""
    verts = avatar._pose()[0]
    scan = 1.2 - (t * .6 % 2.4)
    p.setPen(Qt.PenStyle.NoPen)
    for i, (x, y, z) in enumerate(verts):
        k = 4 / max(.35, 4 - z) * r
        lit = max(0.0, 1 - abs(y - scan) * 6)
        j = math.sin(t * 9 + i) * energy * 2.5
        d = max(0.0, min(1.0, (z + .6) / 1.4))
        p.setBrush(QColor(255, 255, 255, 230) if lit > .5 else _a(col, 45 + 200 * d))
        s = .8 + 1.1 * d + lit
        p.drawEllipse(QPointF(cx + x * k + j, cy - y * k), s, s)
