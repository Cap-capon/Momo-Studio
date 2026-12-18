#!/usr/bin/env python3
"""Erzeugt web/gelenke.png: Momo von vorn aus dem 3D-Modell, für die Seite „Gelenke“. Alle Gelenke stehen
in der Mitte (0°), wie auf den Bildern aus gen_mitte.py. Der Ausschnitt ist 1360 × 1560 Bildpunkte ab (120, 110); in denselben Maßen stehen die Servo-Nummern in gelenke_seite.py (ORT).
Braucht mujoco und Pillow. Aufruf: python3 web/gen_gelenke.py"""
import os
import mujoco
import numpy as np
from PIL import Image

HIER = os.path.dirname(os.path.abspath(__file__))
MODELL = os.path.join(HIER, "../../zwilling/ausgabe/modell/momo.xml")
N, HOCH, MITTE, WEIT = 1800, .72, .32, 15.0          # Bildpunkte, sichtbare Höhe (m), Bildmitte über Boden (m), Abstand (m, fast ohne Perspektive)

s = mujoco.MjSpec.from_file(MODELL)
s.visual.global_.offwidth = s.visual.global_.offheight = N
m = s.compile(); d = mujoco.MjData(m)
d.qpos[:] = 0; d.qpos[:4] = 0, 0, .22, 1
mujoco.mj_forward(m, d)
m.vis.global_.fovy = float(np.degrees(2 * np.arctan(HOCH / 2 / WEIT))); m.stat.extent = 1; m.vis.map.znear = 5; m.vis.map.zfar = 40
m.vis.headlight.ambient[:] = .45; m.vis.headlight.diffuse[:] = .55; m.vis.headlight.specular[:] = .1
k = mujoco.MjvCamera(); k.lookat[:] = 0, 0, MITTE; k.distance, k.azimuth, k.elevation = WEIT, 180, 0
o = mujoco.MjvOption(); o.geomgroup[:] = 0; o.geomgroup[2] = 1; o.sitegroup[:] = 0
r = mujoco.Renderer(m, N, N)
r.update_scene(d, k, o); r.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = 0; farbe = r.render().copy()
r.enable_segmentation_rendering(); r.update_scene(d, k, o); da = r.render()[:, :, 0] >= 0
bild = Image.fromarray(np.dstack([farbe, (da * 255).astype(np.uint8)])).crop((220, 110, 1580, 1670)).resize((952, 1092), Image.LANCZOS)
bild.quantize(128, method=Image.Quantize.FASTOCTREE).save(os.path.join(HIER, "gelenke.png"), optimize=True)
for j in range(1, m.njnt): print(m.joint(j).name, [round(800 + d.xanchor[j][1] * N / HOCH), round((MITTE + HOCH / 2 - d.xanchor[j][2]) * N / HOCH)])      # Gelenkpunkte in denselben Maßen, für ORT
