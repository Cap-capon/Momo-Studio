"""gen_momo3d.py – baut web/momo3d.bin (Momo in 3D für die Seite Lagesensor) aus den echten Baugruppen des Zwillings.
   /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P gen_momo3d.py
Quelle: 09_code/zwilling/ausgabe/modell/momo.xml in der Grundhaltung „home“. Netze ausdünnen, von außen Unsichtbares weglassen.
Datei: uint32 Länge + JSON (teile: farbe, punkte, dreiecke; masse), dann je Teil int16 Lage ×3, int8 Normale ×3 (+1 leer), uint32 Dreiecke.
Achsen wie auf der Seite: x = Momos links, y = oben, z = vorn, Meter, Boden bei y = 0."""
import json, math, os, re, struct, sys
import xml.etree.ElementTree as ET
import bpy, numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

HIER = os.path.dirname(os.path.abspath(__file__)); MODELL = os.path.join(HIER, "../../zwilling/ausgabe/modell")
DREIECKE = {"druck": 5200, "kauf": 1500, "metall": 900}        # je Netz, höchstens
STRAHLEN = 40
zahlen = lambda s: [float(x) for x in s.split()]

wurzel = ET.parse(os.path.join(MODELL, "momo.xml")).getroot()
key = next(k for f in os.listdir(MODELL) if f == "scene_flat_terrain.xml" for k in ET.parse(os.path.join(MODELL, f)).getroot().iter("key") if k.get("name") == "home")
gelenke = iter(zahlen(key.get("qpos"))[7:])
farben = {m.get("name"): zahlen(m.get("rgba"))[:3] for m in wurzel.iter("material")}
netze = {m.get("name") or m.get("file")[:-4]: m for m in wurzel.iter("mesh") if m.get("file")}

def lage(e): return Matrix.Translation(zahlen(e.get("pos", "0 0 0"))) @ Quaternion(zahlen(e.get("quat", "1 0 0 0"))).normalized().to_matrix().to_4x4()

stuecke = []
def koerper(b, m):
    m = m @ lage(b)
    for j in b.findall("joint"):
        p = Matrix.Translation(zahlen(j.get("pos", "0 0 0")))
        m = m @ p @ Matrix.Rotation(next(gelenke), 4, Vector(zahlen(j.get("axis", "0 0 1")))) @ p.inverted()
    for g in b.findall("geom"):
        if g.get("type") == "mesh" and g.get("class") == "visual": stuecke.append((g.get("mesh"), g.get("material"), m @ lage(g)))
    for k in b.findall("body"): koerper(k, m)
koerper(wurzel.find("worldbody").find("body"), Matrix.Identity(4))
assert next(gelenke, None) is None, "Gelenke und home passen nicht zusammen"

ACHSEN = Matrix(((0, 1, 0, 0), (0, 0, 1, 0), (1, 0, 0, 0), (0, 0, 0, 1)))
fertig = []
for name, stoff, m in stuecke:
    bpy.ops.wm.stl_import(filepath=os.path.join(MODELL, "meshes", netze[name].get("file")))
    o = bpy.context.view_layer.objects.active
    o.matrix_world = Matrix.Identity(4)
    if netze[name].get("scale"): o.data.transform(Matrix.Diagonal(zahlen(netze[name].get("scale")) + [1]))
    o.data.transform(ACHSEN @ m)
    soll = DREIECKE["metall" if "metall" in stoff else "kauf" if "kauf" in stoff else "druck"] * (2.2 if name.startswith(("head_assembly__druck", "trunk_assembly__druck")) else 1)
    w = o.modifiers.new("w", "WELD"); w.merge_threshold = 1e-5
    if len(o.data.polygons) > soll: d = o.modifiers.new("d", "DECIMATE"); d.ratio = soll / len(o.data.polygons)
    bpy.ops.object.modifier_apply(modifier="w")
    if "d" in o.modifiers: bpy.ops.object.modifier_apply(modifier="d")
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(32))
    me = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh(); me.calc_loop_triangles()
    P = np.array([v.co[:] for v in me.vertices]); N = np.array([n.vector[:] for n in me.corner_normals])
    fertig.append((name, stoff, P, N, np.array([t.vertices[:] for t in me.loop_triangles]), np.array([t.loops[:] for t in me.loop_triangles])))

boden = min(f[2][:, 1].min() for f in fertig)
for f in fertig: f[2][:, 1] -= boden
alle_p, alle_t, ab = [], [], 0
for f in fertig: alle_p.append(f[2]); alle_t.append(f[4] + ab); ab += len(f[2])
baum = BVHTree.FromPolygons(np.vstack(alle_p).tolist(), np.vstack(alle_t).tolist())
gold = math.pi * (3 - math.sqrt(5))
richt = [Vector((math.sqrt(1 - h * h) * math.cos(gold * i), h, math.sqrt(1 - h * h) * math.sin(gold * i))) for i in range(STRAHLEN) for h in [1 - 2 * (i + .5) / STRAHLEN]]
def sichtbar(a, b, c):
    n = (b - a).cross(c - a)
    if n.length < 1e-14: return False
    n.normalize(); s = (a + b + c) / 3
    for seite in (n, -n):
        for r in richt:
            if r.dot(seite) > .08 and baum.ray_cast(s + seite * 2e-4, r)[0] is None: return True
    return False

gruppen, vor, nach = {}, 0, 0
for name, stoff, P, N, T, L in fertig:
    V = [Vector(p) for p in P]; ok = np.array([sichtbar(V[a], V[b], V[c]) for a, b, c in T], bool); vor += len(T); nach += ok.sum()
    if ok.any(): gruppen.setdefault("%.3f %.3f %.3f" % tuple(farben[stoff]), []).append((P[T[ok].ravel()], N[L[ok].ravel()]))
skala = 32000 / max(np.abs(np.vstack(alle_p)).max(), .1)
kopf, daten = {"skala": skala, "teile": [], "masse": [np.vstack(alle_p).min(0).tolist(), np.vstack(alle_p).max(0).tolist()]}, b""
schirm = np.vstack([f[2] for f in fertig if f[0] == "head_assembly__kauf_0a0a0c"]); kopf["schirm"] = [schirm.min(0).tolist(), schirm.max(0).tolist()]
for farbe, liste in gruppen.items():
    q = np.hstack([np.rint(np.vstack([x[0] for x in liste]) * skala), np.rint(np.vstack([x[1] for x in liste]) * 127)]).astype(np.int16)
    u, idx = np.unique(q, axis=0, return_inverse=True)
    kopf["teile"].append({"farbe": [float(x) for x in farbe.split()], "punkte": len(u), "dreiecke": len(idx) // 3})
    lg = u[:, :3].astype("<i2").tobytes(); lg += b"\0" * (-len(lg) % 4)
    daten += lg + np.hstack([u[:, 3:], np.zeros((len(u), 1), int)]).astype(np.int8).tobytes() + idx.ravel().astype("<u4").tobytes()
j = json.dumps(kopf).encode(); j += b" " * (-len(j) % 4)
with open(os.path.join(HIER, "momo3d.bin"), "wb") as f: f.write(struct.pack("<I", len(j)) + j + daten)
print("GEBAUT", vor, "→", nach, "Dreiecke,", 4 + len(j) + len(daten), "Byte", kopf["masse"], kopf["schirm"])
