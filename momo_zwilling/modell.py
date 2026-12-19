"""Modellbauer: Original-MJCF (Open_Duck_Playground) + Momos Teile + momo_massen.yaml → ausgabe/modell/momo.xml

- Körper und Gelenke des Originals bleiben (gleiche Namen, gleiche Rahmen, gleiche Fuß-Kollision).
- Sichtnetze: alle Teile je Körper als zwei Netze (Druck weiß, Kauf dunkel), im Körperrahmen, ausgedünnt.
- Massen: Masse, Schwerpunkt, Trägheit je Körper aus momo_massen.yaml.
- Neue Körper: Antennen (2) und Arme (2 × 5) → 26 angetriebene Gelenke.
- Grenzen: Beine Original, Hals/Kopf/Antennen/Arme aus gesten.py (GRENZEN).
- Aktuatoren: Klassen sts3215_12v / sts3032_5v aus konfig.yaml (STARTWERTE bis BAM, im XML markiert).
- IMU-Punkt auf den BNO055 (Bauraum Rumpf v5).
"""
import math
import os
import shutil
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
import trimesh
import yaml

from . import koerper as K, pfade, teile as T

MAX_FLAECHEN = {"druck": 60000, "kauf": 20000}   # nur Sichtnetze (Kollision bleibt wie im Original)
FARBE_KAUF = "#1E1E20"                 # Servos, Elektronik: fast schwarz
FARBE_METALL = "#B4B8BC"               # Alu-Hörner, Kugellager
METALL = ("palonier", "lager", "roll_bearing", "horn_")


def _rgba(hexwert):
    h = hexwert.lstrip("#")
    return " ".join(f"{int(h[i:i + 2], 16) / 255:.3f}" for i in (0, 2, 4)) + " 1"


def _farbe(t, kf):
    """Sichtfarbe eines Teils → (Schlüssel, Hexwert). Druckteile: Filamentfarbe der Druckplatte (konfig.yaml)."""
    if t["art"] == "druck":
        return "druck_" + t["material"].lower().replace("-", "_"), kf["materialien"][t["material"]].get("farbe", "#EBEBE3")
    if t.get("farbe"):
        return "kauf_" + t["farbe"].lstrip("#").lower(), t["farbe"]
    if any(k in t["id"] for k in METALL):
        return "metall", FARBE_METALL
    return "kauf", FARBE_KAUF


def _quat(R):
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, np.asarray(R, float).reshape(9))
    return q


def _fmt(v, n=6):
    return " ".join(f"{x:.{n}g}" for x in v)


def _ausduennen(m, ziel):
    if len(m.faces) <= ziel:
        return m
    try:
        return m.simplify_quadric_decimation(face_count=ziel)
    except Exception:
        return m


def sichtnetze(teile, W, variante, ordner, kf=None):
    """Je Körper und Farbe ein STL im Körperrahmen (m). → {körper: [(farbschlüssel, datei)]}; Farben in sichtnetze.farben"""
    kf = kf or T.konfig()
    os.makedirs(ordner, exist_ok=True)
    for alt in os.listdir(ordner):                     # alte Sichtnetze weg (Farbgruppen können sich ändern)
        if "__" in alt and alt.endswith(".stl"):
            os.remove(os.path.join(ordner, alt))
    gruppen, sichtnetze.farben = {}, {}
    for t in teile:
        if t["variante"] not in (None, variante):
            continue
        fk, fh = _farbe(t, kf)
        sichtnetze.farben[fk] = fh
        gruppen.setdefault((t["koerper"], fk), []).append(t)
    out = {}
    for (kn, art), ts in sorted(gruppen.items()):
        netze = []
        for t in ts:
            if t.get("netz_sicht"):                        # echtes Netz fürs Bild (Masse kommt aus dem Fusion-Quader)
                netze.append(T._netz(t["netz_sicht"], t["T_sicht"]))
                continue
            if t.get("sichtbar") is False:
                continue                                   # Ersatzquader für Stecker und Leitungen an den Armen nicht anzeigen
            if t.get("quader") and not t.get("sichtbar"):
                continue                                   # Ersatzquader (Kabel, Schrauben) nicht anzeigen
            netze.append(T.netz(t))
        if not netze:
            continue
        m = trimesh.util.concatenate(netze)
        m.merge_vertices()
        m = _ausduennen(m, MAX_FLAECHEN["druck" if art.startswith("druck") else "kauf"])
        Tk = W[kn]
        m.vertices = (m.vertices / 1000 - Tk[:3, 3]) @ Tk[:3, :3]
        datei = f"{kn}__{art}.stl"
        m.export(os.path.join(ordner, datei))
        out.setdefault(kn, []).append((art, datei))
    return out


def bauen(massen=None, ausgabe=None):
    kf = T.konfig()
    variante = kf["kopf"]
    ordner = ausgabe or os.path.dirname(pfade.aus("modell", "momo.xml"))       # nicht rsplit("/"): Windows-Pfade
    massen = massen or yaml.safe_load(open(pfade.aus("momo_massen.yaml"), encoding="utf-8"))
    teile, _ = T.alle(kf)
    W = K.welt()
    netze = sichtnetze(teile, W, variante, os.path.join(ordner, "meshes"))
    GR, RUHE, STAND = K.gesten_grenzen()
    neu = K.neue_koerper()

    tree = ET.parse(pfade.MJCF_ORIGINAL)
    root = tree.getroot()
    root.set("model", "momo")
    root.insert(0, ET.Comment(" Momo (Open Duck Mini v2 Umbau) – ERZEUGT von 09_code/zwilling (modell.py), nicht von Hand ändern. "
                              f"Massen: momo_massen.yaml vom {massen['stand']}, Kopf {variante}. "))
    comp = root.find("compiler")
    comp.set("meshdir", "meshes")
    opt = root.find("option")
    opt.set("timestep", str(kf["simulation"]["timestep"]))

    # ---- Standardklassen: Aktuatoren 12 V / 5 V (STARTWERTE) statt sts3215 7,4 V
    for dflt in root.findall("default"):
        for c in list(dflt):
            if c.get("class") in ("sts3215", "backlash"):
                dflt.remove(c)
    dflt = ET.SubElement(root, "default")
    root.remove(dflt)
    root.insert(list(root).index(root.find("worldbody")), dflt)
    for name, a in kf["aktuatoren"].items():
        dflt.append(ET.Comment(f" {name}: {a['status']} – {a['quelle']} "))
        c = ET.SubElement(dflt, "default", {"class": name})
        ET.SubElement(c, "geom", contype="0", conaffinity="0")
        ET.SubElement(c, "joint", damping=str(a["damping"]), frictionloss=str(a["frictionloss"]), armature=str(a["armature"]))
        ET.SubElement(c, "position", kp=str(a["kp"]), kv=str(a["kv"]), forcerange=f"{-a['forcerange']} {a['forcerange']}")

    # ---- Netz-Assets: Original-Netze raus (außer Fußsohle als Kollision), Momo-Netze rein
    asset = root.find("asset")
    for el in list(asset):
        if el.tag == "mesh" and el.get("file") == "foot_bottom_tpu.stl":
            el.set("name", "foot_bottom_tpu")           # Fußsohle: Kollision wie im Original (Netz kopiert)
            shutil.copy(os.path.join(pfade.MJCF_ASSETS, "foot_bottom_tpu.stl"), os.path.join(ordner, "meshes", "foot_bottom_tpu.stl"))
        elif el.tag == "material" and el.get("name") == "foot_bottom_tpu_material":
            pass
        elif el.tag in ("mesh", "material"):
            asset.remove(el)
    for fk, fh in sorted(sichtnetze.farben.items()):
        ET.SubElement(asset, "material", name=f"momo_{fk}", rgba=_rgba(fh))

    _sicht.asset = asset
    bodies = {b.get("name"): b for b in root.iter("body")}
    # ---- bestehende Körper
    for kn, b in bodies.items():
        if kn == "base":
            continue
        for g in list(b.findall("geom")):
            if g.get("class") == "visual":
                b.remove(g)
        _inertial(b, massen["koerper"].get(kn))
        _sicht(b, kn, netze)
        j = b.find("joint")
        if j is not None:
            j.set("class", "sts3215_12v")
            jn = j.get("name")
            if jn in GR and not any(s in jn for s in ("hip", "knee", "ankle")):   # Beine: Original-Bereich
                lo, hi = GR[jn]
                j.set("range", f"{math.radians(lo):.6f} {math.radians(hi):.6f}")
                b.insert(list(b).index(j), ET.Comment(f" Grenze {lo} … {hi}° aus gesten.py "))
    # ---- Fußsohle: Kollision als Quader statt Netz. Das Netz bleibt
    # sichtbar als *_foot_bottom_tpu_netz. Maße = Hüllquader der Sohle im Körpersystem (8,1 × 41,3 × 103,1 mm), links wie rechts.
    for b in root.iter("body"):
        for g in list(b.findall("geom")):
            if g.get("mesh") == "foot_bottom_tpu" and g.get("class") == "collision":
                name = g.get("name") or ("left" if "2" not in (b.get("name") or "") else "right") + "_foot_bottom_tpu"
                g.set("class", "visual")
                g.set("name", name + "_netz")
                q = ET.Element("geom", {"type": "box", "class": "collision", "name": name, "pos": "0.013463 -0.034788 0.019052",
                                        "quat": "0.499143 0.501055 0.498692 0.501105", "size": "0.004071 0.020658 0.051566",
                                        "rgba": "0.31 0.3 0.28 1"})
                b.insert(list(b).index(g) + 1, q)
    # Kollision der Sohle: vier Kugeln statt Quader
    from . import sohle
    sohle.kugeln(root)
    # Teile mit kollision: quader (druckteile.yaml, Oberschenkel-Abdeckung S1): Hüllquader im Körper. contype 0 / conaffinity 1:
    # Boden, Möbel und Sohlen stoßen an, die beiden Abdeckungen untereinander nicht. Nicht contype 2: Bit 2 hört der Stoßquader
    # des Rumpfs (gelaende.py, welt.py), der die Oberschenkel umschließt.
    # Masse 0, sie steckt im inertial.
    for t in teile:
        if t.get("kollision") != "quader" or t["variante"] not in (None, variante):
            continue
        Tk = W[t["koerper"]]
        m = T.netz(t)
        m.vertices = (m.vertices / 1000 - Tk[:3, 3]) @ Tk[:3, :3]
        q = m.bounding_box_oriented
        b = bodies[t["koerper"]]
        e = ET.Element("geom", {"type": "box", "class": "collision", "name": f"{t['name']}_kollision", "pos": _fmt(q.primitive.transform[:3, 3]),
                                "quat": _fmt(_quat(q.primitive.transform[:3, :3])), "size": _fmt(np.array(q.primitive.extents) / 2),
                                "contype": "0", "conaffinity": "1", "mass": "0", "rgba": "0.9 0.9 0.88 1"})
        b.append(e)
    # ---- neue Körper
    for k in neu:
        eltern = bodies[k["eltern"]]
        Te = W[k["eltern"]]
        p_lokal = Te[:3, :3].T @ (k["p"] - Te[:3, 3])
        q_lokal = _quat(Te[:3, :3].T)                       # Körper weltparallel
        nb = ET.SubElement(eltern, "body", name=k["name"], pos=_fmt(p_lokal), quat=_fmt(q_lokal))
        nb.append(ET.Comment(f" Gelenk {k['gelenk']}, Servo {k['servo']}, gesten.py: {K.GESTEN_NAME[k['gelenk']]} "))
        lo, hi = GR[K.GESTEN_NAME[k["gelenk"]]]
        ET.SubElement(nb, "joint", name=k["gelenk"], type="hinge", axis=_fmt(k["achse"]), range=f"{math.radians(lo):.6f} {math.radians(hi):.6f}",
                      **{"class": k["aktuator"]})
        _inertial(nb, massen["koerper"].get(k["name"]))
        _sicht(nb, k["name"], netze)
        bodies[k["name"]] = nb

    # ---- IMU auf den BNO055 (Lage des Kaufteils bno055: Fusion-Export, sonst Bauraum-Netz)
    bno = next(t for t in teile if t["id"] == "trunk_assembly/bno055")
    p_bno = T.netz(bno).bounds.mean(0) / 1000
    imu = root.find(".//site[@name='imu']")
    imu.set("pos", _fmt(p_bno))
    bodies["base"].insert(list(bodies["base"]).index(imu), ET.Comment(f" IMU = BNO055, Lage: {bno['quelle'].split('; ')[-1]}. "
                                                                         "Achsen wie Rumpf – Einbaulage in rueckenmark.json (bno055_achsen) prüfen "))

    # ---- Aktuatoren: Reihenfolge = Gelenkreihenfolge im Baum
    act = root.find("actuator")
    for c in list(act):
        act.remove(c)
    act.append(ET.Comment(" Positionsregler wie Original (inheritrange); Klassen = Servotyp, Werte STARTWERT bis BAM "))
    for j in root.iter("joint"):
        if j.get("type") == "hinge" and j.get("name"):
            ET.SubElement(act, "position", name=j.get("name"), joint=j.get("name"), inheritrange="1", **{"class": j.get("class")})

    ET.indent(tree, space="  ")
    ziel = os.path.join(ordner, "momo.xml")
    tree.write(ziel, encoding="unicode", xml_declaration=False)
    szene(ordner, RUHE)
    gesten_posen(ordner, RUHE, GR)
    return ziel


GESTEN_JOINTS = ["left_antenna", "right_antenna",
                 "left_shoulder_pitch", "left_shoulder_roll", "left_elbow", "left_wrist_roll", "left_gripper",
                 "right_shoulder_pitch", "right_shoulder_roll", "right_elbow", "right_wrist_roll", "right_gripper"]


def gesten_posen(ordner, ruhe, grenzen):
    """Stellungen der Antennen und Arme aus gesten.json (alle Keyframes) → gesten_posen.npy [P, 12] in rad, Zeile 0 = Ruhe.
    Reihenfolge wie playground_momo/momo/constants.py GESTEN_JOINTS. Dient dem Training als Gestenplan."""
    import json
    g = json.load(open(pfade.GESTEN_JSON, encoding="utf-8"))
    namen = [K.GESTEN_NAME[j] for j in GESTEN_JOINTS]
    zeilen = [[ruhe.get(n, 0.0) for n in namen]]
    for ge in g.values():
        for _, kf in ge["keyframes"]:
            zeilen.append([kf.get(n, ruhe.get(n, 0.0)) for n in namen])
    a = np.radians(np.array(zeilen, float))
    lo = np.radians([grenzen[n][0] for n in namen])
    hi = np.radians([grenzen[n][1] for n in namen])
    a = np.clip(a, lo, hi)
    a = np.unique(np.round(a, 4), axis=0) if len(a) > 1 else a
    ruhe_z = np.radians([[ruhe.get(n, 0.0) for n in namen]])
    a = np.concatenate([ruhe_z, a[~np.all(np.isclose(a, ruhe_z, atol=1e-3), axis=1)]])
    np.save(os.path.join(ordner, "gesten_posen.npy"), a.astype(np.float32))


def _inertial(b, km):
    alt = b.find("inertial")
    idx = list(b).index(alt) if alt is not None else 0
    if alt is not None:
        b.remove(alt)
    if km is None:
        el = ET.Element("inertial", pos="0 0 0", mass="0.001", diaginertia="1e-7 1e-7 1e-7")
    else:
        ti = km["traegheit_kgm2"]
        el = ET.Element("inertial", pos=_fmt(km["schwerpunkt_koerper_m"]), mass=f"{km['masse_kg']:.6g}",
                        fullinertia=_fmt([ti["ixx"], ti["iyy"], ti["izz"], ti["ixy"], ti["ixz"], ti["iyz"]]))
    b.insert(idx, el)


def _sicht(b, kn, netze):
    pos = 1 if b.find("joint") is None else list(b).index(b.find("joint")) + 1
    for art, datei in netze.get(kn, []):
        name = datei[:-4]
        root_asset = _sicht.asset
        ET.SubElement(root_asset, "mesh", name=name, file=datei)
        g = ET.Element("geom", type="mesh", mesh=name, material=f"momo_{art}", **{"class": "visual"})
        b.insert(pos, g)


def szene(ordner, ruhe):
    """Szene mit Boden und Grundhaltung (home): Beine Stand der Laufpolicy, Kopf 0, Antennen/Arme RUHE."""
    m = mujoco.MjModel.from_xml_path(os.path.join(ordner, "momo.xml"))
    namen = [m.joint(i).name for i in range(m.njnt) if m.jnt_type[i] == mujoco.mjtJoint.mjJNT_HINGE]
    orig = {"left_hip_yaw": 0.002, "left_hip_roll": 0.053, "left_hip_pitch": -0.63, "left_knee": 1.368, "left_ankle": -0.784,
            "right_hip_yaw": -0.003, "right_hip_roll": -0.065, "right_hip_pitch": 0.635, "right_knee": 1.379, "right_ankle": -0.796}
    q = []
    for n in namen:
        if n in orig:
            q.append(orig[n])
        else:
            q.append(math.radians(ruhe.get(K.GESTEN_NAME.get(n, n), 0.0)))
    d = mujoco.MjData(m)
    d.qpos[:3] = [0, 0, 0.5]
    d.qpos[3:7] = [1, 0, 0, 0]
    d.qpos[7:] = q
    mujoco.mj_forward(m, d)
    # tiefster Punkt aller Kollisionskörper
    tief = []
    for g in range(m.ngeom):
        if not (m.geom_contype[g] or m.geom_conaffinity[g]):
            continue
        R = d.geom_xmat[g].reshape(3, 3)
        typ = m.geom_type[g]
        if typ == mujoco.mjtGeom.mjGEOM_MESH:
            mid = m.geom_dataid[g]
            v = m.mesh_vert[m.mesh_vertadr[mid]:m.mesh_vertadr[mid] + m.mesh_vertnum[mid]]
            tief.append((v @ R.T + d.geom_xpos[g])[:, 2].min())
        elif typ == mujoco.mjtGeom.mjGEOM_SPHERE:
            tief.append(d.geom_xpos[g][2] - m.geom_size[g][0])
        elif typ == mujoco.mjtGeom.mjGEOM_BOX:
            tief.append(d.geom_xpos[g][2] - np.abs(R[2]) @ m.geom_size[g])
    z0 = 0.5 - min(tief) + 0.0005
    vorlage = open(os.path.join(os.path.dirname(pfade.MJCF_ORIGINAL), "scene_flat_terrain.xml"), encoding="utf-8").read()
    a = vorlage.index("<keyframe>")
    b = vorlage.index("</keyframe>") + len("</keyframe>")
    qs = " ".join(f"{x:.4f}" for x in q)
    key = (f'<keyframe>\n        <!-- Grundhaltung: Beine = home des Originals, Kopf 0, Antennen/Arme = RUHE aus gesten.py; '
           f'Reihenfolge: {" ".join(namen)} -->\n'
           f'        <key name="home" qpos="0 0 {z0:.4f} 1 0 0 0 {qs}" ctrl="{qs}"/>\n    </keyframe>')
    txt = vorlage[:a] + key + vorlage[b:]
    txt = txt.replace('<include file="open_duck_mini_v2.xml"/>', '<include file="momo.xml"/>')
    licht = ('<body name="floor">\n            <light name="sonne" pos="0.6 -0.4 2.0" dir="-0.3 0.2 -1" directional="true" '
             'diffuse="0.55 0.55 0.55" specular="0.1 0.1 0.1" castshadow="true"/>')
    txt = txt.replace('<body name="floor">', licht, 1)
    open(os.path.join(ordner, "scene_flat_terrain.xml"), "w", encoding="utf-8").write(txt)


def main():
    ziel = bauen()
    m = mujoco.MjModel.from_xml_path(ziel)
    print(f"{ziel}: {m.nbody} Körper, {m.njnt - 1} Gelenke, {m.nu} Aktuatoren, Masse {sum(m.body_mass):.3f} kg")


if __name__ == "__main__":
    main()
