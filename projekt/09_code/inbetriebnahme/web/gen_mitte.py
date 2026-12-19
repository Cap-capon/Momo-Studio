#!/usr/bin/env python3
"""Erzeugt web/mitte_<gruppe>_<vorn|seite>.png und web/mitte.json: jede Gelenkgruppe in ihrer Mittelstellung (alle Gelenke 0°) aus dem
3D-Modell, für die Seite „Gelenke“. Das gesuchte Körperteil ist deutlich, der Rest blass. In mitte.json stehen die Servos als Bildpunkte.
Braucht mujoco und Pillow. Aufruf: python3 web/gen_mitte.py"""
import json, os
import mujoco
import numpy as np
from PIL import Image

HIER = os.path.dirname(os.path.abspath(__file__)); MODELL = os.path.join(HIER, "../../zwilling/ausgabe/modell/momo.xml")
def arm(s, seite): return {f"arm_{s}_{i + 1}": f"{seite}_{g}" for i, g in enumerate(("shoulder_pitch", "shoulder_roll", "elbow", "wrist_roll", "gripper"))}
def bein(seite): return {f"{seite}_{g}": f"{seite}_{g}" for g in ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle")}
# Gruppe → Gelenke (Name auf der Seite → Name im Modell), Kamerawinkel der Seitenansicht, sichtbare Höhe und Bildmitte (m über dem Rumpfursprung)
GRUPPEN = {"bein_r": (bein("right"), 90, .36), "bein_l": (bein("left"), 270, .36), "arm_r": (arm("r", "right"), 90, .36), "arm_l": (arm("l", "left"), 270, .36),
           "kopf": ({n: n for n in ("neck_pitch", "head_pitch", "head_yaw", "head_roll")}, 90, .36),
           "antennen": ({"antenne_l": "left_antenna", "antenne_r": "right_antenna"}, 90, .36)}
N, AUS, WEIT = 1200, 400, 15.0

s = mujoco.MjSpec.from_file(MODELL); s.visual.global_.offwidth = s.visual.global_.offheight = N
m = s.compile(); d = mujoco.MjData(m); d.qpos[:] = 0; d.qpos[:4] = 0, 0, .3, 1; mujoco.mj_forward(m, d)
m.stat.extent = 1; m.vis.map.znear = 5; m.vis.map.zfar = 40
m.vis.headlight.ambient[:] = .45; m.vis.headlight.diffuse[:] = .55; m.vis.headlight.specular[:] = .1
rgba = m.geom_rgba.copy(); matid = m.geom_matid.copy()


def unter(wurzel):
    """Geome am Körper wurzel und allem, was daran hängt."""
    k = {wurzel}
    for b in range(m.nbody):
        if m.body_parentid[b] in k and b: k.add(b)
    return np.isin(m.geom_bodyid, list(k))


def wurzel(gelenke): return min(m.joint(g).bodyid[0] for g in gelenke.values())


teile = {g: unter(wurzel(w[0])) for g, w in GRUPPEN.items()}
teile["antennen"] = np.logical_or.reduce([unter(m.joint(n).bodyid[0]) for n in GRUPPEN["antennen"][0].values()])
orte = {}
for g, (gelenke, seite, hoch) in GRUPPEN.items():
    m.geom_rgba[:] = rgba; m.geom_matid[:] = matid
    for h, t in teile.items():
        if h != g and h not in ("kopf", "antennen"): m.geom_matid[t] = -1; m.geom_rgba[t] = 0
    anker = np.array([d.xanchor[m.joint(x).id] for x in gelenke.values()])
    mitte = np.array([anker[:, 0].mean(), anker[:, 1].mean(), (anker[:, 2].min() + anker[:, 2].max()) / 2 + {"kopf": .06, "antennen": -.03}.get(g, -.01)])
    for blick, az in (("vorn", 180), ("seite", seite)):
        m.vis.global_.fovy = float(np.degrees(2 * np.arctan(hoch / 2 / WEIT)))
        k = mujoco.MjvCamera(); k.lookat[:] = mitte; k.distance, k.azimuth, k.elevation = WEIT, az, 0
        o = mujoco.MjvOption(); o.geomgroup[:] = 0; o.geomgroup[2] = 1; o.sitegroup[:] = 0
        r = mujoco.Renderer(m, N, N); r.update_scene(d, k, o); r.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = 0; farbe = r.render().copy()
        r.enable_segmentation_rendering(); r.update_scene(d, k, o); seg = r.render()[:, :, 0]; r.close()
        alpha = np.where(seg < 0, 0, np.where(teile[g][np.maximum(seg, 0)], 255, 70)).astype(np.uint8)
        bild = Image.fromarray(np.dstack([farbe, alpha])).resize((AUS, AUS), Image.LANCZOS)
        bild.quantize(128, method=Image.Quantize.FASTOCTREE).save(os.path.join(HIER, f"mitte_{g}_{blick}.png"), optimize=True)
        a = np.radians(az); rechts = np.array([np.sin(a), -np.cos(a), 0])
        px = lambda p: [round(float(AUS / 2 + (p - mitte) @ rechts / hoch * AUS), 1), round(float(AUS / 2 - (p - mitte)[2] / hoch * AUS), 1)]
        orte.setdefault(g, {})[blick] = {n: px(p) for n, p in zip(gelenke, anker)}
        # Lot: durch das Gelenk in der Mitte des Körperteils, am Bein von vorn durch die Mitte des Fußes (die Gelenkpunkte liegen dort am Rand)
        mittel = {"kopf": "head_yaw", "antennen": "antenne_l"}.get(g) or next(n for n in gelenke if n.endswith("knee") or n.endswith("_3"))
        lot = orte[g][blick][mittel][0]
        if g.startswith("bein") and blick == "vorn": z, x = np.nonzero(alpha == 255); lot = round(float(x[z > z.max() - 60].mean()) * AUS / N, 1)
        if g == "antennen" and blick == "vorn": lot = [orte[g][blick][n][0] for n in gelenke]      # je Antenne ein Lot
        orte[g][blick]["lot"] = lot
json.dump(orte, open(os.path.join(HIER, "mitte.json"), "w"), indent=1)
