"""Momo-Dienst für die Unreal-App bauen: ein fertiger Ordner „Dienst“ mit eigenem Python 3.12, MuJoCo und Studio-Vorlage.

    python3 app/build/dienst_bauen.py                    # baut nach app/dist/Dienst, testet ihn danach selbst
    python3 app/build/dienst_bauen.py --ziel <Ordner>    # z. B. <Unreal-Projekt>/Dienst
    python3 app/build/dienst_bauen.py --zip              # zusätzlich app/dist/Momo-Dienst-<system>.zip

Läuft im Repo Momo-Studio (Zweig unreal-app) auf macOS, Windows und Linux, jeweils für das eigene System. Braucht nur
python3 (ab 3.9, nur zum Starten des Skripts), git und Internet. Es installiert nichts ins System: Python kommt als fertiges
Paket (python-build-standalone) in den Ordner, die Bibliotheken mit dessen eigenem pip.

Inhalt des Ordners (so erwartet ihn MomoAppSubsystem, siehe dienst_start.py):
    Dienst/dienst_start.py, start_studio.py, sprache_setzen.py, version.txt
    Dienst/python/      Python 3.12 (Windows: python/python.exe, sonst python/bin/python3) mit mujoco, onnxruntime, …
    Dienst/studio/      Vorlage des Arbeitsordners (Studio-Code, daten/, projekt/, extern/, ausgabe/modell/)
Start durch die App: <Dienst>/python/… <Dienst>/dienst_start.py <port> mit MOMO_DIENST_TOKEN und MOMO_UNREAL_PORT.
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import vorbereiten as V                                                    # noqa: E402  (gleiche Pakete, Repos, Vorlage)

APP, REPO = V.APP, V.REPO
PBS_TAG, PBS_PY = "20241016", "3.12.7"                                     # python-build-standalone, fester Stand
PBS_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/{tag}/"
           "cpython-{py}+{tag}-{triple}-install_only_stripped.tar.gz")


def system():
    s, m = platform.system(), platform.machine().lower()
    arm = m in ("arm64", "aarch64")
    if s == "Darwin":
        return "mac", "aarch64-apple-darwin" if arm else "x86_64-apple-darwin"
    if s == "Windows":
        return "windows", "x86_64-pc-windows-msvc"
    return "linux", "aarch64-unknown-linux-gnu" if arm else "x86_64-unknown-linux-gnu"


def python_einrichten(ziel, triple):
    """Python-Paket laden und auspacken nach <ziel>/python, Bibliotheken mit dessen pip."""
    arbeit = os.path.join(V.ARBEIT, "pbs")
    os.makedirs(arbeit, exist_ok=True)
    url = PBS_URL.format(tag=PBS_TAG, py=PBS_PY, triple=triple)
    archiv = os.path.join(arbeit, os.path.basename(url).replace("+", "_"))
    if not os.path.exists(archiv):
        print("+ laden", url, flush=True)
        urllib.request.urlretrieve(url, archiv + ".tmp")
        os.replace(archiv + ".tmp", archiv)
    py = os.path.join(ziel, "python")
    shutil.rmtree(py, ignore_errors=True)
    with tarfile.open(archiv) as t:                                        # Inhalt liegt im Archiv unter python/
        t.extractall(ziel)
    for w, ds, fs in os.walk(py):                                          # Links auflösen: Unreal kopiert beim Packen nur Dateien
        for f in fs:
            p = os.path.join(w, f)
            if os.path.islink(p):
                q = os.path.realpath(p)
                os.remove(p)
                shutil.copy2(q, p)
    exe = os.path.join(py, "python.exe") if os.name == "nt" else os.path.join(py, "bin", "python3")
    for marke in V.glob.glob(os.path.join(py, "**", "EXTERNALLY-MANAGED"), recursive=True):
        os.remove(marke)
    V.lauf(exe, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--only-binary", ":all:", *V.PAKETE)
    for muster in ("**/site-packages/*/tests", "**/site-packages/*/test", "**/lib/python3*/test", "**/idlelib",
                   "**/tkinter", "**/turtledemo", "include", "**/ensurepip"):
        for p in V.glob.glob(os.path.join(py, muster), recursive=True):
            shutil.rmtree(p, ignore_errors=True)
    for p in V.glob.glob(os.path.join(py, "**", "__pycache__"), recursive=True):
        shutil.rmtree(p, ignore_errors=True)
    V.lauf(exe, "-c", "import mujoco, onnxruntime, numpy, yaml, trimesh, scipy, paramiko; print('Python ok, mujoco', mujoco.__version__)")
    return exe


def selbsttest(ziel, exe):
    """Dienst wie die App starten (Token, freier Port) und /api/app/system abfragen."""
    import json
    import secrets
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = secrets.token_hex(16)
    arbeit = os.path.join(V.ARBEIT, "selbsttest")
    shutil.rmtree(arbeit, ignore_errors=True)
    env = dict(os.environ, MOMO_DIENST_TOKEN=token, MOMO_STUDIO_ORDNER=os.path.join(arbeit, "studio"),
               MOMO_APP_DATEN=os.path.join(arbeit, "appdaten"))
    env.pop("PYTHONPATH", None)
    log = open(os.path.join(V.ARBEIT, "selbsttest.log"), "w", encoding="utf-8")
    p = subprocess.Popen([exe, os.path.join(ziel, "dienst_start.py"), str(port)], env=env, stdout=log, stderr=subprocess.STDOUT, cwd=ziel)
    try:
        frei = urllib.request.Request(f"http://127.0.0.1:{port}/api/app/system")
        mit = urllib.request.Request(f"http://127.0.0.1:{port}/api/app/system", headers={"X-Momo-Token": token})
        for _ in range(150):
            if p.poll() is not None:
                raise SystemExit(f"Dienst beendet (Code {p.returncode}), siehe {log.name}")
            try:
                antwort = json.load(urllib.request.urlopen(mit, timeout=5))
                break
            except OSError:
                time.sleep(2)
        else:
            raise SystemExit(f"Dienst antwortet nicht, siehe {log.name}")
        try:
            urllib.request.urlopen(frei, timeout=5)
            raise SystemExit("Dienst antwortet ohne Token – darf nicht sein")
        except urllib.error.HTTPError as e:
            if e.code != 403:
                raise
        print("Selbsttest ok: Dienst antwortet mit Token, ohne Token 403 –", ", ".join(sorted(antwort)[:6]), flush=True)
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--ziel", default=os.path.join(APP, "dist", "Dienst"), help="Ordner „Dienst“ (wird neu angelegt)")
    a.add_argument("--zip", action="store_true", help="zusätzlich Momo-Dienst-<system>.zip neben den Ordner legen")
    a.add_argument("--ohne-test", action="store_true")
    o = a.parse_args()
    name, triple = system()
    ziel = os.path.abspath(o.ziel)
    if os.path.basename(ziel) != "Dienst":
        raise SystemExit("--ziel muss auf einen Ordner namens „Dienst“ zeigen")
    shutil.rmtree(ziel, ignore_errors=True)
    os.makedirs(ziel)
    os.makedirs(V.ARBEIT, exist_ok=True)
    exe = python_einrichten(ziel, triple)
    extern = V.extern_holen()
    modell = V.modell_bauen(exe, extern)
    V.RES = ziel                                                           # Vorlage direkt nach Dienst/studio
    V.vorlage(extern, modell)
    for f in ("dienst_start.py", "start_studio.py", "sprache_setzen.py"):
        shutil.copy2(os.path.join(APP, f), os.path.join(ziel, f))
    shutil.copy2(os.path.join(REPO, "unreal", "version.txt"), os.path.join(ziel, "version.txt"))
    if not o.ohne_test:
        selbsttest(ziel, exe)
    groesse = sum(os.path.getsize(os.path.join(w, f)) for w, _, fs in os.walk(ziel) for f in fs if not os.path.islink(os.path.join(w, f)))
    print(f"Dienst fertig: {ziel} ({groesse / 1e6:.0f} MB, {name})")
    if o.zip:
        z = shutil.make_archive(os.path.join(os.path.dirname(ziel), f"Momo-Dienst-{name}"), "zip", os.path.dirname(ziel), "Dienst")
        print("Zip:", z)


if __name__ == "__main__":
    main()
