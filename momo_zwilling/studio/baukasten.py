"""Momo-Studio: Baukasten für eigene Trainings (Nutzer und Schulkinder stellen eigene Stufen aus festen
Bausteinen zusammen, Sicherheitsgrenzen bleiben gesperrt). Ablage daten/eigene_stufen.yaml, nicht im Lernplan.

Die Grenzen und die Prüfung kommen aus dem Trainer (playground/momo/baukasten.py, Schema in
). Das Studio prüft beim Speichern mit genau diesem Code, der Trainer beim Start
noch einmal. Gestartet wird auf dem Trainingsrechner: Datei hinschicken, dann
MOMO_STUFEN=daten/eigene_stufen.yaml ./momo_zwilling.sh kette <nr> <nr>.
"""
import glob
import json
import os
import re
import shlex
import subprocess

import yaml

from .. import pfade
from . import fern as F
from . import welt as W

DATEI = pfade.daten("eigene_stufen.yaml")


def _trainer():
    try:
        from playground.momo import baukasten as B                      # Kopie von playground_momo/momo im Studio
        return B
    except ImportError:
        return None


def lesen():
    try:
        d = yaml.safe_load(open(DATEI, encoding="utf-8")) or {}
    except OSError:
        d = {}
    return {"art": "eigene_stufen", "stufen": [s for s in (d.get("stufen") or []) if isinstance(s, dict)]}


def _schreiben(d):
    tmp = DATEI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("# Eigene Trainings aus dem Baukasten des Momo-Studios. Prüfung: playground_momo/momo/baukasten.py\n")
        yaml.safe_dump(d, f, allow_unicode=True, sort_keys=False)
    os.replace(tmp, DATEI)


def startstaende():
    """Fertige Policies (Prüfung und Studio-Abnahme bestanden), von denen eine eigene Stufe weitertrainieren darf."""
    aus = []
    for p in sorted(glob.glob(os.path.join(pfade.AUSGABE, "training_kette", "stufe*", "**", "*.onnx"), recursive=True)):
        m = re.search(r"training_kette/(stufe[\d.]+)/", p.replace(os.sep, "/"))
        if not m:
            continue
        try:
            j = json.load(open(p + ".abnahme.json", encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if j.get("fertig") or j.get("bestanden"):
            aus.append({"start": "kette/" + m.group(1), "name": "Stufe " + m.group(1)[5:]})
    return list({a["start"]: a for a in aus}.values())


def daten():
    B = _trainer()
    grenzen = {}
    if B:
        grenzen = dict(viertel=B.VIERTEL_ARTEN, viertel_namen=list(B.VIERTEL), dinge_max=B.DINGE_MAX, schubser=list(B.SCHUBSER),
                       tempo=B.TEMPO, langsam=B.LANGSAM, stillstand=B.STILLSTAND, reibung=B.REIBUNG, weich=B.WEICH,
                       pruefung=B.PRUEF, schritte=B.SCHRITTE, nr_ab=B.NR_AB)
        try:
            dinge = sorted(B._dinge_arten())
        except Exception:                                                # gelaende.py fehlt: Liste aus dem Schema
            dinge = []
    else:
        dinge = []
    dinge = dinge or ["schwelle", "teppich", "kabel", "spielzeug", "bauklotz", "kissen", "stuhl", "tisch", "schrank", "wand",
                      "spiegel", "glas", "rasen", "weg", "pfuetze", "bank", "baum"]
    return dict(stufen=lesen()["stufen"], grenzen=grenzen, pruefung_da=bool(B), starts=startstaende(),
                dinge=[{"art": a, "name": W.ARTEN[a][0] if a in W.ARTEN else a, "trainiert": a in W.TRAINIERT} for a in dinge])


def _pruefen(eigen):
    B = _trainer()
    if not B:
        return []
    try:
        plan = yaml.safe_load(open(os.environ.get("MOMO_STUFEN") or pfade.daten("training_stufen.yaml"), encoding="utf-8"))
        B.ausbauen(eigen, plan, start_pruefen=False)                     # Startstand prüft das Studio selbst (startstaende)
    except B.BaukastenFehler as e:
        return [z.strip() for z in str(e).splitlines()[1:]] or [str(e)]
    return []


def speichern(stufe):
    d = lesen()
    if not isinstance(stufe, dict):
        raise ValueError("Stufe fehlt")
    if stufe.get("start") not in {s["start"] for s in startstaende()}:
        raise ValueError("Bitte einen fertigen Trainingsstand als Start wählen.")
    stufen = [s for s in d["stufen"] if s.get("nr") != stufe.get("nr")] + [stufe]
    neu = {"art": "eigene_stufen", "stufen": sorted(stufen, key=lambda s: s.get("nr", 0))}
    fehler = _pruefen(neu)
    if fehler:
        raise ValueError("Das geht so noch nicht:\n" + "\n".join(fehler))
    _schreiben(neu)
    return dict(ok=True, stufen=neu["stufen"])


def loeschen(nr):
    d = lesen()
    d["stufen"] = [s for s in d["stufen"] if s.get("nr") != nr]
    _schreiben(d)
    return dict(ok=True, stufen=d["stufen"])


# Gleiche Sperren wie fortsetzen.sh auf trainingsrechner : kein Trainingscontainer, keine Warteschlange,
# Unreal zu. Zwei Trainings passen nicht in den Grafikspeicher, und solange Unreal offen ist, wird nicht trainiert (Tom).
_SPERREN = (                                                    # gemeinsamer Prüfbefehl
    'P=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe; '
    'echo CONTAINER=$(docker ps -q | head -1); '
    'echo SITZUNG=$(tmux ls 2>/dev/null | grep -oE "^(momo[^:]*|nacht2|gangbild|tempo_langsam|keilrampe|studio_zusatz|sanft|nachgang)" | head -1); '
    'echo KETTE=$(pgrep -fa "momo_zwilling.sh [k]ette|momo_zwilling.sh [t]rain" | head -1 | cut -c1-60); '
    'echo UNREAL=$([ -x "$P" ] && "$P" -NoProfile -Command "(Get-Process UnrealEditor -ErrorAction SilentlyContinue | Measure-Object).Count" '
    "| tr -d '\\r' | grep -v '^0$' || ([ -x \"$P\" ] || echo UNBEKANNT))"
)


def sperren(s):
    """Grund, warum jetzt nicht gestartet werden darf, sonst None."""
    rc, out, err = F._ssh(s, _SPERREN, timeout=30)
    if rc != 0:
        return "Der Trainingsrechner antwortet nicht: " + (err or out).strip()[-200:]
    w = dict(z.split("=", 1) for z in out.splitlines() if "=" in z)
    if w.get("CONTAINER"):
        return "Auf dem Trainingsrechner läuft schon ein Training. Zwei auf einmal passen nicht in die Grafikkarte. Erst anhalten oder abwarten."
    if w.get("SITZUNG") or w.get("KETTE"):
        return "Auf dem Trainingsrechner wartet schon ein Training in der Reihe. Erst abwarten oder anhalten."
    if w.get("UNREAL") == "UNBEKANNT":
        return "Ich kann nicht prüfen, ob Unreal auf dem Trainingsrechner zu ist. Sicherheitshalber starte ich nicht."
    if w.get("UNREAL"):
        return "Unreal ist auf dem Trainingsrechner offen. Solange Unreal läuft, wird nicht trainiert. Bitte Unreal schließen."
    return None


def starten(name, nr):
    """Datei zum Trainingsrechner schicken und die eigene Stufe als Kette starten (tmux momo-studio-kette, Protokoll ausgabe/kette.log)."""
    d = lesen()
    if not any(s.get("nr") == nr for s in d["stufen"]):
        raise ValueError(f"Eigene Stufe {nr} gibt es nicht")
    fehler = _pruefen(d)
    if fehler:
        raise ValueError("Das geht so noch nicht:\n" + "\n".join(fehler))
    s = F._srv(name)
    sperre = sperren(s)
    if sperre:
        raise ValueError(sperre)
    r = subprocess.run(["scp", "-q", *F.SSH[1:], DATEI, f"{s['ssh']}:{F._zw(s)}/daten/eigene_stufen.yaml"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "Datei ließ sich nicht schicken").strip()[-300:])
    n = shlex.quote(str(nr))
    innen = f"MOMO_STUFEN=daten/eigene_stufen.yaml MOMO_GPU={shlex.quote(s.get('gpu', 'all'))} ./momo_zwilling.sh kette {n} {n} 2>&1 | tee ausgabe/kette.log"
    befehl = (f"cd {F._zw(s)} && chmod +x momo_zwilling.sh && mkdir -p ausgabe && (tmux kill-session -t momo-studio-kette 2>/dev/null; true) && "
              f"tmux new -d -s momo-studio-kette {shlex.quote(innen)} && echo gestartet")
    rc, out, err = F._ssh(s, befehl)
    if rc != 0 or "gestartet" not in out:
        raise RuntimeError((err or out).strip()[-400:] or "Start fehlgeschlagen")
    return dict(ok=True, nr=nr)
