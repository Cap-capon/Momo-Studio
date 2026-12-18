"""Baukasten (playground_momo/momo/baukasten.py): erlaubte Stufe wird ausgebaut, Verstöße werden abgelehnt.
  docker run --rm --entrypoint python -v $PWD:/zwilling -w /zwilling momo-studio:cpu tests/test_baukasten.py
(läuft ohne pytest; mit pytest geht es auch)"""
import copy
import pathlib
import sys
import tempfile

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from playground.momo import baukasten as B, lernplan  # noqa: E402

LERNPLAN = yaml.safe_load(open(lernplan.lernplan_pfad(), encoding="utf-8"))
GUT = {"art": "eigene_stufen", "stufen": [{
    "name": "Hügelrunde mit Kissen", "nr": 101, "start": "training_kette/stufe14", "schritte": 40_000_000,
    "beschreibung": "Über kleine Hügel und an Kissen vorbei",
    "gelaende": {"viertel": {"nordost": {"art": "huegel", "grad": 5}, "nordwest": {"art": "stufen", "hoehe": 0.02}},
                 "dinge": ["kissen", "teppich", "stuhl"]},
    "tempo": {"vor": 0.2, "seit": 0.1}, "stillstand_anteil": 0.2, "schubser": "leicht", "reibung": [0.5, 1.0],
    "pruefung": {"stuerze": 2}}]}


def bauen(eigen, start=False):
    return B.ausbauen(eigen, copy.deepcopy(LERNPLAN), start_pruefen=start)


def test_gute_stufe_wird_ausgebaut_und_feste_werte_kommen_aus_dem_lernplan():
    plan = bauen(GUT)
    st = plan["stufen"][0]
    vorlage = next(s for s in LERNPLAN["stufen"] if s["nr"] == B.VORLAGE_NR)
    assert st["basis"] == "training_kette/stufe14" and st["schritte"] == 40_000_000
    assert st["gelaende"]["nordost"] == {"art": "huegel", "grad": 5.0} and st["gelaende"]["suedost"] == {"art": "eben"}
    assert st["gelaende"]["wohnung"]["arten"] == ["kissen", "teppich", "stuhl"]
    assert st["umgebung"]["lin_vel_x"] == [-0.25, 0.2] and st["umgebung"]["null_p"] == 0.2
    assert st["umgebung"]["push_config.magnitude_range"] == [0.1, 0.5]
    for k in ("reward_config.scales.sanft", "reward_config.scales.arme_ruhe", "kopf_direkt", "arme_policy", "reward_config.scales.weich"):
        assert st["umgebung"][k] == vorlage["umgebung"][k]
    assert st["zufall"]["masse"] == vorlage["zufall"]["masse"] and st["zufall"]["reibung"] == [0.5, 1.0]
    assert st["pruefung"]["stillstand"] == {"zeit_s": 10, "drift_max": 0.05} and st["pruefung"]["stuerze"] == 2
    assert plan["kopf"] == LERNPLAN["kopf"] and plan["arme"] == LERNPLAN["arme"]


VERSTOESSE = [
    ({"umgebung": {"reward_config.scales.sanft": 0.0}}, "„umgebung“ ist im Baukasten nicht erlaubt"),
    ({"schritte": 300_000_000}, "schritte"),
    ({"stillstand_anteil": 0.05}, "stillstand_anteil"),
    ({"gelaende": {"viertel": {"nordost": {"art": "huegel", "grad": 15}}}}, "nordost.grad"),
    ({"gelaende": {"viertel": {"nordost": {"art": "keile"}}}}, "Gelände „keile“"),
    ({"gelaende": {"dinge": ["drache"]}}, "„drache“ gibt es nicht"),
    ({"reibung": [0.01, 0.5]}, "reibung"),
    ({"nr": 7}, "nr muss eine Zahl ab 100"),
    ({"schubser": "kräftig"}, "schubser"),
    ({"pruefung": {"stuerze": 2, "sanft": {}}}, "pruefung: „sanft“"),
    ]


def test_verstoesse_werden_abgelehnt():
    for aenderung, text in VERSTOESSE:
        eigen = copy.deepcopy(GUT)
        eigen["stufen"][0].update(aenderung)
        try:
            bauen(eigen)
        except B.BaukastenFehler as f:
            assert text in str(f), (text, str(f))
        else:
            raise AssertionError(f"nicht abgelehnt: {aenderung}")


def test_start_nur_von_fertiger_policy(tmp_path=None):
    tmp_path = tmp_path or pathlib.Path(tempfile.mkdtemp())
    (tmp_path / "kette" / "stufe9").mkdir(parents=True)
    (tmp_path / "kette" / "stufe9" / "a.onnx").write_bytes(b"x")
    assert not B.start_fertig("kette/stufe9", str(tmp_path))[0]
    (tmp_path / "kette" / "stufe9" / "a.onnx.abnahme.json").write_text('{"fertig": false}')
    assert not B.start_fertig("kette/stufe9", str(tmp_path))[0]
    (tmp_path / "kette" / "stufe9" / "a.onnx.abnahme.json").write_text('{"fertig": true}')
    assert B.start_fertig("kette/stufe9", str(tmp_path))[0]
    assert not B.start_fertig("../../etc", str(tmp_path))[0]


def test_lernplan_lesen_erkennt_baukasten_datei(tmp_path=None):
    tmp_path = tmp_path or pathlib.Path(tempfile.mkdtemp())
    eigen = copy.deepcopy(GUT)
    eigen["stufen"][0]["start"] = "kette/stufe9"
    p = tmp_path / "eigene_stufen.yaml"
    p.write_text(yaml.safe_dump(eigen, allow_unicode=True), encoding="utf-8")
    try:                                                       # Startstand gibt es hier nicht: der Trainer lehnt ab
        lernplan.lesen(str(p))
    except B.BaukastenFehler as f:
        assert "kette/stufe9" in str(f)
    else:
        raise AssertionError("Baukasten-Datei ohne gültigen Start nicht abgelehnt")


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok ", name)
