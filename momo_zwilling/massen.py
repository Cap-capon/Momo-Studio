"""Massenrechnung Momo → ausgabe/momo_massen.yaml (und Kopie nach 09_code/zwilling/momo_massen.yaml).

1. Jedes Teil: Masse, Schwerpunkt, Trägheit (Druckteile: Voxel-Schalenmodell; Kaufteile: Masse laut Liste, gleichmäßig im Netz).
2. Abgleich auf die Wiegewerte (wiegen.yaml): kleinste gewichtete Korrektur, die alle abgeglichenen Wiegungen genau trifft.
   Gewicht je Teil = (Unsicherheit · Masse)²; Servos/Akku/Jetson ändern sich darum kaum, Kabel und Schätzungen am meisten.
3. Je Körper: Masse, Schwerpunkt und Trägheit (Welt und Körperrahmen).
"""
import datetime
import fnmatch
import hashlib
import json
import os
import sys

import numpy as np
import yaml

from . import druckprofil, koerper, pfade, teile as T
from .voxel import massen as voxel_massen

VERSION = "1"


def _schluessel(t, kf):
    h = hashlib.sha1()
    dateien = t["netz_datei"] if isinstance(t["netz_datei"], list) else [t["netz_datei"]]
    for d in dateien:
        if d:
            st = os.stat(d)
            h.update(f"{d}|{st.st_size}|{int(st.st_mtime)}".encode())
    Ts = t["T"] if isinstance(t["T"], list) else [t["T"]]
    for M in Ts:
        h.update(np.round(np.asarray(M), 6).tobytes())
    for k in ("material", "waende", "infill", "masse_g", "quader", "dichte_g_cm3"):
        h.update(repr(t.get(k)).encode())
    if t["art"] == "druck":
        h.update(repr(kf["materialien"][t["material"]]["dichte"]).encode())
    h.update(VERSION.encode())
    return h.hexdigest()[:20]


def _uniform(netz, masse_kg):
    """Masse gleichmäßig im Netz (Hülle, wenn nicht geschlossen)."""
    m = netz if (netz.is_volume and netz.volume > 1e-6) else netz.convex_hull
    m = m.copy()
    m.density = 1.0
    vol = m.volume
    c = m.center_mass
    I = m.moment_inertia * (masse_kg / vol)                 # um den Schwerpunkt, mm²·kg
    return dict(masse_kg=masse_kg, schwerpunkt_m=(c / 1000).tolist(), traegheit_kgm2=(I * 1e-6).tolist(), volumen_cm3=vol / 1000)


def teil_massen(t, kf):
    """Masseeigenschaften eines Teils; Druckteile mit dem Flussfaktor des Druckprofils (Material → fluss)."""
    r = _teil_massen_roh(t, kf)
    f = kf["materialien"][t["material"]].get("fluss", 1.0) if t["art"] == "druck" else 1.0
    if f != 1.0:
        r = dict(r, masse_kg=r["masse_kg"] * f, traegheit_kgm2=(np.asarray(r["traegheit_kgm2"]) * f).tolist())
        if r.get("masse_min_kg") is not None:
            r["masse_min_kg"] *= f
    return r


def _teil_massen_roh(t, kf):
    os.makedirs(pfade.CACHE, exist_ok=True)
    k = _schluessel(t, kf)
    cp = os.path.join(pfade.CACHE, k + ".json")
    if os.path.exists(cp):
        return json.load(open(cp))
    n = T.netz(t)
    if t["art"] == "druck":
        rho = kf["materialien"][t["material"]]["dichte"]
        r = voxel_massen(n, rho, druckprofil.wanddicke_mm(t["waende"], kf), t["infill"], schale_min_mm=kf["druck"]["schale_min_mm"])
        r["volumen_netz_cm3"] = abs(n.volume) / 1000
    else:
        if t.get("dichte_g_cm3"):
            masse = abs(n.volume) / 1000 * t["dichte_g_cm3"] / 1000
        else:
            masse = t["masse_g"] / 1000
        r = _uniform(n, masse)
    json.dump(r, open(cp, "w"))
    return r


def _abgleich(teile, wieg, variante, kf, log):
    """Kleinste gewichtete Korrektur Δm mit A(m+Δm)=w. Gibt {id: faktor} und Bericht."""
    regeln = [(k, r) for k, r in wieg.items() if isinstance(r, dict) and "masse_g" in r]
    ids = [t["id"] for t in teile]
    pos = {i: n for n, i in enumerate(ids)}
    m = np.array([t["m"]["masse_kg"] for t in teile])
    sig = np.array([(t.get("unsicherheit", kf["abgleich"]["druckteil_unsicherheit"])) * t["m"]["masse_kg"] for t in teile])
    zeilen, ziel, bericht = [], [], {}
    trotzdem = set(kf["abgleich"].get("trotzdem") or [])
    for k, r in regeln:
        var = "v5_alt" if r.get("kopf") == "v5_alt" else variante
        sel = T.auswahl(teile, r, var)
        a = np.zeros(len(teile))
        for i in sel:
            a[pos[i]] = 1.0
        vorher = float(a @ m) * 1000
        bericht[k] = dict(name=r.get("name"), waage_g=r["masse_g"], rechnung_g=round(vorher, 1), teile=len(sel), annahme=r.get("annahme"))
        if r["masse_g"] is None or not sel:
            bericht[k]["abgleich"] = "nein (nicht gewogen)" if r["masse_g"] is None else "nein (keine Teile ausgewählt)"
            continue
        abw = vorher / r["masse_g"] - 1
        bericht[k]["abweichung_prozent"] = round(abw * 100, 1)
        if not r.get("abgleich"):
            bericht[k]["abgleich"] = "nein (wiegen.yaml: abgleich false)"
        elif abs(abw) > kf["abgleich"]["max_abweichung"] and k not in trotzdem:
            bericht[k]["abgleich"] = f"nein: Abweichung über {kf['abgleich']['max_abweichung'] * 100:.0f} % – erst Zuordnung/Rechnung prüfen (konfig.yaml abgleich.trotzdem)"
            log.append(f"WARNUNG {k} ({r.get('name')}): Rechnung {vorher:.1f} g, Waage {r['masse_g']} g ({abw * 100:+.1f} %) – nicht abgeglichen, "
                       f"Zuordnung und Druckangaben prüfen")
        else:
            bericht[k]["abgleich"] = "ja"
            zeilen.append(a)
            ziel.append(r["masse_g"] / 1000)
    dm = np.zeros(len(teile))
    if zeilen:
        A = np.array(zeilen)
        frei = np.ones(len(teile), bool)
        for _ in range(10):                                  # Teile, die unter 10 % ihrer Masse fielen, festhalten und neu lösen
            S = np.diag(np.where(frei, sig ** 2, 0.0))
            res = np.array(ziel) - A @ (m + np.where(frei, 0, dm))
            lam = np.linalg.lstsq(A @ S @ A.T, res, rcond=None)[0]
            neu = S @ A.T @ lam + np.where(frei, 0, dm)
            zu_klein = frei & (neu < -0.9 * m)
            dm = np.where(zu_klein, -0.9 * m, neu)
            if not zu_klein.any():
                break
            frei &= ~zu_klein
    for k, r in regeln:
        if k in bericht and "abweichung_prozent" in bericht[k]:
            var = "v5_alt" if r.get("kopf") == "v5_alt" else variante
            sel = T.auswahl(teile, r, var)
            bericht[k]["nach_abgleich_g"] = round(sum((m[pos[i]] + dm[pos[i]]) for i in sel) * 1000, 1)
    return {ids[i]: (m[i] + dm[i]) / m[i] if m[i] > 0 else 1.0 for i in range(len(teile))}, bericht


def _koerper_summen(teile, W):
    out = {}
    for t in teile:
        out.setdefault(t["koerper"], []).append(t)
    res = {}
    for kn, ts in out.items():
        M = sum(t["mk"] for t in ts)
        c = sum(t["mk"] * np.array(t["m"]["schwerpunkt_m"]) for t in ts) / M
        I = np.zeros((3, 3))
        for t in ts:
            r = np.array(t["m"]["schwerpunkt_m"]) - c
            I += np.array(t["m"]["traegheit_kgm2"]) * t["f"] + t["mk"] * (r @ r * np.eye(3) - np.outer(r, r))
        Tk = W[kn]
        R = Tk[:3, :3]
        c_k = R.T @ (c - Tk[:3, 3])
        I_k = R.T @ I @ R
        res[kn] = dict(masse_kg=float(M), schwerpunkt_welt_m=c.tolist(), schwerpunkt_koerper_m=c_k.tolist(),
                       traegheit_koerper_kgm2=I_k.tolist(), teile=len(ts))
    return res


def _rein(x):
    """numpy → Python für YAML."""
    if isinstance(x, dict):
        return {k: _rein(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_rein(v) for v in x]
    if isinstance(x, (np.floating,)):
        return float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def rechnen(ausgabe=None, still=False):
    pfade.pruefe()
    kf = T.konfig()
    variante = kf["kopf"]
    alle, warn = T.alle(kf)
    log = list(warn)
    for i, t in enumerate(alle):
        t["m"] = teil_massen(t, kf)
        if not still and ((i + 1) % 25 == 0 or i + 1 == len(alle)):
            print(f"  Teile gerechnet: {i + 1}/{len(alle)}", file=sys.stderr, flush=True)
        if t["art"] == "druck" and t.get("vol_3mf") and t["variante"] != "v5_alt":
            v = t["m"]["volumen_netz_cm3"]
            if abs(v / t["vol_3mf"] - 1) > 0.01:
                log.append(f"Volumen {t['id']}: Netz {v:.2f} cm³ ≠ Druckprofil {t['vol_3mf']:.2f} cm³ – Netz und 3MF nicht auf demselben Stand")
    wieg = T.lade_yaml("wiegen.yaml")
    faktor, bericht = _abgleich(alle, wieg, variante, kf, log)
    # gesamt_skalierung (wiegen.yaml): eine Gesamtwägung, die den Teilwägungen widerspricht (andere Waage), legt die Nominalmasse fest.
    # Alle Teile werden nach dem Abgleich anteilig skaliert: Massenverhältnisse und Schwerpunkt bleiben, wie der Abgleich sie ergab.
    for k, r in wieg.items():
        if isinstance(r, dict) and r.get("gesamt_skalierung") and r.get("masse_g"):
            # „ohne“: Teile, die bei dieser Wägung nicht dran waren (Beincover, W7); sie behalten ihre eigene Masse
            # „fest“: Teile, die dran waren, aber seither eigens gewogen sind (Neudruck); sie zählen zur Gesamtwägung, werden nicht skaliert
            ohne = {t["id"] for t in alle if any(fnmatch.fnmatch(t["id"], m) for m in r.get("ohne") or [])}
            fest = [t for t in alle if t["variante"] in (None, variante) and t["id"] not in ohne
                    and any(fnmatch.fnmatch(t["id"], m) for m in r.get("fest") or [])]
            bleibt = ohne | {t["id"] for t in fest}
            im_modell = [t for t in alle if t["variante"] in (None, variante) and t["id"] not in bleibt]
            summe = sum(t["m"]["masse_kg"] * faktor[t["id"]] for t in im_modell)
            m_fest = sum(t["m"]["masse_kg"] * faktor[t["id"]] for t in fest)
            s = (r["masse_g"] / 1000 - m_fest) / summe
            summe += m_fest
            faktor = {i: f if i in bleibt else f * s for i, f in faktor.items()}
            bericht.setdefault(k, dict(name=r.get("name"), waage_g=r["masse_g"]))
            bericht[k].update(rechnung_g=round(summe * 1000, 1), abweichung_prozent=round((summe * 1000 / r["masse_g"] - 1) * 100, 1),
                              abgleich=f"Gesamtskalierung × {s:.4f} (alle Teile anteilig)", nach_abgleich_g=float(r["masse_g"]))
            log.append(f"{k}: alle Teile × {s:.4f} auf {r['masse_g']} g (Gesamtwägung; Teilwägungen danach um {(s - 1) * 100:+.1f} %)")
    for t in alle:
        t["f"] = faktor[t["id"]]
        t["mk"] = t["m"]["masse_kg"] * t["f"]
    modell = [t for t in alle if t["variante"] in (None, variante)]
    W = koerper.welt()
    ks = _koerper_summen(modell, W)
    gesamt = sum(k["masse_kg"] for k in ks.values())
    cg = sum(np.array(k["schwerpunkt_welt_m"]) * k["masse_kg"] for k in ks.values()) / gesamt
    ungeglichen = sum(t["m"]["masse_kg"] for t in modell)
    teilliste = []
    for t in sorted(modell, key=lambda x: (x["koerper"], x["art"], x["id"])):
        e = dict(id=t["id"], art=t["art"], masse_g=round(t["mk"] * 1000, 2), quelle="rechnung" if t["art"] == "druck" else t["masseart"])
        if t["art"] == "druck":
            e.update(material=t["material"], waende=t["waende"], infill=t["infill"], beleg=t["quelle"],
                     masse_rechnung_g=round(t["m"]["masse_kg"] * 1000, 2), masse_min_g=round((t["m"].get("masse_min_kg") or 0) * 1000, 2),
                     volumen_cm3=round(t["m"]["volumen_netz_cm3"], 2))
        else:
            e.update(masse_liste_g=round(t["m"]["masse_kg"] * 1000, 2), beleg=t["quelle"], unsicherheit=t["unsicherheit"])
        if abs(t["f"] - 1) > 1e-4:
            e["abgleich_faktor"] = round(t["f"], 3)
        teilliste.append(e)
    erg = dict(
        stand=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        erzeugt_von="09_code/zwilling: momo_zwilling.massen (nicht von Hand ändern – Eingaben in daten/*.yaml und konfig.yaml)",
        kopf=variante,
        regel_druckteile="Voxel-Schalenmodell: Wandbahnen (außen 0,42 + innen 0,45 × (n−1) mm) voll, Kern × Infill; Dichte und Flussfaktor je Material (konfig.yaml)",
        materialien={k: dict(dichte_g_cm3=v["dichte"], fluss=v.get("fluss", 1.0), quelle=v["quelle"]) for k, v in kf["materialien"].items()},
        gesamt=dict(masse_kg=round(gesamt, 4), masse_vor_abgleich_kg=round(ungeglichen, 4),
                    schwerpunkt_grundstellung_m=[round(x, 5) for x in cg],
                    hinweis="Schwerpunkt bei allen Gelenken 0 (Beine gestreckt) im Rahmen trunk_assembly; Grundhaltung (Hocke) prüft pruefen.py"),
        wiegungen=bericht,
        koerper={k: dict(masse_kg=round(v["masse_kg"], 5), schwerpunkt_koerper_m=[round(x, 6) for x in v["schwerpunkt_koerper_m"]],
                         schwerpunkt_welt_m=[round(x, 6) for x in v["schwerpunkt_welt_m"]],
                         traegheit_kgm2=dict(zip(("ixx", "iyy", "izz", "ixy", "ixz", "iyz"),
                                                  [float(f"{x:.4e}") for x in (v["traegheit_koerper_kgm2"][0][0], v["traegheit_koerper_kgm2"][1][1],
                                                                                v["traegheit_koerper_kgm2"][2][2], v["traegheit_koerper_kgm2"][0][1],
                                                                                v["traegheit_koerper_kgm2"][0][2], v["traegheit_koerper_kgm2"][1][2])])),
                         teile=v["teile"], quelle="rechnung (Summe der Teile, abgeglichen)")
                 for k, v in sorted(ks.items())},
        hinweise=log,
        teile=teilliste,
    )
    ziel = ausgabe or pfade.aus("momo_massen.yaml")
    with open(ziel, "w", encoding="utf-8") as f:
        f.write("# Momo – Massen für den digitalen Zwilling. ERZEUGT, nicht von Hand ändern.\n")
        f.write("# Eingaben: daten/kaufteile.yaml, daten/druckteile.yaml, daten/druck_abweichungen.yaml, daten/wiegen.yaml, konfig.yaml\n")
        yaml.safe_dump(_rein(erg), f, allow_unicode=True, sort_keys=False, width=160)
    if ausgabe is None and pfade.konfig() != pfade.daten("konfig.yaml"):   # Checkliste: Zieldatei 09_code/zwilling/momo_massen.yaml; eigener Datenordner: nur ausgabe/
        import shutil
        shutil.copy(ziel, os.path.join(pfade.ZWILLING, "momo_massen.yaml"))
    return erg, ks


def main():
    erg, ks = rechnen()
    print(f"Gesamtmasse {erg['gesamt']['masse_kg'] * 1000:.0f} g (vor Abgleich {erg['gesamt']['masse_vor_abgleich_kg'] * 1000:.0f} g)")
    for k, v in erg["wiegungen"].items():
        if v.get("waage_g") is not None:
            print(f"  {k:4s} {v['name'][:48]:48s} Waage {v['waage_g']:7.1f}  Rechnung {v['rechnung_g']:7.1f}  "
                  f"({v.get('abweichung_prozent', 0):+5.1f} %)  nach Abgleich {v.get('nach_abgleich_g', '-')}")
    for h in erg["hinweise"]:
        print("  !", h)


if __name__ == "__main__":
    main()
