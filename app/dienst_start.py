"""Momo-Dienst für die Unreal-App „Momo Studio“: Arbeitsordner einrichten und den Studio-Server ohne Browser-Oberfläche starten.

Die Unreal-App (MomoApp-Subsystem) startet dieses Skript mit dem mitgelieferten Python:
    <Dienst>/python/python(.exe) <Dienst>/dienst_start.py <port>
und setzt vorher MOMO_DIENST_TOKEN (Zufall je Start). Der Dienst hört nur auf 127.0.0.1 und verlangt das Token für /api/.

Aufbau des Dienst-Ordners im Paket (neben der Unreal-App):
    Dienst/dienst_start.py, Dienst/start_studio.py, Dienst/version.txt
    Dienst/python/   mitgeliefertes Python 3.12 (app/build/vorbereiten.py)
    Dienst/studio/   Vorlage des Arbeitsordners (Studio-Code, daten/, projekt/, extern/, ausgabe/modell/)

Arbeitsordner wie in App 0.2.0 (main.js): <Dokumente>/Momo Studio, bei neuer Version wird der Programmteil ersetzt, was der
Nutzer erzeugt hat (Welt, Trainingsrechner, eigene Stufen, Policies, Ergebnisse) bleibt. MOMO_ARBEITSORDNER (oder das ältere
MOMO_STUDIO_ORDNER) setzt einen anderen, z. B. auf D:, wenn auf C: nichts liegen soll.

Der Dienst lebt nie länger als die App: Er beobachtet seinen Elternprozess (MOMO_ELTERN_PID, sonst den Aufrufer) und beendet sich
samt allen Kindprozessen (Bauen, Training, Prüfen), sobald die App weg ist, auch wenn sie hart beendet oder abgestürzt ist.
"""
import os
import platform
import secrets
import shutil
import signal
import sys
import threading
import time

HIER = os.path.dirname(os.path.abspath(__file__))
VORLAGE = os.path.join(HIER, "studio")
PROGRAMMTEIL = ["momo_zwilling", "playground_momo", "extern", "projekt", "quelle_netze", "fusion_export",
                "konfig.yaml", "momo_massen.yaml", "LICENSE", "NOTICE", os.path.join("ausgabe", "modell")]
NUTZERDATEIEN = [os.path.join("daten", n) for n in ("studio_welt.json", "studio_server.json", "eigene_stufen.yaml",
                                                                   "momo_gelenke.json")]


_JOB = None


def dokumente():
    if platform.system() == "Windows":
        try:
            import ctypes
            from ctypes import wintypes
            puffer = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, puffer) == 0:   # CSIDL_PERSONAL = Dokumente
                return puffer.value
        except (OSError, AttributeError):
            pass
    if platform.system() == "Linux":
        try:
            for z in open(os.path.expanduser("~/.config/user-dirs.dirs"), encoding="utf-8"):
                if z.startswith("XDG_DOCUMENTS_DIR="):
                    return os.path.expandvars(z.split("=", 1)[1].strip().strip('"'))
        except OSError:
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def version():
    try:
        return open(os.path.join(HIER, "version.txt"), encoding="utf-8").read().strip()
    except OSError:
        return "dev"


def arbeitsordner():
    ordner = (os.environ.get("MOMO_ARBEITSORDNER") or os.environ.get("MOMO_STUDIO_ORDNER")
              or os.path.join(dokumente(), "Momo Studio"))
    ordner = os.path.abspath(os.path.expanduser(ordner))
    os.makedirs(ordner, exist_ok=True)
    marke = os.path.join(ordner, ".app_version")
    stand = open(marke, encoding="utf-8").read().strip() if os.path.exists(marke) else ""
    v = version()
    if stand != v or v == "dev":
        print("Arbeitsordner " + ("aktualisieren" if stand else "einrichten") + f": {ordner}", flush=True)
        for teil in PROGRAMMTEIL:
            p = os.path.join(ordner, teil)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p, ignore_errors=True)
            elif os.path.exists(p):
                os.remove(p)
        for wurzel, ordnerliste, dateien in os.walk(VORLAGE):
            rel_wurzel = os.path.relpath(wurzel, VORLAGE)
            for d in dateien:
                rel = os.path.normpath(os.path.join(rel_wurzel, d))
                ziel = os.path.join(ordner, rel)
                if os.path.exists(ziel) and (rel in NUTZERDATEIEN or (rel.startswith("ausgabe" + os.sep)
                                                                       and not rel.startswith(os.path.join("ausgabe", "modell")))):
                    continue                                                    # Nutzerstand und Ergebnisse behalten
                os.makedirs(os.path.dirname(ziel), exist_ok=True)
                shutil.copy2(os.path.join(wurzel, d), ziel)
        with open(marke, "w", encoding="utf-8") as f:
            f.write(v + "\n")
    return ordner


def _windows_job():
    """Windows: Dienst in ein eigenes Job Object mit „Kill on close“. Alle Kindprozesse erben es; endet der Dienst (auch hart),
    schließt Windows den letzten Griff und beendet alle Kinder mit."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)

    class Basis(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class Erweitert(ctypes.Structure):
        _fields_ = [("Basic", Basis), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.GetCurrentProcess.restype = wintypes.HANDLE
    job = k.CreateJobObjectW(None, None)
    info = Erweitert()
    info.Basic.LimitFlags = 0x2000                                          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = bool(job) and bool(k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))) \
        and bool(k.AssignProcessToJobObject(job, k.GetCurrentProcess()))
    print("Job Object " + ("aktiv" if ok else f"nicht aktiv (Fehler {ctypes.get_last_error()})"), flush=True)
    return job                                                              # Griff bleibt offen, bis der Dienst endet


def _windows_warten(pid):
    """Wartet, bis der App-Prozess weg ist. Typen fest angeben: ohne argtypes wirft ctypes bei 0xFFFFFFFF (INFINITE) einen
    Überlauf, und die Wache war still tot (Befund 29.11. auf trainingsrechner)."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    griff = k.OpenProcess(0x00100000 | 0x1000, False, pid)                  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    if not griff:
        print(f"Hinweis: App-Prozess {pid} nicht zu öffnen (Fehler {ctypes.get_last_error()}), Dienst endet sofort.", flush=True)
        return True                                                         # App schon weg
    while True:                                                             # in Stücken warten, dazu Exit-Code prüfen
        if k.WaitForSingleObject(griff, 2000) == 0:                         # WAIT_OBJECT_0: Prozess beendet
            return True
        code = wintypes.DWORD()
        if k.GetExitCodeProcess(griff, ctypes.byref(code)) and code.value != 259:   # 259 = STILL_ACTIVE
            return True


def eltern_wache():
    """Beendet den Dienst, sobald die App nicht mehr läuft."""
    try:
        pid = int(os.environ.get("MOMO_ELTERN_PID") or 0) or os.getppid()
    except ValueError:
        pid = os.getppid()
    if pid <= 1:
        return

    def ende():
        print("App beendet, Momo-Dienst beendet sich.", flush=True)
        if os.name != "nt":
            try:
                os.killpg(0, signal.SIGTERM)                                # eigene Gruppe: Kinder mit (Dienst gehört dazu)
            except OSError:
                pass
            time.sleep(2)
        os._exit(0)

    def wache():
        if os.name == "nt":
            try:
                if _windows_warten(pid):
                    ende()
            except Exception as e:                                          # nie still sterben: Fehler ins Protokoll
                print("Elternwache gestört:", repr(e), flush=True)
            return
        while True:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                ende()
            except PermissionError:
                pass
            if os.getppid() != pid and "MOMO_ELTERN_PID" not in os.environ:
                ende()                                                      # Aufrufer weg, Dienst wurde umgehängt
            time.sleep(2)

    threading.Thread(target=wache, name="eltern_wache", daemon=True).start()


def main():
    try:
        os.dup2(1, 2)                  # Fehler (stderr) in dieselbe Ausgabe wie stdout: die App liest nur eine Leitung
    except OSError:
        pass
    sys.stderr = sys.stdout
    port = sys.argv[1] if len(sys.argv) > 1 else "0"
    if os.environ.get("MOMO_DIENST_TOKEN"):                                 # von der App gestartet
        if os.name == "nt":
            global _JOB
            try:
                _JOB = _windows_job()
            except (OSError, AttributeError) as e:
                print("Hinweis: Job Object nicht möglich:", e, flush=True)
        else:
            try:
                os.setpgrp()                                                # eigene Prozessgruppe für Dienst + Kinder
            except OSError:
                pass
        eltern_wache()
        print(f"Elternwache an (App-Prozess {os.environ.get('MOMO_ELTERN_PID') or os.getppid()})", flush=True)
    ordner = arbeitsordner()
    os.environ.update({
        "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1",
        "MOMO_PROJEKT": os.path.join(ordner, "projekt"), "MOMO_EXTERN": os.path.join(ordner, "extern"),
        "MOMO_AUSGABE": os.path.join(ordner, "ausgabe"), "MOMO_MODELL": os.path.join(ordner, "ausgabe", "modell"),
        "MOMO_STUFEN": os.path.join(ordner, "daten", "training_stufen.yaml"), "MOMO_VARIANTE": "unreal",
        "MOMO_STUDIO_HOST": "127.0.0.1",
    })
    if platform.system() == "Darwin":
        os.environ["PATH"] = ":".join(["/usr/local/bin", "/opt/homebrew/bin", os.environ.get("PATH", "/usr/bin:/bin")])
    if not os.environ.get("MOMO_DIENST_TOKEN"):                             # nie ohne Schlüssel
        os.environ["MOMO_DIENST_TOKEN"] = secrets.token_urlsafe(32)
        print(f"Kein MOMO_DIENST_TOKEN gesetzt, eigener Schlüssel erzeugt. Studio im Browser: "
              f"http://127.0.0.1:{port}/?token={os.environ['MOMO_DIENST_TOKEN']}", flush=True)
    sys.path[:0] = [ordner, os.path.join(ordner, "extern", "Open_Duck_Playground"), HIER]
    os.chdir(ordner)
    sys.argv = [os.path.join(HIER, "start_studio.py"), port]
    import runpy
    runpy.run_path(os.path.join(HIER, "start_studio.py"), run_name="__main__")


if __name__ == "__main__":
    main()
