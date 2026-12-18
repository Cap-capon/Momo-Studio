"""Momo-Studio: Web-Server (nur Python-Standardbibliothek). Start: python -m momo_zwilling.studio.server [port]

Läuft im Zwillings-Container auf dem Mac (./momo_zwilling.sh studio → http://localhost:8080).
  /                      Oberfläche (studio/web/index.html)
  /studio/…              eigene Dateien der Oberfläche
  /web/…                 Dateien des Momo-Dashboards (momo.css, Schriften, kopf.js, three.js, GSAP) aus 09_code/inbetriebnahme/web
  /api/…                 Schnittstelle (JSON), /api/strom als Server-Sent Events
"""
import gzip
import hmac
import json
import mimetypes
import os
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .. import pfade
from . import bewegungen as B, daten as D, fern as F, steuerung as ST, welt as W
from .sim import Sim, policies

HIER = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HIER, "web")
DASHBOARD = os.path.join(pfade.PROJEKT, "09_code", "inbetriebnahme", "web")
SIM = None
AUFTRAG = {"jetzt": None}
FILM = {"an": False}                                                 # Filmansicht der Oberfläche (Taste H, /api/app/film)
_netz_cache = {}
KEKS = "momo_token"                                                  # Cookie mit dem Token für die eingebettete Oberfläche
TOKEN = os.environ.get("MOMO_DIENST_TOKEN", "")                      # Schlüssel für /api/ (fehlt er, erzeugt main() einen)
# nur Aufrufe an diesen Rechner (Schutz gegen DNS-Rebinding); MOMO_STUDIO_HOSTS ergänzt weitere Namen (kommagetrennt)
ERLAUBTE_HOSTS = {"127.0.0.1", "localhost", "[::1]"} | {h.strip().lower() for h in os.environ.get("MOMO_STUDIO_HOSTS", "").split(",") if h.strip()}


def _auftrag_starten(a):
    alt = AUFTRAG["jetzt"]
    if alt and alt.ende is None:
        raise ValueError(f"Es läuft noch: {alt.name}")
    AUFTRAG["jetzt"] = a
    return a.stand()


def _taste(teil):
    """Taste vom Controller im Studio: A, B, X, Y = Lieblingsgesten, MN (Menü) = Pause, WL/WR = Winken links/rechts
    (LB/RB kurz angetippt). Andere Teile wie am Gerät (Belegung aus controller.py + Abweichungen)."""
    if teil in ST.STUDIO_TASTEN:
        name = ST.studio_gesten()[teil]
        SIM.geste_ausloesen(name)
        return dict(teil=teil, art="geste", wert=name)
    if teil == "MN":
        SIM.pause()
        return dict(teil=teil, art="pause", wert="")
    if teil in ("WL", "WR"):
        name = "Winken links" if teil == "WL" else "Winken rechts"
        SIM.geste_ausloesen(name)
        return dict(teil=teil, art="geste", wert=name)
    for t in ST.belegung():
        if t["teil"] != teil or "belegung" not in t:
            continue
        b = t["belegung"]
        art, wert = b.get("art"), b.get("wert", "")
        if art == "geste":
            SIM.geste_ausloesen(wert)
        elif art == "satz":
            SIM.melde(f"„{wert}“ – am Gerät sagt Momo das, hier nur der Satz", "satz")
        elif art == "musik":
            SIM.melde({"zurueck": "Musik: Titel zurück", "weiter": "Musik: nächster Titel", "stopp": "Musik aus"}.get(wert, f"Musik: {wert}"), "musik")
        elif art == "pause":
            SIM.pause()
        return dict(teil=teil, art=art, wert=wert)
    return dict(teil=teil, art="nichts")


def _bauen_fertig(rc):
    if rc == 0:
        W.neu_vermessen()
        SIM.m = None                                            # Stoß-Quader aus dem neuen Modell, nicht dem alten
        SIM.laden()


class Anfrage(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MomoStudio/1"

    def log_message(self, fmt, *args):                       # nur Fehler ins Protokoll
        if args and str(args[1])[:1] in "45":
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    # ------------------------------------------------------------ Antworten
    def _senden(self, code, body, typ="application/json; charset=utf-8", zip_ok=False, cache=False):
        if isinstance(body, str):
            body = body.encode("utf-8")
        gz = zip_ok and len(body) > 2048 and "gzip" in self.headers.get("Accept-Encoding", "")
        if gz:
            body = gzip.compress(body, 5)
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._senden(code, json.dumps(obj, ensure_ascii=False), zip_ok=True)

    def _fehler(self, text, code=400):
        self._json({"fehler": str(text)}, code)

    def _koerper(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _datei(self, wurzel, rel):
        p = os.path.realpath(os.path.join(wurzel, rel))
        if not p.startswith(os.path.realpath(wurzel) + os.sep) or not os.path.isfile(p):
            return self._fehler("nicht gefunden", 404)
        typ = mimetypes.guess_type(p)[0] or "application/octet-stream"
        if typ.startswith("text/") or typ in ("application/javascript", "image/svg+xml"):
            typ += "; charset=utf-8"
        self._senden(200, open(p, "rb").read(), typ, zip_ok=not p.endswith((".woff2", ".png", ".ico")), cache=wurzel == DASHBOARD)

    def _host_ok(self):
        h = (self.headers.get("Host") or "").strip().lower()
        if h.startswith("["):
            h = h[:h.find("]") + 1]
        else:
            h = h.rsplit(":", 1)[0]
        return h in ERLAUBTE_HOSTS

    def _erlaubt(self, pfad, post=False):
        """/api/ nur von diesem Rechner (Host-Kopf), POST nur als JSON, immer mit Schlüssel: X-Momo-Token oder Keks."""
        if not pfad.startswith("/api/"):
            return True
        if not self._host_ok():
            self.close_connection = True
            self._fehler("nicht erlaubt (Host)", 403)
            return False
        if post and (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            self.close_connection = True
            self._fehler("nur JSON", 415)
            return False
        if hmac.compare_digest(self.headers.get("X-Momo-Token", ""), TOKEN):
            return True
        if hmac.compare_digest(self._keks(), TOKEN):                # eingebettete Oberfläche (Browser-Widget der App)
            return True
        self.close_connection = True                             # Körper ungelesen: Verbindung nicht weiterverwenden
        self._fehler("nicht erlaubt", 403)
        return False

    def _keks(self):
        for teil in self.headers.get("Cookie", "").split(";"):
            k, _, v = teil.strip().partition("=")
            if k == KEKS:
                return v
        return ""

    def _token_einloesen(self, u, q):
        """/?token=…: Oberfläche im Browser-Widget der Unreal-App. Setzt das Token als HttpOnly-Cookie und leitet auf
        dieselbe Seite ohne Token weiter (Token nicht in Verlauf/Adresse). Falsches Token: 403."""
        if not hmac.compare_digest(q.get("token", ""), TOKEN):
            self.close_connection = True
            return self._fehler("nicht erlaubt", 403)
        rest = "&".join(f"{k}={v}" for k, v in parse_qs(u.query, keep_blank_values=True).items() for v in v if k != "token")
        self.send_response(302)
        self.send_header("Set-Cookie", f"{KEKS}={TOKEN}; Path=/; HttpOnly; SameSite=Strict")
        self.send_header("Location", u.path + ("?" + rest if rest else "") + ("#" + u.fragment if u.fragment else ""))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _app_get(self, pfad, q):
        from . import einstellungen as E, system as SY, verbinden as V
        if pfad == "/api/app/system":
            return self._json(SY.dieser_rechner())
        if pfad == "/api/app/film":
            return self._json(dict(an=FILM["an"]))
        if pfad == "/api/app/merken":                       # Merkstelle der Seite (ersetzt localStorage, siehe index.html)
            return self._json(_merken_lesen())
        if pfad == "/api/app/einstellungen":
            return self._json(E.lesen())
        if pfad == "/api/app/tailscale":
            return self._json(V.tailscale())
        if pfad == "/api/app/suchen":
            return self._json(V.suchen(q.get("name") or V.STANDARDNAME))
        if pfad == "/api/app/training_einrichten":          # Stand der Einrichtung für Training auf diesem Rechner
            from . import einrichten as EI
            return self._json(EI.stand())
        if pfad == "/api/app/schluessel":
            return self._json(dict(oeffentlich=V.schluessel()))
        if pfad == "/api/app/ansicht":                      # Lage der 3D-Ansicht (?durchsichtig=1), ohne Werte: nur lesen
            from . import unreal_strom as US
            if q.get("b") is not None:
                try:
                    US.ansicht_setzen({k: float(q[k]) for k in ("x", "y", "b", "h", "fb", "fh", "dpr") if q.get(k) is not None})
                except ValueError:
                    return self._fehler("Zahlen erwartet", 400)
            return self._json(US.ANSICHT or {})
        if pfad == "/api/app/maus":                         # Maus aus der durchsichtigen Ansicht → Unreal (Kamera drehen, zoomen)
            from . import unreal_strom as US
            try:
                d = {"art": q.get("art", "ziehen"), **{k: float(q[k]) for k in ("dx", "dy", "d", "knopf", "x", "y") if q.get(k) is not None}}
            except ValueError:
                return self._fehler("Zahlen erwartet", 400)
            return self._json(dict(ok=US.maus(d)))
        return self._fehler("unbekannt", 404)

    def _app_post(self, pfad, k):
        from . import einstellungen as E, system as SY, verbinden as V
        if pfad == "/api/app/merken":                       # {"k": Schlüssel, "v": Text oder null (löschen)}
            return self._json(dict(ok=_merken_setzen(str(k.get("k", ""))[:200], k.get("v"))))
        if pfad == "/api/app/film":                         # {"an": true|false}: Oberfläche aus, nur Momo und die Welt
            FILM["an"] = bool(k.get("an"))
            return self._json(dict(an=FILM["an"]))
        if pfad == "/api/app/kollisionen":                 # Ansicht „Kollisionen zeigen“
            from . import unreal_strom as US
            boxen = W.kollisions_boxen(SIM.welt.get("raum"), SIM.welt.get("start")) if k.get("an") else []
            return self._json(dict(ok=US.kollisionen(k.get("an"), boxen), boxen=len(boxen)))
        if pfad == "/api/app/hoehenkarte":                  # Unreal hat einen Raum vermessen: Hindernisse für die Physik
            neu = W.app_karte_speichern(k)
            karte, _ = W.unreal_ort(SIM.welt)
            s = W.start_von(SIM.welt.get("raum"), SIM.welt.get("start"))
            passt = k.get("raum") == karte and (k.get("start") or "") == (s["name"] if s else "")
            eigene = bool(s.get("suchen")) if s else W.RAUM_KARTEN.get(k["raum"]) is None
            if neu and passt and eigene:
                SIM.welt_setzen(dict(SIM.welt))
            return self._json(dict(ok=True, neu=neu))
        if pfad == "/api/app/einstellungen":
            d = E.aendern(k)
            if "grafik" in k:                               # Unreal stellt die Grafikstufe sofort um
                from . import unreal_strom as US
                g = dict(d["grafik"])
                g["training"] = US.TRAINING["laeuft"]
                g["eng"] = US.TRAINING.get("eng", g["training"])
                if g.get("stufe") == "auto":                # neben dem Training hoch, wie der Training-Wächter
                    g["stufe"] = "hoch" if g["training"] else (g.get("erkannt") or SY.grafik_vorschlag())
                US.senden({"grafik": g})
            if "fenster" in k:                              # Vollbild oder Fenster sofort umschalten
                from . import unreal_strom as US
                if "aufloesung" in k["fenster"]:            # wirkt erst beim nächsten Start: Fenster im Lauf vergrößern stürzt ab
                    US.senden({"befehl": "aufloesung", "wert": d["fenster"].get("aufloesung", "bildschirm")})
                else:
                    US.senden({"befehl": "vollbild", "an": bool(d["fenster"].get("vollbild"))})
            return self._json(d)
        if pfad == "/api/app/eintragen":                    # Weg „Schlüssel kopieren“: ohne Passwort prüfen und merken
            return self._json(V.eintragen(k["name"], k["adresse"], k.get("benutzer") or "momo", int(k.get("port") or 22),
                                          k.get("fingerabdruck"), "trainingsrechner" if k.get("trainingsrechner") else "momos"))
        if pfad == "/api/app/training_einrichten":          # Einrichtungsschritt im eigenen Fenster starten
            from . import einrichten as EI
            return self._json(EI.starten(k.get("schritt", "")))
        if pfad == "/api/app/beenden":                      # Knopf „Beenden“: Unreal beendet sich, der Dienst endet mit der App
            from . import unreal_strom as US
            print(time.strftime("%H:%M:%S"), "Beenden über die Seite von", self.client_address[0],
                  self.headers.get("User-Agent", "")[:80], flush=True)
            return self._json(dict(ok=US.senden({"befehl": "beenden"})))
        if pfad == "/api/app/bluetooth":                    # Controller koppeln: Bluetooth-Einstellungen des Systems öffnen
            return self._json(dict(ok=SY.bluetooth_oeffnen()))
        if pfad == "/api/app/bluetooth/suchen":             # Controller selbst suchen (dauert einige Sekunden)
            return self._json(SY.bluetooth_suchen())
        if pfad == "/api/app/bluetooth/koppeln":
            return self._json(SY.bluetooth_koppeln(k.get("id")))
        if pfad == "/api/app/verbinden":                    # Passwort nur hier, nur über 127.0.0.1, wird nicht gespeichert
            return self._json(V.einrichten(k["name"], k["adresse"], k.get("benutzer") or "momo", k.get("passwort", ""),
                                           k.get("art", "ssh"), int(k.get("port") or 22), k.get("fingerabdruck"),
                                           "trainingsrechner" if k.get("trainingsrechner") else "momos"))
        eintrag = next((m for m in E.lesen()["momos"] + E.lesen()["trainingsrechner"] if m["name"] == k.get("name")), None)
        if eintrag is None:
            raise ValueError(f"nicht verbunden: {k.get('name')}")
        if pfad == "/api/app/testen":
            return self._json(V.testen(eintrag, k.get("fingerabdruck")))
        if pfad == "/api/app/haerten":
            return self._json(V.haerten(eintrag))
        if pfad == "/api/app/tailscale_momo":
            return self._json(V.tailscale_momo(eintrag))
        if pfad == "/api/app/trainingsrechner_pruefen":
            return self._json(SY.trainingsrechner(eintrag["adresse"], V.ssh_befehl(eintrag)))
        return self._fehler("unbekannt", 404)

    # ------------------------------------------------------------ GET
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if "token" in q and not u.path.startswith("/api/") and self._host_ok():
                return self._token_einloesen(u, q)
            if not self._erlaubt(u.path):
                return
            if u.path.startswith("/api/app/"):
                return self._app_get(u.path, q)
            if u.path == "/api/momo/gelenke":                        # echte Gelenke (momo_gelenke.py)
                from . import momo_gelenke as MG
                return self._json(MG.stand())
            if u.path == "/api/momo/pruefen":                        # Lage für die Seite Servo-Einrichtung (nur lesen)
                from . import momo_gelenke as MG
                return self._json(MG.pruefen())
            if u.path in ("/", "/index.html"):
                return self._datei(WEB, "index.html")
            if u.path.startswith("/studio/"):
                return self._datei(WEB, u.path[len("/studio/"):])
            if u.path.startswith("/web/"):
                return self._datei(DASHBOARD, u.path[len("/web/"):])
            if u.path == "/favicon.ico":
                return self._datei(DASHBOARD, "favicon.ico")
            if u.path == "/api/strom":
                return self._strom()
            if u.path == "/api/szene":
                return self._json(SIM.szene())
            if u.path.startswith("/api/netz/"):
                i = int(u.path.rsplit("/", 1)[1])
                key = (SIM.version, i)
                if key not in _netz_cache:
                    _netz_cache.clear() if len(_netz_cache) > 400 else None
                    _netz_cache[key] = SIM.netz(i)
                return self._senden(200, _netz_cache[key], "application/octet-stream", zip_ok=True)
            if u.path == "/api/gesten":
                return self._json(dict(gesten=B.liste(), grenzen=B.grenzen(), ruhe=B.ruhe(), namen=B.NAMEN, gruppen=B.GRUPPEN))
            if u.path == "/api/welt":
                karte, ue = W.unreal_ort(SIM.welt)
                s = W.start_von(SIM.welt.get("raum"), SIM.welt.get("start"))
                unreal = dict(raum=karte)
                if s and ue:
                    unreal.update(start=ue, start_name=s["name"], suchen=bool(s.get("suchen")), toleranz=float(s.get("toleranz", 0.6)), luft=float(s.get("luft", 0.0)))
                return self._json(dict(welt=SIM.welt, dinge=W.fuer_browser(SIM.welt), unreal=unreal,
                                       starts={r: [dict(name=x["name"], titel=x["titel"]) for x in W.starts(r)] for r in W.RAEUME if W.starts(r)},
                                       arten={k: dict(name=v[0], mass=v[1], farbe=v[2]) for k, v in W.ARTEN.items()}))
            if u.path == "/api/controller":
                return self._json(dict(teile=ST.belegung(), arten=ST.ARTEN, gesten=[g["name"] for g in B.liste()], studio=ST.studio_gesten()))
            if u.path == "/api/pruefen":
                return self._json(dict(bericht=D.pruefbericht(), massen=D.massen(), kennzahlen=D.kennzahlen()))
            if u.path == "/api/ablage":                                         # was liegt in Kiste, Korb, Regal
                with SIM.sperre:
                    return self._json(dict(inhalt=W.ablage_inhalt(SIM.m, SIM.d, SIM.welt)))
            if u.path == "/api/kennzahlen":
                return self._json(_kennzahlen())
            if u.path == "/api/policies":
                return self._json(dict(policies=policies()))
            if u.path == "/api/auftrag":
                a = AUFTRAG["jetzt"]
                return self._json(a.stand(int(q.get("ab", 0))) if a else {})
            if u.path == "/api/dateien":
                return self._json(dict(dateien=D.DATEIEN))
            if u.path == "/api/datei":
                return self._json(dict(name=q["name"], text=D.datei_lesen(q["name"])))
            if u.path == "/api/server":
                return self._json(dict(server=F.server()))
            if u.path == "/api/kette":                                          # Lernplan + Stand (Server und dieser Rechner)
                from .. import kette as KT
                fern = F.kette_stand(q["name"]) if q.get("name") else dict(ok=False, fehler="kein Server gewählt")
                return self._json(dict(plan=KT.plan(), hier=KT.stand().get("stufen", {}), fern=fern))
            if u.path == "/api/baukasten":                                     # eigene Trainings (Baukasten)
                from . import baukasten as BK
                return self._json(BK.daten())
            if u.path == "/api/fern/status":
                return self._json(F.status(q["name"]))
            if u.path == "/api/fern/gesamt":                                    # alle Läufe zusammen (Kacheln + Gesamtverlauf)
                from .. import kette as KT
                g = F.gesamt(q.get("name") or "trainingsrechner")
                try:
                    namen = {float(st["nr"]): st["name"] for st in KT.plan()}
                except Exception:
                    namen = {}
                namen.setdefault(1.0, "Laufen auf ebenem Boden")
                for l in g["laeufe"]:
                    l["name"] = namen.get(l["stufe"], f"Stufe {l['stufe']:g}")
                return self._json(g)
            return self._fehler("unbekannt", 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            self._fehler(e, 500)

    def _strom(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                b = dict(SIM.bild(), film=FILM["an"])
                self.wfile.write(("data: " + json.dumps(b, separators=(",", ":")) + "\n\n").encode())
                self.wfile.flush()
                time.sleep(1 / 30)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    # ------------------------------------------------------------ POST
    def do_POST(self):
        u = urlparse(self.path)
        try:
            if not self._erlaubt(u.path, post=True):
                return
            k = self._koerper()
            p = u.path
            if p.startswith("/api/app/"):
                return self._app_post(p, k)
            if p.startswith("/api/momo/"):
                from . import momo_gelenke as MG
                if p == "/api/momo/gelenke_holen":                   # vom Jetson holen, Zwilling mit den Grenzen neu bauen
                    ok, text = MG.holen()
                    if ok:
                        SIM.laden()
                    return self._json(dict(MG.stand(), ok=ok, text=text))
                if p == "/api/momo/spiegel":                         # Zwilling bewegt sich mit, solange der Assistent offen ist
                    z = MG.SPIEGEL.starten(SIM) if k.get("an") else MG.SPIEGEL.stoppen()
                    return self._json(dict(MG.stand(), spiegel=z))
                return self._fehler("unbekannt", 404)
            if p == "/api/modus":
                SIM.setze_modus(k["modus"], geste=k.get("geste"), onnx=k.get("onnx"), auto=bool(k.get("auto")))
                return self._json(SIM.bild())
            if p == "/api/gelenke":
                SIM.setze_gelenke(k.get("werte", {}))
                return self._json({"ok": True})
            if p == "/api/eingabe":
                SIM.eingabe(**{x: float(k.get(x, 0)) for x in ("vx", "vy", "wz", "lt", "rt")}, kopf=k.get("kopf"), arme=k.get("arme"))
                return self._json({"ok": True})
            if p == "/api/taste":
                return self._json(_taste(str(k.get("teil"))))
            if p == "/api/haltung":                          # stehen | sitzen | liegen (Policy ab Stufe 21)
                SIM.setze_haltung(str(k.get("haltung", "stehen")))
                return self._json(SIM.bild())
            if p == "/api/ballmodus":                        # {"an": true}: Ball schieben (Policy ab Stufe 22)
                SIM.setze_ballmodus(bool(k.get("an")))
                return self._json(SIM.bild())
            if p == "/api/aufstehen":                        # {"an": true}: nach Sturz selbst aufstehen (Policy ab Stufe 20)
                SIM.setze_aufstehen(bool(k.get("an")))
                return self._json(SIM.bild())
            if p == "/api/reset":
                SIM.zuruecksetzen()
                return self._json(SIM.bild())
            if p == "/api/stellung":
                SIM.setze_stellung(k.get("werte", {}))
                return self._json({"ok": True})
            if p == "/api/gesten/vorschau":
                g = k["geste"]
                _, g = B.pruefen(k.get("name") or "Vorschau", g)
                SIM.setze_modus("geste", geste=k.get("name") or "Vorschau", geste_daten=g, schleife=bool(k.get("schleife")))
                return self._json({"ok": True})
            if p == "/api/gesten/abspielen":
                SIM.setze_modus("geste", geste=k["name"], schleife=bool(k.get("schleife")))
                return self._json({"ok": True})
            if p == "/api/geste":                                              # läuft die Policy: Arme/Antennen/Kopf dazu
                SIM.geste_ausloesen(str(k["name"]))
                return self._json({"ok": True})
            if p == "/api/auto":
                with SIM.sperre:
                    SIM.auto = bool(k.get("an")) and SIM.modus == "policy"
                    if not SIM.auto:
                        SIM.kommando[:] = 0
                        SIM.kommando_ziel[:] = 0
                return self._json({"auto": SIM.auto})
            if p == "/api/gesten/speichern":
                name = B.speichern(k["name"], k["geste"], k.get("alter_name"))
                return self._json(dict(name=name, gesten=B.liste()))
            if p == "/api/gesten/loeschen":
                B.loeschen(k["name"])
                return self._json(dict(gesten=B.liste()))
            if p == "/api/ding":                                               # verschieben/werfen ohne Neubau der Szene
                w = SIM.ding_bewegen(str(k["id"]), float(k.get("dx", 0)), float(k.get("dy", 0)),
                                     [float(k.get(x, 0)) for x in ("vx", "vy", "vz")])
                return self._json(dict(welt=w, dinge=W.fuer_browser(w), version=SIM.version))
            if p == "/api/ding/werfen":                                        # Controller: Spielzeug Momo zuwerfen
                i, v = SIM.zu_momo_werfen(float(k.get("staerke", 0.5)), k.get("id"))
                return self._json(dict(id=i, v=v))
            if p == "/api/welt":
                if k.get("nurBild"):                                           # nur der Raum (Bild): speichern, Momo läuft weiter
                    neu = k["welt"].get("raum")
                    start = k["welt"].get("start")
                    if neu == SIM.welt.get("raum") and start and start != SIM.welt.get("start"):
                        # anderer Startpunkt: Momo dort neu hinstellen, Hindernisse von dort
                        w = SIM.welt_setzen(dict(SIM.welt, start=start))
                        return self._json(dict(welt=w, dinge=W.fuer_browser(w), version=SIM.version))
                    if neu == SIM.welt.get("raum"):
                        return self._json(dict(welt=SIM.welt))
                    start = None                                               # neue Welt beginnt an ihrem ersten Startpunkt
                    if W.hat_feld(neu, start) or W.hat_feld(SIM.welt.get("raum"), SIM.welt.get("start")) or W.starts(neu):
                        # der Raum hat (oder hatte) eigene Hindernisse in der Physik: Szene neu bauen
                        w = SIM.welt_setzen(W.einraeumen(dict(SIM.welt, raum=neu, start=start)))
                        return self._json(dict(welt=w, dinge=W.fuer_browser(w), version=SIM.version))
                    with SIM.sperre:
                        SIM.welt = W.speichern(dict(SIM.welt, raum=neu, start=start))
                    return self._json(dict(welt=SIM.welt))
                w = SIM.welt_setzen(k["welt"])
                return self._json(dict(welt=w, dinge=W.fuer_browser(w), version=SIM.version))
            if p == "/api/controller":
                if "studio" in k:
                    return self._json(dict(studio=ST.studio_gesten_speichern(k["studio"])))
                return self._json(dict(teile=ST.speichern(k.get("belegung", {}))))
            if p == "/api/befehl":
                return self._json(_auftrag_starten(D.Auftrag(k["art"], D.befehl(k["art"]), cwd=pfade.ZWILLING, danach=_bauen_fertig)))
            if p == "/api/datei":
                D.datei_schreiben(k["name"], k["text"])
                return self._json({"ok": True})
            if p == "/api/server/test":
                return self._json(F.test(k["name"]))
            if p == "/api/fern/vorbereiten":
                return self._json(_auftrag_starten(F.vorbereiten(k["name"])))
            if p == "/api/fern/kette_holen":
                return self._json(_auftrag_starten(F.kette_holen(k["name"])))
            if p == "/api/fern/kette":
                return self._json(F.kette_start(k["name"], k.get("von", 2), k.get("bis", 10)))
            if p == "/api/fern/kette_anhalten":                          # Lernplan anhalten, Stand bleibt
                return self._json(F.kette_anhalten(k["name"]))
            if p == "/api/fern/kette_fortsetzen":
                return self._json(F.kette_fortsetzen(k["name"]))
            if p == "/api/fern/skript":                                  # trainingsrechner: Warteschlange fortsetzen/anhalten
                return self._json(F.skript(k["name"], k["art"]))
            if p == "/api/fern/start":
                return self._json(F.start(k["name"], k.get("schritte", 150_000_000), bool(k.get("fortsetzen"))))
            if p == "/api/fern/stopp":
                return self._json(F.stopp(k["name"]))
            if p == "/api/fern/holen":
                return self._json(_auftrag_starten(F.holen(k["name"])))
            if p.startswith("/api/baukasten"):
                from . import baukasten as BK
                if p == "/api/baukasten":
                    return self._json(BK.speichern(k["stufe"]))
                if p == "/api/baukasten/loeschen":
                    return self._json(BK.loeschen(k["nr"]))
                if p == "/api/baukasten/start":
                    return self._json(BK.starten(k.get("name") or "trainingsrechner", k["nr"]))
            if p == "/api/fern/zwischenstand":
                rel = F.zwischenstand(k["name"], k.get("pfad"))
                if k.get("abspielen", True):
                    SIM.setze_modus("policy", onnx=rel, auto=True)             # Vorführung: Momo läuft von selbst ein Muster
                return self._json(dict(onnx=rel))
            return self._fehler("unbekannt", 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (ValueError, KeyError) as e:
            self._fehler(e if not isinstance(e, KeyError) else f"fehlt: {e}", 400)
        except Exception as e:
            traceback.print_exc()
            self._fehler(e, 500)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):          # Browser schließt Verbindungen (Seitenwechsel): kein Fehler
        e = sys.exc_info()[1]
        if not isinstance(e, (ConnectionResetError, BrokenPipeError, TimeoutError)):
            super().handle_error(request, client_address)


HOLEN_ALLE_S = int(os.environ.get("MOMO_POLICIES_HOLEN_S", 600))


_MERKEN_SPERRE = threading.Lock()


def _merken_datei():
    from . import einstellungen as E
    return os.path.join(E.ordner(), "merken.json")


def _merken_lesen():
    """Was die Seite sich merkt (Geschenke, Tipps, Leisten …). Lag früher in localStorage; das gehört im Unreal-Webfenster zur
    Herkunft 127.0.0.1:<Port>, und der Dienst bekommt bei jedem Start einen neuen Port: alles war nach dem Neustart weg."""
    try:
        d = json.load(open(_merken_datei(), encoding="utf-8"))
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _merken_setzen(k, v):
    if not k:
        return False
    with _MERKEN_SPERRE:
        d = _merken_lesen()
        if v is None:
            d.pop(k, None)
        else:
            d[k] = str(v)[:200000]
        tmp = _merken_datei() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, _merken_datei())
    return True


def _kennzahlen():
    """Kennzahlen aus dem Prüfbericht; fehlt er (frische App, noch nie „Bauen und prüfen“), aus dem geladenen Modell selbst:
    Masse = alle Körper von Momo (ohne Bälle und Gegenstände), Schwerpunkt = vor der Mitte der beiden Füße in Grundhaltung."""
    k = D.kennzahlen()
    if k.get("masse_kg") is not None or SIM is None:
        return k
    import mujoco
    import numpy as np
    with SIM.sperre:
        m, d = SIM.m, mujoco.MjData(SIM.m)
        mujoco.mj_resetDataKeyframe(m, d, SIM.key) if SIM.key >= 0 else mujoco.mj_resetData(m, d)
        mujoco.mj_forward(m, d)
        momo = [b for b in range(1, m.nbody) if not m.body(b).name.startswith(("ball", "ding_"))]
        masse = float(sum(m.body_mass[b] for b in momo))
        com = sum(m.body_mass[b] * d.xipos[b] for b in momo) / max(masse, 1e-9)
        fuesse = [b for b in momo if any(t in m.body(b).name.lower() for t in ("foot", "fuss"))]
        if len(fuesse) < 2:                                           # sonst die zwei tiefsten Körper
            fuesse = sorted(momo, key=lambda b: d.xpos[b][2])[:2]
        mitte = np.mean([d.xpos[b] for b in fuesse], axis=0)
    k.update(masse_kg=round(masse, 3), schwerpunkt_mm=round(float(com[0] - mitte[0]) * 1000, 1), hoehe_mm=int(round(float(com[2]) * 1000)),
             quelle="Modell")
    return k


def _policies_abgleichen():
    """Alle HOLEN_ALLE_S Sekunden neue Policies vom Trainingsrechner holen (fern.policies_holen); still, wenn er nicht
    erreichbar ist. 0 schaltet es ab."""
    while HOLEN_ALLE_S > 0:
        for s in F.server():
            try:
                ok, text = F.policies_holen(s["name"])
                if not ok:
                    print(f"Policies holen von {s['name']}: {text}", flush=True)
            except Exception as e:                      # Server aus, kein ssh: beim nächsten Mal wieder versuchen
                print(f"Policies holen von {s['name']}: {e}", flush=True)
        time.sleep(HOLEN_ALLE_S)


def main():
    global SIM, TOKEN
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("MOMO_STUDIO_PORT", 8080))
    F.einrichten()
    if os.environ.get("MOMO_UNREAL_PORT"):                             # Unreal-App: während das Modell lädt, Training prüfen
        from . import unreal_strom
        threading.Thread(target=unreal_strom._training_frueh, name="training_frueh", daemon=True).start()
    print("Momo-Studio: Modell laden …", flush=True)
    SIM = Sim()
    threading.Thread(target=_policies_abgleichen, daemon=True).start()
    # Unreal-App: nur dieser Rechner (MOMO_STUDIO_HOST=127.0.0.1); im Zwillings-Container weiter alle (Docker-Portfreigabe)
    srv = Server((os.environ.get("MOMO_STUDIO_HOST", "0.0.0.0"), port), Anfrage)
    if not TOKEN:                                                    # nie ohne Schlüssel
        TOKEN = os.environ["MOMO_DIENST_TOKEN"] = secrets.token_urlsafe(32)
    aussen = os.environ.get("MOMO_STUDIO_PORT_AUSSEN") or port
    print(f"Momo-Studio läuft: http://localhost:{aussen}/?token={TOKEN}  (Beenden: Strg+C)", flush=True)
    from . import unreal_strom
    unreal_strom.starten(port)                                       # Unreal-App: Lagen/Welt als JSON-Zeilen (MOMO_UNREAL_PORT)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    threading.current_thread().name = "studio"
    main()
