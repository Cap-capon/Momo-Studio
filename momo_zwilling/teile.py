"""Alle Teile von Momo mit Netz in Weltlage (mm), Körper im Modell und Massenquelle.

Teil = dict(id, name, art, koerper, netz_datei, T, …)
  art 'druck': material, waende, infill (aus der 3MF, ggf. druck_abweichungen.yaml)
  art 'kauf':  masse_g, quelle, unsicherheit
  variante:    None (immer) | 'v2' | 'v5_alt' (Kopf)
"""
import fnmatch
import json
import os

import numpy as np
import trimesh
import yaml

from . import druckprofil, geometrie, pfade

# Original-Teile, die Momo ersetzt hat (export_bauplan_v6.py: ERSETZT, ENTFERNT)
RUMPF_ERSETZT = {"body_front.stl", "body_back.stl", "body_middle_top.stl", "battery_pack_lid.stl", "cell.stl", "holder.stl",
                 "bms.stl", "usb_c_charger.stl", "power_switch.stl", "trunk_top.stl", "body_middle_bottom.stl", "bno055.stl", "board.stl"}
KOPF_ENTFERNT = {"head.stl", "head_bot_sheet.stl", "raspberrypizerow.stl", "board.stl", "sg90.stl", "antenna.stl",
                 "left_antenna_holder.stl", "right_antenna_holder.stl", "head_roll_mount.stl"}
OHNE_LINKS = {"left_antenna_holder", "right_antenna_holder", "trunk", "head", "left_foot", "right_foot"}
SERVO_STUECKE = ("wj-wk00-0122topcabinetcase_95.stl", "wj-wk00-0123middlecase_56.stl", "wj-wk00-0124bottomcase_45.stl")
URDF_NAME_3MF = {"left_knee_to_ankle_left_sheet": "knee_to_ankle_left_sheet", "left_knee_to_ankle_right_sheet": "knee_to_ankle_right_sheet",
                 "head_pitch_to_yaw": "hals_buegel_verstaerkt"}
ARM_KOERPER = {"0": "trunk_assembly", "1": "schulter", "2": "oberarm", "3": "unterarm", "4": "hand", "5": "finger"}
SEITE = {"links": "left", "rechts": "right"}


def lade_yaml(name):
    return yaml.safe_load(open(pfade.daten(name), encoding="utf-8"))


def konfig():
    return yaml.safe_load(open(pfade.konfig(), encoding="utf-8"))


def _netz(pfad, T=None):
    m = trimesh.load(pfad, force="mesh")
    if T is not None:
        m.apply_transform(T)
    return m


def _versatz(v):
    M = np.eye(4)
    M[:3, 3] = v
    return M


def _platzhalter(wert, seite):
    if isinstance(wert, str):
        wert = wert.replace("{seite}", seite).replace("{s}", SEITE[seite])
        if wert.startswith("{y") and wert.endswith("}"):
            y = float(wert[2:-1])
            return y if seite == "links" else -y
        return wert
    if isinstance(wert, list):
        return [_platzhalter(x, seite) for x in wert]
    if isinstance(wert, dict):
        return {k: _platzhalter(v, seite) for k, v in wert.items()}
    return wert


_FUSION = None


def fusion_koerper():
    """Körper aus dem Fusion-Export (06_fusion/zwilling_export.py) oder None."""
    global _FUSION
    if _FUSION is None:
        d = os.path.join(pfade.ZWILLING, "fusion_export", "fusion_koerper.json")
        _FUSION = json.load(open(d, encoding="utf-8")) if os.path.exists(d) else {}
    return _FUSION or None


def fusion_quader(muster):
    """Lage eines Kaufteils aus Fusion: alle Körper, deren „pfad / körper“ eines der Muster enthält.
    → dict(quader=[dict(mitte_mm, groesse_mm)], koerper, fusion) – ein Hüllquader je Fusion-Körper (bis 12 Körper,
    darüber einer für alle, z. B. das Jetson-STEP mit 1380 Einzelteilen), oder None."""
    fx = fusion_koerper()
    if not fx:
        return None
    muster = [muster] if isinstance(muster, str) else muster
    ks = [k for k in fx["koerper"] if any(m in f"{k['pfad']} / {k['koerper']}" for m in muster)]
    if not ks:
        return None
    gruppen = [[k] for k in ks] if len(ks) <= 12 else [ks]
    quader = []
    for g in gruppen:
        lo = np.min([k["min_mm"] for k in g], axis=0)
        hi = np.max([k["max_mm"] for k in g], axis=0)
        quader.append(dict(mitte_mm=((lo + hi) / 2).tolist(), groesse_mm=np.maximum(hi - lo, 1.0).tolist()))
    return dict(quader=quader, koerper=len(ks), fusion=f"{fx['meta']['dokument']} ({fx['meta']['stand']})")


def alle(kf=None):
    """Liste aller Teile (beide Kopfvarianten), Warnungen."""
    kf = kf or konfig()
    profil = druckprofil.lesen(pfade.DRUCK_3MF, kf)
    abw = (lade_yaml("druck_abweichungen.yaml") or {}).get("teile") or {}
    dt = lade_yaml("druckteile.yaml")
    kt = lade_yaml("kaufteile.yaml")
    kopf_T = _versatz(kt["kopf_versatz_mm"])
    teile, warn = [], []
    benutzt = {}

    def druck(name3mf, koerper, pfad, T=None, skala=1.0, variante=None, material=None, tid=None):
        p = profil.get(name3mf)
        if p is None:
            warn.append(f"{name3mf}: nicht im Druckprofil, Standard 4 Wände / 20 % PETG-GF")
            p = dict(material="PETG-GF", waende=4, infill=0.2, volumen_cm3=None, quelle="Standard (nicht in der 3MF)")
        tid = tid or f"{koerper}/{name3mf}"
        if variante == "v5_alt":
            tid += "@v5_alt"
        t = dict(id=tid, name=name3mf, art="druck", koerper=koerper, netz_datei=pfad,
                 T=T if T is not None else np.eye(4), skala=skala, variante=variante, material=material or p["material"],
                 waende=p["waende"], infill=p["infill"], vol_3mf=p.get("volumen_cm3"), quelle=p["quelle"])
        if name3mf in abw:
            a = abw[name3mf]
            t.update({k: a[k] for k in ("material",) if k in a})
            if "waende" in a:
                t["waende"] = int(a["waende"])
            if "infill" in a:
                t["infill"] = float(a["infill"])
            t["quelle"] += f"; abweichend gedruckt: {a.get('bemerkung', a)}"
        benutzt[name3mf] = benutzt.get(name3mf, 0) + 1
        teile.append(t)

    def kauf(tid, name, koerper, masse_g, art, quelle, unsicherheit, netz=None, T=None, skala=1.0, quader=None, variante=None, sichtbar=None,
             farbe=None, netz_sicht=None, T_sicht=None):
        teile.append(dict(id=tid, name=name, art="kauf", koerper=koerper, masse_g=float(masse_g), masseart=art, quelle=quelle,
                          unsicherheit=float(unsicherheit), netz_datei=netz, T=T if T is not None else np.eye(4), skala=skala,
                          quader=quader, variante=variante, sichtbar=sichtbar, farbe=farbe, netz_sicht=netz_sicht, T_sicht=T_sicht))

    # ---------------------------------------------------------------- Original (URDF)
    links, joints, W = geometrie.urdf()
    S = np.diag([1000.0, 1000.0, 1000.0, 1.0])
    weg = set(dt.get("nicht_montiert") or [])                  # Original-Druckteile, die an Momo (noch) nicht verbaut sind
    og = kt["original"]
    for ln, vis in links.items():
        if ln in OHNE_LINKS:
            continue
        zaehler, servo = {}, {}
        for v in vis:
            mn = v["mesh"]
            if ln == "trunk_assembly" and mn in RUMPF_ERSETZT:
                continue
            if ln == "head_assembly" and mn in KOPF_ENTFERNT:
                continue
            k = zaehler.get(mn, 0)
            zaehler[mn] = k + 1
            Tw = S @ W[ln] @ v["T"]
            pfad = os.path.join(pfade.URDF_DIR, mn)
            if mn in SERVO_STUECKE:
                servo.setdefault(k, []).append((pfad, Tw))
            elif mn in ("drive_palonier.stl", "passive_palonier.stl"):
                kauf(f"{ln}/{mn[:-4]}#{k}", "Alu-Horn STS3215", ln, None or 0.0, "rechnung", og["horn_dichte_g_cm3"]["quelle"],
                     og["horn_dichte_g_cm3"]["unsicherheit"], netz=pfad, T=Tw, skala=1000.0)
                teile[-1]["dichte_g_cm3"] = og["horn_dichte_g_cm3"]["wert"]
            elif mn == "roll_bearing.stl":
                kauf(f"{ln}/roll_bearing#{k}", "Kugellager (Original)", ln, og["lager_original"]["masse_g"], og["lager_original"]["art"],
                     og["lager_original"]["quelle"], og["lager_original"]["unsicherheit"], netz=pfad, T=Tw, skala=1000.0)
            elif mn == "head_pitch_to_yaw.stl":
                druck("hals_buegel_verstaerkt", ln, os.path.join(pfade.EIGENE, "hals", "hals_buegel_verstaerkt_urdf.stl"), T=Tw, skala=1000.0)
            else:
                n = URDF_NAME_3MF.get(mn[:-4], mn[:-4])
                if n in weg:
                    continue
                druck(n, ln, pfad, T=Tw, skala=1000.0, tid=f"{ln}/{n}" + (f"#{k}" if k else ""))
        s = og["servo_sts3215"]
        for k, stuecke in servo.items():
            teile.append(dict(id=f"{ln}/servo_sts3215#{k}", name="STS3215 12 V", art="kauf", koerper=ln, masse_g=s["masse_g"],
                              masseart=s["art"], quelle=s["quelle"], unsicherheit=s["unsicherheit"], netz_datei=[p for p, _ in stuecke],
                              T=[t for _, t in stuecke], skala=1000.0, quader=None, variante=None))

    # ---------------------------------------------------------------- Rumpf, Kopf, Antennen (eigene Teile)
    for n, f in dt["rumpf"].items():
        if n in weg:                                              # nicht montiert (druckteile.yaml), z. B. der Jetson-Rahmen
            continue
        if isinstance(f, dict):                                   # {netz, versatz_mm, grund}
            druck(n, "trunk_assembly", os.path.join(pfade.EIGENE, f["netz"]), T=_versatz(f["versatz_mm"]))
            teile[-1]["quelle"] += f"; Lage: {f['grund']}"
        else:
            druck(n, "trunk_assembly", os.path.join(pfade.EIGENE, f))
    for n, f in dt["kopf"].items():
        druck(n, "head_assembly", os.path.join(pfade.EIGENE, f), T=kopf_T, variante="v2")
    alt = dt["kopf_v5_alt"]
    for n, f in dt["kopf"].items():
        if n == "kopfschale_unten":
            continue
        mat = alt["material"] if profil.get(n, {}).get("material") == "PETG-GF" else None     # schwarze CF-Teile blieben CF
        druck(n, "head_assembly", os.path.join(pfade.EIGENE, f), T=kopf_T, variante="v5_alt", material=mat)
    druck("kopfschale_unten", "head_assembly", os.path.join(pfade.EIGENE, alt["kopfschale_unten"]), T=kopf_T, variante="v5_alt", material=alt["material"])
    druck("kopfschale_unten", "head_assembly", os.path.join(pfade.EIGENE, alt["traeger_kopf"]), T=kopf_T, variante="v5_alt",
          material=alt["material"], tid="head_assembly/traeger_kopf")
    for seite in ("links", "rechts"):
        kn = f"{SEITE[seite]}_antenne"
        for basis in ("antenne_welle", "antenne_huelse", "antenne_nabe"):
            druck(f"{basis}_{seite}", kn, os.path.join(pfade.EIGENE, dt["antenne"][basis][seite]), T=kopf_T)
        kg = dt["antenne"]["kugel_antenne"]
        v = list(kg["versatz_kopf_mm"])
        v[1] = v[1] if seite == "links" else -v[1]
        druck(kg["namen"][0 if seite == "links" else 1], kn, os.path.join(pfade.EIGENE, kg["netz"]), T=kopf_T @ _versatz(v))

    for n, e in dt.get("oberschenkel", {}).items():
        if isinstance(e, dict):
            druck(n, e["koerper"], os.path.join(pfade.EIGENE, e["netz"]))
            teile[-1]["kollision"] = dt["oberschenkel"].get("kollision")

    # ---------------------------------------------------------------- Arme v7
    G = json.load(open(os.path.join(pfade.EIGENE, dt["arme"]["gelenke"]), encoding="utf-8"))
    for n, g in G["glied_je_teil"].items():
        if n.startswith("kaufteile/"):
            continue
        seite = "links" if n.endswith("_links") else "rechts"
        kn = ARM_KOERPER[g] if g == "0" else f"{SEITE[seite]}_{ARM_KOERPER[g]}"
        druck(n, kn, os.path.join(pfade.EIGENE, dt["arme"]["ordner"], n + ".stl"))

    # ---------------------------------------------------------------- Kaufteile
    for e in kt["teile"]:
        if e.get("aktiv", True) is False:
            continue
        for seite in (e.get("seiten") or [None]):
            ee = _platzhalter(e, seite) if seite else e
            koerper = ee["koerper"]
            T = kopf_T if ee.get("koord") == "kopf" else np.eye(4)
            if ee.get("versatz_mm"):
                T = T @ _versatz(ee["versatz_mm"])
            netz = ee.get("netz")
            quader = ee.get("quader")
            lage = "Netz/Quader aus daten/kaufteile.yaml"
            netz_sicht, T_sicht = None, None
            if ee.get("fusion"):
                fq = fusion_quader(ee["fusion"])
                if fq:
                    if netz and ee.get("sichtbar"):                   # Masse aus Fusion-Hüllquader, Bild aus dem echten Netz
                        netz_sicht, T_sicht = os.path.join(pfade.EIGENE, netz), T
                    netz, quader, T = None, fq["quader"], np.eye(4)
                    lage = f"Lage aus Fusion {fq['fusion']}, {fq['koerper']} Körper"
                else:
                    warn.append(f"{ee['id']}: Fusion-Körper {ee['fusion']} nicht im Export – Lage aus kaufteile.yaml")
            if netz:
                netz = os.path.join(pfade.ARM_KAUFTEILE, netz[4:]) if netz.startswith("arm:") else os.path.join(pfade.EIGENE, netz)
            tid = f"{koerper}/{ee['id']}" + (f"_{seite}" if seite else "")
            kauf(tid, ee["name"], koerper, ee["masse_g"] * ee.get("anzahl", 1), ee["art"], ee["quelle"] + f"; {lage}", ee["unsicherheit"],
                 netz=netz, T=T, quader=quader, sichtbar=ee.get("sichtbar"), farbe=ee.get("farbe"),
                 netz_sicht=netz_sicht, T_sicht=T_sicht)

    # ---------------------------------------------------------------- Abgleich mit der 3MF
    for n, p in profil.items():
        if n in dt.get("nicht_im_roboter", []) or n in weg:
            continue
        soll = p["anzahl"]
        ist = benutzt.get(n, 0)
        if ist == 0:
            warn.append(f"Druckteil {n} ({soll}×) aus der 3MF hat kein Netz im Modell")
    return teile, warn


def netz(t):
    """Netz eines Teils in Weltlage (mm). T enthält bei URDF-Netzen (Meter) die Skalierung × 1000."""
    if t.get("quader"):
        qs = t["quader"] if isinstance(t["quader"], list) else [t["quader"]]
        boxen = []
        for q in qs:
            b = trimesh.creation.box(q["groesse_mm"])
            b.apply_translation(q["mitte_mm"])
            boxen.append(b)
        m = trimesh.util.concatenate(boxen) if len(boxen) > 1 else boxen[0]
        m.apply_transform(t["T"])
        return m
    if isinstance(t["netz_datei"], list):
        return trimesh.util.concatenate([_netz(p, T) for p, T in zip(t["netz_datei"], t["T"])])
    return _netz(t["netz_datei"], t["T"])


def auswahl(teile, regel, variante):
    """Teile einer Wiegung: koerper / plus / minus (fnmatch auf id), Kopfvariante."""
    ids = set()
    kn = regel.get("koerper") or []
    basis = lambda t: t["id"].split("@")[0]
    for t in teile:
        if t["variante"] not in (None, variante):
            continue
        if any(fnmatch.fnmatch(t["koerper"], k) for k in kn):
            ids.add(t["id"])
        if any(fnmatch.fnmatch(basis(t), p) for p in regel.get("plus") or []):
            ids.add(t["id"])
    for t in teile:
        if t["id"] in ids and any(fnmatch.fnmatch(basis(t), p) for p in regel.get("minus") or []):
            ids.discard(t["id"])
    return ids
