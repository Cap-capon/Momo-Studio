"""Momos echte Gelenke im Studio: Gelenk-Datei vom Jetson holen, Grenzen in den Zwilling, Live-Spiegel beim Einrichten.

 (Abschnitt „Studio und Training“). Angelernt wird im
Dashboard des Jetson (Seite /gelenke), das Studio zeigt mit.

- Gelenk-Datei: /opt/momo/momo_gelenke.json auf dem Jetson (Format 09_code/rueckenmark/gelenke.py, art "momo_gelenke",
  version 1). Das Studio holt sie über SSH nach daten/momo_gelenke.json und baut den Zwilling mit grenze_grad je Gelenk
  (welt.szene, nur enger als das Modell, nie weiter). Gelenkgrad 0 = Bauplan-Nullhaltung = qpos 0 im Modell.
- Live-Spiegel: Solange der Assistent im Dashboard offen ist, liefert der Jetson die Gelenkgrade mit 4 Hz. Die Dashboard-
  Seite /gelenke.json braucht eine Anmeldung im Browser; das Studio liest darum über SSH die Datei LIVE (gleicher Inhalt
  wie das Feld „gelenk“, eine JSON-Zeile), die der Assistent schreibt, solange er offen ist.
- SSH: aktiver Momo aus den App-Einstellungen (App-Schlüssel, verbinden.ssh_befehl), sonst MOMO_SSH_ZIEL bzw. „momo“
  aus der ssh-Konfiguration des Rechners (Browser-Studio am Mac).
"""
import json
import math
import os
import subprocess
import threading
import time

from .. import pfade

DATEI = pfade.daten("momo_gelenke.json")
QUELLE = "/opt/momo/momo_gelenke.json"
LIVE = "/run/momo/gelenke_live.json"            # schreibt der Assistent (gelenke_werkstatt.py), solange er offen ist
DASHBOARD_PORT = 8080
SPIEGEL_TAKT = 0.25                             # s, wie das Dashboard (4 Hz)
SPIEGEL_STILL_S = 10.0                          # so lange ohne neue Werte: Spiegel geht von selbst aus
ART, VERSION = "momo_gelenke", 1

# Namen der Gelenk-Datei (gelenke.BAUPLAN) → Gelenke im Modell. Beine, Hals und Kopf heißen gleich.
MODELL_NAME = {"antenne_l": "left_antenna", "antenne_r": "right_antenna",
               **{f"arm_{s}_{i + 1}": f"{seite}_{n}" for s, seite in (("l", "left"), ("r", "right"))
                  for i, n in enumerate(("shoulder_pitch", "shoulder_roll", "elbow", "wrist_roll", "gripper"))}}


def modell_name(n):
    return MODELL_NAME.get(n, n)


def _pruefen(d):
    if not isinstance(d, dict) or d.get("art") != ART or d.get("version") != VERSION or not isinstance(d.get("gelenke"), dict):
        raise ValueError("keine Gelenk-Datei von Momo (art momo_gelenke, Version 1)")
    for n, g in d["gelenke"].items():
        gr = (g or {}).get("grenze_grad")
        if gr is not None and not (isinstance(gr, list) and len(gr) == 2 and all(isinstance(x, (int, float)) for x in gr) and gr[0] < gr[1]):
            raise ValueError(f"Grenze von {n} ist kaputt: {gr}")
    return d


def lesen():
    """Gelenk-Datei aus daten/ oder None."""
    try:
        with open(DATEI, encoding="utf-8") as f:
            return _pruefen(json.load(f))
    except (OSError, ValueError):
        return None


def grenzen_rad():
    """{Modell-Gelenk: (unten, oben)} in rad aus grenze_grad; leer ohne Datei."""
    d = lesen()
    if not d:
        return {}
    return {modell_name(n): (math.radians(g["grenze_grad"][0]), math.radians(g["grenze_grad"][1]))
            for n, g in d["gelenke"].items() if g and g.get("grenze_grad")}


def stand():
    """Für die Oberfläche: ist eine Datei da, von wann, wie viele Gelenke sind fertig eingerichtet."""
    d = lesen()
    z = ziel()
    aus = dict(vorhanden=bool(d), momo=z["name"], dashboard=f"http://{z['adresse']}:{DASHBOARD_PORT}/gelenke" if z["adresse"] else None,
               spiegel=SPIEGEL.zustand())
    if d:
        fertig = [n for n, g in d["gelenke"].items() if g and g.get("geprueft") and all(g["geprueft"].values())]
        aus.update(stand=d.get("stand"), gelenke=len(d["gelenke"]), fertig=len(fertig),
                   grenzen={modell_name(n): g.get("grenze_grad") for n, g in d["gelenke"].items() if g})
    return aus


# ------------------------------------------------------------------ SSH zum Momo
def ziel():
    """Wie das Studio Momo erreicht: {name, adresse, befehl (ssh ohne Zielrechner), host}."""
    try:
        from . import einstellungen as E, verbinden as V
        e = E.lesen()
        m = next((m for m in e.get("momos", []) if m.get("name") == e.get("aktiver_momo")), None)
        if m and m.get("adresse"):
            return dict(name=m["name"], adresse=m["adresse"], befehl=V.ssh_befehl(m), host=m["adresse"])
    except Exception:                                   # App-Teile fehlen (altes Browser-Studio): ssh-Konfiguration nehmen
        pass
    host = os.environ.get("MOMO_SSH_ZIEL", "momo")
    return dict(name=host, adresse=os.environ.get("MOMO_ADRESSE", host),
                befehl=["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"], host=host)


def _ssh(z, befehl):
    from . import einstellungen as E
    E.ziel_pruefen(z["host"])
    return z["befehl"] + ([] if z["befehl"][-1:] == ["--"] else ["--"]) + [z["host"], befehl]


NICHT_GEKOPPELT = "Noch kein Momo gekoppelt. Unter Einstellungen → Momo verbinden einmal „Momo im WLAN suchen“, dann geht es."


def gekoppelt():
    """In der App ist ein Momo eingetragen. Ohne Eintrag fällt ziel() auf ssh „momo“ ohne App-Schlüssel und bekannten Host
    zurück, das scheitert in der App mit „Host key verification failed“."""
    try:
        from . import einstellungen as E
        return bool(E.lesen().get("aktiver_momo"))
    except Exception:                                   # altes Browser-Studio ohne App-Teile: ssh-Konfiguration zählt
        return True


def holen(timeout=20):
    """Gelenk-Datei vom Jetson nach daten/momo_gelenke.json. → (ok, Text)"""
    if not gekoppelt():
        return False, NICHT_GEKOPPELT
    z = ziel()
    try:
        r = subprocess.run(_ssh(z, f"cat {QUELLE}"), capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"{z['name']} nicht erreichbar: {e}"
    if r.returncode != 0:
        t = (r.stderr or r.stdout).strip()
        if "No such file" in t:
            return False, "Auf Momo sind die Gelenke noch nicht eingerichtet (Dashboard, Seite „Gelenke einrichten“)."
        return False, f"{z['name']} nicht erreichbar: {t[-200:]}"
    try:
        d = _pruefen(json.loads(r.stdout))
    except ValueError as e:
        return False, str(e)
    os.makedirs(os.path.dirname(DATEI), exist_ok=True)
    tmp = DATEI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATEI)
    return True, f"Gelenke von {z['name']} geholt ({len(d['gelenke'])} Gelenke)."


# ------------------------------------------------------------------ Live-Spiegel
# Auf dem Jetson: die LIVE-Datei viermal je Sekunde als eine Zeile ausgeben, „{}“ solange sie fehlt (Assistent zu).
_LESEN = ("python3 -u -c \"import json,time\nwhile True:\n try: print(json.dumps(json.load(open('" + LIVE + "')),separators=(',',':')),flush=True)\n"
          " except Exception: print('{}',flush=True)\n time.sleep(" + str(SPIEGEL_TAKT) + ")\"")


class Spiegel:
    """Liest Momos Gelenkgrade über SSH und gibt sie an die Simulation (Modus „pose“, ohne Physik)."""

    def __init__(self):
        self._proc, self._sim, self.meldung, self.letzt = None, None, "", 0.0
        self._sperre = threading.Lock()

    def zustand(self):
        an = self._proc is not None and self._proc.poll() is None
        return dict(an=an, meldung=self.meldung, alter_s=round(time.time() - self.letzt, 1) if an and self.letzt else None)

    def starten(self, sim):
        with self._sperre:
            self.stoppen(sperre=False)
            if not gekoppelt():
                self.meldung = NICHT_GEKOPPELT
                return self.zustand()
            self._sim, self.letzt, self.meldung = sim, 0.0, "verbindet …"
            try:
                self._proc = subprocess.Popen(_ssh(ziel(), _LESEN), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                              stdin=subprocess.DEVNULL, text=True, bufsize=1,
                                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as e:
                self._proc, self.meldung = None, f"ssh fehlt: {e}"
                return self.zustand()
            sim.setze_modus("pose")
            threading.Thread(target=self._lesen, args=(self._proc,), name="momo_spiegel", daemon=True).start()
            threading.Thread(target=self._wache, args=(self._proc,), daemon=True).start()
        return self.zustand()

    def stoppen(self, sperre=True):
        p, self._proc = self._proc, None
        if p and p.poll() is None:
            p.terminate()
        if sperre:
            self.meldung = "aus"
        return self.zustand()

    def _wache(self, p):
        start = time.time()
        while p is self._proc and p.poll() is None:
            if time.time() - (self.letzt or start) > SPIEGEL_STILL_S + (10 if not self.letzt else 0):
                self.meldung = "Keine Werte von Momo. Ist die Seite „Gelenke einrichten“ im Dashboard offen?"
                p.terminate()
            time.sleep(1)

    def _lesen(self, p):
        for zeile in p.stdout:
            if p is not self._proc:
                break
            try:
                d = json.loads(zeile)
            except ValueError:
                continue
            werte = d.get("gelenk") if isinstance(d, dict) else None
            if not werte:
                self.meldung = "Momo verbunden, der Assistent im Dashboard ist noch zu"
                continue
            self.letzt, self.meldung = time.time(), "zeigt Momos Gelenke"
            self._sim.setze_gelenke({modell_name(n): v for n, v in werte.items() if isinstance(v, (int, float))})
        if p is self._proc:
            self.meldung = self.meldung if self.letzt else "Verbindung zu Momo beendet"


SPIEGEL = Spiegel()


# ------------------------------------------------------------------ Lage prüfen (Seite Servo-Einrichtung)
# Nur lesen, nichts bewegen: ist Momo per SSH da, lebt das Rückenmark (Raspberry Pi, liest die Bein-Servos),
# liegt die Gelenk-Datei auf Momo, ist der Assistent im Dashboard gerade offen.
_PRUEFEN = ("echo momo; test -f " + QUELLE + " && echo datei; test -f " + LIVE + " && echo assistent; "
            "for h in momo-pi.local momo-pi; do ping -c1 -W1 $h >/dev/null 2>&1 && { echo pi; break; }; done; true")


def pruefen(timeout=15):
    """→ dict(erreichbar, rueckenmark, datei, assistent, text) für die Seite Servo-Einrichtung; None = unbekannt."""
    z = ziel()
    aus = dict(stand(), erreichbar=False, rueckenmark=None, datei=None, assistent=None, geprueft=time.strftime("%H:%M:%S"))
    try:
        r = subprocess.run(_ssh(z, _PRUEFEN), capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        aus["text"] = f"{z['name']} nicht erreichbar: {e}"
        return aus
    zeilen = set(r.stdout.split())
    if "momo" not in zeilen:              # erste Zeile von _PRUEFEN
        aus["text"] = f"{z['name']} nicht erreichbar: {(r.stderr or '').strip()[-200:]}"
        return aus
    aus.update(erreichbar=True, rueckenmark="pi" in zeilen, datei="datei" in zeilen, assistent="assistent" in zeilen, text="")
    return aus
