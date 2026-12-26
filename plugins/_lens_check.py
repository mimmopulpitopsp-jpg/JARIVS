"""Secondo passaggio: il modello riguarda il proprio disegno e lo corregge."""
import io, json
from PIL import Image, ImageDraw

ART = ("Sei un illustratore scientifico. Qualità richiesta: anatomia, proporzioni e posizioni delle parti corrette; "
       "prima pianifica le parti e le loro relazioni, poi disegna dallo sfondo al primo piano. Usa path con curve di Bézier, "
       "gradienti per volume, ombre e riflessi, molti dettagli; etichette leggibili (almeno 15px) fuori dal soggetto, "
       "con linee guida che toccano la parte giusta e senza sovrapporsi. ")

def svg_png(svg):
    from PyQt6.QtCore import QBuffer, QByteArray, QIODevice
    from PyQt6.QtGui import QColor, QImage, QPainter
    from PyQt6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not r.isValid():
        return None
    img = QImage(1200, 900, QImage.Format.Format_RGB32); img.fill(QColor(10, 16, 30))
    p = QPainter(img); r.render(p); p.end()
    buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); img.save(buf, "JPG", 92)
    return bytes(buf.data())

def marked(jpeg, shapes):
    """Screenshot con le forme proposte disegnate sopra, per controllarne la posizione."""
    img = Image.open(io.BytesIO(jpeg)).convert("RGB"); d = ImageDraw.Draw(img); W, H = img.size
    for i, s in enumerate(shapes, 1):
        x, y = s["x"] * W / 1000, s["y"] * H / 1000
        if s["type"] in ("arrow", "underline"):
            d.line([x, y, s["x2"] * W / 1000, s["y2"] * H / 1000], fill=(255, 0, 170), width=4)
        elif s["type"] == "text":
            d.text((x, y), s["label"], fill=(255, 0, 170))
        else:
            box = [x, y, x + s["w"] * W / 1000, y + s["h"] * H / 1000]
            (d.ellipse if s["type"] == "circle" else d.rectangle)(box, outline=(255, 0, 170), width=4)
        d.text((x + 4, y + 2), str(i), fill=(255, 0, 170))
    out = io.BytesIO(); img.save(out, "JPEG", quality=90)
    return out.getvalue()

def review_svg(ask, topic, raw, svg, safe):
    """Ritorna (raw, svg) corretti; se il controllo fallisce tiene l'originale."""
    try:
        png = svg_png(svg)
        prompt = (ART + f"Soggetto richiesto: {topic}. L'immagine è il rendering del tuo SVG. Cerca errori anatomici o tecnici, "
                  "parti mancanti, proporzioni sbagliate, etichette sovrapposte o che indicano il punto sbagliato e correggili tutti. "
                  'Rispondi SOLO JSON {"title":"","svg":"<svg completo corretto>","notes":""}. SVG attuale:\n' + svg)
        new = ask(prompt, png, timeout_s=120) if png else None
        fixed = safe(new.get("svg")) if isinstance(new, dict) else None
        if fixed and svg_png(fixed):
            return {**raw, **new}, fixed
    except Exception as e:                                        # noqa: BLE001
        print(f"[Lente] controllo disegno saltato: {e}")
    return raw, svg

def review_shapes(ask, topic, jpeg, shapes, clean):
    try:
        prompt = (f"Richiesta: {topic}. Sull'immagine ci sono in magenta le forme numerate proposte. Controlla che ognuna "
                  "racchiuda o indichi ESATTAMENTE l'elemento giusto e correggi le coordinate (0-1000). Mantieni le etichette. "
                  'Rispondi SOLO JSON {"shapes":[...]}. Forme attuali: ' + json.dumps(shapes, ensure_ascii=False))
        new = ask(prompt, marked(jpeg, shapes), timeout_s=60)
        return clean(new.get("shapes")) or shapes
    except Exception as e:                                        # noqa: BLE001
        print(f"[Lente] controllo posizioni saltato: {e}")
        return shapes
