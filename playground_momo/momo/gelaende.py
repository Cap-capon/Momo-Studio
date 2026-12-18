"""Momo: Boden als Höhenfeld für die Trainingskette (daten/training_stufen.yaml, Schlüssel gelaende).

Aus scene_flat_terrain.xml wird scene_gelaende_<name>.xml: gleiche Szene, der ebene Boden ist durch ein Höhenfeld ersetzt
(Geom heißt weiter „floor“, wie in scene_rough_terrain des Originals). 10 × 10 m, Raster 2,5 cm. Die Mitte bleibt eben
(Momo startet dort), alle Höhen sind ≥ 0. Die vier Viertel tragen je eine Art Gelände, damit eine Stufe mehrere Dinge übt
und Früheres nicht verlernt wird. Mit gelaende.quader: true kommen Stufen und Schwellen als echte Quader
(Geoms kante_*) statt ins Höhenfeld. ERZEUGT – nicht von Hand ändern.
"""
import json
import math
import os
import shutil
import tempfile

import mujoco
import numpy as np

SEITE, RASTER, MITTE_R, RAND = 10.0, 400, 0.45, 0.25          # m, Zellen je Seite, ebene Mitte (Radius), Übergang (m)
VIERTEL = {"nordost": (1, 1), "nordwest": (-1, 1), "suedwest": (-1, -1), "suedost": (1, -1)}


def _glatt(a, n):
    for _ in range(n):
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0) + np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 5
    return a


def _art(p, x, y, rng):
    """Höhe (m) eines Viertels über dem ganzen Raster; der Aufrufer schneidet das Viertel aus."""
    art = p.get("art", "eben")
    r = np.maximum(np.abs(x), np.abs(y)) - MITTE_R              # Abstand vom Rand der Mitte (quadratische Ringe)
    if art == "uneben":
        z = _glatt(rng.random(x.shape), 3)
        z = (z - z.min()) / (z.max() - z.min())
        return z * float(p.get("hoehe", 0.01))
    if art == "stufen":                                         # Podeste: jeder zweite Ring ist um „hoehe“ höher
        b = float(p.get("breite", 0.4))
        return np.where((np.floor(np.maximum(r, 0) / b) % 2) == 1, float(p.get("hoehe", 0.01)), 0.0)
    if art == "schwellen":                                      # 5 cm breite Leisten alle 40 cm
        return np.where((np.maximum(r, 0) % 0.40) > 0.35, float(p.get("hoehe", 0.015)), 0.0)
    if art == "huegel":                                         # sanfte Hügel (Draußen, Stufe 6.7): größte Steigung = grad
        z = _glatt(rng.random(x.shape), int(p.get("glaetten", 25)))
        z = z - z.min()
        dx = SEITE / x.shape[0]
        steil = float(np.max(np.hypot(*np.gradient(z, dx)))) or 1.0
        return z * math.tan(math.radians(float(p.get("grad", 6)))) / steil
    if art == "rampen":                                         # 1 m hoch, 0,5 m eben oben, 1 m runter, 0,5 m eben unten
        s = math.tan(math.radians(float(p.get("grad", 4))))
        t = np.maximum(r, 0) % 3.0
        return s * np.where(t < 1.0, t, np.where(t < 1.5, 1.0, np.where(t < 2.5, 2.5 - t, 0.0)))
    return np.zeros_like(x)


QUADER_ARTEN = ("stufen", "schwellen", "treppe", "hindernisse")


def _ringe(p, bis=None):
    """Erhöhte Ringe einer Quader-Art als (innen, außen) im Abstand max(|x|, |y|) vom Ursprung, wie in _art.
    bis: Quader nur bis zu diesem Abstand (yaml gelaende.quader_bis); jeder Quader ist ein Kollisionspaar je Fuß mehr."""
    art, rand = p.get("art"), min(SEITE / 2 - 0.05, float(bis) if bis else SEITE)
    if art == "stufen":
        b = float(p.get("breite", 0.4))
        lagen = [(MITTE_R + (2 * j + 1) * b, MITTE_R + (2 * j + 2) * b) for j in range(int(SEITE / b))]
    elif art == "treppe":                                       # Ringe ohne Lücke, jeder eine Stufe höher (quader() setzt die Höhe)
        b = float(p.get("breite", 0.3))
        lagen = [(MITTE_R + j * b, MITTE_R + (j + 1) * b) for j in range(int(SEITE / b))]
    else:
        lagen = [(MITTE_R + 0.35 + 0.40 * j, MITTE_R + 0.40 + 0.40 * j) for j in range(int(SEITE / 0.4))]
    return [(i, min(a, rand)) for i, a in lagen if i < rand]


def quader(gelaende):
    """Stufen und Schwellen als echte Quader statt im Höhenfeld (yaml gelaende.quader: true).

    Im Höhenfeld wird jede Kante zu einer Schräge über eine Rasterzelle (bei Raster 100: 10 cm), Momo lernt so keine
    Kante. Je Ring und Viertel zwei Quader (ein L), ab RAND von den Achsen weg, damit die Viertel sich nicht berühren.
    Rückgabe: Liste (mitte_x, mitte_y, halb_x, halb_y, hoehe) in m."""
    if not gelaende.get("quader"):
        return []
    liste = []
    for name, (sx, sy) in VIERTEL.items():
        p = gelaende.get(name) or {}
        if p.get("art") not in QUADER_ARTEN:
            continue
        h = float(p.get("hoehe", 0.01 if p["art"] == "stufen" else 0.015))
        if p["art"] == "hindernisse":                           # verstreute kleine Quader: Kabel, Teppichkanten, Spielzeug
            rng = np.random.default_rng(int(p.get("saat", 11)) + len(liste))
            bis = min(SEITE / 2 - 0.1, float(gelaende.get("quader_bis") or SEITE))
            for _ in range(int(p.get("anzahl", 8))):
                hz = rng.uniform(*p.get("hoehe_bereich", [0.008, 0.03]))
                lang, quer = rng.uniform(0.1, 0.6), rng.uniform(0.02, 0.06)
                hx, hy = (lang / 2, quer / 2) if rng.random() < 0.5 else (quer / 2, lang / 2)
                mx, my = sx * rng.uniform(RAND + 0.2, bis), sy * rng.uniform(RAND + 0.2, bis)
                liste.append((mx, my, hx, hy, hz))
            continue
        stufen = int(p.get("stufen", 4))
        for j, (innen, aussen) in enumerate(_ringe(p, gelaende.get("quader_bis"))):
            hz = h
            if p["art"] == "treppe":                            # hoch, oben eben, wieder runter, unten eben (je „stufen“ Ringe)
                k = j % (2 * stufen + 2)
                hz = h * (k + 1 if k < stufen else stufen if k == stufen else 2 * stufen - k if k <= 2 * stufen else 0)
                if hz <= 0:
                    continue
            for x0, x1, y0, y1 in ((innen, aussen, RAND, aussen), (RAND, innen, innen, aussen)):
                if x1 - x0 > 0.01 and y1 - y0 > 0.01:
                    liste.append((sx * (x0 + x1) / 2, sy * (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2, hz))
    return liste


def balken(gelaende):
    """Schmale Balken als Kreuz durch die Mitte (yaml gelaende.balken: {breite, hoehe, laenge}): Momo startet darauf und
    läuft in jede Achsrichtung einen Balken entlang. → Liste (mitte_x, mitte_y, halb_x, halb_y, hoehe)."""
    b = gelaende.get("balken")
    if not b:
        return []
    w, h, L = float(b.get("breite", 0.1)), float(b.get("hoehe", 0.02)), float(b.get("laenge", 3.0))
    return [(L / 2 - 0.15, 0.0, L / 2 + 0.15, w / 2, h), (-(L / 2 - 0.15), 0.0, L / 2 + 0.15, w / 2, h),
            (0.0, L / 2 - 0.15, w / 2, L / 2 + 0.15, h), (0.0, -(L / 2 - 0.15), w / 2, L / 2 + 0.15, h)]


FUSS_TEILE = 4                                                 # wie studio/welt.py


def rampen_profil(lauf, neigung, fuss, teile=FUSS_TEILE):
    """Höhenprofil (x, z) einer Rampe mit weich auslaufendem Fuß, gleiche Rechnung wie studio/welt.py rampen_profil
    (hier ohne Abhängigkeit vom Studio, weil playground_momo allein auf den Trainingsrechner geht).
    teile: Stücke des Fußes; im Training weniger als im Studio, weil jedes Stück ein Kollisionsnetz mehr je Fuß ist."""
    t, l = math.tan(math.radians(abs(neigung))), lauf / 2
    f = min(fuss, 0.4 * lauf)
    pkt = [(-l + f * i / teile, t * (f * i / teile) ** 2 / (2 * f)) for i in range(teile + 1)]
    pkt.append((l, max(t * f / 2 + t * (lauf - f), 0.002)))
    return pkt


def keil_stuecke(k):
    """Ecken der konvexen Stücke eines Keils im Keil-System. Ohne fuss ein Stück mit hartem Knick (Stufe 6.2), mit fuss
    je Profilabschnitt ein Prisma wie die Studio-Rampe (MuJoCo nimmt bei Netzen die konvexe Hülle)."""
    a = math.radians(float(k["neigung"]))
    lauf, hoch = float(k.get("laenge", 0.6)) * math.cos(a), float(k.get("laenge", 0.6)) * math.sin(a)
    l, b = lauf / 2, float(k.get("breite", 0.5)) / 2
    if not k.get("fuss"):
        return [[(-l, -b, 0), (-l, b, 0), (l, -b, 0), (l, b, 0), (l, -b, hoch), (l, b, hoch)]]
    pkt = rampen_profil(lauf, float(k["neigung"]), float(k["fuss"]), int(k.get("fuss_teile", FUSS_TEILE)))
    teile = []
    for (x0, z0), (x1, z1) in zip(pkt[:-1], pkt[1:]):
        unten = [(x0, -b, 0), (x0, b, 0), (x1, -b, 0), (x1, b, 0)]
        teile.append(unten + [(x1, -b, z1), (x1, b, z1)] + ([(x0, -b, z0), (x0, b, z0)] if z0 > 1e-6 else []))
    return teile


def _streuen(rng, n, r_min, r_max, abstand, belegt):
    """n Plätze im Ring r_min … r_max, untereinander und zu belegt mindestens abstand entfernt (gibt weniger zurück, wenn es eng wird)."""
    aus = []
    for _ in range(200 * max(n, 1)):
        if len(aus) >= n:
            break
        r, w = rng.uniform(r_min, r_max), rng.uniform(0, 2 * math.pi)
        p = (r * math.cos(w), r * math.sin(w))
        if all(math.hypot(p[0] - q[0], p[1] - q[1]) >= abstand for q in belegt + aus):
            aus.append(p)
    return aus


def keile(gelaende):
    """Keile der Stufe: feste Liste (gelaende.keile: [{neigung, laenge, breite, pos, dreh}]) oder zufällig verteilt
    (gelaende.keile: {zufall: {anzahl, neigung: [min, max], laenge, breite, r: [min, max], saat}, fuss: m})."""
    k = gelaende.get("keile") or []
    if isinstance(k, list):
        return k
    z, fuss, teile = k.get("zufall") or {}, k.get("fuss"), int(k.get("fuss_teile", FUSS_TEILE))
    rng = np.random.default_rng(int(z.get("saat", 63)))
    plaetze = _streuen(rng, int(z.get("anzahl", 8)), *z.get("r", [0.9, 2.6]), 0.85, [])
    lo, hi = z.get("neigung", [4, 15])
    return [dict(neigung=float(lo + (hi - lo) * i / max(len(plaetze) - 1, 1)), laenge=float(z.get("laenge", 0.6)),
                 breite=float(z.get("breite", 0.5)), pos=list(p), dreh=float(rng.uniform(0, 360)), fuss=fuss, fuss_teile=teile)
            for i, p in enumerate(plaetze)]


def dinge(gelaende, belegt):
    """Stangen, gekippte Platten und Klötze (Stufen 6.3/6.4). → Liste (name, typ, halbe Größe, pos, quat).
    Alle heißen keil_*: Fußkontakt über die Kollision (joystick.py), Reibung wie der Boden (randomize.py)."""
    aus, rng = [], np.random.default_rng(int(gelaende.get("dinge_saat", 64)))

    def gier(w):
        return np.array([math.cos(w / 2), 0, 0, math.sin(w / 2)])

    def mal(a, b):
        w1, x1, y1, z1 = a
        w2, x2, y2, z2 = b
        return [w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2]

    s = gelaende.get("stangen")
    if s:                                                       # liegende runde Stangen (Studio: Stange Ø 3 cm)
        for i, p in enumerate(_streuen(rng, int(s.get("anzahl", 6)), 0.7, 2.8, 0.6, belegt)):
            r = rng.uniform(*s.get("durchmesser", [0.01, 0.04])) / 2
            liegend = [math.cos(math.pi / 4), 0, math.sin(math.pi / 4), 0]          # Achse z → x
            aus.append((f"keil_stange_{i}", "capsule", [r, float(s.get("laenge", 0.5)) / 2, 0], [p[0], p[1], r],
                        mal(gier(rng.uniform(0, math.pi)), liegend)))
            belegt = belegt + [p]
    pl = gelaende.get("platten")
    if pl:                                                      # gekippte Platten: eine Kante auf dem Boden, schräge Oberseite
        gx, gy = pl.get("groesse", [0.3, 0.3])
        dz = float(pl.get("dicke", 0.02)) / 2
        for i, p in enumerate(_streuen(rng, int(pl.get("anzahl", 4)), 0.8, 2.8, 0.7, belegt)):
            a = math.radians(rng.uniform(*pl.get("neigung", [5, 15])))
            kipp = [math.cos(a / 2), 0, -math.sin(a / 2), 0]                         # um y: +x-Ende hebt sich
            z = math.sin(a) * gx / 2 + math.cos(a) * dz
            aus.append((f"keil_platte_{i}", "box", [gx / 2, gy / 2, dz], [p[0], p[1], z], mal(gier(rng.uniform(0, 2 * math.pi)), kipp)))
            belegt = belegt + [p]
    kl = gelaende.get("kloetze")
    if kl:                                                      # hohe Klötze: nicht übersteigbar, Momo läuft dagegen (Stufe 6.4)
        for i in range(int(kl.get("anzahl", 8))):
            h = rng.uniform(*kl.get("hoehe", [0.10, 0.40]))
            bx, by = rng.uniform(*kl.get("breite", [0.15, 0.6]), 2)
            # nächste Kante mindestens abstand_start vom weitesten Startplatz (start_xy bis 0,3 m) entfernt
            r0 = float(kl.get("abstand_start", 0.22)) + 0.3 + math.hypot(bx, by) / 2
            p = (_streuen(rng, 1, r0, 2.8, 0.9, belegt) or [None])[0]
            if p is None:
                continue
            aus.append((f"keil_klotz_{i}", "box", [bx / 2, by / 2, h / 2], [p[0], p[1], h / 2], list(gier(rng.uniform(0, math.pi)))))
            belegt = belegt + [p]
    return aus


WOHNUNG = {
    "schwelle": dict(mass=(0.06, 0.80, 0.015)),
    "teppich": dict(mass=(1.20, 0.80, 0.012), solref=(0.04, 1.0)),
    "kabel": dict(kapsel=(0.003, 1.00)),
    "spielzeug": dict(mass=(0.12, 0.06, 0.05), lose=True),
    "bauklotz": dict(mass=(0.05, 0.05, 0.05)),
    "ring": dict(teile=dict(durchmesser=0.08, dicke=0.015)),
    "kegel": dict(teile=dict(durchmesser=0.06, hoehe=0.12)),
    "wuerfel_gross": dict(mass=(0.10, 0.10, 0.10), solref=(0.08, 1.0)),
    "kissen": dict(mass=(0.40, 0.40, 0.12), solref=(0.08, 1.0)),
    "stuhl": dict(moebel=dict(laenge=0.42, breite=0.42, sitz=0.45, bein=0.03, platte=0.025, lehne=0.40, lehne_dicke=0.025)),
    "tisch": dict(moebel=dict(laenge=0.80, breite=0.60, sitz=0.72, bein=0.03, platte=0.03)),
    "schrank": dict(mass=(0.40, 0.80, 0.90)),
    "wand": dict(mass=(0.10, 2.00, 1.00)),
    "spiegel": dict(mass=(0.03, 0.60, 1.20)),
    "glas": dict(mass=(0.02, 0.90, 2.00)),
}


def moebel_teile(m):
    """Stuhl und Tisch als Quader im Gegenstand-System (Mitte, halbe Größe): vier Beine, Platte, beim Stuhl die Lehne hinten (−x)."""
    l, b, h, s, p = m["laenge"] / 2, m["breite"] / 2, m["sitz"], m["bein"] / 2, m["platte"]
    teile = [((sx * (l - s), sy * (b - s), (h - p) / 2), (s, s, (h - p) / 2)) for sx in (-1, 1) for sy in (-1, 1)]
    teile.append(((0.0, 0.0, h - p / 2), (l, b, p / 2)))
    if m.get("lehne"):
        d = m["lehne_dicke"] / 2
        teile.append(((-l + d, 0.0, h + m["lehne"] / 2), (d, b, m["lehne"] / 2)))
    return teile


def _wohnung_aus_welt():
    """Maße, Weichheit und Möbelteile direkt aus dem Studio (welt.py ARTEN, WEICH, moebel_teile), damit Training und Studio
    dieselben Gegenstände haben. Ohne Studio-Code (oder ohne die Arten) gilt die Tabelle WOHNUNG oben."""
    try:
        from momo_zwilling.studio import welt as W
    except Exception:
        return dict(WOHNUNG), None
    if not all(a in W.ARTEN for a in WOHNUNG) or not hasattr(W, "moebel_teile"):
        return dict(WOHNUNG), None
    aus = {}
    for art in WOHNUNG:
        m = W.ARTEN[art][1]
        if art in ("stuhl", "tisch"):
            aus[art] = dict(moebel=dict(laenge=m["laenge"], breite=m["breite"]))
        elif art in ("ring", "kegel") and hasattr(W, "teile"):
            aus[art] = dict(teile=dict(m))
        elif "durchmesser" in m:
            aus[art] = dict(kapsel=(m["durchmesser"] / 2, m["laenge"]))
        else:
            aus[art] = dict(mass=(m["laenge"], m["breite"], m["hoehe"]))
        if art in getattr(W, "WEICH", {}):
            aus[art]["solref"] = (float(W.WEICH[art]), 1.0)
        if art in getattr(W, "LOSE", ()) and hasattr(W, "auto_teile"):
            aus[art]["lose"] = True
    return aus, W


def _qmul(a, b):
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return [w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2]


def greif_teile(art, m, W=None):
    """Ring und Kegel als Kapseln wie welt.teile (Gegenstand-System, Ursprung am Boden): [(Mitte, r, halbe Länge, quat)].
    Ohne Studio-Code dieselbe Rechnung."""
    if W is not None and hasattr(W, "teile"):
        return [(list(map(float, p)), float(r), float(hl), [float(x) for x in q]) for p, r, hl, q in W.teile({"art": art, "mass": dict(m)})]
    if art == "ring":
        r = min(m["dicke"], m["durchmesser"] / 3) / 2
        R = m["durchmesser"] / 2 - r
        halb, c = R * math.sin(math.pi / 8), R * math.cos(math.pi / 8)
        liegen = [math.cos(math.pi / 4), math.sin(math.pi / 4), 0.0, 0.0]
        return [([c * math.cos((k + 0.5) * math.pi / 4), c * math.sin((k + 0.5) * math.pi / 4), r], r, halb,
                 _qmul([math.cos((k + 0.5) * math.pi / 8), 0.0, 0.0, math.sin((k + 0.5) * math.pi / 8)], liegen)) for k in range(8)]
    h, r1 = m["hoehe"], m["durchmesser"] / 2
    s, q = h / 0.12, [1.0, 0.0, 0.0, 0.0]
    return [([0, 0, r1], r1, 0.0, q), ([0, 0, 0.07 * s], r1 * 2 / 3, 0.01 * s, q), ([0, 0, h - r1 / 3 - 0.005 * s], r1 / 3, 0.005 * s, q)]


AUTO_RAD, AUTO_RAD_MASSE, AUTO_ROLL, AUTO_MASSE = 0.22, 0.003, [0.005, 0.0001], 0.080


def auto_teile(m, W=None):
    """Spielzeugauto im Körpersystem wie welt.auto_teile: Aufbau (Mitte, halbe Maße) und Räder [(Mitte, r)]."""
    if W is not None and hasattr(W, "auto_teile"):
        return W.auto_teile(m)
    l, b, h = m["laenge"], m["breite"], m["hoehe"]
    rr = AUTO_RAD * h
    unten = 1.5 * rr
    return ([0.0, 0.0, unten / 2], [l / 2, b / 2, (h - unten) / 2]), [([sx * 0.32 * l, sy * (b / 2 - rr), rr - h / 2], rr) for sx in (-1, 1) for sy in (-1, 1)]


def wohnung(gelaende, belegt):
    """Gegenstände der Wohnung zufällig um die Mitte (gelaende.wohnung: {arten: [...], je_art: n, saat}).
    → Liste (name, typ, halbe Größe, pos, quat, solref oder None); Namen keil_wohnung_* bzw. keil_weich_* (weich)."""
    w = gelaende.get("wohnung")
    if not w:
        return []
    rng = np.random.default_rng(int(w.get("saat", 66)))
    tabelle, W = _wohnung_aus_welt()
    aus = []
    n = -1
    for art in w.get("arten", list(WOHNUNG)):            # eine Art darf mehrfach in der Liste stehen
        a = tabelle[art]
        for _ in range(int(w.get("je_art", 1))):
            n += 1
            if "mass" in a:
                groesse = max(a["mass"][0], a["mass"][1])
            elif "teile" in a:
                groesse = a["teile"]["durchmesser"]
            elif "kapsel" in a:
                groesse = a["kapsel"][1]
            else:
                groesse = max(a["moebel"]["laenge"], a["moebel"]["breite"])
            r0 = 0.22 + 0.3 + groesse / 2                      # Abstand zum weitesten Startplatz wie bei den Klötzen
            p = (_streuen(rng, 1, r0, 3.2, 0.5 + groesse / 2, belegt) or [None])[0]
            if p is None:
                continue
            belegt = belegt + [p]
            w_ = rng.uniform(0, 2 * math.pi)
            c, s_ = math.cos(w_), math.sin(w_)
            q = [math.cos(w_ / 2), 0.0, 0.0, math.sin(w_ / 2)]
            vor = "keil_weich" if a.get("solref") else "keil_wohnung"
            if a.get("lose"):
                # rollt: bauen() legt es als eigenen Körper hinter Momo (und hinter den Ball) an, Typ „auto“
                aus.append((f"ding_{art}_{n}", "auto", list(a["mass"]), [p[0], p[1], a["mass"][2] / 2], q, None))
            elif "teile" in a:
                for j, (mitte, r, hl, qt) in enumerate(greif_teile(art, a["teile"], W)):
                    qw = _qmul(q, qt)
                    mx, my, mz = mitte
                    aus.append((f"{vor}_{art}_{n}_{j}", "capsule" if hl > 0 else "sphere", [r, hl, 0],
                                [p[0] + c * mx - s_ * my, p[1] + s_ * mx + c * my, mz], qw, None))
            elif "mass" in a:
                lx, ly, lz = a["mass"]
                aus.append((f"{vor}_{art}_{n}", "box", [lx / 2, ly / 2, lz / 2], [p[0], p[1], lz / 2], q, a.get("solref")))
            elif "kapsel" in a:
                r, laenge = a["kapsel"]
                liegend = [math.cos(math.pi / 4), 0.0, math.sin(math.pi / 4), 0.0]
                w1, x1, y1, z1 = q
                w2, x2, y2, z2 = liegend
                qq = [w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                      w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2]
                aus.append((f"{vor}_{art}_{n}", "capsule", [r, laenge / 2, 0], [p[0], p[1], r], qq, None))
            else:
                teile = (W.moebel_teile({"art": art, "mass": dict(W.ARTEN[art][1])}) if W is not None else moebel_teile(WOHNUNG[art]["moebel"]))
                for j, (mitte, halb) in enumerate(teile):
                    mx, my, mz = mitte
                    aus.append((f"{vor}_{art}_{n}_{j}", "box", list(halb), [p[0] + c * mx - s_ * my, p[1] + s_ * mx + c * my, mz], q, None))
    return aus


# Draußen: Flächen mit eigener Reibung und Weichheit (flaeche_*, flach auf dem Boden, vom
# Zufall nicht verändert) und feste Hindernisse (keil_draussen_*). laenge × breite × hoehe in m. Liste für den:
# Hügel, Kies und Absätze kommen als Viertel des Höhenfelds bzw. als Quader.
DRAUSSEN = {
    "rasen": dict(mass=(1.6, 1.2, 0.01), reibung=0.9, solref=(0.05, 1.0)),
    "weg": dict(mass=(2.0, 0.6, 0.005), reibung=0.5),
    "pfuetze": dict(mass=(0.8, 0.6, 0.003), reibung=0.25),
    "absatz": dict(mass=(0.40, 0.80, 0.035)),                   # Block zum Hinaufsteigen (Treppe bis 4 cm bestanden)
    # laenge = Tiefe (x, Lehne hinten bei −x), breite = 1,20 m wie welt.py
    "bank": dict(moebel=dict(laenge=0.40, breite=1.20, sitz=0.45, bein=0.06, platte=0.04, lehne=0.40, lehne_dicke=0.04)),
    "baum": dict(stamm=(0.15, 2.0)),                             # Radius, Höhe
}


def _draussen_aus_welt():
    """Maße, Reibung, Weichheit und Bank-Teile direkt aus welt.py (ARTEN, REIBUNG_FEST, WEICH, moebel_teile); sonst DRAUSSEN."""
    try:
        from momo_zwilling.studio import welt as W
    except Exception:
        return dict(DRAUSSEN), None
    if not all(a in W.ARTEN for a in DRAUSSEN) or not hasattr(W, "moebel_teile"):
        return dict(DRAUSSEN), None
    aus = {}
    for art in DRAUSSEN:
        m = W.ARTEN[art][1]
        if art == "bank":
            aus[art] = dict(moebel=dict(laenge=m["laenge"], breite=m["breite"]))
        elif art == "baum":
            aus[art] = dict(stamm=(m["durchmesser"] / 2, m["hoehe"]))
        else:
            aus[art] = dict(mass=(m["laenge"], m["breite"], m["hoehe"]))
        if art in getattr(W, "REIBUNG_FEST", {}):
            aus[art]["reibung"] = float(W.REIBUNG_FEST[art])
        if art in getattr(W, "WEICH", {}):
            aus[art]["solref"] = (float(W.WEICH[art]), 1.0)
    return aus, W


def draussen(gelaende):
    """Flächen und Hindernisse für Draußen im ebenen Viertel suedost (gelaende.draussen: {arten: [...], saat}).
    → Liste (name, typ, halbe Größe, pos, quat, solref, reibung)."""
    d = gelaende.get("draussen")
    if not d:
        return []
    rng = np.random.default_rng(int(d.get("saat", 67)))
    aus, belegt = [], []
    tabelle, W = _draussen_aus_welt()

    def groesse_von(art):
        a = tabelle[art]
        return max(a["mass"][:2]) if "mass" in a else (a["stamm"][0] * 2 if "stamm" in a else max(a["moebel"]["laenge"], a["moebel"]["breite"]))

    # feste Plätze im ebenen Viertel suedost (x > 0, y < 0), je ±0,15 m verschoben und zufällig gedreht: bei zufälliger Suche
    # fand im 4-m-Viertel nicht jedes Teil Platz
    plaetze = iter([(1.7, -1.3), (3.6, -1.5), (1.5, -3.2), (3.4, -3.5), (0.9, -0.9), (2.5, -2.4), (4.4, -2.6), (2.4, -4.4), (4.4, -4.4)])
    for i, art in enumerate(d.get("arten", list(DRAUSSEN))):
        a = tabelle[art]
        groesse = groesse_von(art)
        p0 = next(plaetze, None)
        if p0 is None:
            continue
        p = (p0[0] + rng.uniform(-0.15, 0.15), p0[1] + rng.uniform(-0.15, 0.15))
        belegt.append((p, groesse))
        w_ = rng.uniform(0, 2 * math.pi)
        c, s_ = math.cos(w_), math.sin(w_)
        quat = [math.cos(w_ / 2), 0.0, 0.0, math.sin(w_ / 2)]
        if "mass" in a and art == "absatz":                    # fester Block, kein flacher Belag
            lx, ly, lz = a["mass"]
            aus.append((f"keil_draussen_{art}_{i}", "box", [lx / 2, ly / 2, lz / 2], [p[0], p[1], lz / 2], quat, None, None))
        elif "mass" in a:
            lx, ly, lz = a["mass"]
            aus.append((f"flaeche_{art}_{i}", "box", [lx / 2, ly / 2, lz / 2], [p[0], p[1], lz / 2], quat, a.get("solref"), a.get("reibung")))
        elif "stamm" in a:
            r, h = a["stamm"]
            # stehende Kapsel (MJX kennt Zylinder gegen Quader nicht); Gesamthöhe h
            aus.append((f"keil_draussen_{art}_{i}", "capsule", [r, h / 2 - r, 0], [p[0], p[1], h / 2], [1.0, 0, 0, 0], None, None))
        else:
            teile = W.moebel_teile({"art": art, "mass": dict(W.ARTEN[art][1])}) if W is not None else moebel_teile(DRAUSSEN[art]["moebel"])
            for j, (mitte, halb) in enumerate(teile):
                mx, my, mz = mitte
                aus.append((f"keil_draussen_{art}_{i}_{j}", "box", list(halb), [p[0] + c * mx - s_ * my, p[1] + s_ * mx + c * my, mz], quat, None, None))
    return aus


def hoehenstuecke(gelaende):
    """Hügel und Kiesbeete als eigene Höhenfeld-Stücke, gebaut wie im Studio (welt.hoehen_feld, gleiche Größe, Ausrichtung,
    Rand bündig) im Viertel nordwest (gelaende.hoehenstuecke: {huegel: n, kies: n, saat}). Größe, Steigung, Kieshöhe und
    Kiesmuster zufällig aus den Studio-Bereichen; ohne saat je Bau neu, damit Momo kein festes Muster lernt.
    → Liste (name, d, z, quat, pos); ohne Studio-Code leer."""
    h = gelaende.get("hoehenstuecke")
    if not h:
        return []
    try:
        from momo_zwilling.studio import welt as W
        W.hoehen_feld, W.HUEGEL_SEITE, W.HUEGEL_GRAD, W.KIES_HOEHE
    except Exception:
        return []
    saat = h.get("saat")
    rng = np.random.default_rng(int(saat) if saat is not None else None)
    stuecke = [("huegel", n) for n in range(int(h.get("huegel", 2)))] + [("kies", n) for n in range(int(h.get("kies", 3)))]
    aus, belegt = [], []
    for art, n in stuecke:
        if art == "huegel":
            # Seiten bis 2 m: größere Hügel (Studio bis 3 m) passen nicht zu zweit mit Kies ins Viertel
            m = {"laenge": rng.uniform(W.HUEGEL_SEITE[0], min(W.HUEGEL_SEITE[1], 2.0)), "breite": rng.uniform(W.HUEGEL_SEITE[0], min(W.HUEGEL_SEITE[1], 2.0)),
                 "grad": rng.uniform(*W.HUEGEL_GRAD)}
        else:
            m = {"laenge": rng.uniform(0.6, 1.5), "breite": rng.uniform(0.5, 1.2), "hoehe": rng.uniform(*W.KIES_HOEHE)}
        d = {"art": art, "mass": m, "id": f"{rng.integers(1 << 30):08x}"}
        r = math.hypot(m["laenge"], m["breite"]) / 2
        p = None
        for _ in range(2000):                                   # Viertel nordwest (x < 0, y > 0), Stücke ohne Überlappung
            q = (-rng.uniform(RAND + 0.1 + r, SEITE / 2 - 0.1 - r), rng.uniform(RAND + 0.1 + r, SEITE / 2 - 0.1 - r))
            if math.hypot(*q) > 0.5 + r and all(math.hypot(q[0] - b[0], q[1] - b[1]) > r + rb + 0.15 for b, rb in belegt):
                p = q
                break
        if p is None:
            continue
        belegt.append((p, r))
        w_ = rng.uniform(0, 2 * math.pi)
        aus.append((f"{'flaeche' if art in getattr(W, 'REIBUNG_FEST', {}) else 'keil'}_hfeld_{art}_{n}", d, W.hoehen_feld(d),
                    [math.cos(w_ / 2), 0.0, 0.0, math.sin(w_ / 2)], [p[0], p[1], 0.0], float(getattr(W, "REIBUNG_FEST", {}).get(art, 0)) or None))
    return aus


# Haus (Stufe 6.8): Reibung je Bodenart. Nasse Fliesen (0,3) übt Stufe 11 (glatter Boden).
HAUS = {"holz": 0.6, "fliesen": 0.5, "terrasse": 0.7, "stein": 0.8, "rasen": 0.9}


def haus_teile(gelaende):
    """Erdgeschoss des Hauses aus studio/haus.py (lauf_teile, Weltkoordinaten, Ursprung = Momos Start im Wohnzimmer).
    Böden und Außenflächen werden flaeche_* mit Reibung nach HAUS, Schwellen, Wände, Treppe und Möbel keil_haus_*.
    → (Liste (name, halbe Größe, pos, reibung oder None), Gartenhöhe) oder ([], None) ohne Haus."""
    h = gelaende.get("haus")
    if not h:
        return [], None
    from momo_zwilling.studio import haus as H
    plan = H.lesen()
    aus = []
    for i, q in enumerate(H.lauf_teile(plan, etage=int(h.get("etage", 0)))):
        art, halb = q.get("art"), [max(float(x) / 2, 0.001) for x in q["mass"]]
        if art in ("boden", "aussen"):
            boden = q.get("boden") or "holz"
            reib = HAUS["terrasse"] if (art == "aussen" and boden == "holz") else HAUS.get(boden, 0.6)
            aus.append((f"flaeche_haus_{q['name']}_{i}", halb, list(q["mitte"]), reib))
        else:
            aus.append((f"keil_haus_{art}_{q['name']}_{i}", halb, list(q["mitte"]), None))
    return aus, float(plan.get("garten", {}).get("z", 0.0))


ZWILLING = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))   # wie lernplan.py (im Bild ist playground/momo ein Link)
NACHBARN_4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
NACHBARN_8 = NACHBARN_4 + ((1, 1), (1, -1), (-1, 1), (-1, -1))


def _schieben(a, dj, di, fuell):
    """a um (dj, di) Zellen verschoben, freie Ränder mit fuell (für Nachbarvergleiche ohne Schleife)."""
    b = np.full_like(a, fuell)
    nj, ni = a.shape
    b[max(dj, 0):nj + min(dj, 0), max(di, 0):ni + min(di, 0)] = a[max(-dj, 0):nj + min(-dj, 0), max(-di, 0):ni + min(-di, 0)]
    return b


def _flaechen(maske):
    """Zusammenhängende Flächen (8er-Nachbarschaft) → Liste von (zeilen, spalten)."""
    from collections import deque
    gesehen = np.zeros_like(maske, bool)
    aus = []
    for j0, i0 in zip(*np.nonzero(maske)):
        if gesehen[j0, i0]:
            continue
        gesehen[j0, i0] = True
        q, js, is_ = deque([(j0, i0)]), [], []
        while q:
            j, i = q.popleft()
            js.append(j)
            is_.append(i)
            for dj, di in NACHBARN_8:
                a, b = j + dj, i + di
                if 0 <= a < maske.shape[0] and 0 <= b < maske.shape[1] and maske[a, b] and not gesehen[a, b]:
                    gesehen[a, b] = True
                    q.append((a, b))
        aus.append((np.array(js), np.array(is_)))
    return aus


def haus_karte_lesen(k):
    """Höhenkarte des Unreal-Hauses (studio/web/raum/hoehenkarten/*.npy + .json, Zeile = y, Spalte = x, Ursprung = Momos
    Start) für Stufe 6.8 aufbereiten. Schlüssel gelaende.haus_karte: {datei, stufe_max (0,04), sperre (1,0), oben (1,0)}.
    - Boden am Start wird 0 (die Karte misst ihn mit ~0,01).
    - Laufbereich = von Momos Start aus erreichbar über Kanten bis stufe_max und nie tiefer als −stufe_max: Momo bleibt im
      Haus. Jede Zelle daneben, die tiefer als stufe_max abfällt (Türen und Fenster nach draußen, Außentreppe, Graben),
      wird zur Sperre mit Höhe sperre, sonst fiele er 48 cm tief auf Terrasse und Garten. Ebenso Kanten über stufe bis
      niedrig_bis (0,10 m) nach oben, an denen er mit dem Fuß hängen bliebe.
    - Höhen über oben werden gekappt (Wände reichen für die Stoßquader mit 1 m).
    Für Gelände draußen (Park, Stufe 6.9) zusätzlich:
    - tief_max (m): wie tief der Laufbereich unter dem Start liegen darf (Haus: stufe_max, Steg am Hang: mehr).
    - neigung_max (Grad) mit neigung_fenster (Zellen): nur Zellen, deren mittlerer Höhenunterschied zum Nachbarn im Fenster
      höchstens dieser Neigung entspricht. So trennt sich ein Steg aus ebenen Abschnitten mit einzelnen Stufen (im Fenster
      fast überall 0) vom Hang daneben, dessen Zellen jede für sich unter stufe_max liegen.
    - nachwachsen (Zellen): Laufbereich danach um Zellen gleicher Höhe (± 5 mm) erweitern, die das Neigungsfenster am Rand
      des Stegs abgeschnitten hat.
    - eben_entlang ("x"/"y") mit eben_zellen, eben_toleranz: nur Zellen, die entlang dieser Achse eben sind (Steg mit
      Stufenkanten quer zur Laufrichtung, Hang fällt quer dazu ab).
    - loecher_fuellen (Durchgänge): Zellen mit mindestens 3 von 4 Nachbarn im Laufbereich auffüllen (Fugen im Steg).
    - alles_sperren: jede Zelle neben dem Laufbereich wird Sperre (der Steg ist der einzige Weg).
    → dict mit z (bereinigt), x0, y0, raster, lauf (Maske), gesperrt (Maske), boden (abgezogener Wert)."""
    from collections import deque
    import json
    pfad = k["datei"] if os.path.isabs(k["datei"]) else os.path.join(ZWILLING, k["datei"])
    z = np.load(pfad).astype(np.float64)
    with open(os.path.splitext(pfad)[0] + ".json", encoding="utf-8") as f:
        meta = json.load(f)
    x0, x1, y0, y1 = meta["bereich"]
    r = float(meta["raster"])
    if z.shape != tuple(meta["form"]) or abs(x0 + (z.shape[1] - 1) * r - x1) > 1e-6 or abs(y0 + (z.shape[0] - 1) * r - y1) > 1e-6:
        raise ValueError(f"Höhenkarte {pfad}: Form {z.shape} passt nicht zu bereich/raster in der .json")
    stufe, sperre, oben = float(k.get("stufe_max", 0.04)), float(k.get("sperre", 1.0)), float(k.get("oben", 1.0))
    j0, i0 = round(-y0 / r), round(-x0 / r)
    boden = float(z[j0, i0])
    z = z - boden
    tief = float(k.get("tief_max", stufe))
    erlaubt = (z >= -tief) & (z <= float(k.get("hoch_max", 0.10)))
    if k.get("neigung_max") is not None:
        n = int(k.get("neigung_fenster", 9))
        dz = np.zeros(z.shape)
        for dj, di in ((0, 1), (1, 0)):
            dz += np.abs(_schieben(z, dj, di, np.nan) - z) / 2
        dz = np.nan_to_num(dz, nan=1.0)
        mittel = np.zeros(z.shape)
        for dj in range(-(n // 2), n // 2 + 1):
            for di in range(-(n // 2), n // 2 + 1):
                mittel += _schieben(dz, dj, di, 1.0)
        mittel /= n * n
        erlaubt &= mittel <= math.tan(math.radians(float(k["neigung_max"]))) * r
    if k.get("eben_entlang"):
        # Steg (6.9): Abschnitte eben, Stufenkanten quer zur Laufrichtung. Entlang der Kanten (Achse eben_entlang) ist der
        # Steg überall eben, auch auf der Stufe selbst; der Hang daneben fällt genau in dieser Richtung ab.
        n, tol = int(k.get("eben_zellen", 2)), float(k.get("eben_toleranz", 0.004))
        hoch, tief_ = z.copy(), z.copy()
        for d_ in range(-n, n + 1):
            v = _schieben(z, 0, d_, np.nan) if k["eben_entlang"] == "x" else _schieben(z, d_, 0, np.nan)
            hoch, tief_ = np.fmax(hoch, v), np.fmin(tief_, v)
        erlaubt &= (hoch - tief_) <= tol
    lauf = np.zeros(z.shape, bool)
    lauf[j0, i0] = True
    q = deque([(j0, i0)])
    while q:
        j, i = q.popleft()
        for dj, di in NACHBARN_4:
            a, b = j + dj, i + di
            if 0 <= a < z.shape[0] and 0 <= b < z.shape[1] and not lauf[a, b] and erlaubt[a, b] and abs(z[a, b] - z[j, i]) <= stufe:
                lauf[a, b] = True
                q.append((a, b))
    for _ in range(int(k.get("nachwachsen", 0))):
        neu = np.zeros(z.shape, bool)
        for dj, di in NACHBARN_4:
            z_lauf = _schieben(np.where(lauf, z, np.nan), dj, di, np.nan)
            neu |= ~lauf & (np.abs(z - z_lauf) <= 0.005)
        lauf |= neu
    gefuellt = 0
    for _ in range(int(k.get("loecher_fuellen", 0))):
        # Einzelne Löcher und Spitzen im Steg (Fugen, Lücken der Messung): Zelle mit mindestens 3 von 4 Nachbarn im
        # Laufbereich bekommt deren mittlere Höhe, statt als 1-m-Pfeiler mitten auf dem Steg gesperrt zu werden
        summe, anzahl = np.zeros(z.shape), np.zeros(z.shape)
        for dj, di in NACHBARN_4:
            ln = _schieben(lauf, dj, di, False)
            summe += np.where(ln, _schieben(z, dj, di, 0.0), 0.0)
            anzahl += ln
        loch = ~lauf & (anzahl >= 3)
        if not loch.any():
            break
        z[loch] = summe[loch] / anzahl[loch]
        lauf |= loch
        gefuellt += int(loch.sum())
    gesperrt = np.zeros(z.shape, bool)
    niedrig = np.zeros(z.shape, bool)
    for dj, di in NACHBARN_8:
        z_lauf = _schieben(np.where(lauf, z, np.inf), dj, di, np.inf)   # Höhe des Laufbereich-Nachbarn
        gesperrt |= ~lauf & np.isfinite(z_lauf) & (z < z_lauf - stufe)
        # Kante über stufe, aber unter Rumpfhöhe (Sockel, Schwelle 5 cm, Stuhlfuß): der blinde Momo bliebe mit dem Fuß
        # hängen und stürzte, statt mit den Stoßquadern anzustoßen. Darum ebenfalls Sperre (abschaltbar: niedrig_sperren).
        niedrig |= ~lauf & np.isfinite(z_lauf) & (z - z_lauf > stufe) & (z - z_lauf <= float(k.get("niedrig_bis", 0.10)))
    if k.get("niedrig_sperren", True):
        gesperrt |= niedrig
    if k.get("alles_sperren"):
        for dj, di in NACHBARN_8:
            gesperrt |= ~lauf & _schieben(lauf, dj, di, False)
    z[gesperrt] = sperre
    np.minimum(z, oben, out=z)
    return {"z": z, "x0": x0, "y0": y0, "raster": r, "lauf": lauf, "gesperrt": gesperrt, "niedrig": niedrig, "boden": boden, "pfad": pfad,
            "opt": dict(k), "start_xy": float(k.get("start_xy", 0.25)), "gefuellt": gefuellt}


def _eben(karte, radius=0.25, toleranz=0.005):
    """Zellen, um die im Umkreis radius (Quadrat) alles auf einer Höhe liegt (± toleranz): beide Füße auf einem Abschnitt,
    nicht auf einer Stufe. Für Startplätze und Prüffälle auf Gelände ohne gemeinsamen Boden (Steg von −0,12 bis +0,28)."""
    z, n = karte["z"], int(round(radius / karte["raster"]))
    hoch, tief = z.copy(), z.copy()
    for dj in range(-n, n + 1):
        for di in range(-n, n + 1):
            v = _schieben(z, dj, di, np.nan)
            hoch, tief = np.fmax(hoch, v), np.fmin(tief, v)
    return (hoch - tief) <= toleranz


def _boden(karte):
    """Zellen, auf denen ein Start oder Prüffall beginnen darf: Haus = Boden auf Höhe 0, sonst ebene Stelle (_eben)."""
    if "boden_maske" not in karte:
        o = karte.get("opt", {})
        karte["boden_maske"] = _eben(karte, float(o.get("eben_radius", 0.25))) if o.get("start_eben") else np.abs(karte["z"]) <= 0.015
    return karte["boden_maske"]


def haus_karte_abschnitte(karte, toleranz=0.005, min_m2=0.05):
    """Ebene Abschnitte des Laufbereichs (Nachbarn höchstens toleranz auseinander) als Quader: Mitte und halbe Größe des
    umschließenden Rechtecks (Zellmitten ± halbe Zelle), Höhe = Median. → Liste dict(mitte, halb, z, zellen)."""
    from collections import deque
    z, lauf, r = karte["z"], karte["lauf"], karte["raster"]
    gesehen = np.zeros(z.shape, bool)
    aus = []
    for j0, i0 in zip(*np.nonzero(lauf)):
        if gesehen[j0, i0]:
            continue
        gesehen[j0, i0] = True
        q, js, is_ = deque([(j0, i0)]), [], []
        while q:
            j, i = q.popleft()
            js.append(j)
            is_.append(i)
            for dj, di in NACHBARN_4:
                a, b = j + dj, i + di
                if 0 <= a < z.shape[0] and 0 <= b < z.shape[1] and lauf[a, b] and not gesehen[a, b] and abs(z[a, b] - z[j, i]) <= toleranz:
                    gesehen[a, b] = True
                    q.append((a, b))
        js, is_ = np.array(js), np.array(is_)
        if len(js) * r * r < min_m2:
            continue
        x_lo, x_hi = karte["x0"] + is_.min() * r - r / 2, karte["x0"] + is_.max() * r + r / 2
        y_lo, y_hi = karte["y0"] + js.min() * r - r / 2, karte["y0"] + js.max() * r + r / 2
        aus.append({"mitte": [(x_lo + x_hi) / 2, (y_lo + y_hi) / 2], "halb": [(x_hi - x_lo) / 2, (y_hi - y_lo) / 2],
                    "z": float(np.median(z[js, is_])), "zellen": int(len(js))})
    return sorted(aus, key=lambda a_: a_["mitte"][1])


def haus_karte_bericht(karte, schwelle=0.015, stufe=0.04, hindernis_bis=0.10):
    """Kanten im Laufbereich zum Abgleich mit dem Bestandenen (Schwellen 1,5 cm, Absätze 4 cm): Flächen mit Lage (m) und
    Höhe. kanten = Stufen zwischen zwei Laufzellen über schwelle; niedrig = Hindernis knapp über stufe (bis hindernis_bis),
    an dem der blinde Momo mit dem Fuß hängen bleiben kann statt mit Rumpf oder Kopf anzustoßen."""
    z, lauf, r = karte["z"], karte["lauf"], karte["raster"]
    kante = np.zeros(z.shape)
    niedrig = np.zeros(z.shape, bool)
    for dj, di in NACHBARN_4:
        zn, ln = _schieben(z, dj, di, np.nan), _schieben(lauf, dj, di, False)
        d = np.abs(zn - z)
        kante = np.maximum(kante, np.where(lauf & ln, np.nan_to_num(d), 0))
        niedrig |= lauf & ~ln & (zn - z > stufe) & (zn - z <= hindernis_bis)
    def liste(maske, wert):
        aus = []
        for js, is_ in _flaechen(maske):
            aus.append({"x": [round(float(karte["x0"] + is_.min() * r), 2), round(float(karte["x0"] + is_.max() * r), 2)],
                        "y": [round(float(karte["y0"] + js.min() * r), 2), round(float(karte["y0"] + js.max() * r), 2)],
                        "zellen": int(len(js)), "hoehe_max": round(float(wert[js, is_].max()), 3)})
        return sorted(aus, key=lambda e: -e["hoehe_max"])
    hoch_daneben = np.zeros(z.shape)
    for dj, di in NACHBARN_4:
        hoch_daneben = np.maximum(hoch_daneben, np.nan_to_num(_schieben(z, dj, di, np.nan) - z))
    return {"laufflaeche_m2": round(float(lauf.sum()) * r * r, 1), "gesperrt_zellen": int(karte["gesperrt"].sum()),
            "kanten": liste(lauf & (kante > schwelle), kante), "niedrig": liste(niedrig, hoch_daneben),
            "unter_boden": int((lauf & (z < -schwelle)).sum()), "lauf_hoehe_max": round(float(z[lauf].max()), 3),
            "boden_nicht_erreicht": [e for e in liste(~lauf & (np.abs(z) <= schwelle), np.abs(z)) if e["zellen"] * r * r >= 0.5]}


def haus_karte_abstand(karte):
    """Abstand (m) jeder Zelle zur nächsten Zelle außerhalb des Laufbereichs (8er-Schritte, Diagonale √2), gemerkt."""
    if "abstand" in karte:
        return karte["abstand"]
    from collections import deque
    lauf = karte["lauf"]
    d = np.full(lauf.shape, np.inf)
    q = deque()
    for j, i in zip(*np.nonzero(~lauf)):
        d[j, i] = 0.0
        q.append((j, i))
    while q:
        j, i = q.popleft()
        for dj, di in NACHBARN_8:
            a, b = j + dj, i + di
            w = d[j, i] + (1.4142 if dj and di else 1.0)
            if 0 <= a < lauf.shape[0] and 0 <= b < lauf.shape[1] and w < d[a, b]:
                d[a, b] = w
                q.append((a, b))
    karte["abstand"] = d * karte["raster"]
    return karte["abstand"]


def _zelle(karte, x, y):
    j, i = round((y - karte["y0"]) / karte["raster"]), round((x - karte["x0"]) / karte["raster"])
    return (j, i) if 0 <= j < karte["z"].shape[0] and 0 <= i < karte["z"].shape[1] else None


def _frei(karte, a, b, min_abstand):
    """Gerade a→b liegt ganz im Laufbereich, überall mindestens min_abstand von allem anderen."""
    d = haus_karte_abstand(karte)
    n = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 0.025))
    for t in np.linspace(0, 1, n):
        c = _zelle(karte, a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        if c is None or not karte["lauf"][c] or d[c] < min_abstand:
            return False
    return True


def haus_karte_faelle(karte, bericht=None, starts=None):
    """Prüffälle für die Studio-Abnahme „haus“ aus der Karte selbst, damit sie jeder neuen Karte folgen:
    - durch: über die höchsten Teppichkanten gehen; geradeaus von Startplatz zu Startplatz (freie Linie, ≥ 1,5 m).
      Seitlich frei 0,35 bzw. 0,40 m: die blinde Policy driftet ohne Lenken auf 1–2,5 m bis gut 30 cm zur Seite.
    - anhalten: auf eine Sperre nach draußen, die Treppe und eine Wand zulaufen, loslassen, stehen bleiben.
    → Liste dict(art, name, start [x, y, gier_grad], laenge m)."""
    bericht = bericht or haus_karte_bericht(karte)
    starts = starts if starts is not None else haus_karte_startplaetze(karte)[0]
    z, lauf, r = karte["z"], karte["lauf"], karte["raster"]
    d = haus_karte_abstand(karte)
    richtungen = [(math.cos(w), math.sin(w), math.degrees(w)) for w in np.arange(8) * math.pi / 4]
    rng = np.random.default_rng(0)
    faelle = []
    for e in [k for k in bericht["kanten"] if k["hoehe_max"] > 0.015][:10]:
        if sum(f["name"].startswith("über die ") for f in faelle) >= 2:
            break
        xs = np.arange(e["x"][0], e["x"][1] + 1e-6, r)
        ys = np.arange(e["y"][0], e["y"][1] + 1e-6, r)
        mitte = [(x, y) for x in xs for y in ys]
        rng.shuffle(mitte)
        for (cx, cy), (ux, uy, g) in ((c, u) for c in mitte[:250] for u in richtungen):
            a, b = (cx - 0.8 * ux, cy - 0.8 * uy), (cx + 0.6 * ux, cy + 0.6 * uy)
            def hoehe(v, s):                                    # v m entlang der Richtung, s m quer dazu
                c = _zelle(karte, cx + v * ux - s * uy, cy + v * uy + s * ux)
                return z[c] if c else np.nan
            # quer über die Kante: davor für beide Füße eine Höhe, danach für beide Füße mindestens 1,5 cm höher (nicht längs
            # der Kante); Haus: Boden → Teppich, Steg: Abschnitt → nächster Abschnitt
            h0 = hoehe(-0.3, 0.0)
            quer = all(abs(hoehe(-0.3, s_) - h0) <= 0.005 and hoehe(0.3, s_) - h0 >= 0.015 for s_ in (-0.1, 0.0, 0.1))
            ca = _zelle(karte, *a)
            if quer and ca and _boden(karte)[ca] and _frei(karte, a, b, min(0.35, karte.get("frei_quer", 0.35))):
                faelle.append({"art": "durch", "name": f"über die {karte.get('opt', {}).get('kante_name', 'Teppichkante')} ({e['hoehe_max'] * 100:.1f} cm) gehen",
                               "start": [round(float(a[0]), 2), round(float(a[1]), 2), round(g)], "laenge": 1.2})
                break
    paare = sorted(((math.hypot(b[0] - a[0], b[1] - a[1]), a, b) for n, a in enumerate(starts) for b in starts[n + 1:]), reverse=True)
    for laenge, a, b in paare:
        if sum(f["name"].startswith("von Startplatz") for f in faelle) >= 2:
            break
        if 1.5 <= laenge <= 4.0 and _frei(karte, a[:2], b[:2], 0.40):   # länger driftet die blinde Policy ohne Lenken weg
            g = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            faelle.append({"art": "durch", "name": f"von Startplatz ({a[0]:.1f}|{a[1]:.1f}) geradeaus zu ({b[0]:.1f}|{b[1]:.1f})",
                           "start": [a[0], a[1], round(g)], "laenge": round(laenge - 0.35, 2)})
    ziele = {"Sperre nach draußen": karte["gesperrt"],
             "Treppe": ~lauf & ~karte["gesperrt"] & (z > 0.10) & (z < 0.30),
             "Wand": ~lauf & ~karte["gesperrt"] & (z >= 0.9)}
    for wort, maske in ziele.items():
        rand = maske & np.logical_or.reduce([_schieben(lauf, dj, di, False) for dj, di in NACHBARN_4])
        js, is_ = np.nonzero(rand)
        reihen = rng.permutation(len(js))[:300]
        for k in reihen:
            cx, cy = karte["x0"] + is_[k] * r, karte["y0"] + js[k] * r
            gefunden = None
            for ux, uy, g in richtungen:
                a = (cx - 1.0 * ux, cy - 1.0 * uy)
                ca = _zelle(karte, *a)
                if ca and _boden(karte)[ca] and d[ca] >= 0.30 and _frei(karte, a, (cx - 0.3 * ux, cy - 0.3 * uy), 0.12):
                    gefunden = [round(float(a[0]), 2), round(float(a[1]), 2), round(g)]
                    break
            if gefunden:
                faelle.append({"art": "anhalten", "name": f"auf die {wort} zulaufen, anhalten" if wort != "Sperre nach draußen"
                               else "auf die Sperre nach draußen zulaufen, anhalten (bleibt drin)", "start": gefunden, "laenge": 1.0})
                break
    return faelle


def haus_karte_startplaetze(karte, abstand=0.40, streuung=None, n=8, trennung=1.5):
    """Startplätze auf freiem Boden: Abstand zu allem außerhalb des Laufbereichs (Möbel, Wände, Sperren) mindestens
    abstand + streuung (Momo startet je ±streuung um den Punkt), sonst wenigstens abstand; Momos Start zuerst, dann
    immer der Punkt mit dem größten Abstand zu den schon gewählten (mindestens trennung)."""
    lauf, r = karte["lauf"], karte["raster"]
    d = haus_karte_abstand(karte)
    streuung = float(karte.get("start_xy", 0.25)) if streuung is None else streuung
    for grenze in (abstand + streuung, abstand):
        frei = lauf & _boden(karte) & (d >= grenze)
        if frei.any():
            break
    js, is_ = np.nonzero(frei)
    xs, ys = karte["x0"] + is_ * r, karte["y0"] + js * r
    j0, i0 = round(-karte["y0"] / r), round(-karte["x0"] / r)
    gewaehlt = [(0.0, 0.0)] if frei[j0, i0] else []
    while len(gewaehlt) < n and len(xs):
        if gewaehlt:
            m = np.min([np.hypot(xs - gx, ys - gy) for gx, gy in gewaehlt], axis=0)
            k = int(np.argmax(m))
            if m[k] < trennung:
                break
        else:
            k = int(np.argmax(d[js, is_]))
        gewaehlt.append((round(float(xs[k]), 2), round(float(ys[k]), 2)))
    return [[x, y, round(float(d[round((y - karte["y0"]) / r), round((x - karte["x0"]) / r)]), 2)] for x, y in gewaehlt], grenze


STOSS_KOERPER = ("trunk_assembly", "head_assembly")            # wie studio/welt.py RUMPF_KOERPER


def stoss_quader(m, koerper):
    """Hüllquader der sichtbaren Teile eines Körpers (2.–98. Perzentil), gleiche Rechnung wie studio/welt.py _rumpf_quader."""
    b = m.body(koerper).id
    punkte = []
    for g in range(m.ngeom):
        if m.geom_bodyid[g] != b or m.geom_group[g] not in (1, 2) or m.geom_dataid[g] < 0:
            continue
        i = m.geom_dataid[g]
        v = m.mesh_vert[m.mesh_vertadr[i]:m.mesh_vertadr[i] + m.mesh_vertnum[i]]
        R = np.zeros(9)
        mujoco.mju_quat2Mat(R, m.geom_quat[g])
        punkte.append(v @ R.reshape(3, 3).T + m.geom_pos[g])
    if not punkte:
        return None
    e = np.vstack(punkte)
    lo, hi = np.percentile(e, 2, axis=0), np.percentile(e, 98, axis=0)
    return (lo + hi) / 2, np.maximum((hi - lo) / 2, 0.005)


def hoehen(gelaende, saat=7, raster=RASTER):
    """Höhenfeld (m) als Feld [raster, raster]; Zeile 0 = y unten (−5 m), Spalte 0 = x links (−5 m)."""
    rng = np.random.default_rng(saat)
    a = (np.arange(raster) + 0.5) / raster * SEITE - SEITE / 2
    x, y = np.meshgrid(a, a)
    z = np.zeros((raster, raster))
    for name, (sx, sy) in VIERTEL.items():
        p = gelaende.get(name) or {}
        if gelaende.get("quader") and p.get("art") in QUADER_ARTEN:
            continue                                            # kommt als Quader (quader())
        teil = _art(p, x, y, rng)
        # weich zu den Nachbarvierteln und zur Mitte überblenden (keine Wand an den Nähten)
        w = np.clip(sx * x / RAND, 0, 1) * np.clip(sy * y / RAND, 0, 1)
        z += teil * w
    r = np.hypot(x, y)
    return z * np.clip((r - MITTE_R) / RAND, 0, 1)


# ---------------------------------------------------------------------------------------------------------------------
# Geländegitter „Laufen überall“.
# Ein Gitter aus Feldern, jedes Feld eine Bodenart mit eigener Schwierigkeit. Jede Umgebung startet in der ebenen Mitte
# eines Feldes (joystick start_punkte), so trifft sie ihr Gelände sicher an und läuft auch in die Nachbarfelder.
# Das Höhenfeld liegt GITTER_TIEF unter der Ebene: wo es flach ist, steht Momo auf der Ebene (Bodenreibung, auch glatt),
# Rampen und unebene Flächen ragen heraus und haben ihre eigene, schaffbare Reibung (randomize.py gitter_reibung).
# Treppen, Schwellen und Stangen liegen ebenfalls im Höhenfeld: als eigene Quader und Kapseln stürzte das Training
# auf trainingsrechner reproduzierbar in libcuda ab und lief mit 1.600 statt 3.500 Schritten/s (2048 Umgebungen). Im 5-cm-Raster wird
# jedes Teil mindestens eine Rasterzelle breit, Stangen werden flache Wülste mit ihrer Höhe.
GITTER_TIEF = 0.02          # m: Höhenfeld unter der Ebene
GITTER_FELD = 2.5           # m Kantenlänge eines Feldes
GITTER_MITTE = 0.35         # m: ebene Startfläche je Feld (halbe Kante, Abstand max(|dx|, |dy|))
# Vorgabe: 5 × 5 Felder, Zeile 0 = Süden (y klein), Spalte 0 = Westen. Die Mitte ist eben (Prüfung startet bei 0, 0),
# die vier Nachbarn der Mitte sind die Prüfböden (Rampe 8°, Treppe 3 cm, Rampe 12°, Schwellen 3 cm).
GITTER_VORGABE = [
    ["rampe:4", "uneben:0.005", "treppe:0.02", "rampe:13", "stangen:0.025"],
    ["rampe:10", "eben", "rampe:12", "uneben:0.01", "rampe:6"],
    ["treppe:0.04", "schwellen:0.03", "eben", "treppe:0.03", "rampe:15"],
    ["rampe:7", "uneben:0.015", "rampe:8", "schwellen:0.02", "rampe:11"],
    ["stangen:0.04", "rampe:9", "schwellen:0.04", "rampe:5", "eben"],
]


# Curriculum: je Bodenart zehn Schwierigkeitsstufen, Spalten der Zeile; Spalte 5 eben (Mitte = Prüfstart). Jede Umgebung
# startet in einem Feld ihrer Stufe (joystick kurrikulum) und steigt ohne Sturz auf, nach Stürzen ab.
# Bei fünf Stufen blieb die mittlere Stufe 200 Mio. Schritte lang bei 0,3, schon Stufe 2 (Rampe 10°) warf ihn
# nach 10–15 cm um. Deshalb Stufe 0–4 = alte Stufe 0 bis 2 in vier Schritten, 5–9 = alte 2 bis 4 in fünf; die alten Werte
# der Prüfung (alte Stufe 2 und 4) sind jetzt Stufe 4 und 9.
_KURR_ALT = {
    "rampe": [4, 7, 10, 13, 15],                       # Grad
    "treppe": [0.015, 0.02, 0.03, 0.04, 0.05],         # m je Stufe
    "schwellen": [0.01, 0.02, 0.03, 0.04, 0.05],       # m höchste Schwelle
    "stangen": [0.01, 0.02, 0.03, 0.04, 0.05],         # m Durchmesser
    "uneben": [0.005, 0.01, 0.015, 0.02, 0.03],        # m Rauhigkeit
    "keil": [4, 6, 8, 10, 12],                         # Grad, oben harte Kante (Keilrampe 6.2)
    "balken": [0.02, 0.03, 0.04, 0.05, 0.06],          # m Höhe, schmaler mit der Höhe (Pfad und Balken, 17)
}
KURR_ARTEN = {art: [round(float(v), 5) for v in list(np.linspace(a[0], a[2], 5)) + list(np.linspace(a[2], a[4], 6))[1:]]
              for art, a in _KURR_ALT.items()}
KURR_SPALTEN = [9, 7, 5, 3, 1, None, 0, 2, 4, 6, 8]    # Stufe je Spalte, None = eben


def kurrikulum_felder(g):
    """Felder und Stufen des Curriculum-Gitters → (felder [[text]], stufen [[int]]). yaml gelaende.gitter.kurrikulum {arten: [...]}."""
    k = g.get("kurrikulum") or {}
    arten = k.get("arten") or list(KURR_ARTEN)
    felder, stufen = [], []
    for art in arten:
        zeile, st = [], []
        for s in KURR_SPALTEN:
            zeile.append("eben" if s is None else f"{art}:{KURR_ARTEN[art][s]}")
            st.append(0 if s is None else s)
        felder.append(zeile)
        stufen.append(st)
    return felder, stufen


def _feld_art(text):
    art, _, wert = str(text).partition(":")
    return art.strip(), float(wert) if wert else 0.0


def gitter_felder(gelaende):
    """Felder des Gitters → Liste dict(art, wert, mitte=(x, y), zeile, spalte). yaml gelaende.gitter: {felder: [[…]], feld: m}."""
    g = gelaende.get("gitter") or {}
    stufen = None
    if g.get("kurrikulum") is not None and not g.get("felder"):
        felder, stufen = kurrikulum_felder(g)
    else:
        felder = g.get("felder") or GITTER_VORGABE
    feld = float(g.get("feld", GITTER_FELD))
    n_z, n_s = len(felder), len(felder[0])
    aus = []
    for i, zeile in enumerate(felder):
        if len(zeile) != n_s:
            raise ValueError("gelaende.gitter.felder: alle Zeilen brauchen gleich viele Felder")
        for j, text in enumerate(zeile):
            art, wert = _feld_art(text)
            if art not in ("eben", "uneben", "rampe", "treppe", "schwellen", "stangen", "keil", "balken"):
                raise ValueError(f"gelaende.gitter: unbekannte Bodenart {art!r}")
            aus.append(dict(art=art, wert=wert, zeile=i, spalte=j, stufe=stufen[i][j] if stufen else None,
                            mitte=((j - (n_s - 1) / 2) * feld, (i - (n_z - 1) / 2) * feld)))
    return aus, feld, n_z, n_s


def gitter_startpunkte(gelaende):
    """Startplätze (Feldmitten) für joystick start_punkte. yaml gelaende.gitter.gewicht {art: Anzahl Einträge je Feld}."""
    felder, _, _, _ = gitter_felder(gelaende)
    gewicht = (gelaende.get("gitter") or {}).get("gewicht") or {}
    punkte = []
    for f in felder:
        punkte += [[float(f["mitte"][0]), float(f["mitte"][1])]] * int(gewicht.get(f["art"], 1))
    welten = gitter_welten(gelaende)
    if not welten:
        return punkte
    if (gelaende.get("gitter") or {}).get("kurrikulum") is not None:
        return gitter_start_tabelle(gelaende)[0]
    # mit Welten: alle Punkte mit Höhe [x, y, z] (Park liegt angehoben); Gitter so oft wiederholt, dass es etwa die Hälfte ist
    welt_punkte = [[x, y, z] for w in welten for x, y, z in w["starts"]]
    mal = max(1, round(len(welt_punkte) / max(len(punkte), 1)))
    return [[x, y, 0.0] for x, y in punkte] * mal + welt_punkte


def gelaende_pruefplaetze(gelaende, stufen=(2, 4), modell_ordner=None):
    """Startplätze für die Geländefälle der Prüfung (kette.pruefen gelaende_faelle) → [(name, (x, y, z))]: Mitte jedes Felds
    einer Curriculum-Bodenart auf den genannten Stufen, dazu der erste Platz jeder Welt und jedes Prüfgeländes."""
    felder, _, _, _ = gitter_felder(gelaende)
    aus = [(f"{f['art']} Stufe {f['stufe']}", (float(f["mitte"][0]), float(f["mitte"][1]), 0.0))
           for f in felder if f["art"] in KURR_ARTEN and f.get("stufe") in tuple(stufen)]
    for w in gitter_welten(gelaende, modell_ordner):
        if w["starts"]:
            aus.append((w["raum"].replace("pruef", "Prüfgelände Stufe "), tuple(w["starts"][0])))
    return aus


def gitter_start_tabelle(gelaende):
    """Startplätze mit Stufe fürs Curriculum → (punkte [[x, y, z]], stufen [int]): Gitterfelder mit ihrer Stufe (eben = 0),
    Weltplätze mit −1 (joystick wählt sie mit kurrikulum.welt_p, unabhängig von der Stufe)."""
    felder, _, _, _ = gitter_felder(gelaende)
    punkte = [[float(f["mitte"][0]), float(f["mitte"][1]), 0.0] for f in felder]
    stufen = [int(f["stufe"] or 0) for f in felder]
    for w in gitter_welten(gelaende):
        punkte += [[x, y, z] for x, y, z in w["starts"]]
        stufen += [-1] * len(w["starts"])
    return punkte, stufen


def _huegel(r, grad, feld):
    """Rampenring um die Startfläche: hoch, oben eben, wieder runter (Abstand r = max(|dx|, |dy|) von der Feldmitte)."""
    halb = feld / 2
    lauf = (halb - GITTER_MITTE - 0.10) / 2                     # gleich lange Auf- und Abfahrt, 10 cm eben oben
    s = math.tan(math.radians(grad))
    a, b, c = GITTER_MITTE, GITTER_MITTE + lauf, GITTER_MITTE + lauf + 0.10
    return np.where(r < a, 0.0, np.where(r < b, (r - a) * s, np.where(r < c, lauf * s, np.maximum(halb - r, 0.0) * s)))


def gitter_hoehen(gelaende, raster_m=0.05, saat=11):
    """Höhenfeld des Gitters über der Ebene (m), Feld [Zeilen (y), Spalten (x)], Zeile 0 = Süden. Dazu die Seitenlängen.
    Rampen: Höhe über der Ebene; uneben: 2 cm Sockel + Rauschen bis „wert“, an der Feldkante auf 0 (kurze Kante ≤ wert)."""
    felder, feld, n_z, n_s = gitter_felder(gelaende)
    nx, ny = int(round(n_s * feld / raster_m)) + 1, int(round(n_z * feld / raster_m)) + 1
    x = np.linspace(-n_s * feld / 2, n_s * feld / 2, nx)
    y = np.linspace(-n_z * feld / 2, n_z * feld / 2, ny)
    X, Y = np.meshgrid(x, y)
    z = np.zeros_like(X)
    rng = np.random.default_rng(saat)
    for f in felder:
        dx, dy = X - f["mitte"][0], Y - f["mitte"][1]
        r = np.maximum(np.abs(dx), np.abs(dy))
        drin = r < feld / 2
        if f["art"] == "rampe":
            z = np.where(drin, _huegel(r, f["wert"], feld), z)
        elif f["art"] == "keil":                                # Keil: gerade hoch, oben harte Kante (bis 5 cm), dahinter eben
            s = math.tan(math.radians(f["wert"]))
            lauf = min(0.05 / s, feld / 2 - GITTER_MITTE - 0.2)
            z = np.where(drin & (r >= GITTER_MITTE) & (r < GITTER_MITTE + lauf), (r - GITTER_MITTE) * s, z)
        elif f["art"] == "balken":                              # Kreuz aus erhöhten Pfaden ab der Startfläche, schmaler je Stufe
            breit = float(np.clip(0.30 - 3.0 * (f["wert"] - 0.02), 0.18, 0.30))   # 2 cm hoch: 30 cm breit … 6 cm: 18 cm
            pfad = (np.minimum(np.abs(dx), np.abs(dy)) <= breit / 2) & (r >= GITTER_MITTE) & (r < feld / 2 - 0.05)
            z = np.where(drin & pfad, f["wert"], z)
        elif f["art"] == "uneben":
            n = _glatt(rng.random(X.shape), 2)
            n = (n - n.min()) / (n.max() - n.min()) * f["wert"]
            auf = (r >= GITTER_MITTE) & (r < feld / 2 - 0.05)
            z = np.where(drin & auf, n, z)
    halb_zelle = raster_m / 2                                   # schmale Teile treffen sonst keinen Rasterpunkt
    for mx, my, hx, hy, hz in gitter_quader(gelaende):
        im = (np.abs(X - mx) <= max(hx, halb_zelle)) & (np.abs(Y - my) <= max(hy, halb_zelle))
        z = np.where(im, np.maximum(z, hz), z)
    for _name, _typ, (r, halb_lang, _), pos, quat in gitter_stangen(gelaende):
        qw, qx, qy, qz = quat                                    # Achse der Kapsel = gedrehte lokale z-Achse (liegt waagrecht)
        ux, uy = 2 * (qx * qz + qw * qy), 2 * (qy * qz - qw * qx)
        n = math.hypot(ux, uy) or 1.0
        ux, uy = ux / n, uy / n
        px, py = X - pos[0], Y - pos[1]
        t_ = np.clip(px * ux + py * uy, -halb_lang, halb_lang)
        d = np.hypot(px - t_ * ux, py - t_ * uy)
        breit = max(r, halb_zelle * 1.5)
        z = np.maximum(z, np.where(d < breit, 2 * r * np.sqrt(np.clip(1 - (d / breit) ** 2, 0, 1)), 0.0))
    return z, (n_s * feld, n_z * feld)


def gitter_quader(gelaende, saat=12):
    """Treppen und Schwellen als Quader → Liste (mitte_x, mitte_y, halb_x, halb_y, hoehe) wie quader()."""
    felder, feld, _, _ = gitter_felder(gelaende)
    halb, aus = feld / 2, []
    rng = np.random.default_rng(saat)

    def ring(cx, cy, innen, aussen, h):                         # quadratischer Ring aus vier Quadern
        d = (aussen - innen) / 2
        m = (aussen + innen) / 2
        aus.extend([(cx, cy + m, aussen, d, h), (cx, cy - m, aussen, d, h),
                    (cx + m, cy, d, innen, h), (cx - m, cy, d, innen, h)])

    for f in felder:
        cx, cy = f["mitte"]
        if f["art"] == "treppe":                                # Podest in zwei Stufen: hoch, oben, runter
            h = f["wert"]
            ring(cx, cy, GITTER_MITTE, halb - 0.10, h)
            ring(cx, cy, GITTER_MITTE + 0.25, halb - 0.35, 2 * h)
        elif f["art"] == "schwellen":                           # Türschwellen und Kabel quer im Weg, zufällig gedreht
            for _ in range(6):
                hz = rng.uniform(0.008, max(f["wert"], 0.009))
                lang, quer = rng.uniform(0.3, 0.8), rng.uniform(0.02, 0.06)
                w = rng.uniform(GITTER_MITTE + 0.1, halb - 0.3)
                seite = rng.integers(4)
                px, py = [(w, 0), (-w, 0), (0, w), (0, -w)][seite]
                py += rng.uniform(-0.4, 0.4) if seite < 2 else 0
                px += rng.uniform(-0.4, 0.4) if seite >= 2 else 0
                hx, hy = (quer / 2, lang / 2) if seite < 2 else (lang / 2, quer / 2)
                aus.append((cx + px, cy + py, hx, hy, hz))
    return aus


def gitter_stangen(gelaende, saat=13):
    """Liegende runde Stangen (Studio: Stange Ø 3 cm) → Liste (name, typ, halbe Größe, pos, quat) wie dinge()."""
    felder, feld, _, _ = gitter_felder(gelaende)
    rng, aus = np.random.default_rng(saat), []
    liegend = [math.cos(math.pi / 4), 0, math.sin(math.pi / 4), 0]
    for f in felder:
        if f["art"] != "stangen":
            continue
        cx, cy = f["mitte"]
        for k in range(4):
            r = (f["wert"] if k == 0 else rng.uniform(0.01, max(f["wert"], 0.011))) / 2   # dickste = Wert der Stufe
            w = rng.uniform(0, math.pi)
            gier = [math.cos(w / 2), 0, 0, math.sin(w / 2)]
            a, b = gier, liegend
            q = [a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3], a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
                 a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1], a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0]]
            ab = 0.62 + 0.12 * k                                # Stangenende (halb 0,25 m) bleibt außerhalb der Startfläche
            ws = rng.uniform(0, 2 * math.pi)
            aus.append((f"keil_gitter_stange_{len(aus)}", "capsule", [r, 0.25, 0],
                        [cx + ab * math.cos(ws), cy + ab * math.sin(ws), r], q))
    return aus


# ---------------------------------------------------------------------------------------------------------------------
# Studio-Welten im Geländegitter. Jede Welt mit
# Höhenkarte (momo_zwilling/studio/web/raum/hoehenkarten, sonst ausgabe/hoehenkarten/app_<raum>) liegt als eigener Block
# östlich des Gitters im selben Höhenfeld, mit 1 m Wand als Rahmen. Höhen nach denselben Regeln wie die Studio-Physik
# (welt.raum_feld_hoehen): Innenräume 0…1 m, tiefer als 5 cm wird Wand, Teppich bis 8 cm wird 1 cm; der Park bleibt Gelände.
WELT_KARTEN = {"modernhaus": "hoehenkarte_modernhaus_eg", "park": "hoehenkarte_park"}
WELT_GELAENDE = ("park",)
WELT_ABSTAND = 1.0          # m Lücke zwischen den Blöcken (Ebene)
WELT_RAHMEN = 0.25          # m breite Wand um jede Welt
WELT_RAHMEN_H = 1.0         # m Höhe der Wand (über dem höchsten Boden der Welt bei Gelände)
_ZW = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


def welt_karte(raum):
    """Höhenkarte einer Studio-Welt → (z, x0, y0, raster) wie welt.raum_feld_hoehen, Boden an Momos Start = 0, oder None."""
    ordner = os.path.join(_ZW, "momo_zwilling", "studio", "web", "raum", "hoehenkarten")
    kandidaten = ([os.path.join(ordner, WELT_KARTEN[raum])] if raum in WELT_KARTEN else []) + \
        [os.path.join(ordner, f"app_{raum}"), os.path.join(_ZW, "ausgabe", "hoehenkarten", f"app_{raum}")]
    for basis in kandidaten:
        if os.path.exists(basis + ".npy") and os.path.exists(basis + ".json"):
            z = np.load(basis + ".npy").astype(np.float64)
            with open(basis + ".json", encoding="utf-8") as f:
                meta = json.load(f)
            break
    else:
        return None
    x0, _, y0, _ = meta["bereich"]
    r = float(meta["raster"])
    j0, i0 = round(-y0 / r), round(-x0 / r)
    z = z - float(z[j0, i0])
    if raum in WELT_GELAENDE:
        nb = np.stack([np.roll(z, s_, a_) for a_ in (0, 1) for s_ in (1, -1)])
        z = np.where(z < nb.min(axis=0) - 0.05, nb.min(axis=0), z)
    else:
        z = np.where(z < -0.05, 1.0, z)
        z = np.where((z > 0.005) & (z <= 0.08), 0.01, z)
        z = np.clip(z, 0.0, 1.0)
    return z, float(x0), float(y0), r


def _ist_gelaende(raum):
    """Gelände (Park, Prüfgelände alter Stufen): Höhen bleiben, wie sie sind; Innenräume bekommen Wand-/Teppich-Regeln."""
    return raum in WELT_GELAENDE or str(raum).startswith("pruef")


_PRUEF_CACHE = {}


def _modell_vorgabe():
    return os.environ.get("MOMO_MODELL") or os.path.join(_ZW, "ausgabe", "modell")


def pruefgelaende_karte(nr, modell_ordner=None, raster=0.05):
    """Boden einer alten Stufe in Prüfform: Szene wie in der Prüfung bauen und von oben im Raster abtasten
    (Strahlen nur gegen Gruppe 0, also ohne Roboter). → (z, x0, y0, raster, start [x, y]) mit start = pruefung.start."""
    import yaml                                                   # Lernplan direkt (gelaende.py läuft auch ohne Paket, tests/)
    modell_ordner = modell_ordner or _modell_vorgabe()
    plan = os.environ.get("MOMO_STUFEN") or os.path.join(_ZW, "daten", "training_stufen.yaml")
    st = next(s for s in yaml.safe_load(open(plan, encoding="utf-8"))["stufen"] if abs(float(s["nr"]) - float(nr)) < 1e-9)
    g = st["gelaende"]
    schluessel = (float(nr), json.dumps(g, sort_keys=True, default=str), os.path.realpath(modell_ordner), raster)
    if schluessel in _PRUEF_CACHE:
        return _PRUEF_CACHE[schluessel]
    tmp = tempfile.mkdtemp()
    try:
        for f in os.listdir(modell_ordner):
            if f.startswith(("momo.xml", "scene_flat_terrain", "rumpf_quader")) or f == "meshes":
                os.symlink(os.path.join(os.path.realpath(modell_ordner), f), os.path.join(tmp, f))
        m = mujoco.MjModel.from_xml_path(bauen(f"pruefraster_{nr}", g, tmp))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    halb = SEITE / 2
    n = int(round(2 * halb / raster)) + 1
    z = np.zeros((n, n))
    maske = np.zeros(6, np.uint8)
    maske[0] = 1
    geom = np.zeros(1, np.int32)
    richtung = np.array([0.0, 0.0, -1.0])
    for j in range(n):
        for i in range(n):
            dist = mujoco.mj_ray(m, d, np.array([-halb + i * raster, -halb + j * raster, 3.0]), richtung, maske, 1, -1, geom)
            z[j, i] = 3.0 - dist if dist >= 0 else 0.0
    start = [float(v) for v in ((st.get("pruefung") or {}).get("start") or [0.0, 0.0])[:2]]
    _PRUEF_CACHE[schluessel] = (z, -halb, -halb, raster, start)
    return _PRUEF_CACHE[schluessel]


def welt_startpunkte(raum, z, x0, y0, r, anzahl=20, abstand=1.0):
    """Startplätze einer Welt (Weltkoordinaten relativ zu Momos Start): eben auf ±20 cm (±1 cm), bis 35 cm nichts höher als
    5 mm über dem Platz (Füße plus Startstreuung, auch kein Teppichrand), bis 50 cm kein Hindernis über 5 cm, im Park nicht im
    Wasser (1,0). Weit verteilt (größter Abstand zuerst).
    → Liste (x, y, z)."""
    ny, nx = z.shape
    eben, fuesse, frei = int(round(0.2 / r)), int(round(0.35 / r)), int(round(0.5 / r))
    kand = []
    for j in range(frei, ny - frei, int(round(0.25 / r))):
        for i in range(frei, nx - frei, int(round(0.25 / r))):
            zc = z[j, i]
            if raum in WELT_GELAENDE and abs(zc - 1.0) < 0.02:
                continue
            if not _ist_gelaende(raum) and abs(zc) > 0.005:
                continue
            if np.abs(z[j - eben:j + eben + 1, i - eben:i + eben + 1] - zc).max() > 0.01:
                continue
            if (z[j - fuesse:j + fuesse + 1, i - fuesse:i + fuesse + 1] - zc).max() > 0.005:
                continue
            if (z[j - frei:j + frei + 1, i - frei:i + frei + 1] - zc).max() > 0.05:
                continue
            kand.append((x0 + i * r, y0 + j * r, float(zc)))
    if not kand:
        return []
    k = np.array(kand)
    gewaehlt = [int(np.argmin(np.hypot(k[:, 0], k[:, 1])))]           # erster Platz: nächster am Studio-Start
    d = np.hypot(k[:, 0] - k[gewaehlt[0], 0], k[:, 1] - k[gewaehlt[0], 1])
    while len(gewaehlt) < anzahl:
        i = int(np.argmax(d))
        if d[i] < abstand:
            break
        gewaehlt.append(i)
        d = np.minimum(d, np.hypot(k[:, 0] - k[i, 0], k[:, 1] - k[i, 1]))
    return [tuple(map(float, k[i])) for i in gewaehlt]


def gitter_welten(gelaende, modell_ordner=None):
    """Welten des Gitters (yaml gelaende.gitter.welten: [zimmer, halle, …]) mit Lage im Gesamtfeld → Liste dict(raum, z (über
    der Ebene, Gelände angehoben), ox, oy (Weltursprung im Gesamtfeld), x0, y0, raster, heben, starts [(x, y, z) im Gesamtfeld])."""
    g = gelaende.get("gitter") or {}
    namen = list(g.get("welten") or []) + [f"pruef{nr:g}" for nr in (g.get("pruefgelaende") or [])]
    if not namen:
        return []
    _, feld, _, n_s = gitter_felder(gelaende)
    rechts = n_s * feld / 2                                       # Ostkante des Gitters
    aus = []
    for raum in namen:
        pruef_start = None
        if raum.startswith("pruef"):
            z, x0, y0, r, pruef_start = pruefgelaende_karte(float(raum[5:]), modell_ordner)
        else:
            k = welt_karte(raum)
            if k is None:
                raise ValueError(f"gelaende.gitter.welten: keine Höhenkarte für {raum!r}")
            z, x0, y0, r = k
        heben = max(0.0, -float(z.min())) if _ist_gelaende(raum) else 0.0   # Gelände: tiefste Stelle auf die Ebene
        links = rechts + WELT_ABSTAND + WELT_RAHMEN
        ox = round((links - x0) / r) * r                              # Weltursprung im Gesamtfeld, auf dem Raster
        plaetze = welt_startpunkte(raum, z, x0, y0, r, int(g.get("starts_je_welt", 20)))
        if pruef_start is not None:                                   # Prüfgelände: zuerst der Startplatz der Prüfung
            j, i = int(round((pruef_start[1] - y0) / r)), int(round((pruef_start[0] - x0) / r))
            plaetze = [(pruef_start[0], pruef_start[1], float(z[j, i]))] + \
                [p for p in plaetze if math.hypot(p[0] - pruef_start[0], p[1] - pruef_start[1]) >= 1.0][:7]
        starts = [(ox + x, y, zz + heben) for x, y, zz in plaetze]
        aus.append(dict(raum=raum, z=z + heben, ox=ox, oy=0.0, x0=x0, y0=y0, raster=r, heben=heben, starts=starts))
        rechts = ox + x0 + (z.shape[1] - 1) * r + WELT_RAHMEN
    return aus


def gitter_gesamt(gelaende, raster_m=0.05, modell_ordner=None):
    """Gitter und Welten in einem Höhenfeld (m über der Ebene), Zeile 0 = Süden → (z, x_min, y_min, raster)."""
    zg, (lx, ly) = gitter_hoehen(gelaende, raster_m)
    welten = gitter_welten(gelaende, modell_ordner)
    if not welten:
        return zg, -lx / 2, -ly / 2, raster_m
    x_min, y_min = -lx / 2, -ly / 2
    x_max, y_max = lx / 2, ly / 2
    for w in welten:
        ny, nx = w["z"].shape
        x_max = max(x_max, w["ox"] + w["x0"] + (nx - 1) * w["raster"] + WELT_RAHMEN)
        y_min = min(y_min, w["oy"] + w["y0"] - WELT_RAHMEN)
        y_max = max(y_max, w["oy"] + w["y0"] + (ny - 1) * w["raster"] + WELT_RAHMEN)
    y_min = x_min + math.floor((y_min - x_min) / raster_m) * raster_m   # gleiches Raster wie das Gitter
    nx, ny = int(round((x_max - x_min) / raster_m)) + 1, int(round((y_max - y_min) / raster_m)) + 1
    z = np.zeros((ny, nx))
    gj, gi = int(round((-ly / 2 - y_min) / raster_m)), int(round((-lx / 2 - x_min) / raster_m))
    z[gj:gj + zg.shape[0], gi:gi + zg.shape[1]] = zg
    rahmen = int(round(WELT_RAHMEN / raster_m))
    for w in welten:
        if abs(w["raster"] - raster_m) > 1e-9:
            raise ValueError(f"Welt {w['raum']}: Raster {w['raster']} ≠ Gitterraster {raster_m}")
        wy, wx = w["z"].shape
        j0 = int(round((w["oy"] + w["y0"] - y_min) / raster_m))
        i0 = int(round((w["ox"] + w["x0"] - x_min) / raster_m))
        hoehe = (float(w["z"].max()) if _ist_gelaende(w["raum"]) else 0.0) + WELT_RAHMEN_H
        z[j0 - rahmen:j0 + wy + rahmen, i0 - rahmen:i0 + wx + rahmen] = hoehe
        z[j0:j0 + wy, i0:i0 + wx] = w["z"]
    return z, x_min, y_min, raster_m


def bauen(name, gelaende, modell_ordner):
    """scene_gelaende_<name>.xml im Modellordner schreiben. Gibt den Pfad zurück."""
    raster = int(gelaende.get("raster", RASTER))                # yaml gelaende.raster: gröber = schneller und sparsamer auf der GPU
    z = hoehen(gelaende, raster=raster)
    hoch = max(float(z.max()), 1e-4)
    spec = mujoco.MjSpec.from_file(os.path.join(modell_ordner, "scene_flat_terrain.xml"))
    h = spec.add_hfield()
    h.name, h.nrow, h.ncol = "gelaende", raster, raster
    h.size = [SEITE / 2, SEITE / 2, hoch, 0.05]
    h.userdata = (z / hoch).astype(np.float32).ravel()
    boden = None
    eben = float(z.max()) < 1e-3                               # nur Quader auf ebenem Boden: Ebene behalten (ein flaches
    for g in spec.geoms:                                       # Höhenfeld ließ Momo im Versuch durch den Boden fallen)
        if g.name == "floor":
            if not eben:
                g.type = mujoco.mjtGeom.mjGEOM_HFIELD
                g.hfieldname = "gelaende"
            boden = g
    alle = [(f"kante_{i}", q) for i, q in enumerate(quader(gelaende))] + [(f"kante_balken_{i}", q) for i, q in enumerate(balken(gelaende))]
    for name_q, (mx, my, hx, hy, hz) in alle:
        # Name kante_*: joystick.py (Fußkontakt) und randomize.py (Reibung wie der Boden) finden sie daran
        q = spec.worldbody.add_geom(name=name_q, type=mujoco.mjtGeom.mjGEOM_BOX, size=[hx, hy, hz / 2], pos=[mx, my, hz / 2])
        q.contype, q.conaffinity, q.condim, q.priority = boden.contype, boden.conaffinity, boden.condim, boden.priority
        q.friction, q.solref, q.solimp = boden.friction, boden.solref, boden.solimp
        q.rgba = [0.55, 0.5, 0.45, 1]
    def wie_boden(g):
        g.contype, g.conaffinity, g.condim, g.priority = boden.contype, boden.conaffinity, boden.condim, boden.priority
        g.friction, g.solref, g.solimp = boden.friction, boden.solref, boden.solimp

    liste_keile = keile(gelaende)
    for i, k in enumerate(liste_keile):
        # Keilrampen (Stufe 6.2 harter Knick, ab 6.3 mit weichem Fuß wie die Studio-Rampe): konvexe Netze, Name keil_*
        dreh = math.radians(float(k.get("dreh", 0.0)))
        for j, ecken in enumerate(keil_stuecke(k)):
            netz = spec.add_mesh()
            netz.name = f"keil_netz_{i}" + (f"_{j}" if j else "")
            netz.uservert = [v for p in ecken for v in p]
            g = spec.worldbody.add_geom(name=f"keil_{i}" + (f"_{j}" if j else ""), type=mujoco.mjtGeom.mjGEOM_MESH, meshname=netz.name)
            g.pos, g.quat = [float(k["pos"][0]), float(k["pos"][1]), 0.0], [math.cos(dreh / 2), 0, 0, math.sin(dreh / 2)]
            wie_boden(g)
            g.rgba = [0.5, 0.53, 0.57, 1]
    typen = {"box": mujoco.mjtGeom.mjGEOM_BOX, "capsule": mujoco.mjtGeom.mjGEOM_CAPSULE, "sphere": mujoco.mjtGeom.mjGEOM_SPHERE}
    autos = []
    for name_d, typ, halb, pos, quat in dinge(gelaende, [tuple(k["pos"]) for k in liste_keile]):
        g = spec.worldbody.add_geom(name=name_d, type=typen[typ], size=halb, pos=pos, quat=quat)
        wie_boden(g)
        g.rgba = [0.6, 0.45, 0.35, 1] if "klotz" in name_d else [0.55, 0.55, 0.6, 1]
    for name_d, typ, halb, pos, quat, solref in wohnung(gelaende, [tuple(k["pos"]) for k in liste_keile]):
        if typ == "auto":
            autos.append((name_d, halb, pos, quat))
            continue
        g = spec.worldbody.add_geom(name=name_d, type=typen[typ], size=halb, pos=pos, quat=quat)
        wie_boden(g)
        if solref:
            g.solref = list(solref)
        g.rgba = [0.75, 0.6, 0.45, 1] if solref else [0.5, 0.45, 0.4, 1]
    for name_d, typ, halb, pos, quat, solref, reibung in draussen(gelaende):
        g = spec.worldbody.add_geom(name=name_d, type=typen[typ], size=halb, pos=pos, quat=quat)
        wie_boden(g)
        if solref:
            g.solref = list(solref)
        if reibung:
            g.friction = [float(reibung), boden.friction[1], boden.friction[2]]
        g.rgba = [0.35, 0.6, 0.3, 1] if "rasen" in name_d else [0.3, 0.4, 0.55, 1] if "pfuetze" in name_d else [0.55, 0.45, 0.35, 1]
    for name_h, d, z, quat, pos, reibung in hoehenstuecke(gelaende):
        # wie welt.szene: eigenes Höhenfeld je Stück, size [L/2, B/2, max(z), 0.01], Mitte auf dem Boden, gedreht
        hoch = max(float(z.max()), 1e-4)
        hf = spec.add_hfield()
        hf.name, hf.nrow, hf.ncol = f"{name_h}_feld", z.shape[0], z.shape[1]
        hf.size = [d["mass"]["laenge"] / 2, d["mass"]["breite"] / 2, hoch, 0.01]
        hf.userdata = (z / hoch).astype(np.float32).ravel().tolist()
        g = spec.worldbody.add_geom(name=name_h, type=mujoco.mjtGeom.mjGEOM_HFIELD, hfieldname=hf.name, pos=pos, quat=quat)
        wie_boden(g)
        if reibung:
            g.friction = [reibung, boden.friction[1], boden.friction[2]]
        g.rgba = [0.43, 0.6, 0.27, 1] if "huegel" in name_h else [0.64, 0.6, 0.55, 1]
    if gelaende.get("gitter") is not None:
        # Geländegitter „Laufen überall“: ein Höhenfeld GITTER_TIEF unter der Ebene mit Rampen, Treppen, Schwellen und Stangen
        # (Name keil_gitter: eigene Reibung in randomize.py über „_gitter“, Fußkontakt in joystick.py über keil_)
        zg, gx_min, gy_min, graster = gitter_gesamt(gelaende, float((gelaende["gitter"] or {}).get("raster", 0.05)), modell_ordner)
        lx, ly = (zg.shape[1] - 1) * graster, (zg.shape[0] - 1) * graster
        # flache Stellen bleiben 0 (liegen GITTER_TIEF unter der Ebene); MuJoCo normiert die Daten auf [0, 1], also muss das
        # Minimum 0 sein, sonst verschieben sich alle Höhen
        zg = np.where(zg > 1e-6, zg + GITTER_TIEF, 0.0)
        hoch_g = float(zg.max())
        hf = spec.add_hfield()
        hf.name, hf.nrow, hf.ncol = "gitter_feld", zg.shape[0], zg.shape[1]
        hf.size = [lx / 2, ly / 2, hoch_g, 0.05]
        # MuJoCo legt Datenzeile 0 an den +y-Rand (wie haus_karte), zg hat Zeile 0 im Süden: umdrehen
        umdrehen = (gelaende["gitter"] or {}).get("_umdrehen", True)
        hf.userdata = ((np.flipud(zg) if umdrehen else zg) / hoch_g).astype(np.float32).ravel().tolist()
        g = spec.worldbody.add_geom(name="keil_gitter", type=mujoco.mjtGeom.mjGEOM_HFIELD, hfieldname=hf.name,
                                    pos=[gx_min + lx / 2, gy_min + ly / 2, -GITTER_TIEF])
        wie_boden(g)
        g.rgba = [0.62, 0.6, 0.56, 1]
    teile_haus, garten = haus_teile(gelaende)
    if teile_haus:
        boden.pos = [0.0, 0.0, garten]                          # Garten unter dem Haus, Hausböden mit Oberkante 0
        for name_h, halb, pos, reibung in teile_haus:
            g = spec.worldbody.add_geom(name=name_h, type=mujoco.mjtGeom.mjGEOM_BOX, size=halb, pos=pos)
            wie_boden(g)
            if reibung:
                g.friction = [reibung, boden.friction[1], boden.friction[2]]
            g.rgba = [0.7, 0.55, 0.4, 1] if "flaeche" in name_h else [0.85, 0.83, 0.8, 1]
    if gelaende.get("haus_karte"):
        k = haus_karte_lesen(gelaende["haus_karte"])
        z = k["z"]
        abschnitte = haus_karte_abschnitte(k) if gelaende["haus_karte"].get("abschnitte_als_quader") else []
        if abschnitte:
            # Steg (6.9): Abschnitte als Quader mit senkrechter Stufe wie in Unreal und wie die Absätze in 6.7. Im Höhenfeld
            # wäre jede Stufe eine 5 cm lange Rampe (Raster), an der der Fuß mit der Spitze hängen bleibt. Das Höhenfeld liegt
            # unter dem Steg 5 cm tiefer als der tiefste Abschnitt.
            z = z.copy()
            z[k["lauf"]] = min(a_["z"] for a_ in abschnitte) - 0.05
        unten, hoch = float(z.min()), float(z.max())
        rx, ry = (z.shape[1] - 1) * k["raster"] / 2, (z.shape[0] - 1) * k["raster"] / 2
        hf = spec.add_hfield()
        hf.name, hf.nrow, hf.ncol = "haus_karte_feld", z.shape[0], z.shape[1]
        hf.size = [rx, ry, hoch - unten, 0.05]
        hf.userdata = np.flipud((z - unten) / (hoch - unten)).astype(np.float32).ravel().tolist()
        g = spec.worldbody.add_geom(name="keil_haus_karte", type=mujoco.mjtGeom.mjGEOM_HFIELD, hfieldname=hf.name,
                                    pos=[k["x0"] + rx, k["y0"] + ry, unten])
        wie_boden(g)
        g.rgba = [0.78, 0.74, 0.68, 1]
        boden.pos = [0.0, 0.0, unten - 0.01]                    # Ebene knapp unter der tiefsten Stelle der Karte
        for n_, a_ in enumerate(abschnitte):
            dicke = a_["z"] - unten + 0.01
            q = spec.worldbody.add_geom(name=f"keil_steg_{n_}", type=mujoco.mjtGeom.mjGEOM_BOX,
                                        size=[a_["halb"][0], a_["halb"][1], dicke / 2], pos=[a_["mitte"][0], a_["mitte"][1], a_["z"] - dicke / 2])
            wie_boden(q)
            q.rgba = [0.55, 0.4, 0.28, 1]
    if gelaende.get("stossquader"):
        # Rumpf und Kopf bekommen dieselben Stoßquader wie im Studio (welt.py): Bit 2 stößt gegen Boden und Gegenstände,
        # nicht gegen die eigenen Füße. Ohne sie geht Momo im Training durch jeden Klotz hindurch.
        basis = mujoco.MjSpec.from_file(os.path.join(modell_ordner, "scene_flat_terrain.xml")).compile()
        for g in spec.geoms:
            if g.name == "floor" or (g.name or "").startswith(("kante_", "keil_", "flaeche_")):
                g.contype = g.contype | 2
        for koerper in STOSS_KOERPER:
            q = stoss_quader(basis, koerper)
            if q is None:
                continue
            g = spec.body(koerper).add_geom(name=f"studio_stoss_{koerper}", type=mujoco.mjtGeom.mjGEOM_BOX, pos=q[0], size=q[1])
            g.group, g.contype, g.conaffinity, g.rgba = 3, 0, 2, [0, 0, 0, 0]
    if gelaende.get("ball"):
        # Ball (Stufe 22: 6,4 cm; 6.4: Studio-Größe 10 cm über ball_durchmesser), 40 g, rollt; hinter dem Roboter angelegt,
        # damit dessen Gelenk-Indizes bleiben
        r = float(gelaende.get("ball_durchmesser", 0.064)) / 2
        b = spec.worldbody.add_body(name="ball", pos=[0.5, 0.0, r])
        b.add_freejoint(name="ball_frei")
        k = b.add_geom(name="ball_geom", type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[r, 0, 0], mass=0.04)
        k.contype, k.conaffinity, k.condim, k.rgba = 1, 1, 3, [0.95, 0.45, 0.1, 1]
        k.friction = [0.6, 0.01, 0.0001]
        for key in spec.keys:                                   # Keyframes um Ball-Lage und -Geschwindigkeit verlängern
            key.qpos = list(key.qpos) + [0.5, 0.0, r, 1.0, 0.0, 0.0, 0.0]
            if len(key.qvel):
                key.qvel = list(key.qvel) + [0.0] * 6
    if autos:
        # Spielzeugauto wie welt.szene (LOSE): freies Gelenk, Aufbau ohne Bodenkontakt, vier Kugelräder an Querscharnieren,
        # Reibung [Bodenreibung, 0,005, 0,0001]. Ein gleitender Quader klebt mit iterations=1 (MJX) am Boden, Kugeln rollen.
        # Nach dem Ball angelegt: Momos und des Balls Indizes bleiben, je Auto +11 qpos / +10 qvel. Name ding_* (nicht keil_):
        # kein Fußkontakt-Boden; die Bodenreibung bekommt es in randomize.py trotzdem (wie im Studio).
        try:
            from momo_zwilling.studio import welt as W
        except Exception:
            W = None
        roll = list(getattr(W, "AUTO_ROLL", AUTO_ROLL))
        rad_m = float(getattr(W, "AUTO_RAD_MASSE", AUTO_RAD_MASSE))
        gesamt = float(getattr(W, "GREIFBAR", {}).get("spielzeug", AUTO_MASSE))
        for name_a, (l, b_, h), pos, quat in autos:
            (pa, ha), raeder = auto_teile({"laenge": l, "breite": b_, "hoehe": h}, W)
            kb = spec.worldbody.add_body(name=name_a, pos=pos, quat=quat)
            kb.add_freejoint(name=f"{name_a}_frei")
            g = kb.add_geom(name=f"{name_a}_aufbau", type=mujoco.mjtGeom.mjGEOM_BOX, size=list(ha), pos=list(pa), mass=gesamt - len(raeder) * rad_m)
            g.contype, g.conaffinity, g.condim, g.rgba = 3, 3, 3, [0.9, 0.28, 0.23, 1]
            g.friction = [boden.friction[0]] + roll
            for j, (pr, rr) in enumerate(raeder):
                rad = kb.add_body(name=f"{name_a}_rad_{j}", pos=list(pr))
                rad.add_joint(name=f"{name_a}_rad_{j}", type=mujoco.mjtJoint.mjJNT_HINGE, axis=[0, 1, 0])
                gr = rad.add_geom(name=f"{name_a}_rad_{j}", type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[rr, 0, 0], mass=rad_m)
                gr.contype, gr.conaffinity, gr.condim, gr.rgba = 3, 3, 3, [0.13, 0.15, 0.16, 1]
                gr.friction = [boden.friction[0]] + roll
            for key in spec.keys:
                key.qpos = list(key.qpos) + list(pos) + [float(x) for x in quat] + [0.0] * len(raeder)
                if len(key.qvel):
                    key.qvel = list(key.qvel) + [0.0] * (6 + len(raeder))
    ziel = os.path.join(modell_ordner, f"scene_gelaende_{name}.xml")
    with open(ziel + ".tmp", "w", encoding="utf-8") as f:
        f.write("<!-- Erzeugt von playground_momo/momo/gelaende.py aus daten/training_stufen.yaml – nicht von Hand ändern -->\n" + spec.to_xml())
    os.replace(ziel + ".tmp", ziel)
    if gelaende.get("gitter") is not None and "_umdrehen" not in (gelaende["gitter"] or {}) and not _gitter_richtig(ziel, gelaende):
        # Zeilenrichtung des Höhenfelds hängt vom MuJoCo-Ladeweg und der Version ab (siehe haus_karte): per Strahl geprüft,
        # bei Abweichung andersherum schreiben und noch einmal prüfen
        g2 = dict(gelaende, gitter=dict(gelaende["gitter"] or {}, _umdrehen=not (gelaende["gitter"] or {}).get("_umdrehen", True)))
        ziel = bauen(name, g2, modell_ordner)
        if not _gitter_richtig(ziel, g2):
            raise RuntimeError("Geländegitter: Höhenfeld liegt nicht wie berechnet (Strahlprüfung)")
    return ziel


def _gitter_pruefpunkte(gelaende):
    """Punkte (x, y, soll_hoehe, art) für die Strahlprüfung: Rampenkuppen, obere Treppenstufe, Mitte jeder Schwelle,
    Mitte jeder Stange. Treppenpunkte liegen bei y > Feldmitte (Zeilenrichtung des Höhenfelds wird mitgeprüft)."""
    felder, feld, _, _ = gitter_felder(gelaende)
    halb, punkte = feld / 2, []
    for f in felder:
        cx, cy = f["mitte"]
        if f["art"] == "rampe":
            lauf = (halb - GITTER_MITTE - 0.10) / 2
            punkte.append((cx, cy + GITTER_MITTE + lauf + 0.05, lauf * math.tan(math.radians(f["wert"])), "rampe"))
        elif f["art"] == "treppe":
            punkte.append((cx, cy + (GITTER_MITTE + 0.25 + halb - 0.35) / 2, 2 * f["wert"], "treppe"))
        elif f["art"] == "keil":                                # kurz vor der Kante
            s = math.tan(math.radians(f["wert"]))
            lauf = min(0.05 / s, halb - GITTER_MITTE - 0.2)
            punkte.append((cx, cy + GITTER_MITTE + lauf - 0.06, (lauf - 0.06) * s, "rampe"))
        elif f["art"] == "balken":
            punkte.append((cx, cy + (GITTER_MITTE + halb) / 2, f["wert"], "treppe"))
    punkte += [(mx, my, hz, "schwelle") for mx, my, hx, hy, hz in gitter_quader(gelaende)]
    punkte += [(pos[0], pos[1], 2 * r, "stange") for _n, _t, (r, _l, _), pos, _q in gitter_stangen(gelaende)]
    return punkte


def _gitter_richtig(ziel, gelaende, fehler_aus=None):
    """Höhe des gebauten Gitters per Strahl gegen die Rechnung prüfen: Rampen auf 1 cm, Treppen auf 3 mm genau, Schwellen
    und Stangen mindestens halb so hoch wie berechnet (schmale Teile liegen zwischen Rasterpunkten, Höhenfeld interpoliert)."""
    m = mujoco.MjModel.from_xml_path(ziel)
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    gid = m.geom("keil_gitter").id
    raster = float((gelaende.get("gitter") or {}).get("raster", 0.05))
    _, feld, n_z, n_s = gitter_felder(gelaende)
    fehler = []
    for x, y, soll, art in _gitter_pruefpunkte(gelaende):
        geom = np.zeros(1, np.int32)
        maske = np.zeros(6, np.uint8)
        maske[int(m.geom_group[gid])] = 1
        if art in ("schwelle", "stange"):                       # schmale Teile: auf den nächsten Rasterpunkt, dort ist die Höhe
            x = round((x + n_s * feld / 2) / raster) * raster - n_s * feld / 2
            y = round((y + n_z * feld / 2) / raster) * raster - n_z * feld / 2
        versatz = [(0.0, 0.0)]
        ist = max((1.0 - dist) if dist >= 0 else -1.0 for dist in
                  (mujoco.mj_ray(m, d, np.array([x + a, y + b, 1.0]), np.array([0.0, 0.0, -1.0]), maske, 1, -1, geom) for a, b in versatz))
        gut = abs(ist - soll) < (0.01 if art == "rampe" else 0.003) if art in ("rampe", "treppe") else ist >= 0.5 * soll
        if not gut:
            fehler.append((art, round(x, 3), round(y, 3), round(soll, 4), round(ist, 4)))
    if fehler_aus is not None:
        fehler_aus.extend(fehler)
    return not fehler
