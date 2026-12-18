"""Momo-Dienst → Unreal-App: Lagen (höchstens 30 Hz), Gesichtsausdruck, Raum, Gegenstände und Wetter als JSON-Zeilen.

Gleiches Format wie die Brücke 09_code/unreal/momo_bruecke.py (Editor-Studio), nur läuft sie hier als Faden im Dienst.
Die Unreal-App (Modul MomoLaufzeit) lauscht auf 127.0.0.1:MOMO_UNREAL_PORT; der Port kommt vom MomoApp-Subsystem.
Nachrichten: {"szene": {koerper, display}} einmal, {"pos": [...], "quat": [...]}, {"ausdruck": name}, {"welt": {raum, dinge}},
{"wetter": {tageszeit, wetter}}, {"ansicht": {x, y, b, h, fb, fh, dpr}} (Lage der 3D-Ansicht der eingebetteten Seite in
CSS-Pixeln, fb/fh = Fenster, b=h=0: Seite ohne Ansicht; kommt bei jeder Änderung), {"maus": {art: ziehen|rad|los, dx, dy, d, knopf}} (Maus in der durchsichtigen Ansicht,
CSS-Pixel; knopf 0 links, 1 Mitte, 2 rechts). Die App wird nach jedem Verbinden neu mit Szene und Welt versorgt.
"""
import json
import os
import re
import socket
import threading
import time
import urllib.request

TAKT = 1 / 30
AUSDRUCK_DAUER = 3.2                                            # s, wie app.js (G.zeigen(..., 3.2))
SZENE3D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "szene3d.js")


def ausdruck_tabelle():
    try:
        t = open(SZENE3D, encoding="utf-8").read()
        block = t[t.index("const AUSDRUCK"):t.index("};", t.index("const AUSDRUCK"))]
        return dict(re.findall(r"'([^']+)':\s*'([^']+)'", block))
    except (OSError, ValueError):
        return {}


TRAINING = {"laeuft": False}   # setzt der Training-Wächter (Training auf diesem Rechner läuft gerade)
ANSICHT = {}                    # Lage der 3D-Ansicht in der eingebetteten Seite (CSS-Pixel), setzt server.py /api/app/ansicht
_ANSICHT_NR = [0]


_VERBUNDEN = [None]             # (Socket, Sperre) der laufenden Verbindung zur App, für sofortige Nachrichten


def maus(d):
    """Maus aus der durchsichtigen Ansicht sofort an Unreal ({"maus": {art, dx, dy, d, knopf}}). → True, wenn gesendet."""
    v = _VERBUNDEN[0]
    if not v:
        return False
    ue, sperre = v
    try:
        with sperre:
            Strom._senden(ue, {"maus": d})
        return True
    except OSError:
        return False


def senden(d):
    """Beliebige Nachricht sofort an die App (z. B. {"grafik": {"stufe": "hoch"}}). → True, wenn gesendet."""
    v = _VERBUNDEN[0]
    if not v:
        return False
    ue, sperre = v
    try:
        with sperre:
            Strom._senden(ue, d)
        return True
    except OSError:
        return False


def kollisionen(an, boxen):
    """Ansicht „Kollisionen zeigen“: die Quader der Physik als Drahtgitter über dem Unreal-Bild. → True, wenn gesendet."""
    v = _VERBUNDEN[0]
    if not v:
        return False
    ue, sperre = v
    try:
        with sperre:
            Strom._senden(ue, {"kollisionen": {"an": bool(an), "boxen": boxen if an else []}})
        return True
    except OSError:
        return False


def ansicht_setzen(d):
    global ANSICHT
    ANSICHT = dict(d)
    _ANSICHT_NR[0] += 1


class Strom:
    def __init__(self, studio_port, unreal_port, token=""):
        self.url = f"http://127.0.0.1:{studio_port}"
        self.ziel = ("127.0.0.1", int(unreal_port))
        self.kopf = {"X-Momo-Token": token} if token else {}
        self.ausdruck_tab = ausdruck_tabelle()

    def _holen(self, pfad, zeit=10):
        return urllib.request.urlopen(urllib.request.Request(self.url + pfad, headers=self.kopf), timeout=zeit)

    def _json(self, pfad):
        with self._holen(pfad) as r:
            return json.load(r)

    def _fuer_geste(self, name):
        k = next((a for a in self.ausdruck_tab if (name or "").startswith(a)), None)
        return self.ausdruck_tab[k] if k else "froh"

    @staticmethod
    def _senden(ue, d):
        ue.sendall(json.dumps(d, separators=(",", ":"), ensure_ascii=False).encode() + b"\n")

    def _welt(self, ue, sperre, aus):
        letzt, letzt_wetter, ansicht_nr, naechste_welt = None, None, -1, 0.0
        while not aus.is_set():
            try:
                if _ANSICHT_NR[0] != ansicht_nr and ANSICHT:          # Lage der Ansicht sofort weitergeben (5 Hz geprüft)
                    ansicht_nr = _ANSICHT_NR[0]
                    with sperre:
                        self._senden(ue, {"ansicht": ANSICHT})
                if time.time() < naechste_welt:
                    aus.wait(0.2)
                    continue
                naechste_welt = time.time() + 1.0
                w = self._json("/api/welt")
                neu = dict(w.get("unreal") or dict(raum=w["welt"].get("raum")), dinge=w["dinge"])   # Draußen: Modern House mit Start im Garten
                wetter = {k: w["welt"][k] for k in ("tageszeit", "wetter") if k in w["welt"]}
                if neu != letzt:
                    with sperre:
                        self._senden(ue, {"welt": neu})
                    letzt = neu
                if wetter and wetter != letzt_wetter:
                    with sperre:
                        self._senden(ue, {"wetter": wetter})
                    letzt_wetter = wetter
            except OSError:                                        # Unreal weg: Hauptschleife verbindet neu
                aus.set()
            except (ValueError, KeyError) as e:
                print("Unreal-Strom, Welt nicht lesbar:", e, flush=True)
            aus.wait(0.2)

    def _training_waechter(self, ue, sperre, aus):
        """Läuft auf diesem Rechner ein Training, teilt sich das Studio die Grafikkarte: bei Grafik „Automatisch“ Stufe hoch
        statt des Vorschlags, Raytracing aus, wenn der Grafikspeicher nicht reicht, danach wieder der Vorschlag für diesen Rechner."""
        from . import einstellungen as E, fern as F, system as SY
        zuletzt = None
        while not aus.is_set():
            try:
                h = F._hier()
                laeuft = bool(h) and F.laeuft(h["name"])
                # Raytracing bei „Automatisch“ nur aus, wenn der Grafikspeicher wirklich nicht reicht: Stufe 30 hielt 17 der 24 GB,
                # ein späteres Training nur 6 GB, dann passt das Studio mit Raytracing (bis 10 GB) daneben
                speicher = F.grafikspeicher(h["name"]) if laeuft else None
                eng = laeuft and (speicher is None or speicher[0] + 10.0 > speicher[1] - 1.0)
                TRAINING["eng"] = eng
                g = E.lesen()["grafik"]
                # Training hält 75 % des Grafikspeichers: Unreal nimmt dann immer einen kleinen Texturpool, kein
                # Raytracing und volle Auflösung („training“), bei „Automatisch“ Stufe hoch
                ziel = ("hoch" if laeuft else (g.get("erkannt") or SY.grafik_vorschlag())) if g.get("stufe") == "auto" else ""
                if (ziel, laeuft, eng) != zuletzt:
                    with sperre:
                        self._senden(ue, {"grafik": {"stufe": ziel, "training": laeuft, "eng": eng, "raytracing": g.get("raytracing", "auto"),
                                                     "dlss": g.get("dlss", "auto"),
                                                     "zwischenbilder": bool(g.get("zwischenbilder", False)), "servoton": bool(g.get("servoton", False))}})
                    zuletzt = (ziel, laeuft, eng)
                TRAINING["laeuft"] = laeuft
            except Exception as e:                                 # noqa: BLE001 – Wächter darf den Strom nicht beenden
                print("Training-Wächter:", e, flush=True)
            # alle 10 s (docker ps kostet ~0,3 s): mit 60 s lief das Studio die erste Minute mit voller Grafik neben dem
            # Training, ein Raumwechsel darin stand dann eine halbe Minute
            aus.wait(10)

    def _einmal(self):
        ue = socket.create_connection(self.ziel, timeout=5)
        ue.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        print("Unreal-Strom verbunden", self.ziel[1], flush=True)
        sz = self._json("/api/szene")
        sperre, aus = threading.Lock(), threading.Event()
        _VERBUNDEN[0] = (ue, sperre)
        try:
            self._senden(ue, {"szene": {"koerper": sz["koerper"], "display": sz.get("display")}})
            try:
                from . import einstellungen as E, system as SY
                g = dict(E.lesen()["grafik"])
                if g.get("stufe") == "auto":                                 # Automatisch: nach dem, was das Gerät kann
                    g["stufe"] = g.get("erkannt") or SY.grafik_vorschlag()
                    if not E.lesen()["grafik"].get("erkannt"):
                        E.aendern({"grafik": {"erkannt": g["stufe"]}})
                if TRAINING.get("geprueft"):                                 # läuft schon ein Training: gleich sparsam starten
                    g["training"] = TRAINING["laeuft"]
                    g["eng"] = TRAINING.get("eng", g["training"])
                    if g["training"] and E.lesen()["grafik"].get("stufe") == "auto":
                        g["stufe"] = "hoch"
                self._senden(ue, {"grafik": g})
            except (OSError, ValueError, KeyError):
                pass
            threading.Thread(target=self._welt, args=(ue, sperre, aus), daemon=True).start()
            threading.Thread(target=self._training_waechter, args=(ue, sperre, aus), daemon=True).start()
            letzt, geste, ausdruck, ausdruck_bis, lage = 0.0, None, "neutral", 0.0, None
            with self._holen("/api/strom", 30) as strom:
                for zeile in strom:
                    if aus.is_set():
                        break
                    if not zeile.startswith(b"data: "):
                        continue
                    jetzt = time.time()
                    if jetzt - letzt < TAKT:
                        continue
                    d = json.loads(zeile[6:])
                    if "pos" not in d or "quat" not in d:
                        continue
                    with sperre:
                        # nur geänderte Lagen: angehalten schweigt der Strom, dann kann werkzeug/obs/kino4k.py über eine
                        # eigene Verbindung Bild für Bild Lagen einspielen, ohne dass alle 33 ms die stehende Lage darüber kommt
                        if (d["pos"], d["quat"]) != lage:
                            self._senden(ue, {"pos": d["pos"], "quat": d["quat"]})
                            lage = (d["pos"], d["quat"])
                        if d.get("geste") and d["geste"] != geste:
                            ausdruck, ausdruck_bis = self._fuer_geste(d["geste"]), jetzt + AUSDRUCK_DAUER
                            self._senden(ue, {"ausdruck": ausdruck})
                        elif ausdruck != "neutral" and jetzt > ausdruck_bis:
                            ausdruck = "neutral"
                            self._senden(ue, {"ausdruck": ausdruck})
                        geste = d.get("geste")
                    letzt = jetzt
        finally:
            _VERBUNDEN[0] = None
            aus.set()
            ue.close()

    def laufen(self):
        gemeldet = False
        while True:
            try:
                self._einmal()
                gemeldet = False
            except (OSError, ValueError) as e:
                if not gemeldet:                                   # Unreal startet gerade oder ist zu: leise weiter versuchen
                    print("Unreal-Strom wartet auf die App:", e, flush=True)
                    gemeldet = True
                time.sleep(1)


def _training_frueh():
    """Gleich beim Start des Dienstes nachsehen, ob auf diesem Rechner ein Training läuft. Bis Unreal sich verbindet, ist die
    Antwort da, und die App lädt ihren ersten Raum schon mit der sparsamen Grafik."""
    t0 = time.time()
    try:
        from . import fern as F
        h = F._hier()
        TRAINING["laeuft"] = bool(h) and F.laeuft(h["name"])
        TRAINING["geprueft"] = True
        print(f"Training auf diesem Rechner: {'läuft' if TRAINING['laeuft'] else 'keins'} ({time.time() - t0:.1f} s)", flush=True)
    except Exception as e:                                                 # noqa: BLE001 – dann übernimmt der Wächter
        print("Training beim Start nicht prüfbar:", e, flush=True)


def starten(studio_port):
    """Aus server.main(): nur wenn die Unreal-App einen Port mitgegeben hat."""
    p = os.environ.get("MOMO_UNREAL_PORT")
    if p and p.isdigit() and int(p) > 0:
        threading.Thread(target=Strom(studio_port, p, os.environ.get("MOMO_DIENST_TOKEN", "")).laufen,
                         name="unreal_strom", daemon=True).start()
