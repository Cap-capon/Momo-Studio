"""Momo-Studio: Prüfbericht, Wiegungen, Eingabedateien und Hintergrund-Aufträge (bauen, prüfen)."""
import os
import re
import subprocess
import sys
import threading
import time

import yaml

from .. import pfade

DATEIEN = ["daten/wiegen.yaml", "daten/druckteile.yaml", "daten/kaufteile.yaml", "daten/druck_abweichungen.yaml",
           "konfig.yaml", "daten/studio_server.json"]


def pruefbericht():
    p = pfade.aus("pruefbericht.md")
    if not os.path.exists(p):
        return dict(da=False, zeilen=[], bestanden=None, stand="")
    text = open(p, encoding="utf-8").read()
    zeilen = []
    for z in text.splitlines():
        m = re.match(r"\|\s*(✅|⚠️|❌)\s*\|\s*(.+?)\s*\|\s*(.*?)\s*\|$", z)
        if m:
            zeilen.append(dict(ampel={"✅": "gut", "⚠️": "warn", "❌": "krit"}[m.group(1)], pruefung=m.group(2), ergebnis=m.group(3)))
    stand = re.search(r"^Stand (.+)$", text, re.M)
    return dict(da=True, zeilen=zeilen, bestanden="**Bestanden**" in text, stand=stand.group(1) if stand else "",
                geaendert=os.path.getmtime(p))


def massen():
    p = pfade.aus("momo_massen.yaml")
    if not os.path.exists(p):
        return dict(da=False)
    d = yaml.safe_load(open(p, encoding="utf-8"))
    w = []
    for k, v in (d.get("wiegungen") or {}).items():
        w.append(dict(nr=k, name=v.get("name", ""), waage=v.get("waage_g"), rechnung=v.get("rechnung_g"),
                      abweichung=v.get("abweichung_prozent"), abgleich=v.get("abgleich"), nach=v.get("nach_abgleich_g"),
                      annahme=v.get("annahme", "")))
    g = d.get("gesamt") or {}
    return dict(da=True, stand=d.get("stand"), masse_kg=g.get("masse_kg"), masse_vor_kg=g.get("masse_vor_abgleich_kg"),
                wiegungen=w, materialien={k: dict(fluss=v.get("fluss"), dichte=v.get("dichte_g_cm3")) for k, v in (d.get("materialien") or {}).items()})


def kennzahlen():
    """Masse, Schwerpunkt vor Fußmitte und Höhe für die Kopfzeile (aus Prüfbericht und Massenbericht)."""
    k = dict(masse_kg=None, schwerpunkt_mm=None, hoehe_mm=None, bestanden=None)
    m = massen()
    if m.get("da"):
        k["masse_kg"] = m["masse_kg"]
    pb = pruefbericht()
    k["bestanden"] = pb["bestanden"]
    for z in pb["zeilen"]:
        if "Schwerpunkt Grundhaltung" in z["pruefung"]:
            x = re.search(r"x ([+−-]?[\d.]+) mm", z["ergebnis"])
            h = re.search(r"Höhe (\d+) mm", z["ergebnis"])
            k["schwerpunkt_mm"] = float(x.group(1).replace("−", "-")) if x else None
            k["hoehe_mm"] = int(h.group(1)) if h else None
    return k


def _pfad(name):
    return pfade.konfig() if name == "konfig.yaml" else os.path.join(pfade.ZWILLING, name)


def datei_lesen(name):
    if name not in DATEIEN:
        raise ValueError("Datei nicht freigegeben")
    p = _pfad(name)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""


ORDNER = re.compile(r"^~?[A-Za-z0-9_./-]{1,200}$")


def server_pruefen(liste):
    """studio_server.json vor dem Speichern prüfen: nur Rechnernamen/IP als ssh-Ziel, keine ssh-Optionen,
    Ordner ohne „..“, Leerzeichen und führendes „-“; „app“-Einträge kommen nur aus den Einstellungen, nie aus der Datei."""
    from . import einstellungen as E
    if not isinstance(liste, list):
        raise ValueError("studio_server.json muss eine Liste von Rechnern sein")
    for s in liste:
        if not isinstance(s, dict) or not isinstance(s.get("name"), str) or not re.fullmatch(r"[\w .-]{1,40}", s["name"]):
            raise ValueError("Jeder Rechner braucht einen Namen (1–40 Zeichen)")
        if "app" in s:
            raise ValueError(f"{s['name']}: Verbindungen der App lassen sich nur unter „Verbinden“ einrichten")
        ssh = s.get("ssh")
        if ssh is not None and ssh != "wsl":
            E.ziel_pruefen(ssh)
        for feld in ("ordner", "studio_ordner"):          # ordner: Momo-Ordner; studio_ordner: Studio-Kopie, wenn sie woanders liegen soll
            ordner = s.get(feld)
            if ordner is not None and (not isinstance(ordner, str) or not ORDNER.fullmatch(ordner) or ordner.startswith("-")
                                     or ".." in ordner.split("/")):
                raise ValueError(f"{s['name']}: Ordner ungültig (erlaubt: Buchstaben, Ziffern, _ . / -, kein „..“)")
    return liste


def datei_schreiben(name, text):
    """Speichern nach Prüfung (YAML/JSON lesbar); die vorige Fassung bleibt als .bak daneben."""
    if name not in DATEIEN:
        raise ValueError("Datei nicht freigegeben")
    if name.endswith(".json"):
        import json
        inhalt = json.loads(text)
        if name == "daten/studio_server.json":
            server_pruefen(inhalt)
    else:
        yaml.safe_load(text)
    p = _pfad(name)
    if os.path.exists(p):
        os.replace(p, p + ".bak")
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


class Auftrag:
    """Ein Hintergrund-Auftrag (Unterprozess) mit gesammelter Ausgabe; immer nur einer gleichzeitig je Art."""

    def __init__(self, name, args, cwd=None, danach=None):
        self.name, self.args, self.cwd, self.danach = name, args, cwd, danach
        self.zeilen, self.ende, self.rc, self.start = [], None, None, time.time()
        self.p = subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                                  env=dict(os.environ, PYTHONUNBUFFERED="1"))
        threading.Thread(target=self._lesen, daemon=True).start()

    def _lesen(self):
        for z in self.p.stdout:
            self.zeilen.append(z.rstrip("\n"))
            del self.zeilen[:-2000]
        self.rc = self.p.wait()
        self.ende = time.time()
        if self.danach:
            try:
                self.danach(self.rc)
            except Exception as e:                                      # Folgeschritt darf den Auftrag nicht verlieren
                self.zeilen.append(f"Folgeschritt fehlgeschlagen: {e}")

    def stand(self, ab=0):
        return dict(name=self.name, laeuft=self.ende is None, rc=self.rc, zeilen=self.zeilen[ab:], n=len(self.zeilen),
                    dauer=round((self.ende or time.time()) - self.start))


def befehl(art):
    """Zwillings-Befehl im selben Container starten (bauen, pruefen, bauen+pruefen)."""
    folge = {"bauen": ["bauen"], "pruefen": ["pruefen"], "bauen_pruefen": ["bauen", "pruefen"]}[art]
    skript = " && ".join(f"{sys.executable} -m momo_zwilling.befehl {b}" for b in folge)
    return ["bash", "-c", skript]
