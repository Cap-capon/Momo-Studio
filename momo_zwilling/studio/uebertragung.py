"""Momo-Studio: Dateien zum Trainingsrechner und zurück, ohne rsync (fehlt unter Windows).

Ein tar-Strom über ssh bzw. wsl.exe: hin packt Python, dort entpackt tar (gibt es auf jedem Linux und in WSL); zurück
umgekehrt. Läuft als Auftrag mit lesbarer Ausgabe:
  python -m momo_zwilling.studio.uebertragung hoch <server>              Projektkopie (ohne Ergebnisse) auf den Rechner
  python -m momo_zwilling.studio.uebertragung runter <server> <ordner>   ausgabe/<ordner>/ vom Rechner nach ausgabe/<ordner>/
"""
import fnmatch
import os
import subprocess
import sys
import tarfile

from .. import pfade
from . import fern as F

FENSTERLOS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _befehl(s, fern_befehl):
    """Aufruf, der fern_befehl auf dem Trainingsrechner ausführt (Ein-/Ausgabe als Strom)."""
    if s.get("ssh") == "wsl":
        return ["wsl.exe", "-e", "bash", "-lc", "cd ~ && " + fern_befehl]
    from . import einstellungen as E
    if s.get("app"):
        from . import verbinden as V
        E.ziel_pruefen(s["app"]["adresse"], s["app"].get("benutzer") or "momo", s["app"].get("port") or 22)
        return V.ssh_befehl(s["app"]) + [s["app"]["adresse"], fern_befehl]
    E.ziel_pruefen(s["ssh"])
    return F.SSH + ["--", s["ssh"], fern_befehl]


def _weg(rel):
    rel = rel.replace(os.sep, "/")
    for m in F.AUSSCHLUSS:
        m = m.rstrip("/")
        if fnmatch.fnmatch(rel, m) or fnmatch.fnmatch(rel, m + "/*") or any(fnmatch.fnmatch(t, m) for t in rel.split("/")):
            return True
    return False


def hoch(name):
    s = F._srv(name)
    zw = F._zw(s)
    p = subprocess.Popen(_befehl(s, f"mkdir -p {zw} && tar xzf - -C {zw} && echo fertig"), stdin=subprocess.PIPE,
                         creationflags=FENSTERLOS)
    n = 0
    with tarfile.open(fileobj=p.stdin, mode="w|gz") as t:
        for w, ds, fs in os.walk(pfade.ZWILLING):
            rel_w = os.path.relpath(w, pfade.ZWILLING)
            ds[:] = [d for d in ds if not _weg(os.path.normpath(os.path.join(rel_w, d)))]
            for f in fs:
                rel = os.path.normpath(os.path.join(rel_w, f))
                if _weg(rel):
                    continue
                t.add(os.path.join(w, f), arcname=rel.replace(os.sep, "/"), recursive=False)
                n += 1
                if n % 500 == 0:
                    print(f"{n} Dateien …", flush=True)
    p.stdin.close()
    rc = p.wait()
    print(f"{n} Dateien auf {name} kopiert." if rc == 0 else f"Kopieren fehlgeschlagen (Code {rc}).", flush=True)
    return rc


def runter(name, ordner, ziel=None, dateien=None):
    s = F._srv(name)
    ordner = ordner.strip("/")
    if ".." in ordner.split("/"):
        raise ValueError("Ordner ohne ..")
    ziel = ziel or os.path.join(pfade.AUSGABE, ordner)
    os.makedirs(ziel, exist_ok=True)
    import shlex
    auswahl = " ".join(shlex.quote(d) for d in dateien) if dateien else "."
    p = subprocess.Popen(_befehl(s, f"cd {F._zw(s)}/ausgabe/{ordner} && tar czf - {auswahl}"), stdout=subprocess.PIPE,
                         creationflags=FENSTERLOS)
    n = 0
    with tarfile.open(fileobj=p.stdout, mode="r|gz") as t:
        for m in t:
            if not (m.isfile() or m.isdir()) or m.name.startswith(("/", "..")) or "/../" in m.name:
                continue
            t.extract(m, ziel, filter="data")
            n += m.isfile()
    rc = p.wait()
    print(f"{n} Dateien von {name} geholt nach {ziel}." if rc == 0 else f"Holen fehlgeschlagen (Code {rc}).", flush=True)
    return rc


if __name__ == "__main__":
    art = sys.argv[1]
    sys.exit(hoch(sys.argv[2]) if art == "hoch" else runter(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None))
