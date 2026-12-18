"""Trainings-Tempo einer Stufe messen: kurzer Lauf in einen eigenen Ordner, danach Schritte je Minute aus den Zwischenständen.

  python -m momo_zwilling.tempo <stufe> [schritte]     (im CUDA-Container, wie die Kette; Vorgabe 6 Mio. Schritte)

Der Lauf setzt auf keinem Stand auf (nur das Tempo zählt) und schreibt nach ausgabe/kette_stufe<nr>_tempo_<datum>/.
Gezählt wird ab dem zweiten Zwischenstand: bis zum ersten kompiliert JAX noch.
"""
import os
import re
import subprocess
import sys
import time
from datetime import datetime

from . import pfade


def auswerten(ordner):
    staende = []
    for n in os.listdir(ordner):
        m = re.fullmatch(r"(\d{4}_\d\d_\d\d_\d{6})_(\d+)", n)
        if m:
            staende.append((datetime.strptime(m.group(1), "%Y_%m_%d_%H%M%S"), int(m.group(2))))
    staende.sort()
    if len(staende) < 3:
        return None
    (t0, s0), (t1, s1) = staende[1], staende[-1]
    return (s1 - s0) / max(1.0, (t1 - t0).total_seconds()) * 60


def main(argv):
    nr = argv[0]
    schritte = argv[1] if len(argv) > 1 else "6000000"
    ziel = os.path.join(pfade.AUSGABE, f"kette_stufe{nr}_tempo_{time.strftime('%Y%m%d_%H%M')}")
    args = [sys.executable, "-m", "playground.momo.runner", "--output_dir", ziel, "--stufe", nr, "--num_timesteps", schritte]
    r = subprocess.call(args, cwd=os.path.join(os.environ.get("MOMO_EXTERN", "/opt/extern"), "Open_Duck_Playground"))
    tempo = auswerten(ziel) if os.path.isdir(ziel) else None
    print(f"Stufe {nr}: " + (f"{tempo / 1e6:.2f} Mio. Schritte/min" if tempo else f"zu wenige Zwischenstände (Code {r})") + f", Ordner {ziel}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
