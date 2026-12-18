"""Sicherheitstests Studio. Läuft ohne Docker: pytest tests/test_studio_sicherheit.py"""
import math

import pytest

from momo_zwilling.studio import bewegungen as B, daten as D
from momo_zwilling.studio.sim import _zahl

NAN, INF = float("nan"), float("inf")


@pytest.fixture
def grenzen(monkeypatch):
    monkeypatch.setattr(B, "grenzen", lambda: {"kopf_nicken": [-30.0, 30.0]})


def geste(*werte, dauer=0):
    return {"keyframes": [[i, {"kopf_nicken": w}] for i, w in enumerate(werte)], "dauer": dauer}


def test_geste_klemmt_an_die_grenze(grenzen):
    _, g = B.pruefen("Nicken", geste(0, 999, -999))
    assert [kf[1]["kopf_nicken"] for kf in g["keyframes"]] == [0, 30.0, -30.0]


@pytest.mark.parametrize("schlecht", [NAN, INF, -INF, "abc", True, None])
def test_geste_lehnt_ungueltige_werte_ab(grenzen, schlecht):
    with pytest.raises(ValueError):
        B.pruefen("Nicken", geste(0, schlecht))


@pytest.mark.parametrize("schlecht", [NAN, INF])
def test_geste_lehnt_ungueltige_zeit_und_dauer_ab(grenzen, schlecht):
    with pytest.raises(ValueError):
        B.pruefen("Nicken", {"keyframes": [[0, {"kopf_nicken": 0}], [schlecht, {"kopf_nicken": 1}]]})
    with pytest.raises(ValueError):
        B.pruefen("Nicken", geste(0, 1, dauer=schlecht))


def test_sim_zahl():
    assert _zahl(0.5) == 0.5
    assert _zahl(NAN) == 0.0 and _zahl(INF) == 0.0 and _zahl("x") == 0.0 and _zahl(True) == 0.0
    assert _zahl(NAN, None) is None
    assert all(math.isfinite(_zahl(v)) for v in (NAN, INF, -INF, "1e999", None, [], {}))


def test_server_datei_gueltig():
    D.server_pruefen([{"name": "trainingsrechner", "ssh": "trainingsrechner", "ordner": "momo", "karte": "RTX", "gpu": "all", "text": "WSL2"},
                      {"name": "hier", "ssh": "wsl", "ordner": "~/momo"}, {"name": "ip", "ssh": "100.64.0.1"}])


@pytest.mark.parametrize("schlecht", [
    {"a": 1},
    [{"ssh": "trainingsrechner"}],
    [{"name": "x", "ssh": "-oProxyCommand=sh -c id"}],
    [{"name": "x", "ssh": "trainingsrechner;id"}],
    [{"name": "x", "ssh": "user@host -oProxyCommand=id"}],
    [{"name": "x", "ordner": "../etc"}],
    [{"name": "x", "ordner": "-rf"}],
    [{"name": "x", "ordner": "momo; rm -rf ~"}],
    [{"name": "x", "ordner": "$(id)"}],
    [{"name": "x", "ordner": "momo\n"}],
    [{"name": "x", "studio_ordner": "/srv/../etc"}],
    [{"name": "x", "studio_ordner": "/srv/momo;id"}],
    [{"name": "x", "app": {"adresse": "-oProxyCommand=id"}}],
])
def test_server_datei_ungueltig(schlecht):
    with pytest.raises(ValueError):
        D.server_pruefen(schlecht)


def test_ordner_auf_dem_trainingsrechner(monkeypatch):
    from momo_zwilling.studio import fern as F
    assert F._zw({"ordner": "momo"}) == "momo/09_code/zwilling"
    assert F._zw({}) == F.TRAINING_ORDNER + "/09_code/zwilling"
    assert F._zw({"ordner": "momo", "studio_ordner": "/srv/robo/studio"}) == "/srv/robo/studio"
    monkeypatch.setenv("MOMO_TEST_ORDNER", "x; id")
    with pytest.raises(SystemExit):
        F._fern_ordner("MOMO_TEST_ORDNER", "momo")


def test_eigene_konfig_hat_vorrang(monkeypatch, tmp_path):
    monkeypatch.setattr(D.pfade, "DATEN", str(tmp_path))
    assert D.pfade.konfig() == D.pfade.os.path.join(D.pfade.ZWILLING, "konfig.yaml")
    (tmp_path / "konfig.yaml").write_text("kopf: v2\n")
    D.datei_schreiben("konfig.yaml", "kopf: v5_alt\n")
    assert (tmp_path / "konfig.yaml").read_text() == "kopf: v5_alt\n"


def test_datei_schreiben_prueft_server(monkeypatch, tmp_path):
    monkeypatch.setattr(D.pfade, "ZWILLING", str(tmp_path))
    (tmp_path / "daten").mkdir()
    with pytest.raises(ValueError):
        D.datei_schreiben("daten/studio_server.json", '[{"name": "x", "ssh": "-oProxyCommand=id"}]')
    assert not (tmp_path / "daten" / "studio_server.json").exists()
    D.datei_schreiben("daten/studio_server.json", '[{"name": "x", "ssh": "trainingsrechner", "ordner": "momo"}]')
    assert (tmp_path / "daten" / "studio_server.json").exists()
