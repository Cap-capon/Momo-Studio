"""Momo-Studio: Xbox-Controller – dieselbe Belegung wie am echten Momo.

Quelle der Belegung ist 09_code/inbetriebnahme/controller.py (TEILE mit Vorgabe je Taste). Die Datei wird nur gelesen
(ast), nicht importiert: sie zieht Bluetooth- und Gerätecode nach sich. Abweichungen wie am Gerät (einstellungen.json →
„belegung“) stehen im Studio in daten/controller_belegung.json (gleiches Format: Teil → {art, wert}).

Browser (Gamepad-API, „standard mapping“, Xbox-Controller per Bluetooth oder USB):
  Tasten 0 A, 1 B, 2 X, 3 Y, 4 LB, 5 RB, 6 LT, 7 RT, 8 Ansicht, 9 Menü, 10 L3, 11 R3, 12–15 Kreuz hoch/runter/links/rechts,
  16 Xbox-Taste; Achsen 0/1 linker Knüppel, 2/3 rechter Knüppel.
"""
import ast
import json
import os

from .. import pfade

QUELLE = os.path.join(pfade.PROJEKT, "09_code", "inbetriebnahme", "controller.py")
DATEI = pfade.daten("controller_belegung.json")
BROWSER_TASTE = {"A": 0, "B": 1, "X": 2, "Y": 3, "LB": 4, "RB": 5, "LT": 6, "RT": 7, "VW": 8, "MN": 9, "L3": 10, "R3": 11,
                 "DU": 12, "DD": 13, "DL": 14, "DR": 15, "HM": 16}
ARTEN = {"nichts": "Nichts", "pause": "Pause und weiter", "geste": "Geste", "satz": "Satz an Momo", "musik": "Musik",
         "antenne": "Antenne (je weiter gedrückt, desto weiter)"}
_teile = None


def teile():
    """TEILE aus controller.py (Liste von dicts). Fehlt die Datei, die Vorgabe vom 14.11. als Ersatz."""
    global _teile
    if _teile is None:
        try:
            baum = ast.parse(open(QUELLE, encoding="utf-8").read())
            for knoten in baum.body:
                if isinstance(knoten, ast.Assign) and any(getattr(z, "id", "") == "TEILE" for z in knoten.targets):
                    _teile = ast.literal_eval(knoten.value)
                    break
        except (OSError, SyntaxError, ValueError):
            _teile = None
        if not _teile:
            _teile = ERSATZ
    return _teile


# Studio-Belegung: ohne Umschalten. A, B, X, Y = vier Lieblingsgesten, im Studio belegbar,
# gespeichert in daten/controller_belegung.json unter "studio". Die Gerätebelegung oben bleibt, bis sie freigegeben ist.
STUDIO_TASTEN = ("A", "B", "X", "Y")
STUDIO_VORGABE = {"A": "Freuen", "B": "Winken rechts", "X": "Begrüßen", "Y": "Zwinkern"}


def _datei():
    try:
        return json.load(open(DATEI, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def abweichungen():
    return {k: v for k, v in _datei().items() if k != "studio"}


def studio_gesten():
    gespeichert = _datei().get("studio") or {}
    return {t: str(gespeichert.get(t) or STUDIO_VORGABE[t]) for t in STUDIO_TASTEN}


def studio_gesten_speichern(neu):
    d = _datei()
    d["studio"] = {t: str((neu or {}).get(t) or STUDIO_VORGABE[t])[:60] for t in STUDIO_TASTEN}
    with open(DATEI, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    return studio_gesten()


def belegung():
    """Alle Teile mit gültiger Belegung (Vorgabe, überschrieben von daten/controller_belegung.json)."""
    ab = abweichungen()
    aus = []
    for t in teile():
        b = dict(t)
        b["browser"] = BROWSER_TASTE.get(t["teil"])
        if "vorgabe" in t:
            b["belegung"] = ab.get(t["teil"], t["vorgabe"])
            b["geaendert"] = t["teil"] in ab
        aus.append(b)
    return aus


def speichern(neu):
    """neu: Teil → {art, wert}. Nur belegbare Teile, nur bekannte Arten; gleich der Vorgabe = keine Abweichung."""
    vorgabe = {t["teil"]: t["vorgabe"] for t in teile() if "vorgabe" in t}
    ab = {}
    for teil, b in (neu or {}).items():
        if teil not in vorgabe or not isinstance(b, dict) or b.get("art") not in ARTEN:
            continue
        b = {"art": b["art"], "wert": str(b.get("wert") or "")[:120]}
        if b != vorgabe[teil]:
            ab[teil] = b
    if "studio" in _datei():
        ab["studio"] = _datei()["studio"]
    with open(DATEI, "w", encoding="utf-8") as f:
        json.dump(ab, f, ensure_ascii=False, indent=1)
    return belegung()


ERSATZ = [
    {"teil": "LS", "name": "Linker Knüppel", "art": "knueppel", "fest": "Laufen"},
    {"teil": "RS", "name": "Rechter Knüppel", "art": "knueppel", "fest": "Drehen"},
    {"teil": "LT", "name": "LT", "art": "zug", "vorgabe": {"art": "antenne", "wert": ""}},
    {"teil": "RT", "name": "RT", "art": "zug", "vorgabe": {"art": "antenne", "wert": ""}},
    {"teil": "LB", "name": "LB", "art": "taste", "vorgabe": {"art": "geste", "wert": "Freuen"}},
    {"teil": "RB", "name": "RB", "art": "taste", "vorgabe": {"art": "geste", "wert": "Zwinkern"}},
    {"teil": "A", "name": "A", "art": "taste", "vorgabe": {"art": "pause", "wert": ""}},
    {"teil": "B", "name": "B", "art": "taste", "vorgabe": {"art": "satz", "wert": "Momo, erzähl einen Witz"}},
    {"teil": "X", "name": "X", "art": "taste", "vorgabe": {"art": "satz", "wert": "Momo, spiel Musik"}},
    {"teil": "Y", "name": "Y", "art": "taste", "vorgabe": {"art": "musik", "wert": "stopp"}},
]
