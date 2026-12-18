"""Start des Momo-Studios in der Desktop-App (Electron startet dieses Skript mit dem mitgelieferten Python).

Ändert nichts am Studio selbst, nur zwei Dinge für den Betrieb als App:
  - der Server hört nur auf 127.0.0.1 (nicht im Netz sichtbar),
  - unter Windows laufen die Aufträge „bauen“/„prüfen“ ohne bash.
Aufruf: python start_studio.py <port>
"""
import os
import sys
import threading

from momo_zwilling.studio import daten as D, server as S


class _NurLokal(S.Server):
    def __init__(self, adresse, anfrage):
        super().__init__(("127.0.0.1", adresse[1]), anfrage)


S.Server = _NurLokal

if os.name == "nt":
    _befehl_alt = D.befehl

    def _befehl_windows(art):
        folge = {"bauen": ["bauen"], "pruefen": ["pruefen"], "bauen_pruefen": ["bauen", "pruefen"]}[art]
        kette = "; ".join(f"r = subprocess.call([sys.executable, '-m', 'momo_zwilling.befehl', {b!r}]); r and sys.exit(r)"
                          for b in folge)
        return [sys.executable, "-c", "import subprocess, sys; " + kette]

    D.befehl = _befehl_windows

if __name__ == "__main__":
    threading.current_thread().name = "studio"
    S.main()
