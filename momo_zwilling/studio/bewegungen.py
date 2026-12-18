"""Momo-Studio: Gesten – Bibliothek lesen, eigene Gesten anlegen, ändern, löschen.

Bibliothek: 05_mockups/quelle/animation/gesten.json (erzeugt von gesten.py, im Studio nur lesen).
Eigene Gesten: daten/gesten_studio.json (schreibt das Studio, gleiches Format: Name → gruppe, text, dauer, keyframes).
Keyframes: [[t_s, {gelenk: grad}], …] mit den Gelenknamen von gesten.py (arm_l_1 … antenne_r, neck_pitch …, Beine).
Grenzen und Ruhestellung kommen aus gesten.py (GRENZEN, RUHE), damit Studio und Momo dieselben Werte nutzen.
"""
import importlib.util
import json
import math
import os
import re

from .. import koerper as K, pfade

EIGENE = pfade.daten("gesten_studio.json")
KOPF = ("neck_pitch", "head_pitch", "head_yaw", "head_roll")
ZU_MODELL = {v: k for k, v in K.GESTEN_NAME.items()}          # arm_l_1 → left_shoulder_pitch, antenne_l → left_antenna
NAMEN = {
    "neck_pitch": "Hals nicken", "head_pitch": "Kopf nicken", "head_yaw": "Kopf drehen", "head_roll": "Kopf neigen",
    "antenne_l": "Antenne links", "antenne_r": "Antenne rechts",
    "arm_l_1": "Schulter links vor/zurück", "arm_l_2": "Schulter links seitlich", "arm_l_3": "Ellbogen links",
    "arm_l_4": "Handgelenk links", "arm_l_5": "Greifer links",
    "arm_r_1": "Schulter rechts vor/zurück", "arm_r_2": "Schulter rechts seitlich", "arm_r_3": "Ellbogen rechts",
    "arm_r_4": "Handgelenk rechts", "arm_r_5": "Greifer rechts",
}
for _s, _n in (("left", "links"), ("right", "rechts")):
    NAMEN.update({f"{_s}_hip_yaw": f"Hüfte {_n} drehen", f"{_s}_hip_roll": f"Hüfte {_n} seitlich",
                  f"{_s}_hip_pitch": f"Hüfte {_n} nicken", f"{_s}_knee": f"Knie {_n}", f"{_s}_ankle": f"Fuß {_n}"})
GRUPPEN = [("Kopf", list(KOPF)), ("Antennen", ["antenne_l", "antenne_r"]),
           ("Arm links", [f"arm_l_{i}" for i in range(1, 6)]), ("Arm rechts", [f"arm_r_{i}" for i in range(1, 6)]),
           ("Beine", [f"{s}_{j}" for s in ("left", "right") for j in ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle")])]
_quelle = None


def quelle():
    """gesten.py als Modul (GRENZEN, RUHE, FPS). Fehlt die Datei, Standardwerte aus dem Modell."""
    global _quelle
    if _quelle is None:
        p = os.path.join(os.path.dirname(pfade.GESTEN_JSON), "gesten.py")
        spec = importlib.util.spec_from_file_location("momo_gesten_quelle", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _quelle = mod
    return _quelle


def grenzen():
    return {k: [float(a), float(b)] for k, (a, b) in quelle().GRENZEN.items()}


def ruhe():
    return {k: float(v) for k, v in quelle().RUHE.items()}


def bibliothek():
    try:
        return json.load(open(pfade.GESTEN_JSON, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def eigene():
    try:
        return json.load(open(EIGENE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def alle():
    """Name → Geste mit 'quelle' (bibliothek | eigen). Eigene Gesten mit gleichem Namen ersetzen die der Bibliothek."""
    aus = {n: dict(g, quelle="bibliothek") for n, g in bibliothek().items()}
    aus.update({n: dict(g, quelle="eigen") for n, g in eigene().items()})
    return aus


def liste():
    return [dict(name=n, gruppe=g.get("gruppe", ""), text=g.get("text", ""), dauer=g.get("dauer", 0), quelle=g["quelle"],
                 keyframes=g.get("keyframes", [])) for n, g in alle().items()]


def _endlich(v, was):
    """Zahl aus dem Editor; NaN, unendlich, Text oder Wahrheitswert sind ein Fehler (min/max klemmt NaN nicht)."""
    if isinstance(v, bool):
        raise ValueError(f"{was}: keine gültige Zahl")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{was}: keine gültige Zahl") from None
    if not math.isfinite(x):
        raise ValueError(f"{was}: keine gültige Zahl")
    return x


def pruefen(name, geste):
    """Geste aus dem Editor prüfen: Name, Dauer, Keyframes zeitlich sortiert, Werte in den Grenzen von gesten.py."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not 2 <= len(name) <= 40 or not re.fullmatch(r"[\w äöüÄÖÜß\-]+", name):
        raise ValueError("Name: 2–40 Zeichen, nur Buchstaben, Ziffern, Leerzeichen und Bindestrich")
    gr = grenzen()
    kfs = []
    for t, q in sorted(geste.get("keyframes", []), key=lambda k: _endlich(k[0], "Zeitpunkt")):
        t = round(float(t), 3)
        if not 0 <= t <= 30:
            raise ValueError("Zeitpunkte zwischen 0 und 30 s")
        werte = {}
        for k, v in q.items():
            if k not in gr:
                raise ValueError(f"unbekanntes Gelenk {k}")
            lo, hi = gr[k]
            werte[k] = round(min(max(_endlich(v, k), lo), hi), 1)        # NaN/inf wird abgelehnt, nicht geklemmt
        kfs.append([t, werte])
    if len(kfs) < 2:
        raise ValueError("mindestens zwei Keyframes")
    dauer = round(max(min(_endlich(geste.get("dauer") or 0, "Dauer"), 30.0), kfs[-1][0]), 3)
    return name, {"gruppe": str(geste.get("gruppe") or "Eigene")[:30], "text": str(geste.get("text") or "")[:200],
                  "dauer": dauer, "keyframes": kfs}


def speichern(name, geste, alter_name=None):
    name, g = pruefen(name, geste)
    e = eigene()
    if alter_name and alter_name != name:
        e.pop(alter_name, None)
    e[name] = g
    tmp = EIGENE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False, indent=1)
    os.replace(tmp, EIGENE)
    return name


def loeschen(name):
    e = eigene()
    if name not in e:
        raise ValueError("nur eigene Gesten lassen sich löschen")
    del e[name]
    with open(EIGENE, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False, indent=1)


def stellung(geste, t):
    """Gelenkwerte (Grad, Namen wie gesten.py) einer Geste zum Zeitpunkt t, weich zwischen den Keyframes überblendet."""
    kfs = geste["keyframes"]
    a, b = kfs[0], kfs[-1]
    if t <= kfs[0][0]:
        b = a
    for x, y in zip(kfs, kfs[1:]):
        if x[0] <= t <= y[0]:
            a, b = x, y
            break
    w = 0.0 if b[0] == a[0] else min(1.0, max(0.0, (t - a[0]) / (b[0] - a[0])))
    w = w * w * (3 - 2 * w)
    aus = {}
    for k in set(a[1]) | set(b[1]):
        va, vb = a[1].get(k, b[1].get(k, 0.0)), b[1].get(k, a[1].get(k, 0.0))
        aus[k] = va * (1 - w) + vb * w
    return aus


def modell_name(k):
    """Gesten-Name → Gelenkname im Modell (arm_l_1 → left_shoulder_pitch); Kopf und Beine heißen gleich."""
    return ZU_MODELL.get(k, k)


def in_radiant(werte):
    return {modell_name(k): math.radians(v) for k, v in werte.items()}
