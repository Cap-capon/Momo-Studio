"""Körper und Gelenke von Momo im Modell: Original-Körper aus dem Open-Duck-MJCF, dazu Antennen und Arme.

Alle Lagen bei Grundstellung (alle Gelenke 0) als 4×4 in Metern im Rahmen trunk_assembly (= Welt der CAD-Teile / 1000).
Neue Körper sind weltparallel ausgerichtet; Gelenkachse in Weltrichtung.
Vorzeichen wie gesten.py: Antennen + = nach außen; Arme rechts gespiegelt (gleicher Winkel = gespiegelte Bewegung).
"""
import json
import os

import mujoco
import numpy as np

from . import pfade, teile

ARM = [("shoulder_pitch", "schulter", "A", "sts3215_12v"), ("shoulder_roll", "oberarm", "B", "sts3215_12v"),
       ("elbow", "unterarm", "C (Ellbogen)", "sts3215_12v"), ("wrist_roll", "hand", "D", "sts3032_5v"),
       ("gripper", "finger", "E (Greifer)", "sts3032_5v")]
GESTEN_NAME = {"left_antenna": "antenne_l", "right_antenna": "antenne_r"}
for _s, _k in (("left", "l"), ("right", "r")):
    for _i, (_j, *_r) in enumerate(ARM):
        GESTEN_NAME[f"{_s}_{_j}"] = f"arm_{_k}_{_i + 1}"


def gesten_grenzen():
    """GRENZEN und RUHE aus gesten.py lesen (ohne die Datei auszuführen)."""
    src = open(pfade.GESTEN_PY, encoding="utf-8").read()
    ns = {}
    a = src.index("STAND = {")
    b = src.index("FPS = ")
    exec(src[a:b], ns)                                   # STAND, RUHE (reine Literale)
    a = src.index("GRENZEN = {")
    b = src.index("\n\n\n", a)
    exec(src[a:b], ns)                                   # GRENZEN + Schleife für die Arme
    return ns["GRENZEN"], ns["RUHE"], ns["STAND"]


def _mat(xpos, xmat):
    T = np.eye(4)
    T[:3, :3] = np.asarray(xmat).reshape(3, 3)
    T[:3, 3] = xpos
    return T


def original():
    """{body: 4×4 Welt} des Original-MJCF relativ zu trunk_assembly."""
    m = mujoco.MjModel.from_xml_path(pfade.MJCF_ORIGINAL)
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    it = m.body("trunk_assembly").id
    Tt = np.linalg.inv(_mat(d.xpos[it], d.xmat[it]))
    return {m.body(b).name: Tt @ _mat(d.xpos[b], d.xmat[b]) for b in range(m.nbody) if m.body(b).name not in ("world", "base")}


def neue_koerper():
    """Antennen und Arme: [dict(name, eltern, gelenk, p_welt_m, achse_welt, aktuator, gesten)]"""
    kt = teile.lade_yaml("kaufteile.yaml")
    off = np.array(kt["kopf_versatz_mm"])
    out = []
    for s, sy in (("left", 1), ("right", -1)):
        out.append(dict(name=f"{s}_antenne", eltern="head_assembly", gelenk=f"{s}_antenna", servo="STS3032 (Antenne)",
                        p=(off + [-38.0, sy * 40.0, 227.5]) / 1000, achse=np.array([-sy, 0.0, 0.0]), aktuator="sts3032_5v"))
    G = json.load(open(os.path.join(pfade.EIGENE, "arme_v7", "gelenke_v7.json"), encoding="utf-8"))
    U = np.array(G["ursprung_welt_links"], float)
    J = G["gelenke_armkoordinaten"]
    for s, sy in (("left", 1), ("right", -1)):
        eltern = "trunk_assembly"
        for i, (gn, kn, servo, akt) in enumerate(ARM):
            g = J[str(i + 1)]
            p = np.array(g["p"], float) + U
            a = np.array(g["a"], float)
            if sy < 0:
                p = p * [1, -1, 1]
                a = -(a * [1, -1, 1])                    # Spiegelung: Achse −M·a, damit der Winkel wie links zählt
            out.append(dict(name=f"{s}_{kn}", eltern=eltern, gelenk=f"{s}_{gn}", servo=servo, p=p / 1000, achse=a / np.linalg.norm(a), aktuator=akt))
            eltern = f"{s}_{kn}"
    return out


def welt():
    """{body: 4×4 Welt} für alle Körper von Momo."""
    W = original()
    for k in neue_koerper():
        T = np.eye(4)
        T[:3, 3] = k["p"]
        W[k["name"]] = T
    return W
