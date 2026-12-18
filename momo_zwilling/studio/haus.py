"""Momos Haus: Geometrie aus raum/haus.json, gemeinsam für Unreal (Bild) und MuJoCo (Studio, Training).

Reines Python ohne Abhängigkeiten, damit Unreal (momo_bau.py), das Studio und das Training dieselbe Datei nutzen.
Alle Maße in Metern, Hauskoordinaten (x nach Osten, y nach Norden, z oben). `versatz` in haus.json schiebt das Haus so,
dass Momos Startplatz (Ursprung der Welt) im Wohnzimmer liegt. Ausgabe immer in Weltkoordinaten (mit Versatz).

  quader: dict(name, mitte=[x, y, z], mass=[lx, ly, lz], art, mat, ...)  – achsparallel
"""
import json
import math
import os

HIER = os.path.dirname(os.path.abspath(__file__))
DATEI = os.path.join(HIER, "web", "raum", "haus.json")


def lesen(pfad=DATEI):
    return json.load(open(pfad, encoding="utf-8"))


def _q(name, x0, x1, y0, y1, z0, z1, **k):
    return dict(name=name, mitte=[(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2], mass=[x1 - x0, y1 - y0, z1 - z0], **k)


def _verschieben(q, v):
    q = dict(q)
    q["mitte"] = [q["mitte"][0] + v[0], q["mitte"][1] + v[1], q["mitte"][2]]
    return q


def etage_z(h, etage):
    return h["etagen"][etage]["z"]


def wand_stuecke(w, h):
    """Eine Wand ohne ihre Öffnungen → Quader (Hauskoordinaten). Öffnungen: pos = Mitte ab Wandanfang."""
    (ax, ay), (bx, by) = w["von"], w["bis"]
    laenge = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / laenge, (by - ay) / laenge
    d = w.get("dicke", h["wand"]["aussen" if w.get("aussen") else "innen"])
    z0 = etage_z(h, w["etage"])
    hoehe = h["etagen"][w["etage"]]["hoehe"]
    if w.get("aussen"):                                        # Außenwand bis zur nächsten Etage bzw. bis über das Dach (Attika)
        if w["etage"] + 1 < len(h["etagen"]):
            hoehe = etage_z(h, w["etage"] + 1) - z0
        else:
            hoehe += h["dach"]["dicke"] + h["dach"].get("attika", 0.0)
    oeff = sorted((o["pos"] - o["breite"] / 2, o["pos"] + o["breite"] / 2, o.get("unten", 0.0), o.get("unten", 0.0) + o["hoehe"], o)
                  for o in w.get("oeffnungen", []))
    rechtecke, a = [], 0.0
    for a0, a1, u, o, _ in oeff:
        if a0 > a:
            rechtecke.append((a, a0, 0, hoehe))
        if u > 0:
            rechtecke.append((a0, a1, 0, u))
        if o < hoehe:
            rechtecke.append((a0, a1, o, hoehe))
        a = a1
    if a < laenge:
        rechtecke.append((a, laenge, 0, hoehe))
    aus = []
    for i, (a0, a1, u, o) in enumerate(rechtecke):
        # Wände stoßen in den Ecken: Außenwände um die halbe Dicke verlängern, damit keine Lücke bleibt
        e0 = d / 2 if (w.get("aussen") and a0 == 0) else 0.0
        e1 = d / 2 if (w.get("aussen") and abs(a1 - laenge) < 1e-6) else 0.0
        p0 = (ax + ux * (a0 - e0), ay + uy * (a0 - e0))
        p1 = (ax + ux * (a1 + e1), ay + uy * (a1 + e1))
        if abs(ux) > abs(uy):
            q = _q(f"{w['name']}_{i}", min(p0[0], p1[0]), max(p0[0], p1[0]), ay - d / 2, ay + d / 2, z0 + u, z0 + o)
        else:
            q = _q(f"{w['name']}_{i}", ax - d / 2, ax + d / 2, min(p0[1], p1[1]), max(p0[1], p1[1]), z0 + u, z0 + o)
        q.update(art="wand", aussen=bool(w.get("aussen")), achse="x" if abs(ux) > abs(uy) else "y", dicke=d)
        aus.append(q)
    return aus, [(a0, a1, u, o, ob, (ax, ay), (ux, uy), d, z0) for a0, a1, u, o, ob in oeff]


def oeffnungen(h):
    """Alle Fenster und Türen mit Lage (Hauskoordinaten): dict(art, mitte, breite, hoehe, achse, dicke, schwelle, ...)."""
    aus = []
    for w in h["waende"]:
        _, oeff = wand_stuecke(w, h)
        for a0, a1, u, o, ob, (ax, ay), (ux, uy), d, z0 in oeff:
            m = (a0 + a1) / 2
            aus.append(dict(ob, wand=w["name"], etage=w["etage"], aussen=bool(w.get("aussen")), mitte=[ax + ux * m, ay + uy * m, z0 + (u + o) / 2],
                            unten=z0 + u, oben=z0 + o, achse="x" if abs(ux) > abs(uy) else "y", dicke=d,
                            richtung=[ux, uy], innen=w.get("innen_seite")))
    return aus


def boeden(h):
    """Fußböden je Raum (Oberkante = Etagenhöhe) und Decken/Geschossdecken mit Treppenloch."""
    aus = []
    for r in h["raeume"]:
        (x0, x1), (y0, y1) = r["x"], r["y"]
        z = etage_z(h, r["etage"])
        aus.append(_q(f"boden_{r['name']}", x0, x1, y0, y1, z - 0.02, z, art="boden", boden=r["boden"], raum=r["name"], etage=r["etage"]))
    return aus


def decken(h):
    """Geschossdecken unter jeder Etage außer der untersten, Dach oben; Löcher (Treppe) ausgespart."""
    aus = []
    (hx0, hx1), (hy0, hy1) = h["grundriss"]["x"], h["grundriss"]["y"]
    for i, e in enumerate(h["etagen"]):
        z_unten = e["z"] + e["hoehe"]
        locher = [l for l in h.get("deckenloecher", []) if l["ueber_etage"] == i]
        xs = sorted({hx0, hx1, *[v for l in locher for v in l["x"]]})
        ys = sorted({hy0, hy1, *[v for l in locher for v in l["y"]]})
        dicke = h["etagen"][i + 1]["z"] - z_unten if i + 1 < len(h["etagen"]) else h["dach"]["dicke"]
        for a in range(len(xs) - 1):
            for b in range(len(ys) - 1):
                cx, cy = (xs[a] + xs[a + 1]) / 2, (ys[b] + ys[b + 1]) / 2
                if any(l["x"][0] <= cx <= l["x"][1] and l["y"][0] <= cy <= l["y"][1] for l in locher):
                    continue
                aus.append(_q(f"decke_{i}_{a}_{b}", xs[a], xs[a + 1], ys[b], ys[b + 1], z_unten, z_unten + dicke,
                              art="dach" if i + 1 == len(h["etagen"]) else "decke"))
    return aus


def treppe(h):
    """Stufen als Quader (gefüllt bis zum Boden): von unten nach oben in Richtung `richtung` (+y oder −y, +x, −x)."""
    t = h.get("treppe")
    if not t:
        return []
    aus = []
    n, auf, tief = t["stufen"], t["steigung"], t["auftritt"]
    z0 = etage_z(h, t["etage"])
    for i in range(n):
        s0, s1 = t["start"] + i * tief, t["start"] + (i + 1) * tief
        x0, x1 = t["quer"]
        if t["richtung"] == "+y":
            q = _q(f"stufe_{i}", x0, x1, s0, s1, z0, z0 + (i + 1) * auf)
        else:
            q = _q(f"stufe_{i}", s0, s1, x0, x1, z0, z0 + (i + 1) * auf)
        q.update(art="stufe", hoehe_stufe=auf)
        aus.append(q)
    return aus


def schwellen(h, etage=None):
    """Türschwellen, die Momo übersteigen muss (begehbar, gehören ins Training); etage=None: alle."""
    aus = []
    for o in oeffnungen(h):
        s = o.get("schwelle", 0.0)
        if etage is not None and o["etage"] != etage:
            continue
        if o["art"] in ("tuer", "schiebetuer", "haustuer") and s > 0 and o.get("offen", True):
            tief = o["dicke"] + 0.04
            x, y = o["mitte"][0], o["mitte"][1]
            if o["achse"] == "x":
                q = _q(f"schwelle_{o['name']}", x - o["breite"] / 2, x + o["breite"] / 2, y - tief / 2, y + tief / 2, o["unten"], o["unten"] + s)
            else:
                q = _q(f"schwelle_{o['name']}", x - tief / 2, x + tief / 2, y - o["breite"] / 2, y + o["breite"] / 2, o["unten"], o["unten"] + s)
            q.update(art="schwelle")
            aus.append(q)
    return aus


def laibungen(h, etage=None):
    """Boden in Öffnungen bis zum Fußboden (Türen, Durchgänge, bodentiefe Fenster): schließt die Lücke in der Wanddicke."""
    aus = []
    for o in oeffnungen(h):
        if (etage is not None and o["etage"] != etage) or o["unten"] - etage_z(h, o["etage"]) > 0.01:
            continue
        x, y, z = o["mitte"][0], o["mitte"][1], o["unten"]
        t = o["dicke"] + 0.02
        if o["achse"] == "x":
            q = _q(f"laibung_{o.get('name', o['wand'])}_{round(x, 2)}", x - o["breite"] / 2, x + o["breite"] / 2, y - t / 2, y + t / 2, z - 0.02, z)
        else:
            q = _q(f"laibung_{o.get('name', o['wand'])}_{round(y, 2)}", x - t / 2, x + t / 2, y - o["breite"] / 2, y + o["breite"] / 2, z - 0.02, z)
        q.update(art="boden", boden="stein" if o.get("aussen") else "holz", raum=None, etage=o["etage"])
        aus.append(q)
    return aus


def sperren(h, etage=None):
    """Was Momo nicht durchqueren kann, obwohl die Wand dort offen ist: Glas bodentiefer Fenster, geschlossene Türen."""
    aus = []
    for o in oeffnungen(h):
        if etage is not None and o["etage"] != etage:
            continue
        glas = o["art"] == "fenster" and o["unten"] - etage_z(h, o["etage"]) < 0.5
        zu = o["art"] in ("tuer", "haustuer", "schiebetuer") and not o.get("offen", True)
        if not (glas or zu):
            continue
        x, y = o["mitte"][0], o["mitte"][1]
        t = 0.04
        if o["achse"] == "x":
            q = _q(f"sperre_{o.get('name', o['wand'])}_{round(x, 2)}", x - o["breite"] / 2, x + o["breite"] / 2, y - t / 2, y + t / 2, o["unten"], o["oben"])
        else:
            q = _q(f"sperre_{o.get('name', o['wand'])}_{round(y, 2)}", x - t / 2, x + t / 2, y - o["breite"] / 2, y + o["breite"] / 2, o["unten"], o["oben"])
        q.update(art="glas" if glas else "tuer_zu")
        aus.append(q)
    return aus


def aussen_flaechen(h):
    """Terrasse, Wege: Platten mit Oberkante auf ihrer Höhe (Garten liegt tiefer, Stufen dazwischen begehbar)."""
    aus = []
    for f in h.get("aussen", []):
        (x0, x1), (y0, y1) = f["x"], f["y"]
        aus.append(_q(f["name"], x0, x1, y0, y1, f["z"] - 0.1, f["z"], art="aussen", boden=f["boden"]))
    return aus


def bild_teile(h):
    """Alles fürs Bild (Unreal): Böden, Wände, Decken, Treppe, Schwellen, Außenflächen – in Weltkoordinaten."""
    v = h.get("versatz", [0, 0])
    teile = boeden(h) + laibungen(h) + decken(h) + treppe(h) + schwellen(h) + aussen_flaechen(h)
    for w in h["waende"]:
        teile += wand_stuecke(w, h)[0]
    return [_verschieben(q, v) for q in teile]


def lauf_teile(h, etage=0):
    """Was Momo betritt oder anstößt (MuJoCo), nur in seiner Etage: Böden mit Bodenart (Reibung legt das Training fest),
    Schwellen, Außenflächen, Wände bis 1 m Höhe, Treppenstufen (als Hindernis), Möbel-Hüllen."""
    v = h.get("versatz", [0, 0])
    z0 = etage_z(h, etage)
    aus = [q for q in boeden(h) if q["etage"] == etage] + laibungen(h, etage) + schwellen(h, etage) + sperren(h, etage)
    if etage == 0:
        aus += aussen_flaechen(h) + treppe(h)
    for w in h["waende"]:
        if w["etage"] == etage:
            for q in wand_stuecke(w, h)[0]:
                if q["mitte"][2] - q["mass"][2] / 2 < z0 + 1.0:  # über Momos Kopf egal
                    aus.append(q)
    for m in h.get("moebel", []):
        if m.get("etage", 0) == etage and m.get("huelle"):
            hx, hy, hz = m["huelle"]                           # Hülle im Möbel-System (x = vorn): um dreh drehen, achsparallel umfassen
            g = math.radians(m.get("dreh", 0.0))
            hx, hy = abs(math.cos(g)) * hx + abs(math.sin(g)) * hy, abs(math.sin(g)) * hx + abs(math.cos(g)) * hy
            x, y = m["pos"][0], m["pos"][1]
            z = z0 + m["pos"][2] if len(m["pos"]) > 2 else z0
            aus.append(_q(f"moebel_{m.get('name', '')}", x - hx / 2, x + hx / 2, y - hy / 2, y + hy / 2, z, z + hz, art="moebel"))
    return [_verschieben(q, v) for q in aus]


if __name__ == "__main__":
    h = lesen()
    print(len(bild_teile(h)), "Bildteile,", len(lauf_teile(h)), "Laufteile (EG)")
