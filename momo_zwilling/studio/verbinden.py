"""Momo-Studio-App, Erststart: mit dem eigenen Momo (oder Trainingsrechner) verbinden.

, Teil 3:
  - Zuhause: SSH-Schlüssel. Die App erzeugt einen eigenen ed25519-Schlüssel, fragt einmal das Momo-Passwort ab, legt den
    öffentlichen Schlüssel auf Momo ab (wie ssh-copy-id) und vergisst das Passwort sofort.
  - Unterwegs/Schule: Tailscale (auf dem Jetson vorinstalliert, der Nutzer meldet es nur an).
  - Standardname „momo“ (momo.local). Sicherheit: Host-Schlüssel beim ersten Mal zeigen und merken, danach streng prüfen;
    Passwort-Login auf Momo abschalten (Skript im Momo-Image, siehe HAERTEN).
Der private Schlüssel liegt nur im Benutzerordner der App (einstellungen.ordner()/ssh). Nichts geht an fremde Server.
"""
import base64
import hashlib
import json
import os
import shutil
import socket
import subprocess

from . import einstellungen as E

STANDARDNAME = "momo"
# Diese Skripte bringt das Momo-Image mit , aufrufbar ohne Passwort über sudoers, nur genau diese Befehle:
HAERTEN = "/usr/local/sbin/momo-ssh-haerten"            # PasswordAuthentication no, PermitRootLogin no, Ratelimit
TAILSCALE_ANMELDEN = "/usr/local/sbin/momo-tailscale-anmelden"   # tailscale up, gibt die Anmelde-Adresse aus
INFO = "/usr/local/bin/momo-info"                        # JSON: version, akku, name (falls vorhanden)


def _ssh_ordner():
    o = os.path.join(E.ordner(), "ssh")
    os.makedirs(o, exist_ok=True)
    try:
        os.chmod(o, 0o700)
    except OSError:
        pass
    return o


def schluessel_pfad():
    return os.path.join(_ssh_ordner(), "momo_ed25519")


def bekannte_hosts():
    return os.path.join(_ssh_ordner(), "known_hosts")


def schluessel():
    """Eigenen ed25519-Schlüssel der App anlegen (einmal) und den öffentlichen Teil zurückgeben."""
    p = schluessel_pfad()
    if not os.path.exists(p):
        from cryptography.hazmat.primitives import serialization as S
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        k = Ed25519PrivateKey.generate()
        roh = k.private_bytes(S.Encoding.PEM, S.PrivateFormat.OpenSSH, S.NoEncryption())
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(roh)
        oeff = k.public_key().public_bytes(S.Encoding.OpenSSH, S.PublicFormat.OpenSSH).decode()
        with open(p + ".pub", "w", encoding="ascii") as f:
            f.write(f"{oeff} momo-studio@{socket.gethostname()}\n")
    return open(p + ".pub", encoding="ascii").read().strip()


def ssh_befehl(eintrag):
    """ssh-Aufruf für andere Teile (fern.py, system.trainingsrechner) mit dem App-Schlüssel und strenger Host-Prüfung."""
    return ["ssh", "-i", schluessel_pfad(), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            "-o", f"UserKnownHostsFile={bekannte_hosts()}", "-o", "StrictHostKeyChecking=yes",
            "-l", eintrag.get("benutzer") or "momo"] + ([] if not eintrag.get("port") else ["-p", str(eintrag["port"])]) + ["--"]


# ------------------------------------------------------------------ Suchen
def _tailscale_status():
    exe = shutil.which("tailscale") or next((p for p in ("/Applications/Tailscale.app/Contents/MacOS/Tailscale",
                                                         r"C:\Program Files\Tailscale\tailscale.exe") if os.path.exists(p)), None)
    if not exe:
        return None, None
    try:
        r = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=8,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return exe, json.loads(r.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return exe, None


def tailscale():
    """Stand von Tailscale auf diesem Rechner: installiert, angemeldet, Geräte im eigenen Netz."""
    exe, st = _tailscale_status()
    if not exe:
        return dict(installiert=False, angemeldet=False, geraete=[], herunterladen="https://tailscale.com/download")
    if not st:
        return dict(installiert=True, angemeldet=False, geraete=[], hinweis="Tailscale antwortet nicht. Bitte die Tailscale-App starten.")
    geraete = [dict(name=p.get("HostName"), adresse=(p.get("DNSName") or "").rstrip(".") or (p.get("TailscaleIPs") or [None])[0],
                    online=bool(p.get("Online")), system=p.get("OS")) for p in (st.get("Peer") or {}).values()]
    return dict(installiert=True, angemeldet=st.get("BackendState") == "Running", zustand=st.get("BackendState"), geraete=geraete)


def suchen(name=STANDARDNAME):
    """Momo im eigenen Netz (name.local über mDNS/Bonjour) und im Tailscale-Netz suchen. Liefert Kandidaten, prüft nichts."""
    gefunden, gesehen = [], set()
    for host in (f"{name}.local", name):
        try:
            for fam, _, _, _, sa in socket.getaddrinfo(host, 22, type=socket.SOCK_STREAM):
                if sa[0] not in gesehen and fam in (socket.AF_INET, socket.AF_INET6):
                    gesehen.add(sa[0])
                    gefunden.append(dict(adresse=host, ip=sa[0], art="ssh", quelle="netz"))
        except (socket.gaierror, UnicodeError, OSError):
            pass
    ts = tailscale()
    for g in ts["geraete"]:
        if (g["name"] or "").lower().startswith(name.lower()):
            gefunden.append(dict(adresse=g["adresse"], ip=None, art="tailscale", quelle="tailscale", online=g["online"]))
    return dict(kandidaten=gefunden, tailscale=dict(installiert=ts["installiert"], angemeldet=ts["angemeldet"]))


# ------------------------------------------------------------------ Verbinden
def _fingerabdruck(key):
    return "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")


def _client(adresse, port, benutzer, passwort=None, erwarteter_fingerabdruck=None, zeit=10):
    """paramiko-Verbindung. Host-Schlüssel: bekannt → streng prüfen; unbekannt → nur annehmen, wenn der Nutzer den
    Fingerabdruck bestätigt hat (erwarteter_fingerabdruck), sonst Abbruch mit dem Fingerabdruck zum Anzeigen."""
    import paramiko
    c = paramiko.SSHClient()
    kh = bekannte_hosts()
    if os.path.exists(kh):
        c.load_host_keys(kh)

    class Erstkontakt(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            fp = _fingerabdruck(key)
            if erwarteter_fingerabdruck != fp:
                raise NeuerHost(fp, key.get_name())
            client.get_host_keys().add(hostname, key.get_name(), key)
            client.save_host_keys(kh)

    c.set_missing_host_key_policy(Erstkontakt())
    kw = dict(hostname=adresse, port=port or 22, username=benutzer, timeout=zeit, banner_timeout=zeit, auth_timeout=zeit,
              allow_agent=False, look_for_keys=False)
    if passwort is not None:
        kw["password"] = passwort
    else:
        kw["key_filename"] = schluessel_pfad()
    c.connect(**kw)
    return c


class NeuerHost(Exception):
    def __init__(self, fp, art):
        super().__init__(f"Unbekanntes Gerät, Fingerabdruck {fp}")
        self.fingerabdruck, self.art = fp, art


def _ausfuehren(c, befehl, zeit=20):
    _, out, err = c.exec_command(befehl, timeout=zeit)
    rc = out.channel.recv_exit_status()
    return rc, out.read().decode(errors="replace"), err.read().decode(errors="replace")


def _fehlertext(e):
    import paramiko
    if isinstance(e, NeuerHost):
        return dict(ok=False, schritt="fingerabdruck", fingerabdruck=e.fingerabdruck, art=e.art,
                    text="Zum ersten Mal verbunden. Stimmt der Fingerabdruck mit dem auf Momos Bildschirm überein?")
    if isinstance(e, paramiko.BadHostKeyException):
        return dict(ok=False, schritt="warnung", text="Achtung: Dieses Gerät meldet sich anders als beim letzten Mal. "
                    "Verbindung abgebrochen. Wurde Momo neu aufgesetzt, den Eintrag entfernen und neu verbinden.")
    if isinstance(e, paramiko.AuthenticationException):
        return dict(ok=False, schritt="passwort", text="Benutzer oder Passwort stimmen nicht.")
    if isinstance(e, (socket.timeout, TimeoutError)):
        return dict(ok=False, schritt="netz", text="Momo antwortet nicht. Ist er eingeschaltet und im selben Netz?")
    if isinstance(e, (socket.gaierror, OSError, paramiko.SSHException)):
        return dict(ok=False, schritt="netz", text=f"Keine Verbindung: {e}")
    raise e


def einrichten(name, adresse, benutzer="momo", passwort="", art="ssh", port=22, fingerabdruck=None, liste="momos"):
    """Schlüssel auf Momo ablegen (einmal mit Passwort), dann ohne Passwort prüfen und merken. Das Passwort wird nicht
    gespeichert und verlässt diese Funktion nicht."""
    adresse, benutzer, port = E.ziel_pruefen(adresse, benutzer, port)
    oeff = schluessel()
    try:
        c = _client(adresse, port, benutzer, passwort=passwort, erwarteter_fingerabdruck=fingerabdruck)
        try:
            schl = oeff.replace("'", "")
            rc, _, err = _ausfuehren(c, "umask 077; mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && "
                                        f"(grep -qxF '{schl}' ~/.ssh/authorized_keys || echo '{schl}' >> ~/.ssh/authorized_keys) && "
                                        "chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys")
            if rc:
                return dict(ok=False, schritt="schluessel", text=f"Schlüssel konnte nicht abgelegt werden: {err.strip()}")
        finally:
            c.close()
    except Exception as e:                     # noqa: BLE001 – wird in _fehlertext eingeordnet oder weitergereicht
        return _fehlertext(e)
    finally:
        passwort = None                        # noqa: F841 – bewusst vergessen
    t = testen(dict(name=name, adresse=adresse, benutzer=benutzer, port=port))
    if not t["ok"]:
        return t
    eintrag = dict(name=name, adresse=adresse, art=art, benutzer=benutzer, port=port, schluessel="momo_ed25519",
                   gehaertet=t.get("gehaertet", False))
    E.momo_merken(eintrag, liste)
    return dict(t, eintrag=eintrag, schritt="fertig")


def testen(eintrag, fingerabdruck=None):
    """Mit Schlüssel verbinden und kurz fragen, wer da ist (momo-info, sonst Rechnername). fingerabdruck: vom Nutzer bestätigter
    Host-Schlüssel beim ersten Kontakt (sonst kommt schritt=fingerabdruck zurück)."""
    try:
        c = _client(eintrag["adresse"], eintrag.get("port"), eintrag.get("benutzer") or "momo", erwarteter_fingerabdruck=fingerabdruck)
    except Exception as e:                     # noqa: BLE001
        return _fehlertext(e)
    try:
        rc, out, _ = _ausfuehren(c, f"if [ -x {INFO} ]; then {INFO}; else printf '{{\"name\":\"%s\"}}' \"$(hostname)\"; fi")
        try:
            info = json.loads(out)
        except ValueError:
            info = dict(name=out.strip()[:60])
        rc2, out2, _ = _ausfuehren(c, "cat /etc/ssh/sshd_config.d/*.conf /etc/ssh/sshd_config 2>/dev/null | "
                                      "grep -iE '^[[:space:]]*PasswordAuthentication[[:space:]]+no' | head -1")
        return dict(ok=True, info=info, gehaertet=bool(out2.strip()))
    finally:
        c.close()


def eintragen(name, adresse, benutzer="momo", port=22, fingerabdruck=None, liste="trainingsrechner", art="ssh"):
    """Weg „Schlüssel kopieren“: der Nutzer hat den öffentlichen Schlüssel selbst beim Anbieter oder in authorized_keys
    eingetragen. Ohne Passwort prüfen und bei Erfolg merken."""
    adresse, benutzer, port = E.ziel_pruefen(adresse, benutzer, port)
    schluessel()
    t = testen(dict(name=name, adresse=adresse, benutzer=benutzer, port=port), fingerabdruck)
    if not t["ok"]:
        return t
    eintrag = dict(name=name, adresse=adresse, art=art, benutzer=benutzer, port=port, schluessel="momo_ed25519",
                   gehaertet=t.get("gehaertet", False))
    E.momo_merken(eintrag, liste)
    return dict(t, eintrag=eintrag, schritt="fertig")


def haerten(eintrag):
    """Passwort-Login per SSH auf Momo abschalten (nur noch Schlüssel), über das Skript im Momo-Image."""
    try:
        c = _client(eintrag["adresse"], eintrag.get("port"), eintrag.get("benutzer") or "momo")
    except Exception as e:                     # noqa: BLE001
        return _fehlertext(e)
    try:
        rc, out, err = _ausfuehren(c, f"sudo -n {HAERTEN}")
        if rc:
            return dict(ok=False, text="Auf diesem Momo fehlt das Sicherheits-Skript (älteres Image) oder sudo fragt nach "
                        f"einem Passwort. Von Hand: in /etc/ssh/sshd_config „PasswordAuthentication no“ setzen. ({err.strip()[:120]})")
        return dict(ok=True, text=out.strip() or "Passwort-Login ist aus. Momo nimmt nur noch diesen Schlüssel an.")
    finally:
        c.close()


def tailscale_momo(eintrag):
    """Tailscale auf Momo anmelden (vorinstalliert): liefert die Anmelde-Adresse, die der Nutzer im Browser öffnet."""
    try:
        c = _client(eintrag["adresse"], eintrag.get("port"), eintrag.get("benutzer") or "momo")
    except Exception as e:                     # noqa: BLE001
        return _fehlertext(e)
    try:
        rc, out, err = _ausfuehren(c, f"sudo -n {TAILSCALE_ANMELDEN}", zeit=40)
        url = next((w for w in (out + " " + err).split() if w.startswith("https://login.tailscale.com/")), None)
        if rc and not url:
            return dict(ok=False, text=f"Tailscale auf Momo ließ sich nicht starten: {(err or out).strip()[:160]}")
        return dict(ok=True, anmelden=url, text="Adresse im Browser öffnen und mit demselben Konto anmelden wie auf diesem Rechner."
                    if url else "Tailscale auf Momo ist schon angemeldet.")
    finally:
        c.close()
