"""Raumlicht für das Momo-Studio vorab rechnen.

Baut einen Raum aus raeume.json (Poly-Haven-Inhalte), rechnet mit Cycles das Licht (direkt und indirekt, mit Farbe) in je
eine Lichttextur pro Teil und schreibt glb/<raum>.glb: jedes Teil mit genau einer UV-Karte und seiner Lichttextur als
Grundfarbe. Im Studio werden diese Teile unbeleuchtet gezeigt (das Licht ist schon drin); Momo bleibt live beleuchtet.

  /Applications/Blender.app/Contents/MacOS/Blender -b -P blender_backen.py -- <raum> [samples]
"""
import json
import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

ARGS = sys.argv[sys.argv.index("--") + 1:]
RAUM = ARGS[0]
SAMPLES = int(ARGS[1]) if len(ARGS) > 1 else 96
GLAETTEN = float(os.environ.get("MOMO_GLAETTEN", "2.0"))          # Glättung des Lichts in Pixeln je 512 px (0 = aus)
HIER = os.path.dirname(os.path.abspath(__file__))
R = json.load(open(os.path.join(HIER, "raeume.json"), encoding="utf-8"))[RAUM]
ZIEL = os.path.join(HIER, "glb")
os.makedirs(ZIEL, exist_ok=True)
T0 = time.time()

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
try:                                                               # Mac: Metal; sonst (Linux/Cloud) CPU
    prefs.compute_device_type = os.environ.get("MOMO_BLENDER_GERAET", "METAL")
    prefs.get_devices()
    for d in prefs.devices:
        d.use = True
    sc.cycles.device = "GPU" if any(d.type != "CPU" for d in prefs.devices) else "CPU"
except TypeError:
    sc.cycles.device = "CPU"
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = False


def bild(pfad, farbig=True):
    b = bpy.data.images.load(pfad, check_existing=True)
    if not farbig:
        b.colorspace_settings.name = "Non-Color"
    return b


def pbr(name, wdh, hell=1.0):
    """hell: Faktor auf die Helligkeit der Textur (raeume.json boden.hell / wand.hell), für hellere Räume ohne neue Texturen."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    p = n["Principled BSDF"]
    koord, abb = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
    abb.inputs["Scale"].default_value = (wdh[0], wdh[1], 1)
    l.new(koord.outputs["UV"], abb.inputs["Vector"])
    d = n.new("ShaderNodeTexImage"); d.image = bild(os.path.join(HIER, "tex", f"{name}_diff_1k.jpg"))
    r = n.new("ShaderNodeTexImage"); r.image = bild(os.path.join(HIER, "tex", f"{name}_rough_1k.jpg"), False)
    nn = n.new("ShaderNodeTexImage"); nn.image = bild(os.path.join(HIER, "tex", f"{name}_nor_gl_1k.jpg"), False)
    nm = n.new("ShaderNodeNormalMap")
    for x in (d, r, nn):
        l.new(abb.outputs["Vector"], x.inputs["Vector"])
    if hell != 1.0:
        hs = n.new("ShaderNodeHueSaturation")
        hs.inputs["Value"].default_value = hell
        l.new(d.outputs["Color"], hs.inputs["Color"])
        l.new(hs.outputs["Color"], p.inputs["Base Color"])
    else:
        l.new(d.outputs["Color"], p.inputs["Base Color"])
    l.new(r.outputs["Color"], p.inputs["Roughness"])
    l.new(nn.outputs["Color"], nm.inputs["Color"])
    l.new(nm.outputs["Normal"], p.inputs["Normal"])
    return m


def farbe_matt(name, farbe, rau=0.85, struktur=0.0):
    """Gestrichene Fläche: Farbe mit ganz leichter Unruhe (sonst wirkt sie wie Plastik)."""
    m = einfach(name, farbe, rau)
    if struktur:
        n, l = m.node_tree.nodes, m.node_tree.links
        rausch = n.new("ShaderNodeTexNoise"); rausch.inputs["Scale"].default_value = 180.0
        bump = n.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = struktur; bump.inputs["Distance"].default_value = 0.002
        l.new(rausch.outputs["Fac"], bump.inputs["Height"])
        l.new(bump.outputs["Normal"], n["Principled BSDF"].inputs["Normal"])
    return m


def stoff(name, farbe, flecken=0.08):
    """Wollteppich/Stoff: Grundfarbe, leicht fleckig, rau."""
    m = einfach(name, farbe, 0.95)
    n, l = m.node_tree.nodes, m.node_tree.links
    rausch = n.new("ShaderNodeTexNoise"); rausch.inputs["Scale"].default_value = 60.0; rausch.inputs["Detail"].default_value = 8.0
    mix = n.new("ShaderNodeMix"); mix.data_type = "RGBA"
    mix.inputs[6].default_value = (*[c * (1 - flecken) for c in farbe], 1); mix.inputs[7].default_value = (*[min(1, c * (1 + flecken)) for c in farbe], 1)
    l.new(rausch.outputs["Fac"], mix.inputs[0])
    l.new(mix.outputs[2], n["Principled BSDF"].inputs["Base Color"])
    bump = n.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.3
    l.new(rausch.outputs["Fac"], bump.inputs["Height"]); l.new(bump.outputs["Normal"], n["Principled BSDF"].inputs["Normal"])
    return m


def einfach(name, farbe, rau=0.8):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*farbe, 1)
    p.inputs["Roughness"].default_value = rau
    return m


TEILE = []                                                         # (Objekt, Kantenlänge der Lichttextur)


def flaeche(name, mat, ecken, aufloesung, umdrehen=False):
    """Viereck aus 4 Ecken; umdrehen=True kehrt die Normale um (Wände: Normale zeigt in den Raum)."""
    me = bpy.data.meshes.new(name)
    me.from_pydata(ecken, [], [(0, 3, 2, 1) if umdrehen else (0, 1, 2, 3)])
    uv = me.uv_layers.new(name="UVMap")
    breite = (Vector(ecken[1]) - Vector(ecken[0])).length
    hoehe = (Vector(ecken[3]) - Vector(ecken[0])).length
    for i, (u, v) in enumerate([(0, 0), (breite, 0), (breite, hoehe), (0, hoehe)]):
        uv.data[i].uv = (u, v)
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    me.materials.append(mat)
    TEILE.append((o, aufloesung))
    return o


def quader(name, mat, groesse, ort, aufloesung):
    bpy.ops.mesh.primitive_cube_add(size=1, location=ort)
    o = bpy.context.active_object
    o.name = name
    o.scale = groesse
    bpy.ops.object.transform_apply(scale=True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.uv.cube_project(cube_size=1.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    o.data.materials.append(mat)
    TEILE.append((o, aufloesung))
    return o


# ---------------------------------------------------------------- Boden, Wände mit Fenstern, Decke
b = R["boden"]
x0, x1 = b["x"]
y0, y1 = b["y"]
H = R["wand"]["hoehe"]
flaeche("boden", pbr(b["textur"], [1 / ((x1 - x0) / b["wdh"][0]), 1 / ((y1 - y0) / b["wdh"][1])], b.get("hell", 1.0)),
        [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)], 2048)
wm = (farbe_matt("wand", R["wand"]["farbe"], 0.9, 0.015) if "farbe" in R["wand"]
      else pbr(R["wand"]["textur"], [R["wand"]["wdh_je_m"]] * 2, R["wand"].get("hell", 1.0)))
WAENDE = {                                                         # Anfang, Ende (innen gesehen links → rechts)
    "x+": ((x1, y0), (x1, y1)), "y+": ((x1, y1), (x0, y1)), "x-": ((x0, y1), (x0, y0)), "y-": ((x0, y0), (x1, y0)),
}
for wname, (a, e) in WAENDE.items():
    a, e = Vector((*a, 0)), Vector((*e, 0))
    lang = (e - a).length
    richt = (e - a).normalized()
    # Fenster-"mitte" ist die Koordinate entlang der Wand (x bzw. y); in Abstand ab Wandanfang umrechnen und danach sortieren
    achse = 1 if wname in ("x+", "x-") else 0
    abstand = lambda f: (f["mitte"] - a[achse]) * (1 if richt[achse] > 0 else -1)
    fenster = sorted([f for f in R.get("fenster", []) if f["wand"] == wname], key=abstand)
    stuecke, pos = [], 0.0
    for f in fenster:
        m = abstand(f)
        f0, f1 = m - f["breite"] / 2, m + f["breite"] / 2
        stuecke.append((pos, f0, 0, H))
        stuecke.append((f0, f1, 0, f["unten"]))
        stuecke.append((f0, f1, f["unten"] + f["hoehe"], H))
        pos = f1
    stuecke.append((pos, lang, 0, H))
    for i, (s0, s1, z0, z1) in enumerate(stuecke):
        if s1 - s0 < 1e-3 or z1 - z0 < 1e-3:
            continue
        p0, p1 = a + richt * s0, a + richt * s1
        flaeche(f"wand_{wname}_{i}", wm, [(p0.x, p0.y, z0), (p1.x, p1.y, z0), (p1.x, p1.y, z1), (p0.x, p0.y, z1)],
                1024 if (s1 - s0) * (z1 - z0) > 4 else 512, umdrehen=True)
if R.get("decke"):
    flaeche("decke", einfach("decke", tuple(R.get("decke_farbe", (0.86, 0.85, 0.82))), 0.9), [(x0, y1, H), (x1, y1, H), (x1, y0, H), (x0, y0, H)], 1024)

# Sockelleisten, Teppich, Linien, Säulen
leiste = einfach("leiste", tuple(R.get("leiste_farbe", (0.9, 0.88, 0.84))), 0.45)
if RAUM == "zimmer":
    for wname, (a, e) in WAENDE.items():
        a, e = Vector((*a, 0)), Vector((*e, 0))
        mitte, lang = (a + e) / 2, (e - a).length
        nach_innen = Vector((-(e - a).y, (e - a).x, 0)).normalized()
        g = (lang, 0.015, 0.08) if wname in ("y+", "y-") else (0.015, lang, 0.08)
        quader(f"leiste_{wname}", leiste, g, (mitte + nach_innen * 0.008).to_tuple() if False else (mitte.x + nach_innen.x * 0.008, mitte.y + nach_innen.y * 0.008, 0.04), 256)
tp = R.get("teppich")
if tp:
    quader("teppich", stoff("teppich", tp["farbe"]) if "farbe" in tp else pbr(tp["textur"], tp["wdh"]), (tp["groesse"][0], tp["groesse"][1], 0.01), (tp["pos"][0], tp["pos"][1], 0.005), 1024)
for i, li in enumerate(R.get("linien", [])):                        # x: [von, bis] und y: Zahl = Linie längs x; sonst längs y
    farbe = einfach(f"linie_{i}", tuple(li.get("farbe", (0.85, 0.55, 0.08))), 0.6)
    if isinstance(li["x"], list):
        quader(f"linie_{i}", farbe, (li["x"][1] - li["x"][0], li["breite"], 0.004), ((li["x"][0] + li["x"][1]) / 2, li["y"], 0.002), 512)
    else:
        quader(f"linie_{i}", farbe, (li["breite"], li["y"][1] - li["y"][0], 0.004), (li["x"], (li["y"][0] + li["y"][1]) / 2, 0.002), 512)
sa = R.get("saeulen")
if sa:
    beton = einfach("saeule", (0.5, 0.52, 0.55), 0.8)
    gelb = einfach("saeule_fuss", (0.85, 0.55, 0.08), 0.7)
    for x in sa["x"]:
        for y in sa["y"]:
            quader(f"saeule_{x}_{y}", beton, (sa["groesse"], sa["groesse"], H), (x, y, H / 2), 512)
            quader(f"fuss_{x}_{y}", gelb, (sa["groesse"] + 0.04, sa["groesse"] + 0.04, 0.5), (x, y, 0.25), 256)

# ---------------------------------------------------------------- Möbel (glTF)
for k, m in enumerate(R.get("modelle", [])):
    vorher = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(HIER, "modelle", m["name"], f"{m['name']}_1k.gltf"))
    neu = [o for o in bpy.data.objects if o not in vorher]
    halter = bpy.data.objects.new(f"{m['name']}_{k}", None)
    sc.collection.objects.link(halter)
    for o in neu:
        if o.parent is None:
            o.parent = halter
    halter.location = m["pos"]
    halter.rotation_euler = (0, 0, math.radians(m.get("dreh", 0)))
    bpy.context.view_layer.update()
    welt = {o: o.matrix_world.copy() for o in neu if o.type == "MESH"}   # erst alle lösen, dann setzen: sonst verliert ein
    for o, mw in welt.items():                                         # Elternteil mit Kindern (Schrank-Korpus) seine Lage
        o.parent = None
    for o, mw in welt.items():
        o.matrix_world = mw
    bpy.context.view_layer.update()
    for o in neu:
        if o.type == "MESH":
            for slot in o.material_slots:                          # Farbe fest setzen, z. B. heller Stoff statt schwarzem Leder
                for teil, rgb in (m.get("farbe") or {}).items():
                    if slot.material and teil in slot.material.name:
                        slot.material = slot.material.copy()
                        for pn in [x for x in slot.material.node_tree.nodes if x.type == "BSDF_PRINCIPLED"]:
                            for verb in list(pn.inputs["Base Color"].links):
                                slot.material.node_tree.links.remove(verb)
                            pn.inputs["Base Color"].default_value = (*rgb, 1)
            o.data = o.data.copy()                                 # gleiche Modelle mehrfach: eigene Lichttextur je Stück
            bpy.context.view_layer.objects.active = o
            for s in bpy.context.selected_objects:
                s.select_set(False)
            o.select_set(True)
            bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
            groesse = max(o.dimensions)
            TEILE.append((o, 1024 if groesse > 1.2 else 512))

# ---------------------------------------------------------------- Fensterrahmen (Glas kommt live im Studio dazu)
MAT = {}


def mat(name):
    """Feste Materialien für moderne, helle Möbel (raeume.json: bausteine[].mat)."""
    if name not in MAT:
        MAT[name] = {
            "weiss": lambda: einfach("weiss", (0.86, 0.86, 0.85), 0.5),
            "weiss_matt": lambda: farbe_matt("weiss_matt", (0.88, 0.88, 0.87), 0.85, 0.02),
            "eiche": lambda: pbr("laminate_floor_02", [1.2, 1.2], 1.35),
            "anthrazit": lambda: einfach("anthrazit", (0.045, 0.047, 0.05), 0.45),
            "stoff_grau": lambda: stoff("stoff_grau", (0.42, 0.42, 0.41)),
            "stoff_sand": lambda: stoff("stoff_sand", (0.62, 0.56, 0.47)),
            "beton_hell": lambda: farbe_matt("beton_hell", (0.62, 0.62, 0.6), 0.8, 0.1),
            "salbei": lambda: einfach("salbei", (0.36, 0.43, 0.36), 0.7),
            "terrakotta": lambda: einfach("terrakotta", (0.55, 0.27, 0.16), 0.8),
        }[name]()
    return MAT[name]


def fase(o, breite=0.004):
    if min(o.dimensions) < breite * 3:
        return
    mod = o.modifiers.new("fase", "BEVEL"); mod.width = breite; mod.segments = 2; mod.limit_method = "ANGLE"
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=mod.name)


def zylinder(name, m, r, h, ort, aufloesung, ecken=48):
    bpy.ops.mesh.primitive_cylinder_add(vertices=ecken, radius=r, depth=h, location=ort)
    o = bpy.context.active_object; o.name = name
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.uv.cylinder_project(); bpy.ops.object.mode_set(mode="OBJECT")
    o.data.materials.append(m)
    TEILE.append((o, aufloesung))
    return o


rahmen = R.get("fensterrahmen")
if rahmen:
    rm = einfach("rahmen", tuple(rahmen["farbe"]), 0.4)
    st, tief = rahmen.get("staerke", 0.05), rahmen.get("tiefe", 0.1)
    for i, f in enumerate(R.get("fenster", [])):
        x_wand = f["wand"] in ("x+", "x-")
        wpos = (x1 if f["wand"] == "x+" else x0) if x_wand else (y1 if f["wand"] == "y+" else y0)
        teile = [(f["mitte"], f["unten"] + st / 2, f["breite"], st), (f["mitte"], f["unten"] + f["hoehe"] - st / 2, f["breite"], st),
                 (f["mitte"] - f["breite"] / 2 + st / 2, f["unten"] + f["hoehe"] / 2, st, f["hoehe"]),
                 (f["mitte"] + f["breite"] / 2 - st / 2, f["unten"] + f["hoehe"] / 2, st, f["hoehe"])]
        n_felder = max(1, round(f["breite"] / rahmen.get("feld", 1.2)))
        for k in range(1, n_felder):
            teile.append((f["mitte"] - f["breite"] / 2 + f["breite"] * k / n_felder, f["unten"] + f["hoehe"] / 2, st * 0.8, f["hoehe"]))
        for j, (m_, z_, br, ho) in enumerate(teile):
            g = (tief, br, ho) if x_wand else (br, tief, ho)
            ort = (wpos, m_, z_) if x_wand else (m_, wpos, z_)
            quader(f"rahmen_{i}_{j}", rm, g, ort, 256)

# ---------------------------------------------------------------- Bausteine: schlichte moderne Möbel aus Grundformen
for k, bs in enumerate(R.get("bausteine", [])):
    m = mat(bs.get("mat", "weiss"))
    aufl = bs.get("licht", 512)
    if bs["form"] == "zylinder":
        o = zylinder(f"bs_{k}_{bs.get('name', '')}", m, bs["r"], bs["h"], (bs["pos"][0], bs["pos"][1], bs["pos"][2] + bs["h"] / 2), aufl)
    else:
        gr = bs["groesse"]
        o = quader(f"bs_{k}_{bs.get('name', '')}", m, gr, (bs["pos"][0], bs["pos"][1], bs["pos"][2] + gr[2] / 2), aufl)
    if bs.get("dreh"):
        o.rotation_euler[2] = math.radians(bs["dreh"])
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.transform_apply(rotation=True)
    if bs.get("fase", 0.004):
        fase(o, bs.get("fase", 0.004))

# ---------------------------------------------------------------- glb-Modelle (Khronos-Beispielmodelle, CC0/CC-BY, siehe LIZENZ)
for k, m in enumerate(R.get("glb_modelle", [])):
    vorher = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(HIER, "modelle_glb", m["datei"] + ".glb"))
    neu = [o for o in bpy.data.objects if o not in vorher]
    halter = bpy.data.objects.new(f"{m['datei']}_{k}", None)
    sc.collection.objects.link(halter)
    for o in neu:
        if o.parent is None:
            o.parent = halter
    halter.location = m["pos"]
    halter.rotation_euler = (0, 0, math.radians(m.get("dreh", 0)))
    halter.scale = [m.get("skala", 1.0)] * 3
    bpy.context.view_layer.update()
    for o in [o for o in neu if any(w in o.name for w in m.get("ohne", []))]:
        neu.remove(o); bpy.data.objects.remove(o, do_unlink=True)    # z. B. Glühwürmchen an der Pflanze
    for o in neu:
        if o.type != "MESH":
            continue
        for slot in o.material_slots:                              # Stoffvariante wählen, z. B. "fabric" → "fabric_gray"
            for alt, ersatz in (m.get("material") or {}).items():
                if slot.material and alt in slot.material.name and ersatz in bpy.data.materials:
                    slot.material = bpy.data.materials[ersatz]
        for slot in o.material_slots:
            for teil, rgb in (m.get("farbe") or {}).items():
                if slot.material and teil in slot.material.name:
                    slot.material = slot.material.copy()
                    for pn in [x for x in slot.material.node_tree.nodes if x.type == "BSDF_PRINCIPLED"]:
                        for verb in list(pn.inputs["Base Color"].links):
                            slot.material.node_tree.links.remove(verb)
                        pn.inputs["Base Color"].default_value = (*rgb, 1)
        o.data = o.data.copy()
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
        for s_ in bpy.context.selected_objects:
            s_.select_set(False)
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        TEILE.append((o, 1024 if max(o.dimensions) > 1.2 else 512))

# ---------------------------------------------------------------- Licht
welt = bpy.data.worlds.new("Welt")
sc.world = welt
welt.use_nodes = True
wn = welt.node_tree.nodes
env = wn.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(os.path.join(HIER, "hdri", f"{R.get('himmel_hinter_fenster', R['hdri'])}_2k.hdr"))
welt.node_tree.links.new(env.outputs["Color"], wn["Background"].inputs["Color"])
wn["Background"].inputs["Strength"].default_value = 1.0
s = R["sonne"]
sonne = bpy.data.objects.new("Sonne", bpy.data.lights.new("Sonne", "SUN"))
sc.collection.objects.link(sonne)
sonne.rotation_euler = Vector(s["richtung"]).to_track_quat("-Z", "Y").to_euler()
sonne.data.energy = s["staerke"]
sonne.data.color = s["farbe"]
sonne.data.angle = math.radians(1.5)
for i, lp in enumerate(R.get("lampen", [])):
    o = bpy.data.objects.new(f"lampe_{i}", bpy.data.lights.new(f"lampe_{i}", "POINT"))
    sc.collection.objects.link(o)
    o.location = lp["pos"]
    o.data.energy = lp["staerke"]
    o.data.color = lp["farbe"]
    o.data.shadow_soft_size = 0.08
for i, fl in enumerate(R.get("flaechenlichter", [])):
    li = bpy.data.lights.new(f"flaeche_{i}", "AREA")
    li.shape = "RECTANGLE"
    li.size, li.size_y = fl["groesse"]
    li.energy = fl["staerke"]
    o = bpy.data.objects.new(f"flaeche_{i}", li)
    sc.collection.objects.link(o)
    o.location = fl["pos"]                                         # strahlt nach unten (−z)

# ---------------------------------------------------------------- Licht in Texturen rechnen
sc.cycles.bake_type = "DIFFUSE"
sc.render.bake.use_pass_direct = True
sc.render.bake.use_pass_indirect = True
sc.render.bake.use_pass_color = True
sc.render.bake.margin = 6
fertig = []
for o, aufl in TEILE:
    me = o.data
    lu = me.uv_layers.new(name="licht")
    me.uv_layers.active = lu
    for s_ in bpy.context.selected_objects:
        s_.select_set(False)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(island_margin=0.01)
    bpy.ops.object.mode_set(mode="OBJECT")
    img = bpy.data.images.new(f"licht_{o.name}", aufl, aufl)
    hell = bpy.data.images.new(f"hell_{o.name}", aufl, aufl, alpha=True, float_buffer=True)   # nur Licht (rauscht)
    farbe = bpy.data.images.new(f"farbe_{o.name}", aufl, aufl, alpha=True)                    # nur Farbe (rauschfrei)
    for b_ in (hell, farbe):
        b_.pixels.foreach_set(np.zeros(aufl * aufl * 4, dtype=np.float32))
    zielknoten = []
    # jedes Material dieses Teils bekommt die Zieltextur als aktiven Knoten (Materialien vorher einzeln machen)
    for slot in o.material_slots:
        if slot.material is None:
            continue
        slot.material = slot.material.copy()
        nt = slot.material.node_tree
        for pn in [x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"]:   # Metall hätte im Diffus-Licht schwarz
            for verb in list(pn.inputs["Metallic"].links):
                nt.links.remove(verb)
            pn.inputs["Metallic"].default_value = 0.0
        ziel = nt.nodes.new("ShaderNodeTexImage")
        ziel.image = farbe
        zielknoten.append(ziel)
        uvn = nt.nodes.new("ShaderNodeUVMap")
        uvn.uv_map = "licht"
        nt.links.new(uvn.outputs["UV"], ziel.inputs["Vector"])
        nt.nodes.active = ziel
    t = time.time()
    # 1) Farbe allein (wenige Samples reichen), 2) Licht allein mit vielen Samples, danach glätten und multiplizieren:
    #    so rauscht nur das weiche Licht, und das lässt sich ohne Verlust an Holz- und Stoffmuster glätten
    sc.render.bake.use_pass_direct = sc.render.bake.use_pass_indirect = False
    sc.render.bake.use_pass_color = True
    sc.cycles.samples = 4
    bpy.ops.object.bake(type="DIFFUSE", uv_layer="licht")
    for z_ in zielknoten:
        z_.image = hell
    sc.render.bake.use_pass_direct = sc.render.bake.use_pass_indirect = True
    sc.render.bake.use_pass_color = False
    sc.cycles.samples = SAMPLES
    bpy.ops.object.bake(type="DIFFUSE", uv_layer="licht")
    n = aufl * aufl
    l_ = np.empty(n * 4, dtype=np.float32); hell.pixels.foreach_get(l_); l_ = l_.reshape(aufl, aufl, 4)
    f_ = np.empty(n * 4, dtype=np.float32); farbe.pixels.foreach_get(f_); f_ = f_.reshape(aufl, aufl, 4)
    maske = (l_[..., 3] > 0.5).astype(np.float32)
    sigma = GLAETTEN * aufl / 512.0
    if sigma > 0:
        from scipy import ndimage
        rgb = np.stack([ndimage.median_filter(l_[..., k], size=3) for k in range(3)], -1) * maske[..., None]
        oben = np.stack([ndimage.gaussian_filter(rgb[..., k], sigma) for k in range(3)], -1)
        unten = ndimage.gaussian_filter(maske, sigma)[..., None]
        licht_glatt = np.where(unten > 1e-3, oben / np.maximum(unten, 1e-3), l_[..., :3])
    else:
        licht_glatt = l_[..., :3]
    aus = np.ones((aufl, aufl, 4), dtype=np.float32)
    lin = np.where(f_[..., :3] <= 0.04045, f_[..., :3] / 12.92, ((f_[..., :3] + 0.055) / 1.055) ** 2.4)   # Farbtextur ist sRGB
    x_ = np.clip(licht_glatt * lin, 0, 1)
    aus[..., :3] = np.where(x_ <= 0.0031308, x_ * 12.92, 1.055 * x_ ** (1 / 2.4) - 0.055)
    img.pixels.foreach_set(aus.ravel())
    fertig.append((o, img, round(time.time() - t, 1)))
    print(f"GEBACKEN {o.name} {aufl}px {fertig[-1][2]} s", flush=True)

# ---------------------------------------------------------------- Ausgabe: je Teil nur die Lichttextur
for o, img, _ in fertig:
    img.file_format = "JPEG"
    me = o.data
    while any(u.name != "licht" for u in me.uv_layers):              # nach Namen, Verweise werden beim Entfernen ungültig
        me.uv_layers.remove(me.uv_layers[[u.name for u in me.uv_layers if u.name != "licht"][0]])
    me.uv_layers["licht"].name = "UVMap"
    me.uv_layers.active = me.uv_layers["UVMap"]
    me.uv_layers["UVMap"].active_render = True
    m = bpy.data.materials.new(f"m_{o.name}")
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    tx = m.node_tree.nodes.new("ShaderNodeTexImage")
    tx.image = img
    m.node_tree.links.new(tx.outputs["Color"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 1.0
    for s_ in o.material_slots:                                    # Objekt-Materialien (Beispielmodelle) zurück auf das Netz
        s_.link = "DATA"
    me.materials.clear()
    me.materials.append(m)
    o.material_slots[0].material = m
    me.polygons.foreach_set("material_index", [0] * len(me.polygons))
    if hasattr(me, "gltf2_variant_mesh_data"):
        me.gltf2_variant_mesh_data.clear()                         # Stoffvarianten der Beispielmodelle nicht mit ausgeben
    if hasattr(me, "gltf2_variant_default_materials"):
        me.gltf2_variant_default_materials.clear()                 # sonst setzt der Export das Original-Material (Samt navy) zurück
for x in bpy.data.objects:
    x.select_set(False)
for o, _, _ in fertig:
    o.select_set(True)
if os.environ.get("MOMO_BLEND_SICHERN"):
    bpy.ops.wm.save_as_mainfile(filepath=os.environ["MOMO_BLEND_SICHERN"])   # für schnelle Wiederholung der Ausgabe
pfad = os.path.join(ZIEL, f"{RAUM}.glb")
bpy.ops.export_scene.gltf(filepath=pfad, use_selection=True, export_format="GLB", export_image_format="JPEG",
                          export_jpeg_quality=88, export_yup=True, export_materials="EXPORT", export_normals=False)
fn = R.get("farbe_nach")                                            # Belichtung, Wärme, Filmic, Kontrast, Sättigung (glb_farbe.py)
if fn:
    sys.path.insert(0, HIER)
    import glb_farbe
    glb_farbe.main(pfad, pfad, fn.get("belichtung", 1.6), fn.get("waerme", 0.03), fn.get("kontrast", 1.08), fn.get("saettigung", 1.15))
json.dump(dict(raum=RAUM, samples=SAMPLES, teile=len(fertig), sekunden=round(time.time() - T0, 1),
               groesse_mb=round(os.path.getsize(pfad) / 1e6, 1), blender=bpy.app.version_string),
          open(os.path.join(ZIEL, f"{RAUM}.json"), "w"), indent=1)
print(f"FERTIG {pfad} {round(time.time() - T0, 1)} s", flush=True)
