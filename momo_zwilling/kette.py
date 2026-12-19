"""Trainingskette: Momo lernt in Stufen (daten/training_stufen.yaml). Jede Stufe setzt auf dem Zwischenstand der vorigen
auf und wird danach geprüft; fällt eine Stufe durch, hält die Kette an.

  ./momo_zwilling.sh kette            alle offenen Stufen der Reihe nach (auf dem Trainingsrechner)
  ./momo_zwilling.sh kette 4 6        nur Stufe 4 bis 6
  ./momo_zwilling.sh kette pruefen 4  Stufe 4 noch einmal prüfen (ohne Training)
  ./momo_zwilling.sh kette pruefen_mit 30 [6 6.3 …]   Policy von Stufe 30 auf den Prüfungen alter Stufen (Prüffälle)

Stand: ausgabe/kette/stand.json (liest das Studio), je Stufe ein Ordner ausgabe/kette/stufe<N>/ mit Checkpoints und ONNX.
Stufe 1 ist das erste Training auf ebenem Boden (neuester Lauf unter ausgabe/training*/).
"""
import glob
import json
import math
import os
import re
import subprocess
import sys
import time


from . import kopf_verlauf as KV
from . import pfade

ORDNER = os.path.join(pfade.AUSGABE, "kette")
STAND = os.path.join(ORDNER, "stand.json")
# MOMO_STUFEN (relativ zu 09_code/zwilling oder im Container absolut): anderer Plan, z. B. daten/eigene_stufen.yaml (Baukasten)
PLAN = os.environ.get("MOMO_STUFEN") or pfade.daten("training_stufen.yaml")
FAELLE = (("stehen", (0, 0, 0)), ("vor", (0.15, 0, 0)), ("zurück", (-0.15, 0, 0)), ("seitwärts", (0, 0.2, 0)), ("drehen", (0, 0, 1.0)))
KOPF_BEFEHL = (0.0, -0.2, 0.35, 0.15)                       # Hals, Nicken, Gieren, Rollen (rad) für die Kopf-Prüfung
SEK = 10.0


def plan():
    """Stufen mit fertiger Umgebung (Blöcke kopf: und arme: in rad übersetzt, playground_momo/momo/lernplan.py)."""
    from playground.momo import lernplan
    return lernplan.stufen(PLAN)


def stand():
    try:
        return json.load(open(STAND, encoding="utf-8"))
    except (OSError, ValueError):
        return {"stufen": {}}


def _merken(nr, **werte):
    os.makedirs(ORDNER, exist_ok=True)
    s = stand()
    s["stufen"].setdefault(str(nr), {}).update(werte)
    s["zeit"] = time.strftime("%Y-%m-%d %H:%M:%S%z")
    with open(STAND + ".tmp", "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(STAND + ".tmp", STAND)


def _neuester(ordner, endung=""):
    """Zwischenstand mit der höchsten Schrittzahl in einem Lauf-Ordner: <datum>_<schritte>[.onnx]"""
    best = None
    for p in glob.glob(os.path.join(ordner, "*" + endung)):
        m = re.search(r"_(\d+)" + re.escape(endung) + "$", p)
        if m and (endung or os.path.isdir(p)) and (best is None or int(m.group(1)) > best[0]):
            best = (int(m.group(1)), p)
    return best[1] if best else None


def _stufe1():
    laeufe = [d for d in glob.glob(os.path.join(pfade.AUSGABE, "training*", "*")) if os.path.isdir(d) and "_probe" not in d and _neuester(d)]
    return max(laeufe, key=os.path.getmtime) if laeufe else None


def vorgaenger(nr, st=None):
    """Lauf-Ordner, auf dem Stufe nr aufsetzt: basis aus der yaml (relativ zu ausgabe/, MOMO_KETTE_BASIS geht vor), sonst
    die letzte bestandene Stufe davor. Nur Stufe 2 nimmt ohne beides den jüngsten Lauf unter ausgabe/training*/ (Stufe 1)."""
    basis = os.environ.get("MOMO_KETTE_BASIS") or (st or {}).get("basis")
    if basis:
        return basis if os.path.isabs(basis) else os.path.join(pfade.AUSGABE, basis)
    s = stand()["stufen"]
    for n in sorted((k for k in s if 2 <= _zahl(k) < nr), key=_zahl, reverse=True):
        if s[n].get("zustand") == "bestanden":
            return s[n]["ordner"]
    return _stufe1() if nr == 2 else None


def _zahl(text):
    """Stufennummer aus Befehl oder stand.json: 3 → 3, 3.5 → 3.5 (Zwischenstufe 3b)."""
    x = float(text)
    return int(x) if x == int(x) else x


def _kopf_posen(st):
    """Kopf direkt (yaml umgebung.kopf_direkt): Ecken des erlaubten Kopfbereichs, nacheinander angefahren."""
    u = st["umgebung"]
    h, n, w, r = (u[f"kopf_{k}"] for k in ("hals", "nicken", "gieren", "rollen"))
    posen = [(h[1], n[0], 0, 0), (h[0], n[1], 0, 0), (0, 0, w[0], 0), (0, 0, w[1], 0), (0, 0, 0, r[0]), (0, 0, 0, r[1]),
             (h[1], n[0], w[1], r[1]), (h[0], n[1], w[0], r[0])]
    return posen, u["kopf_tempo"], u["kopf_laufen_faktor"]


def _kopf_diagonalen(st):
    """Kopf direkt: die vier Raumdiagonalen (Nicken, Gieren, Rollen je am Rand) und ihr Gegenüber, für schnelle Wechsel."""
    u = st["umgebung"]
    n, w, r = (u[f"kopf_{k}"] for k in ("nicken", "gieren", "rollen"))
    aus = []
    for sw, sr in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        a = (0.0, n[1], w[1] if sw > 0 else w[0], r[1] if sr > 0 else r[0])
        b = (0.0, n[0], w[0] if sw > 0 else w[1], r[0] if sr > 0 else r[1])
        aus += [a, b]
    return aus


def pruefen(st, onnx):
    """Policy auf dem Boden der Stufe prüfen (CPU-MuJoCo, wie im Studio). → dict(bestanden, stuerze, weg_m, kopf_grad, faelle)
    Ohne kopf_direkt: kopf_grad = wie weit die Policy den Kopf vom Befehl lässt. Mit kopf_direkt: jeder Fall ein zweites
    Mal, während der Kopf direkt durch die Ecken seines Bereichs fährt; kopf_grad = mittlere Abweichung der Kopfservos.
    pruefung.kopf_wechsel (yaml): zusätzlich schnelle Wechsel zwischen gegenüberliegenden Kopf-Ecken beim Laufen, je
    Startrichtung und Boden (reibung × weich); dabei optional arme_wechsel (Arme springen zwischen Ecken ihres Bereichs)
    und schubser (Stoß alle alle_s Sekunden, reihum aus vier Richtungen). Diese Fälle zählen bei den Stürzen, nicht beim Weg.
    Policy mit Armen (Stufe 7): in allen Fällen ohne Armwechsel stellt die Policy die Arme selbst (Nutzer steuert nicht),
    mit Armwechsel steuert der „Nutzer“. pruefung.armhilfe: dieselben Stoß-Fälle einmal mit und einmal ohne Armhilfe (Arme
    vom Nutzer in Grundstellung gehalten); bestanden nur, wenn mit Armhilfe höchstens so viele Stürze wie ohne.
    pruefung.arme_ruhe_grad: bei ruhigem Laufen (Grundfälle ohne Kopf, ohne Stöße) dürfen die Policy-Arme im Mittel höchstens
    so viele Grad von der Grundstellung abweichen (Greifer ausgenommen): Arme nur, wenn die Balance es braucht.
    Erweiterter Lernplan: pruefung.richtungen (Startrichtungen statt der Vorgabe), pruefung.folgen {vx, vy, wz} (höchste
    Abweichung des gemessenen Tempos vom Befehl in den Grundfällen, m/s bzw. rad/s), pruefung.befehlswechsel (Folge von
    [vx, vy, wz, Sekunden], einmal je Startrichtung, zählt bei den Stürzen), pruefung.aufstehen {lagen, zeit_s, fehl_max}
    (Start im Liegen, aufrecht nach zeit_s?), pruefung.balken_anteil (Anteil der Zeit über einem Balken in den Fällen vor/zurück),
    pruefung.tempostufen {befehle: [[vx, vy, wz], …], rel: 0.15, abs: 0.015} (gemessenes Tempo je Befehl höchstens rel des
    Befehls daneben, mindestens abs Spielraum; zählt Stürze mit)."""
    import mujoco
    import numpy as np
    from .studio.sim import Laeufer
    szene = pfade.aus("modell", f"scene_gelaende_stufe{st['nr']}.xml" if st.get("gelaende") else "scene_flat_terrain.xml")
    m = mujoco.MjModel.from_xml_path(szene)
    d = mujoco.MjData(m)
    if (st.get("pruefung") or {}).get("servo_kraft"):           # Robustheit: alle Servos schwächer (schwacher Akku)
        k = float(st["pruefung"]["servo_kraft"])
        m.actuator_gainprm[:, 0] *= k
        m.actuator_biasprm[:, 1] *= k
    lauf = Laeufer(m, d, onnx)
    kopf_jetson = bool((st.get("umgebung") or {}).get("kopf_jetson"))
    lauf.kopf_jetson = kopf_jetson
    start = np.array((st.get("pruefung") or {}).get("start", [0.0, 0.0, 0.0]), float)
    if start.any():
        # pruefung.start [x, y, z]: alle Fälle dort beginnen statt im Ursprung (Steg 6.9: der Ursprung liegt genau auf einer
        # Stegstufe); z = Höhe des Abschnitts
        _zurueck = lauf.zuruecksetzen

        def _zuruecksetzen_am_start(*a, **kw):
            r = _zurueck(*a, **kw)
            d.qpos[0:3] += start
            mujoco.mj_forward(m, d)
            lauf.obs = lauf._beobachtung()
            return r
        lauf.zuruecksetzen = _zuruecksetzen_am_start
    boden = [g for g in range(m.ngeom) if m.geom_bodyid[g] == 0 or m.body(m.geom_bodyid[g]).name == "floor"]
    reibung_vorher = m.geom_friction[boden, 0].copy()
    weich_vorher = m.geom_solref[boden, 0].copy()
    gitter_geoms = [g for g in range(m.ngeom) if "_gitter" in (m.geom(g).name or "")]
    gitter_min = float(((st.get("zufall") or {}).get("gitter_reibung") or [0])[0]) if gitter_geoms else 0.0
    kopf_direkt = bool((st.get("umgebung") or {}).get("kopf_direkt"))
    posen, tempo, faktor = _kopf_posen(st) if kopf_direkt else (None, 0.0, 1.0)
    soll = st.get("pruefung") or {}
    faelle, stuerze, weg, abweichung, arm_abw = [], 0, None, [], []
    richtungen = (45, 135, 225, 315) if st.get("gelaende") else (0,)      # auf Gelände in jedes Viertel einmal
    richtungen = tuple((st.get("pruefung") or {}).get("richtungen", richtungen))
    balken_geoms = [g for g in range(m.ngeom) if (m.geom(g).name or "").startswith("kante_balken_")]
    balken_anteile = []
    n_schritte = int(SEK / lauf.ctrl_dt)

    def fall(name, kommando, grad, kopf_folge=None, reibung=None, weich=None, arm_folge=None, stoss=None, boden_name=None, armhilfe=True):
        m.geom_friction[boden, 0] = reibung if reibung is not None else reibung_vorher
        if gitter_min and reibung is not None:         # Geländegitter: Rampen/Treppen nie glatter als im Training (schaffbar)
            m.geom_friction[gitter_geoms, 0] = np.maximum(m.geom_friction[gitter_geoms, 0], gitter_min)
        m.geom_solref[boden, 0] = weich if weich is not None else weich_vorher
        lauf.zuruecksetzen()
        lauf.kopf_aus = bool(getattr(kopf_folge, "meldung_aus", False))
        w = math.radians(grad)
        d.qpos[3:7] = [math.cos(w / 2), 0, 0, math.sin(w / 2)]
        if balken_geoms:                                        # Start auf dem Balken: Füße auf, nicht im Balken
            d.qpos[2] += 2 * max(m.geom_size[g][2] for g in balken_geoms)
        mujoco.mj_forward(m, d)
        lauf.obs = lauf._beobachtung()
        konst = not callable(kommando)
        kopf_ist, anteil = np.zeros(4), (faktor if (not konst or any(kommando)) else 1.0)
        gefallen, ist, auf_balken = 0, [], 0
        for t in range(n_schritte):
            kmd = np.array(kommando(t * lauf.ctrl_dt) if not konst else kommando, float)
            if kopf_folge is not None and getattr(kopf_folge, "selbst", False):
                kopf_ist = np.array(kopf_folge(t), float)          # Verlauf mit eigenem Profil (Hals am Jetson)
            elif kopf_folge is not None:
                ziel = np.array(kopf_folge(t), float) * anteil
                kopf_ist += np.clip(ziel - kopf_ist, -tempo * lauf.ctrl_dt, tempo * lauf.ctrl_dt)
            kopf = kopf_ist.copy() if kopf_direkt else None      # Kopf-direkt-Policy: Kopf nie der Policy überlassen
            if stoss and t > 0 and t % stoss[0] == 0:
                w_s = math.radians(90 * (t // stoss[0]))
                d.qvel[0:2] += stoss[1] * np.array([math.cos(w_s), math.sin(w_s)])
            gesten = np.array(arm_folge(t), float) if arm_folge else lauf.ges_ruhe.copy()
            nutzer = arm_folge is not None or not armhilfe            # Nutzer steuert die Arme → Policy-Arme zählen nicht
            if lauf.schritt(kmd, gesten, kopf=kopf, kopf_direkt=True, arm_nutzer=(nutzer, nutzer)):
                gefallen = 1
                break
            if kopf_folge is not None:
                abweichung.append(np.degrees(np.abs(d.qpos[lauf.qadr][5:9] - lauf.default_act[5:9] - kopf)).max())
            if t * lauf.ctrl_dt > 2.0:                          # gemessenes Tempo im Rumpf-System (nach dem Anlaufen)
                w_r = 2 * math.atan2(d.qpos[6], d.qpos[3])
                v = d.qvel[0:2]
                ist.append((math.cos(w_r) * v[0] + math.sin(w_r) * v[1], -math.sin(w_r) * v[0] + math.cos(w_r) * v[1], d.qvel[5]))
            if balken_geoms:
                auf_balken += any(abs(d.qpos[0] - m.geom_pos[g][0]) <= m.geom_size[g][0] + 0.02 and abs(d.qpos[1] - m.geom_pos[g][1]) <= m.geom_size[g][1] + 0.02
                                  for g in balken_geoms)
            if lauf.arme and kopf_folge is None and stoss is None and arm_folge is None and armhilfe:
                arm_abw.append(np.degrees(np.abs(d.qpos[lauf.arm_qadr] - lauf.arm_ruhe)[[0, 1, 2, 3, 5, 6, 7, 8]]).mean())
        m.geom_friction[boden, 0] = reibung_vorher
        m.geom_solref[boden, 0] = weich_vorher
        strecke = float(np.hypot(d.qpos[0] - start[0], d.qpos[1] - start[1]))
        e = dict(fall=name, richtung=grad, gefallen=bool(gefallen), strecke_m=round(strecke, 2))
        if reibung is not None:
            e["reibung"] = reibung
        if weich is not None:
            e["weich"] = weich
        if boden_name:
            e["boden"] = boden_name
        if lauf.arme:
            e["armhilfe"] = bool(armhilfe and arm_folge is None)
        if ist and konst and not gefallen:
            e["ist"] = [round(float(x), 3) for x in np.mean(ist, 0)]
        if balken_geoms and konst and kommando[0] != 0 and not gefallen:
            e["auf_balken"] = round(auf_balken / max(1, t + 1), 2)
            if kopf_folge is None and stoss is None:
                balken_anteile.append(e["auf_balken"])
        faelle.append(e)
        return gefallen, strecke

    for mit_kopf in ((False, True) if kopf_direkt else (False,)):
        for name, kommando in FAELLE:
            for grad in (richtungen if name != "stehen" else (0,)):
                folge = (lambda t: posen[t * len(posen) // n_schritte]) if mit_kopf else None
                if mit_kopf and kopf_jetson:                    # Momos ganzer Bereich, Tempo und Rampe wie am Jetson
                    folge = KV.Ziele(lambda t, e=KV.ecken(): e[t * len(e) // n_schritte], lauf.ctrl_dt)
                gefallen, strecke = fall(name + (" mit Kopf" if mit_kopf else ""), kommando, grad, folge)
                stuerze += gefallen
                if name == "vor" and not gefallen:
                    weg = strecke if weg is None else min(weg, strecke)
    wechsel = soll.get("kopf_wechsel") if kopf_direkt else None
    if wechsel:
        diag = _kopf_diagonalen(st)
        takt = int(float(wechsel.get("wechsel_s", 1.25)) / lauf.ctrl_dt)
        arm_folge, stoss, zusatz = None, None, ""
        aw = soll.get("arme_wechsel")
        if aw and (st.get("umgebung") or {}).get("arme_direkt"):
            u = st["umgebung"]
            lo, hi = np.array(u["arme_unten"]), np.array(u["arme_oben"])
            ant = lauf.ges_ruhe[:2]
            arm_posen = [np.concatenate([ant, a, b]) for a, b in ((hi, lo), (lo, hi), (hi, hi), (lo, lo))]
            arm_takt = int(float(aw.get("wechsel_s", 1.0)) / lauf.ctrl_dt)
            arm_folge, zusatz = (lambda t: arm_posen[(t // arm_takt) % len(arm_posen)]), zusatz + " Arme"
        sb = soll.get("schubser")
        if sb:
            stoss, zusatz = (int(float(sb.get("alle_s", 2.5)) / lauf.ctrl_dt), float(sb.get("staerke_m_s", 1.0))), zusatz + " Schubser"
        if soll.get("boeden"):                         # benannte Böden: {name: {reibung, weich}}
            boeden = [(n, b.get("reibung"), b.get("weich")) for n, b in soll["boeden"].items()]
        else:
            boeden = [(None, r, w) for r in wechsel.get("reibung", [None]) for w in wechsel.get("weich", [None])]
        for boden_name, reibung, weich in boeden:
            for grad in wechsel.get("richtungen", [0]):
                for name, kommando in FAELLE:
                    if name == "stehen" and grad != wechsel.get("richtungen", [0])[0]:
                        continue
                    folge = lambda t: diag[(t // takt) % len(diag)]
                    if kopf_jetson:                             # Ränder des Bereichs, so schnell wie der Jetson darf
                        folge = KV.Ziele(lambda t, e=KV.ecken(): e[(t // takt) % len(e)], lauf.ctrl_dt)
                    gefallen, _ = fall(name + " Kopfwechsel" + zusatz, kommando, grad, folge,
                                       reibung, weich, arm_folge, stoss, boden_name)
                    stuerze += gefallen
    kopf_jetson_erg = None
    if soll.get("kopf_jetson_faelle") and kopf_jetson:
        # Abnahme Hals am Jetson: gerade, Kurve und Stand mit jedem Kopfverlauf; Weg mit stillem Kopf als
        # Vergleich; Zufall auf den Kopf-Ausgaben darf nichts ändern. Eigene Sturzgrenze, zählt nicht bei stuerze.
        kj = soll["kopf_jetson_faelle"]
        kmds = {"gerade": (0.15, 0.0, 0.0), "Kurve": (0.1, 0.0, 0.5), "Stand": (0.0, 0.0, 0.0)}
        basis, liste = {}, []
        for kname, kmd in kmds.items():
            _, basis[kname] = fall(f"Kopf still {kname}", kmd, 0)
        for i, fname in enumerate(kj.get("faelle", list(KV.FAELLE)) + ["rand 50 %"]):
            for kname, kmd in kmds.items():
                v = KV.Verlauf(fname.split()[0], d, lauf.ctrl_dt, kommando=lambda t, k=kmd: k, seed=i, halb=0.5 if "50" in fname else 1.0)
                g, s = fall(f"Kopf {fname} {kname}", kmd, 0, v)
                liste.append(dict(fall=fname, kommando=kname, gefallen=bool(g), strecke_m=round(s, 2), still_m=round(basis[kname], 2)))
        qpos = []
        for r in (0.0, 1.0):
            lauf.kopf_rauschen = r
            fall("Kopf ziel gerade, Zufall auf Kopf-Ausgaben" if r else "Kopf ziel gerade, Gegenprobe", kmds["gerade"], 0,
                 KV.Verlauf("ziel", d, lauf.ctrl_dt, seed=99))
            qpos.append(d.qpos.copy())
        lauf.kopf_rauschen = 0.0
        anteil = float(kj.get("weg_anteil", 0.8))
        weg_gut = all(x["gefallen"] or x["kommando"] == "Stand" or x["strecke_m"] >= anteil * x["still_m"] for x in liste)
        kopf_jetson_erg = dict(stuerze=sum(x["gefallen"] for x in liste), erlaubt=int(kj.get("stuerze_max", 0)), weg_gut=bool(weg_gut),
                               zufall_ohne_wirkung=bool(np.allclose(qpos[0], qpos[1], atol=1e-9)), liste=liste)
    folgen_fehler = None
    if soll.get("folgen"):
        grund = [f for f in faelle if "ist" in f and f["fall"] in dict(FAELLE)]
        fehl = [[abs(f["ist"][i] - dict(FAELLE)[f["fall"]][i]) for i in range(3)] for f in grund]
        folgen_fehler = [round(float(max(x[i] for x in fehl)), 3) for i in range(3)] if fehl else None
    bw = soll.get("befehlswechsel")
    if bw:
        folge = [(float(a), float(b), float(c), float(dauer)) for a, b, c, dauer in bw]
        gesamt = sum(x[3] for x in folge)

        def kmd_folge(zeit):
            zeit = zeit % gesamt
            for a, b, c, dauer in folge:
                if zeit < dauer:
                    return (a, b, c)
                zeit -= dauer
            return (0.0, 0.0, 0.0)
        for grad in richtungen:
            g, _ = fall("Befehlswechsel", kmd_folge, grad)
            stuerze += g
    tempo = None
    if soll.get("tempostufen"):
        ts = soll["tempostufen"]
        rel, ab = float(ts.get("rel", 0.15)), float(ts.get("abs", 0.015))
        tempo = []
        for b in ts["befehle"]:
            b = tuple(float(x) for x in b)
            g, _ = fall("Tempo " + " ".join(f"{x:g}" for x in b), b, 0)
            stuerze += g
            ist = faelle[-1].get("ist")
            # Hauptachsen (befohlen) höchstens rel daneben; Nebenachsen: Drift bis neben_ms (vx, vy), Drehen bis neben_rads
            neben = (float(ts.get("neben_ms", 0.04)), float(ts.get("neben_ms", 0.04)), float(ts.get("neben_rads", 0.08)))
            gut = bool(not g and ist is not None and all(abs(ist[i] - b[i]) <= (max(ab, rel * abs(b[i])) if b[i] else neben[i]) for i in range(3)))
            tempo.append(dict(befehl=list(b), ist=ist, gut=gut))
    gangbild = None
    if soll.get("gangbild"):
        # Gangbild: geradeaus bei den Tempi, nach 3 s Anlauf: Rumpf-Rollen (Amplitude), Fußhub, Knie-Spanne
        gb = soll["gangbild"]
        fs = [m.site(n).id for n in ("left_foot", "right_foot")]
        knie = [m.jnt_qposadr[m.joint(n).id] for n in ("left_knee", "right_knee")]
        gangbild = []
        for v in gb.get("tempi", [0.1, 0.2]):
            lauf.zuruecksetzen()
            fz0 = float(np.mean(d.site_xpos[fs, 2]))
            roll, fz, kont, kn, gef = [], [], [], [], False
            for t in range(int(SEK / lauf.ctrl_dt)):
                if lauf.schritt(np.array([float(v), 0, 0]), lauf.ges_ruhe.copy(), kopf=np.zeros(4) if kopf_direkt else None, kopf_direkt=True):
                    gef = True
                    break
                if t * lauf.ctrl_dt < 3:
                    continue
                w, x, y, z = d.qpos[3:7]
                roll.append(math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))))
                fz.append(d.site_xpos[fs, 2].copy()); kont.append(lauf._kontakt()); kn.append(d.qpos[knie].copy())
            e = dict(tempo=v, gefallen=gef)
            if roll and not gef:
                fz, kont, kn = np.array(fz), np.array(kont) > 0.5, np.degrees(np.array(kn))
                hub = []
                for s_ in (0, 1):
                    auf = [t for t in range(1, len(kont)) if kont[t, s_] and not kont[t - 1, s_]]
                    hub += [float(fz[a:b, s_].max() - fz0) for a, b in zip(auf[:-1], auf[1:])]
                e.update(roll_grad=round(float((np.percentile(roll, 95) - np.percentile(roll, 5)) / 2), 2),
                         fusshub_cm=round(float(np.mean(hub)) * 100, 2) if hub else 0.0,
                         knie_spanne_grad=round(float(min(np.ptp(kn[:, 0]), np.ptp(kn[:, 1]))), 1))
                e["gut"] = bool(e["roll_grad"] <= float(gb.get("roll_max_grad", 3)) and e["fusshub_cm"] >= float(gb.get("fusshub_min_cm", 3))
                                and e["knie_spanne_grad"] >= float(gb.get("knie_spanne_min_grad", 35)))
            else:
                e["gut"] = False
            gangbild.append(e)
            faelle.append(dict(fall=f"Gangbild {v:g} m/s", richtung=0, gefallen=gef, strecke_m=round(float(np.hypot(d.qpos[0] - start[0], d.qpos[1] - start[1])), 2)))
            stuerze += gef
    sanft = soll.get("sanft")                                   # harte Grenzen
    sanft_erg = [] if sanft else None
    robot = [b for b in range(1, m.nbody) if m.body(b).name not in ("floor", "ball") and not m.body(b).name.startswith(("ball_", "ding_"))]   # ding_*: Spielzeugauto
    gewicht = float(sum(m.body_mass[robot])) * 9.81
    masse_vorher = (m.body_mass.copy(), m.body_inertia.copy())

    def schwer(an):
        """Sanft-Prüfung mit dem schwersten Momo: Oberschenkel je
        sanft.oberschenkel_kg dazu (Beinschalen), dann alle Körper anteilig auf masse_kg; Grenze = kraft_faktor × dieses Gewicht."""
        nonlocal gewicht
        m.body_mass[:], m.body_inertia[:] = masse_vorher[0], masse_vorher[1]
        if an and sanft and sanft.get("masse_kg"):
            for n in ("left_roll_to_pitch_assembly", "right_roll_to_pitch_assembly"):
                b = m.body(n).id
                f = (m.body_mass[b] + float(sanft.get("oberschenkel_kg", 0.0))) / m.body_mass[b]
                m.body_mass[b] *= f; m.body_inertia[b] *= f
            k = float(sanft["masse_kg"]) / float(sum(m.body_mass[robot]))
            m.body_mass[robot] *= k; m.body_inertia[robot] *= k
            mujoco.mj_setConst(m, d)
        gewicht = float(sum(m.body_mass[robot])) * 9.81
    kraft6 = np.zeros(6)

    def kontaktkraft():
        """Summe der Normalkräfte aller Kontakte zwischen Momo und Boden/Gegenständen (N)."""
        f = 0.0
        for i in range(d.ncon):
            c = d.contact[i]
            if (m.geom_bodyid[c.geom1] in robot) != (m.geom_bodyid[c.geom2] in robot):
                mujoco.mj_contactForce(m, d, i, kraft6)
                f += abs(kraft6[0])
        return f

    def spitze(kraefte):
        """Höchste Kontaktkraft, gemittelt über 0,1 s (5 Regeltakte): einzelne Rechenspitzen eines Takts zählen nicht."""
        k = np.asarray(kraefte, float)
        return float(np.convolve(k, np.ones(5) / 5, "valid").max()) if len(k) >= 5 else float(k.max(initial=0.0))

    def sanft_werten(name, sinken, kraefte):
        kraft = spitze(kraefte)
        if sanft_erg is None:
            return True
        gut = sinken <= float(sanft.get("sinken_max", 0.15)) and kraft <= float(sanft.get("kraft_faktor", 1.5)) * gewicht
        sanft_erg.append(dict(fall=name, masse_kg=round(gewicht / 9.81, 3), sinken_max=round(sinken, 3), kraft_max_n=round(kraft, 1), grenze_n=round(float(sanft.get("kraft_faktor", 1.5)) * gewicht, 1), gut=bool(gut)))
        return gut

    haltung = None
    schwer(True)
    if soll.get("haltung") and lauf.erweitert:
        # Stufe 21: aus dem Stand hinsetzen bzw. hinlegen, halten, wieder aufstehen; Höhe, Absacktempo, Sturz
        hb = soll["haltung"]
        haltung = {}
        for name, flags, soll_z in (("sitzen", (1.0, 0.0), float(hb.get("sitz_hoehe", 0.11))), ("liegen", (0.0, 1.0), float(hb.get("lieg_hoehe", 0.08)))):
            lauf.zuruecksetzen(); lauf.haltung = np.zeros(2)
            vz_max, gef, z_unten, sinken, kraft = 0.0, False, None, 0.0, []
            for t in range(int(float(hb.get("zeit_s", 4.0)) * 2 / lauf.ctrl_dt) + 50):
                lauf.haltung = np.array(flags) if 50 <= t < 50 + int(float(hb.get("zeit_s", 4.0)) / lauf.ctrl_dt) else np.zeros(2)
                if lauf.schritt(np.zeros(3), lauf.ges_ruhe.copy(), kopf=np.zeros(4) if kopf_direkt else None, kopf_direkt=True):
                    gef = True
                    break
                if t >= 50:                                     # ab dem Befehl: hinsetzen/hinlegen, halten, aufstehen
                    sinken = max(sinken, -float(d.qvel[2])); kraft.append(kontaktkraft())
                if lauf.haltung.any():
                    vz_max = max(vz_max, abs(float(d.qvel[2])))
                    z_unten = float(d.qpos[2])
            lauf.haltung = np.zeros(2)
            gut = (not gef and z_unten is not None and abs(z_unten - soll_z) <= float(hb.get("toleranz", 0.02))
                   and vz_max <= float(hb.get("absacken_max", 0.3)) and d.qpos[2] > 0.14)
            gut = sanft_werten(name, sinken, kraft) and gut
            haltung[name] = dict(gut=bool(gut), hoehe=None if z_unten is None else round(z_unten, 3), absacken_max=round(vz_max, 2), wieder_auf=bool(d.qpos[2] > 0.14), gefallen=gef)
            faelle.append(dict(fall=f"{name} und aufstehen", richtung=0, gefallen=gef, strecke_m=0.0))
            stuerze += gef
    ball = None
    if soll.get("ball") and lauf.erweitert and lauf.ball_q is not None:
        # Stufe 22: Ball 0,4 m vor Momo, er soll ihn in Blickrichtung (+x) schieben. durchmesser_liste (22.1): je Größe
        # Masse nach 3 g · (d / 4 cm)^2,43 wie im Training (randomize ball_dm)
        bb = soll["ball"]
        ball = []
        lauf.ball_modus = 1.0                                   # wie im Training: Ball sichtbar, kein Fahrbefehl
        bg = m.geom("ball_geom").id
        bk = int(m.geom_bodyid[bg])
        vorher = (float(m.geom_size[bg][0]), float(m.body_mass[bk]), m.body_inertia[bk].copy())
        from playground.momo.randomize import ball_masse_parameter
        m0, k = ball_masse_parameter()
        for dm in bb.get("durchmesser_liste") or [None]:
            if dm is not None:
                mb = m0 * (float(dm) / 0.04) ** k
                m.geom_size[bg][0], m.body_mass[bk] = float(dm) / 2, mb
                m.body_inertia[bk] = 2.0 / 3.0 * mb * (float(dm) / 2) ** 2
            for seitlich in bb.get("seitlich", [0.0, 0.1, -0.1]):
                lauf.zuruecksetzen()
                r = float(m.geom_size[bg][0])
                d.qpos[lauf.ball_q:lauf.ball_q + 3] = [0.4 + r, float(seitlich), r]
                d.qvel[lauf.ball_v:lauf.ball_v + 6] = 0
                mujoco.mj_forward(m, d); lauf.obs = lauf._beobachtung()
                gef = False
                for _ in range(int(float(bb.get("zeit_s", 10.0)) / lauf.ctrl_dt)):
                    if lauf.schritt(np.zeros(3), lauf.ges_ruhe.copy(), kopf=np.zeros(4) if kopf_direkt else None, kopf_direkt=True):
                        gef = True
                        break
                weg = float(d.qpos[lauf.ball_q] - 0.4 - r)
                ball.append(dict(seitlich=seitlich, durchmesser=round(2 * r, 3), ball_weg_m=round(weg, 2), gefallen=gef))
                faelle.append(dict(fall=f"Ball Ø {2 * r * 100:.0f} cm schieben (seitlich {seitlich:g})", richtung=0, gefallen=gef, strecke_m=round(weg, 2)))
                stuerze += gef
        m.geom_size[bg][0], m.body_mass[bk], m.body_inertia[bk] = vorher[0], vorher[1], vorher[2]
    lauf.ball_modus = 0.0
    keil_erg = None
    rampen = ([dict(soll["keilrampe"], werten=True)] if soll.get("keilrampe") else []) + \
        [dict(soll.get("keilrampe") or {}, **r, werten=True) for r in soll.get("keilrampe_weitere") or []] + \
        [dict(soll.get("keilrampe") or {}, **r, werten=False) for r in soll.get("nur_messen") or []]
    if rampen:
        # Stufe 6.2/6.3: die Studio-Rampe (welt.py, gleiche Form mit weichem Fuß) in eigener Szene: vorwärts hoch, drehen,
        # runter; schräg hoch; rückwärts hoch. Oben = Rumpf über dem oberen Ende der Rampe angekommen.
        # keilrampe_weitere: weitere Neigung/Reibung, zählt mit; nur_messen: wird berichtet, zählt nicht (z. B. 8° bei 0,15).
        from .studio import welt as W
        keil_erg = []
        for kr in rampen:
            mass = {"laenge": float(kr.get("laenge", 0.6)), "breite": float(kr.get("breite", 0.5)), "neigung": float(kr.get("neigung", 8.0))}
            welt_k = {"reibung": float(kr.get("reibung", 0.6)), "raum": "halle", "dinge": [{"id": "k", "art": "rampe", "mass": mass, "pos": [0.611, 0.0], "drehung": 0.0, "farbe": "#7C8592"}]}
            pfad_k = pfade.aus("modell", "scene_pruef_keilrampe.xml")
            W.szene(welt_k, ziel=pfad_k, grenzen=False)
            mk = mujoco.MjModel.from_xml_path(pfad_k); dk = mujoco.MjData(mk); lk = Laeufer(mk, dk, onnx)
            ende = 0.611 + W.keil(mass)[0] / 2
            titel = f"Keilrampe {mass['neigung']:g}° bei Reibung {welt_k['reibung']:g}" + ("" if kr["werten"] else " (nur gemessen)")
            for name, start, gier, folge in (("vorwärts hoch, drehen, runter", (0.0, 0.0), 0.0, [((0.15, 0, 0), 8.0), ((0, 0, 1.0), 3.2), ((0.15, 0, 0), 6.0)]),
                                             ("schräg hoch (30°)", (0.0, -0.3), 30.0, [((0.15, 0, 0), 9.0)]),
                                             ("rückwärts hoch", (0.0, 0.0), 180.0, [((-0.15, 0, 0), 10.0)])):
                lk.zuruecksetzen()
                dk.qpos[0:2] = start; w_ = math.radians(gier); dk.qpos[3:7] = [math.cos(w_ / 2), 0, 0, math.sin(w_ / 2)]
                mujoco.mj_forward(mk, dk); lk.obs = lk._beobachtung()
                gef, xmax, zmax = False, -9.0, 0.0
                for kmd, dauer in folge:
                    for _ in range(int(dauer / lk.ctrl_dt)):
                        if lk.schritt(np.array(kmd, float), lk.ges_ruhe.copy(), kopf=np.zeros(4) if kopf_direkt else None, kopf_direkt=True):
                            gef = True
                            break
                        xmax, zmax = max(xmax, float(dk.qpos[0])), max(zmax, float(dk.qpos[2]))
                    if gef:
                        break
                oben = bool(xmax >= ende - 0.12)
                keil_erg.append(dict(fall=name, neigung=mass["neigung"], reibung=welt_k["reibung"], werten=kr["werten"],
                                     oben=oben, gefallen=gef, x_max=round(xmax, 2), z_max=round(zmax, 3)))
                faelle.append(dict(fall=f"{titel}: {name}", richtung=int(gier), gefallen=gef, strecke_m=round(xmax, 2)))
                if kr["werten"]:
                    stuerze += gef
    anstoss = None
    if soll.get("anstossen"):
        # Stufe 6.4: in der Studio-Szene (gleiche Stoßquader an Rumpf und Kopf) mit Tempo gegen eine hohe Kiste laufen,
        # zeit_s dagegen drücken, dann wegdrehen und weggehen. Je Anlaufrichtung (0° frontal, 45° schräg, 90° seitlich).
        from .studio import welt as W
        an = soll["anstossen"]
        h, v = float(an.get("hoehe", 0.30)), float(an.get("tempo", 0.2))
        welt_a = {"reibung": float(an.get("reibung", 0.6)), "raum": "halle",
                  "dinge": [{"id": "a", "art": "kiste", "mass": {"laenge": 0.6, "breite": 0.6, "hoehe": h}, "pos": [0.55, 0.0], "drehung": 0.0, "farbe": "#C08552"}]}
        pfad_a = pfade.aus("modell", "scene_pruef_anstossen.xml")
        W.szene(welt_a, ziel=pfad_a, grenzen=False)
        ma = mujoco.MjModel.from_xml_path(pfad_a); da = mujoco.MjData(ma); la = Laeufer(ma, da, onnx)
        anstoss = []
        for grad in an.get("richtungen", [0, 45, 90]):
            # Momo schaut in Richtung grad; der Befehl zeigt im Rumpf-System auf die Kiste (bei 90° also seitwärts)
            w_ = math.radians(grad)
            kmd_hin = (v * math.cos(w_), -v * math.sin(w_), 0.0)
            folge = [(kmd_hin, float(an.get("zeit_s", 10.0))), ((0, 0, 1.0), 3.2), ((0.15, 0, 0), 3.0)]
            la.zuruecksetzen()
            da.qpos[3:7] = [math.cos(w_ / 2), 0, 0, math.sin(w_ / 2)]
            mujoco.mj_forward(ma, da); la.obs = la._beobachtung()
            gef, xmax = False, -9.0
            for kmd, dauer in folge:
                for _ in range(int(dauer / la.ctrl_dt)):
                    if la.schritt(np.array(kmd, float), la.ges_ruhe.copy(), kopf=np.zeros(4) if kopf_direkt else None, kopf_direkt=True):
                        gef = True
                        break
                    xmax = max(xmax, float(da.qpos[0]))
                if gef:
                    break
            # angestoßen = bis an die Kiste gekommen (Vorderseite bei 0,25 m, Rumpf etwa 0,1 m davor)
            anstoss.append(dict(richtung=grad, angekommen=bool(xmax >= 0.25 - 0.14), gefallen=gef, x_max=round(xmax, 2)))
            faelle.append(dict(fall=f"Anstoßen an Kiste {h * 100:g} cm ({grad}°)", richtung=int(grad), gefallen=gef, strecke_m=round(xmax, 2)))
            stuerze += gef
    tragen = None
    if soll.get("tragen"):
        # Stufe 22.2: mit Last laufen, drehen, stehen (Kraft −m·g am Finger wie im Training); Arme hält das Gehirn
        tr = soll["tragen"]
        finger = [m.body(n).id for n in ("left_finger", "right_finger")]
        kg = float(tr.get("last_kg", 0.15))
        tragen = []
        for name, last in (("beide Hände", (kg, kg)), ("nur links", (kg, 0.0)), ("nur rechts", (0.0, kg))):
            lauf.zuruecksetzen()
            for f, l in zip(finger, last):
                d.xfrc_applied[f, 2] = -9.81 * l
            gef, x0 = False, None
            folge = [((0.15, 0, 0), 4.0), ((0, 0, 0.8), 3.0), ((0, 0.1, 0), 3.0), ((0, 0, 0), 4.0)]
            for kmd, dauer in folge:
                if kmd == (0, 0, 0):
                    x0 = d.qpos[0:2].copy()
                for _ in range(int(dauer / lauf.ctrl_dt)):
                    if lauf.schritt(np.array(kmd, float), lauf.ges_ruhe.copy(), kopf=np.zeros(4) if kopf_direkt else None, kopf_direkt=True, arm_nutzer=(True, True)):
                        gef = True
                        break
                if gef:
                    break
            drift = float(np.linalg.norm(d.qpos[0:2] - x0)) if (x0 is not None and not gef) else None
            d.xfrc_applied[:] = 0
            gut = bool(not gef and drift is not None and drift <= float(tr.get("drift_max", 0.05)))
            tragen.append(dict(fall=name, last_kg=list(last), gefallen=gef, drift_m=None if drift is None else round(drift, 3), gut=gut))
            faelle.append(dict(fall=f"mit Last {name}: laufen, drehen, seitwärts, stehen", richtung=0, gefallen=gef, strecke_m=0.0))
            stuerze += gef
    still = None
    if soll.get("stillstand"):
        # Nullbefehl: zeit_s stehen, höchstens drift_max Meter weg
        sb = soll["stillstand"]
        lauf.zuruecksetzen(); lauf.haltung = np.zeros(2) if lauf.erweitert else lauf.haltung
        mujoco.mj_forward(m, d); lauf.obs = lauf._beobachtung()
        x0, gef = d.qpos[0:2].copy(), False
        for _ in range(int(float(sb.get("zeit_s", 10.0)) / lauf.ctrl_dt)):
            if lauf.schritt(np.zeros(3), lauf.ges_ruhe.copy(), kopf=np.zeros(4) if kopf_direkt else None, kopf_direkt=True):
                gef = True
                break
        drift = float(np.linalg.norm(d.qpos[0:2] - x0))
        still = dict(drift_m=round(drift, 3), gefallen=gef, gut=bool(not gef and drift <= float(sb.get("drift_max", 0.05))))
        faelle.append(dict(fall="stillstehen bei Nullbefehl", richtung=0, gefallen=gef, strecke_m=round(drift, 3)))
        stuerze += gef
    gelaende_erg = None
    if soll.get("gelaende_faelle") and st.get("gelaende"):
        # Stufe 30: die Grundfälle starten im ebenen Mittelfeld und laufen 1,4 m, prüfen also kein Gelände.
        # Hier: Start in Feldern jeder Bodenart (Stufen laut yaml), in jeder Welt und jedem Prüfgelände; je Platz vor in zwei
        # Richtungen und einmal vor mit Schubsern. Eigene Sturzgrenze (gelaende_faelle.stuerze_max).
        from playground.momo import gelaende as G
        gf = soll["gelaende_faelle"]
        plaetze = G.gelaende_pruefplaetze(st["gelaende"], gf.get("stufen", [2, 4]), pfade.aus("modell"))
        _zs_vorher = lauf.zuruecksetzen

        def _zs_platz(*a, **kw):
            r = _zs_vorher(*a, **kw)
            d.qpos[0:3] += start
            mujoco.mj_forward(m, d)
            lauf.obs = lauf._beobachtung()
            return r
        lauf.zuruecksetzen, start_vorher, gelaende_erg = _zs_platz, start.copy(), []
        stoss_g = (int(float(gf.get("schubser_alle_s", 5.0)) / lauf.ctrl_dt), float(gf.get("schubser_m_s", 0.3)))
        for name_p, (x, y, z) in plaetze:
            start[:] = (x, y, z)
            # gelaende_faelle.richtungen: Startrichtungen ohne Schubser (Vorgabe 0 und 180°); Schubserfall nur mit schubser_m_s > 0
            arten = [(g, None) for g in gf.get("richtungen", (0, 180))] + ([(90, stoss_g)] if stoss_g[1] > 0 else [])
            for grad, stoss in arten:
                g_, s_ = fall(f"Gelände {name_p}" + (" mit Schubsern" if stoss else ""), (0.15, 0, 0), grad, stoss=stoss)
                gelaende_erg.append(dict(platz=name_p, richtung=grad, schubser=bool(stoss), gefallen=bool(g_), strecke_m=round(float(s_), 2)))
        lauf.zuruecksetzen = _zs_vorher
        start[:] = start_vorher
    langsam = None
    if soll.get("tempolangsam"):
        # Stufe 12.6: je Befehl muss die befohlene Achse mindestens min_anteil des Ziels erreichen, mit richtigem Vorzeichen;
        # die anderen Achsen werden nicht geprüft (Seitenachse nicht so streng wie bei tempostufen)
        tl = soll["tempolangsam"]
        langsam = []
        for b in tl["befehle"]:
            b = tuple(float(x) for x in b)
            g, _ = fall("Langsam " + " ".join(f"{x:g}" for x in b), b, 0)
            stuerze += g
            ist = faelle[-1].get("ist")
            # 12.7: max_anteil (Obergrenze) und voll {ab, min_anteil}: Befehle ab „ab“ m/s brauchen mindestens diesen Anteil
            voll = tl.get("voll") or {}
            def grenze_unten(i):
                if i < 2 and voll and abs(b[i]) >= float(voll.get("ab", 0.2)) - 1e-9:
                    return float(voll.get("min_anteil", 0.8))
                return float(tl.get("min_anteil", 0.5))
            hoch = float(tl.get("max_anteil", 1e9))
            gut = bool(not g and ist is not None and all(grenze_unten(i) <= ist[i] / b[i] <= hoch for i in range(3) if b[i]))
            langsam.append(dict(befehl=list(b), ist=ist, gut=gut, anteil=[round(ist[i] / b[i], 2) if (b[i] and ist is not None) else None for i in range(3)]))
    schwer(False)
    aufstehen = None
    schwer(True)
    if soll.get("aufstehen"):
        au = soll["aufstehen"]
        lagen = {"bauch": ((0, 1, 0), math.pi / 2), "ruecken": ((0, 1, 0), -math.pi / 2), "links": ((1, 0, 0), math.pi / 2), "rechts": ((1, 0, 0), -math.pi / 2)}
        aufstehen = {}
        for name in au.get("lagen", list(lagen)):
            achse, w = lagen[name]
            lauf.zuruecksetzen()
            d.qpos[3:7] = [math.cos(w / 2)] + [math.sin(w / 2) * a for a in achse]
            d.qpos[2] = 0.12
            mujoco.mj_forward(m, d)
            lauf.obs = lauf._beobachtung()
            sinken, kraft = 0.0, []
            for t in range(int(float(au.get("zeit_s", 10.0)) / lauf.ctrl_dt)):
                lauf.schritt(np.zeros(3), lauf.ges_ruhe.copy(), kopf=np.zeros(4) if kopf_direkt else None, kopf_direkt=True)
                if t * lauf.ctrl_dt >= 0.5:                     # erst nach dem Hinlegen der Startlage messen
                    sinken = max(sinken, -float(d.qvel[2])); kraft.append(kontaktkraft())
            oben = d.site_xmat[lauf.imu].reshape(3, 3).T @ np.array([0, 0, -1.0])
            aufstehen[name] = bool(oben[2] < -math.cos(math.radians(30)) and d.qpos[2] > 0.13)
            sanft_werten(f"aufstehen aus {name}", sinken, kraft)
            faelle.append(dict(fall=f"aufstehen aus {name}", richtung=0, gefallen=not aufstehen[name], strecke_m=0.0))
    schwer(False)
    armvergleich = None
    if soll.get("armhilfe") and lauf.arme:
        sb = soll.get("schubser") or {}
        stoss = (int(float(sb.get("alle_s", 5.0)) / lauf.ctrl_dt), float(sb.get("staerke_m_s", 0.3)))
        armvergleich = {}
        for hilfe in (True, False):
            n = 0
            for name, kommando in FAELLE:
                for grad in (richtungen if name != "stehen" else (0,)):
                    g, _ = fall(name + (" Schubser mit Armhilfe" if hilfe else " Schubser ohne Armhilfe"), kommando, grad, stoss=stoss, armhilfe=hilfe)
                    n += g
            armvergleich["mit" if hilfe else "ohne"] = n
        stuerze += armvergleich["mit"]
    if kopf_direkt:
        kopf = float(np.mean(abweichung)) if abweichung else 180.0
    else:
        # Kopf: Befehl nur in der Beobachtung (nicht direkt an die Servos), nach 3 s messen
        lauf.zuruecksetzen()
        for _ in range(int(3.0 / lauf.ctrl_dt)):
            lauf.schritt(np.zeros(3), lauf.ges_ruhe.copy(), kopf=np.array(KOPF_BEFEHL), kopf_direkt=False)
        kopf = float(np.degrees(np.max(np.abs(d.qpos[lauf.qadr][5:9] - lauf.default_act[5:9] - np.array(KOPF_BEFEHL)))))
    weg = weg or 0.0
    ok = stuerze <= soll.get("stuerze", 0) and weg >= soll.get("weg_m", 0.5) and kopf <= soll.get("kopf_grad", 180)
    if gelaende_erg is not None:
        ok = ok and sum(x["gefallen"] for x in gelaende_erg) <= int(soll["gelaende_faelle"].get("stuerze_max", 0))
    if kopf_jetson_erg is not None:
        ok = ok and kopf_jetson_erg["stuerze"] <= kopf_jetson_erg["erlaubt"] and kopf_jetson_erg["weg_gut"] and kopf_jetson_erg["zufall_ohne_wirkung"]
    if armvergleich:
        ok = ok and armvergleich["mit"] <= armvergleich["ohne"]
    if folgen_fehler is not None:
        ok = ok and all(folgen_fehler[i] <= float(soll["folgen"].get(k, 99)) for i, k in enumerate(("vx", "vy", "wz")))
    if aufstehen is not None:
        ok = ok and sum(not v for v in aufstehen.values()) <= int(soll["aufstehen"].get("fehl_max", 0))
    if tempo is not None:
        ok = ok and all(x["gut"] for x in tempo)
    if langsam is not None:
        ok = ok and all(x["gut"] for x in langsam)
    if still is not None:
        ok = ok and still["gut"]
    if tragen is not None:
        ok = ok and all(x["gut"] for x in tragen)
    if keil_erg is not None:
        ok = ok and all(x["oben"] for x in keil_erg if x["werten"] and not x["fall"].startswith("schräg"))
    if anstoss is not None:
        ok = ok and all(x["angekommen"] for x in anstoss)
    if soll.get("haltung"):
        ok = ok and haltung is not None and all(x["gut"] for x in haltung.values())
    if sanft_erg is not None:
        ok = ok and bool(sanft_erg) and all(x["gut"] for x in sanft_erg)
        # Freigabe fürs Studio (Sitzen/Liegen nur mit sanft geprüfter Policy): Datei neben der Policy
        with open(onnx + ".sanft.json", "w", encoding="utf-8") as f:
            json.dump(dict(bestanden=bool(ok), stufe=st["nr"], gewicht_n=round(gewicht, 1), faelle=sanft_erg), f, ensure_ascii=False, indent=1)
    if gangbild is not None:
        ok = ok and all(x["gut"] for x in gangbild)
    if soll.get("ball"):
        ok = ok and ball is not None and min(x["ball_weg_m"] for x in ball) >= float(soll["ball"].get("strecke_m", 0.5))
    balken_anteil = round(float(np.mean(balken_anteile)), 2) if balken_anteile else None
    if soll.get("balken_anteil") is not None:
        ok = ok and balken_anteil is not None and balken_anteil >= float(soll["balken_anteil"])
    arme_ruhe = round(float(np.mean(arm_abw)), 2) if arm_abw else None
    if arme_ruhe is not None and soll.get("arme_ruhe_grad") is not None:
        ok = ok and arme_ruhe <= float(soll["arme_ruhe_grad"])
    if gelaende_erg is not None:
        faelle_gelaende = dict(stuerze=sum(x["gefallen"] for x in gelaende_erg), faelle=len(gelaende_erg),
                               erlaubt=int(soll["gelaende_faelle"].get("stuerze_max", 0)), liste=gelaende_erg)
    e = dict(bestanden=bool(ok), stuerze=stuerze, weg_m=round(weg, 2), kopf_grad=round(kopf, 1), kopf_direkt=kopf_direkt,
             soll=soll, faelle=faelle, onnx=os.path.relpath(onnx, pfade.AUSGABE))
    if gelaende_erg is not None:
        e["gelaende"] = faelle_gelaende
    if kopf_jetson_erg is not None:
        e["kopf_jetson"] = kopf_jetson_erg
    if armvergleich:
        e["armhilfe"] = armvergleich                       # Stürze bei den Stoß-Fällen mit und ohne Armhilfe
    if arme_ruhe is not None:
        e["arme_ruhe_grad"] = arme_ruhe                    # mittlere Abweichung der Policy-Arme beim ruhigen Laufen
    if folgen_fehler is not None:
        e["folgen_fehler"] = folgen_fehler                 # höchste Abweichung vom Befehl: vx, vy (m/s), wz (rad/s)
    if aufstehen is not None:
        e["aufstehen"] = aufstehen
    if tempo is not None:
        e["tempostufen"] = tempo
    if langsam is not None:
        e["tempolangsam"] = langsam
    if still is not None:
        e["stillstand"] = still
    if tragen is not None:
        e["tragen"] = tragen
    if keil_erg is not None:
        e["keilrampe"] = keil_erg
    if anstoss is not None:
        e["anstossen"] = anstoss
    if haltung is not None:
        e["haltung"] = haltung
    if sanft_erg is not None:
        e["sanft"] = sanft_erg
    if gangbild is not None:
        e["gangbild"] = gangbild
    if ball is not None:
        e["ball"] = ball
    if balken_anteil is not None:
        e["balken_anteil"] = balken_anteil
    return e


def _fortsetzen_vorbereiten(nr, ziel):
    """Angehaltene Stufe (zustand „angehalten“, setzt das Studio beim Anhalten): Der bisherige Lauf-Ordner wird zu
    stufe<N>_teil<k> (nichts wird überschrieben), weiter geht es ab seinem letzten Zwischenstand. → (Start, schon gelernte Schritte)"""
    e = stand()["stufen"].get(str(nr), {})
    if e.get("zustand") != "angehalten" or not _neuester(ziel):
        return None, 0
    k = 1
    while os.path.exists(f"{ziel}_teil{k}"):
        k += 1
    os.rename(ziel, f"{ziel}_teil{k}")
    os.makedirs(ziel, exist_ok=True)
    start = _neuester(f"{ziel}_teil{k}")
    schon = int(e.get("gelernt") or 0) + int(re.search(r"_(\d+)$", start).group(1))
    _merken(nr, teile=k, gelernt=schon)
    return start, schon


def trainieren(st, eigene_schritte=False):
    nr = st["nr"]
    ziel = os.path.join(ORDNER, f"stufe{nr}")
    os.makedirs(ziel, exist_ok=True)
    weiter, schon = _fortsetzen_vorbereiten(nr, ziel)
    vor = vorgaenger(nr, st)
    start = weiter or (_neuester(vor) if vor and os.path.isdir(vor) else None)
    if not start:
        raise SystemExit(f"Stufe {nr}: kein Zwischenstand zum Aufsetzen gefunden ({vor or 'keine bestandene Vorstufe, keine basis in der yaml'}).")
    u = st.get("umgebung") or {}
    if u.get("arme_policy") or u.get("befehle_erweitert"):
        # Netz wächst (Arme +32/+10, Haltung/Ball +7): Zwischenstand umrechnen, alte Ein-/Ausgänge unverändert, neue bei 0
        ziel_obs = 101 + (32 if u.get("arme_policy") else 0) + (7 if u.get("befehle_erweitert") else 0)
        ziel_akt = 14 + (10 if u.get("arme_policy") else 0)
        ws = os.path.join(ORDNER, f"warmstart_stufe{nr}", os.path.basename(start))
        if not os.path.isdir(ws):
            subprocess.call([sys.executable, "-m", "playground.momo.warmstart_arme", start, ws, "--ziel", str(ziel_obs), str(ziel_akt)],
                            cwd=os.path.join(os.environ.get("MOMO_EXTERN", "/opt/extern"), "Open_Duck_Playground"))
        if os.path.isdir(ws):
            start = ws
    schritte = int(os.environ.get("MOMO_KETTE_SCHRITTE") or st["schritte"])
    if eigene_schritte and not os.environ.get("MOMO_KETTE_PROBE"):
        schritte = int(st["schritte"])                 # eingeschobene Stufe: ihre Schritte aus der yaml, nicht die der Folgestufe
    if weiter:                                         # nach dem Anhalten nur der Rest (mindestens 10 Mio., sonst lohnt der Start nicht)
        schritte = max(10_000_000, schritte - schon)
    print(f"\n=== Stufe {nr}: {st['name']} – {f'{schritte:,}'.replace(',', '.')} Schritte, setzt auf {os.path.relpath(start, pfade.AUSGABE)} auf ===", flush=True)
    _merken(nr, zustand="laeuft", name=st["name"], ordner=ziel, start=time.strftime("%Y-%m-%d %H:%M:%S%z"), schritte=schritte, aufsatz=os.path.relpath(start, pfade.AUSGABE), pruefung=None, ende=None, meldung=None)
    args = [sys.executable, "-m", "playground.momo.runner", "--output_dir", ziel, "--stufe", str(nr), "--num_timesteps", str(schritte),
            "--restore_checkpoint_path", start]
    if os.environ.get("MOMO_KETTE_PROBE"):
        args.append("--probelauf")
    r = subprocess.call(args, cwd=os.path.join(os.environ.get("MOMO_EXTERN", "/opt/extern"), "Open_Duck_Playground"))
    if r != 0 and stand()["stufen"].get(str(nr), {}).get("zustand") == "angehalten":
        return False                                   # vom Studio angehalten: kein Fehler, Fortsetzen geht ab dem letzten Stand
    if r != 0:
        _merken(nr, zustand="fehler", ende=time.strftime("%Y-%m-%d %H:%M:%S%z"), meldung=f"Training brach ab (Code {r}) – ausgabe/kette.log ansehen")
        return False
    if os.environ.get("MOMO_KETTE_PROBE") == "ohne_pruefung":   # Rauchtest vor dem Nachtlauf: nur „läuft das Training?“
        _merken(nr, zustand="probe", ende=time.strftime("%Y-%m-%d %H:%M:%S%z"))
        return True
    return abnahme(st)


def abnahme(st):
    nr = st["nr"]
    onnx = _neuester(os.path.join(ORDNER, f"stufe{nr}"), ".onnx")
    if not onnx:
        _merken(nr, zustand="fehler", meldung="kein ONNX entstanden")
        return False
    e = pruefen(st, onnx)
    _merken(nr, zustand="bestanden" if e["bestanden"] else "durchgefallen", ende=time.strftime("%Y-%m-%d %H:%M:%S%z"), pruefung=e, ordner=os.path.join(ORDNER, f"stufe{nr}"))
    print(f"Stufe {nr} {'BESTANDEN' if e['bestanden'] else 'DURCHGEFALLEN'}: Stürze {e['stuerze']} (erlaubt {e['soll'].get('stuerze', 0)}), "
          f"Weg {e['weg_m']} m (mindestens {e['soll'].get('weg_m', 0.5)}), Kopf {e['kopf_grad']}° daneben (höchstens {e['soll'].get('kopf_grad', '–')})"
          + (", Kopf direkt durch den ganzen Bereich" if e["kopf_direkt"] else ""), flush=True)
    return e["bestanden"]


def pruefen_mit(stufen, neu, alte):
    """Alte Stufen als Prüffälle: die Policy der Stufe „neu“ auf Boden und Prüfung jeder alten
    Stufe. Die Umgebung (Beobachtung, Kopf, Arme) kommt von der neuen Stufe, damit Netz und Prüfung zusammenpassen.
    Ergebnis in ausgabe/kette/pruefbericht_stufe<neu>.json; der Stand der alten Stufen bleibt unverändert."""
    onnx = _neuester(os.path.join(ORDNER, f"stufe{neu}"), ".onnx")
    if not onnx:
        print(f"Stufe {neu}: kein ONNX gefunden")
        return 1
    from playground.momo import gelaende
    bericht, alle = {"policy": os.path.relpath(onnx, pfade.AUSGABE), "zeit": time.strftime("%Y-%m-%d %H:%M:%S%z"), "stufen": {}}, True
    for nr in alte:
        alt = stufen.get(nr)
        if not alt or not alt.get("pruefung") or alt.get("gesperrt"):
            continue
        st = dict(alt, umgebung=stufen[neu].get("umgebung") or {}, zufall=alt.get("zufall") or {})
        if alt.get("gelaende"):                         # immer neu: alte Szenen trugen noch den alten Roboter
            gelaende.bauen(f"stufe{nr}", alt["gelaende"], pfade.aus("modell"))
        try:
            e = pruefen(st, onnx)
        except Exception as fehler:                    # eine kaputte alte Prüfung hält den Bericht nicht an
            e = {"bestanden": False, "fehler": repr(fehler)}
        alle = alle and bool(e.get("bestanden"))
        bericht["stufen"][str(nr)] = {"name": alt["name"], "bestanden": bool(e.get("bestanden")), "stuerze": e.get("stuerze"),
                                      "soll": e.get("soll"), "weg_m": e.get("weg_m"), "fehler": e.get("fehler")}
        print(f"  Prüffall Stufe {nr} „{alt['name']}“: {'bestanden' if e.get('bestanden') else 'NICHT bestanden'} "
              f"(Stürze {e.get('stuerze')}, erlaubt {(e.get('soll') or {}).get('stuerze')})", flush=True)
        ziel = os.path.join(ORDNER, f"pruefbericht_stufe{neu}.json")
        json.dump(bericht, open(ziel + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(ziel + ".tmp", ziel)
    n = sum(v["bestanden"] for v in bericht["stufen"].values())
    print(f"Prüffälle: {n} von {len(bericht['stufen'])} bestanden")
    return 0 if alle else 1


def main(argv):
    stufen = {s["nr"]: s for s in plan()}
    if argv[:1] == ["pruefen"]:
        return 0 if abnahme(stufen[_zahl(argv[1])]) else 1
    if argv[:1] == ["pruefen_mit"]:                    # kette pruefen_mit 30 [alte Stufen …]; ohne Liste: alle mit Prüfung
        neu = _zahl(argv[1])
        alte = [_zahl(a) for a in argv[2:]] or [n for n in sorted(stufen) if n != neu and (stufen[n].get("pruefung"))]
        return pruefen_mit(stufen, neu, alte)
    von = _zahl(argv[0]) if argv else 2
    bis = _zahl(argv[1]) if len(argv) > 1 else max(stufen)
    s = stand()["stufen"]
    for nr in sorted(stufen):
        st = stufen[nr]
        if nr < von or nr > bis:
            continue
        if st.get("gesperrt"):
            print(f"Stufe {nr} „{st['name']}“ übersprungen: {st['gesperrt']}")
            continue
        if (not argv or os.environ.get("MOMO_KETTE_BESTANDENE_AUSLASSEN")) and s.get(str(nr), {}).get("zustand") == "bestanden":
            print(f"Stufe {nr} ist schon bestanden.")
            continue
        vor = st.get("vorher")                         # yaml vorher: N – Stufe N erst trainieren (eingeschoben, z. B. Gangbild)
        if vor is not None and _zahl(str(vor)) in stufen and stand()["stufen"].get(str(vor), {}).get("zustand") not in ("bestanden", "durchgefallen"):
            print(f"Stufe {vor} wird vor Stufe {nr} eingeschoben.", flush=True)
            trainieren(stufen[_zahl(str(vor))], eigene_schritte=True)
            if stand()["stufen"].get(str(vor), {}).get("zustand") not in ("bestanden", "durchgefallen", "probe"):
                print(f"Kette hält: eingeschobene Stufe {vor} mit Fehler.")
                return 1
        if not trainieren(st):
            print(f"Kette hält bei Stufe {nr} an.")
            return 1
    print("Kette fertig.")
    return 0
