"""Physik des Studios aus dem Datenblatt (daten/momo_datenblatt_v6.yaml): Masse, Schwerpunkt, Servowerte, Servobremse, Verzug.

momo.xml trägt noch Startwerte (4,73 kg, Servos von 7,4 V hochgerechnet, keine Beschleunigungsgrenze). Gerechnet wird wie im
Training ab neu_e: modell_bauen.py (Masse, Schwerpunkt), base.py _servos_setzen, joystick.py _rampe. Das Training streut um
diese Werte, das Studio nimmt die Nennwerte. Schwerpunkt, Grenze, Höchstmoment, Härte (Beine, Hals und Arme) und Solver-Iterationen lassen sich in daten/studio_physik.yaml einstellen."""
import math

import mujoco
import numpy as np

from .. import pfade

BEINE = tuple(f"{s}_{g}" for s in ("left", "right") for g in ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle"))
P16 = ("neck_pitch", "head_pitch", "head_yaw", "head_roll", *(f"{s}_{g}" for s in ("left", "right") for g in ("shoulder_pitch", "shoulder_roll", "elbow")))


def lesen(pfad=None):
    """→ Werte des Datenblatts. Ohne sie startet das Studio nicht: Still mit den alten Werten zu rechnen zeigte wieder einen
    Momo, der besser läuft als der echte."""
    import yaml
    pfad = pfad or pfade.daten("momo_datenblatt_v6.yaml")
    with open(pfad, encoding="utf-8") as f:
        b = yaml.safe_load(f)
    with open(pfade.daten("studio_physik.yaml"), encoding="utf-8") as f:
        eigen = yaml.safe_load(f)
    try:
        if b["beinservos"]["je_id"]["wert"]:
            raise ValueError(f"{pfad}: Werte je Beinservo kennt das Studio nicht")
        w = {k: float(x) for k, x in b["beinservos"]["bei_12V"]["wert"].items()}
        if eigen.get("hoechstmoment_nm"):
            w["hoechstmoment"] = float(eigen["hoechstmoment_nm"])
        if eigen.get("haerte_nm_rad"):
            w["haerte"] = float(eigen["haerte_nm_rad"])
        je = b["uebrige_servos"]["je_gelenk"]["wert"]
        grenze = {n: float(b["beinservos"]["beschleunigung_max"]["wert"]) for n in BEINE}
        for n in P16:
            e = je.get(n) or je.get(n.split("_", 1)[1]) or {}
            if "beschleunigung" in e:
                grenze[n] = float(e["beschleunigung"][0])
        if eigen["beschleunigung_grad_s2"]:
            grenze = dict.fromkeys(grenze, float(eigen["beschleunigung_grad_s2"]))
        iterationen = [int(x) for x in eigen.get("solver_iterationen") or []]
        return dict(version=b["version"], iterationen=iterationen, masse=float(b["masse"]["gesamt"]["wert"]), vor_mm=float(eigen["schwerpunkt_vor_mm"]),
                    servo=w, p16_haerte=float(eigen.get("kopf_haerte_nm_rad") or b["kopfservos"]["haerte_12V"]["wert"]), grenze_grad_s2=grenze,
                    verz_lage=int(b["takt"]["verzug_lage"]["wert"]),
                    verz_ziel=math.ceil(b["takt"]["verzug_servo"]["wert"][1] / 1000 * b["takt"]["regeltakt"]["wert"]))
    except KeyError as e:
        raise ValueError(f"{e} fehlt in {pfad} (nötig ab Version 6) oder in studio_physik.yaml") from e


FELDER = ("body_mass", "body_inertia", "body_ipos", "actuator_gainprm", "actuator_biasprm", "actuator_forcerange", "dof_damping",
          "dof_frictionloss", "dof_armature")


def setzen(m, w):
    """Masse, Schwerpunkt und Servowerte ins übersetzte Modell. Bälle und Gegenstände bleiben unberührt."""
    rumpf = m.body("trunk_assembly").id
    momo = np.flatnonzero(m.body_rootid == m.body_rootid[rumpf])
    f = w["masse"] / float(m.body_mass[momo].sum())
    m.body_mass[momo] *= f
    m.body_inertia[momo] *= f
    m.body_ipos[rumpf, 0] += w["vor_mm"] / 1000 * w["masse"] / m.body_mass[rumpf]   # nur der Rumpf: Kopf, Arme, Beine sind gewogen
    s = w["servo"]
    for namen, kp in ((BEINE, s["haerte"]), (P16, w["p16_haerte"])):
        for n in namen:
            i = m.actuator(n).id
            v = m.jnt_dofadr[m.actuator_trnid[i, 0]]
            m.actuator_gainprm[i, 0], m.actuator_biasprm[i, 1] = kp, -kp
            m.actuator_forcerange[i] = -s["hoechstmoment"], s["hoechstmoment"]
            m.dof_damping[v], m.dof_frictionloss[v], m.dof_armature[v] = s["daempfung"], s["reibung"], s["traegheit"]
    if w.get("iterationen"):                      # momo.xml trägt 1/5, das verfälscht die Kontakte; das Training rechnet mit 10/10
        m.opt.iterations, m.opt.ls_iterations = w["iterationen"]
    mujoco.mj_setConst(m, mujoco.MjData(m))


class Bremse:
    """Beschleunigungsgrenze der 12-V-Servos (Register 85): Das Ziel läuft je Rechenschritt als Rampe, die höchstens mit der
    Grenze anfährt und rechtzeitig bremst."""

    def __init__(self, m, w):
        self.akt = np.array([m.actuator(n).id for n in w["grenze_grad_s2"]])
        self.a = np.radians(list(w["grenze_grad_s2"].values()))
        self.x = self.v = None

    def start(self, ctrl):
        self.x, self.v = np.array(ctrl)[self.akt], np.zeros(len(self.akt))

    def schritt(self, m, d, ziele):
        """Ein mj_step mit gebremsten Zielen; ziele: alle Servos, rad."""
        h, a = m.opt.timestep, self.a
        e = ziele[self.akt] - self.x
        w = np.where(np.abs(e) < a * h * h, e / h, np.sign(e) * np.sqrt(2 * a * np.abs(e)))
        self.v += np.clip(w - self.v, -a * h, a * h)
        self.x += self.v * h
        d.ctrl[:] = ziele
        d.ctrl[self.akt] = self.x
        mujoco.mj_step(m, d)
