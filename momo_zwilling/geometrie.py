"""Original-URDF lesen, Vorwärtskinematik bei Grundstellung (alle Gelenke 0). Welt = Rahmen trunk_assembly."""
import xml.etree.ElementTree as ET

import numpy as np

from . import pfade


def rpy_R(r, p, y):
    cr, sr, cp, sp, cy, sy = np.cos(r), np.sin(r), np.cos(p), np.sin(p), np.cos(y), np.sin(y)
    Rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    Ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    Rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def T(xyz=(0, 0, 0), rpy=(0, 0, 0)):
    M = np.eye(4)
    M[:3, :3] = rpy_R(*rpy)
    M[:3, 3] = xyz
    return M


def _f(s, n=3):
    return [float(x) for x in s.split()] if s else [0.0] * n


def urdf():
    """links {name: [dict(mesh, T)]}, joints [dict], W {link: 4×4 in m}"""
    root = ET.parse(pfade.URDF_DIR + "/robot.urdf").getroot()
    links = {}
    for l in root.findall("link"):
        vis = []
        for v in l.findall("visual"):
            o = v.find("origin")
            vis.append(dict(mesh=v.find("geometry/mesh").get("filename").split("/")[-1],
                            T=T(_f(o.get("xyz")), _f(o.get("rpy"))) if o is not None else np.eye(4)))
        links[l.get("name")] = vis
    joints = []
    for j in root.findall("joint"):
        o = j.find("origin")
        a = j.find("axis")
        lim = j.find("limit")
        joints.append(dict(name=j.get("name"), type=j.get("type"), parent=j.find("parent").get("link"),
                           child=j.find("child").get("link"), T=T(_f(o.get("xyz")), _f(o.get("rpy"))),
                           axis=_f(a.get("xyz")) if a is not None else [0, 0, 1],
                           lower=float(lim.get("lower")) if lim is not None and lim.get("lower") else None,
                           upper=float(lim.get("upper")) if lim is not None and lim.get("upper") else None))
    W = {"trunk_assembly": np.eye(4)}
    offen = list(joints)
    while offen:
        rest = [j for j in offen if j["parent"] not in W]
        for j in offen:
            if j["parent"] in W:
                W[j["child"]] = W[j["parent"]] @ j["T"]
        if len(rest) == len(offen):
            break
        offen = rest
    return links, joints, W
