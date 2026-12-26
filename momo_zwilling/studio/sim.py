"""Momo-Studio: Simulation im Hintergrund. Liefert Körperlagen für die 3D-Ansicht im Browser.

Modi
  pose    Gelenke direkt setzen (Momo hängt fest in der Grundhaltung), keine Physik
  physik  MuJoCo läuft, die Gelenkregler sind Sollwerte der Servos (Momo kann umfallen)
  geste   eine Geste abspielen (ohne Physik); einmalig oder in Schleife (Editor-Vorschau)
  policy  eine trainierte Policy (ONNX) läuft auf CPU-MuJoCo (Klasse Laeufer), Steuerung wie am echten Momo:
          Fahrbefehl vx, vy, wz vom Controller, Antennen über LT/RT, Gesten auf Armen und Antennen während des Laufens;
          dazu im Studio Kopf (direkt an die Kopfservos) und Arme per Knüppel sowie die Vorführung (auto)

Die Szene ist ausgabe/modell/scene_studio.xml (welt.py): Momo plus die Gegenstände aus daten/studio_welt.json.
"""
import glob
import math
import os
import re
import threading
import time

import mujoco
import numpy as np

from .. import fahrkurve, pfade
from . import bewegungen as B, physik, welt as W

KOPF = B.KOPF
GRENZE_VX, GRENZE_VY, GRENZE_WZ = 0.15, 0.2, 1.0           # wie Runtime (xbox_controller.py) und controller.py
GESTE_POSE_MIN_S = 0.3                                      # s je Pose einer Geste beim Laufen (wie im Training)
def _zahl(v, vorgabe=0.0):
    """Endliche Zahl oder die Vorgabe."""
    if isinstance(v, bool):
        return vorgabe
    try:
        x = float(v)
    except (TypeError, ValueError):
        return vorgabe
    return x if math.isfinite(x) else vorgabe


ANTENNE_MAX = 110.0                                         # Antennen voll hoch (Grad über der Ruhe)
ANTENNE_UNTEN = -0.22                                       # Anteil von ANTENNE_MAX nach unten (−24°, Gelenk ab −15° absolut)
# Kopfbereich per Controller (Grad bei vollem Ausschlag, Tempo, Anteil beim Laufen): daten/training_stufen.yaml, Block kopf. Vorzeichen wie im Modell: Nicken + = hoch.
BLICK_VORAUS_S, BLICK_MAX = 0.35, np.radians(20)            # Blick voraus beim Laufen: Gier = 0,35 s × Drehrate + halber Seitwärtswinkel
KOPF_LAUFEN_ALT = 0.25                                      # Policies ohne kopf_direkt: Anteil beim Laufen (sonst kippt Momo)
KOPF_GESTE = 0.4                                            # Anteil der Kopfbewegung einer Geste, während die Policy läuft
ARM_NAMEN = ("hoch", "seit", "ellbogen", "greifer")
# Vorführung (Seite Training): Fahrbefehle im Wechsel (Dauer s, vx, vy, wz als Anteil der Grenzen)
VORFUEHRUNG = [(1.5, 0, 0, 0), (4, 1, 0, 0), (2.5, 0.6, 0, 0.8), (3, 1, 0, 0), (2, 0, 1, 0), (2.5, 0, 0, -1), (3, -1, 0, 0), (2, 0, -1, 0)]


class Sim:
    def __init__(self):
        self.sperre = threading.RLock()
        self.modus = "pose"
        self.meldung = ""
        self.ereignis = None                                # {"text", "art", "t"}: zuletzt gedrückte Taste mit Wirkung
        self.kommando = np.zeros(3)                         # vx, vy, wz (Ist, mit Rampe)
        self.kommando_ziel = np.zeros(3)                    # Ziel aus dem Knüppel (daten/fahrkurve.yaml)
        self.fahrkurve = fahrkurve.laden(pfade.daten("fahrkurve.yaml"))
        self.antennen = np.zeros(2)                         # LT, RT: 0 … 1
        self.kopf = np.zeros(3)                             # Gier, Nicken (hoch +), Rollen: −1 … 1 vom Controller
        self.arme = {"l": dict.fromkeys(ARM_NAMEN, 0.0), "r": dict.fromkeys(ARM_NAMEN, 0.0)}
        self.auto = False                                   # Vorführung: Momo fährt von selbst ein Muster
        self._kopf_ist = np.zeros(4)                        # geglättete Kopfziele (Hals, Nicken, Gier, Rollen), rad
        self._kopf_pose_aktiv = False                       # Posen-Modus: Kopf kam zuletzt vom Controller, beim Loslassen gerade
        self._kopf_direkt = False                           # Policy aus dem Lernplan mit kopf_direkt: Kopf nie der Policy überlassen
        self._arme_gelernt = False                          # Policy hat Arme beim Laufen gelernt (arme_direkt), sonst Arme nur im Stand
        self.hinweis = ""
        self.kopf_bereich = kopf_bereich()
        self.arm_bereich = arm_bereich()
        self.pausiert = False
        # trainierte Fähigkeiten ab Stufe 20–22 (Policy mit 140 Eingängen): Haltung, Ball schieben, selbst aufstehen
        self.haltung = "stehen"                             # stehen | sitzen | liegen
        self.ballmodus = False
        self.selbst_aufstehen = False
        self._liegt_s = 0.0
        self._sanft_frei = False                            # Policy hat die sanfte Prüfung bestanden (<onnx>.sanft.json)
        self.version = 0
        self.welt = W.speichern(W.einraeumen(W.aufgeraeumt(W.lesen())))   # Start aufgeräumt, erst was beim Spielen abgelegt wird, liegt herum
        self.policy_name = None
        self._policy = None
        self._geste = None
        self._overlay = None                                # Geste auf Armen/Antennen während der Policy läuft
        self._nach_geste = "pose"
        self.laden()
        threading.Thread(target=self._schleife, daemon=True).start()

    # ------------------------------------------------------------------ Modell und Welt
    def laden(self, welt=None):
        with self.sperre:
            spec, self.welt = W.szene(welt if welt is not None else self.welt, getattr(self, "m", None))
            self.m = spec.compile()
            self.physik_setzen()
            self.d = mujoco.MjData(self.m)
            self.key = mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_KEY, "home")
            mujoco.mj_resetDataKeyframe(self.m, self.d, self.key)
            mujoco.mj_forward(self.m, self.d)
            self.q0 = self.d.qpos.copy()
            # Momo zuerst, dahinter lose Körper (Bälle, Autos): deren Lage gehört der Physik, auch wenn Momo steht
            lose = [j for j in range(self.m.njnt) if self.m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE and self.m.body_parentid[self.m.jnt_bodyid[j]] == 0
                    and self.m.body(self.m.jnt_bodyid[j]).name.startswith(("ball", "ding_"))]
            self.nq_momo = min((self.m.jnt_qposadr[j] for j in lose), default=self.m.nq)
            self.nv_momo = min((self.m.jnt_dofadr[j] for j in lose), default=self.m.nv)
            self.gelenke = [self.m.joint(i).name for i in range(self.m.njnt) if self.m.jnt_type[i] == mujoco.mjtJoint.mjJNT_HINGE]
            self.akt = {self.m.actuator(i).name: i for i in range(self.m.nu)}
            self.ziel = self._ziel_home()
            vorher = self.policy_name if self.modus in ("policy", "laedt") else None
            self.modus, self._policy, self._geste, self._overlay = "pose", None, None, None
            self.version += 1
            self.meldung = "Welt neu aufgebaut" if self.version > 1 else "Modell geladen"
        if vorher:                                          # Policy lief: mit der neuen Welt weiterlaufen lassen
            self.setze_modus("policy", onnx=vorher)

    def physik_setzen(self):
        """Frisch übersetztes Modell self.m: gemessene Werte aus dem Datenblatt lesen (physik.py), noch nicht setzen. Bis der
        neue Laufstand freigegeben ist, rechnet das Studio mit der alten Physik und nur K-Laufstände mit der neuen."""
        self.werte = physik.lesen()
        self._physik_alt = {f: getattr(self.m, f).copy() for f in physik.FELDER}
        self._opt_alt = (self.m.opt.iterations, self.m.opt.ls_iterations)
        self.physik_neu, self.bremse = False, None

    def physik_umschalten(self, neu):
        if neu == self.physik_neu:
            return
        if neu:
            physik.setzen(self.m, self.werte)
            self.bremse = physik.Bremse(self.m, self.werte)
        else:
            for f, v in self._physik_alt.items():
                getattr(self.m, f)[:] = v
            self.m.opt.iterations, self.m.opt.ls_iterations = self._opt_alt
            mujoco.mj_setConst(self.m, mujoco.MjData(self.m))
            self.bremse = None
        self.physik_neu = neu

    def _ziel_home(self):
        return {g: float(self.d.qpos[self.m.jnt_qposadr[self.m.joint(g).id]]) for g in self.gelenke}

    def ding_bewegen(self, ding_id, dx, dy, v=(0.0, 0.0, 0.0)):
        """Gegenstand verschieben oder werfen, ohne die Szene neu zu übersetzen. Lose Körper (Ball, Auto) bekommen Lage und Wurf-
        geschwindigkeit v (m/s), feste Gegenstände werden im übersetzten Modell verschoben. → neue Welt"""
        with self.sperre:
            dinge = self.welt.get("dinge", [])
            i = next((k for k, d in enumerate(dinge) if d.get("id") == ding_id), None)
            if i is None:
                raise ValueError("unbekannter Gegenstand")
            d = dinge[i]
            neu = W.pruefen(dict(self.welt, dinge=[dict(x, pos=[x["pos"][0] + dx, x["pos"][1] + dy]) if k == i else x
                                                    for k, x in enumerate(dinge)]))["dinge"][i]
            hoeher, neu = neu.get("boden", 0.0) - d.get("boden", 0.0), neu["pos"]      # auf oder von einem Schrankbrett
            sx, sy = neu[0] - d["pos"][0], neu[1] - d["pos"][1]      # pruefen schiebt aus Möbeln und vom Startplatz weg
            baelle = sum(1 for x in dinge[:i] if x.get("art") == "ball")
            koerper = W.ball_koerper(baelle) if d.get("art") == "ball" else (f"ding_{i}_{d['art']}" if d.get("art") in W.LOSE + W.LOSE_GREIF else None)
            b = mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_BODY, koerper) if koerper else -1
            if b >= 0:
                j = self.m.body_jntadr[b]
                qa, va = self.m.jnt_qposadr[j], self.m.jnt_dofadr[j]
                v = [float(np.clip(_zahl(x), -6.0, 6.0)) for x in v]       # Wurf höchstens 6 m/s je Richtung
                self.d.qpos[qa:qa + 2] = neu
                self.d.qpos[qa + 2] += hoeher + 0.03                                    # knapp über dem Boden ablegen, fällt dann
                self.d.qvel[va:va + 6] = v + [0.0, 0.0, 0.0]
                if self.key >= 0:                                              # „Aufstellen“ legt ihn hierhin zurück
                    self.m.key_qpos[self.key][qa:qa + 2] = neu
                    self.m.key_qpos[self.key][qa + 2] += hoeher
                self.q0[qa:qa + 2] = neu
                self.q0[qa + 2] += hoeher
            else:
                kopf = f"ding_{i}_"
                for g in range(self.m.ngeom):
                    n = self.m.geom(g).name
                    if self.m.geom_bodyid[g] == 0 and (n == kopf.rstrip("_") or n.startswith(kopf)):
                        self.m.geom_pos[g][0] += sx
                        self.m.geom_pos[g][1] += sy
            mujoco.mj_forward(self.m, self.d)
            dinge = [dict(x, pos=list(neu)) if k == i else x for k, x in enumerate(dinge)]
            self.welt = W.speichern(dict(self.welt, dinge=dinge))
            return self.welt

    def zu_momo_werfen(self, staerke=0.5, ding_id=None):
        """Controller (rechten Stick drücken, halten, loslassen): den gewählten oder den nächsten losen Gegenstand Momo
        zuwerfen. staerke 0 … 1 aus der Haltedauer; Ziel ist ein Punkt 25 cm vor Momo, Bogen nach oben. → (id, Geschwindigkeit)"""
        with self.sperre:
            rumpf = mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_BODY, "trunk_assembly")
            momo = self.d.xpos[rumpf][:2].copy() if rumpf >= 0 else np.zeros(2)
            vorn = self.d.xmat[rumpf].reshape(3, 3)[:2, 0] if rumpf >= 0 else np.array([1.0, 0.0])
            ziel = momo + 0.25 * vorn / max(np.linalg.norm(vorn), 1e-6)
            kandidaten = []
            for i, d in enumerate(self.welt.get("dinge", [])):
                baelle = sum(1 for x in self.welt["dinge"][:i] if x.get("art") == "ball")
                name = W.ball_koerper(baelle) if d["art"] == "ball" else (f"ding_{i}_{d['art']}" if d["art"] in W.LOSE + W.LOSE_GREIF else None)
                b = mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_BODY, name) if name else -1
                if b >= 0:
                    kandidaten.append((d["id"], b, float(np.linalg.norm(self.d.xpos[b][:2] - momo))))
        if not kandidaten:
            raise ValueError("kein Spielzeug zum Werfen in der Welt")
        wahl = next((k for k in kandidaten if k[0] == ding_id), None) or min(kandidaten, key=lambda k: k[2])
        with self.sperre:
            von = self.d.xpos[wahl[1]][:2].copy()
        weg = ziel - von
        dauer = 0.45 + 0.35 * (1 - float(np.clip(staerke, 0, 1)))       # stärker = flacher und schneller
        v = [float(weg[0] / dauer), float(weg[1] / dauer), 9.81 * dauer / 2]
        self.ding_bewegen(wahl[0], 0.0, 0.0, v)
        return wahl[0], v

    def welt_setzen(self, w):
        w = W.pruefen(w)
        W.speichern(w)
        self.laden(w)
        return self.welt

    def szene(self):
        """Statische Beschreibung für den Browser: sichtbare Geoms je Körper, Gelenke, Gesten, Policies, Gegenstände."""
        m = self.m
        geoms = []
        for g in range(m.ngeom):
            if m.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH or m.geom_group[g] not in (1, 2):
                continue
            mat = m.geom_matid[g]
            rgba = (m.mat_rgba[mat] if mat >= 0 else m.geom_rgba[g]).tolist()
            geoms.append(dict(mesh=int(m.geom_dataid[g]), koerper=int(m.geom_bodyid[g]), pos=m.geom_pos[g].tolist(),
                              quat=m.geom_quat[g].tolist(), rgba=[round(x, 3) for x in rgba]))
        gel = []
        for n in self.gelenke:
            j = m.joint(n).id
            lo, hi = m.jnt_range[j]
            gel.append(dict(name=n, label=B.NAMEN.get(K_GESTE.get(n, n), n), min=round(math.degrees(lo), 1),
                            max=round(math.degrees(hi), 1), wert=round(math.degrees(self.ziel[n]), 1), gruppe=_gruppe(n)))
        return dict(version=self.version, koerper=[m.body(i).name for i in range(m.nbody)], geoms=geoms, gelenke=gel,
                    gesten=[dict(name=g["name"], gruppe=g["gruppe"], quelle=g["quelle"], dauer=g["dauer"]) for g in B.liste()],
                    policies=policies(), policy_standard=policy_standard(), policy_katalog=policy_katalog(), masse_kg=round(float(sum(m.body_mass[b] for b in range(m.nbody) if not m.body(b).name.startswith(("ball", "ding_")))), 3), welt=self.welt,
                    dinge=W.fuer_browser(self.welt), raeume=W.raeume_wahl(), raeume_nur_app=list(W.RAEUME_NUR_APP), starts={r: [dict(name=x["name"], titel=x["titel"]) for x in W.starts(r)] for r in W.RAEUME if W.starts(r)}, display=self._display(), arten={k: dict(name=v[0], mass=v[1], farbe=v[2]) for k, v in W.ARTEN.items()})

    def _display(self):
        """Lage des Displays am Kopf (für Momos Gesicht im 3D-Bild): Kaufteil mit der Farbe #0a0a0c in kaufteile.yaml.
        Gibt Mitte der Vorderseite, Breite, Höhe (sichtbare Fläche) und die Achsen im Kopf-Körper zurück, sonst None."""
        m = self.m
        b = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "head_assembly")
        if b < 0:
            return None
        alle, disp = [], None
        for g in range(m.ngeom):
            if m.geom_bodyid[g] != b or m.geom_dataid[g] < 0 or m.geom_group[g] not in (1, 2):
                continue
            i = m.geom_dataid[g]
            R = np.zeros(9)
            mujoco.mju_quat2Mat(R, m.geom_quat[g])
            pkt = m.mesh_vert[m.mesh_vertadr[i]:m.mesh_vertadr[i] + m.mesh_vertnum[i]] @ R.reshape(3, 3).T + m.geom_pos[g]
            alle.append(pkt)
            if m.mesh(i).name.endswith("0a0a0c"):
                disp = pkt
        if disp is None:
            return None
        lo, hi = disp.min(0), disp.max(0)
        mitte, aus = (lo + hi) / 2, hi - lo
        reihe = np.argsort(aus)                                # dünnste Achse = Normale, längste = Breite
        n, hoch, quer = np.zeros(3), np.zeros(3), np.zeros(3)
        n[reihe[0]] = 1.0 if mitte[reihe[0]] > np.vstack(alle).mean(0)[reihe[0]] else -1.0
        welt = self.d.xmat[b].reshape(3, 3)
        hoch[reihe[1]] = 1.0 if welt[2, reihe[1]] >= 0 else -1.0
        quer = np.cross(hoch, n)
        vorn = mitte + n * (aus[reihe[0]] / 2 + 0.0006)
        return dict(mitte=[round(float(x), 5) for x in vorn], breite=round(float(aus[reihe[2]]) * 0.83, 4),
                    hoehe=round(float(aus[reihe[1]]) * 0.81, 4), rechts=quer.tolist(), oben=hoch.tolist(), normal=n.tolist())

    def netz(self, i):
        """Netz i wie MuJoCo es verwendet (Eckpunkte float32, Dreiecke uint32), als Bytes: n_v, n_f, v…, f…"""
        m = self.m
        va, vn = m.mesh_vertadr[i], m.mesh_vertnum[i]
        fa, fn = m.mesh_faceadr[i], m.mesh_facenum[i]
        v = m.mesh_vert[va:va + vn].astype(np.float32)
        f = m.mesh_face[fa:fa + fn].astype(np.uint32)
        return np.array([vn, fn], np.uint32).tobytes() + v.tobytes() + f.tobytes()

    # ------------------------------------------------------------------ Steuerung
    def setze_modus(self, modus, geste=None, onnx=None, geste_daten=None, schleife=False, auto=False):
        with self.sperre:
            self.auto = bool(auto) and modus == "policy"
            if modus not in ("pose", "physik", "geste", "policy"):
                raise ValueError(f"unbekannter Modus {modus}")
            if modus == "geste":
                g = geste_daten or B.alle().get(geste)
                if not g:
                    raise ValueError(f"Geste „{geste}“ gibt es nicht")
                if self.modus in ("pose", "physik"):
                    self._nach_geste = self.modus
                self._geste = dict(name=geste or "Vorschau", g=g, t0=time.time(), schleife=schleife)
                mujoco.mj_resetDataKeyframe(self.m, self.d, self.key)
                self.modus = "geste"
                self.meldung = f"Geste „{geste or 'Vorschau'}“"
                return
            mujoco.mj_resetDataKeyframe(self.m, self.d, self.key)
            if self.bremse:
                self.bremse.start(self.d.ctrl)
            self.ziel = self._ziel_home()
            self._geste, self._policy, self._overlay = None, None, None
            self.kommando[:] = 0
            self.kommando_ziel[:] = 0
            self.kopf[:] = 0
            self._kopf_ist[:] = 0
            for seite in self.arme.values():
                seite.update(dict.fromkeys(ARM_NAMEN, 0.0))
            self.pausiert = False
            if modus == "policy":
                self.meldung = "Policy wird geladen (beim ersten Mal 10–60 s) …"
                self.modus = "laedt"
                threading.Thread(target=self._policy_laden, args=(onnx,), daemon=True).start()
                return
            self.modus = modus
            self.meldung = {"pose": "Gelenke direkt (ohne Physik)", "physik": "Physik läuft – Regler sind Servo-Sollwerte"}[modus]

    def setze_gelenke(self, werte_grad):
        with self.sperre:
            for n, v in werte_grad.items():
                x = _zahl(v, None)
                if n in self.ziel and x is not None:            # ungültiger Wert: Gelenk behält sein Ziel
                    lo, hi = self.m.jnt_range[self.m.joint(n).id]
                    self.ziel[n] = float(np.clip(math.radians(x), lo, hi))

    def setze_stellung(self, werte_gesten):
        """Editor: Gelenkwerte in Gesten-Namen (Grad) als Pose zeigen."""
        with self.sperre:
            if self.modus not in ("pose", "physik"):
                self.setze_modus("pose")
            self.setze_gelenke({B.modell_name(k): v for k, v in werte_gesten.items()})

    def eingabe(self, vx=0.0, vy=0.0, wz=0.0, lt=0.0, rt=0.0, kopf=None, arme=None):
        """Controller oder Tastatur: Knüppel (−1 … 1), Schultertasten unten (0 … 1); im Kopf- und Arm-Modus zusätzlich
        kopf = [Gier, Nicken, Rollen] und arme = {"l": {hoch, seit, ellbogen, greifer}, "r": …} (alles −1 … 1)."""
        with self.sperre:
            # stufenlos: Expo-Kurve und Höchsttempo aus daten/fahrkurve.yaml; die Totzone hat pad.js schon abgezogen
            # ungültige Werte (NaN, unendlich, Text) zählen wie losgelassen = 0
            vx, vy, wz, lt, rt = (_zahl(x) for x in (vx, vy, wz, lt, rt))
            self.kommando_ziel[:] = fahrkurve.befehl(vx, vy, wz, self.fahrkurve, totzone=0.0)
            self.antennen[:] = [float(np.clip(lt, ANTENNE_UNTEN, 1)), float(np.clip(rt, ANTENNE_UNTEN, 1))]
            self.kopf[:] = np.clip(np.array([_zahl(x) for x in (list(kopf or []) + [0, 0, 0])[:3]], dtype=float), -1, 1)
            for seite in ("l", "r"):
                quelle = (arme or {}).get(seite) or {}
                for n in ARM_NAMEN:
                    self.arme[seite][n] = float(np.clip(_zahl(quelle.get(n, 0.0)), -1, 1))
            if any(self.kommando_ziel) or any(self.kopf) or self._arme_aktiv():
                self.auto = False                           # wer selbst steuert, beendet die Vorführung
            if self.modus in ("pose", "physik"):
                # LT = rechte Antenne, RT = linke Antenne (wie am Gerät); 0 = Ruhestellung aus der Grundhaltung
                for name, wert in (("right_antenna", lt), ("left_antenna", rt)):
                    if name in self.ziel:
                        basis = float(self.q0[self.m.jnt_qposadr[self.m.joint(name).id]])
                        lo, hi = self.m.jnt_range[self.m.joint(name).id]
                        self.ziel[name] = float(np.clip(basis + math.radians(ANTENNE_MAX) * wert, lo, hi))
                # ohne Laufprogramm dreht wz nichts; pad.js schickt wz und Kopf-Gier mit gleichem Vorzeichen
                if self.kopf[0] == 0 and wz != 0:
                    self.kopf[0] = float(np.clip(wz, -1, 1))
                if any(self.kopf):
                    for name, v in zip(KOPF, self._kopf_soll()):
                        self.ziel[name] = float(v)
                    self._kopf_pose_aktiv = True
                elif self._kopf_pose_aktiv:
                    # nur einmal nach dem Loslassen, sonst überschreibt es Posen aus dem Editor (setze_stellung)
                    for name in KOPF:
                        if name in self.ziel:
                            self.ziel[name] = float(self.q0[self.m.jnt_qposadr[self.m.joint(name).id]])
                    self._kopf_pose_aktiv = False
                if arme is not None:
                    for name, v in self._arm_soll().items():
                        self.ziel[name] = v

    def _arme_aktiv(self):
        return any(abs(v) > 1e-3 for seite in self.arme.values() for v in seite.values())

    def _arm_soll(self):
        """Armgelenke aus den Knüppeln (rad) im Bereich der yaml (Block arme:): hoch → Schulter nach vorn/oben, seit →
        abspreizen, ellbogen → beugen, greifer → auf."""
        b, aus = self.arm_bereich, {}
        sn, ss, el, gr = b["schulter_nicken"], b["schulter_seit"], b["ellbogen"], b["greifer"]
        for seite, vor in (("l", "left_"), ("r", "right_")):
            a = self.arme[seite]
            hoch = a["hoch"]
            aus[vor + "shoulder_pitch"] = math.radians(sn[0] * hoch if hoch > 0 else -sn[1] * hoch)
            aus[vor + "shoulder_roll"] = math.radians(ss[0] + (ss[1] - ss[0]) * abs(a["seit"]))
            aus[vor + "elbow"] = math.radians(el[0] * max(0.0, a["ellbogen"]))
            aus[vor + "gripper"] = math.radians(gr[0] * max(0.0, a["greifer"]))
        return aus

    def _kopf_soll(self):
        """Kopfziele (Hals, Nicken, Gier, Rollen) in rad aus dem Controller (−1 … 1, Nicken hoch +) im Bereich der yaml."""
        gier, nick, roll = self.kopf
        b = self.kopf_bereich
        def achse(x, lo_hi):
            lo, hi = lo_hi
            return math.radians(hi * x if x > 0 else -lo * x)
        return np.array([0.0, achse(nick, b["nicken"]), achse(gier, b["gieren"]), achse(roll, b["rollen"])])

    def geste_ausloesen(self, name):
        """Taste mit einer Geste: läuft die Policy, spielen Arme und Antennen sie beim Laufen; sonst die ganze Geste."""
        g = B.alle().get(name)
        if not g:
            self.melde(f"Geste „{name}“ fehlt", "fehler")
            return
        with self.sperre:
            if self.modus == "laedt":                       # Policy lädt gerade: nicht dazwischenfunken
                return
            if self.modus == "policy":
                # beim Laufen nicht schneller als trainiert: je Pose mindestens GESTE_POSE_MIN_S (Training gesten_dauer_range ab 0,3 s)
                zeiten = sorted(float(k[0]) for k in g.get("keyframes") or [])
                luecke = min((b - a for a, b in zip(zeiten, zeiten[1:]) if b - a > 1e-6), default=GESTE_POSE_MIN_S)
                self._overlay = dict(name=name, g=g, t0=time.time(), f=max(1.0, GESTE_POSE_MIN_S / luecke))
            else:
                self.setze_modus("geste", geste=name)
        self.melde(f"Geste „{name}“", "geste")

    def pause(self):
        with self.sperre:
            self.pausiert = not self.pausiert
        self.melde("Momo hält an. A noch einmal: weiter." if self.pausiert else "Weiter.", "pause")

    def setze_haltung(self, haltung):
        with self.sperre:
            haltung = haltung if haltung in ("stehen", "sitzen", "liegen") else "stehen"
            if haltung != "stehen" and not self._sanft_frei:
                self.haltung = "stehen"
                self.melde("Sitzen/Liegen gesperrt: diese Policy hat die sanfte Prüfung (Stufe 21.1) nicht bestanden", "fehler")
                return
            self.haltung = haltung
            if self.haltung != "stehen":
                self.ballmodus = False
            self.melde({"stehen": "Momo steht auf", "sitzen": "Momo setzt sich", "liegen": "Momo legt sich hin"}[self.haltung])

    def setze_ballmodus(self, an):
        with self.sperre:
            self.ballmodus = bool(an)
            if self.ballmodus:
                self.haltung = "stehen"
            self.melde("Ball schieben an" if self.ballmodus else "Ball schieben aus")

    def setze_aufstehen(self, an):
        with self.sperre:
            self.selbst_aufstehen = bool(an)
            self.melde("Nach einem Sturz steht Momo selbst auf" if an else "Nach einem Sturz wird Momo hingestellt")

    def melde(self, text, art="satz"):
        self.ereignis = dict(text=text, art=art, t=time.time())

    def zuruecksetzen(self):
        with self.sperre:
            if self.modus == "policy" and self._policy:
                self._policy.zuruecksetzen()
                self.meldung = "zurückgesetzt"
                return
        self.setze_modus(self.modus if self.modus in ("pose", "physik") else "pose")

    # ------------------------------------------------------------------ Policy
    def _policy_laden(self, onnx):
        try:
            onnx = onnx or (policies() or [None])[0]
            if not onnx:
                raise RuntimeError("keine Policy (.onnx) in ausgabe/training – erst trainieren")
            pfad = onnx if os.path.isabs(onnx) else os.path.join(pfade.AUSGABE, onnx)
            rel = os.path.normpath(os.path.relpath(pfad, pfade.AUSGABE))
            # gesperrter Katalogeintrag bleibt gesperrt, auch über „Alle Trainingsstände“ oder als Standard
            if g := next((e["fehler"] for e in policy_katalog() if e["pfad"] == rel and e["fehler"]), None):
                raise RuntimeError(f"Dieser Laufstand ist gesperrt: {g}")
            with self.sperre:
                from . import k_laeufer
                k = k_laeufer.k_werte(pfad)
                self.physik_umschalten(bool(k))
                lauf = k_laeufer.KLaeufer(self.m, self.d, pfad, self.werte, k) if k else Laeufer(self.m, self.d, pfad)
                self._policy = lauf
                self.policy_name = onnx
                self._sanft_frei = sanft_freigegeben(pfad)
                self.haltung = "stehen"
                self._kopf_direkt = policy_kopf_direkt(onnx)
                self._arme_gelernt = policy_kopf_direkt(onnx, "arme_direkt")
                self.kopf_bereich = kopf_bereich()
                self.arm_bereich = arm_bereich()
                self._kopf_ist[:] = 0
                self.modus = "policy"
                self.meldung = f"Policy {os.path.basename(onnx)} – Controller oder W A S D, Q E"
        except Exception as e:                                                 # Fehler im Browser anzeigen, Studio läuft weiter
            with self.sperre:
                self.modus, self.meldung = "pose", f"Policy nicht geladen: {e}"

    def _gesten_ziel(self, lauf):
        """Zielstellung der 12 Gesten-Gelenke (Antennen, Arme), Radiant: Ruhe, laufende Geste, LT/RT."""
        ziel = lauf.ges_ruhe.copy()
        if self._overlay:
            o = self._overlay
            t = (time.time() - o["t0"]) / o.get("f", 1.0)
            if t > o["g"]["dauer"] + 0.3:
                self._overlay = None
            else:
                rad = B.in_radiant(B.stellung(o["g"], t))
                for i, n in enumerate(lauf.ges_namen):
                    if n in rad:
                        ziel[i] = rad[n]
        laeuft = bool(np.any(np.abs(self.kommando) > 1e-3))
        self.hinweis = "Arme beim Laufen: dieser Stand hat das nicht gelernt, die Arme bewegen sich nur im Stehen." \
            if self._arme_aktiv() and laeuft and not self._arme_gelernt else ""
        if self._arme_aktiv() and (self._arme_gelernt or not laeuft):
            soll = self._arm_soll()
            for i, n in enumerate(lauf.ges_namen):
                if n in soll:
                    ziel[i] = soll[n]
        for i, n in enumerate(lauf.ges_namen):
            if n == "right_antenna":
                ziel[i] += math.radians(ANTENNE_MAX) * self.antennen[0]
            elif n == "left_antenna":
                ziel[i] += math.radians(ANTENNE_MAX) * self.antennen[1]
        return ziel

    def _arm_nutzer(self):
        """Je Arm: steuert der Nutzer ihn (Knüppel, Halten/Greifer) oder läuft eine Geste? Dann hat das Vorrang vor der
        Policy (nur bei Policies mit Armen, Lernplan Stufe 7). Am Gerät gilt dieselbe Regel."""
        return (True, True)

    def _kopf_ziel(self):
        """Kopf während die Policy läuft, direkt an die Kopfservos, geglättet (Tempo aus der yaml).
        Policy aus dem Lernplan mit kopf_direkt: Kopf immer direkt (ohne Eingabe gerade), beim Laufen der Anteil aus der
        yaml, alles im Bereich der yaml, in dem sie trainiert wurde. Ältere Policies: ohne Eingabe stellt die Policy den
        Kopf selbst (None), beim Laufen KOPF_LAUFEN_ALT. Kopfanteile von Gesten nur im Stand."""
        b = self.kopf_bereich
        laeuft = bool(np.any(np.abs(self.kommando) > 1e-3))
        anteil = (b["laufen_faktor"] if self._kopf_direkt else KOPF_LAUFEN_ALT) if laeuft else 1.0
        soll = self._kopf_soll() * anteil
        if self._kopf_direkt and laeuft and not np.any(np.abs(soll) > 1e-4):
            # Hinschauen, wohin er läuft: Kopf dreht in Lauf- und Drehrichtung vor
            vx, vy, wz = self.kommando
            gier = BLICK_VORAUS_S * wz + 0.5 * np.arctan2(vy, abs(vx) + 1e-6)
            soll = soll.copy(); soll[KOPF.index("head_yaw")] = np.clip(gier, -BLICK_MAX, BLICK_MAX)
        if self._overlay and not laeuft:
            o = self._overlay
            rad = B.in_radiant(B.stellung(o["g"], time.time() - o["t0"]))
            soll = soll + KOPF_GESTE * np.array([rad.get(n, 0.0) for n in KOPF])
        if self._kopf_direkt:
            lo = np.radians([b["hals"][0], b["nicken"][0], b["gieren"][0], b["rollen"][0]]) * anteil
            hi = np.radians([b["hals"][1], b["nicken"][1], b["gieren"][1], b["rollen"][1]]) * anteil
            soll = np.clip(soll, lo, hi)
        schritt = b["tempo_rad_s"] * Laeufer.CTRL_DT
        self._kopf_ist += np.clip(soll - self._kopf_ist, -schritt, schritt)
        if not self._kopf_direkt and not np.any(np.abs(soll) > 1e-4) and not np.any(np.abs(self._kopf_ist) > 1e-4):
            return None
        return self._kopf_ist.copy()

    def _vorfuehrung(self, t):
        gesamt = sum(x[0] for x in VORFUEHRUNG)
        t %= gesamt
        for dauer, vx, vy, wz in VORFUEHRUNG:
            if t < dauer:
                return np.array([vx * GRENZE_VX, vy * GRENZE_VY, wz * GRENZE_WZ])
            t -= dauer

    def _policy_schritt(self):
        lauf = self._policy
        if self.auto:
            self.kommando[:] = self._vorfuehrung(lauf.schritte * lauf.ctrl_dt)
        else:                                               # Rampe gegen Ruckeln (daten/fahrkurve.yaml)
            self.kommando[:] = fahrkurve.rampe(self.kommando, self.kommando_ziel, lauf.ctrl_dt, self.fahrkurve)
        kmd = self.kommando
        if lauf.erweitert:                                  # Haltung und Ball wie im Training (Stufe 21/22)
            lauf.haltung[:] = [self.haltung == "sitzen", self.haltung == "liegen"]
            lauf.ball_modus = 1.0 if self.ballmodus else 0.0
            if self.ballmodus:                              # Ball schieben: kein Fahrbefehl, Momo geht selbst zum Ball
                kmd = np.zeros(3)
        tempo = W.tempo_zone(self.welt, float(self.d.qpos[0]), float(self.d.qpos[1])) if self.welt else None
        weite = math.hypot(kmd[0], kmd[1])
        if tempo is not None and weite > 0.01:              # Tempozone im Trainingsraum: Richtung bleibt, das Tempo gibt der Boden vor
            kmd = np.array([kmd[0] * tempo / weite, kmd[1] * tempo / weite, kmd[2]])
        gefallen = lauf.schritt(kmd, self._gesten_ziel(lauf), self._kopf_ziel(), arm_nutzer=self._arm_nutzer())
        if gefallen and self.selbst_aufstehen and self._liegt_s < 10.0:
            # Stufe 20: Policy steht selbst auf; nach 10 s ohne Erfolg doch hinstellen
            if self._liegt_s == 0.0:
                self.melde("Momo ist umgefallen – versucht aufzustehen", "fehler")
            self._liegt_s += lauf.ctrl_dt
        elif gefallen:
            lauf.zuruecksetzen()
            self._liegt_s = 0.0
            self.melde("Momo ist umgefallen – steht wieder", "fehler")
        else:
            if self._liegt_s > 0:
                self.melde("Momo ist wieder aufgestanden")
            self._liegt_s = 0.0
        return lauf.ctrl_dt

    # ------------------------------------------------------------------ Schleife
    def _schleife(self):
        while True:
            t0 = time.time()
            dt = 1 / 50
            self._takt_dt = dt
            with self.sperre:
                try:
                    if self.pausiert:
                        pass
                    elif self.modus == "pose":
                        self._pose(dt)
                    elif self.modus == "physik":
                        ziele = self.d.ctrl.copy()
                        for n, v in self.ziel.items():
                            if n in self.akt:
                                ziele[self.akt[n]] = v
                        for _ in range(int(dt / self.m.opt.timestep)):
                            if self.bremse:
                                self.bremse.schritt(self.m, self.d, ziele)
                            else:
                                self.d.ctrl[:] = ziele
                                mujoco.mj_step(self.m, self.d)
                    elif self.modus == "geste":
                        self._geste_schritt()
                    elif self.modus == "policy" and self._policy:
                        dt = self._policy_schritt()
                except Exception as e:
                    self.modus, self.meldung = "pose", f"Fehler in der Simulation: {e}"
            time.sleep(max(0.0, dt - (time.time() - t0)))

    def _pose(self, dt=0.0):
        self.d.qpos[:self.nq_momo] = self.q0[:self.nq_momo]
        for n, v in self.ziel.items():
            self.d.qpos[self.m.jnt_qposadr[self.m.joint(n).id]] = v
        self._lose_weiter(dt)

    def _lose_weiter(self, dt):
        """Momo steht still (Pose, Geste), Ball und Auto rollen, fallen und prallen weiter ab, auch an Momo: Momos Lage wird
        nach jedem Teilschritt zurückgesetzt."""
        if self.nq_momo >= self.m.nq or dt <= 0:
            mujoco.mj_forward(self.m, self.d)
            return
        momo = self.d.qpos[:self.nq_momo].copy()
        for _ in range(max(1, int(dt / self.m.opt.timestep))):
            self.d.qvel[:self.nv_momo] = 0.0
            mujoco.mj_step(self.m, self.d)
            self.d.qpos[:self.nq_momo] = momo
        self.d.qvel[:self.nv_momo] = 0.0
        mujoco.mj_forward(self.m, self.d)

    def _geste_schritt(self):
        g = self._geste
        t = time.time() - g["t0"]
        dauer = g["g"]["dauer"]
        if t > dauer + 0.6:
            if g["schleife"]:
                g["t0"] = time.time()
                t = 0.0
            else:
                self.modus = self._nach_geste
                self.ziel = self._ziel_home()
                self.meldung = "bereit"
                return
        self.d.qpos[:self.nq_momo] = self.q0[:self.nq_momo]
        for k, v in B.in_radiant(B.stellung(g["g"], min(t, dauer))).items():
            j = mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_JOINT, k)
            if j >= 0:
                self.d.qpos[self.m.jnt_qposadr[j]] = v
        self._lose_weiter(getattr(self, "_takt_dt", 0.0))

    def bild(self):
        """Aktuelle Lage aller Körper (für den Browser)."""
        with self.sperre:
            return dict(modus=self.modus, meldung=self.meldung, version=self.version, pausiert=self.pausiert,
                        pos=np.round(self.d.xpos, 5).ravel().tolist(), quat=np.round(self.d.xquat, 5).ravel().tolist(),
                        hoehe=round(float(self.d.qpos[2]), 3), t=round(float(self.d.time), 2),
                        kommando=[round(float(x), 3) for x in self.kommando], ereignis=self.ereignis,
                        policy=self.policy_name if self.modus == "policy" else None, auto=self.auto,
                        geste=(self._overlay or self._geste or {}).get("name"),
                        ziel={n: round(math.degrees(v), 1) for n, v in self.ziel.items()} if self.modus in ("pose", "physik") else None,
                        hinweis=(getattr(self._policy, "hinweis_text", "") or self.hinweis) if self.modus == "policy" else "",
                        haltung=self.haltung, ballmodus=self.ballmodus, selbst_aufstehen=self.selbst_aufstehen,
                        kann_haltung=bool(self._policy is not None and self._policy.erweitert and self._sanft_frei))


K_GESTE = dict(B.K.GESTEN_NAME)                                                 # Modell-Gelenk → Gesten-Name (für Beschriftung)


class Laeufer:
    """Policy (ONNX) auf dem CPU-MuJoCo der Studio-Szene, Schritt für Schritt wie die Trainingsumgebung
    (playground_momo/momo/joystick.py: _get_obs, step) – ohne Rauschen und Schubser. Mit werte (physik.lesen, so im Studio)
    auch mit Servobremse und Verzug, sonst ohne beides (Prüfung der Kette mit älteren Stufen).

    Beobachtung (101): Kreisel 3, Beschleunigung 3, Befehl 7 (vx, vy, wz, Kopf 4), Gelenkwinkel − Grundhaltung 14,
    Gelenkgeschwindigkeit × 0,05 14, letzte drei Aktionen 3 × 14, Motorziele 14, Fußkontakt 2, Schrittphase 2.
    Policy mit Armen (Lernplan Stufe 7, arme_policy): 24 Aktionen und 32 Werte mehr (Armwinkel − Grundstellung 10,
    Armgeschwindigkeit × 0,05 10, letzte Arm-Aktion 10, je Arm „Nutzer steuert“ 2). Steuert der Nutzer einen Arm (Knüppel,
    Geste), fährt der Arm dessen Stellung und die Policy-Ausgabe für diesen Arm zählt nicht – wie im Training.
    """
    CTRL_DT, SIM_DT, AKTION_SKALA, MAX_V, V_SKALA, ARME_SKALA = 0.02, 0.002, 0.25, 5.24, 0.05, 0.6

    def __init__(self, m, d, onnx_pfad, werte=None):
        import onnxruntime
        from playground.momo import constants as C
        self.m, self.d = m, d
        self.ctrl_dt = self.CTRL_DT
        self.n_sub = round(self.CTRL_DT / self.SIM_DT)
        m.opt.timestep = self.SIM_DT
        akt = [m.actuator(i).name for i in range(m.nu)]
        self.pol_ids = np.array([akt.index(n) for n in C.POLICY_JOINTS])
        self.ges_ids = np.array([akt.index(n) for n in C.GESTEN_JOINTS])
        self.ges_namen = list(C.GESTEN_JOINTS)
        self.qadr = np.array([m.jnt_qposadr[m.joint(n).id] for n in C.POLICY_JOINTS])
        self.dadr = np.array([m.jnt_dofadr[m.joint(n).id] for n in C.POLICY_JOINTS])
        self.key = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_KEY, "home")
        self.default_full = np.array(m.key_ctrl[self.key])
        self.default_act = self.default_full[self.pol_ids]
        self.ges_ruhe = self.default_full[self.ges_ids].copy()
        self.gyro = self._sensor(C.GYRO_SENSOR)
        self.accel = self._sensor(C.ACCELEROMETER_SENSOR)
        self.fuesse = C.fuss_kontakt_geoms(m)               # je Fuß die Geoms mit Bodenkontakt (Sohlen-Kugeln)
        self.imu = m.site("imu").id
        # Fuß-Sites für die Sturzhöhe über dem Boden unter Momo (Steg 6.9 mit Abschnitten bis −12 cm, Gelände): Höhe der
        # Füße im Stand auf z = 0 aus dem Keyframe
        self.fuss_sites = [m.site(n).id for n in C.FEET_SITES]
        dk = mujoco.MjData(m)
        mujoco.mj_resetDataKeyframe(m, dk, self.key); mujoco.mj_forward(m, dk)
        self.fuss_null = float(dk.site_xpos[self.fuss_sites, 2].min())
        self.perioden_schritte = _perioden_schritte()
        self.sitzung = onnxruntime.InferenceSession(onnx_pfad, providers=["CPUExecutionProvider"])
        self.eingang = self.sitzung.get_inputs()[0].name
        n_obs = self.sitzung.get_inputs()[0].shape[-1]
        if isinstance(n_obs, int) and n_obs not in (101, 133, 140):
            raise RuntimeError(f"Policy erwartet {n_obs} Beobachtungswerte, Momo liefert 101 (mit Armen 133, mit Haltung/Ball 140) – nicht für Momo trainiert")
        self.arme = n_obs in (133, 140)
        self.erweitert = n_obs == 140                     # Stufe 21/22: Haltungsbefehl [sitzen, liegen] und Ball relativ zu Momo
        self.haltung = np.zeros(2)
        self.ball_modus = 0.0                             # 1 = Ball schieben (Training: ball_modus), sonst sieht die Policy keinen Ball
        self.ball_q = self.ball_v = None
        if mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "ball") >= 0:
            j = m.body("ball").jntadr[0]
            self.ball_q, self.ball_v = int(m.jnt_qposadr[j]), int(m.jnt_dofadr[j])
        arm = list(C.ARM_JOINTS)
        self.arm_ids = np.array([akt.index(n) for n in arm])
        self.arm_qadr = np.array([m.jnt_qposadr[m.joint(n).id] for n in arm])
        self.arm_dadr = np.array([m.jnt_dofadr[m.joint(n).id] for n in arm])
        self.arm_ruhe = self.default_full[self.arm_ids].copy()         # = Gesten-Zeile 0 (Grundstellung), im Training _arm_ruhe
        self.arm_lo, self.arm_hi = m.jnt_range[[m.joint(n).id for n in arm]].T
        self.arm_nutzer = np.ones(2)
        self.bremse = physik.Bremse(m, werte) if werte else None
        self.verz_ziel, self.verz_lage = (werte["verz_ziel"], werte["verz_lage"]) if werte else (0, 0)   # Takte zu 20 ms
        self.kopf_jetson, self.kopf_hz, self.kopf_frisch_s = False, 30.0, 0.5   # Hals am Jetson
        self.kopf_aus, self.kopf_rauschen = False, 0.0         # Meldung fehlt; Zufall auf die Kopf-Ausgabe (Prüfung)
        self.zuruecksetzen()

    def _sensor(self, name):
        s = self.m.sensor(name)
        return slice(self.m.sensor_adr[s.id], self.m.sensor_adr[s.id] + self.m.sensor_dim[s.id])

    def zuruecksetzen(self):
        mujoco.mj_resetDataKeyframe(self.m, self.d, self.key)
        mujoco.mj_forward(self.m, self.d)
        self.motor = self.default_full.copy()
        self.akt1 = np.zeros(len(self.pol_ids) + (len(self.arm_ids) if self.arme else 0))
        self.akt2 = np.zeros_like(self.akt1)
        self.akt3 = np.zeros_like(self.akt1)
        self.i = 0
        self.schritte = 0
        self.phase = np.zeros(2)
        self.befehl = np.zeros(7)
        self.kj_mel = self.d.qpos[self.qadr][5:9].copy()
        self.kj_mel_v, self.kj_mel_t, self.kj_takt = np.zeros(4), 0.0, 0.0
        if self.bremse:
            self.bremse.start(self.motor)
        self.lage_verlauf = []
        self.akt_verlauf = [self.akt1] * (self.verz_ziel + 1)
        self.obs = self._beobachtung()
        self.liegt = 0

    def _kontakt(self):
        k = np.zeros(2)
        for c in self.d.contact[:self.d.ncon]:
            for j, f in enumerate(self.fuesse):
                if (c.geom1 in f or c.geom2 in f) and c.dist < 0:
                    anderer = c.geom2 if c.geom1 in f else c.geom1
                    if self.m.body_weldid[self.m.geom_bodyid[anderer]] == 0:      # fest mit der Welt: Boden, Gegenstand (Fußschalter)
                        k[j] = 1.0
        return k

    def _beobachtung(self):
        sd = self.d.sensordata
        n = len(self.pol_ids)
        winkel, geschw, motor = self.d.qpos[self.qadr].copy(), self.d.qvel[self.dadr].copy(), self.motor[self.pol_ids].copy()
        if getattr(self, "kopf_jetson", False):              # Hals am Jetson: Kopf aus der Meldung, wie KopfVomJetson
            winkel[5:9] = self.kj_mel
            geschw[5:9] = self.kj_mel_v if self.kj_mel_t <= self.kopf_frisch_s else 0.0
            motor[5:9] = self.kj_mel                           # Rückenmark: init + 0·Skala + (Meldung − init)
        lage = np.hstack([sd[self.gyro], sd[self.accel]])
        self.lage_verlauf = ([lage] + (self.lage_verlauf or [lage] * self.verz_lage))[:self.verz_lage + 1]
        teile = [self.lage_verlauf[-1], self.befehl, winkel - self.default_act,
                 geschw * self.V_SKALA, self.akt1[:n], self.akt2[:n], self.akt3[:n], motor,
                 self._kontakt(), self.phase]
        if self.arme:
            teile += [self.d.qpos[self.arm_qadr] - self.arm_ruhe, self.d.qvel[self.arm_dadr] * self.V_SKALA, self.akt1[n:], self.arm_nutzer]
        if self.erweitert:
            teile += [self.haltung, self._ball()]
        return np.hstack(teile).astype(np.float32)

    def _ball(self):
        """Ball im Rumpf-System [x, y, vx, vy, gesehen] wie im Training; am Gerät liefert das Gehirn die Werte aus der Kamera."""
        if self.ball_q is None:
            return np.zeros(5)
        q = self.d.qpos[3:7]
        gier = math.atan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))
        c, s_ = math.cos(gier), math.sin(gier)
        dp = self.d.qpos[self.ball_q:self.ball_q + 2] - self.d.qpos[0:2]
        dv = self.d.qvel[self.ball_v:self.ball_v + 2] - self.d.qvel[0:2]
        return np.array([c * dp[0] + s_ * dp[1], -s_ * dp[0] + c * dp[1], c * dv[0] + s_ * dv[1], -s_ * dv[0] + c * dv[1], 1.0]) * self.ball_modus

    def schritt(self, kommando, gesten_ziel, kopf=None, kopf_direkt=True, arm_nutzer=(True, True)):
        """Ein Steuerschritt (20 ms). Gibt True zurück, wenn Momo umgefallen ist.
        kopf: Ziele für Hals, Nicken, Gier, Rollen (rad). Sie gehen als Befehl in die Beobachtung und direkt an die vier
        Kopfservos (im Original die auskommentierte Zeile motor_targets[5:9] = command[3:]); ohne kopf stellt die Policy.
        arm_nutzer: je Arm (links, rechts) True = Nutzer oder Geste steuert ihn (gesten_ziel), False = die Policy (nur
        bei Policies mit Armen; ältere fahren die Arme immer nach gesten_ziel)."""
        self.schritte += 1
        self.befehl[:3] = kommando
        if self.kopf_jetson:
            self.befehl[3:7] = self.kj_mel - self.default_act[5:9]
        elif kopf is not None:
            self.befehl[3:7] = kopf
        self.i = (self.i + 1) % self.perioden_schritte
        w = self.i / self.perioden_schritte * 2 * math.pi
        self.phase = np.array([math.cos(w), math.sin(w)])
        self.obs[3 + 3:3 + 3 + 7] = self.befehl                                  # Befehl gilt schon für diese Entscheidung
        if self.arme:
            self.arm_nutzer = np.array([1.0 if x else 0.0 for x in arm_nutzer])
            ende = len(self.obs) - (7 if self.erweitert else 0)
            self.obs[ende - 2:ende] = self.arm_nutzer
        if self.erweitert:
            self.obs[-7:-5] = self.haltung                       # Haltungsbefehl gilt schon für diese Entscheidung
        a = np.asarray(self.sitzung.run(None, {self.eingang: [self.obs]})[0][0], dtype=float)
        if self.kopf_jetson:                                  # Kopf-Ausgabe wirkt nirgends (ONNX-Hülle am Gerät: 0)
            a[5:9] += self.kopf_rauschen * np.random.default_rng(self.schritte).uniform(-3, 3, 4)
            a[5:9] = 0.0
        self.akt_verlauf = [a, *self.akt_verlauf[:self.verz_ziel]]
        a_servo = self.akt_verlauf[-1]                        # kommt verz_ziel Takte später am Servo an; beobachtet wird a
        ziel = self.motor.copy()
        ziel[self.pol_ids] = self.default_act + a_servo[:len(self.pol_ids)] * self.AKTION_SKALA
        if kopf is not None and kopf_direkt:                                       # sonst nur als Befehl: die Policy stellt den Kopf
            ziel[self.pol_ids[5:9]] = self.default_act[5:9] + kopf
        ziel[self.ges_ids] = gesten_ziel
        n = len(self.pol_ids)
        if self.arme:
            policy_arme = np.clip(self.arm_ruhe + a_servo[n:] * self.ARME_SKALA, self.arm_lo, self.arm_hi)
            frei = np.repeat(self.arm_nutzer < 0.5, 5) & ~np.tile([False, False, False, False, True], 2)   # Greifer nie von der Policy
            ziel[self.arm_ids[frei]] = policy_arme[frei]
        self.motor = np.clip(ziel, self.motor - self.MAX_V * self.CTRL_DT, self.motor + self.MAX_V * self.CTRL_DT)
        self.d.ctrl[:] = self.motor
        for _ in range(self.n_sub):
            if self.bremse:
                self.bremse.schritt(self.m, self.d, self.motor)
            else:
                mujoco.mj_step(self.m, self.d)
        if self.kopf_jetson:                                  # Meldung des Jetson im Takt kopf_hz
            self.kj_takt += self.CTRL_DT * self.kopf_hz
            seit = self.kj_mel_t + self.CTRL_DT
            if self.kj_takt >= 1.0 and not self.kopf_aus:
                q = self.d.qpos[self.qadr][5:9]
                self.kj_mel_v, self.kj_mel, seit = (q - self.kj_mel) / seit, q.copy(), 0.0
            self.kj_mel_t = seit
            self.kj_takt -= 1.0 if self.kj_takt >= 1.0 else 0.0
        self.obs = self._beobachtung()
        self.akt3, self.akt2, self.akt1 = self.akt2, self.akt1, a
        oben = self.d.site_xmat[self.imu].reshape(3, 3).T @ np.array([0, 0, -1.0])
        # umgefallen: mehr als 60° gekippt, Rumpf tiefer als 9 cm über dem Boden unter den Füßen oder Rechenfehler – 0,4 s lang. Bei befohlenem Liegen
        # (Rumpf 8 cm, Stufe 21) zählt erst unter 5 cm; Kippen zählt immer.
        tief = 0.05 if self.erweitert and self.haltung[1] > 0.5 else 0.09
        boden = float(self.d.site_xpos[self.fuss_sites, 2].min()) - self.fuss_null   # Boden unter dem tieferen Fuß
        gefallen = oben[2] > -0.5 or self.d.qpos[2] - boden < tief or not np.isfinite(self.d.qpos).all()
        self.liegt = self.liegt + 1 if gefallen else 0
        return self.liegt > 20


def sanft_freigegeben(onnx_pfad):
    """True, wenn neben der Policy <onnx>.sanft.json mit bestanden: true liegt (schreibt die Prüfung der Kette, Stufe 21.1)."""
    try:
        import json
        return bool(json.load(open(onnx_pfad + ".sanft.json", encoding="utf-8")).get("bestanden"))
    except (OSError, ValueError):
        return False


_PERIODE = None


def _perioden_schritte():
    """Schritte je Gangzyklus aus der Referenzbewegung des Originals (wie im Training, für die Schrittphase)."""
    global _PERIODE
    if _PERIODE is None:
        import pickle
        p = os.path.join(pfade.EXTERN, "Open_Duck_Playground", "playground", "open_duck_mini_v2", "data",
                         "polynomial_coefficients.pkl")
        daten = pickle.load(open(p, "rb"))
        erstes = next(iter(daten.values()))
        _PERIODE = int(erstes["period"] * erstes["fps"])
    return _PERIODE


def kopf_bereich():
    """Block kopf aus daten/training_stufen.yaml (Grad je [min, max], tempo_rad_s, laufen_faktor). Fehlt er, bleibt der Kopf stehen."""
    import yaml
    try:
        k = (yaml.safe_load(open(pfade.daten("training_stufen.yaml"), encoding="utf-8")) or {}).get("kopf") or {}
    except (OSError, yaml.YAMLError):
        k = {}
    b = {a: [float(x) for x in k.get(f"{a}_grad", (0, 0))] for a in ("hals", "nicken", "gieren", "rollen")}
    b["tempo_rad_s"] = float(k.get("tempo_rad_s", 1.0))
    b["laufen_faktor"] = float(k.get("laufen_faktor", 1.0))
    return b


def arm_bereich():
    """Block arme aus daten/training_stufen.yaml (Grad je [min, max]). Fehlt er, bleiben die Arme in Ruhe."""
    import yaml
    try:
        a = (yaml.safe_load(open(pfade.daten("training_stufen.yaml"), encoding="utf-8")) or {}).get("arme") or {}
    except (OSError, yaml.YAMLError):
        a = {}
    return {k: [float(x) for x in a.get(f"{k}_grad", (0, 0))] for k in ("schulter_nicken", "schulter_seit", "ellbogen", "handgelenk", "greifer")}


def policy_kopf_direkt(onnx, schalter="kopf_direkt"):
    """Policy aus dem Lernplan (ausgabe/training_kette/stufeN/…) einer Stufe mit kopf_direkt (bzw. schalter) in der yaml?"""
    m = re.search(r"training_kette/stufe(\d+(?:\.\d+)?)(?:_v\d+)?/", onnx.replace(os.sep, "/"))
    if not m:
        return False
    from .. import kette
    st = next((x for x in kette.plan() if x["nr"] == kette._zahl(m.group(1))), None)
    return bool(st and (st.get("umgebung") or {}).get(schalter))


def policies():
    """Alle exportierten Policies relativ zu ausgabe/ (training*/**/*.onnx): zuerst die festgelegte (daten/studio_policy.json), dann
    die fertigen (Prüfung und Studio-Abnahme bestanden, <onnx>.abnahme.json), dann alle übrigen, jeweils neueste zuerst. Die erste
    nimmt das Studio als Vorgabe."""
    pp = glob.glob(os.path.join(pfade.AUSGABE, "training*", "**", "*.onnx"), recursive=True)
    fest = policy_standard()
    return [os.path.relpath(p, pfade.AUSGABE) for p in sorted(pp, key=lambda p: (os.path.relpath(p, pfade.AUSGABE) == fest, policy_fertig(p),
                                                                                 os.path.getmtime(p)), reverse=True)]


def policy_standard():
    """Laufstand für „Los!“ aus daten/studio_policy.json ({"standard": Pfad relativ zu ausgabe/}), None ohne Datei oder wenn der Stand
    fehlt."""
    try:
        import json
        p = os.path.normpath(json.load(open(pfade.daten("studio_policy.json"), encoding="utf-8"))["standard"].replace("\\", "/"))
    except (OSError, ValueError, KeyError, AttributeError):
        return None
    return p if os.path.isfile(os.path.join(pfade.AUSGABE, p)) else None


def policy_katalog():
    """Ausgewählte Laufstände für die Auswahl im Studio aus daten/studio_policies.json:
    {"version": 1, "eintraege": [{"pfad": relativ zu ausgabe/, "name", "beschreibung", "status", "md5"}]}.
    Jeder Eintrag bekommt "fehler", wenn die Datei fehlt oder die md5 nicht stimmt; solche Einträge sind nicht wählbar.
    Ohne Datei: leere Liste, die Oberfläche zeigt dann wie bisher alle Stände. Den Standard legt weiter studio_policy.json fest."""
    import hashlib
    import json
    try:
        k = json.load(open(pfade.daten("studio_policies.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(k, dict) or k.get("version") != 1:
        return []
    aus = []
    for e in k.get("eintraege") or []:
        if not isinstance(e, dict) or not e.get("pfad"):
            continue
        rel = os.path.normpath(str(e["pfad"]).replace("\\", "/"))
        p = os.path.join(pfade.AUSGABE, rel)
        fehler = None
        if not os.path.isfile(p):
            fehler = "Datei fehlt"
        elif e.get("md5"):
            h = hashlib.md5()
            with open(p, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
            if h.hexdigest() != e["md5"]:
                fehler = "Prüfsumme stimmt nicht"
        else:
            fehler = "keine Prüfsumme angegeben"
        aus.append({"pfad": rel, "name": str(e.get("name") or os.path.basename(rel)), "beschreibung": str(e.get("beschreibung") or ""),
                    "status": str(e.get("status") or ""), "fehler": fehler})
    return aus


def policy_fertig(onnx_pfad):
    """True, wenn die Studio-Abnahme der Kette für diese Policy bestanden ist (abnahme.sh schreibt sie nur nach der Prüfung)."""
    try:
        import json
        j = json.load(open(onnx_pfad + ".abnahme.json", encoding="utf-8"))
        return bool(j.get("fertig", j.get("bestanden")))
    except (OSError, ValueError):
        return False


def _gruppe(n):
    if "antenna" in n:
        return "Antennen"
    if n in KOPF:
        return "Hals und Kopf"
    if any(x in n for x in ("shoulder", "elbow", "wrist", "gripper")):
        return "Arme"
    return "Beine"
