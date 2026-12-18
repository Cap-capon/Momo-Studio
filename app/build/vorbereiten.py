"""Bereitet die Desktop-App vor: eigenes Python mit allen Bibliotheken, Original-Repos, Modell, Studio-Vorlage.

    uv run --python 3.12 --no-project app/build/vorbereiten.py

Ergebnis:
    app/resources/python/   mitgeliefertes Python 3.12 (python-build-standalone über uv) mit mujoco, onnxruntime, …
    app/resources/studio/   Vorlage des Arbeitsordners (Studio-Code, daten/, projekt/, extern/, ausgabe/modell/)
Danach: cd app && npm ci && npx electron-builder --mac|--win|--linux
Läuft auf macOS, Windows und Linux (GitHub Actions: .github/workflows/app.yml).
"""
import glob
import os
import shutil
import subprocess
import sys

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)
RES = os.path.join(APP, "resources")
ARBEIT = os.path.join(APP, "build", "arbeit")
PY_VERSION = "3.12"

# Fester Stand wie docker/requirements.txt (nur was Studio, Modellbau und Prüfung brauchen; Training läuft auf dem
# Trainingsrechner im Docker-Image).
PAKETE = ["mujoco==3.3.5", "numpy==1.26.4", "scipy==1.15.3", "trimesh==4.7.1", "fast-simplification==0.2.0",
          "pyyaml==6.0.2", "onnxruntime==1.22.1", "paramiko==5.1.0", "etils[epath]==1.13.0", "imageio==2.37.0", "matplotlib==3.10.3"]
# Original-Repos, gleicher Stand wie im Dockerfile
EXTERN = [("Open_Duck_Mini", "https://github.com/apirrone/Open_Duck_Mini.git", "b23317a485b3cec7d8417f352478778b3475173c"),
          ("Open_Duck_Playground", "https://github.com/apirrone/Open_Duck_Playground.git", "b9be205ac64488c23504ca42e5ec790337adeec3")]
# Was aus dem Repo in den Arbeitsordner kommt
STUDIO_TEILE = ["momo_zwilling", "playground_momo", "daten", "projekt", "quelle_netze", "fusion_export", "konfig.yaml",
                "momo_massen.yaml", "LICENSE", "NOTICE"]
WEG = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", ".git", "*.bak", "*.tmp")


def lauf(*args, **kw):
    print("+", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], check=True, **kw)


def python_einrichten():
    ziel = os.path.join(RES, "python")
    shutil.rmtree(ziel, ignore_errors=True)
    tmp = os.path.join(ARBEIT, "uv_python")
    shutil.rmtree(tmp, ignore_errors=True)
    lauf("uv", "python", "install", PY_VERSION, "--install-dir", tmp, "--no-bin")
    kandidaten = [d for d in glob.glob(os.path.join(tmp, f"cpython-{PY_VERSION}*")) if os.path.isdir(d) and not os.path.islink(d)]
    if not kandidaten:
        raise SystemExit(f"uv hat kein Python {PY_VERSION} nach {tmp} gelegt: {os.listdir(tmp)}")
    shutil.copytree(sorted(kandidaten)[-1], ziel, symlinks=True)
    exe = os.path.join(ziel, "python.exe") if os.name == "nt" else os.path.join(ziel, "bin", "python3")
    for marke in glob.glob(os.path.join(ziel, "**", "EXTERNALLY-MANAGED"), recursive=True):
        os.remove(marke)                                                   # eigenes Python der App, pip darf hinein
    lauf("uv", "pip", "install", "--python", exe, "--only-binary", ":all:", "--no-cache", *PAKETE)
    # Platz sparen: Tests, Header, Tk, Idle braucht das Studio nicht
    for muster in ("**/site-packages/*/tests", "**/site-packages/*/test", "**/lib/python3*/test", "**/idlelib",
                   "**/tkinter", "**/turtledemo", "include", "**/ensurepip"):
        for p in glob.glob(os.path.join(ziel, muster), recursive=True):
            shutil.rmtree(p, ignore_errors=True)
    for p in glob.glob(os.path.join(ziel, "**", "__pycache__"), recursive=True):
        shutil.rmtree(p, ignore_errors=True)
    lauf(exe, "-c", "import mujoco, onnxruntime, numpy, yaml, trimesh, scipy; print('Python ok, mujoco', mujoco.__version__)")
    return exe


def extern_holen():
    ziel = os.path.join(ARBEIT, "extern")
    os.makedirs(ziel, exist_ok=True)
    for name, url, commit in EXTERN:
        d = os.path.join(ziel, name)
        if not os.path.isdir(os.path.join(d, ".git")):
            lauf("git", "init", "-q", d)
            lauf("git", "-C", d, "remote", "add", "origin", url)
        lauf("git", "-C", d, "fetch", "-q", "--depth", "1", "origin", commit)
        lauf("git", "-C", d, "checkout", "-q", "FETCH_HEAD")
    momo = os.path.join(ziel, "Open_Duck_Playground", "playground", "momo")
    if os.path.islink(momo) or os.path.isfile(momo):
        os.remove(momo)
    shutil.rmtree(momo, ignore_errors=True)
    shutil.copytree(os.path.join(REPO, "playground_momo", "momo"), momo, ignore=WEG)   # Kopie statt Link (Windows)
    return ziel


def modell_bauen(exe, extern):
    ausgabe = os.path.join(ARBEIT, "ausgabe")
    env = dict(os.environ, MOMO_PROJEKT=os.path.join(REPO, "projekt"), MOMO_EXTERN=extern, MOMO_AUSGABE=ausgabe,
               MOMO_MODELL=os.path.join(ausgabe, "modell"), MOMO_STUFEN=os.path.join(REPO, "daten", "training_stufen.yaml"),
               PYTHONPATH=os.pathsep.join([REPO, os.path.join(extern, "Open_Duck_Playground")]), PYTHONUTF8="1",
               PYTHONDONTWRITEBYTECODE="1")
    lauf(exe, "-m", "momo_zwilling.befehl", "bauen", cwd=REPO, env=env)
    return os.path.join(ausgabe, "modell")


def vorlage(extern, modell):
    ziel = os.path.join(RES, "studio")
    shutil.rmtree(ziel, ignore_errors=True)
    os.makedirs(ziel)
    for teil in STUDIO_TEILE:
        q = os.path.join(REPO, teil)
        if os.path.isdir(q):
            shutil.copytree(q, os.path.join(ziel, teil), ignore=WEG)
        elif os.path.exists(q):
            shutil.copy2(q, os.path.join(ziel, teil))
    # aus den Original-Repos nur, was Studio und Modellbau lesen
    odm = os.path.join("Open_Duck_Mini", "mini_bdx", "robots", "open_duck_mini_v2")
    shutil.copytree(os.path.join(extern, odm), os.path.join(ziel, "extern", odm), ignore=WEG)
    for lizenz in ("LICENSE", "README.md"):
        q = os.path.join(extern, "Open_Duck_Mini", lizenz)
        if os.path.exists(q):
            shutil.copy2(q, os.path.join(ziel, "extern", "Open_Duck_Mini", lizenz))
    shutil.copytree(os.path.join(extern, "Open_Duck_Playground"), os.path.join(ziel, "extern", "Open_Duck_Playground"), ignore=WEG)
    shutil.copytree(modell, os.path.join(ziel, "ausgabe", "modell"), ignore=WEG)
    # mitgelieferte Policies (app/policies/<Pfad relativ zu ausgabe/>), z. B. training_kette/stufe7/…/policy.onnx
    pol = os.path.join(APP, "policies")
    if os.path.isdir(pol):
        shutil.copytree(pol, os.path.join(ziel, "ausgabe"), ignore=shutil.ignore_patterns("LIESMICH*", ".DS_Store"),
                        dirs_exist_ok=True)
    groesse = sum(os.path.getsize(os.path.join(w, f)) for w, _, fs in os.walk(ziel) for f in fs)
    print(f"Vorlage Arbeitsordner: {ziel} ({groesse / 1e6:.0f} MB)")


def main():
    os.makedirs(ARBEIT, exist_ok=True)
    exe = python_einrichten()
    extern = extern_holen()
    modell = modell_bauen(exe, extern)
    vorlage(extern, modell)
    print("fertig – weiter mit: cd app && npm ci && npx electron-builder")


if __name__ == "__main__":
    sys.exit(main())
