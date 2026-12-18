"""Momo-Studio: Training auf diesem Rechner einrichten („muss dem Nutzer erklärt werden, die Pakete
sollen mitinstalliert werden“).

Das Training (MuJoCo mit JAX auf der Grafikkarte) läuft nur unter Linux. Unter Windows heißt das: WSL2 mit Ubuntu, darin
Docker mit Zugriff auf die NVIDIA-Karte. Diese Datei prüft Schritt für Schritt, was fehlt, und startet die Einrichtung.
Was Administratorrechte oder ein Passwort braucht, läuft in einem eigenen Fenster, in das der Nutzer selbst tippt;
das Studio sieht keine Passwörter.

Linux: dieselben Prüfungen ohne WSL (Docker und NVIDIA direkt). macOS: Training nur auf einem anderen Rechner (SSH).
"""
import os
import platform
import shutil
import subprocess

from .. import pfade

DISTRO = "Ubuntu-24.04"
FENSTERLOS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SKRIPT = os.path.join(pfade.ZWILLING, "werkzeug", "training_einrichten.sh")


def _lauf(befehl, zeit=20):
    try:
        r = subprocess.run(befehl, capture_output=True, timeout=zeit, creationflags=FENSTERLOS)
        aus = r.stdout.decode("utf-16-le", "ignore") if b"\x00" in r.stdout[:20] else r.stdout.decode("utf-8", "ignore")
        return r.returncode, aus.replace("\x00", "")
    except (OSError, subprocess.SubprocessError):
        return -1, ""


def _wsl(befehl, zeit=30):
    return _lauf(["wsl.exe", "-d", DISTRO, "-e", "bash", "-lc", befehl], zeit)


def _distro():
    """Installierte Ubuntu-Variante in WSL (bevorzugt Ubuntu-24.04, sonst die erste Ubuntu)."""
    rc, aus = _lauf(["wsl.exe", "-l", "-q"])
    namen = [z.strip() for z in aus.splitlines() if z.strip()]
    for n in [DISTRO] + [x for x in namen if x.lower().startswith("ubuntu")]:
        if n in namen:
            return n
    return None


def stand():
    """Schritte mit Zustand gut/fehlt und Text. Reihenfolge = Reihenfolge der Einrichtung."""
    global DISTRO
    s = platform.system()
    schritte = []
    if s == "Darwin":
        return dict(system="macOS", moeglich=False, schritte=[],
                    text="Auf dem Mac kann Momo nicht selbst trainieren (keine NVIDIA-Karte). Unter „Anderer Rechner (SSH)“ "
                         "einen Linux-PC oder Grafik-Server eintragen.")
    if s == "Windows":
        rc, _ = _lauf(["wsl.exe", "--status"])
        wsl = rc == 0
        schritte.append(dict(id="wsl", name="Linux-Unterbau (WSL2)", gut=wsl,
                             text="Windows bringt Linux selbst mit. Einmal einschalten, dann neu starten." if not wsl else "eingeschaltet"))
        d = _distro() if wsl else None
        if d:
            DISTRO = d
        schritte.append(dict(id="ubuntu", name="Ubuntu", gut=bool(d),
                             text="Ubuntu aus dem Microsoft Store installieren und einmal öffnen, um Benutzer und Passwort festzulegen."
                             if not d else d))
        bereit = bool(d)
    else:
        bereit = True
    if bereit:
        rc, aus = (_wsl("nvidia-smi -L 2>/dev/null || /usr/lib/wsl/lib/nvidia-smi -L") if s == "Windows"
                   else _lauf(["bash", "-lc", "nvidia-smi -L"]))
        karte = aus.strip().splitlines()[0] if rc == 0 and aus.strip() else ""
        schritte.append(dict(id="karte", name="NVIDIA-Grafikkarte", gut=bool(karte),
                             text=karte or "Keine NVIDIA-Karte gefunden. Aktuellen Treiber von nvidia.com installieren."))
        befehl = "docker info --format '{{json .Runtimes}}' 2>/dev/null"
        rc, aus = _wsl(befehl) if s == "Windows" else _lauf(["bash", "-lc", befehl])
        docker = rc == 0
        schritte.append(dict(id="docker", name="Docker", gut=docker,
                             text="läuft" if docker else "Wird mit einem Klick eingerichtet (fragt einmal nach deinem Ubuntu-Passwort)."))
        nv = docker and "nvidia" in aus
        schritte.append(dict(id="nvidia_docker", name="Grafikkarte für Docker", gut=nv,
                             text="eingerichtet" if nv else "Wird zusammen mit Docker eingerichtet."))
    fertig = bool(schritte) and all(x["gut"] for x in schritte)
    return dict(system=s, moeglich=True, fertig=fertig, distro=DISTRO, schritte=schritte,
                text="Alles bereit. Momo kann auf diesem Rechner trainieren." if fertig else "")


def starten(schritt):
    """Einrichtungsschritt in einem eigenen, sichtbaren Fenster starten. → dict(ok, text)"""
    s = platform.system()
    if s == "Windows":
        if schritt == "wsl":                       # fragt Windows selbst nach Administratorrechten, danach Neustart
            subprocess.Popen(["powershell.exe", "-NoProfile", "-Command",
                              f"Start-Process wsl.exe -ArgumentList '--install','-d','{DISTRO}' -Verb RunAs"])
            return dict(ok=True, text="Windows fragt nach Administratorrechten. Danach den Rechner neu starten und hier weitermachen.")
        if schritt == "ubuntu":                    # erster Start legt Benutzer und Passwort an (der Nutzer tippt selbst)
            subprocess.Popen(["cmd.exe", "/c", "start", "Ubuntu", "wsl.exe", "--install", "-d", DISTRO])
            return dict(ok=True, text="Im Ubuntu-Fenster einen Benutzernamen und ein Passwort festlegen, dann das Fenster schließen.")
        if schritt in ("docker", "nvidia_docker"):
            if not os.path.exists(SKRIPT):
                return dict(ok=False, text="Einrichtungsskript fehlt im Studio-Ordner.")
            pfad = SKRIPT.replace("\\", "/")
            unix = "/mnt/" + pfad[0].lower() + pfad[2:] if pfad[1:2] == ":" else pfad
            subprocess.Popen(["cmd.exe", "/c", "start", "Momo Training einrichten", "wsl.exe", "-d", DISTRO, "-e", "bash", unix])
            return dict(ok=True, text="Im Fenster einmal dein Ubuntu-Passwort eingeben. Das Studio sieht es nicht. Danach hier „Neu prüfen“.")
    elif s == "Linux" and schritt in ("docker", "nvidia_docker"):
        for t in (["x-terminal-emulator", "-e"], ["gnome-terminal", "--"], ["konsole", "-e"], ["xterm", "-e"]):
            if shutil.which(t[0]):
                subprocess.Popen(t + ["bash", SKRIPT])
                return dict(ok=True, text="Im Terminal einmal dein Passwort eingeben. Danach hier „Neu prüfen“.")
        return dict(ok=False, text=f"Bitte im Terminal ausführen: bash {SKRIPT}")
    return dict(ok=False, text="Dieser Schritt geht hier nicht automatisch.")
