"""Unreal-Stellvertreter für den Engine-Vergleich: dasselbe Zimmer wie raum_mockup.html (raum.json), Momo in derselben Pose
aus dem laufenden Studio (/api/szene, /api/netz, /api/strom), mit Cycles path-traced gerendert.

  /Applications/Blender.app/Contents/MacOS/Blender -b -P blender_raum.py -- <studio-url> <zielordner> [samples]
"""
import json
import math
import os
import struct
import sys
import time
import urllib.request

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

ARGS = sys.argv[sys.argv.index("--") + 1:]
URL, ZIEL = ARGS[0].rstrip("/"), ARGS[1]
SAMPLES = int(ARGS[2]) if len(ARGS) > 2 else 192
HIER = os.path.dirname(os.path.abspath(__file__))
R = json.load(open(os.path.join(HIER, "raum.json"), encoding="utf-8"))


def holen(pfad):
    return urllib.request.urlopen(URL + pfad, timeout=60).read()


def erstes_bild():
    with urllib.request.urlopen(URL + "/api/strom", timeout=30) as s:
        for zeile in s:
            if zeile.startswith(b"data: "):
                return json.loads(zeile[6:])


# ---------------------------------------------------------------- Szene leeren, Cycles
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "METAL"
prefs.get_devices()
for d in prefs.devices:
    d.use = True
sc.cycles.device = "GPU"
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 3200, 2000, 100
sc.view_settings.view_transform = "AgX"
sc.render.image_settings.file_format = "PNG"


# ---------------------------------------------------------------- Materialien
def bild(pfad, farbig):
    b = bpy.data.images.load(pfad, check_existing=True)
    if not farbig:
        b.colorspace_settings.name = "Non-Color"
    return b


def pbr(name, wdh):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    p = n["Principled BSDF"]
    koord, abb = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
    abb.inputs["Scale"].default_value = (wdh[0], wdh[1], 1)
    l.new(koord.outputs["UV"], abb.inputs["Vector"])
    t = lambda k, farbig: n.new("ShaderNodeTexImage")
    d = n.new("ShaderNodeTexImage"); d.image = bild(os.path.join(HIER, "tex", f"{name}_diff_1k.jpg"), True)
    r = n.new("ShaderNodeTexImage"); r.image = bild(os.path.join(HIER, "tex", f"{name}_rough_1k.jpg"), False)
    nn = n.new("ShaderNodeTexImage"); nn.image = bild(os.path.join(HIER, "tex", f"{name}_nor_gl_1k.jpg"), False)
    nm = n.new("ShaderNodeNormalMap")
    for x in (d, r, nn):
        l.new(abb.outputs["Vector"], x.inputs["Vector"])
    l.new(d.outputs["Color"], p.inputs["Base Color"])
    l.new(r.outputs["Color"], p.inputs["Roughness"])
    l.new(nn.outputs["Color"], nm.inputs["Color"])
    l.new(nm.outputs["Normal"], p.inputs["Normal"])
    return m


def einfach(name, farbe, rau, metall=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*farbe, 1)
    p.inputs["Roughness"].default_value = rau
    p.inputs["Metallic"].default_value = metall
    return m


def quader(name, mat, groesse, ort):
    bpy.ops.mesh.primitive_cube_add(size=1, location=ort)
    o = bpy.context.active_object
    o.name = name
    o.scale = groesse
    bpy.ops.object.transform_apply(scale=True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.uv.cube_project(cube_size=1.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    o.data.materials.append(mat)
    return o


# ---------------------------------------------------------------- Zimmer
L, B, H = R["raum"]["laenge"], R["raum"]["breite"], R["raum"]["hoehe"]
F = R["raum"]["fenster"]
bpy.ops.mesh.primitive_plane_add(size=1)
boden = bpy.context.active_object
boden.scale = (L, B, 1)
bpy.ops.object.transform_apply(scale=True)
boden.data.materials.append(pbr(R["boden"], R["boden_wdh"]))
wand = pbr(R["wand"], [1.0, 1.0])
D, seite = 0.08, (B - F["breite"]) / 2
quader("Wand hinten", wand, (L + 2 * D, D, H), (0, B / 2 + D / 2, H / 2))
quader("Wand vorn", wand, (L + 2 * D, D, H), (0, -B / 2 - D / 2, H / 2))
quader("Wand links", wand, (D, B, H), (-L / 2 - D / 2, 0, H / 2))
quader("Fenster 1", wand, (D, seite, H), (L / 2 + D / 2, -(F["breite"] / 2 + seite / 2), H / 2))
quader("Fenster 2", wand, (D, seite, H), (L / 2 + D / 2, F["breite"] / 2 + seite / 2, H / 2))
quader("Brüstung", wand, (D, F["breite"], F["unten"]), (L / 2 + D / 2, 0, F["unten"] / 2))
quader("Sturz", wand, (D, F["breite"], H - F["unten"] - F["hoehe"]), (L / 2 + D / 2, 0, (H + F["unten"] + F["hoehe"]) / 2))
quader("Decke", einfach("Decke", (0.88, 0.87, 0.84), 0.9), (L, B, 0.05), (0, 0, H + 0.025))
leiste = einfach("Leiste", (0.9, 0.88, 0.84), 0.45)
quader("Leiste h", leiste, (L, 0.015, 0.08), (0, B / 2 - 0.008, 0.04))
quader("Leiste v", leiste, (L, 0.015, 0.08), (0, -B / 2 + 0.008, 0.04))
quader("Leiste l", leiste, (0.015, B, 0.08), (-L / 2 + 0.008, 0, 0.04))
tp = R["teppich"]
quader("Teppich", pbr(tp["textur"], tp["wdh"]), (tp["groesse"][0], tp["groesse"][1], 0.01), (tp["pos"][0], tp["pos"][1], 0.005))

# ---------------------------------------------------------------- Möbel (glTF, der Import dreht y-oben auf z-oben)
for m in R["modelle"]:
    vorher = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(HIER, "modelle", m["name"], f"{m['name']}_1k.gltf"))
    neu = [o for o in bpy.data.objects if o not in vorher]
    halter = bpy.data.objects.new(m["name"], None)
    sc.collection.objects.link(halter)
    for o in neu:
        if o.parent is None:
            o.parent = halter
    halter.location = m["pos"]
    halter.rotation_euler = (0, 0, math.radians(m.get("dreh", 0)))

# ---------------------------------------------------------------- Licht
welt = bpy.data.worlds.new("Welt")
sc.world = welt
welt.use_nodes = True
wn = welt.node_tree.nodes
env = wn.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(os.path.join(HIER, R["hdri"]))
welt.node_tree.links.new(env.outputs["Color"], wn["Background"].inputs["Color"])
wn["Background"].inputs["Strength"].default_value = 0.6
s = R["sonne"]
sonne = bpy.data.objects.new("Sonne", bpy.data.lights.new("Sonne", "SUN"))
sc.collection.objects.link(sonne)
richtung = Vector(s["nach"]) - Vector(s["von"])
sonne.rotation_euler = richtung.to_track_quat("-Z", "Y").to_euler()
sonne.data.energy = s["staerke"] * 1.2
sonne.data.color = s["farbe"]
sonne.data.angle = math.radians(1.5)
lp = R["lampe"]
lampe = bpy.data.objects.new("Lampe", bpy.data.lights.new("Lampe", "POINT"))
sc.collection.objects.link(lampe)
lampe.location = lp["pos"]
lampe.data.energy = lp["staerke"]
lampe.data.color = lp["farbe"]
lampe.data.shadow_soft_size = 0.08

# ---------------------------------------------------------------- Momo aus dem Studio, gleiche Pose
szene = json.loads(holen("/api/szene"))
pose = erstes_bild()
netze = {}
for i in sorted({g["mesh"] for g in szene["geoms"]}):
    b = holen(f"/api/netz/{i}")
    nv, nf = struct.unpack_from("<II", b, 0)
    v = np.frombuffer(b, np.float32, nv * 3, 8).reshape(-1, 3)
    f = np.frombuffer(b, np.uint32, nf * 3, 8 + nv * 12).reshape(-1, 3)
    me = bpy.data.meshes.new(f"momo_netz_{i}")
    me.from_pydata(v.tolist(), [], f.tolist())
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(38))
    netze[i] = me
mats = {}
for k, g in enumerate(szene["geoms"]):
    rgba = tuple(round(x, 3) for x in g["rgba"])
    if rgba not in mats:
        hell = sum(rgba[:3]) / 3
        metall = 0.6 < rgba[0] < 0.78 and abs(rgba[0] - rgba[2]) < 0.06
        farbe = tuple((c / 12.92) if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgba[:3])
        mats[rgba] = einfach(f"momo_{len(mats)}", farbe, 0.35 if metall else 0.5 if hell < 0.25 else 0.62, 0.75 if metall else 0.03)
    o = bpy.data.objects.new(f"momo_{k}", netze[g["mesh"]])
    o.data.materials.clear() if o.data.users > 1 and False else None
    o.active_material = None
    sc.collection.objects.link(o)
    o.material_slots and None
    o.data.materials.append(mats[rgba]) if not o.data.materials else None
    o.material_slots[0].link = "OBJECT"
    o.material_slots[0].material = mats[rgba]
    kb = g["koerper"]
    welt_k = Matrix.Translation(pose["pos"][3 * kb:3 * kb + 3]) @ Quaternion(pose["quat"][4 * kb:4 * kb + 4]).to_matrix().to_4x4()
    lokal = Matrix.Translation(g["pos"]) @ Quaternion(g["quat"]).to_matrix().to_4x4()
    o.matrix_world = welt_k @ lokal

# Gesicht: neutral wie im Dashboard, als leuchtendes Bild vor dem Display
d = szene.get("display")
if d:
    W, Hh = 640, 380
    yy, xx = np.mgrid[0:Hh, 0:W]
    pix = np.zeros((Hh, W, 4), np.float32)
    pix[..., :3] = (0.016, 0.035, 0.043)
    pix[..., 3] = 1
    def rund(cx, cy, w, h, r):
        dx = np.maximum(np.abs(xx - cx) - (w / 2 - r), 0)
        dy = np.maximum(np.abs(yy - cy) - (h / 2 - r), 0)
        return dx * dx + dy * dy <= r * r
    tuerkis = (0.373, 0.890, 0.875)
    for cx in (190, 450):
        pix[rund(cx, 150, 156, 176, 50), :3] = tuerkis
    t = np.linspace(0, 1, 400)
    for k in range(400):
        px = (1 - t[k]) ** 2 * 290 + 2 * (1 - t[k]) * t[k] * 320 + t[k] ** 2 * 350
        py = (1 - t[k]) ** 2 * 284 + 2 * (1 - t[k]) * t[k] * 314 + t[k] ** 2 * 284
        pix[((xx - px) ** 2 + (yy - py) ** 2) <= 36, :3] = tuerkis
    img = bpy.data.images.new("gesicht", W, Hh)
    img.pixels = np.flipud(pix).ravel()
    me = bpy.data.meshes.new("gesicht")
    me.from_pydata([(-d["breite"] / 2, -d["hoehe"] / 2, 0), (d["breite"] / 2, -d["hoehe"] / 2, 0), (d["breite"] / 2, d["hoehe"] / 2, 0), (-d["breite"] / 2, d["hoehe"] / 2, 0)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new()
    for i, c in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[i].uv = c
    m = bpy.data.materials.new("gesicht")
    m.use_nodes = True
    n = m.node_tree.nodes
    n.remove(n["Principled BSDF"])
    em, tx = n.new("ShaderNodeEmission"), n.new("ShaderNodeTexImage")
    tx.image = img
    em.inputs["Strength"].default_value = 1.4
    m.node_tree.links.new(tx.outputs["Color"], em.inputs["Color"])
    m.node_tree.links.new(em.outputs["Emission"], n["Material Output"].inputs["Surface"])
    me.materials.append(m)
    f = bpy.data.objects.new("gesicht", me)
    sc.collection.objects.link(f)
    kopf = szene["koerper"].index("head_assembly")
    welt_k = Matrix.Translation(pose["pos"][3 * kopf:3 * kopf + 3]) @ Quaternion(pose["quat"][4 * kopf:4 * kopf + 4]).to_matrix().to_4x4()
    basis = Matrix((d["rechts"], d["oben"], d["normal"])).transposed().to_4x4()
    basis.translation = d["mitte"]
    f.matrix_world = welt_k @ basis

# ---------------------------------------------------------------- Kameras und Rendern
cam = bpy.data.objects.new("Kamera", bpy.data.cameras.new("Kamera"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.sensor_fit = "VERTICAL"
zeiten = {}
for i, name in enumerate(["weit", "momo", "nah"]):
    k = R["kameras"][name]
    cam.location = k["pos"]
    cam.rotation_euler = (Vector(k["ziel"]) - Vector(k["pos"])).to_track_quat("-Z", "Y").to_euler()
    cam.data.angle_y = math.radians(k["fov"])
    cam.data.clip_start = 0.02
    sc.render.filepath = os.path.join(ZIEL, f"blender_{i + 1}_{name}.png")
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    zeiten[name] = round(time.time() - t0, 1)
    print(f"GERENDERT {name}: {zeiten[name]} s", flush=True)
json.dump(dict(samples=SAMPLES, aufloesung=[3200, 2000], sekunden=zeiten, blender=bpy.app.version_string,
               geraete=[d.name for d in prefs.devices if d.use]), open(os.path.join(ZIEL, "blender_renderzeiten.json"), "w"), indent=1)
