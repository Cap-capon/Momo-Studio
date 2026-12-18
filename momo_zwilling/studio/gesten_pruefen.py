"""Prüfung „Arme stoßen an, statt durchzugehen“.

steht fest (Rumpf gehalten), die Gelenke fahren über ihre Servos (Stellglieder) zu den Werten der Geste, so wie am echten
Bestanden, wenn nirgends mehr als 5 mm.

Aufruf (im Ordner 09_code/zwilling): python -m momo_zwilling.studio.gesten_pruefen
"""
import math

import mujoco
import numpy as np

from . import bewegungen as B
from . import welt as W

GRENZE = 0.005


def _vor(m, d, x, y, gier):
    """Momos Rumpf an (x, y) mit Blickrichtung gier (rad) festsetzen."""
    d.qpos[0:2] = [x, y]
    d.qpos[3:7] = [math.cos(gier / 2), 0, 0, math.sin(gier / 2)]
    d.qvel[0:6] = 0


def pruefen(art="wand", abstand_wand=0.12):
    if art == "wand":
        w = dict(W.lesen(), raum="halle", dinge=[])          # Wand direkt ins Modell (welt.pruefen hielte sie vom Startplatz fern)
        ort = (0.0, 0.0, 0.0)
    else:
        w = dict(W.lesen(), raum="modernhaus", dinge=[])
        z, x0, y0, r = W.raum_feld_hoehen("modernhaus")
        J, I = np.nonzero((z > 0.3) & (z < 0.6))
        xs, ys = x0 + I * r, y0 + J * r
        n = int(np.argmin(np.hypot(xs, ys)))
        gier = math.atan2(ys[n], xs[n])
        abstand = math.hypot(xs[n], ys[n]) - 0.11                 # Rumpfmitte 11 cm vor dem Polster, Arme reichen hinein
        ort = (abstand * math.cos(gier), abstand * math.sin(gier), gier)
    spec, _ = W.szene(w, ziel=W.pfade.aus("modell", f"gesten_pruefen_{art}.xml"))
    if art == "wand":                                      # Wand 10 cm dick, Vorderseite abstand_wand vor Momos Rumpfmitte
        g = spec.worldbody.add_geom(name="pruef_wand", type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.05, 1.0, 0.5],
                                    pos=[abstand_wand + 0.05, 0.0, 0.5])
        g.contype, g.conaffinity, g.condim = 3, 0, 3
    m = spec.compile()
    d = mujoco.MjData(m)
    key = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_KEY, "home")
    arme = {mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"studio_stoss_{n}") for n in W.ARM_KOERPER} - {-1}
    akt = {m.actuator(i).name: i for i in range(m.nu)}
    ziel_jnt = {m.actuator(i).name: m.actuator_trnid[i][0] for i in range(m.nu)}
    ergebnis = {}
    for name, g in B.alle().items():
        mujoco.mj_resetDataKeyframe(m, d, key)
        q0 = d.qpos.copy()
        tief, wo, beruehrt = 0.0, "", 0
        t, dt = 0.0, m.opt.timestep
        while t < g["dauer"] + 0.4:
            werte = B.in_radiant(B.stellung(g, min(t, g["dauer"])))
            for n, i in akt.items():
                j = ziel_jnt[n]
                d.ctrl[i] = werte.get(m.joint(j).name, q0[m.jnt_qposadr[j]])
            _vor(m, d, *ort)
            d.qpos[2] = q0[2]
            mujoco.mj_step(m, d)
            for c in d.contact[:d.ncon]:
                if (c.geom1 in arme) != (c.geom2 in arme):
                    beruehrt += 1
                if (c.geom1 in arme) != (c.geom2 in arme) and -c.dist > tief:
                    tief = -float(c.dist)
                    anderes = c.geom2 if c.geom1 in arme else c.geom1
                    wo = m.geom(anderes).name or m.body(m.geom_bodyid[anderes]).name
            t += dt
        ergebnis[name] = (round(tief * 1000, 1), wo, beruehrt)
    return ergebnis


if __name__ == "__main__":
    for art in ("wand", "sofa"):
        e = pruefen(art)
        schlecht = {k: v for k, v in e.items() if v[0] > GRENZE * 1000}
        an = [k for k, v in e.items() if v[2]]
        print(f"{art}: {len(e)} Gesten, {len(an)} davon berühren Wand/Sofa/Körper, tiefste Eindringung {max(v[0] for v in e.values())} mm, "
              f"über 5 mm: {schlecht or 'keine'}", flush=True)
