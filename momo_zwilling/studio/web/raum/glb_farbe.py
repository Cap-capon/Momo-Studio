"""Farbe der gebackenen Räume nachstellen (Belichtung, Wärme, Filmic-Kurve, Kontrast, Sättigung), ohne neu zu backen.

    python glb_farbe.py <ein.glb> <aus.glb> [belichtung waerme kontrast saettigung]

Liest jede eingebettete Lichttextur, rechnet in linearem Licht (Belichtung, Weißabgleich, ACES-Filmic wie Unreal), danach
Kontrast und Sättigung in sRGB, und schreibt die .glb mit den neuen JPEGs.
"""
import io
import json
import struct
import sys

import numpy as np
from PIL import Image


def lin(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)


def aces(x):                                                       # Narkowicz 2015
    return np.clip((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0, 1)


def stellen(rgb, belichtung=1.6, waerme=0.03, kontrast=1.08, saettigung=1.18):
    x = lin(rgb) * belichtung
    x = x * np.array([1 + waerme, 1 + waerme * 0.25, 1 - waerme])       # warmes Tageslicht
    x = srgb(aces(x * 1.25))                                         # 1,25: ACES dunkelt Mitten ab, hier ausgleichen
    luma = (x * [0.2126, 0.7152, 0.0722]).sum(-1, keepdims=True)
    x = luma + (x - luma) * saettigung
    x = 0.5 + (x - 0.5) * kontrast
    return np.clip(x, 0, 1)


def main(ein, aus, *werte):
    werte = [float(v) for v in werte]
    roh = open(ein, "rb").read()
    laenge_json = struct.unpack_from("<I", roh, 12)[0]
    gltf = json.loads(roh[20:20 + laenge_json])
    bin_start = 20 + laenge_json + 8
    binaer = roh[bin_start:bin_start + struct.unpack_from("<I", roh, 20 + laenge_json)[0]]
    views = gltf["bufferViews"]
    neu_teile, neu_views, pos = [], [], 0
    bild_views = {img["bufferView"] for img in gltf.get("images", [])}
    for i, v in enumerate(views):
        daten = binaer[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]
        if i in bild_views:
            b = np.asarray(Image.open(io.BytesIO(daten)).convert("RGB"), dtype=np.float32) / 255
            out = io.BytesIO()
            Image.fromarray((stellen(b, *werte) * 255 + 0.5).astype(np.uint8)).save(out, "JPEG", quality=90)
            daten = out.getvalue()
        while pos % 4:
            neu_teile.append(b"\0"); pos += 1
        nv = dict(v, byteOffset=pos, byteLength=len(daten))
        neu_views.append(nv); neu_teile.append(daten); pos += len(daten)
    gltf["bufferViews"] = neu_views
    for img in gltf.get("images", []):
        img["mimeType"] = "image/jpeg"
    gltf["buffers"][0]["byteLength"] = pos
    j = json.dumps(gltf, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    b_ = b"".join(neu_teile); b_ += b"\0" * (-len(b_) % 4)
    with open(aus, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(j) + 8 + len(b_)))
        f.write(struct.pack("<II", len(j), 0x4E4F534A)); f.write(j)
        f.write(struct.pack("<II", len(b_), 0x004E4942)); f.write(b_)


if __name__ == "__main__":
    main(*sys.argv[1:])
