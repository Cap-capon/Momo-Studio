"""Geländegitter „Laufen überall“ (playground_momo/momo/gelaende.py gitter_*, Stufe 30).
  docker run --rm --entrypoint python -v $PWD:/zwilling -w /zwilling momo-studio:cpu tests/test_gitter.py
(läuft ohne pytest; mit pytest geht es auch). Braucht ausgabe/modell/scene_flat_terrain.xml."""
import importlib.util
import math
import pathlib
import tempfile

import mujoco
import numpy as np
import yaml

ZW = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("gelaende", ZW / "playground_momo" / "momo" / "gelaende.py")
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)
STUFE = next(s for s in yaml.safe_load(open(ZW / "daten" / "training_stufen.yaml", encoding="utf-8"))["stufen"] if s["nr"] == 30)
_SZENE = {}


def szene():
    if "m" not in _SZENE:
        tmp = tempfile.mkdtemp()
        modell = ZW / "ausgabe" / "modell"
        for f in modell.iterdir():
            if f.name.startswith(("momo.xml", "scene_flat_terrain", "rumpf_quader")) or f.name == "meshes":
                (pathlib.Path(tmp) / f.name).symlink_to(f)
        pfad = G.bauen("test_gitter", STUFE["gelaende"], tmp)
        _SZENE["m"] = mujoco.MjModel.from_xml_path(pfad)
        _SZENE["pfad"] = pfad
    return _SZENE["m"]


def hoehe(m, d, x, y):
    geom = np.zeros(1, np.int32)
    maske = np.zeros(6, np.uint8)
    maske[0] = 1
    dist = mujoco.mj_ray(m, d, np.array([x, y, 1.0]), np.array([0.0, 0.0, -1.0]), maske, 1, -1, geom)
    return 1.0 - dist, m.geom(geom[0]).name


def test_felder_mitte_eben_und_alle_arten_da():
    felder, feld, n_z, n_s = G.gitter_felder(STUFE["gelaende"])
    kurr = (STUFE["gelaende"]["gitter"] or {}).get("kurrikulum") is not None
    assert (n_z, n_s, feld) == ((7, len(G.KURR_SPALTEN), 2.5) if kurr else (5, 5, 2.5))
    mitte = [f for f in felder if f["mitte"] == (0.0, 0.0)][0]
    assert mitte["art"] == "eben"
    arten = {f["art"] for f in felder}
    soll = {"eben", "uneben", "rampe", "treppe", "schwellen", "stangen"} | ({"keil", "balken"} if kurr else set())
    assert arten == soll, arten
    rampen = sorted(f["wert"] for f in felder if f["art"] == "rampe")
    assert rampen[0] <= 4 and rampen[-1] == 15 and len(rampen) >= 5


def test_rampen_hoehen_wie_berechnet():
    m = szene()
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    assert G._gitter_richtig(_SZENE["pfad"], STUFE["gelaende"])
    felder, feld, _, _ = G.gitter_felder(STUFE["gelaende"])
    for f in felder:                                            # Startfläche jedes Feldes liegt auf Höhe der Ebene
        z, name = hoehe(m, d, f["mitte"][0] + 0.2, f["mitte"][1] + 0.2)
        assert abs(z) < 0.002, (f, z, name)


def _sohlenkugel(m, c):
    namen = (m.geom(c.geom1).name or "", m.geom(c.geom2).name or "")
    return any(n.rsplit("_", 1)[0].endswith("_foot_bottom_tpu") and n.rsplit("_", 1)[-1].isdigit() for n in namen)


def test_startplaetze_frei_von_hindernissen():
    m = szene()
    d = mujoco.MjData(m)
    for p in G.gitter_startpunkte(STUFE["gelaende"]):
        for dx, dy in ((0.15, 0.15), (-0.15, 0.15), (0.15, -0.15), (-0.15, -0.15)):
            mujoco.mj_resetDataKeyframe(m, d, 0)
            d.qpos[0], d.qpos[1] = p[0] + dx, p[1] + dy
            d.qpos[2] += p[2] if len(p) > 2 else 0.0            # Welten: Park liegt angehoben
            mujoco.mj_forward(m, d)
            # Sohlen-Kugeln liegen punktförmig auf: auf welligem Boden (Park) bis 5 mm tief, das ist Boden, kein Hindernis
            tief = [d.contact[i].dist for i in range(d.ncon)
                    if d.contact[i].dist < (-0.005 if _sohlenkugel(m, d.contact[i]) else -0.003)]
            assert not tief, (p, dx, dy)


def test_reibung_rampen_schaffbar():
    lo = STUFE["zufall"]["gitter_reibung"][0]
    steilste = max(f["wert"] for f in G.gitter_felder(STUFE["gelaende"])[0] if f["art"] == "rampe")
    assert lo >= math.tan(math.radians(steilste)) + 0.15       # Haftreibung mit Reserve fürs Gehen
    m = szene()
    namen = [m.geom(i).name for i in range(m.ngeom)]
    assert "keil_gitter" in namen


def test_treppen_schwellen_stangen_im_hoehenfeld():
    m = szene()
    namen = [m.geom(i).name for i in range(m.ngeom)]
    assert not any(n.startswith(("kante_gitter_", "keil_gitter_stange_")) for n in namen)
    punkte = G._gitter_pruefpunkte(STUFE["gelaende"])
    arten = {p[3] for p in punkte}
    assert arten == {"rampe", "treppe", "schwelle", "stange"}, arten
    fehler = []
    assert G._gitter_richtig(_SZENE["pfad"], STUFE["gelaende"], fehler), fehler
    zg, _ = G.gitter_hoehen(STUFE["gelaende"])
    assert 0.07 < zg.max() < 0.20                               # höchste Stelle: Treppe 2 × 4 cm bzw. Rampe 15°


def _strahl(m, d, x, y):
    geom = np.zeros(1, np.int32)
    maske = np.zeros(6, np.uint8)
    maske[int(m.geom_group[m.geom("keil_gitter").id])] = 1
    dist = mujoco.mj_ray(m, d, np.array([x, y, 10.0]), np.array([0.0, 0.0, -1.0]), maske, 1, -1, geom)
    return 10.0 - dist if dist >= 0 else None


def test_welten_wie_studio_hoehenkarte():
    # Studio = Training: Höhen der Welten im Gesamtfeld gleich der Studio-Regel (welt_karte), Stichprobe an Rasterpunkten
    welten = G.gitter_welten(STUFE["gelaende"])
    soll = set(STUFE["gelaende"]["gitter"]["welten"]) | {f"pruef{n:g}" for n in STUFE["gelaende"]["gitter"].get("pruefgelaende") or []}
    assert {w["raum"] for w in welten} == soll
    m = szene()
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    rng = np.random.default_rng(3)
    for w in welten:
        z, r = w["z"], w["raster"]
        for _ in range(40):
            j, i = rng.integers(2, z.shape[0] - 2), rng.integers(2, z.shape[1] - 2)
            soll = z[j, i]
            if soll < 1e-6:                                     # flach: liegt unter der Ebene, die Ebene trägt
                continue
            ist = _strahl(m, d, w["ox"] + w["x0"] + i * r, w["oy"] + w["y0"] + j * r)
            assert ist is not None and abs(ist - soll) < 0.01, (w["raum"], j, i, soll, ist)


def test_welten_rahmen_und_waende_blockieren():
    m = szene()
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    for w in G.gitter_welten(STUFE["gelaende"]):
        z, r = w["z"], w["raster"]
        x_rand = w["ox"] + w["x0"] - G.WELT_RAHMEN / 2                     # Westrahmen, Mitte der Welt in y
        h = _strahl(m, d, x_rand, w["oy"] + w["y0"] + z.shape[0] // 2 * r)
        assert h is not None and h > 0.9, (w["raum"], h)
        if not G._ist_gelaende(w["raum"]):                      # Innenraum: Wandzellen (1 m) sind per Strahl 1 m hoch
            j, i = np.argwhere(z >= 0.999)[len(np.argwhere(z >= 0.999)) // 2]
            h = _strahl(m, d, w["ox"] + w["x0"] + i * r, w["oy"] + w["y0"] + j * r)
            assert h is not None and abs(h - 1.0) < 0.01, (w["raum"], h)


def test_welten_startpunkte_verteilt():
    punkte = G.gitter_startpunkte(STUFE["gelaende"])
    _, feld, _, n_s = G.gitter_felder(STUFE["gelaende"])
    gitter = [p for p in punkte if p[0] <= n_s * feld / 2]
    welt = [p for p in punkte if p[0] > n_s * feld / 2]
    if (STUFE["gelaende"]["gitter"] or {}).get("kurrikulum") is None:   # mit Curriculum teilt welt_p, nicht die Liste
        assert 0.4 < len(gitter) / len(punkte) < 0.6, (len(gitter), len(welt))
    for w in G.gitter_welten(STUFE["gelaende"]):
        assert len(w["starts"]) >= (1 if w["raum"].startswith("pruef") else 10), (w["raum"], len(w["starts"]))
        s = np.array(w["starts"])
        abst = np.hypot(s[:, None, 0] - s[None, :, 0], s[:, None, 1] - s[None, :, 1]) + np.eye(len(s)) * 99
        assert abst.min() >= 0.99, (w["raum"], abst.min())


def test_kurrikulum_stufen_werden_schwerer():
    g = STUFE["gelaende"]
    if (g["gitter"] or {}).get("kurrikulum") is None:
        return
    punkte, stufen = G.gitter_start_tabelle(g)
    assert len(punkte) == len(stufen) and stufen.count(-1) == sum(len(w["starts"]) for w in G.gitter_welten(g))
    for s in range(len(G.KURR_ARTEN["rampe"])):                 # jede Stufe in jeder Bodenart genau ein Feld
        assert stufen.count(s) >= len(G.KURR_ARTEN), (s, stufen.count(s))
    zg, (lx, ly) = G.gitter_hoehen(g)
    felder, feld, _, _ = G.gitter_felder(g)
    r = 0.05
    assert G.KURR_ARTEN["keil"] == sorted(G.KURR_ARTEN["keil"])   # Keil: steiler je Stufe, Kante bleibt bei 5 cm
    for art in G.KURR_ARTEN:
        if art == "keil":
            continue
        hoch = []
        for f in sorted((f for f in felder if f["art"] == art), key=lambda f: f["stufe"]):
            i0, j0 = int(round((f["mitte"][0] + lx / 2 - feld / 2) / r)), int(round((f["mitte"][1] + ly / 2 - feld / 2) / r))
            hoch.append(float(zg[j0:j0 + int(feld / r), i0:i0 + int(feld / r)].max()))
        assert all(b >= a - 1e-6 for a, b in zip(hoch, hoch[1:])), (art, hoch)
        assert hoch[-1] > hoch[0], (art, hoch)
    for art, alt in G._KURR_ALT.items():                        # Prüfung unverändert: alte Stufe 2 und 4 = neue Stufe 4 und 9
        assert abs(G.KURR_ARTEN[art][4] - alt[2]) < 1e-9 and abs(G.KURR_ARTEN[art][9] - alt[4]) < 1e-9, art


def test_pruefgelaende_in_pruefform():
    g = STUFE["gelaende"]
    nrs = (g["gitter"] or {}).get("pruefgelaende") or []
    if not nrs:
        return
    welten = {w["raum"]: w for w in G.gitter_welten(g)}
    for nr in nrs:
        w = welten[f"pruef{nr:g}"]
        assert w["starts"], nr
        x, y, z = w["starts"][0]                                # erster Platz = Startplatz der Prüfung
        assert abs(y - 0.0) < 0.06 or nr == 6.9, (nr, w["starts"][0])
    z17 = welten["pruef17"]["starts"][0][2] - welten["pruef17"]["heben"]
    assert 0.015 < z17 < 0.03, z17                              # Stufe 17 startet auf dem Balken (2 cm)
    z6 = welten["pruef6"]["z"]
    assert z6.max() > 0.05, z6.max()                            # Rampenviertel bis 12° sind da
    plaetze = G.gelaende_pruefplaetze(g, (4, 9))
    assert len(plaetze) == 2 * len(G.KURR_ARTEN) + len(welten), len(plaetze)


if __name__ == "__main__":
    n = 0
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            n += 1
            print("ok", name)
    print(f"{n} Tests bestanden")
