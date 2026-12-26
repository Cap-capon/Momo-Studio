"""Das Studio rechnet mit den Werten des Datenblatts.   python tests/test_studio_physik.py [Modell des Trainings, momo.xml]

Mit dem Modell einer Trainingsrunde (neu_e/mu/momo.xml) werden auch Masse, Schwerpunkt und Trägheit je Körper verglichen."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mujoco
import numpy as np

from momo_zwilling import pfade
from momo_zwilling.studio import physik

w = physik.lesen()
if len(sys.argv) > 1:
    w["vor_mm"] = 7.0                                        # so steht er im Modell von neu_e
m = mujoco.MjModel.from_xml_path(pfade.aus("modell", "scene_flat_terrain.xml"))
m.opt.timestep = 0.002
key = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_KEY, "home")


def schwerpunkt():
    d = mujoco.MjData(m)
    mujoco.mj_resetDataKeyframe(m, d, key)
    mujoco.mj_forward(m, d)
    return d.subtree_com[m.body("trunk_assembly").id].copy()


vorher = schwerpunkt()
physik.setzen(m, w)
assert abs(m.body_mass.sum() - w["masse"]) < 1e-6
weg = (schwerpunkt() - vorher) * 1000
assert abs(np.linalg.norm(weg) - w["vor_mm"]) < 0.05 and weg[0] >= 0.95 * w["vor_mm"] - 1e-6, weg

# 12-V-Servos folgen einem Sprung nur mit der Grenze, das Ziel wird ohne Überschwingen erreicht
bremse, d = physik.Bremse(m, w), mujoco.MjData(m)
mujoco.mj_resetDataKeyframe(m, d, key)
start = d.ctrl.copy()
bremse.start(start)
ziel = start.copy()
ziel[bremse.akt] += np.radians(16)
bahn = []
for _ in range(400):
    bremse.schritt(m, d, ziel)
    bahn.append(d.ctrl[bremse.akt] - start[bremse.akt])
bahn = np.degrees(bahn)
tempo = np.diff(bahn, axis=0) / m.opt.timestep
soll = np.array(list(w["grenze_grad_s2"].values()))
assert (np.abs(np.diff(tempo, axis=0)) / m.opt.timestep <= soll * 1.001).all()
assert np.allclose(2 * bahn[49] / 0.1 ** 2, soll, rtol=0.04), 2 * bahn[49] / 0.1 ** 2
assert bahn.max() < 16.2 and np.allclose(bahn[-1], 16, atol=0.05), (bahn.max(), bahn[-1])

if len(sys.argv) > 1:
    t = mujoco.MjModel.from_xml_path(sys.argv[1])
    for n in (t.body(i).name for i in range(1, t.nbody)):
        a, b = m.body(n), t.body(n)
        for f in ("mass", "ipos", "inertia"):
            assert np.allclose(getattr(a, f), getattr(b, f), rtol=1e-4, atol=1e-7), (n, f, getattr(a, f), getattr(b, f))
    print("Körper wie im Training:", t.nbody - 1)
print("ok", w)
