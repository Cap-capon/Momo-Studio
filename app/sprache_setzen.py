"""Installer (Windows): Sprache aus dem Installer als Vorgabe für Momo Studio ablegen, nur wenn es noch keine Einstellungen gibt.
Aufruf: python sprache_setzen.py de|en"""
import json
import os
import sys

sprache = (sys.argv[1] if len(sys.argv) > 1 else "en").lower()
ordner = os.environ.get("MOMO_APP_DATEN") or os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Momo Studio")
os.makedirs(ordner, exist_ok=True)
datei = os.path.join(ordner, "einstellungen.json")
if sprache in ("de", "en") and not os.path.exists(datei):
    with open(datei, "w", encoding="utf-8") as f:
        json.dump({"sprache": sprache}, f)
