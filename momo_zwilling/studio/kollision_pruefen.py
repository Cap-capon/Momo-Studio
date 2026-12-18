"""Prüfung „Physik passt zur Welt“ je Raum.

Für jeden Raum mit Hindernisfeld: Ball und Spielzeug aus 0,8 m Höhe an Zufallsstellen fallen lassen, auch über Möbel, und Momo
(ohne Policy, als Körper mit Schwung) 100-mal von freien Zufallsplätzen gegen das nächste Hindernis schieben. Gemessen wird
die tiefste Eindringung in das Hindernisfeld in der letzten halben Sekunde, also wie es danach liegt (der Aufprall selbst
drückt weiche Kontakte kurz tiefer). Bestanden, wenn nichts tiefer als 5 mm eindringt und jedes Spielzeug danach
auf dem Boden oder obenauf liegt, nicht im Möbel.

Aufruf (im Ordner 09_code/zwilling): python -m momo_zwilling.studio.kollision_pruefen [raum …]
"""
import math
import sys

import mujoco
import numpy as np

from . import welt as W

GRENZE = 0.005
SPIELZEUG = ["ball", "bauklotz", "schaumwuerfel", "kegel", "wuerfel_gross"]


def _eindringung(m, d, feld_id, wer=None):
    """Tiefste Eindringung in das Geom feld_id; wer: nur Kontakte mit Geoms dieser Körper-Ids (None: alle)."""
    tief = 0.0
    for c in d.contact[:d.ncon]:
        if feld_id in (c.geom1, c.geom2):
            anderes = c.geom2 if c.geom1 == feld_id else c.geom1
            if wer is None or m.geom_bodyid[anderes] in wer:
                tief = max(tief, -float(c.dist))
    return tief


def _freie_stelle(feld, rng, abstand=0.3):
    z, x0, y0, r = feld
    for _ in range(500):
        x, y = rng.uniform(-4, 4), rng.uniform(-4, 4)
        i, j = int((x - x0) / r), int((y - y0) / r)
        n = int(abstand / r)
        if n <= i < z.shape[1] - n and n <= j < z.shape[0] - n and z[j - n:j + n + 1, i - n:i + n + 1].max() <= 0.03:
            return x, y
    return 0.0, 0.0


def raum_pruefen(raum, laeufe=100, seed=1):
    feld = W.raum_feld_hoehen(raum)
    if feld is None:
        return dict(raum=raum, bestanden=None, meldung="kein Hindernisfeld")
    rng = np.random.default_rng(seed)
    w = dict(W.lesen(), raum=raum, dinge=[])
    spec, _ = W.szene(w, ziel=W.pfade.aus("modell", f"kollision_pruefen_{raum}.xml"))
    # Spielzeug als freie Körper dazu (welt.szene legt nur Bälle frei an): je Art einer
    koerper = []
    for k, art in enumerate(SPIELZEUG):
        b = spec.worldbody.add_body(name=f"pruef_{art}", pos=[0, 0, 5 + k])
        b.add_freejoint()
        g = b.add_geom()
        h = 0.05 if art != "wuerfel_gross" else 0.1
        g.type = mujoco.mjtGeom.mjGEOM_SPHERE if art == "ball" else mujoco.mjtGeom.mjGEOM_BOX
        g.size = [h, h, h]
        g.mass = 0.05
        g.contype, g.conaffinity, g.condim = 3, 3, 3
        koerper.append((art, b.name, h))
    for k in list(spec.keys):                                     # Grundstellung passt nicht mehr zu den neuen Körpern
        spec.delete(k)
    m = spec.compile()
    d = mujoco.MjData(m)
    feld_id = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "raum_feld")
    z, x0, y0, r = feld
    tief_spielzeug, im_moebel = 0.0, []
    for wurf in range(20):
        mujoco.mj_resetData(m, d)
        lagen = []
        for art, name, h in koerper:
            x, y = rng.uniform(-3, 3), rng.uniform(-3, 3)
            i, j = int(round((x - x0) / r)), int(round((y - y0) / r))
            oben = float(z[max(0, j - 3):j + 4, max(0, i - 3):i + 4].max()) if 0 <= i < z.shape[1] and 0 <= j < z.shape[0] else 0.0
            q = m.jnt_qposadr[m.body_jntadr[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, name)]]
            d.qpos[q:q + 3] = [x, y, max(0.8, oben + 0.3) + h]         # immer über der höchsten Stelle darunter loslassen
            lagen.append((art, name, h, q))
        schritte = int(2.5 / m.opt.timestep)
        for t in range(schritte):
            mujoco.mj_step(m, d)
            if t > schritte - int(0.5 / m.opt.timestep):          # gewertet wird, wie es liegt, nicht der Aufprall
                tief_spielzeug = max(tief_spielzeug, _eindringung(m, d, feld_id))
        for art, name, h, q in lagen:
            x, y, zz = d.qpos[q:q + 3]
            i, j = int(round((x - x0) / r)), int(round((y - y0) / r))
            oben = float(z[j, i]) if 0 <= i < z.shape[1] and 0 <= j < z.shape[0] else 0.0
            if zz < oben + h - GRENZE * 2:                       # steckt unter der Oberfläche des Möbels
                im_moebel.append(f"{art} bei ({x:.2f}, {y:.2f}) z {zz:.3f} < {oben + h:.3f}")
    # Momo: von freien Stellen mit 1 m/s in Zufallsrichtung schieben (ohne Policy fällt er, das ist gewollt)
    tief_momo, tief_boden = 0.0, 0.0
    boden_id = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "floor")
    momo = {b for b in range(m.nbody) if not m.body(b).name.startswith(("pruef_", "ball"))} - {0}
    q_momo = m.jnt_qposadr[0]
    for lauf in range(laeufe):
        mujoco.mj_resetData(m, d)
        x, y = _freie_stelle(feld, rng)
        d.qpos[q_momo:q_momo + 2] = [x, y]
        w_ = rng.uniform(0, 2 * math.pi)
        d.qvel[0:2] = [math.cos(w_), math.sin(w_)]
        schritte = int(2.0 / m.opt.timestep)
        for t in range(schritte):
            mujoco.mj_step(m, d)
            if t > schritte - int(0.5 / m.opt.timestep):          # angestoßen und liegen geblieben: wie tief steckt er?
                tief_momo = max(tief_momo, _eindringung(m, d, feld_id, momo))
                tief_boden = max(tief_boden, _eindringung(m, d, boden_id, momo))   # Vergleich: wie tief liegt er im flachen Boden
    ok = tief_spielzeug <= GRENZE and tief_momo <= GRENZE and not im_moebel
    return dict(raum=raum, bestanden=ok, tief_spielzeug_mm=round(1000 * tief_spielzeug, 1), tief_momo_mm=round(1000 * tief_momo, 1), tief_boden_mm=round(1000 * tief_boden, 1),
                im_moebel=im_moebel[:5], laeufe=laeufe)


if __name__ == "__main__":
    raeume = sys.argv[1:] or [r for r in W.RAEUME if W.hat_feld(r)]
    for r in raeume:
        e = raum_pruefen(r)
        print(f"{r}: {'bestanden' if e['bestanden'] else 'NICHT bestanden' if e['bestanden'] is False else e.get('meldung')} "
              f"| Spielzeug tiefste Eindringung {e.get('tief_spielzeug_mm')} mm | Momo {e.get('tief_momo_mm')} mm (im flachen Boden {e.get('tief_boden_mm')} mm)"
              + (f" | im Möbel: {e['im_moebel']}" if e.get("im_moebel") else ""), flush=True)
