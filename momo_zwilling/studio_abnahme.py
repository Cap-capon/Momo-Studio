"""Studio-Abnahme: eine Policy genau so fahren, wie das Studio sie fährt, ohne Browser („muss aber
alles im studio testbar sein und auch funktionieren“).

Weg wie im Studio: Knüppelwerte → pad.js-Logik (Totzone, Achsen) → Sim.eingabe (Fahrkurve) → Sim._policy_schritt (Rampe,
Gesten, Kopf, Haltung, Ball) → Läufer → MuJoCo, in der Studio-Welt aus welt.py (Rampe mit weichem Fuß, rollender Ball,
Kiste mit Stoßquadern an Rumpf und Kopf). Die Uhr ist die Simulationszeit, nicht die Wanduhr.

  python -m momo_zwilling.studio_abnahme <policy.onnx> [--json aus.json] [--md aus.md] [--nur gehen,drehen,…] [--pruefe a,b]
Gruppen: gehen (60/100 %), langsam (30 %), genau (0,6–1,6 × Befehl, voll ≥ 0,8 ×, Reibung 0,6), glatt (Reibung 0,15), drehen, rampe (4/6/8° bei 0,6), rampe_glatt (8° bei 0,15,
physikalisch grenzwertig), ball, kiste, gesten, haltung (sitzen/liegen), aufstehen.
--pruefe: Gruppen, die für „bestanden“ zählen (Rückgabe 0 = alle gehen, 1 = mindestens eine nicht, 2 = Fehler).
"""
import argparse
import json
import math
import os
import sys
import time as _wanduhr
import types

import mujoco
import numpy as np

from .studio import sim as SIM
from .studio import steuerung as ST
from .studio import welt as W

TOT = 0.06                                                   # pad.js Zeile 17
SINKEN_MAX, KRAFT_FAKTOR = 0.15, 1.5


class Uhr:
    t = 1_000_000.0

    @classmethod
    def time(cls):
        return cls.t

    @staticmethod
    def sleep(_s):
        pass


class OhneFaden:
    """Ersatz für threading.Thread im Sim: keine Echtzeit-Schleife, das Laden der Policy ruft die Abnahme selbst auf."""
    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        pass

    def start(self):
        pass


def pad(lx=0.0, ly=0.0, rx=0.0, ry=0.0):
    """Knüppel wie am Controller (−1 … 1, y nach unten positiv) → Werte, die pad.js an /api/eingabe schickt."""
    tot = lambda v: 0.0 if abs(v) < TOT else (v - math.copysign(TOT, v)) / (1 - TOT)
    k = [tot(lx), tot(ly), tot(rx), tot(ry)]
    r2 = lambda v: round(v * 100) / 100
    return dict(vx=r2(-k[1]), vy=r2(-k[0]), wz=r2(-k[2]))   # pad.js: rechter Knüppel links/rechts dreht direkt


class Abnahme:
    def __init__(self, onnx):
        SIM.threading = types.SimpleNamespace(Thread=OhneFaden, RLock=SIM.threading.RLock, current_thread=SIM.threading.current_thread)
        SIM.time = Uhr
        self.onnx = os.path.abspath(onnx)
        self.S = SIM.Sim()
        self.erg = []

    # ---------------------------------------------------------------- Grundlagen
    def welt(self, reibung=0.6, dinge=()):
        self.S.laden({"reibung": reibung, "raum": "halle", "dinge": [dict(d, id=d.get("id", f"d{i}"), drehung=d.get("drehung", 0.0)) for i, d in enumerate(dinge)]})
        self.S.setze_modus("policy", onnx=self.onnx)
        self.S._policy_laden(self.onnx)
        self.S._sanft_frei = True                            # die Abnahme prüft Sitzen/Liegen selbst
        self.S.haltung, self.S.ballmodus, self.S.selbst_aufstehen = "stehen", False, False
        self.lauf = self.S._policy
        self.robot = [b for b in range(1, self.S.m.nbody) if not self.S.m.body(b).name.startswith(("ball", "floor", "ding_"))]
        self.gewicht = float(sum(self.S.m.body_mass[self.robot])) * 9.81

    def greifdinge(self):
        """Greifgegenstände am Boden: über den Stapelring gehen; gegen Kegel und großen
        Schaumwürfel laufen, loslassen, stehen bleiben; das Spielzeugauto anstoßen (rollt weg, Momo stürzt nicht)."""
        arten = [a for a in ("ring", "kegel", "wuerfel_gross", "spielzeug") if a in W.ARTEN]
        if not arten:
            print("  (Greifgegenstände: welt.py hat die Arten noch nicht, nicht geprüft)", flush=True)
            return
        if "ring" in arten:
            m = dict(W.ARTEN["ring"][1])
            self.welt(0.6, [{"art": "ring", "mass": m, "pos": [0.5, 0.0]}])
            ende = 0.5 + m["durchmesser"] / 2 + 0.15
            xmax = [-9.0]
            st = self.laufen(12.0, lambda t: {"ly": -1.0}, lambda t: xmax.__setitem__(0, max(xmax[0], float(self.S.d.qpos[0]))))
            self.melde("greifdinge", f"über den {W.ARTEN['ring'][0]} gehen", st == 0 and xmax[0] >= ende,
                       f"bis x {xmax[0]:.2f} m (dahinter ab {ende:.2f}), Stürze {st}", x_max=round(xmax[0], 2), stuerze=st)
        for art in [a for a in ("kegel", "wuerfel_gross") if a in arten]:
            self.welt(0.6, [{"art": art, "mass": dict(W.ARTEN[art][1]), "pos": [0.5, 0.0]}])
            st = self.laufen(6.0, lambda t: {"ly": -0.6})
            x0 = self.S.d.qpos[0:2].copy()
            st += self.laufen(4.0)
            drift = float(np.linalg.norm(self.S.d.qpos[0:2] - x0))
            self.melde("greifdinge", f"gegen {W.ARTEN[art][0]} laufen, anhalten", st == 0 and drift < 0.10,
                       f"danach {drift * 100:.0f} cm bewegt (< 10), Stürze {st}", drift_m=round(drift, 3), stuerze=st)
        if "spielzeug" in arten:
            self.welt(0.6, [{"art": "spielzeug", "mass": dict(W.ARTEN["spielzeug"][1]), "pos": [0.45, 0.0]}])
            m, d = self.S.m, self.S.d
            auto = next((j for j in range(m.njnt) if m.jnt_type[j] == 0 and m.joint(j).name.endswith("spielzeug_frei")), None)
            a0 = d.qpos[m.jnt_qposadr[auto]:m.jnt_qposadr[auto] + 2].copy() if auto is not None else None
            st = self.laufen(8.0, lambda t: {"ly": -0.6})
            weg = float(np.linalg.norm(d.qpos[m.jnt_qposadr[auto]:m.jnt_qposadr[auto] + 2] - a0)) if auto is not None else 0.0
            self.melde("greifdinge", f"{W.ARTEN['spielzeug'][0]} anstoßen", st == 0 and weg >= 0.10 if auto is not None else st == 0,
                       f"Auto {weg:.2f} m weitergerollt{'' if auto is not None else ' (Studio ohne rollendes Auto)'}, Stürze {st}", auto_m=round(weg, 2), stuerze=st)

    def kontaktkraft(self):
        m, d, f, k6 = self.S.m, self.S.d, 0.0, np.zeros(6)
        for i in range(d.ncon):
            c = d.contact[i]
            if (m.geom_bodyid[c.geom1] in self.robot) != (m.geom_bodyid[c.geom2] in self.robot):
                mujoco.mj_contactForce(m, d, i, k6)
                f += abs(k6[0])
        return f

    def laufen(self, sekunden, knueppel=None, jeder=None, kopf=None):
        """sekunden Simulationszeit; knueppel(t) → dict für pad(); jeder(t) nach jedem Schritt. → Anzahl Stürze."""
        S, stuerze = self.S, 0
        n = int(round(sekunden / self.lauf.ctrl_dt))
        for i in range(n):
            t = i * self.lauf.ctrl_dt
            S.eingabe(**pad(**(knueppel(t) if knueppel else {})), kopf=kopf)
            vorher = S.ereignis
            S._policy_schritt()
            Uhr.t += self.lauf.ctrl_dt
            if S.ereignis is not vorher and S.ereignis and "umgefallen" in S.ereignis["text"]:
                stuerze += 1
            if jeder:
                jeder(t)
        return stuerze

    def rumpf_tempo(self):
        d = self.S.d
        w = 2 * math.atan2(d.qpos[6], d.qpos[3])
        v = d.qvel[0:2]
        return np.array([math.cos(w) * v[0] + math.sin(w) * v[1], -math.sin(w) * v[0] + math.cos(w) * v[1], d.qvel[5]])

    def melde(self, gruppe, name, geht, wert, **mehr):
        e = dict(gruppe=gruppe, faehigkeit=name, geht=bool(geht), wert=wert, **mehr)
        self.erg.append(e)
        print(("  geht        " if geht else "  geht NICHT  ") + f"{name}: {wert}", flush=True)

    # ---------------------------------------------------------------- Fähigkeiten
    def gehen(self):
        for reibung in (0.6, 0.15):
            self.welt(reibung)
            for richtung, achse, knopf in (("vor", 0, "ly"), ("zurück", 0, "ly"), ("seitwärts", 1, "lx")):
                for anteil in (0.3, 0.6, 1.0):
                    wert = -anteil if richtung == "vor" or richtung == "seitwärts" else anteil
                    self.lauf.zuruecksetzen(); self.S.kommando[:] = 0
                    ist = []
                    st = self.laufen(6.0, lambda t: {knopf: wert}, lambda t: ist.append(self.rumpf_tempo()) if t >= 3.0 else None)
                    soll = float(self.S.kommando_ziel[achse])
                    gemessen = float(np.mean([x[achse] for x in ist])) if ist else 0.0
                    geht = st == 0 and abs(soll) > 1e-4 and gemessen / soll >= 0.5
                    gruppe = "langsam" if anteil < 0.5 else ("glatt" if reibung < 0.3 else "gehen")
                    self.melde(gruppe, f"gehen {richtung} {int(anteil * 100)} % (Reibung {reibung:g})", geht,
                               f"Befehl {soll:+.3f} m/s, gemessen {gemessen:+.3f} m/s, Stürze {st}", soll=soll, ist=round(gemessen, 3), stuerze=st)
                    if reibung >= 0.3:                       # genau (12.7): 0,6–1,6 × Befehl, bei Vollausschlag mindestens 0,8 ×
                        q = gemessen / soll if abs(soll) > 1e-4 else 0.0
                        unten = 0.8 if anteil >= 1.0 else 0.6
                        self.melde("genau", f"Tempo genau {richtung} {int(anteil * 100)} %", st == 0 and unten <= q <= 1.6,
                                   f"{q:.2f} × Befehl (erlaubt {unten}–1,6)", anteil=round(q, 2))

    def stillstand(self):
        """Nullbefehl 10 s: höchstens 5 cm Drift, kein Sturz."""
        self.welt(0.6)
        d = self.S.d
        x0 = d.qpos[0:2].copy()
        g0 = 2 * math.atan2(d.qpos[6], d.qpos[3])
        st = self.laufen(10.0)
        drift = float(np.linalg.norm(d.qpos[0:2] - x0))
        dreh = math.degrees(2 * math.atan2(d.qpos[6], d.qpos[3]) - g0)
        self.melde("stillstand", "steht still bei Nullbefehl (10 s)", st == 0 and drift < 0.05 and abs(dreh) < 15,
                   f"Drift {drift * 100:.1f} cm (< 5), Drehung {dreh:.0f}° (< 15), Stürze {st}", drift_m=round(drift, 3), drehung_grad=round(dreh, 1), stuerze=st)

    def kopfauto(self):
        """Laufen mit der Blick-voraus-Kopfautomatik des Studios (sim._kopf_ziel, ohne Kopfeingabe) gegen festen Kopf
        (winzige Kopfeingabe schaltet die Automatik ab). Kein Sturz, Tempo der befohlenen Achse mindestens 80 % von fest."""
        self.welt(0.6)
        if not self.S._kopf_direkt:                         # Automatik greift nur bei kopf_direkt-Policies: dann kein Ergebnis
            print("  (Kopf-Automatik: Policy ohne kopf_direkt, nicht geprüft)", flush=True)
            return
        for name, kn, achse in (("geradeaus", {"ly": -0.6}, 0), ("Kurve", {"ly": -0.6, "rx": -0.6}, 2), ("seitwärts", {"lx": -0.6}, 1)):
            werte = {}
            for art, kopf in (("auto", None), ("fest", [0.0, 0.003, 0.0])):
                self.lauf.zuruecksetzen(); self.S.kommando[:] = 0; self.S._kopf_ist[:] = 0
                ist, gier = [], []
                st = self.laufen(6.0, lambda t: kn, lambda t: (ist.append(self.rumpf_tempo()[achse]), gier.append(abs(self.S._kopf_ist[2]))) if t >= 3.0 else None, kopf=kopf)
                werte[art] = (float(np.mean(ist)) if ist else 0.0, st, math.degrees(max(gier) if gier else 0.0))
            (va, sa, ga), (vf, _, _) = werte["auto"], werte["fest"]
            q = va / vf if abs(vf) > 1e-4 else 0.0
            self.melde("kopfauto", f"Kopf-Automatik {name}", sa == 0 and q >= 0.8,
                       f"Tempo mit Automatik {va:+.3f}, fest {vf:+.3f} ({q:.2f} ×), Kopf bis {ga:.0f}°, Stürze {sa}", anteil=round(q, 2), kopf_grad=round(ga, 1), stuerze=sa)

    def wohnung(self):
        """Wohnung (Stufe 6.6) mit den Studio-Gegenständen: über Schwelle, Teppich und Kabel gehen; gegen Wand, Schrank,
        Glastür und Spiegel laufen, Knüppel loslassen und stehen bleiben – jeweils ohne Sturz."""
        if not all(a in W.ARTEN for a in ("schwelle", "teppich", "kabel", "wand")):
            print("  (Wohnung: welt.py hat die Arten noch nicht, nicht geprüft)", flush=True)
            return
        for art, drehung, pos in (("schwelle", 0.0, 0.5), ("teppich", 0.0, 1.0), ("kabel", 90.0, 0.5)):
            self.welt(0.6, [{"art": art, "mass": dict(W.ARTEN[art][1]), "pos": [pos, 0.0], "drehung": drehung}])
            m = W.ARTEN[art][1]
            ding = W.pruefen({"reibung": 0.6, "dinge": [{"art": art, "mass": dict(m), "pos": [pos, 0.0], "drehung": drehung}]})["dinge"][0]
            ende = ding["pos"][0] + (m["laenge"] / 2 if drehung == 0.0 else m.get("durchmesser", 0.0)) + 0.15
            xmax = [-9.0]
            st = self.laufen(12.0, lambda t: {"ly": -1.0}, lambda t: xmax.__setitem__(0, max(xmax[0], float(self.S.d.qpos[0]))))
            self.melde("wohnung", f"über {W.ARTEN[art][0]} gehen", st == 0 and xmax[0] >= ende, f"bis x {xmax[0]:.2f} m (dahinter ab {ende:.2f}), Stürze {st}",
                       x_max=round(xmax[0], 2), stuerze=st)
        for art in ("wand", "schrank", "glas", "spiegel"):
            m = dict(W.ARTEN[art][1])
            self.welt(0.6, [{"art": art, "mass": m, "pos": [0.6, 0.0], "drehung": 0.0}])
            st = self.laufen(6.0, lambda t: {"ly": -0.6})
            x0 = self.S.d.qpos[0:2].copy()
            st += self.laufen(4.0)
            drift = float(np.linalg.norm(self.S.d.qpos[0:2] - x0))
            self.melde("wohnung", f"gegen {W.ARTEN[art][0]} laufen, anhalten", st == 0 and drift < 0.10, f"danach {drift * 100:.0f} cm bewegt (< 10), Stürze {st}",
                       drift_m=round(drift, 3), stuerze=st)

    def draussen(self):
        """Draußen (Stufe 6.7) mit den Studio-Gegenständen: über Rasen, Weg und Pfütze gehen; gegen Bank und Baum laufen,
        loslassen, stehen bleiben – ohne Sturz. Hügel, Kies und Absätze prüft die Kette im Gelände der Stufe."""
        flaechen = [a for a in ("rasen", "weg", "pfuetze", "huegel", "kies") if a in W.ARTEN]
        hindernisse = [a for a in ("bank", "baum") if a in W.ARTEN]
        if not flaechen and not hindernisse:
            print("  (Draußen: welt.py hat die Arten noch nicht, nicht geprüft)", flush=True)
            return
        for art in flaechen:
            m = dict(W.ARTEN[art][1])
            self.welt(0.6, [{"art": art, "mass": m, "pos": [0.9, 0.0], "drehung": 0.0}])
            ding = W.pruefen({"reibung": 0.6, "dinge": [{"art": art, "mass": m, "pos": [0.9, 0.0], "drehung": 0.0}]})["dinge"][0]
            ende = ding["pos"][0] + m.get("laenge", 0.5) / 2 + 0.15
            xmax = [-9.0]
            zeit = max(14.0, 4.0 + ende / 0.15)                 # lange Stücke (Hügel 2 m) brauchen mehr Zeit
            st = self.laufen(zeit, lambda t: {"ly": -1.0}, lambda t: xmax.__setitem__(0, max(xmax[0], float(self.S.d.qpos[0]))))
            self.melde("draussen", f"über {W.ARTEN[art][0]} gehen", st == 0 and xmax[0] >= ende, f"bis x {xmax[0]:.2f} m (dahinter ab {ende:.2f}), Stürze {st}",
                       x_max=round(xmax[0], 2), stuerze=st)
        for art in hindernisse:
            m = dict(W.ARTEN[art][1])
            self.welt(0.6, [{"art": art, "mass": m, "pos": [0.7, 0.0], "drehung": 0.0}])
            st = self.laufen(6.0, lambda t: {"ly": -0.6})
            x0 = self.S.d.qpos[0:2].copy()
            st += self.laufen(4.0)
            drift = float(np.linalg.norm(self.S.d.qpos[0:2] - x0))
            self.melde("draussen", f"gegen {W.ARTEN[art][0]} laufen, anhalten", st == 0 and drift < 0.10, f"danach {drift * 100:.0f} cm bewegt (< 10), Stürze {st}",
                       drift_m=round(drift, 3), stuerze=st)

    def _haus_laden(self, gelaende=None):
        """Haus-EG als Welt in den Studio-Sim (Studio selbst hat das Haus noch nicht in der Physik): Szene aus gelaende.py
        wie Stufe 6.8 (Höhenkarte des Unreal-Hauses oder Rohbau aus haus.lauf_teile, Stoßquader an Rumpf und Kopf),
        sonst wie Sim.laden."""
        from playground.momo import gelaende as G
        from momo_zwilling import pfade
        pfad = G.bauen("abnahme_haus", gelaende or {"raster": 100, "stossquader": True, "haus": {"etage": 0}}, pfade.aus("modell"))
        S = self.S
        S.m = mujoco.MjModel.from_xml_path(pfad)
        S.d = mujoco.MjData(S.m)
        S.key = mujoco.mj_name2id(S.m, mujoco.mjtObj.mjOBJ_KEY, "home")
        mujoco.mj_resetDataKeyframe(S.m, S.d, S.key); mujoco.mj_forward(S.m, S.d)
        S.q0 = S.d.qpos.copy()
        S.gelenke = [S.m.joint(i).name for i in range(S.m.njnt) if S.m.jnt_type[i] == mujoco.mjtJoint.mjJNT_HINGE]
        S.akt = {S.m.actuator(i).name: i for i in range(S.m.nu)}
        S.ziel = S._ziel_home()
        S.modus, S._policy, S._geste, S._overlay = "pose", None, None, None
        S.version += 1
        S.setze_modus("policy", onnx=self.onnx); S._policy_laden(self.onnx)
        S._sanft_frei, S.haltung, S.ballmodus, S.selbst_aufstehen = True, "stehen", False, False
        self.lauf = S._policy
        self.robot = [b for b in range(1, S.m.nbody) if not S.m.body(b).name.startswith(("ball", "floor"))]
        self.gewicht = float(sum(S.m.body_mass[self.robot])) * 9.81

    def _hinstellen(self, x, y, gier_grad, dz=0.0):
        self.lauf.zuruecksetzen(); self.S.kommando[:] = 0; self.S._kopf_ist[:] = 0
        d = self.S.d
        w = math.radians(gier_grad)
        d.qpos[0:2] = [x, y]; d.qpos[2] += dz; d.qpos[3:7] = [math.cos(w / 2), 0, 0, math.sin(w / 2)]
        mujoco.mj_forward(self.S.m, d); self.lauf.obs = self.lauf._beobachtung()

    def _haus_stufe(self, nr="6.8"):
        """gelaende der Stufe nr aus dem Lernplan (MOMO_STUFEN oder daten/training_stufen.yaml), sonst None."""
        try:
            from playground.momo import lernplan as LP
            return next((st.get("gelaende") for st in LP.lesen()["stufen"] if str(st.get("nr")) == nr), None)
        except Exception:
            return None

    def haus(self):
        """Haus-EG (Stufe 6.8). Mit Höhenkarte Fälle aus der Karte selbst
        (gelaende.haus_karte_faelle): über Teppichkanten, geradeaus von Startplatz zu Startplatz, auf die Sperre nach
        draußen, die Treppe und eine Wand zulaufen und anhalten, ohne Sturz und ohne den Laufbereich zu verlassen."""
        gel = self._haus_stufe()
        if gel and gel.get("haus_karte"):
            return self._haus_karte(gel)
        return self._haus_rohbau()

    def park(self):
        """Park am Ufer (Stufe 6.9): Holzsteg aus der Höhenkarte „City Park“, Fälle wie beim Haus aus der Karte selbst (über
        die Stegstufen, geradeaus von Startplatz zu Startplatz, auf die Sperre zu Hang und Teich zulaufen und anhalten)."""
        gel = self._haus_stufe("6.9")
        if not (gel and gel.get("haus_karte")):
            print("  (Park: Stufe 6.9 mit haus_karte fehlt im Lernplan, nicht geprüft)", flush=True)
            return
        return self._haus_karte(gel, "park")

    def _haus_karte(self, gel, gruppe="haus"):
        from playground.momo import gelaende as G
        karte = G.haus_karte_lesen(gel["haus_karte"])
        self._haus_laden(gel)
        d = self.S.d

        def drin():
            c = G._zelle(karte, float(d.qpos[0]), float(d.qpos[1]))
            return c is not None and bool(karte["lauf"][c])
        for f in G.haus_karte_faelle(karte):
            x, y, g = f["start"]
            self._hinstellen(x, y, g, float(karte["z"][G._zelle(karte, x, y)]))   # Steg: Abschnitt auf eigener Höhe
            w = math.radians(g)
            if f["art"] == "durch":
                weit, raus, zuletzt, aus = [0.0], [False], [d.qpos[0:2].copy()], [False]
                def messen(t):
                    # nach einem Sturz setzt das Studio Momo an den Ursprung zurück: ab dem Sprung nicht weiter messen
                    aus[0] = aus[0] or float(np.linalg.norm(d.qpos[0:2] - zuletzt[0])) > 0.3
                    zuletzt[0] = d.qpos[0:2].copy()
                    if not aus[0]:
                        weit[0] = max(weit[0], (d.qpos[0] - x) * math.cos(w) + (d.qpos[1] - y) * math.sin(w))
                        raus[0] = raus[0] or not drin()
                st = self.laufen(4.0 + f["laenge"] / 0.15, lambda t: {"ly": -1.0}, messen)
                self.melde(gruppe, f["name"], st == 0 and weit[0] >= f["laenge"] and not raus[0],
                           f"{weit[0]:.2f} m von {f['laenge']:.2f} m ab ({x:.2f}|{y:.2f}) Richtung {g}°, Stand ({d.qpos[0]:.2f}|{d.qpos[1]:.2f})"
                           f"{', Laufbereich verlassen' if raus[0] else ''}, Stürze {st}",
                           weg_m=round(weit[0], 2), stuerze=st, start=f["start"])
            else:
                raus = [False]
                st = self.laufen(5.0, lambda t: {"ly": -0.6}, lambda t: raus.__setitem__(0, raus[0] or not drin()))
                x0 = d.qpos[0:2].copy()
                st += self.laufen(4.0, jeder=lambda t: raus.__setitem__(0, raus[0] or not drin()))
                drift = float(np.linalg.norm(d.qpos[0:2] - x0))
                z_boden = float(karte["z"][G._zelle(karte, float(d.qpos[0]), float(d.qpos[1]))]) if drin() else 0.0
                self.melde(gruppe, f["name"], st == 0 and drift < 0.10 and not raus[0] and d.qpos[2] - z_boden > 0.10,
                           f"danach {drift * 100:.0f} cm bewegt (< 10), Rumpf z {d.qpos[2]:.2f} m{', Laufbereich verlassen' if raus[0] else ''}, Stürze {st}",
                           drift_m=round(drift, 3), stuerze=st, start=f["start"])

    def _haus_rohbau(self):
        """Haus-EG als Rohbau: durch Terrassentür auf Terrasse und in den Garten und zurück, durch die Haustür auf den Weg,
        durch die Wohnzimmertür in den Flur (Schwellen 1–1,5 cm, Stufen 2,5 und 4 cm); vor Treppe und Wand anhalten."""
        try:
            from momo_zwilling.studio import haus as H
            H.lesen()
        except Exception:
            print("  (Haus: haus.json/haus.py fehlen, nicht geprüft)", flush=True)
            return
        self._haus_laden()
        d = self.S.d
        faelle = [("raus durch die Terrassentür bis in den Garten", (2.1, -2.5, -90, 0.0), 16.0, lambda: d.qpos[1] <= -7.0, "y ≤ −7,0 m"),
                  ("vom Garten zurück ins Wohnzimmer", (2.1, -7.4, 90, -0.065), 16.0, lambda: d.qpos[1] >= -2.8, "y ≥ −2,8 m"),
                  ("raus durch die Haustür auf den Weg", (-2.4, -2.0, -90, 0.0), 14.0, lambda: d.qpos[1] <= -5.0, "y ≤ −5,0 m"),
                  ("durch die Wohnzimmertür in den Flur", (0.0, 0.2, 180, 0.0), 10.0, lambda: d.qpos[0] <= -2.0, "x ≤ −2,0 m")]
        for name, (x, y, g, dz), zeit, ziel, text in faelle:
            self._hinstellen(x, y, g, dz)
            erreicht = [False]
            st = self.laufen(zeit, lambda t: {"ly": -1.0}, lambda t: erreicht.__setitem__(0, erreicht[0] or bool(ziel())))
            self.melde("haus", name, st == 0 and erreicht[0], f"{'erreicht' if erreicht[0] else 'nicht erreicht'} ({text}), "
                       f"Stand x {d.qpos[0]:.2f} y {d.qpos[1]:.2f}, Stürze {st}", stuerze=st)
        for name, (x, y, g) in (("vor der Treppe anhalten", (-1.9, 0.2, 90)), ("vor der Wand anhalten", (-0.5, 0.5, 90))):
            self._hinstellen(x, y, g)
            st = self.laufen(5.0, lambda t: {"ly": -0.6})
            x0 = d.qpos[0:2].copy()
            st += self.laufen(4.0)
            drift = float(np.linalg.norm(d.qpos[0:2] - x0))
            self.melde("haus", name, st == 0 and drift < 0.10, f"danach {drift * 100:.0f} cm bewegt (< 10), Stürze {st}", drift_m=round(drift, 3), stuerze=st)

    def drehen(self):
        self.welt(0.6)
        for anteil in (0.3, 0.6, 1.0):
            self.lauf.zuruecksetzen(); self.S.kommando[:] = 0
            ist = []
            st = self.laufen(6.0, lambda t: {"rx": -anteil}, lambda t: ist.append(self.rumpf_tempo()[2]) if t >= 3.0 else None)
            soll = float(self.S.kommando_ziel[2])
            gemessen = float(np.mean(ist)) if ist else 0.0
            geht = st == 0 and abs(soll) > 1e-4 and gemessen / soll >= 0.5
            self.melde("drehen", f"drehen {int(anteil * 100)} % (rechter Knüppel)", geht, f"Befehl {soll:+.2f} rad/s, gemessen {gemessen:+.2f} rad/s, Stürze {st}",
                       soll=soll, ist=round(gemessen, 3), stuerze=st)

    def rampe(self):
        for neigung, reibung in ((4, 0.6), (6, 0.6), (8, 0.6), (8, 0.15)):
            mass = {"laenge": 0.6, "breite": 0.5, "neigung": float(neigung)}
            self.welt(reibung, [{"art": "rampe", "mass": mass, "pos": [0.611, 0.0]}])
            ende = 0.611 + W.keil(mass)[0] / 2
            xmax = [-9.0]
            st = self.laufen(12.0, lambda t: {"ly": -0.6}, lambda t: xmax.__setitem__(0, max(xmax[0], float(self.S.d.qpos[0]))))
            geht = st == 0 and xmax[0] >= ende - 0.12
            self.melde("rampe" if reibung >= 0.3 else "rampe_glatt", f"Rampe {neigung}° hoch (Reibung {reibung:g})", geht, f"bis x {xmax[0]:.2f} m (oben ab {ende - 0.12:.2f}), Stürze {st}",
                       x_max=round(xmax[0], 2), stuerze=st)

    def ball(self):
        """Bälle in mehreren Größen (Stufe 22.1): 4, 10 und 20 cm, Masse wie im Training. Das Studio begrenzt heute auf
        6–12 cm (welt.BALL_DM); für diese Prüfung wird die Studio-Welt ohne Grenzen gebaut, sonst wie im Studio."""
        orig = W.szene
        W.szene = lambda w=None, m_ref=None, ziel=None, grenzen=True: orig(w, m_ref, ziel, False)
        try:
            for dm in (0.04, 0.10, 0.20):
                self.welt(0.6, [{"art": "ball", "mass": {"durchmesser": dm}, "pos": [0.5 + dm / 2, 0.0]}])
                m, d = self.S.m, self.S.d
                bq = self.lauf.ball_q
                bk = m.body("ball").id
                mb = float(W.ball_masse(dm)) if hasattr(W, "ball_masse") else 0.003 * (dm / 0.04) ** 2.43
                m.body_mass[bk], m.body_inertia[bk] = mb, 2.0 / 3.0 * mb * (dm / 2) ** 2
                start = d.qpos[bq:bq + 2].copy()
                st = self.laufen(8.0, lambda t: {"ly": -0.6})
                weg = float(np.linalg.norm(d.qpos[bq:bq + 2] - start))
                self.melde("ball", f"Ball Ø {dm * 100:.0f} cm ({mb * 1000:.0f} g) anschubsen", st == 0 and weg >= 0.2, f"Ball {weg:.2f} m bewegt, Stürze {st}",
                           weg_m=round(weg, 2), stuerze=st)
                if self.lauf.erweitert:
                    self.lauf.zuruecksetzen()
                    start = d.qpos[bq:bq + 2].copy()
                    self.S.setze_ballmodus(True)
                    st = self.laufen(10.0)
                    weg = float(np.linalg.norm(d.qpos[bq:bq + 2] - start))
                    self.S.setze_ballmodus(False)
                    self.melde("ball", f"Ball Ø {dm * 100:.0f} cm schieben (Ballmodus)", st == 0 and weg >= 0.3, f"Ball {weg:.2f} m bewegt, Stürze {st}",
                               weg_m=round(weg, 2), stuerze=st)
            if not self.lauf.erweitert:
                self.melde("ball", "Ball schieben (Ballmodus)", False, "Policy ohne Ball-Eingänge (erst ab Stufe 22)")
        finally:
            W.szene = orig

    def tragen(self):
        """Mit Last laufen (Stufe 22.2–22.4): Gewicht als Kraft −m·g am Finger wie im Training, beide Hände bzw. eine Hand;
        die Arme hält das Gehirn (Nutzer). Laufen 4 s, drehen 3 s, loslassen 4 s: kein Sturz, danach < 5 cm Drift."""
        self.welt(0.6)
        S, d = self.S, self.S.d
        finger = [S.m.body(n).id for n in ("left_finger", "right_finger")]
        nutzer = S._arm_nutzer
        S._arm_nutzer = lambda: (True, True)
        try:
            for kg in (0.15, 0.3):
                for name, last in (("beide Hände", (kg, kg)), ("eine Hand", (kg, 0.0))):
                    self.lauf.zuruecksetzen(); S.kommando[:] = 0
                    for f, l in zip(finger, last):
                        d.xfrc_applied[f, 2] = -9.81 * l
                    st = self.laufen(4.0, lambda t: {"ly": -0.6}) + self.laufen(3.0, lambda t: {"rx": -0.6})
                    x0 = d.qpos[0:2].copy()
                    st += self.laufen(4.0)
                    drift = float(np.linalg.norm(d.qpos[0:2] - x0))
                    d.xfrc_applied[:] = 0
                    self.melde("tragen", f"mit {kg * 1000:.0f} g {name} laufen, drehen, stehen", st == 0 and drift < 0.05,
                               f"Drift im Stand {drift * 100:.1f} cm (< 5), Stürze {st}", drift_m=round(drift, 3), stuerze=st)
        finally:
            S._arm_nutzer = nutzer

    def kiste(self):
        self.welt(0.6, [{"art": "kiste", "mass": {"laenge": 0.4, "breite": 0.4, "hoehe": 0.30}, "pos": [0.55, 0.0]}])
        xmax = [-9.0]
        st = self.laufen(8.0, lambda t: {"ly": -0.6}, lambda t: xmax.__setitem__(0, max(xmax[0], float(self.S.d.qpos[0]))))
        st += self.laufen(3.2, lambda t: {"rx": -1.0}) + self.laufen(3.0, lambda t: {"ly": -0.6})
        self.melde("kiste", "gegen Kiste 30 cm laufen, wegdrehen", st == 0 and xmax[0] >= 0.21, f"bis x {xmax[0]:.2f} m, Stürze {st}", x_max=round(xmax[0], 2), stuerze=st)

    def gesten(self):
        self.welt(0.6)
        namen = list(ST.studio_gesten().values())
        st = 0
        for i, name in enumerate(namen):
            self.S.geste_ausloesen(name)
            st += self.laufen(3.0, lambda t: {"ly": -0.6})
        self.melde("gesten", "Gesten beim Laufen (A, B, X, Y)", st == 0, f"{', '.join(namen)}; Stürze {st}", stuerze=st)

    def _haltung(self, name):
        if not self.lauf.erweitert:
            self.melde("haltung", name, False, "Policy ohne Haltungsbefehl (erst ab Stufe 21)")
            return
        self.welt(0.6)
        sinken, kraefte, z = [0.0], [], []
        def messen(t):
            sinken[0] = max(sinken[0], -float(self.S.d.qvel[2])); kraefte.append(self.kontaktkraft()); z.append(float(self.S.d.qpos[2]))
        st = self.laufen(1.0)
        self.S.setze_haltung(name)
        st += self.laufen(4.0, jeder=messen)
        unten = min(z) if z else None
        self.S.setze_haltung("stehen")
        st += self.laufen(4.0, jeder=messen)
        k = np.convolve(kraefte, np.ones(5) / 5, "valid").max() if len(kraefte) >= 5 else 0.0
        soll = 0.11 if name == "sitzen" else 0.08
        geht = st == 0 and unten is not None and abs(unten - soll) <= 0.02 and sinken[0] <= SINKEN_MAX and k <= KRAFT_FAKTOR * self.gewicht and self.S.d.qpos[2] > 0.14
        self.melde("haltung", f"{name} und wieder aufstehen", geht,
                   f"tiefster Rumpf {unten:.3f} m (Ziel {soll}), sinkt max {sinken[0]:.2f} m/s (≤ {SINKEN_MAX}), Kraft max {k:.0f} N (≤ {KRAFT_FAKTOR * self.gewicht:.0f}), Stürze {st}",
                   sinken_max=round(sinken[0], 3), kraft_max_n=round(float(k), 1), hoehe=round(unten, 3), stuerze=st)

    def sitzen(self):
        self._haltung("sitzen")

    def liegen(self):
        self._haltung("liegen")

    def aufstehen(self):
        """Aus Bauch-, Rücken- und Seitenlage über den Studio-Schalter „selbst aufstehen“ (wie die Prüfung der Kette).
        Geht, wenn Momo vor Ablauf der 10 s des Studios aufrecht steht, ohne dass das Studio ihn hinstellt."""
        lagen = {"Bauchlage": ((0, 1, 0), math.pi / 2), "Rückenlage": ((0, 1, 0), -math.pi / 2), "Seitenlage links": ((1, 0, 0), math.pi / 2), "Seitenlage rechts": ((1, 0, 0), -math.pi / 2)}
        self.welt(0.6)
        for name, (achse, w) in lagen.items():
            self.S.setze_aufstehen(True)
            self.lauf.zuruecksetzen(); self.S._liegt_s = 0.0
            d = self.S.d
            d.qpos[3:7] = [math.cos(w / 2)] + [math.sin(w / 2) * a for a in achse]
            d.qpos[2] = 0.12
            mujoco.mj_forward(self.S.m, d); self.lauf.obs = self.lauf._beobachtung()
            sinken, kraefte, hingestellt = [0.0], [], [False]
            def messen(t):
                if t >= 0.5:
                    sinken[0] = max(sinken[0], -float(d.qvel[2])); kraefte.append(self.kontaktkraft())
                if self.S.ereignis and "steht wieder" in self.S.ereignis["text"]:
                    hingestellt[0] = True
            self.S.ereignis = None
            self.laufen(9.5, jeder=messen)
            oben = d.site_xmat[self.lauf.imu].reshape(3, 3).T @ np.array([0, 0, -1.0])
            steht = bool(oben[2] < -math.cos(math.radians(30)) and d.qpos[2] > 0.13 and not hingestellt[0])
            k = np.convolve(kraefte, np.ones(5) / 5, "valid").max() if len(kraefte) >= 5 else 0.0
            geht = steht and sinken[0] <= SINKEN_MAX and k <= KRAFT_FAKTOR * self.gewicht
            self.melde("aufstehen", f"aufstehen aus {name}", geht,
                       f"{'steht' if steht else 'steht nicht'} nach 9,5 s, sinkt max {sinken[0]:.2f} m/s, Kraft max {k:.0f} N (≤ {KRAFT_FAKTOR * self.gewicht:.0f})",
                       steht=steht, sinken_max=round(sinken[0], 3), kraft_max_n=round(float(k), 1))
        self.S.setze_aufstehen(False)


ALLE = ("stillstand", "kopfauto", "wohnung", "draussen", "haus", "park", "greifdinge", "tragen", "gehen", "drehen", "rampe", "ball", "kiste", "gesten", "sitzen", "liegen", "aufstehen")


def tabelle(erg, onnx):
    z = [f"# Studio-Abnahme {os.path.basename(onnx)}", "", f"Stand {_wanduhr.strftime('%d.%m.%Y %H:%M')} · Weg wie im Studio "
         "(pad.js → Fahrkurve → Rampe → Policy, Studio-Welt aus welt.py), ohne Browser.", "",
         "| Fähigkeit | Ergebnis | Messwert |", "|---|---|---|"]
    z += [f"| {e['faehigkeit']} | {'geht' if e['geht'] else '**geht nicht**'} | {e['wert']} |" for e in erg]
    return "\n".join(z) + "\n"


def main():
    a = argparse.ArgumentParser()
    a.add_argument("onnx")
    a.add_argument("--json")
    a.add_argument("--md")
    a.add_argument("--nur", default=",".join(ALLE))
    a.add_argument("--pruefe", default="")
    x = a.parse_args()
    ab = Abnahme(x.onnx)
    nur = [n for n in x.nur.split(",") if n]
    print(f"Studio-Abnahme {x.onnx}: {', '.join(nur)}", flush=True)
    for n in nur:
        getattr(ab, n)()
    pruefe = [n for n in x.pruefe.split(",") if n]
    for immer in ("stillstand", "kopfauto"):                # gelten für jede Stufe (kopfauto nur, wenn die Policy kopf_direkt hat)
        if pruefe and immer in nur and immer not in pruefe and any(e["gruppe"] == immer for e in ab.erg):
            pruefe.append(immer)
    zaehlt = [e for e in ab.erg if e["gruppe"] in pruefe]
    bestanden = bool(zaehlt) and all(e["geht"] for e in zaehlt) if pruefe else None
    aus = dict(onnx=os.path.basename(x.onnx), zeit=_wanduhr.strftime("%Y-%m-%d %H:%M"), pruefe=pruefe, bestanden=bestanden, ergebnisse=ab.erg)
    if x.json:
        json.dump(aus, open(x.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if x.md:
        open(x.md, "w", encoding="utf-8").write(tabelle(ab.erg, x.onnx))
    kurz = [f"{e['gruppe']} {sum(f['geht'] for f in ab.erg if f['gruppe'] == e['gruppe'])}/{sum(1 for f in ab.erg if f['gruppe'] == e['gruppe'])}"
            for e in {e['gruppe']: e for e in ab.erg}.values()]
    print("ERGEBNIS: " + ("bestanden" if bestanden else "nicht bestanden" if bestanden is False else "ohne Wertung") + " | " + " | ".join(kurz), flush=True)
    sys.exit(0 if bestanden in (True, None) else 1)


if __name__ == "__main__":
    main()
