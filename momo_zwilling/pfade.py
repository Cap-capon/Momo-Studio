"""Pfade. Projektordner = zwei Ebenen über 09_code/zwilling, im Docker-Container /projekt."""
import os

ZWILLING = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJEKT = os.environ.get("MOMO_PROJEKT", os.path.join(ZWILLING, "projekt") if os.path.isdir(os.path.join(ZWILLING, "projekt"))
                         else os.path.abspath(os.path.join(ZWILLING, "..", "..")))   # GitHub-Paket: projekt/ daneben
EXTERN = os.environ.get("MOMO_EXTERN", os.path.join(ZWILLING, "extern"))
AUSGABE = os.environ.get("MOMO_AUSGABE", os.path.join(ZWILLING, "ausgabe"))
CACHE = os.path.join(AUSGABE, "cache")

DRUCK = os.path.join(PROJEKT, "02_assets", "3ddruck - Dateien")
EIGENE = os.environ.get("MOMO_TEILE") or os.path.join(DRUCK, "unsere Eigenen Teile")
DRUCK_3MF = os.environ.get("MOMO_DRUCKPROFIL") or os.path.join(DRUCK, "druckpakete", "export", "Momo_alle_Teile.3mf")
GESTEN = os.environ.get("MOMO_GESTEN") or os.path.join(PROJEKT, "05_mockups", "quelle", "animation")
GESTEN_PY = os.path.join(GESTEN, "gesten.py")
GESTEN_JSON = os.path.join(GESTEN, "gesten.json")
ARM_KAUFTEILE = os.path.join(ZWILLING, "quelle_netze", "arme_kaufteile")

ODM = os.path.join(EXTERN, "Open_Duck_Mini")
URDF_DIR = os.path.join(ODM, "mini_bdx", "robots", "open_duck_mini_v2")
PLAYGROUND = os.path.join(EXTERN, "Open_Duck_Playground")
MJCF_ORIGINAL = os.path.join(PLAYGROUND, "playground", "open_duck_mini_v2", "xmls", "open_duck_mini_v2.xml")
MJCF_ASSETS = os.path.join(PLAYGROUND, "playground", "open_duck_mini_v2", "xmls", "assets")

DATEN = os.path.join(ZWILLING, "daten")


def daten(name):
    return os.path.join(DATEN, name)


def konfig():
    """konfig.yaml: die eigene in daten/ (legt momo_zwilling.sh bei eigenem Datenordner an), sonst die mitgelieferte."""
    eigene = daten("konfig.yaml")
    return eigene if os.path.isfile(eigene) else os.path.join(ZWILLING, "konfig.yaml")


def aus(*teile):
    p = os.path.join(AUSGABE, *teile)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def pruefe():
    """Fehlende Eingänge mit verständlicher Meldung."""
    fehlt = [p for p in (EIGENE, DRUCK_3MF, URDF_DIR, MJCF_ORIGINAL) if not os.path.exists(p)]
    if fehlt:
        raise SystemExit("Fehlt:\n  " + "\n  ".join(fehlt) +
                         "\nProjektordner: MOMO_PROJEKT, Original-Repos: werkzeug/extern_holen.sh bzw. Docker-Image.")
