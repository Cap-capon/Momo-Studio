"""Momo-Studio: die Welt um Momo – Untergrund und Gegenstände (Kiste, Ball, Stange, Rampe, Stufe; Zimmer: Türschwelle,
Teppich, Kabel, Spielzeug, Bauklotz, Kissen, Stuhl, Tisch, Schrank, Wand, Spiegel, Glastür).

Die Welt steht in daten/studio_welt.json (pflegt das Studio). Daraus entsteht ausgabe/modell/scene_studio.xml: die normale
Szene (scene_flat_terrain.xml mit momo.xml) plus die Gegenstände als feste Hindernisse. Die Datei wird bei jeder Änderung
neu geschrieben (nicht von Hand bearbeiten); momo.xml selbst bleibt unverändert.

Gegenstände sind fest (kein eigenes Gelenk), damit die Grundhaltung (keyframe home) und die Trainingsumgebung gleich
bleiben. Momo berührt im Training nur mit den Fußsohlen den Boden. Im Studio bekommen Rumpf und Kopf je einen einfachen
Kollisionsquader: Momo stößt gegen eine Kiste, und fällt er um, bleibt er auf dem Boden liegen statt hindurchzusinken.
"""
import hashlib
import json
import math
import os
import uuid
import warnings

import mujoco
import numpy as np

from .. import pfade

DATEI = pfade.daten("studio_welt.json")
SZENE = "scene_studio.xml"
ARTEN = {
    # art: (Name, Standardmaße in m, Farbe)
    "kiste": ("Kiste", {"laenge": 0.20, "breite": 0.20, "hoehe": 0.10}, "#C9A46B"),
    "stufe": ("Stufe", {"laenge": 0.30, "breite": 0.60, "hoehe": 0.02}, "#9AA2AE"),
    "rampe": ("Rampe", {"laenge": 0.60, "breite": 0.50, "neigung": 8.0}, "#7C8592"),
    "ball": ("Ball", {"durchmesser": 0.10}, "#F2715C"),
    "stange": ("Stange", {"laenge": 0.50, "durchmesser": 0.03}, "#F2B544"),
    # Zimmer: Dinge, die Momo allein mit der Kamera erkennen soll – darum mit echtem Aussehen
    # im Bild (szene3d.js). Physik: feste Körper wie die Kiste; Teppich und Kissen geben nach (WEICH).
    "schwelle": ("Türschwelle", {"laenge": 0.06, "breite": 0.80, "hoehe": 0.015}, "#B98D5C"),
    "teppich": ("Teppich", {"laenge": 1.20, "breite": 0.80, "hoehe": 0.012}, "#8C3B3B"),
    "kabel": ("Kabel", {"laenge": 1.00, "durchmesser": 0.006}, "#22252A"),
    "spielzeug": ("Spielzeugauto", {"laenge": 0.12, "breite": 0.06, "hoehe": 0.05}, "#E5483A"),
    "bauklotz": ("Bauklotz", {"laenge": 0.05, "breite": 0.05, "hoehe": 0.05}, "#F2B544"),
    "kissen": ("Kissen", {"laenge": 0.40, "breite": 0.40, "hoehe": 0.12}, "#5B7DB1"),
    "stuhl": ("Stuhl", {"laenge": 0.42, "breite": 0.42, "hoehe": 0.45}, "#A0784F"),
    "tisch": ("Tisch", {"laenge": 0.80, "breite": 0.60, "hoehe": 0.72}, "#C9A46B"),
    "schrank": ("Schrank", {"laenge": 0.40, "breite": 0.80, "hoehe": 0.90}, "#E8E2D6"),
    "wand": ("Wand", {"laenge": 0.10, "breite": 2.00, "hoehe": 1.00}, "#EFE6D8"),
    "spiegel": ("Spiegel", {"laenge": 0.03, "breite": 0.60, "hoehe": 1.20}, "#DDE3EA"),
    "glas": ("Glastür", {"laenge": 0.02, "breite": 0.90, "hoehe": 2.00}, "#CFE6F0"),
    # Draußen (Training Stufe 6.7): Platten mit eigener Reibung,
    # Absatz, Parkbank, Baum als stehende Kapsel (MJX kann Zylinder gegen Quader nicht)
    "rasen": ("Rasen", {"laenge": 1.60, "breite": 1.20, "hoehe": 0.01}, "#5E8C3A"),
    "weg": ("Weg", {"laenge": 2.00, "breite": 0.60, "hoehe": 0.005}, "#B7AFA3"),
    "pfuetze": ("Pfütze", {"laenge": 0.80, "breite": 0.60, "hoehe": 0.003}, "#6F8796"),
    "absatz": ("Absatz", {"laenge": 0.40, "breite": 0.80, "hoehe": 0.035}, "#A9A39A"),
    "bank": ("Parkbank", {"laenge": 0.40, "breite": 1.20, "hoehe": 0.45}, "#9C7A55"),
    "baum": ("Baum", {"durchmesser": 0.30, "hoehe": 2.00}, "#6B4F36"),
    # Höhenfelder wie im Training (gelaende.py „huegel“ bis 6°, „uneben“ bis 1 cm): ein sanfter Hügel und ein Kiesbeet
    # Greifbar : am Boden feste Körper, gehalten zählt nur die Masse (GREIFBAR)
    "kuscheltier": ("Kuscheltier", {"laenge": 0.15, "breite": 0.10, "hoehe": 0.12}, "#C89B6D"),
    "becher": ("Becher", {"durchmesser": 0.08, "hoehe": 0.10}, "#5FA8D3"),
    "stift": ("Stift", {"laenge": 0.14, "durchmesser": 0.009}, "#E5483A"),
    "schaumwuerfel": ("Schaumstoffwürfel", {"laenge": 0.06, "breite": 0.06, "hoehe": 0.06}, "#F2B544"),
    # Weitere Greifarten (Stufe 22.1): Stapelring aus 8 liegenden Kapseln im Kreis, Kegel aus 3
    # gestapelten Kapseln (r 3/2/1 cm), großer Schaumwürfel weich wie schaumwuerfel. Physik: teile(); MJX kann keine Zylinder.
    "ring": ("Stapelring", {"durchmesser": 0.08, "dicke": 0.015}, "#4FB286"),
    "kegel": ("Kegel", {"durchmesser": 0.06, "hoehe": 0.12}, "#F2715C"),
    "wuerfel_gross": ("Großer Schaumwürfel", {"laenge": 0.10, "breite": 0.10, "hoehe": 0.10}, "#5B9BD5"),
    "huegel": ("Hügel", {"laenge": 2.00, "breite": 2.00, "grad": 5.0}, "#6E9A45"),
    # Ablageorte zum Aufräumen: offene Kiste,
    # Korb und Regal aus festen Brettern, Gegenstände fallen hinein und bleiben liegen
    "ablagekiste": ("Ablagekiste", {"laenge": 0.30, "breite": 0.22, "hoehe": 0.12}, "#5FA8D3"),
    "korb": ("Korb", {"laenge": 0.32, "breite": 0.32, "hoehe": 0.18}, "#C9A46B"),
    "regal": ("Regal", {"laenge": 0.30, "breite": 0.60, "hoehe": 0.62}, "#E8E2D6"),
    "kies": ("Kies", {"laenge": 1.20, "breite": 0.80, "hoehe": 0.008}, "#A39B8C"),
}
QUADER = ("kiste", "stufe", "schwelle", "teppich", "spielzeug", "bauklotz", "kissen", "schrank", "wand", "spiegel", "glas",
          "rasen", "weg", "pfuetze", "absatz", "kuscheltier", "schaumwuerfel",
          "wuerfel_gross")
WEICH = {"teppich": 0.04, "kissen": 0.08, "rasen": 0.05, "kuscheltier": 0.08, "schaumwuerfel": 0.08, "wuerfel_gross": 0.08}   # Nachgiebigkeit (MuJoCo solref, Zeitkonstante s) wie zufall.weich
REIBUNG_FEST = {"rasen": 0.9, "weg": 0.5, "pfuetze": 0.25, "huegel": 0.9}  # eigene Reibung, unabhängig von der Bodenreibung der Welt
FLACH = ("teppich", "rasen", "weg", "pfuetze", "huegel", "kies")
HOEHENFELD = ("huegel", "kies")
HOEHENFELD_RASTER = 0.025                                   # m, wie gelaende.py
HUEGEL_GRAD = (1.0, 6.0)                                    # baukasten.py VIERTEL_ARTEN huegel
HUEGEL_SEITE = (1.0, 3.0)                                   # m, Länge und Breite
HUEGEL_MAX_H = 0.07                                         # m Scheitelhöhe, mehr kommt im Training nicht vor
KIES_HOEHE = (0.002, 0.010)                                 # baukasten.py VIERTEL_ARTEN uneben              # Platten: begehbar, nie Hindernis
# Im Training vorhanden (gelaende.py). Alles andere zeigt das Studio als „noch nicht trainiert“, bis das Gegenstück im
# Training steht.
TRAINIERT = {"kiste", "stufe", "rampe", "ball", "stange"}
MOEBEL_BEIN = 0.03                                          # Kantenlänge der Stuhl- und Tischbeine (m)
GRENZE_MASS = (0.003, 3.0)
# Was trainiert ist: Reibung ab 0,1, Rampe bis 10° (nach
# bestandener Stufe 6.3 auf 15° anheben), Ball 6–12 cm. Die Prüfungen der Kette bauen ihre Szenen mit grenzen=False.
REIBUNG_STUDIO = (0.1, 2.0)
RAMPE_MAX_GRAD = 10.0
BALL_DM = (0.06, 0.12)                                                              # trainiert (bis Stufe 22.1 besteht)
BALL_DM_STUDIO = (0.04, 0.20)                                                       # wählbar, außerhalb BALL_DM „noch nicht trainiert“
# Greifbar: Masse in kg und Griffpunkt (Greifgegenstaende_2026-11-28.md). Greifen macht das Gehirn, die Policy trägt nur.
HOECHSTLAST_KG = 0.150                                                              # je Hand, Platzhalter bis Tom den Wert nennt
GREIFBAR = {"ball": None, "bauklotz": 0.075, "spielzeug": 0.080, "kuscheltier": 0.060, "becher": 0.040, "stift": 0.008,
            "schaumwuerfel": 0.020, "ring": 0.015, "kegel": 0.040, "wuerfel_gross": 0.025}
LOSE = ("spielzeug",)
# Aufheben, werfen, umstoßen: alle anderen
# Greifgegenstände sind ebenfalls lose Körper mit echter Masse (GREIFBAR). Gleiten bremst mit iterations=1 stark (siehe oben),
# fallen, rollen und kippen geht.
LOSE_GREIF = ("bauklotz", "schaumwuerfel", "kuscheltier", "becher", "stift", "ring", "kegel", "wuerfel_gross")
AUTO_RAD = 0.22                                     # Radradius = 0,22 · Höhe (wie das Bild in szene3d.js)
AUTO_RAD_MASSE = 0.003                              # kg je Rad, der Rest ist der Aufbau
AUTO_ROLL = [0.005, 0.0001]                         # Reibung drehen, rollen (gleiten = Bodenreibung der Welt)


def auto_teile(m):
    """Spielzeugauto im Körpersystem (Ursprung Mitte Hüllquader): Aufbau (Mitte, halbe Maße) und Räder [(Mitte, r)]."""
    l, b, h = m["laenge"], m["breite"], m["hoehe"]
    rr = AUTO_RAD * h
    unten = 1.5 * rr                                                         # Bodenfreiheit des Aufbaus
    aufbau = ([0.0, 0.0, (h + unten) / 2 - h / 2], [l / 2, b / 2, (h - unten) / 2])
    raeder = [([sx * 0.32 * l, sy * (b / 2 - rr), rr - h / 2], rr) for sx in (-1, 1) for sy in (-1, 1)]
    return aufbau, raeder


def ball_masse(durchmesser):
    """Ballmasse wie im Training: 3 g bei 4 cm … 150 g bei 20 cm (3 · (Ø / 0,04)^2,43)."""
    return 0.003 * (durchmesser / 0.04) ** 2.43


BALL_MASSE = 0.04                                                                   # kg, alte Vorgabe (andere Module)
UEBERSTEIGBAR_M = 0.04                                                              # höher: Hindernis (Treppe bis 4 cm trainiert)
RUMPF_KOERPER = ("trunk_assembly", "head_assembly")
# Schultern und Arme: eigene Stoßquader aus den Fusion-Netzen des Modells, stoßen an Möbel,
# Wände, Spielzeug und an Rumpf und Kopf (Bit 3), nicht an die eigenen Nachbarglieder (MuJoCo schließt Eltern-Kind aus)
ARM_KOERPER = tuple(f"{s}_{t}" for s in ("left", "right") for t in ("schulter", "oberarm", "unterarm", "hand", "finger"))
ARM_SCHRUMPF = 0.9                                         # Quader etwas kleiner als die Hülle: in Ruhe keine Dauerberührung
RAEUME = {"leer": "Leerer Raum", "zimmer": "Zimmer", "halle": "Halle", "draussen": "Draußen",
          "modernhaus": "Modern House", "park": "Park", "galerie": "Galerie", "trainingsraum": "Trainingsraum"}
RAEUME_VERSTECKT = {"halle": "trainingsraum"}           # nicht mehr wählbar, bleibt der ebene Raum der Prüfläufe und das Bild zu „Leerer Raum“
RAEUME_NUR_APP = ("modernhaus", "park", "galerie", "trainingsraum")      # nur in der Unreal-App gebaut, das Browser-3D kennt sie nicht
# Physik passt zur Welt: Räume mit einer aus Unreal gemessenen Höhenkarte bekommen sie als
RAUM_KARTEN = {"modernhaus": "hoehenkarte_modernhaus_eg", "park": "hoehenkarte_park", "trainingsraum": "hoehenkarte_trainingsraum"}
GELAENDE = ("park", "trainingsraum")    # draußen: das Höhenfeld ist der Boden (Hügel, Senken), keine ebene Bodenplatte, keine Innenraum-Regeln
KARTEN_ORDNER = os.path.join(os.path.dirname(__file__), "web", "raum", "hoehenkarten")


def _startpunkte_lesen():
    """Startpunkte je Welt (im Haus jedes Zimmer, im Park mehrere Orte; „Draußen“ ist der Garten vor dem
    Modern House). Gemessen mit 09_code/unreal/startpunkte/startpunkte_messen.py. Je Start: pos (Studio-Meter ab dem
    Raum-Start, z = Boden), karte (Höhenkarte), gelaende (Hügel statt Innenraum-Regeln), ue (Momos Ursprung in der Karte)."""
    try:
        with open(os.path.join(KARTEN_ORDNER, "startpunkte.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


STARTPUNKTE = _startpunkte_lesen()


def starts(raum):
    return STARTPUNKTE.get(raum, {}).get("starts", [])


def start_von(raum, name=None):
    s = starts(raum)
    return next((x for x in s if x["name"] == name), s[0] if s else None)


def ist_gelaende(raum, start=None):
    s = start_von(raum, start)
    return raum in GELAENDE or bool(s and s.get("gelaende"))


def unreal_ort(w):
    """Karte und Momos Ursprung für Unreal: „Draußen“ lädt das Modern House und stellt Momo in den Garten."""
    raum = w.get("raum")
    s = start_von(raum, w.get("start"))
    return STARTPUNKTE.get(raum, {}).get("unreal", raum), (s.get("ue") if s else None)


def leer():
    return {"reibung": 0.6, "raum": "zimmer", "dinge": []}


def lesen():
    try:
        w = json.load(open(DATEI, encoding="utf-8"))
    except (OSError, ValueError):
        return leer()
    w.setdefault("reibung", 0.6)
    w.setdefault("dinge", [])
    w.setdefault("raum", "zimmer")
    w["raum"] = RAEUME_VERSTECKT.get(w["raum"], w["raum"])
    return w


def raeume_wahl():
    """Räume für die Auswahl in der Oberfläche."""
    return {k: v for k, v in RAEUME.items() if k not in RAEUME_VERSTECKT}


def pruefen(w, grenzen=True):
    """Welt aus dem Browser prüfen und bereinigen (unbekannte Arten weg, Maße begrenzen).
    grenzen: auf das Trainierte begrenzen (Reibung, Rampenneigung, Ballgröße); False nur für die Prüfungen der Kette."""
    raum = w.get("raum") if w.get("raum") in RAEUME else "zimmer"
    reib = REIBUNG_STUDIO if grenzen else (0.05, 2.0)
    aus = {"reibung": float(np.clip(float(w.get("reibung", 0.6)), *reib)), "raum": raum, "dinge": []}
    s = start_von(raum, w.get("start"))
    if s:
        aus["start"] = s["name"]
    gel = ist_gelaende(raum, aus.get("start"))
    feld = raum_feld_hoehen(raum, aus.get("start")) if w.get("dinge") else None
    belegt = []                                                   # (x, y, Radius) der schon gesetzten Gegenstände
    start, volle_faecher = aus.get("start"), set()
    for d in w.get("dinge", [])[:60]:
        art = d.get("art")
        if art not in ARTEN:
            continue
        mass = dict(ARTEN[art][1])
        for k in mass:
            if k in d.get("mass", {}):
                v = float(d["mass"][k])
                if k == "grad":
                    mass[k] = float(np.clip(v, *(HUEGEL_GRAD if grenzen else (0.5, 15.0))))
                elif art == "huegel" and k in ("laenge", "breite") and grenzen:
                    mass[k] = float(np.clip(v, *HUEGEL_SEITE))
                elif art == "kies" and k == "hoehe":
                    mass[k] = float(np.clip(v, *(KIES_HOEHE if grenzen else (0.001, 0.03))))
                elif k == "neigung":
                    g = RAMPE_MAX_GRAD if grenzen else 25.0
                    mass[k] = float(np.clip(v, -g, g))
                elif art == "ball" and grenzen:
                    mass[k] = float(np.clip(v, *BALL_DM_STUDIO))
                else:
                    mass[k] = float(np.clip(v, *GRENZE_MASS))
        pos = [float(np.clip(float(x), -5, 5)) for x in (d.get("pos") or [0.7, 0])[:2]]
        if str(d.get("id", "")).startswith("raum_") and not _faecher(raum, start):
            continue                                              # Erstausstattung eines anderen Raums
        fach = _schrank_fach(raum, start, d, art, pos, mass, volle_faecher)
        if fach is not None:
            volle_faecher.add(fach)
            x, y, z = _faecher(raum, start)[fach]["pos"]
            aus["dinge"].append({"id": str(d.get("id") or uuid.uuid4().hex[:8]), "art": art, "mass": mass, "pos": [x, y], "drehung": 0.0,
                                 "farbe": str(d.get("farbe") or ARTEN[art][2])[:9], "boden": z, "fach": fach, "fach_start": start})
            continue
        pos = _frei(pos, mass)
        flaeche = _ablage_flaeche(pos, mass, feld) if feld is not None and art in AUFGERAEUMT and not gel else None
        if feld is not None and art not in BODEN_ARTEN and flaeche is None:
            pos = _nicht_im_hindernis(pos, mass, feld, gelaende=gel)
        if art not in BODEN_ARTEN:
            pos = _nicht_in_anderen(pos, mass, belegt, feld if not gel and flaeche is None else None)
            belegt.append((pos[0], pos[1], _radius(mass)))
        neu = {"id": str(d.get("id") or uuid.uuid4().hex[:8]), "art": art, "mass": mass, "pos": pos,
               "drehung": float(d.get("drehung", 0.0)) % 360, "farbe": str(d.get("farbe") or ARTEN[art][2])[:9]}
        if feld is not None and gel:
            neu["boden"] = _boden_unter(pos, mass, feld)
        elif flaeche is not None:                                 # auf Tisch, Kommode oder Regalboden des Raums abgelegt
            neu["boden"] = _ablage_flaeche(pos, mass, feld)
        aus["dinge"].append(neu)
    return aus


def _faecher(raum, start):
    """Schrankfächer des Raums in Studio-Metern ab dem Startpunkt."""
    zusatz = raum_zusatz(raum)
    if not zusatz or not zusatz["faecher"]:
        return []
    s = start_von(raum, start)
    v = s["pos"] if s else (0.0, 0.0, 0.0)
    return [dict(f, pos=[round(p - q, 4) for p, q in zip(f["pos"], v)]) for f in zusatz["faecher"]]


def _schrank_fach(raum, start, d, art, pos, mass, voll):
    """Nummer des Schrankfachs für einen Gegenstand, None wenn er nicht in einem Schrank liegt. Schon eingeräumte behalten
    ihr Fach, auch wenn ein anderer Startpunkt die Koordinaten verschiebt; neu abgelegte nehmen das nächste freie, unten zuerst."""
    faecher = _faecher(raum, start)
    if not faecher or art not in LOSE + LOSE_GREIF + ("ball",):
        return None
    k = d.get("fach")
    if isinstance(k, int) and 0 <= k < len(faecher) and k not in voll:
        if d.get("fach_start") != start or math.dist(pos, faecher[k]["pos"][:2]) < 0.03:
            return k
    breit = max(mass.get("laenge", 0.0), mass.get("breite", 0.0), mass.get("durchmesser", 0.0)) / 2
    hoch = mass.get("hoehe", mass.get("dicke", mass.get("durchmesser", 0.0)))
    passt = [(f["brett"], i) for i, f in enumerate(faecher) if i not in voll and breit < min(f["tiefe"], f["breite"]) and hoch < f["hoehe"]
             and abs(pos[0] - f["pos"][0]) <= f["tiefe"] + 0.02 and abs(pos[1] - f["pos"][1]) <= f["breite"] + 0.01]
    return min(passt)[1] if passt else None


def einraeumen(w):
    """Erstausstattung der Schränke dazulegen, wenn der Raum welche hat und sie noch fehlt."""
    zusatz = raum_zusatz(w.get("raum"))
    if not zusatz or any(str(d.get("id", "")).startswith("raum_") for d in w.get("dinge", [])):
        return w
    neu = [dict(neues_ding(i["art"]), id=f"raum_{k}", fach=i["fach"]) for k, i in enumerate(zusatz["inhalt"])]
    return dict(w, dinge=w.get("dinge", []) + neu)


START_FREI = 0.22                                                                   # m um Momos Startplatz bleiben frei


def _frei(pos, mass):
    """Gegenstand so weit wegschieben, dass Momos Startplatz (Ursprung) frei bleibt. Sonst steht er beim Start und nach
    jedem Aufstellen halb auf dem Gegenstand und fällt sofort."""
    radius = 0.5 * math.hypot(mass.get("laenge", mass.get("durchmesser", 0.1)), mass.get("breite", mass.get("durchmesser", 0.1)))
    abstand = math.hypot(*pos)
    if abstand >= radius + START_FREI:
        return pos
    richtung = (pos[0] / abstand, pos[1] / abstand) if abstand > 1e-6 else (1.0, 0.0)
    return [round(richtung[0] * (radius + START_FREI), 3), round(richtung[1] * (radius + START_FREI), 3)]


BODEN_ARTEN = ("teppich", "rasen", "weg", "pfuetze")                                # liegen flach, dürfen überall hin


def _boden_unter(pos, mass, feld):
    """Im Gelände: höchste Stelle des Höhenfelds unter dem Gegenstand (m), dort steht er auf, statt im Hügel zu stecken."""
    z, x0, y0, r = feld
    radius = 0.5 * math.hypot(mass.get("laenge", mass.get("durchmesser", 0.1)), mass.get("breite", mass.get("durchmesser", 0.1)))
    i0, i1 = max(0, int((pos[0] - radius - x0) / r)), min(z.shape[1] - 1, int(math.ceil((pos[0] + radius - x0) / r)))
    j0, j1 = max(0, int((pos[1] - radius - y0) / r)), min(z.shape[0] - 1, int(math.ceil((pos[1] + radius - y0) / r)))
    if i0 > i1 or j0 > j1:
        return 0.0
    return round(float(z[j0:j1 + 1, i0:i1 + 1].max()), 4)


def _ablage_flaeche(pos, mass, feld):
    """Höhe (m) einer ebenen Möbelfläche unter einem Spielzeug (Tisch, Kommode, Regalboden), None auf dem Boden oder wenn die
    Fläche uneben ist oder nicht unter die ganze Grundfläche reicht; dann schiebt _nicht_im_hindernis es wie bisher heraus."""
    z, x0, y0, r = feld
    radius = _radius(mass) * 0.7
    i0, i1 = int((pos[0] - radius - x0) / r), int(math.ceil((pos[0] + radius - x0) / r))
    j0, j1 = int((pos[1] - radius - y0) / r), int(math.ceil((pos[1] + radius - y0) / r))
    if i0 < 0 or j0 < 0 or i1 >= z.shape[1] or j1 >= z.shape[0]:
        return None
    s = z[j0:j1 + 1, i0:i1 + 1]
    hoch, tief = float(s.max()), float(s.min())
    if tief <= 0.03 or hoch - tief > 0.02 or hoch > 1.5:
        return None
    return round(hoch, 4)


def _radius(mass):
    return 0.5 * math.hypot(mass.get("laenge", mass.get("durchmesser", 0.1)), mass.get("breite", mass.get("durchmesser", 0.1)))


def _nicht_in_anderen(pos, mass, belegt, feld):
    """Gegenstände nie ineinander („gegenstände müssen auch andere gegenstände erkennen und dann davor oder
    angelehnt liegen“): überlappt er einen schon gesetzten, auf den nächsten Platz daneben, der frei von Gegenständen, Möbeln
    und Momos Startplatz ist. Kreise um die Grundfläche, 5 mm Luft, damit nichts in der Physik verhakt."""
    r = _radius(mass)

    def frei(x, y):
        if any(math.hypot(x - bx, y - by) < r + br + 0.005 for bx, by, br in belegt):
            return False
        if math.hypot(x, y) < r + START_FREI:
            return False
        return feld is None or _nicht_im_hindernis([x, y], mass, feld) == [x, y]
    if not any(math.hypot(pos[0] - bx, pos[1] - by) < r + br + 0.005 for bx, by, br in belegt):
        return pos
    for ring in np.arange(0.02, 2.01, 0.02):
        for k in range(36):
            w_ = 2 * math.pi * k / 36
            x, y = round(pos[0] + ring * math.cos(w_), 3), round(pos[1] + ring * math.sin(w_), 3)
            if frei(x, y):
                return [x, y]
    return pos


GELAENDE_NEIGUNG_MAX = 15.0                                 # Grad: steiler unter einem Gegenstand ist im Gelände ein Hindernis


def _nicht_im_hindernis(pos, mass, feld, gelaende=False):
    """Gegenstand nie in Sofa, Wand oder Schrank: steht er im Hindernisfeld des Raums, auf den
    nächsten freien Platz schieben (Ringe bis 2 m), sonst stünde er in der Physik in einem Körper und spränge heraus.
    Im Gelände ist der Boden selbst uneben: dort zählt als Hindernis, was unter der Grundfläche höher ansteigt als ein Hang
    Ball schwebte im Park am Schaukelpfosten auf 1 m Höhe)."""
    z, x0, y0, r = feld
    radius = 0.5 * math.hypot(mass.get("laenge", mass.get("durchmesser", 0.1)), mass.get("breite", mass.get("durchmesser", 0.1)))
    hang = 0.05 + 2 * radius * math.tan(math.radians(GELAENDE_NEIGUNG_MAX))

    def frei(x, y):
        i0, i1 = int((x - radius - x0) / r), int(math.ceil((x + radius - x0) / r))
        j0, j1 = int((y - radius - y0) / r), int(math.ceil((y + radius - y0) / r))
        if i0 < 0 or j0 < 0 or i1 >= z.shape[1] or j1 >= z.shape[0]:
            return True                                           # außerhalb der Karte: ebener Boden
        s_ = z[j0:j1 + 1, i0:i1 + 1]
        if gelaende:
            return float(s_.max() - s_.min()) <= hang
        return float(s_.max()) <= 0.03                            # Teppichkante (1 cm) zählt nicht
    if frei(*pos):
        return pos
    for ring in np.arange(0.05, 2.01, 0.05):
        for k in range(24):
            w_ = 2 * math.pi * k / 24
            x, y = pos[0] + ring * math.cos(w_), pos[1] + ring * math.sin(w_)
            if frei(x, y) and math.hypot(x, y) >= radius + START_FREI:
                return [round(x, 3), round(y, 3)]
    return pos


def speichern(w):
    w = pruefen(w)
    tmp = DATEI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(w, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATEI)
    return w


def neues_ding(art, pos=(0.7, 0.0)):
    if art not in ARTEN:
        raise ValueError(f"unbekannter Gegenstand {art}")
    return {"id": uuid.uuid4().hex[:8], "art": art, "mass": dict(ARTEN[art][1]), "pos": list(pos), "drehung": 0.0,
            "farbe": ARTEN[art][2]}


def form(d):
    """Geometrie eines Gegenstands für MuJoCo und den Browser: typ, halbe Maße, Mitte (Welt), Drehung (Quaternion w x y z)."""
    typ, halb, mitte, q = _form(d)
    return typ, halb, [mitte[0], mitte[1], mitte[2] + d.get("boden", 0.0)], q


def _form(d):
    m, art = d["mass"], d["art"]
    gier = math.radians(d.get("drehung", 0.0))
    q_gier = np.array([math.cos(gier / 2), 0, 0, math.sin(gier / 2)])
    x, y = d["pos"]
    if art in QUADER:
        return "box", [m["laenge"] / 2, m["breite"] / 2, m["hoehe"] / 2], [x, y, m["hoehe"] / 2], q_gier
    if art == "ball":
        r = m["durchmesser"] / 2
        return "sphere", [r, r, r], [x, y, r], q_gier
    if art == "becher":                                       # stehende Kapsel (Hülle), Bild ist ein Becher
        r = m["durchmesser"] / 2
        return "capsule", [r, max(m["hoehe"] / 2 - r, 0.0), r], [x, y, m["hoehe"] / 2], q_gier
    if art in ("stange", "kabel", "stift"):
        r = m["durchmesser"] / 2
        q_liegen = np.array([math.cos(math.pi / 4), 0, math.sin(math.pi / 4), 0])       # Achse z → x (liegt quer vor Momo)
        return "capsule", [r, m["laenge"] / 2, r], [x, y, r], _qmul(q_gier, q_liegen)
    if art == "rampe":                                     # Keil ohne Anfangskante, steigt in Blickrichtung (+x) an; laenge = Schräge
        lauf, hoch = keil(m)
        return "keil", [lauf / 2, m["breite"] / 2, hoch / 2], [x, y, hoch / 2], q_gier
    if art == "baum":                                        # stehende Kapsel, Krone nur im Bild
        r = m["durchmesser"] / 2
        return "capsule", [r, max(m["hoehe"] / 2 - r, 0.0), r], [x, y, m["hoehe"] / 2], q_gier
    if art in HOEHENFELD:                                   # Höhenfeld, Rand bündig mit dem Boden
        h = huegel_hoehe(m) if art == "huegel" else m["hoehe"]
        return "hfield", [m["laenge"] / 2, m["breite"] / 2, h / 2], [x, y, 0.0], q_gier
    if art == "ring":                                        # Hülle; die Physik nimmt teile() (8 Kapseln)
        r = m["durchmesser"] / 2
        return "teile", [r, r, ring_dicke(m) / 2], [x, y, ring_dicke(m) / 2], q_gier
    if art == "kegel":                                       # Hülle; die Physik nimmt teile() (3 Kapseln)
        r = m["durchmesser"] / 2
        return "teile", [r, r, m["hoehe"] / 2], [x, y, m["hoehe"] / 2], q_gier
    if art in ("stuhl", "tisch", "bank") + ABLAGEN:          # Hülle (für Auswahl und Abstand); die Physik nimmt moebel_teile()
        return "moebel", [m["laenge"] / 2, m["breite"] / 2, m["hoehe"] / 2], [x, y, m["hoehe"] / 2], q_gier
    raise ValueError(art)


def ring_dicke(m):
    return min(m["dicke"], m["durchmesser"] / 3)


def teile(d):
    """Ring und Kegel als Kapseln im Gegenstand-System: [(Mitte, Radius, halbe Länge, Quaternion)], Ursprung am Boden.
    Ring: 8 liegende Kapseln auf dem Mittelkreis, je eine Sehne lang. Kegel: 3 stehende Kapseln r = Ø/2, Ø/3, Ø/6,
    unten eine Kugel (halbe Länge 0, MuJoCo-Typ sphere), Spitze bündig mit der Höhe (Bezug 12 cm hoch, Fuß Ø 6 cm)."""
    m = d["mass"]
    if d["art"] == "ring":
        r = ring_dicke(m) / 2
        R = m["durchmesser"] / 2 - r                                            # Mittelkreis
        halb = R * math.sin(math.pi / 8)                                        # halbe Sehne
        aus = []
        for k in range(8):
            a = (k + 0.5) * math.pi / 4                                         # Mitte der Sehne
            q_z = np.array([math.cos(a / 2), 0, 0, math.sin(a / 2)])            # Achse tangential: erst z → x, dann um z drehen
            q_liegen = np.array([math.cos(math.pi / 4), math.sin(math.pi / 4), 0, 0])       # Achse z → y (um x), q_z dreht sie tangential
            c = R * math.cos(math.pi / 8)
            aus.append(([c * math.cos(a), c * math.sin(a), r], r, halb, _qmul(q_z, q_liegen)))
        return aus
    h, r1 = m["hoehe"], m["durchmesser"] / 2
    s = h / 0.12
    q = np.array([1.0, 0, 0, 0])
    return [([0, 0, r1], r1, 0.0, q),
            ([0, 0, 0.07 * s], r1 * 2 / 3, 0.01 * s, q),
            ([0, 0, h - r1 / 3 - 0.005 * s], r1 / 3, 0.005 * s, q)]


def huegel_hoehe(m):
    """Scheitelhöhe so, dass die steilste Stelle des Hügels „grad“ hat (Kosinus-Buckel: Steigung max = h·π/Länge),
    höchstens HUEGEL_MAX_H (dann ist er entsprechend flacher)."""
    return min(math.tan(math.radians(m["grad"])) * min(m["laenge"], m["breite"]) / math.pi, HUEGEL_MAX_H)


def hoehen_feld(d, raster=HOEHENFELD_RASTER):
    """Höhen (m) eines Hügels oder Kiesbeets als Feld [Zeilen y, Spalten x], Zeile 0 bei −y, Rand 0 (bündig mit dem Boden)."""
    m = d["mass"]
    nx, ny = max(int(round(m["laenge"] / raster)) + 1, 4), max(int(round(m["breite"] / raster)) + 1, 4)
    u, v = np.meshgrid(np.linspace(-1, 1, nx), np.linspace(-1, 1, ny))
    if d["art"] == "huegel":
        return huegel_hoehe(m) * (0.5 * (1 + np.cos(np.pi * u))) * (0.5 * (1 + np.cos(np.pi * v)))
    rng = np.random.default_rng(int(str(d.get("id") or "7").encode().hex()[:8], 16))
    z = rng.random((ny, nx))
    for _ in range(2):
        z = (z + np.roll(z, 1, 0) + np.roll(z, -1, 0) + np.roll(z, 1, 1) + np.roll(z, -1, 1)) / 5
    z = (z - z.min()) / max(z.max() - z.min(), 1e-9)
    rand = np.clip((1 - np.maximum(np.abs(u), np.abs(v))) * min(nx, ny) / 4, 0, 1)   # zwei Zellen Übergang zum Boden
    return z * m["hoehe"] * rand


ABLAGEN = ("ablagekiste", "korb", "regal")
# Liegt nach einem Neustart nicht mehr herum: Spielzeug und die alten Ablageorte.
# Hindernisse, Möbel und Böden sind der Aufbau des Raums und bleiben
AUFGERAEUMT = ("ball", "bauklotz", "schaumwuerfel", "ring", "kegel", "wuerfel_gross", "kuscheltier", "spielzeug", "becher", "stift") + ABLAGEN


def aufgeraeumt(w):
    """Welt ohne herumliegendes Spielzeug, für den Start des Studios."""
    return dict(w, dinge=[d for d in w.get("dinge", []) if d.get("art") not in AUFGERAEUMT])
ABLAGE_WAND = 0.01                                          # Brett- und Wanddicke (m)


def ablage_teile(d):
    """Kiste und Korb: Boden und vier Wände, oben offen. Regal: zwei Seiten, Rückwand und drei Böden (unten, Mitte, oben).
    Gegenstand-System: Ursprung am Boden in der Mitte, Teile als (Mitte, halbe Maße)."""
    m, t = d["mass"], ABLAGE_WAND
    l, w, h = m["laenge"] / 2, m["breite"] / 2, m["hoehe"]
    if d["art"] == "regal":
        teile = [((0, sy * (w - t / 2), h / 2), (l, t / 2, h / 2)) for sy in (-1, 1)]
        teile.append(((-l + t / 2, 0, h / 2), (t / 2, w, h / 2)))
        teile += [((0, 0, z), (l, w - t, t / 2)) for z in (t / 2, h / 2, h - t / 2)]
        return teile
    teile = [((0, 0, t / 2), (l, w, t / 2))]
    teile += [((sx * (l - t / 2), 0, h / 2), (t / 2, w, h / 2)) for sx in (-1, 1)]
    teile += [((0, sy * (w - t / 2), h / 2), (l - t, t / 2, h / 2)) for sy in (-1, 1)]
    return teile


def ablage_inhalt(m, d, w):
    """Was liegt gerade in welchem Ablageort (aus der laufenden Physik): {Ablage-id: [Gegenstand-id, …]}."""
    import mujoco
    aus, baelle = {}, 0
    lose = []
    for i, x in enumerate(w.get("dinge", [])):
        if x["art"] == "ball":
            lose.append((x["id"], ball_koerper(baelle))); baelle += 1
        elif x["art"] in LOSE or x["art"] in LOSE_GREIF:
            lose.append((x["id"], f"ding_{i}_{x['art']}"))
    for a in w.get("dinge", []):
        if a["art"] not in ABLAGEN:
            continue
        l, b, h = a["mass"]["laenge"] / 2, a["mass"]["breite"] / 2, a["mass"]["hoehe"]
        g = math.radians(a.get("drehung", 0.0))
        drin = []
        for gid, name in lose:
            bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, name)
            if bid < 0:
                continue
            dx, dy = d.xpos[bid][0] - a["pos"][0], d.xpos[bid][1] - a["pos"][1]
            u, v = dx * math.cos(g) + dy * math.sin(g), -dx * math.sin(g) + dy * math.cos(g)
            if abs(u) < l and abs(v) < b and 0 < d.xpos[bid][2] < h + 0.05:
                drin.append(gid)
        aus[a["id"]] = drin
    return aus


def moebel_teile(d):
    """Stuhl und Tisch als einzelne Quader im Gegenstand-System (Mitte, halbe Maße): vier Beine, Platte bzw. Sitz, beim Stuhl
    die Lehne. Momo kann zwischen den Beinen hindurch und unter dem Tisch durchlaufen (Tisch 72 cm, Momo 49 cm)."""
    if d["art"] in ABLAGEN:
        return ablage_teile(d)
    bank = d["art"] == "bank"                                # Parkbank: Beine 6 × 6 cm, Sitz 4 cm, Lehne 4 cm dick
    m, b = d["mass"], (0.06 if bank else MOEBEL_BEIN) / 2
    l, w, h = m["laenge"] / 2, m["breite"] / 2, m["hoehe"]
    platte = 0.04 if bank else (0.03 if d["art"] == "tisch" else 0.025)
    teile = [((sx * (l - b), sy * (w - b), (h - platte) / 2), (b, b, (h - platte) / 2)) for sx in (-1, 1) for sy in (-1, 1)]
    teile.append(((0, 0, h - platte / 2), (l, w, platte / 2)))
    if d["art"] in ("stuhl", "bank"):                        # Lehne hinten (−x), 40 cm über dem Sitz
        dick = 0.02 if bank else 0.0125
        teile.append(((-l + dick, 0, h + 0.2), (dick, w, 0.2)))
    return teile


def keil(m):
    """Rampe: waagrechte Länge und Höhe des Keils aus Schräge (laenge) und Neigung."""
    a = math.radians(abs(m["neigung"]))
    return m["laenge"] * math.cos(a), max(m["laenge"] * math.sin(a), 0.002)


FUSS_M, FUSS_TEILE = 0.12, 4                                  # weicher Fuß der Rampe: so lang, in so vielen Stücken


def rampen_profil(m):
    """Höhenprofil der Rampe als Punkte (x, z), x von −lauf/2 bis +lauf/2.
    Auf den ersten FUSS_M wächst die Neigung von 0 bis zur vollen Neigung (Parabel), danach gerade mit voller Neigung –
    so stößt die Fußspitze nicht an einem 8°-Knick an. Die Rampe endet dadurch etwas tiefer (tan a · FUSS_M / 2)."""
    lauf, hoch = keil(m)
    a = math.radians(abs(m["neigung"]))
    t, l = math.tan(a), lauf / 2
    f = min(FUSS_M, 0.4 * lauf)
    pkt = [(-l + f * i / FUSS_TEILE, t * (f * i / FUSS_TEILE) ** 2 / (2 * f)) for i in range(FUSS_TEILE + 1)]
    pkt.append((l, max(t * f / 2 + t * (lauf - f), 0.002)))
    return pkt


def keil_teile(m):
    """Konvexe Stücke der Rampe (je ein Prisma zwischen zwei Profilpunkten) – MuJoCo nimmt bei Netzen die konvexe Hülle,
    ein einziges Netz mit weichem Fuß würde wieder zum geraden Keil."""
    b = m["breite"] / 2
    pkt = rampen_profil(m)
    teile = []
    for (x0, z0), (x1, z1) in zip(pkt[:-1], pkt[1:]):
        unten = [(x0, -b, 0), (x0, b, 0), (x1, -b, 0), (x1, b, 0)]
        oben = [(x1, -b, z1), (x1, b, z1)] + ([(x0, -b, z0), (x0, b, z0)] if z0 > 1e-6 else [])
        teile.append(unten + oben)
    return teile


def keil_ecken(m):
    """Sechs Ecken des Keils im Gegenstand-System (Boden z = 0): vorn unten auf dem Boden, hinten unten und oben."""
    lauf, hoch = keil(m)
    l, b = lauf / 2, m["breite"] / 2
    return [(-l, -b, 0), (-l, b, 0), (l, -b, 0), (l, b, 0), (l, -b, hoch), (l, b, hoch)]


def _qmul(a, b):
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return np.array([w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2])


def _hex(h):
    h = h.lstrip("#")
    try:
        return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)] + [1.0]
    except ValueError:
        return [0.6, 0.6, 0.6, 1.0]


def _rumpf_quader(m_basis, koerper):
    """Hüllquader der sichtbaren Teile eines Körpers im Körper-System, aus den Eckpunkten der Netze (2.–98. Perzentil,
    damit einzelne abstehende Teile wie Antennenfüße den Quader nicht aufblasen)."""
    b = m_basis.body(koerper).id
    punkte = []
    for g in range(m_basis.ngeom):
        if m_basis.geom_bodyid[g] != b or m_basis.geom_group[g] not in (1, 2) or m_basis.geom_dataid[g] < 0:
            continue
        i = m_basis.geom_dataid[g]
        v = m_basis.mesh_vert[m_basis.mesh_vertadr[i]:m_basis.mesh_vertadr[i] + m_basis.mesh_vertnum[i]]
        R = np.zeros(9)
        mujoco.mju_quat2Mat(R, m_basis.geom_quat[g])
        punkte.append(v @ R.reshape(3, 3).T + m_basis.geom_pos[g])
    if not punkte:
        return None
    e = np.vstack(punkte)
    lo, hi = np.percentile(e, 2, axis=0), np.percentile(e, 98, axis=0)
    return (lo + hi) / 2, np.maximum((hi - lo) / 2, 0.005)


_RUMPF = {}                                                                         # Körper → Hüllquader (einmal je Modell)


def _rumpf_aus_ablage(basis):
    """Hüllquader aus ausgabe/modell/rumpf_quader.json, wenn das Modell seitdem gleich geblieben ist. Spart beim Start ein
    ganzes Übersetzen des Modells (650 000 Eckpunkte, auf dem Windows-PC rund 4 s)."""
    ordner = os.path.dirname(basis)
    kennung = hashlib.sha1(repr(sorted((n, os.path.getsize(os.path.join(w, n)), int(os.path.getmtime(os.path.join(w, n))))
                                       for w, _, ns in os.walk(ordner) for n in ns if n != "rumpf_quader.json"
                                       and not n.startswith("scene_studio"))).encode()).hexdigest()
    datei = os.path.join(ordner, "rumpf_quader.json")
    try:
        d = json.load(open(datei, encoding="utf-8"))
        if d.get("kennung") == kennung:
            return {k: (np.array(v[0]), np.array(v[1])) for k, v in d["quader"].items()}, datei, kennung
    except (OSError, ValueError, KeyError):
        pass
    return None, datei, kennung


_FELD_CACHE = {}
TEPPICH_EINTAUCHEN = 0.005                                                         # m, wie tief ein Fuß in den Teppich einsinkt


def raum_feld_hoehen(raum, start=None):
    """Höhenkarte eines Raums für die Studio-Physik → (z, x0, y0, raster) oder None. Boden an Momos Start = 0.
    - Tiefer als 5 cm (Türen und Fenster nach draußen, Terrasse 48 cm tiefer) wird Wand: Momo bleibt im Haus.
    - Flaches bis 8 cm (Teppich) behält seine gemessene Höhe (3×3-Median über die Teppichzellen gegen Messrauschen) minus TEPPICH_EINTAUCHEN:
      ein Hindernis, in das die Füße nur ein wenig einsinken. Training (gelaende.py) rechnet gleich.
    - Über 1 m gekappt, höher braucht es für Momo und Spielzeug nicht."""
    # zuerst die im Editor gemessene (gleich der im Training), sonst die von der App beim ersten Besuch gemessene
    s = start_von(raum, start)
    name = s["karte"] if s else RAUM_KARTEN.get(raum)
    sx, sy = (float(s["pos"][0]), float(s["pos"][1])) if s else (0.0, 0.0)
    gel = ist_gelaende(raum, start)
    fach = (raum, s["name"] if s else None)
    if s and not s.get("karte"):                           # Startpunkt ohne Editor-Karte: die App hat dort selbst gemessen
        kandidaten = [os.path.join(pfade.AUSGABE, "hoehenkarten", f"app_{STARTPUNKTE[raum].get('unreal', raum)}_{s['name']}")]
    else:
        kandidaten = ([os.path.join(KARTEN_ORDNER, name)] if name else []) + [os.path.join(pfade.AUSGABE, "hoehenkarten", f"app_{raum}")]
    for basis in kandidaten:
        try:
            schluessel = (basis, os.path.getmtime(basis + ".npy"))
            if _FELD_CACHE.get(fach, (None,))[0] == schluessel:
                return _FELD_CACHE[fach][1]
            z = np.load(basis + ".npy").astype(np.float64)
            with open(basis + ".json", encoding="utf-8") as f:
                meta = json.load(f)
            break
        except (OSError, ValueError):
            continue
    else:
        return None
    x0, _, y0, _ = meta["bereich"]
    if basis.startswith(KARTEN_ORDNER):                    # Karten sind ab dem Raum-Start gemessen: auf den Startpunkt rücken
        x0, y0 = x0 - sx, y0 - sy
    r = float(meta["raster"])
    j0, i0 = round(-y0 / r), round(-x0 / r)
    if not (0 <= j0 < z.shape[0] and 0 <= i0 < z.shape[1]):
        return None
    z = z - float(z[j0, i0])
    if gel:                                                # Hügel und Senken sind der Boden, nichts kappen oder umdeuten
        nb = np.stack([np.roll(z, s_, a_) for a_ in (0, 1) for s_ in (1, -1)])
        z = np.where(z < nb.min(axis=0) - 0.05, nb.min(axis=0), z)   # einzelne Fehlmessungen (Strahl durch die Steg-Fuge) schließen
        _FELD_CACHE[fach] = (schluessel, (z, x0, y0, r))
        return _FELD_CACHE[fach][1]
    z = np.where(z < -0.05, 1.0, z)
    teppich = (z > 0.005) & (z <= 0.08)
    if teppich.any():                                      # echte Höhe, Füße tauchen nur 5 mm ein
        # 3×3-Median nur über Teppichzellen: Wände und Möbelränder daneben dürfen den Teppich nicht anheben
        tz = np.pad(np.where(teppich, z, np.nan), 1, constant_values=np.nan)
        h, b = z.shape
        nachbarn = np.stack([tz[dj:dj + h, di:di + b] for dj in range(3) for di in range(3)])
        with warnings.catch_warnings():                    # Zellen ohne Teppich ringsum sind ganz NaN, werden unten verworfen
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(nachbarn, axis=0)
        z = np.where(teppich, np.maximum(med - TEPPICH_EINTAUCHEN, 0.0), z)
    _FELD_CACHE[fach] = (schluessel, (np.clip(z, 0.0, 1.0), x0, y0, r))
    return _FELD_CACHE[fach][1]


def hat_feld(raum, start=None):
    return raum_feld_hoehen(raum, start) is not None


def app_karte_speichern(d):
    """Höhenkarte, die die Unreal-App selbst gemessen hat ({raum, bereich, raster, form, z: base64 float32}) in
    ausgabe/hoehenkarten/app_<raum>.npy/.json ablegen. → True, wenn neu oder geändert."""
    import base64
    raum = str(d["raum"])
    if raum not in RAEUME:
        raise ValueError("unbekannter Raum")
    ny, nx = (int(v) for v in d["form"])
    z = np.frombuffer(base64.b64decode(d["z"]), dtype="<f4")
    if z.size != ny * nx or not 10 <= nx <= 2000 or not 10 <= ny <= 2000:
        raise ValueError("Form passt nicht zu den Daten")
    z = z.reshape(ny, nx)
    ordner = os.path.join(pfade.AUSGABE, "hoehenkarten")
    os.makedirs(ordner, exist_ok=True)
    start = "".join(c for c in str(d.get("start") or "") if c.isalnum() or c == "_")[:40]
    basis = os.path.join(ordner, f"app_{raum}_{start}" if start else f"app_{raum}")
    try:
        if np.array_equal(np.load(basis + ".npy"), z):
            return False
    except (OSError, ValueError):
        pass
    np.save(basis + ".npy", z)
    meta = dict(raum=raum, start=start or None, basis=d.get("basis"), bereich=[float(v) for v in d["bereich"]], raster=float(d["raster"]), form=[ny, nx],
                quelle=str(d.get("quelle", "App")), hinweis="Höhe in m relativ zu Momos Boden; Zeile = y, Spalte = x")
    with open(basis + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return True


def kollisions_boxen(raum, start=None):
    """Hindernisse der Studio-Physik dieses Raums als Quader für die Ansicht „Kollisionen zeigen“: je Zeile zusammenhängende
    Zellen gleicher Höhe (2-cm-Stufen) zu einem Quader. → Liste [mx, my, mz, hx, hy, hz] in Studio-Metern."""
    k = raum_feld_hoehen(raum, start)
    if k is None:
        return []
    z, x0, y0, r = k
    tief, stufe = (min(float(z.min()), 0.0), 0.05) if ist_gelaende(raum, start) else (0.0, 0.02)   # Gelände: Säulen ab der tiefsten Stelle
    q = np.round((z - tief) / stufe).astype(int)
    boxen = []
    for j in range(z.shape[0]):
        zeile, i = q[j], 0
        while i < len(zeile):
            if zeile[i] <= 0:
                i += 1
                continue
            e = i
            while e + 1 < len(zeile) and zeile[e + 1] == zeile[i]:
                e += 1
            h = float(z[j, i:e + 1].max()) - tief
            boxen.append([round(x0 + (i + e) * r / 2, 3), round(y0 + j * r, 3), round(tief + h / 2, 3), round((e - i + 1) * r / 2, 3), round(r / 2, 3), round(h / 2, 3)])
            i = e + 1
    return boxen


_ZUSATZ = {}


def raum_zusatz(raum):
    """Angaben neben der Höhenkarte, bisher nur im Trainingsraum (unreal/trainingsraum/karte_bauen.py) → dict oder None:
    grund (Höhen ohne die Quader), koerper (Stufen, Beläge und Schränke mit scharfer Kante, eigener Reibung und
    Weichheit), tempo (Zonen mit vorgegebenem Tempo), faecher und inhalt der Schränke. Raum-Koordinaten, also ohne Verschiebung auf den Startpunkt."""
    name = RAUM_KARTEN.get(raum)
    if not name:
        return None
    basis = os.path.join(KARTEN_ORDNER, name)
    try:
        zeit = os.path.getmtime(basis + ".json")
        if _ZUSATZ.get(raum, (None,))[0] != zeit:
            with open(basis + ".json", encoding="utf-8") as f:
                meta = json.load(f)
            grund = np.load(os.path.join(KARTEN_ORDNER, meta["grund"] + ".npy")).astype(np.float64) if meta.get("grund") else None
            _ZUSATZ[raum] = (zeit, dict(grund=grund, koerper=meta["koerper"], tempo=meta.get("tempo", []), faecher=meta.get("faecher", []), inhalt=meta.get("inhalt", [])) if meta.get("koerper") else None)
    except (OSError, ValueError, KeyError):
        return None
    return _ZUSATZ[raum][1]


def tempo_zone(w, x, y):
    """Vorgegebenes Tempo (m/s) an Momos Ort in Studio-Metern, None außerhalb der Tempozonen."""
    zusatz = raum_zusatz(w.get("raum"))
    if not zusatz:
        return None
    s = start_von(w["raum"], w.get("start"))
    sx, sy = s["pos"][:2] if s else (0.0, 0.0)
    return next((t["tempo"] for t in zusatz["tempo"] if t["x"][0] <= x + sx < t["x"][1] and t["y"][0] <= y + sy <= t["y"][1]), None)


def raum_feld(spec, raum, reibung, boden=None, start=None):
    k = raum_feld_hoehen(raum, start)
    if k is None:
        return
    z, x0, y0, r = k
    zusatz = raum_zusatz(raum)
    if zusatz:
        s = start_von(raum, start)
        sx, sy, sz = s["pos"] if s else (0.0, 0.0, 0.0)
        if zusatz["grund"] is not None:
            z = zusatz["grund"] - sz
        for t in zusatz["koerper"]:
            g = spec.worldbody.add_geom()
            g.name, g.type, g.size = "raum_" + t["name"], mujoco.mjtGeom.mjGEOM_BOX, t["halb"]
            g.pos = [t["mitte"][0] - sx, t["mitte"][1] - sy, t["mitte"][2] - sz]
            g.contype, g.conaffinity = (int(boden.contype), int(boden.conaffinity)) if boden is not None else (3, 1)
            g.group, g.condim, g.priority = 3, 3, 1              # Vorrang: es gilt die Reibung des Belags, nicht die der Sohle
            g.friction[0] = reibung if t["reibung"] is None else t["reibung"]
            if t["weich"]:
                g.solref = [t["weich"], 1.0]
            g.rgba = [0.5, 0.5, 0.5, 1.0]
    ny, nx = z.shape
    tief = min(float(z.min()), 0.0)
    hoch = max(float(z.max()) - tief, 1e-3)
    hf = spec.add_hfield()
    hf.name, hf.nrow, hf.ncol = "raum_feld", ny, nx
    hf.size = [(nx - 1) * r / 2, (ny - 1) * r / 2, hoch, 0.05]
    hf.userdata = ((z - tief) / hoch).astype(np.float32).ravel().tolist()
    g = spec.worldbody.add_geom()
    g.name, g.type, g.hfieldname = "raum_feld", mujoco.mjtGeom.mjGEOM_HFIELD, hf.name
    g.pos = [x0 + (nx - 1) * r / 2, y0 + (ny - 1) * r / 2, tief]
    # stößt mit allem zusammen, womit der Boden zusammenstößt (Füße, Stoßquader, Ball, Spielzeug); Gruppe 3: unsichtbar
    g.contype, g.conaffinity = (int(boden.contype), int(boden.conaffinity)) if boden is not None else (3, 1)
    g.group, g.condim = 3, 3
    g.friction[0] = reibung
    g.rgba = [0.5, 0.5, 0.5, 1.0]                                        # sichtbar für mj_ray (Kamera, Prüfung); Gruppe 3 zeichnet keiner
    if ist_gelaende(raum, start) and boden is not None:            # ebene Platte bei 0 schnitte Senken ab: unter die tiefste Stelle legen,
        boden.pos = [boden.pos[0], boden.pos[1], tief - 0.01]   # dann fängt sie nur noch, wer über den Kartenrand läuft
        boden.rgba = [0, 0, 0, 0]


def szene(w=None, m_ref=None, ziel=None, grenzen=True):
    """MjSpec der Studio-Szene (Momo + Welt) bauen und als ausgabe/modell/scene_studio.xml ablegen.
    Gibt (spec, welt) zurück; übersetzt wird beim Aufrufer (spec.compile(), ein Durchgang – das Modell hat große Netze).
    m_ref: schon übersetztes Modell mit Momos Körpern, für die Stoß-Quader (sonst einmal die Grundszene übersetzen).
    ziel: anderer Dateiname (Prüfung der Kette baut so eine Studio-Rampe, ohne die Szene des Studios zu überschreiben)."""
    w = pruefen(w if w is not None else lesen(), grenzen)
    basis = pfade.aus("modell", "scene_flat_terrain.xml")
    spec = mujoco.MjSpec.from_file(basis)
    if grenzen:                                            # Grenzen des echten Momo (momo_gelenke.py), nur enger als das Modell
        from . import momo_gelenke
        for name, (lo, hi) in momo_gelenke.grenzen_rad().items():
            j = spec.joint(name)
            if j is None:
                continue
            a, b = (float(x) for x in j.range)
            neu = (max(a, lo), min(b, hi))
            if neu[0] < neu[1]:
                j.range = list(neu)                          # Regler übernehmen sie (inheritrange) wie das Rückenmark
    for g in spec.geoms:
        if g.name == "floor":
            g.friction[0] = w["reibung"]
            g.contype = 3                                  # Bit 1: Füße (wie im Training), Bit 2: Stoßquader Rumpf/Kopf
    boden = next((g for g in spec.geoms if g.name == "floor"), None)
    raum_feld(spec, w.get("raum"), w["reibung"], boden, w.get("start"))
    if True:
        if not all(n in _RUMPF for n in RUMPF_KOERPER + ARM_KOERPER):
            gemerkt, datei, kennung = _rumpf_aus_ablage(basis)
            if gemerkt and all(n in gemerkt for n in RUMPF_KOERPER + ARM_KOERPER):
                _RUMPF.update(gemerkt)
            else:
                m = m_ref if m_ref is not None else mujoco.MjSpec.from_file(basis).compile()
                for name in RUMPF_KOERPER + ARM_KOERPER:
                    q = _rumpf_quader(m, name)
                    if q is not None:
                        _RUMPF[name] = q
                try:
                    with open(datei, "w", encoding="utf-8") as f:
                        json.dump(dict(kennung=kennung, quader={k: [list(map(float, a)), list(map(float, b))] for k, (a, b) in _RUMPF.items()}), f)
                except OSError:
                    pass
        for name, q in _RUMPF.items():
            if spec.body(name) is None:
                continue
            arm = name in ARM_KOERPER
            g = spec.body(name).add_geom()
            g.name = f"studio_stoss_{name}"
            g.type = mujoco.mjtGeom.mjGEOM_BOX
            g.pos, g.size = q[0], (np.asarray(q[1]) * ARM_SCHRUMPF).tolist() if arm else q[1]
            # Bit 2: gegen Boden und Gegenstände, nicht gegen die eigenen Füße; Bit 3: Arme gegen Rumpf und Kopf
            g.group, g.contype, g.conaffinity = 3, 4, (6 if arm else 2)
            if arm:
                g.mass = 0.0                                          # Masse bleibt bei den Netzen (Modell = Waage)
                g.solref = [0.004, 1.0]
                g.solimp = [0.95, 0.99, 0.001, 0.5, 2.0]
                g.margin = 0.008                                      # Gegenkraft beginnt 8 mm vor der Berührung
            g.rgba = [0, 0, 0, 0]
    baelle = 0
    for i, d in enumerate(w["dinge"]):
        typ, halb, mitte, quat = form(d)
        if d["art"] == "ball":
            # Ball rollt wie im Training: eigener Körper mit freiem Gelenk, hinter Momo angelegt (dessen
            # Gelenk-Indizes bleiben). Der erste heißt „ball“: so findet ihn der Läufer für die Ball-Beobachtung (Stufe 22).
            b = spec.worldbody.add_body(name=ball_koerper(baelle), pos=mitte)
            b.add_freejoint(name=f"{ball_koerper(baelle)}_frei")
            g = b.add_geom(name=f"ding_{i}_ball", type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[halb[0], 0, 0], mass=ball_masse(d["mass"]["durchmesser"]))
            g.rgba, g.contype, g.conaffinity, g.group, g.condim = _hex(d["farbe"]), 3, 3, 0, 3
            g.friction = [w["reibung"], 0.01, 0.0001]
            for key in spec.keys:                           # Keyframes um Lage und Geschwindigkeit des Balls verlängern
                key.qpos = list(key.qpos) + list(mitte) + [1.0, 0.0, 0.0, 0.0]
                if len(key.qvel):
                    key.qvel = list(key.qvel) + [0.0] * 6
            baelle += 1
            continue
        if d["art"] in LOSE:                                # rollt: eigener Körper mit freiem Gelenk und vier Rädern
            name = f"ding_{i}_{d['art']}"
            b = spec.worldbody.add_body(name=name, pos=mitte, quat=quat)
            b.add_freejoint(name=f"{name}_frei")
            (pa, ha), raeder = auto_teile(d["mass"])
            g = b.add_geom(name=f"{name}_aufbau", type=mujoco.mjtGeom.mjGEOM_BOX, size=list(ha), pos=pa,
                           mass=GREIFBAR[d["art"]] - len(raeder) * AUTO_RAD_MASSE)
            g.rgba, g.contype, g.conaffinity, g.group, g.condim = _hex(d["farbe"]), 3, 3, 0, 3
            g.friction = [w["reibung"]] + AUTO_ROLL
            for j, (pr, rr) in enumerate(raeder):
                rad = b.add_body(name=f"{name}_rad_{j}", pos=pr)
                rad.add_joint(name=f"{name}_rad_{j}", type=mujoco.mjtJoint.mjJNT_HINGE, axis=[0, 1, 0])
                gr = rad.add_geom(name=f"{name}_rad_{j}", type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[rr, 0, 0], mass=AUTO_RAD_MASSE)
                gr.rgba, gr.contype, gr.conaffinity, gr.group, gr.condim = [0.13, 0.15, 0.16, 1], 3, 3, 0, 3
                gr.friction = [w["reibung"]] + AUTO_ROLL
            for key in spec.keys:
                key.qpos = list(key.qpos) + list(mitte) + [float(x) for x in quat] + [0.0] * len(raeder)
                if len(key.qvel):
                    key.qvel = list(key.qvel) + [0.0] * (6 + len(raeder))
            continue
        if d["art"] in LOSE_GREIF and typ in ("box", "sphere", "capsule", "teile"):
            name = f"ding_{i}_{d['art']}"
            b = spec.worldbody.add_body(name=name, pos=mitte, quat=quat)
            b.add_freejoint(name=f"{name}_frei")
            stuecke = teile(d) if typ == "teile" else [None]
            for j, st in enumerate(stuecke):
                g = b.add_geom(name=f"{name}_{j}")
                if st is None:
                    g.type = {"box": mujoco.mjtGeom.mjGEOM_BOX, "sphere": mujoco.mjtGeom.mjGEOM_SPHERE, "capsule": mujoco.mjtGeom.mjGEOM_CAPSULE}[typ]
                    g.size = halb if typ == "box" else ([halb[0], 0, 0] if typ == "sphere" else [halb[0], halb[1], 0])
                else:
                    p_, r_, hl_, qt_ = st                                    # teile() rechnet ab dem Boden, der Körper sitzt in der Mitte
                    g.type = mujoco.mjtGeom.mjGEOM_CAPSULE if hl_ > 0 else mujoco.mjtGeom.mjGEOM_SPHERE
                    g.size, g.pos, g.quat = [r_, hl_, 0], [float(p_[0]), float(p_[1]), float(p_[2]) + d.get("boden", 0.0) - float(mitte[2])], list(qt_)
                g.mass = GREIFBAR[d["art"]] / len(stuecke)
                g.rgba, g.contype, g.conaffinity, g.group, g.condim = _hex(d["farbe"]), 3, 3, 0, 3
                g.friction[0] = w["reibung"]
                if d["art"] in WEICH:
                    g.solref = [WEICH[d["art"]], 1.0]
            for key in spec.keys:
                key.qpos = list(key.qpos) + list(mitte) + [float(x) for x in quat]
                if len(key.qvel):
                    key.qvel = list(key.qvel) + [0.0] * 6
            continue
        if typ == "teile":
            R = np.zeros(9)
            mujoco.mju_quat2Mat(R, quat)
            for j, (p, r, hl, qt) in enumerate(teile(d)):
                qw = np.zeros(4)
                mujoco.mju_mulQuat(qw, np.asarray(quat, float), np.asarray(qt, float))
                gj = spec.worldbody.add_geom(name=f"ding_{i}_{d['art']}_{j}", size=[r, hl, 0],
                                             type=mujoco.mjtGeom.mjGEOM_CAPSULE if hl > 0 else mujoco.mjtGeom.mjGEOM_SPHERE, pos=list(np.array(mitte[:2] + [d.get("boden", 0.0)]) + R.reshape(3, 3) @ np.array(p)),
                                             quat=list(qw))
                gj.rgba, gj.contype, gj.conaffinity, gj.group, gj.condim = _hex(d["farbe"]), 3, 0, 0, 3
                gj.friction[0] = w["reibung"]
            continue
        if typ == "moebel":
            for j, (p, h) in enumerate(moebel_teile(d)):
                R = np.zeros(9)
                mujoco.mju_quat2Mat(R, quat)
                gj = spec.worldbody.add_geom(name=f"ding_{i}_{d['art']}_{j}", type=mujoco.mjtGeom.mjGEOM_BOX, size=list(h),
                                             pos=list(np.array(mitte[:2] + [d.get("boden", 0.0)]) + R.reshape(3, 3) @ np.array(p)), quat=quat)
                gj.rgba, gj.contype, gj.conaffinity, gj.group, gj.condim = _hex(d["farbe"]), 3, 0, 0, 3
                gj.friction[0] = w["reibung"]
            continue
        g = spec.worldbody.add_geom()
        g.name = f"ding_{i}_{d['art']}"
        if typ == "hfield":
            z = hoehen_feld(d)
            hoch = max(float(z.max()), 1e-4)
            hf = spec.add_hfield()
            hf.name, hf.nrow, hf.ncol = f"ding_{i}_feld", z.shape[0], z.shape[1]
            hf.size = [halb[0], halb[1], hoch, 0.01]
            hf.userdata = (z / hoch).astype(np.float32).ravel().tolist()
            g.type, g.hfieldname = mujoco.mjtGeom.mjGEOM_HFIELD, hf.name
            g.pos, g.quat = [mitte[0], mitte[1], d.get("boden", 0.0)], quat
        elif typ == "keil":
            stuecke = keil_teile(d["mass"])
            for j, ecken in enumerate(stuecke):
                netz = spec.add_mesh()
                netz.name = f"ding_{i}_keil_{j}"
                netz.uservert = [k for p in ecken for k in p]
                gj = g if j == 0 else spec.worldbody.add_geom()
                if j:
                    gj.name = f"ding_{i}_{d['art']}_{j}"
                gj.type, gj.meshname = mujoco.mjtGeom.mjGEOM_MESH, netz.name
                gj.pos, gj.quat = [mitte[0], mitte[1], d.get("boden", 0.0)], quat
                if j:
                    gj.rgba, gj.contype, gj.conaffinity, gj.group, gj.condim = _hex(d["farbe"]), 3, 0, 0, 3
                    gj.friction[0] = w["reibung"]
        else:
            g.type = {"box": mujoco.mjtGeom.mjGEOM_BOX, "sphere": mujoco.mjtGeom.mjGEOM_SPHERE,
                      "capsule": mujoco.mjtGeom.mjGEOM_CAPSULE}[typ]
            g.size = halb if typ == "box" else ([halb[0], 0, 0] if typ == "sphere" else [halb[0], halb[1], 0])
            g.pos, g.quat = mitte, quat
        g.rgba = _hex(d["farbe"])
        g.contype, g.conaffinity, g.group = 3, 0, 0                   # Bit 1: Füße, Bit 2: Stoßquader Rumpf/Kopf
        g.friction[0] = REIBUNG_FEST.get(d["art"], w["reibung"])
        g.condim = 3
        if d["art"] in WEICH:                                   # gibt nach wie im Training (zufall.weich)
            g.solref = [WEICH[d["art"]], 1.0]
    ziel = ziel or pfade.aus("modell", SZENE)
    tmp = ziel + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("<!-- Erzeugt vom Momo-Studio aus daten/studio_welt.json – nicht von Hand ändern -->\n" + spec.to_xml())
    os.replace(tmp, ziel)
    return spec, w


def ball_koerper(n):
    return "ball" if n == 0 else f"ball_{n + 1}"


def neu_vermessen():
    """Nach einem Modell-Neubau (bauen): Stoß-Quader neu aus dem neuen Modell bestimmen."""
    _RUMPF.clear()


def fuer_browser(w):
    """Gegenstände so, wie der Browser sie zeichnet (Form, Mitte, Drehung, Farbe)."""
    aus, baelle = [], 0
    for i, d in enumerate(pruefen(w)["dinge"]):
        typ, halb, mitte, quat = form(d)
        e = dict(d, typ=typ, halb=[round(x, 5) for x in halb], mitte=[round(x, 5) for x in mitte],
                 quat=[round(float(x), 6) for x in quat], name=ARTEN[d["art"]][0])
        if d["art"] == "ball":                             # rollt: Lage kommt im Bild als Körper mit diesem Namen
            e["koerper"] = ball_koerper(baelle)
            baelle += 1
        elif d["art"] in LOSE or d["art"] in LOSE_GREIF:
            e["koerper"] = f"ding_{i}_{d['art']}"
        if (d["art"] in QUADER and d["art"] not in FLACH and d["mass"]["hoehe"] > UEBERSTEIGBAR_M) or d["art"] in ("bank", "baum"):
            e["hindernis"] = True                          # höher als trainiert: Momo steigt nicht darüber
        if d["art"] == "rampe":
            e["neigung_max"] = RAMPE_MAX_GRAD
        if d["art"] in ABLAGEN:                            # Bild aus denselben Brettern wie die Physik
            e["ablage"] = True
            e["teile"] = [[round(float(v), 4) for v in (*pp, *hh)] for pp, hh in ablage_teile(d)]
        if d["art"] in HOEHENFELD:                         # fürs Bild gröber (höchstens 41 Punkte je Seite)
            z = hoehen_feld(d, max(d["mass"]["laenge"], d["mass"]["breite"]) / 40)
            e["feld"] = {"n": [z.shape[1], z.shape[0]], "z": [round(float(v), 4) for v in z.ravel()]}
        if d["art"] not in TRAINIERT or (d["art"] == "ball" and not BALL_DM[0] - 1e-6 <= d["mass"]["durchmesser"] <= BALL_DM[1] + 1e-6):
            e["untrainiert"] = True
        if d["art"] in GREIFBAR:
            kg = ball_masse(d["mass"]["durchmesser"]) if d["art"] == "ball" else GREIFBAR[d["art"]]
            e["greifbar"] = {"masse_g": round(kg * 1000), "tragbar": kg <= HOECHSTLAST_KG + 1e-9}
        aus.append(e)
    return aus
