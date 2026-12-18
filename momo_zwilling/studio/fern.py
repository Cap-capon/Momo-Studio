"""Momo-Studio: Training auf einem GPU-Rechner per SSH (Standard: trainingsrechner, Windows-PC mit RTX 4090, Ubuntu in WSL2).

: rsync hin, Start in tmux, Log lesen, Stopp mit
docker stop, Ergebnisse mit rsync zurück. Auf dem Rechner wird nichts installiert außer dem Docker-Image, das
momo_zwilling.sh dort selbst baut. Server stehen in daten/studio_server.json.

Im Studio-Container liegen die SSH-Schlüssel des Macs unter /root/.ssh-host (nur lesbar eingehängt); einrichten() kopiert
sie nach ~/.ssh und setzt „IgnoreUnknown UseKeychain,AddKeysToAgent“ vor die config (macOS-Optionen kennt Linux-ssh nicht).
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import time

from .. import pfade
from .daten import ORDNER, Auftrag

DATEI = pfade.daten("studio_server.json")
VORGABE = []                    # ohne studio_server.json kein fremder Rechner: bei anderen bleibt das Training leer
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "StrictHostKeyChecking=yes"]
AUSSCHLUSS = ["ausgabe/training*", "ausgabe/cache/", "ausgabe/videos/", ".venv*", "__pycache__/", "*.bak", "*.tmp", "ausgabe/kette/", "ausgabe/kette.log",
              ".git/", "mein_studio.env", "eigene/"]
IMAGE = "momo-studio:cuda"


def _fern_ordner(name, vorgabe):
    """Ordner auf dem Trainingsrechner aus der Umgebung (mein_studio.env). Geht in Shell-Befehle, darum streng geprüft."""
    o = os.environ.get(name) or vorgabe
    if not ORDNER.fullmatch(o) or o.startswith("-") or ".." in o.split("/"):
        raise SystemExit(f"{name}: Ordner ungültig (erlaubt: Buchstaben, Ziffern, _ . / -, kein „..“)")
    return o


TRAINING_ORDNER = _fern_ordner("MOMO_TRAINING_ORDNER", "momo-studio")             # Momo-Ordner dort, im Benutzerordner oder absolut
WARTE = _fern_ordner("MOMO_WARTESCHLANGE", "~/momo_warteschlange")                  # eigene Skripte fortsetzen.sh/anhalten.sh, falls vorhanden
STEP = re.compile(r"STEP: (\d+) reward: ([-\d.eE+naninf]+) reward_std: ([-\d.eE+naninf]+)")


def einrichten():
    """SSH-Schlüssel aus /root/.ssh-host übernehmen (nur im Container, nur einmal je Start)."""
    quelle = "/root/.ssh-host"
    ziel = os.path.expanduser("~/.ssh")
    if not os.path.isdir(quelle) or os.path.exists(os.path.join(ziel, ".momo_studio")):
        return
    os.makedirs(ziel, exist_ok=True)
    for n in os.listdir(quelle):
        q = os.path.join(quelle, n)
        if os.path.isfile(q):
            shutil.copyfile(q, os.path.join(ziel, n))
            os.chmod(os.path.join(ziel, n), 0o600)
    cfg = os.path.join(ziel, "config")
    alt = open(cfg, encoding="utf-8").read() if os.path.exists(cfg) else ""
    with open(cfg, "w", encoding="utf-8") as f:
        f.write("IgnoreUnknown UseKeychain,AddKeysToAgent\n" + alt)
    os.chmod(cfg, 0o600)
    open(os.path.join(ziel, ".momo_studio"), "w").close()


_HIER = {}


def _hier():
    """Windows mit Ubuntu in WSL2 und Momo-Ordner dort (so trainiert trainingsrechner): „Dieser Rechner“ ohne SSH, Befehle über wsl.exe.
    Andere Rechner bekommen keinen Eintrag, das Studio bleibt dort leer."""
    if "s" in _HIER:
        return _HIER["s"]
    _HIER["s"] = None
    if os.name == "nt" and shutil.which("wsl.exe"):
        try:
            r = subprocess.run(["wsl.exe", "-e", "bash", "-lc", 'echo "$WSL_DISTRO_NAME"; echo "$HOME"; test -f ' + WARTE + '/fortsetzen.sh && echo skripte'],
                               capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            z = [x for x in r.stdout.split() if x]
            if r.returncode == 0 and len(z) >= 2 and z[1].startswith("/"):   # Ubuntu da; der Momo-Ordner entsteht beim ersten „Vorbereiten“
                _HIER["s"] = {"name": "Dieser Rechner", "ssh": "wsl", "ordner": TRAINING_ORDNER, "karte": "", "gpu": "all",
                              "text": "Ubuntu in WSL2 auf diesem Rechner", "wsl": {"distro": z[0], "home": z[1]},
                              "skripte": "skripte" in z[2:]}
        except (OSError, subprocess.SubprocessError):
            pass
    return _HIER["s"]


def _app_rechner():
    """In den Einstellungen verbundene Trainingsrechner (eigener Schlüssel der App, strenge Host-Prüfung)."""
    try:
        from . import einstellungen as E
        d = E.lesen()
    except (OSError, ValueError):
        return []
    return [{"name": t["name"], "ssh": t["adresse"], "ordner": TRAINING_ORDNER, "karte": t.get("karte", ""), "gpu": "all",
             "text": "verbunden in den Einstellungen", "app": t} for t in d.get("trainingsrechner", [])]


def server():
    try:
        liste = json.load(open(DATEI, encoding="utf-8"))
    except (OSError, ValueError):
        liste = list(VORGABE)
    liste = [s for s in liste if s.get("name") != "trainingsrechner"]       # Beispiel-Eintrag der Vorlage, kein echter Rechner
    h = _hier()
    namen = {s["name"] for s in liste}
    return ([h] if h else []) + liste + [s for s in _app_rechner() if s["name"] not in namen]


def _srv(name):
    for s in server():
        if s["name"] == name:
            if not s.get("app"):                                      # Ziel und Ordner vor ssh/rsync prüfen
                from . import daten as D
                D.server_pruefen([dict((k, v) for k, v in s.items() if k not in ("wsl", "skripte"))])
            return s
    raise ValueError(f"Server {name} ist nicht eingetragen (daten/studio_server.json)")


def _ssh(s, befehl, timeout=25):
    if s.get("ssh") == "wsl":                                         # dieser Rechner: Ubuntu in WSL2 direkt
        r = subprocess.run(["wsl.exe", "-e", "bash", "-lc", "cd ~ && " + befehl], capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, r.stdout, r.stderr
    if s.get("app"):                                                  # in den Einstellungen verbunden: Schlüssel der App
        from . import verbinden as V
        r = subprocess.run(V.ssh_befehl(s["app"]) + [s["app"]["adresse"], befehl], capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, r.stdout, r.stderr
    if not shutil.which("ssh"):
        raise RuntimeError("ssh fehlt im Studio-Container – Image neu bauen: ./momo_zwilling.sh image")
    from . import einstellungen as E
    E.ziel_pruefen(s["ssh"])                                          # Eintrag aus studio_server.json ebenso prüfen
    r = subprocess.run(SSH + ["--", s["ssh"], befehl], capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def _zw(s):
    return s.get("studio_ordner") or f"{s.get('ordner') or TRAINING_ORDNER}/09_code/zwilling"


def test(name):
    s = _srv(name)
    befehl = ("echo verbunden; (nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu --format=csv,noheader,nounits "
              "2>/dev/null || /usr/lib/wsl/lib/nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu "
              "--format=csv,noheader,nounits) 2>/dev/null; echo ---; docker --version 2>&1; echo ---; "
              f"docker image inspect {IMAGE} --format '{{{{.Created}}}}' 2>/dev/null; echo ---; tmux ls 2>/dev/null")
    try:
        rc, out, err = _ssh(s, befehl)
    except subprocess.TimeoutExpired:
        return dict(ok=False, fehler="keine Antwort (Rechner aus, Standby, Ubuntu nicht gestartet?)")
    except RuntimeError as e:
        return dict(ok=False, fehler=str(e))
    if rc != 0 or "verbunden" not in out:
        return dict(ok=False, fehler=(err or out).strip()[-400:] or f"ssh Fehler {rc}")
    teile = out.split("---")
    karten = []
    for z in teile[0].splitlines()[1:]:
        f = [x.strip() for x in z.split(",")]
        if len(f) == 4:
            karten.append(dict(name=f[0], speicher_mb=_zahl(f[1]), belegt_mb=_zahl(f[2]), last=_zahl(f[3])))
    return dict(ok=True, karten=karten, docker=teile[1].strip() if len(teile) > 1 else "",
                image=teile[2].strip() if len(teile) > 2 else "", tmux=teile[3].strip() if len(teile) > 3 else "")


def _zahl(x):
    try:
        return float(x)
    except ValueError:
        return None


def vorbereiten(name):
    """Projektkopie auf den Server (rsync, ohne Trainingsergebnisse, Videos, Zwischenspeicher)."""
    s = _srv(name)
    if s.get("ssh") == "wsl" or s.get("app") or not shutil.which("rsync"):   # Windows/WSL/App-Schlüssel: tar-Strom statt rsync
        import sys
        return Auftrag(f"Vorbereiten {name}", [sys.executable, "-m", "momo_zwilling.studio.uebertragung", "hoch", name],
                       cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    ziel = f"{s['ssh']}:{_zw(s)}/"
    aus = sum((["--exclude", a] for a in AUSSCHLUSS), [])
    skript = (f"{shlex.join(SSH + [s['ssh'], 'mkdir -p ' + _zw(s)])} && "
              f"rsync -az --delete --stats -e {shlex.quote(' '.join(SSH))} {' '.join(shlex.quote(a) for a in aus)} "
              f"{shlex.quote(pfade.ZWILLING + '/')} {shlex.quote(ziel)} && echo 'Kopie fertig.'")
    return Auftrag(f"Vorbereiten {name}", ["bash", "-c", skript])


def laeuft(name):
    s = _srv(name)
    rc, out, _ = _ssh(s, f"docker ps -q --filter ancestor={IMAGE}")
    return rc == 0 and bool(out.strip())


def grafikspeicher(name):
    """(belegt, gesamt) in GB auf dem Trainingsrechner, None ohne Antwort. Unter WSL zählt nvidia-smi nur Linux-Prozesse, also
    genau das Training, nicht das Studio unter Windows."""
    rc, out, _ = _ssh(_srv(name), "PATH=$PATH:/usr/lib/wsl/lib nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader,nounits")
    try:
        belegt, gesamt = (float(x) / 1024 for x in out.strip().splitlines()[0].split(","))
        return (belegt, gesamt) if rc == 0 else None
    except (ValueError, IndexError):
        return None


def start(name, schritte, fortsetzen=False):
    s = _srv(name)
    schritte = int(schritte)
    if not 1_000_000 <= schritte <= 2_000_000_000:
        raise ValueError("Schritte zwischen 1 Mio. und 2 Mrd.")
    if laeuft(name):
        raise ValueError("Auf dem Server läuft schon ein Training. Erst anhalten oder abwarten.")
    marke = time.strftime("%Y%m%d_%H%M%S")
    env = f"MOMO_SCHRITTE={schritte} MOMO_GPU={shlex.quote(s.get('gpu', 'all'))} MOMO_NAME=momo-studio-training"
    if fortsetzen:
        ck = letzter_checkpoint(name)
        if not ck:
            raise ValueError("kein Zwischenstand auf dem Server zum Fortsetzen")
        env += f" MOMO_FORTSETZEN=/zwilling/{ck}"
    log = f"ausgabe/training_{marke}.log"
    innen = f"{env} ./momo_zwilling.sh training 2>&1 | tee {log}"
    befehl = f"cd {_zw(s)} && tmux new -d -s momo-studio-{marke} {shlex.quote(innen)} && echo gestartet"
    rc, out, err = _ssh(s, befehl)
    if rc != 0 or "gestartet" not in out:
        raise RuntimeError((err or out).strip()[-400:] or "Start fehlgeschlagen")
    return dict(log=log, sitzung=f"momo-studio-{marke}", fortsetzen=fortsetzen)


def letzter_checkpoint(name):
    """Neuester Zwischenstand (Ordner) relativ zu 09_code/zwilling, z. B. ausgabe/training/<lauf>/<datum>_<schritt>."""
    s = _srv(name)
    rc, out, _ = _ssh(s, f"cd {_zw(s)} && ls -dt ausgabe/training/*/*_[0-9]*/ 2>/dev/null | head -1")
    return out.strip().rstrip("/") or None


def status(name):
    """Läuft es? Neuestes Log, Lernkurve (alle STEP-Zeilen), letzte Zeilen, Zwischenstände, Auslastung."""
    s = _srv(name)
    befehl = (f"cd {_zw(s)} 2>/dev/null || exit 3; echo LAEUFT=$(docker ps -q --filter ancestor={IMAGE} | head -1); "
              "L=$(ls -t ausgabe/training*.log 2>/dev/null | head -1); echo LOG=$L; "
              "[ -n \"$L\" ] && { echo ===KURVE; grep -a 'STEP:' $L; echo ===ENDE; tail -n 25 $L; }; echo ===ONNX; "
              "ls -t ausgabe/training/*/*.onnx 2>/dev/null | head -60; echo ===GPU; "
              "(nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits 2>/dev/null || "
              "/usr/lib/wsl/lib/nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader,nounits) 2>/dev/null")
    try:
        rc, out, err = _ssh(s, befehl, timeout=30)
    except subprocess.TimeoutExpired:
        return dict(ok=False, fehler="keine Antwort vom Server")
    except RuntimeError as e:
        return dict(ok=False, fehler=str(e))
    if rc == 3:
        return dict(ok=True, laeuft=False, log=None, kurve=[], ende=[], onnx=[], hinweis="Noch nicht vorbereitet")
    if rc != 0:
        return dict(ok=False, fehler=(err or out).strip()[-400:])
    teil = lambda a, b: out.split(a, 1)[1].split(b, 1)[0] if a in out else ""
    kurve = []
    for z in teil("===KURVE", "===ENDE").splitlines():
        m = STEP.search(z)
        if m:
            kurve.append([int(m.group(1)), _zahl(m.group(2)), _zahl(m.group(3))])
    onnx = []
    for z in teil("===ONNX", "===GPU").split():
        m = re.search(r"_(\d+)\.onnx$", z)
        onnx.append(dict(pfad=z, schritt=int(m.group(1)) if m else None))
    gpu = teil("===GPU", "\x00").strip().split(",")
    log = re.search(r"LOG=(\S*)", out)
    return dict(ok=True, laeuft=bool(re.search(r"LAEUFT=\S+", out)), log=log.group(1) if log else None, kurve=kurve,
                ende=teil("===ENDE", "===ONNX").strip().splitlines()[-25:], onnx=onnx,
                last=_zahl(gpu[0].strip()) if gpu and gpu[0].strip() else None,
                speicher_mb=_zahl(gpu[1].strip()) if len(gpu) > 1 else None)


def stopp(name):
    s = _srv(name)
    rc, out, err = _ssh(s, f"docker ps -q --filter ancestor={IMAGE} | xargs -r docker stop", timeout=60)
    if rc != 0:
        raise RuntimeError((err or out).strip()[-300:])
    return dict(gestoppt=bool(out.strip()))


def holen(name):
    """Alle Ergebnisse (Zwischenstände, ONNX) nach ausgabe/training_<server>/ holen."""
    s = _srv(name)
    ziel = pfade.aus(f"training_{name}", ".")
    skript = (f"rsync -az --stats -e {shlex.quote(' '.join(SSH))} {shlex.quote(s['ssh'] + ':' + _zw(s) + '/ausgabe/training/')} "
              f"{shlex.quote(os.path.dirname(ziel) + '/')} && echo 'Ergebnisse geholt.'")
    return Auftrag(f"Holen {name}", ["bash", "-c", skript])


def zwischenstand(name, pfad=None):
    """Eine Policy (ONNX) vom Server holen – die neueste oder die angegebene – und den lokalen Pfad (rel. ausgabe/) liefern."""
    s = _srv(name)
    if not pfad:
        st = status(name)
        if not st.get("ok") or not st.get("onnx"):
            raise ValueError("noch kein Zwischenstand auf dem Server")
        pfad = max(st["onnx"], key=lambda o: o["schritt"] or -1)["pfad"]          # weitester Stand, nicht die jüngste Datei
    if not re.fullmatch(r"ausgabe/training/[\w.\-]+/[\w.\-]+\.onnx", pfad):
        raise ValueError("ungültiger Pfad")
    lokal_rel = os.path.join(f"training_{name}", *pfad.split("/")[2:])
    lokal = pfade.aus(lokal_rel)
    r = subprocess.run(["rsync", "-az", "-e", " ".join(SSH), f"{s['ssh']}:{_zw(s)}/{pfad}", lokal], capture_output=True,
                       text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:] or "rsync fehlgeschlagen")
    return lokal_rel


def skript(name, art):
    """Toms Warteschlange auf trainingsrechner (~/momo_warteschlange/fortsetzen.sh bzw. anhalten.sh) aus dem Studio starten. Die Skripte
    prüfen selbst, ob schon etwas läuft. Nur für „Dieser Rechner“ mit diesen Skripten."""
    s = _srv(name)
    if art not in ("fortsetzen", "anhalten") or not s.get("skripte"):
        raise ValueError("Auf diesem Rechner gibt es keine Trainings-Warteschlange")
    rc, out, err = _ssh(s, f"bash {WARTE}/{art}.sh 2>&1", timeout=300)
    return dict(ok=rc == 0 and "Abbruch" not in out, text=(out or err).strip()[-1500:])


def kette_start(name, von=2, bis=10, auslassen=False):
    """Trainingskette auf dem Server starten (tmux-Sitzung momo-studio-kette, Protokoll ausgabe/kette.log)."""
    s = _srv(name)
    von, bis = float(von), float(bis)
    if not 2 <= von <= bis <= 100:
        raise ValueError("Stufen zwischen 2 und 100")
    von, bis = (int(x) if x == int(x) else x for x in (von, bis))
    if laeuft(name):
        raise ValueError("Auf dem Server läuft schon ein Training. Erst anhalten oder abwarten.")
    aus = "MOMO_KETTE_BESTANDENE_AUSLASSEN=1 " if auslassen else ""
    innen = f"{aus}MOMO_GPU={shlex.quote(s.get('gpu', 'all'))} ./momo_zwilling.sh kette {von} {bis} 2>&1 | tee ausgabe/kette.log"
    befehl = (f"cd {_zw(s)} && chmod +x momo_zwilling.sh && mkdir -p ausgabe && (tmux kill-session -t momo-studio-kette 2>/dev/null; true) && "
              f"tmux new -d -s momo-studio-kette {shlex.quote(innen)} && echo gestartet")
    rc, out, err = _ssh(s, befehl)
    if rc != 0 or "gestartet" not in out:
        raise RuntimeError((err or out).strip()[-400:] or "Start fehlgeschlagen")
    return dict(sitzung="momo-studio-kette", von=von, bis=bis)


def kette_anhalten(name):
    """Lernplan anhalten, ohne etwas zu verlieren: laufende Stufe als „angehalten“ merken, dann Kette und Container
    beenden. Die Zwischenstände bleiben liegen; beim Fortsetzen setzt die Stufe auf ihrem letzten Stand auf (kette.py)."""
    s = _srv(name)
    merken = ("import json,os,time; p='ausgabe/kette/stand.json'; d=json.load(open(p)) if os.path.exists(p) else {'stufen':{}}; "
              "l=[k for k,v in d['stufen'].items() if v.get('zustand')=='laeuft']; "
              "[d['stufen'][k].update(zustand='angehalten', angehalten=time.strftime('%Y-%m-%d %H:%M:%S')) for k in l]; "
              "json.dump(d,open(p+'.tmp','w'),ensure_ascii=False,indent=1); os.replace(p+'.tmp',p); print('stufe', *l)")
    befehl = (f"cd {_zw(s)} && python3 -c {shlex.quote(merken)} && (tmux kill-session -t momo-studio-kette 2>/dev/null; true) && "
              f"(docker ps -q --filter ancestor={IMAGE} | xargs -r docker stop -t 90 >/dev/null; true) && echo angehalten")
    rc, out, err = _ssh(s, befehl, timeout=150)
    if rc != 0 or "angehalten" not in out:
        raise RuntimeError((err or out).strip()[-400:] or "Anhalten fehlgeschlagen")
    stufen = (re.search(r"stufe (.*)", out) or [None, ""])[1].split()
    return dict(angehalten=stufen)


def kette_fortsetzen(name, bis=100):
    """Angehaltene Stufe ab ihrem letzten Zwischenstand weiter trainieren, danach die folgenden Stufen."""
    st = kette_stand(name)
    if not st.get("ok"):
        raise RuntimeError(st.get("fehler") or "Trainingsrechner nicht erreichbar")
    offen = sorted((float(k) for k, v in st["stufen"].items() if v.get("zustand") == "angehalten"))
    if not offen:
        raise ValueError("Es gibt keine angehaltene Stufe. Zum Starten „Lernplan starten“ nehmen.")
    return kette_start(name, von=offen[0], bis=bis, auslassen=True)


def kette_stand(name):
    """Stand der Kette vom Server: ausgabe/kette/stand.json und die letzten Zeilen von ausgabe/kette.log."""
    s = _srv(name)
    try:
        rc, out, err = _ssh(s, f"cd {_zw(s)} 2>/dev/null && (cat ausgabe/kette/stand.json 2>/dev/null || echo '{{}}') && echo ===ENDE=== && "
                               f"(tail -n 400 ausgabe/kette.log 2>/dev/null | grep -aE 'STEP|Stufe|Kette|Error|Fehler' | tail -n 12); "
                               f"echo ===LAEUFT=== ; tmux has-session -t momo-studio-kette 2>/dev/null && echo ja; echo ===SCHRITTE===; "
                               f"for d in ausgabe/kette/stufe*; do [ -d \"$d\" ] || continue; "
                               f"n=$(ls -1 \"$d\" | grep -E '_[0-9]+$' | sed 's/.*_//' | sort -n | tail -1); echo \"${{d##*/stufe}} ${{n:-0}}\"; done; "
                               # nach Pause und Fortsetzen zählt der neue Ordner ab 0; schon gelernt steht in ~/momo_warteschlange/laufend_<nr>.txt
                               f"echo ===LAUFEND===; for f in {WARTE}/laufend_*.txt; do [ -f \"$f\" ] && echo \"$(basename $f .txt | sed s/laufend_//) $(cat $f)\"; done; "
                               f"echo pause $(cat {WARTE}/fortsetzen_ab.txt 2>/dev/null); "
                               f"echo ===HAUPT===; tmux has-session -t stufe30 2>/dev/null && echo sitzung; "
                               f"tail -n 8 {WARTE}/stufe30.log 2>/dev/null; echo ===BERICHT===; "
                               f"cat ausgabe/kette/pruefbericht_stufe30.json 2>/dev/null")
    except (subprocess.TimeoutExpired, RuntimeError) as e:
        return dict(ok=False, fehler=str(e) or "keine Antwort vom Server")
    if rc != 0 and "===ENDE===" not in out:
        return dict(ok=False, fehler=(err or out).strip()[-300:] or "keine Antwort vom Server")
    kopf, rest = out.split("===ENDE===", 1)
    zeilen, laeuft_ = rest.split("===LAEUFT===", 1) if "===LAEUFT===" in rest else (rest, "")
    laeuft_, schritte_ = laeuft_.split("===SCHRITTE===", 1) if "===SCHRITTE===" in laeuft_ else (laeuft_, "")
    schritte_, haupt_ = schritte_.split("===HAUPT===", 1) if "===HAUPT===" in schritte_ else (schritte_, "")
    schritte_, laufend_ = schritte_.split("===LAUFEND===", 1) if "===LAUFEND===" in schritte_ else (schritte_, "")
    haupt_, bericht_ = haupt_.split("===BERICHT===", 1) if "===BERICHT===" in haupt_ else (haupt_, "")
    haupt_zeilen = [z for z in haupt_.strip().splitlines() if z.strip()]
    haupt_sitzung = bool(haupt_zeilen) and haupt_zeilen[0] == "sitzung"
    try:
        bericht = json.loads(bericht_.strip()) if bericht_.strip() else None
    except ValueError:
        bericht = None
    gelernt = {}
    for z in schritte_.split("\n"):
        t = z.split()
        if len(t) == 2 and t[1].isdigit() and "_" not in t[0]:      # ohne _teil, _absturz, _oom
            gelernt[t[0]] = int(t[1])
    try:
        stand = json.loads(kopf.strip() or "{}")
    except ValueError:
        stand = {}
    for z in laufend_.split("\n"):                              # Fortsetzung: gelernt und Ziel auf die ganze Stufe beziehen
        t_ = z.split()
        if len(t_) == 4 and t_[0] == "pause" and t_[3].isdigit() and t_[1] in (stand.get("stufen") or {}) and not haupt_sitzung:
            # mit anhalten.sh gesichert (~/momo_warteschlange/fortsetzen_ab.txt „<nr> <ordner> <schritte>“): Pause mit Stand anzeigen
            s = stand["stufen"][t_[1]]
            gelernt[t_[1]] = int(t_[3])
            if s.get("zustand") in ("laeuft", "fehler"):
                s["zustand"] = "angehalten"
        elif len(t_) == 2 and t_[1].isdigit() and int(t_[1]) > 0 and t_[0] in (stand.get("stufen") or {}):
            schon, s = int(t_[1]), stand["stufen"][t_[0]]
            gelernt[t_[0]] = schon + gelernt.get(t_[0], 0)
            if s.get("schritte"):
                s["schritte"] = schon + int(s["schritte"])
    return dict(ok=True, stufen=stand.get("stufen", {}), zeit=stand.get("zeit"), laeuft="ja" in laeuft_ or haupt_sitzung, gelernt=gelernt,
                ende=[z for z in zeilen.strip().splitlines() if z.strip()], haupt_sitzung=haupt_sitzung,
                haupt_log=haupt_zeilen[1:] if haupt_sitzung else haupt_zeilen, pruefbericht=bericht)


def policies_holen(name="trainingsrechner", timeout=120):
    """Je Stufe der Kette die neueste Policy mit ihren Prüf- und Abnahmedateien (<onnx>.sanft.json, <onnx>.abnahme.json)
    und stand.json vom Server nach ausgabe/training_kette/ holen, ohne Zwischenstände. Das Studio listet Policies bei jeder
    Anfrage neu, neue erscheinen also ohne Neustart. → (ok, Text)"""
    s = _srv(name)
    ziel = os.path.join(pfade.AUSGABE, "training_kette")
    os.makedirs(ziel, exist_ok=True)
    # nur Stufen, deren Training fertig ist (bestanden oder durchgefallen); laufende liefern sonst jeden Zwischenstand
    liste = ("cd " + _zw(s) + "/ausgabe/kette && python3 -c \"import json,glob,os; st=json.load(open('stand.json'))['stufen']; "
             "[print(n + '\\n' + '\\n'.join(glob.glob(glob.escape(n) + '.*.json'))) for k, v in st.items() if v.get('zustand') in ('bestanden', 'durchgefallen') "
             "for n in sorted(glob.glob('stufe' + k + '/*.onnx'), key=os.path.getmtime)[-1:]]; print('stand.json')\"")
    rc, aus, err = _ssh(s, liste, timeout=30)
    if rc != 0:
        return False, err.strip()[-300:]
    if s.get("ssh") == "wsl":                                         # aus WSL über die Freigabe \\wsl.localhost kopieren
        w = s["wsl"]
        quelle = "\\\\wsl.localhost\\" + w["distro"] + (w["home"] + "/" + _zw(s) + "/ausgabe/kette/").replace("/", "\\")
        n = 0
        for rel in [z.strip() for z in aus.splitlines() if z.strip()]:
            q, z = quelle + rel.replace("/", "\\"), os.path.join(ziel, rel)
            try:
                if not os.path.exists(z) or os.path.getmtime(z) < os.path.getmtime(q):
                    os.makedirs(os.path.dirname(z), exist_ok=True)
                    shutil.copy2(q, z)
                    n += 1
            except OSError as e:
                return False, str(e)[-300:]
        return True, f"{n} Dateien neu"
    if s.get("app") or not shutil.which("rsync"):                       # ohne rsync: dieselben Dateien als tar-Strom
        from . import uebertragung as U
        dateien = [z.strip() for z in aus.splitlines() if z.strip()]
        ok = U.runter(name, "kette", ziel, dateien) == 0
        return ok, f"{len(dateien)} Dateien" if ok else "Holen fehlgeschlagen"
    r = subprocess.run(["rsync", "-az", "-e", " ".join(SSH), "--files-from=-", f"{s['ssh']}:{_zw(s)}/ausgabe/kette/", ziel + "/"],
                       input=aus, capture_output=True, text=True, timeout=timeout)
    return r.returncode == 0, (r.stderr or f"{len(aus.split())} Dateien").strip()[-300:]


def kette_holen(name):
    """Ergebnisse der Kette holen: ausgabe/kette/ vom Server nach ausgabe/training_kette/ (erscheinen im Studio als Policies)."""
    s = _srv(name)
    ziel = os.path.join(pfade.AUSGABE, "training_kette")
    os.makedirs(ziel, exist_ok=True)
    if s.get("ssh") == "wsl" or s.get("app") or not shutil.which("rsync"):
        import sys
        return Auftrag(f"Lernplan holen {name}", [sys.executable, "-m", "momo_zwilling.studio.uebertragung", "runter", name, "kette", ziel],
                       cwd=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    skript = (f"rsync -az --stats -e {shlex.quote(' '.join(SSH))} {shlex.quote(s['ssh'] + ':' + _zw(s) + '/ausgabe/kette/')} {shlex.quote(ziel + '/')} "
              f"&& cp {shlex.quote(os.path.join(ziel, 'stand.json'))} {shlex.quote(os.path.join(pfade.AUSGABE, 'kette_stand_' + name + '.json'))} && echo 'Geholt.'")
    return Auftrag(f"Lernplan holen {name}", ["bash", "-c", skript])


# ---- Gesamtverlauf über alle Läufe ----
# Schritte kommen aus den Zwischenständen (Ordner <datum>_<zeit>_<schritte>, bleiben auch nach neuem Kettenlauf liegen),
# die Lernkurven aus den Protokollen (STEP-Zeilen). Derselbe Befehl läuft auf dem Server oder, als Ersatz, hier auf dem Mac.
_GESAMT_BEFEHL = (
    "echo ===ORDNER; find ausgabe -maxdepth 4 \\( -name '20[0-9][0-9]_[0-9][0-9]_[0-9][0-9]_[0-9]*_[0-9]*' -o -name '20[0-9][0-9]_[0-9][0-9]_[0-9][0-9]_[0-9]*_[0-9]*.onnx' \\) "
    "! -path '*warmstart*' ! -path 'ausgabe/cache/*' ! -path '*probe*' 2>/dev/null; echo ===LOGS; "
    "for f in ausgabe/training_*.log ausgabe/kette*.log; do [ -f \"$f\" ] || continue; echo \"###DATEI $f\"; "
    "grep -a -E 'STEP:|^=== Stufe' \"$f\"; done; echo ===FERTIG")
_CK = re.compile(r"(\d{4})_(\d{2})_(\d{2})_(\d{2})(\d{2})(\d{2})_(\d+)$")
_STUFE = re.compile(r"stufe(\d+(?:\.\d+)?)")


def _zeit(j, mo, t, h, mi, s=0):
    return time.mktime((int(j), int(mo), int(t), int(h), int(mi), int(s), 0, 0, -1))


def _gesamt_auswerten(out):
    teil = lambda a, b: out.split(a, 1)[1].split(b, 1)[0] if a in out else ""
    laeufe = {}
    for z in teil("===ORDNER", "===LOGS").split():
        m = _CK.search(z[:-5] if z.endswith(".onnx") else z)
        if not m:
            continue
        ordner = z.rsplit("/", 1)[0]
        t, n = _zeit(*m.groups()[:6]), int(m.group(7))
        l = laeufe.setdefault(ordner, dict(ordner=ordner, schritte=0, start=t, ende=t, kurve=[]))
        l["schritte"], l["start"], l["ende"] = max(l["schritte"], n), min(l["start"], t), max(l["ende"], t)
    for l in laeufe.values():
        s = _STUFE.search(l["ordner"].split("/", 1)[-1])
        l["stufe"] = float(s.group(1)) if s else 1.0
        l["einzeln"] = not s

    # Protokolle in Stücke zerlegen: Einzelläufe (training_<marke>.log) und Kettenstufen (=== Stufe N: …)
    stuecke = []
    for block in teil("===LOGS", "===FERTIG").split("###DATEI ")[1:]:
        zeilen = block.splitlines()
        datei, rest = zeilen[0].strip(), zeilen[1:]
        mk = re.search(r"training_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})\.log$", datei)
        akt = dict(datei=datei, stufe=None if mk else 0, marke=_zeit(*mk.groups()) if mk else None, kurve=[])
        stuecke.append(akt)
        for z in rest:
            h = re.match(r"=== Stufe (\d+(?:\.\d+)?)", z)
            if h:
                akt = dict(datei=datei, stufe=float(h.group(1)), marke=None, kurve=[])
                stuecke.append(akt)
                continue
            m = STEP.search(z)
            if m and _zahl(m.group(2)) is not None:
                akt["kurve"].append([int(m.group(1)), _zahl(m.group(2)), _zahl(m.group(3))])
    stuecke = [s for s in stuecke if s["kurve"]]

    # Stücke den Ordnern zuordnen; ohne passenden Ordner (läuft gerade, noch kein Zwischenstand) wird das Stück ein eigener Lauf
    for s in stuecke:
        ziel = None
        if s["marke"] is not None:                                   # Einzellauf: erster Zwischenstand bis 90 min nach dem Start
            kand = [l for l in laeufe.values() if l["einzeln"] and not l["kurve"] and 0 <= l["start"] - s["marke"] <= 5400]
            ziel = min(kand, key=lambda l: l["start"] - s["marke"]) if kand else None
        elif s["stufe"]:                                             # Kettenstufe: der aktuelle Ordner stufe<N>
            nr = s["stufe"]
            namen = {f"stufe{nr:g}", f"stufe{int(nr)}" if nr == int(nr) else ""}
            kand = [l for l in laeufe.values() if l["ordner"].rsplit("/", 1)[-1] in namen and not l["kurve"]]
            ziel = kand[0] if kand else None
        if ziel is None:
            ziel = dict(ordner=s["datei"] + (f"#stufe{s['stufe']:g}" if s["stufe"] else ""), schritte=0, start=s["marke"] or 0,
                        ende=s["marke"] or 0, kurve=[], stufe=s["stufe"] or 1.0, einzeln=not s["stufe"], laeuft_evtl=True)
            laeufe[ziel["ordner"]] = ziel
        ziel["kurve"] = s["kurve"]
        ziel["schritte"] = max(ziel["schritte"], s["kurve"][-1][0])

    liste = sorted(laeufe.values(), key=lambda l: (l["start"] or 9e9))
    for l in liste:
        k = [p for p in l["kurve"] if p[1] is not None]
        l["beste"] = max((p[1] for p in k), default=None)
        l["letzte"] = k[-1][1] if k else None
        l["dauer_s"] = max(0, l["ende"] - l["start"]) if l["start"] else 0
    return liste


def gesamt(name):
    """Alle Läufe auf dem Server (Einzelläufe und Lernplan-Stufen) mit Schritten und Lernkurve; ohne Server: Kopien hier."""
    quelle, fehler = name, None
    try:
        s = _srv(name)
        rc, out, err = _ssh(s, f"cd {_zw(s)} 2>/dev/null || exit 3; " + _GESAMT_BEFEHL, timeout=40)
        if rc != 0 or "===FERTIG" not in out:
            raise RuntimeError((err or out).strip()[-300:] or f"ssh Fehler {rc}")
    except (subprocess.TimeoutExpired, RuntimeError, ValueError) as e:
        fehler = str(e) or "keine Antwort vom Server"
        r = subprocess.run(["bash", "-c", _GESAMT_BEFEHL], cwd=pfade.ZWILLING, capture_output=True, text=True, timeout=40)
        out, quelle = r.stdout, "Mac"
    laeufe = _gesamt_auswerten(out)
    beste = max((l["beste"] for l in laeufe if l["beste"] is not None), default=None)
    return dict(ok=True, quelle=quelle, fehler=fehler, laeufe=laeufe, schritte=sum(l["schritte"] for l in laeufe),
                dauer_s=sum(l["dauer_s"] for l in laeufe), beste=beste)
