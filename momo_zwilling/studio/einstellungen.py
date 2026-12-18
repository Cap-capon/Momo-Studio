"""Momo-Studio-App: Einstellungen des Nutzers (Sprache, Grafik, Steuerung, verbundene Momos, Erststart erledigt).

Liegt im Benutzerordner der App, nicht im Programmordner (Updates überschreiben nichts):
  Windows %APPDATA%\\Momo Studio · macOS ~/Library/Application Support/Momo Studio · Linux ~/.config/momo-studio
MOMO_APP_DATEN setzt einen anderen Ordner (Tests, tragbare Installation). Passwörter stehen hier nie.
"""
import copy
import re
import json
import locale
import os
import platform
import threading

SPRACHEN = ("de", "en")                                     # nur Deutsch und Englisch
GRAFIK = ("auto", "niedrig", "mittel", "hoch", "episch")
DLSS = ("auto", "aus", "dlaa", "qualitaet", "leistung")   # auto: DLSS Qualität auf RTX-Karten, sonst TSR
AUFLOESUNG = ("bildschirm", "1k", "2k", "4k")          # Renderauflösung für OBS-Aufnahmen, gilt ab dem nächsten Studiostart
RAYTRACING = ("auto", "an", "aus")                          # auto: an, aus solange ein Training auf diesem Rechner läuft
VERBINDUNG = ("ssh", "tailscale")
_SPERRE = threading.Lock()
# Adresse und Benutzer gehen an ssh. Nur Hostname/IP bzw. Benutzername, nie mit „-“ am Anfang (sonst ssh-Option)
ADRESSE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.:%_\[\]-]{0,252}$")
BENUTZER = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}$")


def ordner():
    o = os.environ.get("MOMO_APP_DATEN")
    if not o:
        s = platform.system()
        if s == "Windows":
            o = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Momo Studio")
        elif s == "Darwin":
            o = os.path.expanduser("~/Library/Application Support/Momo Studio")
        else:
            o = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "momo-studio")
    os.makedirs(o, exist_ok=True)
    return o


def datei():
    return os.path.join(ordner(), "einstellungen.json")


def systemsprache():
    """Sprache des Betriebssystems, falls Deutsch, sonst Englisch (Plan 2.: Vorgabe Systemsprache, Rückfall Englisch)."""
    for k in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        if os.environ.get(k):
            return "de" if os.environ[k].lower().startswith("de") else "en"
    try:
        if platform.system() == "Windows":
            import ctypes
            return "de" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x07 else "en"
        return "de" if (locale.getlocale()[0] or "").lower().startswith("de") else "en"
    except (ValueError, AttributeError, OSError):
        return "en"


def vorgabe():
    return dict(
        version=1,
        sprache=systemsprache(),
        erststart_fertig=False,
        grafik=dict(stufe="auto", erkannt=None, raytracing="auto", dlss="auto", zwischenbilder=False, servoton=False),  # erkannt: setzt die Unreal-App nach ihrem Leistungstest
        fenster=dict(vollbild=False, aufloesung="bildschirm"),  # Vollbild oder Fenster, F11 schaltet um; aufloesung für OBS-Aufnahmen 1k/2k/4k
        steuerung=dict(controller="auto", knueppel_tausch=False, empfindlichkeit=1.0, hinweise=True),
        momos=[],                                            # [{name, adresse, art: ssh|tailscale, benutzer, schluessel, gehaertet}]
        aktiver_momo=None,
        trainingsrechner=[],                                 # wie momos, plus karte/umgebungen aus system.trainingsrechner
        training=dict(ort="hier", rechner=None),             # Vorgabe dieser Rechner, SSH-Rechner optional
    )


def lesen():
    with _SPERRE:
        try:
            d = json.load(open(datei(), encoding="utf-8"))
        except (OSError, ValueError):
            return vorgabe()
    v = vorgabe()
    for k, wert in v.items():                               # neue Schlüssel nach Updates ergänzen
        if isinstance(wert, dict):
            d[k] = {**wert, **(d.get(k) or {})}
        else:
            d.setdefault(k, wert)
    return d


def _schreiben(d):
    with _SPERRE:
        tmp = datei() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, datei())


def pruefen(d):
    if d.get("sprache") not in SPRACHEN:
        raise ValueError(f"Sprache unbekannt: {d.get('sprache')} (möglich: {', '.join(SPRACHEN)})")
    if d["grafik"].get("stufe") not in GRAFIK:
        raise ValueError(f"Grafikstufe unbekannt: {d['grafik'].get('stufe')}")
    if d["grafik"].get("raytracing", "auto") not in RAYTRACING:
        raise ValueError(f"Raytracing: {', '.join(RAYTRACING)}")
    if d["grafik"].get("dlss", "auto") not in DLSS:
        raise ValueError(f"DLSS: {', '.join(DLSS)}")
    if not isinstance(d["grafik"].get("zwischenbilder", False), bool):
        raise ValueError("Zwischenbilder: an oder aus")
    if not isinstance(d["grafik"].get("servoton", False), bool):
        raise ValueError("Servo-Ton: an oder aus")
    if d["fenster"].get("aufloesung", "bildschirm") not in AUFLOESUNG:
        raise ValueError(f"Auflösung: {', '.join(AUFLOESUNG)}")
    if d["training"].get("ort") not in ("hier", "fern"):
        raise ValueError("Trainingsort: hier oder fern")
    e = d["steuerung"].get("empfindlichkeit", 1.0)
    if not isinstance(e, (int, float)) or not 0.3 <= e <= 2.0:
        raise ValueError("Empfindlichkeit zwischen 0,3 und 2,0")
    for m in d.get("momos", []) + d.get("trainingsrechner", []):
        if m.get("art") not in VERBINDUNG or not m.get("name") or not m.get("adresse"):
            raise ValueError("Momo braucht name, adresse und art (ssh oder tailscale)")
        ziel_pruefen(m["adresse"], m.get("benutzer") or "momo", m.get("port") or 22)
        if "passwort" in m:
            raise ValueError("Passwörter werden nicht gespeichert")


def ziel_pruefen(adresse, benutzer="momo", port=22):
    """Adresse, Benutzer und Port für ssh prüfen. Wirft ValueError mit verständlichem Text."""
    if not isinstance(adresse, str) or not ADRESSE.match(adresse):
        raise ValueError(f"Ungültige Adresse: {adresse!r} (erlaubt: Rechnername oder IP-Adresse)")
    if not isinstance(benutzer, str) or not BENUTZER.match(benutzer):
        raise ValueError(f"Ungültiger Benutzername: {benutzer!r}")
    try:
        p = int(port)
    except (TypeError, ValueError):
        raise ValueError(f"Ungültiger Port: {port!r}") from None
    if not 1 <= p <= 65535:
        raise ValueError(f"Ungültiger Port: {port!r}")
    return adresse, benutzer, p


def aendern(teil):
    """Teilweise ändern ({"sprache": "en"} oder {"grafik": {"stufe": "hoch"}}), prüfen, speichern, ganze Einstellungen zurück."""
    d = lesen()
    neu = copy.deepcopy(d)
    for k, wert in (teil or {}).items():
        if k not in neu:
            raise ValueError(f"unbekannte Einstellung: {k}")
        if k in ("momos", "trainingsrechner"):             # nur über verbinden.einrichten/eintragen (mit Prüfung)
            raise ValueError(f"{k} lässt sich nur über „Verbinden“ ändern")
        if isinstance(neu[k], dict) and isinstance(wert, dict):
            neu[k].update(wert)
        else:
            neu[k] = wert
    pruefen(neu)
    _schreiben(neu)
    return neu


def momo_merken(eintrag, liste="momos"):
    """Momo (oder Trainingsrechner) eintragen oder ersetzen (gleicher Name), als aktiv setzen."""
    d = lesen()
    d[liste] = [m for m in d[liste] if m["name"] != eintrag["name"]] + [eintrag]
    if liste == "momos":
        d["aktiver_momo"] = eintrag["name"]
    pruefen(d)
    _schreiben(d)
    return d
