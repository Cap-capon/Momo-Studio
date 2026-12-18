"""Einstieg im Container: python -m momo_zwilling.befehl <befehl> (normal über momo_zwilling.sh)."""
import os
import subprocess
import sys
import time

if os.environ.get("MOMO_VARIANTE") == "cuda" and os.environ.get("MUJOCO_GL") == "osmesa":
    os.environ["MUJOCO_GL"] = os.environ["PYOPENGL_PLATFORM"] = "egl"

HILFE = """Momo – digitaler Zwilling
  alles       bauen + pruefen + video (Standard)
  bauen       Massen rechnen (momo_massen.yaml) und Modell bauen (momo.xml)
  massen      nur Massen
  modell      nur Modell
  pruefen     Prüfungen → ausgabe/pruefbericht.md
  video       Videos stand.mp4 und gesten.mp4
  probelauf   kurzes Training auf der CPU (Kette prüfen) + policy.mp4
  training    echtes Training (GPU-Workstation, Image momo-studio:cuda)
  kette       Lernplan Stufe für Stufe trainieren und prüfen (daten/training_stufen.yaml): kette [von bis] | kette pruefen N
  umgebung    Momo-Trainingsumgebung einmal bauen und 50 Schritte laufen lassen
  fusion      Gegenprobe mit dem Fusion-Export (fusion_export/fusion_koerper.json)
  studio      Momo-Studio (Browser-Oberfläche, Port 8080) – normal über ./momo_zwilling.sh studio
"""


def _titel(t):
    print(f"\n=== {t} ({time.strftime('%H:%M:%S')}) ===", flush=True)


def massen():
    _titel("Massen")
    from . import massen as M
    M.main()


def modell():
    _titel("Modell")
    from . import modell as Mo
    Mo.main()


def pruefen():
    _titel("Prüfen")
    from . import pruefen as P
    return P.main()


def video():
    _titel("Videos")
    from . import video as V
    V.main(("stand", "gesten"))


def umgebung():
    _titel("Trainingsumgebung")
    import jax
    import jax.numpy as jp
    from playground.momo import joystick
    env = joystick.Joystick()
    st = jax.jit(env.reset)(jax.random.PRNGKey(0))
    step = jax.jit(env.step)
    for _ in range(50):
        st = step(st, jp.zeros(env.action_size))
    print(f"Beobachtung {st.obs['state'].shape}, Aktionen {env.action_size}, Aktuatoren {env.mj_model.nu}, "
          f"Rumpfhöhe nach 1 s {float(st.data.qpos[2]):.3f} m, Belohnung {float(st.reward):.3f}, fertig {bool(st.done)}")
    return 0 if not bool(st.done) else 1


def _training(probe):
    _titel("Probelauf (CPU, wenige Schritte)" if probe else "Training")
    ziel = os.path.join(os.environ.get("MOMO_AUSGABE", "/zwilling/ausgabe"), "training", time.strftime("%Y%m%d_%H%M%S") + ("_probe" if probe else ""))
    os.makedirs(ziel, exist_ok=True)
    args = [sys.executable, "-m", "playground.momo.runner", "--output_dir", ziel]
    if probe:
        args += ["--probelauf", "--num_timesteps", os.environ.get("MOMO_PROBE_SCHRITTE", "4000")]
    else:
        args += ["--num_timesteps", os.environ.get("MOMO_SCHRITTE", "150000000")]
        if os.environ.get("MOMO_FORTSETZEN"):                  # Weitertrainieren ab Zwischenstand (Momo-Studio)
            args += ["--restore_checkpoint_path", os.environ["MOMO_FORTSETZEN"]]
            print(f"Fortsetzen ab {os.environ['MOMO_FORTSETZEN']}", flush=True)
    r = subprocess.call(args, cwd=os.path.join(os.environ.get("MOMO_EXTERN", "/opt/extern"), "Open_Duck_Playground"))
    if r == 0 and probe:
        from . import video as V
        V.policy()
    print(f"Ergebnis: {ziel}")
    return r


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "alles"
    try:
        if cmd in ("hilfe", "-h", "--help"):
            print(HILFE)
            return 0
        if cmd == "massen":
            massen()
        elif cmd == "modell":
            modell()
        elif cmd == "bauen":
            massen()
            modell()
        elif cmd == "pruefen":
            return pruefen()
        elif cmd == "video":
            video()
        elif cmd == "umgebung":
            return umgebung()
        elif cmd == "fusion":
            _titel("Gegenprobe Fusion")
            from . import fusion_abgleich
            return fusion_abgleich.main()
        elif cmd == "kette":
            _titel("Trainingskette")
            from . import kette
            return kette.main(sys.argv[2:])
        elif cmd == "studio":
            from .studio import server
            sys.argv = sys.argv[:1] + sys.argv[2:]
            server.main()
        elif cmd == "probelauf":
            return _training(True)
        elif cmd == "training":
            return _training(False)
        elif cmd == "alles":
            massen()
            modell()
            r = pruefen()
            video()
            return r
        else:
            print(f"Unbekannter Befehl: {cmd}\n{HILFE}")
            return 2
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
