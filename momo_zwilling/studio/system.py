"""Momo-Studio-App: System erkennen (
„bessere Grafikkarte oder mehr = krasseres Training“).

Die Grafikstufe des 3D-Bilds legt die Unreal-App selbst fest (eingebauter Leistungstest). Dieser Teil liefert, was Unreal
nicht weiß oder was der Momo-Dienst braucht: Rechner, Grafikkarten (auch die des Trainingsrechners per ssh) und daraus die
vorgeschlagene Trainingsgröße. Nur Python-Standardbibliothek; jede Abfrage darf fehlen, dann steht dort None.
"""
import json
import os
import platform
import re
import shutil
import subprocess

# Bezug: Gelände-Stufen laufen auf der RTX 4090 (24 GB) mit 4096 Umgebungen (daten/training_stufen.yaml, ppo.num_envs).
BEZUG_GB, BEZUG_UMGEBUNGEN = 24.0, 4096
MIN_UMGEBUNGEN, MAX_UMGEBUNGEN_JE_KARTE = 512, 16384


def _lauf(befehl, zeit=6):
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=zeit,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _arbeitsspeicher_gb():
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("last", ctypes.c_ulong), ("gesamt", ctypes.c_ulonglong),
                            ("frei", ctypes.c_ulonglong), ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                            ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            m = MS(); m.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.gesamt / 2**30, 1)
        if platform.system() == "Darwin":
            out = _lauf(["sysctl", "-n", "hw.memsize"])
            return round(int(out) / 2**30, 1) if out else None
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except (OSError, ValueError, AttributeError):
        return None


def _prozessor():
    s = platform.system()
    if s == "Darwin":
        return (_lauf(["sysctl", "-n", "machdep.cpu.brand_string"]) or platform.processor() or "").strip()
    if s == "Linux":
        try:
            for z in open("/proc/cpuinfo", encoding="utf-8"):
                if z.startswith("model name"):
                    return z.split(":", 1)[1].strip()
        except OSError:
            pass
    if s == "Windows":
        out = _lauf(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"])
        if out:
            return out.strip().splitlines()[0]
    return platform.processor() or platform.machine()


def nvidia_auswerten(text):
    """Ausgabe von `nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits` → Kartenliste."""
    karten = []
    for z in (text or "").strip().splitlines():
        t = [x.strip() for x in z.split(",")]
        if len(t) >= 2 and t[1].replace(".", "").isdigit():
            karten.append(dict(name=t[0], speicher_gb=round(float(t[1]) / 1024, 1), hersteller="NVIDIA",
                               treiber=t[2] if len(t) > 2 else None, cuda=True))
    return karten


NVIDIA_ABFRAGE = ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"]


def grafikkarten():
    """Grafikkarten dieses Rechners. NVIDIA genau (nvidia-smi), sonst Name und, wo möglich, Speicher."""
    if shutil.which("nvidia-smi"):
        k = nvidia_auswerten(_lauf(NVIDIA_ABFRAGE))
        if k:
            return k
    s = platform.system()
    if s == "Darwin":
        out = _lauf(["system_profiler", "SPDisplaysDataType", "-json"], 15)
        try:
            return [dict(name=g.get("sppci_model", "?"), speicher_gb=None, hersteller="Apple" if "Apple" in g.get("sppci_model", "") else g.get("spdisplays_vendor"),
                         treiber=None, cuda=False, kerne=g.get("sppci_cores")) for g in json.loads(out)["SPDisplaysDataType"]]
        except (TypeError, ValueError, KeyError):
            return []
    if s == "Windows":                                   # AdapterRAM ist bei Windows auf 4 GB gedeckelt: nur als Untergrenze
        out = _lauf(["powershell", "-NoProfile", "-Command",
                     "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion | ConvertTo-Json"])
        try:
            d = json.loads(out); d = d if isinstance(d, list) else [d]
            return [dict(name=g["Name"], speicher_gb=round((g.get("AdapterRAM") or 0) / 2**30, 1) or None,
                         hersteller=g["Name"].split()[0], treiber=g.get("DriverVersion"), cuda=False) for g in d]
        except (TypeError, ValueError, KeyError):
            return []
    out = _lauf(["lspci"]) or ""
    return [dict(name=z.split(":", 2)[-1].strip(), speicher_gb=None, hersteller=None, treiber=None, cuda=False)
            for z in out.splitlines() if re.search(r"VGA|3D controller|Display", z)]


def grafik_vorschlag(karten=None):
    """Grafikstufe für „Automatisch“ nach dem Grafikspeicher (bestimmt auch den Texturspeicher in Unreal: niedrig/mittel
    Vorgabe der Engine, hoch 2 GB, episch 4 GB, DefaultScalability.ini). Ohne Angabe (Mac, unbekannt) nach Arbeitsspeicher."""
    karten = grafikkarten() if karten is None else karten
    gb = max([k.get("speicher_gb") or 0 for k in karten] or [0])
    if not gb:
        ram = _arbeitsspeicher_gb() or 0
        return "hoch" if ram >= 32 else "mittel" if ram >= 16 else "niedrig"
    return "episch" if gb >= 12 else "hoch" if gb >= 8 else "mittel" if gb >= 4 else "niedrig"


def trainingsgroesse(karten):
    """Vorschlag aus den NVIDIA-Karten: Umgebungen je Karte nach Grafikspeicher (Bezug 4096 bei 24 GB, Zweierpotenz),
    mehrere Karten addieren sich. Ohne CUDA-Karte kein Training auf diesem Rechner (dann Trainingsrechner verbinden)."""
    cuda = [k for k in karten if k.get("cuda") and k.get("speicher_gb")]
    if not cuda:
        return dict(moeglich=False, umgebungen=0, karten=0, stufe="keins",
                    grund="Keine NVIDIA-Grafikkarte: Training geht nur auf einem verbundenen Trainingsrechner.")
    je = []
    for k in cuda:
        roh = BEZUG_UMGEBUNGEN * k["speicher_gb"] / BEZUG_GB * 1.05        # 24 GB melden sich oft als 23,99
        n = MIN_UMGEBUNGEN
        while n * 2 <= min(roh, MAX_UMGEBUNGEN_JE_KARTE):
            n *= 2
        je.append(n)
    summe = sum(je)
    stufe = "klein" if summe < 2048 else "mittel" if summe < 4096 else "gross" if summe < 16384 else "sehr_gross"
    return dict(moeglich=True, umgebungen=summe, karten=len(cuda), je_karte=je, stufe=stufe,
                # gleiche Lernschritte, mehr Umgebungen = schneller fertig; kleine Karten brauchen länger, kommen aber an
                dauer_faktor=round(BEZUG_UMGEBUNGEN / summe, 2))


def bluetooth_oeffnen():
    """Bluetooth-Einstellungen des Systems öffnen (Controller koppeln geht nur dort, nicht aus dem Studio heraus)."""
    s = platform.system()
    try:
        if s == "Windows":
            os.startfile("ms-settings:bluetooth")        # noqa: S606 – feste Adresse der Windows-Einstellungen
        elif s == "Darwin":
            subprocess.Popen(["open", "x-apple.systempreferences:com.apple.BluetoothSettings"])
        else:
            for b in (["gnome-control-center", "bluetooth"], ["blueman-manager"]):
                if shutil.which(b[0]):
                    subprocess.Popen(b)
                    break
            else:
                return False
        return True
    except OSError:
        return False


def dieser_rechner():
    karten = grafikkarten()
    return dict(
        betriebssystem=dict(name={"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(platform.system(), platform.system()),
                            version=platform.mac_ver()[0] or platform.version(), architektur=platform.machine()),
        prozessor=_prozessor(), kerne=os.cpu_count(), arbeitsspeicher_gb=_arbeitsspeicher_gb(),
        grafikkarten=karten, training=trainingsgroesse(karten))


def trainingsrechner(ssh_ziel, ssh_befehl=None):
    """Grafikkarten eines Trainingsrechners per ssh (nvidia-smi dort) und Trainingsvorschlag."""
    from . import einstellungen as E
    E.ziel_pruefen(ssh_ziel)
    basis = ssh_befehl or ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]
    befehl = basis + ([] if basis[-1:] == ["--"] else ["--"]) + [ssh_ziel, " ".join(NVIDIA_ABFRAGE)]
    karten = nvidia_auswerten(_lauf(befehl, 15))
    return dict(erreichbar=bool(karten), grafikkarten=karten, training=trainingsgroesse(karten))


if __name__ == "__main__":
    print(json.dumps(dieser_rechner(), ensure_ascii=False, indent=1))


# Controller selbst suchen und koppeln (
# dann aktiv nach dem controller mit bluethooth schauen und sich connecten“). Windows: WinRT über PowerShell 5.1, ohne Zusatzpakete.
_PS_WINRT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Warte($op, $typ, $ms) { $t = $asTask.MakeGenericMethod($typ).Invoke($null, @($op)); if (-not $t.Wait($ms)) { throw 'Zeit abgelaufen' }; $t.Result }
$null = [Windows.Devices.Enumeration.DeviceInformation, Windows.Devices.Enumeration, ContentType = WindowsRuntime]
$null = [Windows.Devices.Bluetooth.BluetoothDevice, Windows.Devices.Bluetooth, ContentType = WindowsRuntime]
$null = [Windows.Devices.Bluetooth.BluetoothLEDevice, Windows.Devices.Bluetooth, ContentType = WindowsRuntime]
$null = [Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType = WindowsRuntime]
"""
_PS_SUCHEN = _PS_WINRT + r"""
$funk = Warte ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]) 10000
$bt = @($funk | Where-Object { $_.Kind -eq 'Bluetooth' })
$aus = @{ adapter = ($bt.Count -gt 0); an = (@($bt | Where-Object { $_.State -eq 'On' }).Count -gt 0); geraete = @() }
if ($aus.an) {
  $art = [Windows.Devices.Enumeration.DeviceInformationKind]::AssociationEndpoint
  foreach ($sel in @([Windows.Devices.Bluetooth.BluetoothDevice]::GetDeviceSelectorFromPairingState($false), [Windows.Devices.Bluetooth.BluetoothLEDevice]::GetDeviceSelectorFromPairingState($false))) {
    $liste = Warte ([Windows.Devices.Enumeration.DeviceInformation]::FindAllAsync($sel, $null, $art)) ([Windows.Devices.Enumeration.DeviceInformationCollection]) 20000
    foreach ($d in $liste) { if ($d.Name) { $aus.geraete += @{ name = $d.Name; id = $d.Id; koppelbar = $d.Pairing.CanPair } } }
  }
}
$aus | ConvertTo-Json -Compress -Depth 4
"""
_PS_KOPPELN = _PS_WINRT + r"""
$d = Warte ([Windows.Devices.Enumeration.DeviceInformation]::CreateFromIdAsync($env:MOMO_BT_ID)) ([Windows.Devices.Enumeration.DeviceInformation]) 10000
$r = Warte ($d.Pairing.PairAsync()) ([Windows.Devices.Enumeration.DevicePairingResult]) 40000
@{ status = "$($r.Status)"; name = $d.Name } | ConvertTo-Json -Compress
"""
CONTROLLER_NAMEN = re.compile(r"controller|gamepad|dualsense|dualshock|joy-?con|8bitdo|xbox", re.I)


def _powershell(skript, zeit, umgebung=None):
    if platform.system() != "Windows":
        return None
    import tempfile
    datei = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8-sig") as f:   # -Command - liest Blöcke nicht
            f.write(skript)
            datei = f.name
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", datei],
                           capture_output=True, text=True, timeout=zeit, env=dict(os.environ, **(umgebung or {})),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else None
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
    finally:
        if datei:
            try:
                os.unlink(datei)
            except OSError:
                pass


def bluetooth_suchen():
    """Ungekoppelte Bluetooth-Geräte in Reichweite (klassisch und LE), Controller zuerst. adapter/an: Bluetooth vorhanden und an."""
    if platform.system() != "Windows":
        return dict(geht=False, adapter=None, an=None, geraete=[])
    d = _powershell(_PS_SUCHEN, 45)
    if d is None:
        return dict(geht=True, fehler="Die Bluetooth-Suche von Windows hat nicht geantwortet.", adapter=None, an=None, geraete=[])
    geraete = [dict(g, controller=bool(CONTROLLER_NAMEN.search(g["name"]))) for g in (d.get("geraete") or []) if isinstance(g, dict)]
    geraete.sort(key=lambda g: not g["controller"])
    return dict(geht=True, adapter=bool(d.get("adapter")), an=bool(d.get("an")), geraete=geraete)


def bluetooth_koppeln(geraet_id):
    """Gerät koppeln; Windows verbindet einen gekoppelten Controller danach selbst. status: Paired, AlreadyPaired oder ein Fehlergrund."""
    if platform.system() != "Windows" or not isinstance(geraet_id, str) or not geraet_id:
        return dict(ok=False, status="nicht unterstützt")
    d = _powershell(_PS_KOPPELN, 60, {"MOMO_BT_ID": geraet_id})
    if d is None:
        return dict(ok=False, status="keine Antwort")
    return dict(ok=d.get("status") in ("Paired", "AlreadyPaired"), status=d.get("status"), name=d.get("name"))
