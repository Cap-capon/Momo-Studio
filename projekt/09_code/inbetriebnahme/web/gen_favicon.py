#!/usr/bin/env python3
"""Erzeugt das Favicon der Live-Ansicht.
aber mittig, so sieht das unsymmetrisch aus“. Jetzt: nur der Kopf, genau in der Mitte des Rasters (links/rechts und oben/unten
gleicher Rand), ohne Kachel; ein dunkler Rand hält den hellen Kopf auf hellen und dunklen Tab-Leisten sichtbar.
Farben wie web/momo-180.png: heller Kopf, dunkles Gesicht, türkise Augen. Eigene Zeichnung, keine fremde Vorlage.

Aufruf (Mac, braucht Pillow):  python3 web/gen_favicon.py
Schreibt in web/:  momo.svg (Browser-Tab, scharf in jeder Größe), momo-32.png, favicon.ico (16, 32, 48 px).
Erzeugte Dateien nicht von Hand ändern, sondern hier und neu erzeugen."""
import io, os, sys
from PIL import Image, ImageDraw

WEB = os.path.dirname(os.path.abspath(__file__))
KANTE, KOPF, GESICHT, AUGE = "#1b1c1e", "#e0ded7", "#030405", "#5fe3df"      # Kopf, Gesicht, Augen aus momo-180.png gemessen


def form(klein=False):
    """Zeichnung im Raster 32 × 32, alles um die Mitte (16, 16). klein: für 16 px ohne Mund und mit größeren Augen."""
    return {"kante": (1, 3, 31, 29, 7.5), "kopf": (2.4, 4.4, 29.6, 27.6, 6.2), "gesicht": (5.5, 7.5, 26.5, 24.5, 3.6),
            "augen": [(9.3, 11.5, 14.1, 18.5, 1.6), (17.9, 11.5, 22.7, 18.5, 1.6)] if not klein else [(8.6, 11, 14.2, 19.5, 1.6), (17.8, 11, 23.4, 19.5, 1.6)],
            "mund": None if klein else (13.4, 19.8, 18.6, 22.0)}


def svg():
    f = form()
    r = lambda x0, y0, x1, y1, ra, farbe: f'<rect x="{x0}" y="{y0}" width="{x1 - x0:g}" height="{y1 - y0:g}" rx="{ra}" fill="{farbe}"/>'
    teile = [r(*f["kante"], KANTE), r(*f["kopf"], KOPF), r(*f["gesicht"], GESICHT)] + [r(*a, AUGE) for a in f["augen"]]
    x0, y0, x1, y1 = f["mund"]
    teile.append(f'<path d="M{x0} {y0} Q{(x0 + x1) / 2:g} {y1 + 1.2:g} {x1} {y0}" fill="none" stroke="{AUGE}" stroke-width="1.1" stroke-linecap="round"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><!-- Momo, erzeugt von web/gen_favicon.py, nicht von Hand ändern -->'
            + "".join(teile) + "</svg>\n")


def bild(px):
    """Pixelbild px × px mit durchsichtigem Hintergrund: achtfach groß zeichnen, dann verkleinern (glatte Kanten)."""
    s = px * 8 / 32; f = form(klein=px <= 16)
    im = Image.new("RGBA", (px * 8, px * 8), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    # Pillow zeichnet das Ende eines Rechtecks einschließlich: ein Bildpunkt weniger, sonst ist die rechte und untere Seite dicker
    rr = lambda x0, y0, x1, y1, ra, farbe: d.rounded_rectangle([x0 * s, y0 * s, x1 * s - 1, y1 * s - 1], radius=ra * s, fill=farbe)
    rr(*f["kante"], KANTE); rr(*f["kopf"], KOPF); rr(*f["gesicht"], GESICHT)
    for a in f["augen"]: rr(*a, AUGE)
    if f["mund"]:
        x0, y0, x1, y1 = f["mund"]
        d.arc([x0 * s, (y0 - 1.6) * s, x1 * s - 1, (y1 + 0.4) * s - 1], 20, 160, fill=AUGE, width=round(1.1 * s))
    return im.resize((px, px), Image.LANCZOS)


def main(ziel=WEB):
    with open(os.path.join(ziel, "momo.svg"), "w", encoding="utf-8") as f: f.write(svg())
    bild(32).save(os.path.join(ziel, "momo-32.png"), optimize=True)
    gross = bild(48)
    gross.save(os.path.join(ziel, "favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48)], append_images=[bild(16), bild(32)])
    return [os.path.join(ziel, n) for n in ("momo.svg", "momo-32.png", "favicon.ico")]


if __name__ == "__main__":
    for p in main(sys.argv[1] if len(sys.argv) > 1 else WEB): print(p, os.path.getsize(p), "Bytes")
