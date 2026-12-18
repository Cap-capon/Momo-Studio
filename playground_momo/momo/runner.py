# Abgeleitet von playground/open_duck_mini_v2/runner.py (Apache 2.0); Anpassung 2026 Koreva eG.
"""Training Momo: uv/python -m playground.momo.runner [--probelauf] [--num_timesteps N] [--output_dir D]

--probelauf: wenige Umgebungen und Schritte, läuft auf der CPU (Mac) in Minuten – prüft nur die Kette
(Umgebung baut, PPO läuft, Checkpoint und ONNX entstehen), keine brauchbare Policy.
"""
import argparse
import functools
import os
import pickle
import subprocess
import sys
import tempfile
from datetime import datetime

import jax
from brax.training.agents.ppo import networks as ppo_networks, train as ppo
from flax.training import orbax_utils
from orbax import checkpoint as ocp
from mujoco_playground import wrapper
from mujoco_playground.config import locomotion_params

from playground.common.runner import BaseRunner
from playground.momo import constants, gelaende, joystick, lernplan, randomize

PROBE = dict(num_envs=16, num_eval_envs=16, batch_size=16, num_minibatches=4, unroll_length=10, num_updates_per_batch=2,
             episode_length=200, num_evals=2)


def stufe(nr):
    """Eine Stufe des Lernplans (daten/training_stufen.yaml neben playground_momo/, im Container /zwilling/daten)."""
    for st in lernplan.stufen():
        if st["nr"] == nr:
            if st.get("gesperrt"):
                raise SystemExit(f"Stufe {nr} ist noch nicht trainierbar: {st['gesperrt']}")
            return st
    raise SystemExit(f"Stufe {nr} steht nicht in {lernplan.pfad()}")


class MomoRunner(BaseRunner):
    def __init__(self, args):
        super().__init__(args)
        self.env_config = joystick.default_config()
        task, anders, zufall = args.task, None, {}
        self.ppo_stufe = {}
        if args.stufe:                                 # Trainingskette: Einstellungen der Stufe aus daten/training_stufen.yaml
            st = stufe(args.stufe)
            anders, zufall = st.get("umgebung") or None, st.get("zufall") or {}
            self.ppo_stufe = dict(st.get("ppo") or {})
            if st.get("gelaende"):
                gelaende.bauen(f"stufe{st['nr']}", st["gelaende"], str(constants.MODELL))
                task = f"gelaende:stufe{st['nr']}"
                # gelaende.haus_karte.start_xy: engere Streuung um die Startplätze (Steg 6.9, 1,6 m breit); sonst 0,25 m wie bisher
                anders = dict(anders or {}, start_xy=float((st["gelaende"].get("haus_karte") or {}).get("start_xy", 0.25)))
                if st["gelaende"].get("gitter") is not None:         # Laufen überall: Start in der ebenen Mitte eines Gitterfeldes
                    g = st["gelaende"]["gitter"] or {}
                    anders = dict(anders, start_punkte=gelaende.gitter_startpunkte(st["gelaende"]),
                                  start_xy=float(g.get("start_xy", 0.15)))
                    if g.get("kurrikulum") is not None:              # Curriculum: Stufe je Startplatz, Auf-/Abstieg in joystick
                        k = g["kurrikulum"] or {}
                        punkte, stufen = gelaende.gitter_start_tabelle(st["gelaende"])
                        anders = dict(anders, start_punkte=punkte, start_stufe=stufen, kurrikulum=True,
                                      kurrikulum_stufen=len(gelaende.KURR_ARTEN["rampe"]),
                                      kurrikulum_auf_s=float(k.get("auf_s", 8.0)), kurrikulum_auf_m=float(k.get("auf_m", 0.6)),
                                      kurrikulum_ab_stuerze=int(k.get("ab_stuerze", 1)),
                                      welt_p=float(k.get("welt_p", 0.4)))
            print(f"Stufe {st['nr']} „{st['name']}“: Boden {task}, Umgebung {anders}, Zufall {zufall}", flush=True)
        self.env = joystick.Joystick(task=task, config_overrides=anders)
        self.eval_env = joystick.Joystick(task=task, config_overrides=anders)
        self.randomizer = randomize.make(self.env.mj_model, reibung=tuple(zufall.get("reibung", (0.4, 1.2))),
                                         greifer_last_kg=float(zufall.get("greifer_last_kg", 0.0)),
                                         weich=tuple(zufall["weich"]) if zufall.get("weich") else None,
                                         akku=tuple(zufall["akku"]) if zufall.get("akku") else None,
                                         motor_schwach_p=float(zufall.get("motor_schwach_p", 0.0)),
                                         masse=tuple(zufall["masse"]) if zufall.get("masse") else None,
                                         oberschenkel_kg=float(zufall.get("oberschenkel_kg", 0.0)),
                                         ball_dm=tuple(zufall["ball_dm"]) if zufall.get("ball_dm") else None,
                                         gitter_reibung=tuple(zufall["gitter_reibung"]) if zufall.get("gitter_reibung") else None)
        self.action_size = self.env.action_size
        self.obs_size = int(self.env.observation_size["state"][0])
        self.restore_checkpoint_path = args.restore_checkpoint_path
        self.probe = args.probelauf
        print(f"Momo: Beobachtung {self.obs_size}, Aktionen {self.action_size} (Policy), Aktuatoren {self.env.mj_model.nu}")

    def progress_callback(self, num_steps, metrics):
        """Wie BaseRunner, aber auch für Trainingsmetriken (ppo log_training_metrics, ohne eval/…): alle Werte nach
        TensorBoard, STEP-Zeile nur bei Auswertungen (kette/fern lesen sie), dazu die mittlere Curriculum-Stufe der
        Trainings-Umgebungen (die Auswertung startet jedes Mal bei Stufe 0 und sagt darüber nichts)."""
        for k, v in metrics.items():
            self.writer.add_scalar(k, v, num_steps)
        if "eval/episode_reward" in metrics:
            print("-----------")
            print(f'STEP: {num_steps} reward: {metrics["eval/episode_reward"]} reward_std: {metrics["eval/episode_reward_std"]}')
            print("-----------", flush=True)
        stufe, schritte = metrics.get("episode/kurrikulum_stufe"), metrics.get("episode/kurrikulum_schritt")
        if stufe is not None and schritte:
            print(f"KURRIKULUM: {num_steps} mittlere Stufe {float(stufe) / float(schritte):.2f}", flush=True)

    def policy_params_fn(self, current_step, make_policy, params):
        """Checkpoint wie BaseRunner, den ONNX-Export aber in einem eigenen Prozess ohne GPU. Im Trainingsprozess legte
        TensorFlow (tf2onnx/Grappler) bei jedem Export eigene CUDA-Sitzungen an; neben Training und Studio blieben dafür
        100–200 MB, und Stufe 30 stürzte nach dem dritten Export in libcuda ab (Signal 11)."""
        d = datetime.now().strftime("%Y_%m_%d_%H%M%S")
        pfad = f"{self.output_dir}/{d}_{current_step}"
        print(f"Saving checkpoint (step: {current_step}): {pfad}")
        ocp.PyTreeCheckpointer().save(pfad, params, force=True, save_args=orbax_utils.save_args_from_target(params))
        with tempfile.NamedTemporaryFile(suffix=".pkl", delete=False) as f:
            pickle.dump((jax.device_get(params), self.action_size, self.ppo_params, self.obs_size), f)
        try:
            r = subprocess.run([sys.executable, "-m", "playground.momo.onnx_cpu", f.name, pfad + ".onnx"],
                               env=dict(os.environ, CUDA_VISIBLE_DEVICES="", JAX_PLATFORMS="cpu"), timeout=600)
            if r.returncode != 0:
                print(f"ONNX-Export fehlgeschlagen (Code {r.returncode}), Checkpoint bleibt: {pfad}", flush=True)
        finally:
            os.remove(f.name)

    def train(self) -> None:
        self.ppo_params = locomotion_params.brax_ppo_config("BerkeleyHumanoidJoystickFlatTerrain")
        p = dict(self.ppo_params)
        if self.probe:
            p.update(PROBE)
        elif self.ppo_stufe:
            p.update(self.ppo_stufe)                   # yaml ppo: z. B. num_envs für Gelände-Stufen (Höhenfeld braucht mehr GPU-Speicher)
        network_factory = functools.partial(ppo_networks.make_ppo_networks, **p.pop("network_factory")) \
            if "network_factory" in p else ppo_networks.make_ppo_networks
        p["num_timesteps"] = self.num_timesteps
        print(f"PPO: {p}")
        train_fn = functools.partial(ppo.train, **p, network_factory=network_factory, randomization_fn=self.randomizer,
                                     progress_fn=self.progress_callback, policy_params_fn=self.policy_params_fn,
                                     restore_checkpoint_path=self.restore_checkpoint_path)
        train_fn(environment=self.env, eval_env=self.eval_env, wrap_env_fn=wrapper.wrap_for_brax_training)


def main() -> None:
    ap = argparse.ArgumentParser(description="Momo Training")
    ap.add_argument("--output_dir", default="checkpoints")
    ap.add_argument("--num_timesteps", type=int, default=150_000_000)
    ap.add_argument("--task", default="flat_terrain")
    ap.add_argument("--restore_checkpoint_path", default=None)
    ap.add_argument("--probelauf", action="store_true")
    ap.add_argument("--stufe", type=float, default=0, help="Stufe der Trainingskette (daten/training_stufen.yaml)")
    args = ap.parse_args()
    MomoRunner(args).train()


if __name__ == "__main__":
    main()
