"""Prüfungen am gebauten Modell → ausgabe/pruefbericht.md, Rückgabe 0 = alles bestanden.

1. Modell lädt, 26 Gelenke / 26 Aktuatoren, 20 × STS3215 12 V, 6 × STS3032 5 V
2. Masse je Körper und gesamt = momo_massen.yaml, Schwerpunkt (Grundstellung) = YAML
3. Grenzen Hals/Kopf/Antennen/Arme = gesten.py
4. Drehrichtungen wie gesten.py (Kopf, Antennen, Arme)
5. Steht 3 s in der Grundhaltung ohne Umfallen (Positionsregler halten home)
6. Steht weiter, während Arme/Kopf/Antennen die Gesten aus gesten.json fahren (nur Bericht)
"""
import datetime
import json
import math
import sys

import mujoco
import numpy as np
import yaml

from . import koerper as K, pfade

ERWARTET = 26


class Bericht:
    def __init__(self):
        self.zeilen, self.fehler = [], 0

    def ok(self, bed, text, info=""):
        self.zeilen.append(f"| {'✅' if bed else '❌'} | {text} | {info} |")
        if not bed:
            self.fehler += 1
        return bed

    def hinweis(self, text, info=""):
        self.zeilen.append(f"| ⚠️ | {text} | {info} |")


def _laden():
    szene = pfade.aus("modell", "scene_flat_terrain.xml")
    m = mujoco.MjModel.from_xml_path(szene)
    return m, mujoco.MjData(m)


def gelenke(m):
    return [m.joint(i).name for i in range(m.njnt) if m.jnt_type[i] == mujoco.mjtJoint.mjJNT_HINGE]


def setze(m, d, q):
    for n, v in q.items():
        d.qpos[m.jnt_qposadr[m.joint(n).id]] = v


def stand(m, d, sekunden=3.0, bewegung=None):
    """Hält ctrl = home (optional + Bewegung(t) → dict Gelenk: rad). → (min Höhe, max Neigung °, umgefallen)"""
    mujoco.mj_resetDataKeyframe(m, d, 0)
    ctrl0 = d.ctrl.copy()
    z0 = d.qpos[2]
    znmin, neig = z0, 0.0
    n = int(sekunden / m.opt.timestep)
    akt = {m.actuator(i).name: i for i in range(m.nu)}
    for k in range(n):
        if bewegung:
            d.ctrl[:] = ctrl0
            for g, v in bewegung(k * m.opt.timestep).items():
                if g in akt:
                    d.ctrl[akt[g]] = v
        mujoco.mj_step(m, d)
        znmin = min(znmin, d.qpos[2])
        up = np.zeros(3)
        mujoco.mju_rotVecQuat(up, np.array([0, 0, 1.0]), d.qpos[3:7])
        neig = max(neig, math.degrees(math.acos(np.clip(up[2], -1, 1))))
    return z0, znmin, neig, (z0 - znmin > 0.06 or neig > 30)


def gesten_bewegung(namen_modell):
    """Abspielen aller Gesten (nur Oberkörper) hintereinander, Rad im Modell."""
    g = json.load(open(pfade.GESTEN_JSON, encoding="utf-8"))
    rueck = {v: k for k, v in K.GESTEN_NAME.items()}
    oben = {"neck_pitch", "head_pitch", "head_yaw", "head_roll"} | set(rueck)
    spur, t0 = [], 0.0
    for name, ge in g.items():
        for tk, kf in ge["keyframes"]:
            spur.append((t0 + tk, {rueck.get(k, k): math.radians(v) for k, v in kf.items() if k in oben}))
        t0 += ge["dauer"] + 0.3
    def f(t):
        t = t % t0
        for (ta, a), (tb, b) in zip(spur, spur[1:]):
            if ta <= t <= tb:
                w = (t - ta) / max(tb - ta, 1e-6)
                return {k: a.get(k, 0) * (1 - w) + b.get(k, a.get(k, 0)) * w for k in set(a) | set(b)}
        return spur[-1][1]
    return f, t0, list(g)


def richtungen(m, d, B):
    """Drehrichtung je Gelenk gegen die Vorzeichen in gesten.py."""
    def pos(body):
        return d.xpos[m.body(body).id].copy()

    def lauf(q):
        d.qpos[:] = m.qpos0
        d.qpos[2] = 0.5
        setze(m, d, q)
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)

    tests = [
        ("neck_pitch", +0.3, "head_assembly", lambda a, b: b[0] < a[0], "Hals + = nach oben/hinten (Kopf x nimmt ab)"),
        ("head_yaw", +0.3, None, None, "Kopf gieren + = nach links"),
        ("left_antenna", +0.5, "left_antenne", None, "Antenne links + = nach außen"),
        ("right_antenna", +0.5, "right_antenne", None, "Antenne rechts + = nach außen"),
        ("left_shoulder_pitch", -0.5, "left_hand", lambda a, b: b[0] > a[0], "Arm links Gelenk 1 − = nach vorne"),
        ("right_shoulder_pitch", -0.5, "right_hand", lambda a, b: b[0] > a[0], "Arm rechts Gelenk 1 − = nach vorne"),
        ("left_shoulder_roll", +0.5, "left_hand", lambda a, b: b[1] > a[1], "Arm links Gelenk 2 + = seitlich nach außen"),
        ("right_shoulder_roll", +0.5, "right_hand", lambda a, b: b[1] < a[1], "Arm rechts Gelenk 2 + = seitlich nach außen"),
        ("left_elbow", -0.5, "left_hand", lambda a, b: b[0] > a[0], "Ellbogen links − = beugen (Hand nach vorne)"),
        ("right_elbow", -0.5, "right_hand", lambda a, b: b[0] > a[0], "Ellbogen rechts − = beugen (Hand nach vorne)"),
    ]
    for j, dq, body, krit, text in tests:
        if j == "head_yaw":
            lauf({})
            a = d.subtree_com[m.body("head_assembly").id].copy()
            lauf({j: dq})
            b = d.subtree_com[m.body("head_assembly").id].copy()
            B.ok((b - a)[1] > 0, text + " (Kopfschwerpunkt vor der Gierachse wandert nach +y)", f"Δ {np.round((b - a) * 1000, 1).tolist()} mm")
            continue
        if j.endswith("antenna"):
            lauf({})
            gid = [g for g in range(m.ngeom) if m.geom_bodyid[g] == m.body(body).id]
            def spitze():
                # höchster Punkt der Antenne (Kugel)
                pts = []
                for g in gid:
                    if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
                        mid = m.geom_dataid[g]
                        v = m.mesh_vert[m.mesh_vertadr[mid]:m.mesh_vertadr[mid] + m.mesh_vertnum[mid]]
                        pts.append(v @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g])
                p = np.concatenate(pts)
                return p[p[:, 2].argmax()]
            a = spitze()
            lauf({j: dq})
            b = spitze()
            aussen = (b[1] - a[1]) * (1 if j.startswith("left") else -1)
            B.ok(aussen > 0, text, f"Spitze Δy {b[1] - a[1]:+.3f} m")
            continue
        lauf({})
        a = pos(body) if body != "head_assembly" else d.subtree_com[m.body(body).id].copy()
        lauf({j: dq})
        b = pos(body) if body != "head_assembly" else d.subtree_com[m.body(body).id].copy()
        B.ok(bool(krit(a, b)), text, f"Δ {np.round((b - a) * 1000, 1).tolist()} mm")


def main(video=False):
    B = Bericht()
    massen = yaml.safe_load(open(pfade.aus("momo_massen.yaml"), encoding="utf-8"))
    try:
        m, d = _laden()
    except Exception as e:                                    # noqa: BLE001
        B.ok(False, "Modell lädt", str(e))
        return _schreiben(B, massen)
    B.ok(True, "Modell lädt (scene_flat_terrain.xml + momo.xml)", f"MuJoCo {mujoco.__version__}")
    gl = gelenke(m)
    B.ok(len(gl) == ERWARTET, f"{ERWARTET} angetriebene Gelenke", f"{len(gl)}: {', '.join(gl)}")
    B.ok(m.nu == ERWARTET, f"{ERWARTET} Aktuatoren", str(m.nu))
    klassen = {}
    for n in gl:
        kl = "sts3215_12v" if m.dof_armature[m.jnt_dofadr[m.joint(n).id]] > 0.01 else "sts3032_5v"
        klassen.setdefault(kl, []).append(n)
    B.ok(len(klassen.get("sts3215_12v", [])) == 20 and len(klassen.get("sts3032_5v", [])) == 6, "20 × STS3215 12 V, 6 × STS3032 5 V",
         "STS3032: " + ", ".join(klassen.get("sts3032_5v", [])))
    # Massen
    fehler = []
    for kn, v in massen["koerper"].items():
        bm = m.body_mass[m.body(kn).id]
        if abs(bm - v["masse_kg"]) > 1e-5 * max(1, v["masse_kg"]):
            fehler.append(f"{kn}: {bm:.5f} ≠ {v['masse_kg']:.5f}")
    ges = float(sum(m.body_mass))
    B.ok(not fehler, "Masse je Körper = momo_massen.yaml", "; ".join(fehler) or f"{len(massen['koerper'])} Körper")
    B.ok(abs(ges - massen["gesamt"]["masse_kg"]) < 1e-3, "Gesamtmasse = YAML", f"{ges * 1000:.1f} g")
    d.qpos[:] = m.qpos0
    mujoco.mj_kinematics(m, d)
    mujoco.mj_comPos(m, d)
    it = m.body("trunk_assembly").id
    cg = d.subtree_com[m.body("trunk_assembly").id] - d.xpos[it]
    soll = np.array(massen["gesamt"]["schwerpunkt_grundstellung_m"])
    B.ok(np.abs(cg - soll).max() < 1e-3, "Schwerpunkt (alle Gelenke 0) = YAML", f"{np.round(cg * 1000, 1).tolist()} mm, YAML {np.round(soll * 1000, 1).tolist()} mm")
    # Grenzen
    GR, RUHE, _ = K.gesten_grenzen()
    abw = []
    for n in gl:
        g = K.GESTEN_NAME.get(n, n)
        if g in GR and not any(s in n for s in ("hip", "knee", "ankle")):
            lo, hi = np.degrees(m.jnt_range[m.joint(n).id])
            if abs(lo - GR[g][0]) > 0.01 or abs(hi - GR[g][1]) > 0.01:
                abw.append(f"{n}: {lo:.1f}…{hi:.1f} statt {GR[g]}")
    B.ok(not abw, "Grenzen Hals/Kopf/Antennen/Arme = gesten.py", "; ".join(abw) or "16 Gelenke")
    richtungen(m, d, B)
    # Stand
    mujoco.mj_resetDataKeyframe(m, d, 0)
    mujoco.mj_forward(m, d)
    cg_home = d.subtree_com[1]
    fl = [d.site_xpos[m.site(s).id] for s in ("left_foot", "right_foot")]
    mitte = (fl[0] + fl[1]) / 2
    B.hinweis("Schwerpunkt Grundhaltung über Fußmitte", f"x {1000 * (cg_home[0] - mitte[0]):+.1f} mm, y {1000 * (cg_home[1] - mitte[1]):+.1f} mm, "
              f"Höhe {1000 * cg_home[2]:.0f} mm")
    z0, zmin, neig, um = stand(m, d, 3.0)
    B.ok(not um, "Steht 3 s in der Grundhaltung ohne Umfallen", f"Rumpf {1000 * z0:.0f} → min {1000 * zmin:.0f} mm, Neigung max {neig:.1f}°")
    f, dauer, namen = gesten_bewegung(gl)
    z0, zmin, neig, um = stand(m, d, min(dauer, 60.0), f)
    if um:
        B.hinweis("Gesten ohne Laufpolicy: Momo kippt", f"{len(namen)} Gesten, Neigung max {neig:.1f}° – Ausgleich lernt erst die Policy")
    else:
        B.ok(True, "Steht beim Abspielen der Gesten (Beine nur gehalten)", f"{len(namen)} Gesten, {min(dauer, 60):.0f} s, Neigung max {neig:.1f}°")
    return _schreiben(B, massen)


def _schreiben(B, massen):
    txt = ["# Prüfbericht digitaler Zwilling Momo", "",
           f"Stand {datetime.datetime.now():%d.%m.%Y %H:%M} · Massen vom {massen.get('stand')} · Kopf {massen.get('kopf')} · erzeugt von `momo_zwilling.sh pruefen`", "",
           "| | Prüfung | Ergebnis |", "|---|---|---|"] + B.zeilen + ["", f"**{'Bestanden' if B.fehler == 0 else f'{B.fehler} Prüfung(en) nicht bestanden'}**", ""]
    open(pfade.aus("pruefbericht.md"), "w", encoding="utf-8").write("\n".join(txt))
    print("\n".join(txt))
    return 0 if B.fehler == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
