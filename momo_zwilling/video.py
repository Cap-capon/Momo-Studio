"""Videos aus dem Modell → ausgabe/videos/*.mp4

stand.mp4    Momo steht 4 s in der Grundhaltung (Physik, Positionsregler halten home), Kamera fährt herum
gesten.mp4   alle Gesten aus gesten.json an Kopf, Antennen und Armen (Kinematik, ohne Physik: zeigt Gelenke und Grenzen)
policy.mp4   (nach probelauf/training) die zuletzt exportierte Policy in der Momo-Umgebung, 6 s
"""
import glob
import json
import math
import os
import sys

import imageio
import mujoco
import numpy as np

from . import koerper as K, pfade

B, H, FPS = 640, 480, 30


def _renderer(m):
    m.vis.global_.offwidth = max(m.vis.global_.offwidth, B)
    m.vis.global_.offheight = max(m.vis.global_.offheight, H)
    return mujoco.Renderer(m, H, B)


def _kamera(az=150.0, el=-12.0, dist=1.1, ziel=(0, 0, 0.25)):
    c = mujoco.MjvCamera()
    c.lookat[:] = ziel
    c.distance, c.azimuth, c.elevation = dist, az, el
    return c


class _Film:
    """Bilder direkt in die MP4 schreiben (nicht im Speicher sammeln)."""
    def __init__(self, name, fps=FPS):
        self.pfad = pfade.aus("videos", name)
        self.w = imageio.get_writer(self.pfad, fps=fps, codec="libx264", quality=7, macro_block_size=8)
        self.n = 0

    def append(self, bild):
        self.w.append_data(bild)
        self.n += 1

    def fertig(self):
        self.w.close()
        print(f"  {self.pfad} ({self.n} Bilder)", flush=True)
        return self.pfad


def stand():
    m = mujoco.MjModel.from_xml_path(pfade.aus("modell", "scene_flat_terrain.xml"))
    d = mujoco.MjData(m)
    mujoco.mj_resetDataKeyframe(m, d, 0)
    r = _renderer(m)
    bilder, n = _Film("stand.mp4"), int(4.0 / m.opt.timestep)
    jede = int(1 / FPS / m.opt.timestep)
    for k in range(n):
        mujoco.mj_step(m, d)
        if k % jede == 0:
            r.update_scene(d, _kamera(az=150 + 90 * k / n, ziel=(d.qpos[0], d.qpos[1], 0.25)))
            bilder.append(r.render())
    return bilder.fertig()


def gesten(max_s=None):
    m = mujoco.MjModel.from_xml_path(pfade.aus("modell", "scene_flat_terrain.xml"))
    d = mujoco.MjData(m)
    mujoco.mj_resetDataKeyframe(m, d, 0)
    q0 = d.qpos.copy()
    rueck = {v: k for k, v in K.GESTEN_NAME.items()}
    g = json.load(open(pfade.GESTEN_JSON, encoding="utf-8"))
    r = _renderer(m)
    fps = 20
    bilder, t_ges = _Film("gesten.mp4", fps), 0.0
    for name, ge in g.items():
        kfs = ge["keyframes"]
        for i in range(int(ge["dauer"] * fps) + 1):
            t = i / fps
            a, b = kfs[0], kfs[-1]
            for x, y in zip(kfs, kfs[1:]):
                if x[0] <= t <= y[0]:
                    a, b = x, y
                    break
            w = 0 if b[0] == a[0] else min(1, max(0, (t - a[0]) / (b[0] - a[0])))
            d.qpos[:] = q0
            for k in set(a[1]) | set(b[1]):
                j = rueck.get(k, k)
                if j in ("neck_pitch", "head_pitch", "head_yaw", "head_roll") or j in K.GESTEN_NAME:
                    v = a[1].get(k, b[1].get(k, 0)) * (1 - w) + b[1].get(k, a[1].get(k, 0)) * w
                    d.qpos[m.jnt_qposadr[m.joint(j).id]] = math.radians(v)
            mujoco.mj_forward(m, d)
            r.update_scene(d, _kamera(az=160, el=-8, dist=1.0, ziel=(0, 0, 0.27)))
            img = r.render()
            bilder.append(img)
        t_ges += ge["dauer"]
        if max_s and t_ges > max_s:
            break
    return bilder.fertig()


def policy(onnx=None, sekunden=6.0):
    """Exportierte Policy (ONNX) in der Momo-Umgebung (MJX auf der CPU) laufen lassen und filmen."""
    import jax
    from mujoco import mjx
    from playground.common.onnx_infer import OnnxInfer
    from playground.momo import joystick
    if onnx is None:
        kand = sorted(glob.glob(os.path.join(pfade.AUSGABE, "training", "**", "*.onnx"), recursive=True), key=os.path.getmtime)
        if not kand:
            print("  keine Policy (ONNX) in ausgabe/training gefunden – erst probelauf oder training")
            return None
        onnx = kand[-1]
    env = joystick.Joystick()
    pol = OnnxInfer(onnx, awd=True)
    reset, step = jax.jit(env.reset), jax.jit(env.step)
    state = reset(jax.random.PRNGKey(0))
    state.info["command"] = jax.numpy.array([0.1, 0, 0, 0, 0, 0, 0])
    m = env.mj_model
    r = _renderer(m)
    bilder = _Film("policy.mp4", round(1 / env.dt))
    for k in range(int(sekunden / env.dt)):
        a = pol.infer(np.asarray(state.obs["state"]))
        state = step(state, jax.numpy.array(a))
        d = mjx.get_data(m, state.data)
        r.update_scene(d, _kamera(az=140, ziel=(d.qpos[0], d.qpos[1], 0.25)))
        bilder.append(r.render())
    print(f"  Policy: {onnx}")
    return bilder.fertig()


def main(welche=("stand", "gesten")):
    for w in welche:
        {"stand": stand, "gesten": gesten, "policy": policy}[w]()


if __name__ == "__main__":
    main(sys.argv[1:] or ("stand", "gesten"))
