# Copyright 2025 DeepMind Technologies Limited
# Copyright 2025 Antoine Pirrone - Steve Nguyen
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# ==============================================================================
"""Joystick-Aufgabe für Momo (abgeleitet von open_duck_mini_v2/joystick.py, Apache 2.0; Anpassung 2026 Koreva eG).

Unterschiede zum Original:
- Modell momo.xml mit 26 Gelenken. Die Policy steuert wie im Original 14 Gelenke (Beine + Hals/Kopf, gleiche Reihenfolge,
  gleiche Beobachtung → kompatibel mit Open_Duck_Mini_Runtime auf dem Rückenmark).
- Antennen und Arme (12 Gelenke) fahren zufällige Stellungen aus gesten.json (Gestenplan), langsam überblendet.
  So lernt die Policy, Armbewegungen auszugleichen, ohne die Arme zu kennen (Arme hängen am Jetson, nicht am Rückenmark).
- Kopfbefehle in Momos Grenzen (gesten.py), Summenregel Hals + Kopf nicken −30 … +20°.
- Rauschen je Gelenk nach Namen (Original indizierte die 10 Beingelenke in einem 14er-Vektor).
"""

import functools
from typing import Any, Dict, Optional, Union
import jax
import jax.numpy as jp
from ml_collections import config_dict
import mujoco
from mujoco import mjx
from mujoco.mjx._src import math
import numpy as np

from mujoco_playground._src import mjx_env
from mujoco_playground._src.collision import geoms_colliding

from . import constants
from . import base as momo_base

# from playground.common.utils import LowPassActionFilter
from playground.common.poly_reference_motion import PolyReferenceMotion
from playground.common.rewards import (
    reward_tracking_lin_vel,
    reward_tracking_ang_vel,
    cost_torques,
    cost_action_rate,
    cost_stand_still,
    reward_alive,
)
from playground.open_duck_mini_v2.custom_rewards import reward_imitation

# if set to false, won't require the reference data to be present and won't compute the reference motions polynoms for nothing
USE_IMITATION_REWARD = True
KANTE_RAND = 0.03       # m: Fußmitte bis so weit neben dem Quader zählt noch als darauf (Fuß steht halb auf der Kante)
KANTE_KONTAKT = 0.006   # m: Fußpunkt höchstens so hoch über der Oberkante (wie im Stand auf ebenem Boden) = Kontakt
USE_MOTOR_SPEED_LIMITS = True


def default_config() -> config_dict.ConfigDict:
    return config_dict.create(
        ctrl_dt=0.02,
        sim_dt=0.002,
        episode_length=1000,
        action_repeat=1,
        action_scale=0.25,
        dof_vel_scale=0.05,
        history_len=0,
        soft_joint_pos_limit_factor=0.95,
        max_motor_velocity=5.24,  # rad/s
        noise_config=config_dict.create(
            level=1.0,  # Set to 0.0 to disable noise.
            action_min_delay=0,  # env steps
            action_max_delay=3,  # env steps
            imu_min_delay=0,  # env steps
            imu_max_delay=3,  # env steps
            scales=config_dict.create(
                hip_pos=0.03,  # rad, for each hip joint
                knee_pos=0.05,  # rad, for each knee joint
                ankle_pos=0.08,  # rad, for each ankle joint
                joint_vel=2.5,  # rad/s # Was 1.5
                gravity=0.1,
                linvel=0.1,
                gyro=0.1,
                accelerometer=0.05,
            ),
        ),
        reward_config=config_dict.create(
            scales=config_dict.create(
                tracking_lin_vel=2.5,
                tracking_ang_vel=6.0,
                torques=-1.0e-3,
                action_rate=-0.5,  # was -1.5
                stand_still=-0.2,  # was -1.0 TODO try to relax this a bit ?
                alive=20.0,
                imitation=1.0,
                tracking_head=0.0,  # Momo: Kopf folgt dem Befehl (Trainingskette ab Stufe 2: 3.0)
                arme_ruhe=0.0,  # Momo Stufe 7: Strafe für freie Arme außerhalb der Grundstellung, nur bei sicherem Stand voll
                aufrichten=0.0,  # Momo Aufstehen: Rumpf aufrecht und auf Standhöhe
                pfad=0.0,  # Momo Balken/schmaler Pfad: Rumpf über einem Balken (Geoms kante_balken_*)
                haltung=0.0,  # Momo Stufe 21: Rumpfhöhe der befohlenen Haltung (sitzen/liegen), aufrecht
                weich=0.0,  # Momo Stufe 21: Strafe für schnelles Absacken (senkrechte Rumpfgeschwindigkeit²) bei Haltungsbefehl
                ball=0.0,  # Momo Stufe 22: Ball rollt in Zielrichtung, Momo nah am Ball
                rumpf_lage=0.0,  # Momo Gangbild: Strafe Rumpf gekippt (seitlich und vor/zurück) und Kipp-Drehrate
                seitschwanken=0.0,  # Momo Gangbild: Strafe seitliche Rumpfgeschwindigkeit, soweit nicht befohlen
                fusshoehe=0.0,  # Momo Gangbild: Belohnung beim Aufsetzen, wenn der Fuß im Schwung fusshoehe_ziel erreichte
                sanft=0.0,  # Momo Sicherheit: Strafe für Sinken/Steigen schneller als sanft_vz_max, Gelenktempo und Moment nahe der Servogrenze
                tempo_genau=0.0,  # Momo Stufe 12.7: Strafe für Abweichung als Anteil des Befehls in beide Richtungen (zu langsam und zu schnell)
                stillstand=0.0,  # Momo Stufe 12.6: Strafe, wenn er einen befohlenen (auch kleinen) Wert nicht erreicht oder falsch herum geht
            ),
            # Stufe 7: die Strafe arme_ruhe wird mit
            # exp(−(Neigung/σ)² − (Drehrate/σ)²) gewichtet und ist direkt nach einem Stoß schwach (Zeitkonstante in s).
            arme_ruhe_neigung=0.12,  # rad
            arme_ruhe_drehrate=1.2,  # rad/s
            arme_ruhe_nach_stoss=0.5,  # s
            tracking_sigma=0.01,  # was working at 0.01
            head_sigma=0.05,  # rad²: Summe der Quadrate der vier Kopfabweichungen, bei der die Belohnung auf 1/e fällt
        ),
        push_config=config_dict.create(
            enable=True,
            interval_range=[5.0, 10.0],
            magnitude_range=[0.1, 1.0],
        ),
        lin_vel_x=[-0.15, 0.15],
        lin_vel_y=[-0.2, 0.2],
        ang_vel_yaw=[-1.0, 1.0],  # [-1.0, 1.0]
        # Momo (gesten.py GRENZEN, 06_Training_Sim2Real.md): Hals −20 … +35°, Kopf nicken −40 … +45°, gieren ±35°, rollen ±30°
        neck_pitch_range=[-0.349, 0.611],
        head_pitch_range=[-0.698, 0.785],
        head_yaw_range=[-0.611, 0.611],
        head_roll_range=[-0.524, 0.524],
        head_pitch_sum_range=[-0.524, 0.349],  # Hals + Kopf nicken −30 … +20°
        gesten_dauer_range=[0.6, 2.0],  # s je Überblendung
        gesten_ruhe_p=0.3,  # Anteil Ruhestellung
        head_range_factor=1.0,  # to make it easier
        start_xy=0.05,  # m: Startplatz zufällig um die Mitte (Gelände: die ebene Mitte hat 0,45 m Radius)
        start_punkte=[],
        # Curriculum: start_stufe je Startplatz (Gitterstufe 0 …, −1 = Welt). Jede Umgebung hat eine Stufe, steigt
        # nach kurrikulum_auf_s ohne Sturz auf, mit Sturz ab, und startet nach jedem Ende neu an einem Platz ihrer Stufe
        # (mit welt_p in einer Welt). Ohne kurrikulum bleibt der Start je Umgebung wie bisher.
        kurrikulum=False,
        start_stufe=[],
        kurrikulum_stufen=5,
        kurrikulum_auf_s=8.0,
        kurrikulum_auf_m=0.6,  # Aufstieg nur mit so viel zurückgelegtem Weg im Abschnitt (aufsummiert; stehen bleiben zählt nicht)
        kurrikulum_ab_stuerze=1,  # Abstieg erst nach so vielen Stürzen in Folge (ein sturzfreier Abschnitt setzt zurück)
        welt_p=0.4,
        null_gewicht=1.0,  # Faktor auf die Stillstand-Drift bei Nullbefehl in tempo_genau
        # Tragen: Gewicht in einer oder beiden Händen als Kraft −m·g am Finger, je Arm 0 …
        # last_kg_max, wechselt alle last_wechsel_range Sekunden (aufnehmen/abgeben als Sprung). Ein Arm mit Last gehört dem
        # Gehirn (arm_nutzer = 1), die Policy bewegt ihn nicht.
        last_kg_max=0.0,
        last_p=0.6,
        last_wechsel_range=[2.0, 6.0],
        last_nah_ab_kg=0.0,  # ab dieser Last trägt der Arm nah am Körper (Oberarm hängt, Ellbogen 90°); 0 = aus
        trage_haltung=[0.0, 0.14, -1.5708, 0.0],  # rad: Schulter nicken, Schulter seit, Ellbogen, Handgelenk (Greifer bleibt)  # [[x, y], …] oder [[x, y, z], …] m: Startplätze, je Episode einer zufällig (dazu start_xy); leer = Mitte
        # Kopf direkt (wie Original-Duck und Studio): Kopfbefehl[3:7] geht an die Kopfservos, die Policy lernt damit zu laufen.
        # Aus = altes Verhalten (Policy stellt den Kopf selbst). Grenzen kommen aus daten/training_stufen.yaml (kopf:),
        # hier 0, damit ohne Angabe nichts bewegt wird.
        kopf_direkt=False,
        kopf_hals=[0.0, 0.0],  # rad [min, max]
        kopf_nicken=[0.0, 0.0],
        kopf_gieren=[0.0, 0.0],
        kopf_rollen=[0.0, 0.0],
        kopf_tempo=1.0,  # rad/s
        kopf_auto_p=0.0,  # Anteil der Kopfabschnitte mit Studio-Kopfautomatik (Gier = vorhalt × wz + 0,5 × atan2(vy, |vx|))
        kopf_auto_vorhalt_s=0.35,
        kopf_auto_gier_grad=20.0,
        kopf_wechsel_range=[0.5, 3.0],  # s bis zum nächsten Kopfziel
        kopf_ruhe_p=0.2,  # Anteil Kopf gerade
        kopf_laufen_faktor=1.0,  # Anteil des Ausschlags beim Laufen (Studio KOPF_LAUFEN)
        # Hals am Jetson: Den Kopf fährt der Jetson (hals.py), das Rückenmark meldet der Policy nur die
        # gemeldete Stellung und deren Geschwindigkeit. Darum fährt der Kopf hier Verläufe wie hals.py, die Beobachtung sieht
        # die Meldung im Takt des Jetson, und die Kopf-Ausgabe der Policy ist fest kopf_j_aktion (die ONNX-Hülle gibt am Gerät
        # denselben Wert aus). Fest statt 0: die Policy liest ihre Kopf-Ausgabe als letzte Aktion wieder ein; Stufe-30-Policies
        # geben dort etwa −0,7 … +0,7 aus und bleiben mit 0 stehen.
        kopf_jetson=False,
        kopf_j_aktion=[0.0, 0.0, 0.0, 0.0],
        kopf_j_grad=[[-20.0, 35.0], [-40.0, 45.0], [-35.0, 35.0], [-30.0, 30.0]],   # Hals, nicken, drehen, rollen (gesten.GRENZEN)
        kopf_j_summe_grad=[-30.0, 20.0],                                            # Hals + Kopf nicken (gesten.regelverstoesse)
        kopf_j_v_grad=30.0,
        kopf_j_a_grad=120.0,
        # still, Laufblick, Folgen in Schritten, Umschauen, Nicken, Schütteln, Ziel verfolgen (Mensch/Tier), Rand
        kopf_j_fall_p=[0.10, 0.20, 0.15, 0.15, 0.05, 0.05, 0.20, 0.10],
        kopf_j_fall_s=[2.0, 6.0],
        kopf_j_halb_p=0.15,          # ganze Episode im 50-%-Bereich (Gelenke noch nicht eingerichtet)
        kopf_j_meldung_hz=[25.0, 35.0],
        kopf_j_meldung_aus_p=0.1,    # Abschnitt ohne Meldung: Stellung bleibt stehen, Geschwindigkeit nach kopf_j_frisch_s 0
        kopf_j_frisch_s=0.5,
        kopf_j_bild_s=[0.25, 0.6],   # Folgen in Schritten: Zeit bis zum nächsten Kamerabild
        # Arme direkt (Lernplan ab Stufe 3): statt nur Gesten-Keyframes auch beliebige Armstellungen im Bereich der yaml
        # (Block arme:, lernplan.py), wie wenn der Nutzer die Arme per Knüppel stellt. Grenzen je Arm in rad, beide Seiten gleich.
        arme_direkt=False,
        arme_unten=[0.0, 0.0, 0.0, 0.0, 0.0],  # Schulter nicken, Schulter seit, Ellbogen, Handgelenk, Greifer
        arme_oben=[0.0, 0.0, 0.0, 0.0, 0.0],
        arme_p=0.6,  # Anteil freier Armstellungen gegenüber Gesten-Keyframes
        arme_ecken_p=0.3,  # Anteil davon mit jedem Gelenk am Rand (große, schnelle Wechsel)
        # Arme in der Policy: 10 Aktionen mehr (Armgelenke).
        # Je Arm ein Schalter „Nutzer steuert“: dann fährt der Arm die Geste bzw. Nutzerstellung wie bisher und die
        # Policy-Ausgabe für diesen Arm zählt nicht. Beobachtung hinten angehängt (32 Werte), damit ältere Stufen
        # mit warmstart_arme.py übernommen werden können.
        arme_policy=False,
        arme_scale=0.6,  # rad je Aktionseinheit um die Grundstellung der Arme
        arme_nutzer_p=0.5,  # Anteil der Gestenabschnitte, in denen ein Arm „vom Nutzer belegt“ ist (je Arm gewürfelt)
        # Erweiterter Lernplan. Standardwerte = Verhalten wie bisher.
        kommando_wechsel_range=[10.0, 10.0],  # s bis zum nächsten Fahrbefehl (bisher fest 10 s); kurz = abrupte Wechsel
        start_liegend_p=0.0,  # Anteil der Episoden, die im Liegen beginnen (Bauch, Rücken, links, rechts) – Aufstehen
        sturz_ende=True,  # False: Episode endet beim Umkippen nicht (Aufstehen üben)
        # Stufe 21/22: Beobachtung um 7 Werte erweitert (hinter den Arm-Werten): Haltungsbefehl
        # [sitzen, liegen] vom Gehirn und Ball relativ zu Momo [x, y, vx, vy, gesehen] (vom Gehirn aus der Kamera).
        # Wann Momo sich hinsetzt (STOP, Akku leer), entscheiden Rückenmark/Gehirn-Regeln, die Policy führt es nur weich aus.
        # Sicherheit beim Hinsetzen, Hinlegen, Aufstehen: Rumpf höchstens so schnell auf/ab, Servos nicht am Limit
        sanft_vz_max=0.15,  # m/s
        sanft_anteil=0.8,  # ab diesem Anteil von Höchsttempo (max_motor_velocity) bzw. Höchstmoment (forcerange) kostet es
        befehle_erweitert=False,
        haltung_p=0.0,  # Anteil der Befehlsabschnitte mit Haltungsbefehl (je zur Hälfte sitzen und liegen)
        sitz_hoehe=0.11,  # m Rumpfhöhe beim Sitzen (tiefe Hocke; Momos Rumpf hat in der Simulation keinen Bodenkontakt)
        lieg_hoehe=0.08,  # m Rumpfhöhe beim Hinlegen (tiefste Hocke)
        haltung_sigma=0.015,  # m Breite der Belohnung um die Zielhöhe (21.1: 0,04)
        haltung_fortschritt=0.0,  # Gewicht des linearen Anteils Standhöhe → Zielhöhe (21.1: 0,5)
        tempo_genau_seit=1.5,  # Gewicht der Seitenachse in tempo_genau
        null_p=0.0,  # Anteil Nullbefehl, nach langsam_p gewürfelt (stillstehen üben)
        langsam_p=0.0,  # Stufe 12.6: Anteil sehr langsamer Einzelbefehle (alle Richtungen und Drehen)
        # oben in der Konfiguration, nicht in reward_config: joystick liest sie als self._config.…, die yaml setzt sie so
        fusshoehe_ziel=0.035,  # m
        nachahmung_bis=0.0,  # m/s: über diesem Tempo blendet die Nachahmung über 0,08 m/s aus (0 = immer voll); die Vorlage reicht bis 0,22
        ball_tracking_aus=False,  # im Ballmodus „Tempo folgen“ abschalten (6.4, 22.1)
        ball_reichweite=0.25,  # m: Abklingweite der Nähe-Belohnung (6.4, 22.1: 1,0)
        ball_anlauf=0.0,  # Gewicht „auf den Ball zugehen“ (6.4, 22.1: 1,0)
        ball_modus_p=0.5,  # mit Ball in der Szene: Anteil der Episoden „Ball schieben“ (Fahrbefehl 0, Ball gesehen = 1),
                           # sonst normal laufen und den Ball nicht beachten (Ball gesehen = 0)
    )


class Joystick(momo_base.MomoEnv):
    """Track a joystick command."""

    def __init__(
        self,
        task: str = "flat_terrain",
        config: config_dict.ConfigDict = default_config(),
        config_overrides: Optional[Dict[str, Union[str, int, list[Any]]]] = None,
    ):
        super().__init__(
            xml_path=constants.task_to_xml(task).as_posix(),
            config=config,
            config_overrides=config_overrides,
        )
        self._post_init()

    def _post_init(self) -> None:

        self._init_q = jp.array(self._mj_model.keyframe("home").qpos)
        # --- Momo: Policy-Gelenke (14) und Gesten-Gelenke (12)
        akt = [self._mj_model.actuator(k).name for k in range(self._mj_model.nu)]
        self._pol_ids = jp.array([akt.index(n) for n in constants.POLICY_JOINTS])
        self._tau_max = jp.array(np.maximum(self._mj_model.actuator_forcerange[np.array(self._pol_ids), 1], 1e-3))   # Servogrenze je Policy-Gelenk
        self._ges_ids = jp.array([akt.index(n) for n in constants.GESTEN_JOINTS])
        self._pol_qpos_addr = jp.array([self._mj_model.joint(n).qposadr[0] for n in constants.POLICY_JOINTS])
        self._pol_qvel_addr = jp.array([self._mj_model.joint(n).dofadr[0] for n in constants.POLICY_JOINTS])
        self._ges_qpos_addr = jp.array([self._mj_model.joint(n).qposadr[0] for n in constants.GESTEN_JOINTS])
        self._arm_ids = jp.array([akt.index(n) for n in constants.ARM_JOINTS])
        self._tau_max_arm = jp.array(np.maximum(self._mj_model.actuator_forcerange[np.array(self._arm_ids), 1], 1e-3))
        self._arm_qpos_addr = jp.array([self._mj_model.joint(n).qposadr[0] for n in constants.ARM_JOINTS])
        self._arm_qvel_addr = jp.array([self._mj_model.joint(n).dofadr[0] for n in constants.ARM_JOINTS])
        self._finger_ids = jp.array([self._mj_model.body(n).id for n in ("left_finger", "right_finger")])
        self._default_full = jp.array(self._mj_model.keyframe("home").ctrl)
        self._ges_posen = jp.array(np.load(constants.MODELL / "gesten_posen.npy"))  # [P, 12], Zeile 0 = Ruhe
        self.backlash_idx_to_add = list(range(len(constants.POLICY_JOINTS)))
        self._default_actuator = self._default_full[self._pol_ids]  # Momo: nur die Policy-Gelenke
        self._ohne_kopf = jp.ones(len(constants.POLICY_JOINTS)).at[5:9].set(0.0)   # Kopfkräfte macht der Jetson, nicht die Policy
        self._arm_ruhe = self._ges_posen[0, 2:]                     # Grundstellung der Arme (Gesten-Zeile 0)
        arm_lo, arm_hi = self._mj_model.jnt_range[[self._mj_model.joint(n).id for n in constants.ARM_JOINTS]].T
        self._arm_lo, self._arm_hi = jp.array(arm_lo), jp.array(arm_hi)

        if USE_IMITATION_REWARD:
            self.PRM = PolyReferenceMotion(
                "playground/open_duck_mini_v2/data/polynomial_coefficients.pkl"
            )

        # Note: First joint is freejoint.
        # get the range of the joints
        self._lowers, self._uppers = self.mj_model.jnt_range[1:].T
        c = (self._lowers + self._uppers) / 2
        r = self._uppers - self._lowers
        self._soft_lowers = c - 0.5 * r * self._config.soft_joint_pos_limit_factor
        self._soft_uppers = c + 0.5 * r * self._config.soft_joint_pos_limit_factor

        # weights for computing the cost of each joints compared to a reference pose
        self._weights = jp.array(
            [
                1.0,
                1.0,
                0.01,
                0.01,
                1.0,  # left leg.
                # 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, #head
                1.0,
                1.0,
                0.01,
                0.01,
                1.0,  # right leg.
            ]
        )

        self._njoints = self._mj_model.njnt  # number of joints
        self._actuators = len(constants.POLICY_JOINTS)  # Momo: Bein- und Kopfgelenke (14), nicht nu (26)
        self._n_akt = self.action_size                  # Aktionen der Policy: 14, mit arme_policy 24

        self._torso_body_id = self._mj_model.body(constants.ROOT_BODY).id
        self._torso_mass = self._mj_model.body_subtreemass[self._torso_body_id]
        self._site_id = self._mj_model.site("imu").id

        self._feet_site_id = np.array(
            [self._mj_model.site(name).id for name in constants.FEET_SITES]
        )
        self._floor_geom_id = self._mj_model.geom("floor").id
        # Keilrampen (Stufe 6.2, Geoms keil_*): schräge Flächen, Fußkontakt über die Kollision selbst (wenige Keile)
        self._keil_ids = [i for i in range(self._mj_model.ngeom) if (self._mj_model.geom(i).name or "").startswith(("keil_", "flaeche_"))]
        # Quader des Lernplans (gelaende.py, Geoms kante_*): Fußkontakt über die Höhe unter dem Fuß statt je Quader ein
        # Kollisionspaar abzufragen. Spalten: Mitte x, Mitte y, halbe Breite x, halbe Breite y, Oberkante (achsparallel).
        kanten = [i for i in range(self._mj_model.ngeom) if (self._mj_model.geom(i).name or "").startswith("kante_")]
        self._kanten = None
        balken = [i for i in range(self._mj_model.ngeom) if (self._mj_model.geom(i).name or "").startswith("kante_balken_")]
        self._balken = jp.array(np.c_[self._mj_model.geom_pos[balken][:, :2], self._mj_model.geom_size[balken][:, :2]]) if balken else None
        self._ball_q = self._ball_v = None
        if self._config.befehle_erweitert and mujoco.mj_name2id(self._mj_model, mujoco.mjtObj.mjOBJ_BODY, "ball") >= 0:
            j = self._mj_model.body("ball").jntadr[0]
            self._ball_q, self._ball_v = int(self._mj_model.jnt_qposadr[j]), int(self._mj_model.jnt_dofadr[j])
            self._ball_geom = self._mj_model.geom("ball_geom").id
            self._ball_r = float(self._mj_model.geom_size[self._ball_geom][0])   # 6.4: Studio-Ball 10 cm
        # Start auf dem Balken: um dessen Höhe höher, sonst stecken die Füße im Balken
        self._start_dz = float(2 * self._mj_model.geom_size[balken][:, 2].max()) if balken else 0.0
        if kanten:
            gp, gs = self._mj_model.geom_pos[kanten], self._mj_model.geom_size[kanten]
            self._kanten = jp.array(np.stack([gp[:, 0], gp[:, 1], gs[:, 0] + KANTE_RAND, gs[:, 1] + KANTE_RAND, gp[:, 2] + gs[:, 2]], 1))
            d = mujoco.MjData(self._mj_model)
            mujoco.mj_resetDataKeyframe(self._mj_model, d, self._mj_model.key("home").id)
            mujoco.mj_forward(self._mj_model, d)
            self._fuss_null = float(d.site_xpos[[self._mj_model.site(n).id for n in constants.FEET_SITES], 2].mean())
        self._feet_geom_id = np.array(
            [self._mj_model.geom(name).id for name in constants.FEET_GEOMS]
        )
        self._fuss_teile = constants.fuss_kontakt_geoms(self._mj_model)   # Bodenkontakt je Fuß (Sohlen-Kugeln)

        foot_linvel_sensor_adr = []
        for site in constants.FEET_SITES:
            sensor_id = self._mj_model.sensor(f"{site}_global_linvel").id
            sensor_adr = self._mj_model.sensor_adr[sensor_id]
            sensor_dim = self._mj_model.sensor_dim[sensor_id]
            foot_linvel_sensor_adr.append(
                list(range(sensor_adr, sensor_adr + sensor_dim))
            )
        self._foot_linvel_sensor_adr = jp.array(foot_linvel_sensor_adr)

        # # noise in the simu?
        qpos_noise_scale = np.zeros(self._actuators)
        for idx, j in enumerate(constants.POLICY_JOINTS):  # Momo: nach Namen
            if "_hip" in j:
                qpos_noise_scale[idx] = self._config.noise_config.scales.hip_pos
            elif "_knee" in j:
                qpos_noise_scale[idx] = self._config.noise_config.scales.knee_pos
            elif "_ankle" in j:
                qpos_noise_scale[idx] = self._config.noise_config.scales.ankle_pos
        self._qpos_noise_scale = jp.array(qpos_noise_scale)

        # self.action_filter = LowPassActionFilter(
        #     1 / self._config.ctrl_dt, cutoff_frequency=37.5
        # )

    # --- Momo: die Basisfunktionen sollen nur die 14 Policy-Gelenke sehen
    @property
    def action_size(self) -> int:
        return len(constants.POLICY_JOINTS) + (len(constants.ARM_JOINTS) if self._config.arme_policy else 0)

    def get_actuator_joints_qpos(self, data: jax.Array) -> jax.Array:
        return data[self._pol_qpos_addr]

    def set_actuator_joints_qpos(self, new_qpos: jax.Array, qpos: jax.Array) -> jax.Array:
        return qpos.at[self._pol_qpos_addr].set(new_qpos)

    def get_actuator_joints_qvel(self, data: jax.Array) -> jax.Array:
        return data[self._pol_qvel_addr]

    def get_actuator_backlash_qpos(self, data: jax.Array) -> jax.Array:
        return jp.array([])

    def _neue_geste(self, rng, info):
        """Nächste Zielstellung der Gesten-Gelenke (Ruhe mit p = gesten_ruhe_p, sonst zufälliger Keyframe; mit arme_direkt
        mit p = arme_p eine freie Armstellung im Bereich der yaml, Antennen aus dem Keyframe)."""
        r1, r2, r3, r4, r5, r6, r7 = jax.random.split(rng, 7)
        idx = jax.random.randint(r1, (), 1, self._ges_posen.shape[0])
        idx = jp.where(jax.random.bernoulli(r2, p=self._config.gesten_ruhe_p), 0, idx)
        dauer = jax.random.uniform(r3, minval=self._config.gesten_dauer_range[0], maxval=self._config.gesten_dauer_range[1])
        pose = self._ges_posen[idx]
        if self._config.arme_direkt:
            c = self._config
            unten, oben = jp.tile(jp.array(c.arme_unten), 2), jp.tile(jp.array(c.arme_oben), 2)
            frei = jax.random.uniform(r4, (10,), minval=unten, maxval=oben)
            ecke = jp.where(jax.random.bernoulli(r5, 0.5, (10,)), oben, unten)
            arme = jp.where(jax.random.bernoulli(r6, c.arme_ecken_p), ecke, frei)
            pose = jp.where(jax.random.bernoulli(r7, c.arme_p), pose.at[2:].set(arme), pose)
        return pose, dauer

    def _last_wuerfeln(self, rng):
        if not self._config.last_kg_max:
            return jp.zeros(2)
        k1, k2 = jax.random.split(rng)
        return jax.random.bernoulli(k1, self._config.last_p, (2,)) * jax.random.uniform(k2, (2,), minval=0.0, maxval=self._config.last_kg_max)

    def _last_schritt(self, rng, info):
        """Last je Arm nach last_wechsel_range neu würfeln (aufnehmen oder abgeben); Arm mit Last gehört dem Gehirn."""
        c = self._config
        wechsel = info["last_rest"] <= 0
        dauer = jp.round(jax.random.uniform(jax.random.fold_in(rng, 1), minval=c.last_wechsel_range[0], maxval=c.last_wechsel_range[1]) / self.dt)
        info["last"] = jp.where(wechsel, self._last_wuerfeln(jax.random.fold_in(rng, 2)), info["last"])
        info["last_rest"] = jp.where(wechsel, dauer.astype(jp.int32), info["last_rest"] - 1)
        info["arm_nutzer"] = jp.maximum(info["arm_nutzer"], (info["last"] > 0).astype(jp.float32))

    def _arm_nutzer_wuerfeln(self, rng):
        """Je Arm 1 = „Nutzer steuert“ (Geste oder Knüppel), 0 = die Policy darf den Arm bewegen."""
        if not self._config.arme_policy:
            return jp.ones(2)
        return jax.random.bernoulli(rng, self._config.arme_nutzer_p, (2,)).astype(jp.float32)

    def _gesten_schritt(self, rng, info):
        phase = info["ges_phase"] + self.dt / info["ges_dauer"]
        nach_neu, dauer_neu = self._neue_geste(rng, info)
        fertig = phase >= 1.0
        info["ges_von"] = jp.where(fertig, info["ges_nach"], info["ges_von"])
        info["ges_nach"] = jp.where(fertig, nach_neu, info["ges_nach"])
        info["ges_dauer"] = jp.where(fertig, dauer_neu, info["ges_dauer"])
        info["ges_phase"] = jp.where(fertig, 0.0, phase)
        if self._config.arme_policy:
            info["arm_nutzer"] = jp.where(fertig, self._arm_nutzer_wuerfeln(jax.random.fold_in(rng, 7)), info["arm_nutzer"])
        w = info["ges_phase"]
        w = w * w * (3 - 2 * w)  # weich ein- und ausblenden
        return info["ges_von"] + (info["ges_nach"] - info["ges_von"]) * w

    def _kurr_platz(self, rng, stufe):
        """Startplatz [x, y, z] zur Stufe: mit welt_p ein Weltplatz, sonst ein Gitterfeld der Stufe (gleich wahrscheinlich)."""
        punkte = jp.array(self._config.start_punkte, dtype=jp.float32)
        st = jp.array(self._config.start_stufe, dtype=jp.int32)
        kw, kp = jax.random.split(rng)
        welt = jax.random.bernoulli(kw, self._config.welt_p) & jp.any(st < 0)
        w = jp.where(welt, st < 0, st == stufe).astype(jp.float32)
        w = jp.where(jp.sum(w) > 0, w, (st >= 0).astype(jp.float32))
        return punkte[jax.random.choice(kp, punkte.shape[0], p=w / jp.sum(w))]

    def _kurr_basis(self, rng, punkt):
        """Floating-Base-qpos (7) für einen Startplatz wie in reset: Streuung start_xy, Höhe des Platzes, zufällige Blickrichtung."""
        k1, k2 = jax.random.split(rng)
        a = self._floating_base_qpos_addr
        dxy = jax.random.uniform(k1, (2,), minval=-self._config.start_xy, maxval=self._config.start_xy) + punkt[:2]
        yaw = jax.random.uniform(k2, (1,), minval=-3.14, maxval=3.14)
        quat = math.quat_mul(self._init_q[a + 3:a + 7], math.axis_angle_to_quat(jp.array([0, 0, 1]), yaw))
        z = self._init_q[a + 2] + punkt[2] + self._start_dz
        return jp.hstack([self._init_q[a:a + 2] + dxy, z, quat])

    def reset(self, rng: jax.Array) -> mjx_env.State:
        qpos = self._init_q  # the complete qpos
        qvel = jp.zeros(self.mjx_model.nv)

        # init position/orientation in environment
        # x=+U(-0.05, 0.05), y=+U(-0.05, 0.05), yaw=U(-3.14, 3.14).
        rng, key = jax.random.split(rng)
        dxy = jax.random.uniform(key, (2,), minval=-self._config.start_xy, maxval=self._config.start_xy)
        start_z = 0.0
        if self._config.start_punkte:                          # Haus (6.8): Start an einem zufälligen Platz im EG
            rng, kp = jax.random.split(rng)
            punkte = jp.array(self._config.start_punkte, dtype=jp.float32)
            if self._config.kurrikulum:
                punkt = self._kurr_platz(kp, 0)
            else:
                punkt = punkte[jax.random.randint(kp, (), 0, punkte.shape[0])]
            dxy = dxy + punkt[:2]
            if punkte.shape[1] > 2:                            # Steg (6.9): [x, y, z], Abschnitte auf eigener Höhe
                start_z = punkt[2]

        # floating base
        base_qpos = self.get_floating_base_qpos(qpos)
        base_qpos = base_qpos.at[0:2].set(
            qpos[self._floating_base_qpos_addr : self._floating_base_qpos_addr + 2]
            + dxy
        )  # x y noise

        rng, key = jax.random.split(rng)
        yaw = jax.random.uniform(key, (1,), minval=-3.14, maxval=3.14)
        quat = math.axis_angle_to_quat(jp.array([0, 0, 1]), yaw)
        new_quat = math.quat_mul(
            qpos[self._floating_base_qpos_addr + 3 : self._floating_base_qpos_addr + 7],
            quat,
        )  # yaw noise

        base_qpos = base_qpos.at[3:7].set(new_quat)
        base_qpos = base_qpos.at[2].add(start_z)
        if self._start_dz:
            base_qpos = base_qpos.at[2].add(self._start_dz)
        if self._config.start_liegend_p > 0:
            # Start im Liegen: um die Welt-x- oder -y-Achse um ±90° gekippt, etwas tiefer, die Physik legt ihn ab
            rng, k1, k2 = jax.random.split(rng, 3)
            lage = jax.random.randint(k1, (), 0, 4)
            achse = jp.where(lage < 2, jp.array([1.0, 0.0, 0.0]), jp.array([0.0, 1.0, 0.0]))
            winkel = jp.where(lage % 2 == 0, jp.pi / 2, -jp.pi / 2)
            liegend = math.quat_mul(math.axis_angle_to_quat(achse, winkel), new_quat)
            ja = jax.random.bernoulli(k2, self._config.start_liegend_p)
            base_qpos = base_qpos.at[3:7].set(jp.where(ja, liegend, new_quat))
            base_qpos = base_qpos.at[2].set(jp.where(ja, 0.12, base_qpos[2]))

        qpos = self.set_floating_base_qpos(base_qpos, qpos)
        # init joint position
        # qpos[7:]=*U(0.0, 0.1)
        rng, key = jax.random.split(rng)

        # multiply actual joints with noise (excluding floating base and backlash)
        qpos_j = self.get_actuator_joints_qpos(qpos) * jax.random.uniform(
            key, (self._actuators,), minval=0.5, maxval=1.5
        )
        qpos = self.set_actuator_joints_qpos(qpos_j, qpos)
        # init joint vel
        # d(xyzrpy)=U(-0.05, 0.05)
        rng, key = jax.random.split(rng)
        # qvel = qvel.at[self._floating_base_qvel_addr : self._floating_base_qvel_addr + 6].set(
        #     jax.random.uniform(key, (6,), minval=-0.5, maxval=0.5)
        # )

        qvel = self.set_floating_base_qvel(
            jax.random.uniform(key, (6,), minval=-0.05, maxval=0.05), qvel
        )
        rng, ges_rng = jax.random.split(rng)
        ges_pose, ges_dauer = self._neue_geste(ges_rng, None)
        qpos = qpos.at[self._ges_qpos_addr].set(ges_pose)
        ball_ziel = jp.array([1.0, 0.0])
        if self._ball_q is not None:
            # Ball 0,3–0,6 m vor Momo, bis ±0,15 m seitlich; Ziel = Momos Blickrichtung beim Start
            rng, kb = jax.random.split(rng)
            vorne = jp.array([jp.cos(yaw[0]), jp.sin(yaw[0])])
            seite = jp.array([-vorne[1], vorne[0]])
            ab = jax.random.uniform(kb, (2,), minval=jp.array([0.3, -0.15]), maxval=jp.array([0.6, 0.15]))
            qpos = qpos.at[self._ball_q:self._ball_q + 2].set(base_qpos[0:2] + vorne * ab[0] + seite * ab[1])
            r_ball = self.mjx_model.geom_size[self._ball_geom, 0]   # je Umgebung zufällig (randomize ball_dm)
            qpos = qpos.at[self._ball_q + 2].set(r_ball).at[self._ball_q + 3:self._ball_q + 7].set(jp.array([1.0, 0, 0, 0]))
            ball_ziel = vorne
        rng, km = jax.random.split(rng)
        ball_modus = jax.random.bernoulli(km, self._config.ball_modus_p).astype(jp.float32) if self._ball_q is not None else jp.zeros(())
        ctrl = self._default_full.at[self._pol_ids].set(self.get_actuator_joints_qpos(qpos)).at[self._ges_ids].set(ges_pose)
        data = mjx_env.init(self.mjx_model, qpos=qpos, qvel=qvel, ctrl=ctrl)
        rng, cmd_rng = jax.random.split(rng)
        cmd = self.sample_command(cmd_rng)
        if self._config.kopf_direkt:
            cmd = cmd.at[3:7].set(0.0)

        # Sample push interval.
        rng, push_rng = jax.random.split(rng)
        push_interval = jax.random.uniform(
            push_rng,
            minval=self._config.push_config.interval_range[0],
            maxval=self._config.push_config.interval_range[1],
        )
        push_interval_steps = jp.round(push_interval / self.dt).astype(jp.int32)

        if USE_IMITATION_REWARD:
            current_reference_motion = self.PRM.get_reference_motion(
                cmd[0], cmd[1], cmd[2], 0
            )
        else:
            current_reference_motion = jp.zeros(0)

        info = {
            "rng": rng,
            "step": 0,
            "command": cmd,
            "last_act": jp.zeros(self._n_akt),
            "last_last_act": jp.zeros(self._n_akt),
            "last_last_last_act": jp.zeros(self._n_akt),
            "arm_nutzer": self._arm_nutzer_wuerfeln(ges_rng),
            "last": self._last_wuerfeln(jax.random.fold_in(ges_rng, 3)),
            "last_rest": jp.zeros((), dtype=jp.int32),
            "kmd_schritte": self._kmd_schritte(cmd_rng),
            "haltung": jp.zeros(2),
            "ball_ziel": ball_ziel,
            "ball_modus": ball_modus,
            "motor_targets": ctrl,  # Momo: alle 26 Aktuatoren
            "ges_von": ges_pose,
            "ges_nach": ges_pose,
            "ges_phase": jp.array(0.0),
            "ges_dauer": ges_dauer,
            "feet_air_time": jp.zeros(2),
            "last_contact": jp.zeros(2, dtype=bool),
            "swing_peak": jp.zeros(2),
            # Push related.
            "push": jp.array([0.0, 0.0]),
            "push_step": 0,
            "push_interval_steps": push_interval_steps,
            # History related.
            "action_history": jp.zeros(
                self._config.noise_config.action_max_delay * self._n_akt
            ),
            "imu_history": jp.zeros(self._config.noise_config.imu_max_delay * 3),
            # imitation related
            "imitation_i": 0,
            "current_reference_motion": current_reference_motion,
            "imitation_phase": jp.zeros(2),
            "kopf_ziel": jp.zeros(4),
            "kopf_ist": jp.zeros(4),
            "kopf_rest": jp.zeros((), dtype=jp.int32),
            "kopf_auto": jp.zeros(()),
            **self._kopf_jetson_start(jax.random.fold_in(cmd_rng, 77), qpos),
        }
        if self._config.kurrikulum:
            info["kurr_stufe"] = jp.zeros((), dtype=jp.int32)
            info["kurr_ohne_sturz"] = jp.zeros((), dtype=jp.int32)
            info["kurr_xy"] = qpos[self._floating_base_qpos_addr:self._floating_base_qpos_addr + 2]
            info["kurr_weg"] = jp.zeros(())
            info["kurr_stuerze"] = jp.zeros((), dtype=jp.int32)

        metrics = {}
        for k, v in self._config.reward_config.scales.items():
            if v != 0:
                if v > 0:
                    metrics[f"reward/{k}"] = jp.zeros(())
                else:
                    metrics[f"cost/{k}"] = jp.zeros(())
        metrics["swing_peak"] = jp.zeros(())
        if self._config.kurrikulum:
            metrics["kurrikulum_stufe"] = jp.zeros(())
            metrics["kurrikulum_schritt"] = jp.zeros(())      # Summe je Episode = Länge; Stufe/Schritt = mittlere Stufe

        contact = self._kontakt(data)
        obs = self._get_obs(data, info, contact)
        reward, done = jp.zeros(2)
        return mjx_env.State(data, obs, reward, done, metrics, info)

    def step(self, state: mjx_env.State, action: jax.Array) -> mjx_env.State:
        if self._config.kopf_jetson:
            action = action.at[5:9].set(jp.array(self._config.kopf_j_aktion))

        if USE_IMITATION_REWARD:
            state.info["imitation_i"] += 1
            state.info["imitation_i"] = (
                state.info["imitation_i"] % self.PRM.nb_steps_in_period
            )  # not critical, is already moduloed in get_reference_motion
            state.info["imitation_phase"] = jp.array(
                [
                    jp.cos(
                        (state.info["imitation_i"] / self.PRM.nb_steps_in_period)
                        * 2
                        * jp.pi
                    ),
                    jp.sin(
                        (state.info["imitation_i"] / self.PRM.nb_steps_in_period)
                        * 2
                        * jp.pi
                    ),
                ]
            )
        else:
            state.info["imitation_i"] = 0

        if USE_IMITATION_REWARD:
            state.info["current_reference_motion"] = self.PRM.get_reference_motion(
                state.info["command"][0],
                state.info["command"][1],
                state.info["command"][2],
                state.info["imitation_i"],
            )
        else:
            state.info["current_reference_motion"] = jp.zeros(0)

        state.info["rng"], push1_rng, push2_rng, action_delay_rng = jax.random.split(
            state.info["rng"], 4
        )

        # Handle action delay
        action_history = (
            jp.roll(state.info["action_history"], self._n_akt)
            .at[: self._n_akt]
            .set(action)
        )
        state.info["action_history"] = action_history
        action_idx = jax.random.randint(
            action_delay_rng,
            (1,),
            minval=self._config.noise_config.action_min_delay,
            maxval=self._config.noise_config.action_max_delay,
        )
        action_w_delay = action_history.reshape((-1, self._n_akt))[
            action_idx[0]
        ]  # action with delay

        # self.action_filter.push(action_w_delay)
        # action_w_delay = self.action_filter.get_filtered_action()

        push_theta = jax.random.uniform(push1_rng, maxval=2 * jp.pi)
        push_magnitude = jax.random.uniform(
            push2_rng,
            minval=self._config.push_config.magnitude_range[0],
            maxval=self._config.push_config.magnitude_range[1],
        )
        push = jp.array([jp.cos(push_theta), jp.sin(push_theta)])
        push *= (
            jp.mod(state.info["push_step"] + 1, state.info["push_interval_steps"]) == 0
        )
        push *= self._config.push_config.enable
        qvel = state.data.qvel
        qvel = qvel.at[
            self._floating_base_qvel_addr : self._floating_base_qvel_addr + 2
        ].set(
            push * push_magnitude
            + qvel[self._floating_base_qvel_addr : self._floating_base_qvel_addr + 2]
        )  # floating base x,y
        data = state.data.replace(qvel=qvel)
        state = state.replace(data=data)

        ####

        state.info["rng"], ges_rng = jax.random.split(state.info["rng"])
        ges_targets = self._gesten_schritt(ges_rng, state.info)
        if self._config.last_kg_max:
            self._last_schritt(jax.random.fold_in(ges_rng, 11), state.info)
        motor_targets = (
            state.info["motor_targets"]
            .at[self._pol_ids].set(self._default_actuator + action_w_delay[:self._actuators] * self._config.action_scale)
            .at[self._ges_ids].set(ges_targets)
        )
        if self._config.arme_policy:
            # je Arm: Nutzer steuert → Geste/Nutzerstellung (ges_targets), sonst Policy um die Grundstellung
            policy_arme = jp.clip(self._arm_ruhe + action_w_delay[self._actuators:] * self._config.arme_scale, self._arm_lo, self._arm_hi)
            # Greifer nie von der Policy
            policy_darf = (jp.repeat(state.info["arm_nutzer"], 5) < 0.5) & ~jp.tile(jp.array([False, False, False, False, True]), 2)
            arm_ziel = ges_targets[2:]
            if self._config.last_nah_ab_kg:                     # schwere Last: Gehirn trägt nah am Körper (22.4)
                nah = jp.repeat(state.info["last"] >= self._config.last_nah_ab_kg, 5) & ~jp.tile(jp.array([False, False, False, False, True]), 2)
                haltung = jp.tile(jp.hstack([jp.array(self._config.trage_haltung), 0.0]), 2)
                arm_ziel = jp.where(nah, haltung, arm_ziel)
            motor_targets = motor_targets.at[self._arm_ids].set(jp.where(policy_darf, policy_arme, arm_ziel))
        if self._config.kopf_jetson:
            motor_targets = motor_targets.at[self._pol_ids[5:9]].set(self._default_actuator[5:9] + state.info["kopf_ist"])
        elif self._config.kopf_direkt:
            motor_targets = motor_targets.at[self._pol_ids[5:9]].set(self._default_actuator[5:9] + state.info["command"][3:7])

        if USE_MOTOR_SPEED_LIMITS:
            prev_motor_targets = state.info["motor_targets"]

            motor_targets = jp.clip(
                motor_targets,
                prev_motor_targets
                - self._config.max_motor_velocity * self.dt,  # control dt
                prev_motor_targets
                + self._config.max_motor_velocity * self.dt,  # control dt
            )

        # motor_targets.at[5:9].set(state.info["command"][3:])  # head joints
        daten = state.data
        if self._config.last_kg_max:                            # Last als Gewichtskraft am Finger (Welt-z)
            daten = daten.replace(xfrc_applied=jp.zeros_like(daten.xfrc_applied).at[self._finger_ids, 2].set(-9.81 * state.info["last"]))
        data = mjx_env.step(self.mjx_model, daten, motor_targets, self.n_substeps)

        state.info["motor_targets"] = motor_targets

        contact = self._kontakt(data)
        contact_filt = contact | state.info["last_contact"]
        first_contact = (state.info["feet_air_time"] > 0.0) * contact_filt
        state.info["feet_air_time"] += self.dt
        p_f = data.site_xpos[self._feet_site_id]
        p_fz = p_f[..., -1] - self._boden_unter(p_f)
        state.info["swing_peak"] = jp.maximum(state.info["swing_peak"], p_fz)

        if self._config.kopf_jetson:
            state.info["rng"], kopf_rng = jax.random.split(state.info["rng"])
            self._kopf_jetson(kopf_rng, state.info, data)
            # Befehl aus derselben Meldung wie die Kopfstellung in der Beobachtung (am Gerät beide aus einer Meldung)
            state.info["command"] = state.info["command"].at[3:7].set(state.info["kj_mel"] - self._default_actuator[5:9])
        elif self._config.kopf_direkt:
            state.info["rng"], kopf_rng = jax.random.split(state.info["rng"])
            self._kopf_schritt(kopf_rng, state.info)
        obs = self._get_obs(data, state.info, contact)
        done = self._get_termination(data)

        rewards = self._get_reward(
            data, action, state.info, state.metrics, done, first_contact, contact
        )
        # FIXME
        rewards = {
            k: v * self._config.reward_config.scales[k] for k, v in rewards.items()
        }
        reward = jp.clip(sum(rewards.values()) * self.dt, 0.0, 10000.0)
        # jax.debug.print('STEP REWARD: {}',reward)
        state.info["push"] = push
        state.info["step"] += 1
        state.info["push_step"] += 1
        state.info["last_last_last_act"] = state.info["last_last_act"]
        state.info["last_last_act"] = state.info["last_act"]
        state.info["last_act"] = action  # was
        # state.info["last_act"] = motor_targets  # became
        state.info["rng"], cmd_rng = jax.random.split(state.info["rng"])
        wechsel = state.info["step"] > state.info["kmd_schritte"]
        state.info["command"] = jp.where(
            wechsel,
            self.sample_command(cmd_rng),
            state.info["command"],
        )
        state.info["kmd_schritte"] = jp.where(wechsel, self._kmd_schritte(jax.random.fold_in(cmd_rng, 3)), state.info["kmd_schritte"])
        if self._config.befehle_erweitert and self._config.haltung_p > 0:
            u = jax.random.uniform(jax.random.fold_in(cmd_rng, 5))
            neu = jp.array([u < self._config.haltung_p / 2, (u >= self._config.haltung_p / 2) & (u < self._config.haltung_p)], dtype=jp.float32)
            state.info["haltung"] = jp.where(wechsel, neu, state.info["haltung"])
            # Haltungsbefehl: nicht laufen
            state.info["command"] = state.info["command"].at[:3].multiply(1.0 - jp.max(state.info["haltung"]))
        if self._ball_q is not None:                              # Ball schieben: kein Fahrbefehl, Momo geht selbst zum Ball
            state.info["command"] = state.info["command"].at[:3].multiply(1.0 - state.info["ball_modus"])
        if self._config.kopf_jetson:
            state.info["command"] = state.info["command"].at[3:7].set(state.info["kj_mel"] - self._default_actuator[5:9])
        elif self._config.kopf_direkt:
            state.info["command"] = state.info["command"].at[3:7].set(state.info["kopf_ist"])
        state.info["step"] = jp.where(
            done | wechsel,
            0,
            state.info["step"],
        )
        state.info["feet_air_time"] *= ~contact
        state.info["last_contact"] = contact
        state.info["swing_peak"] *= ~contact
        for k, v in rewards.items():
            rew_scale = self._config.reward_config.scales[k]
            if rew_scale != 0:
                if rew_scale > 0:
                    state.metrics[f"reward/{k}"] = v
                else:
                    state.metrics[f"cost/{k}"] = -v
        state.metrics["swing_peak"] = jp.mean(state.info["swing_peak"])
        if self._config.kurrikulum:
            # kurrikulum_ab_stuerze Stürze in Folge: eine Stufe ab; kurrikulum_auf_s ohne Sturz: eine auf. Nach Sturz oder
            # Aufstieg neuer Startplatz der Stufe in
            # info["first_state"] – darauf setzt BraxAutoResetWrapper beim nächsten Ende zurück (sonst immer derselbe Platz).
            sturz = done.astype(bool)
            a = self._floating_base_qpos_addr
            xy = data.qpos[a:a + 2]
            schritt = jp.linalg.norm(xy - state.info["kurr_xy"])
            weg = state.info["kurr_weg"] + jp.where(schritt < 0.1, schritt, 0.0)   # Sprung beim Auto-Reset zählt nicht
            ohne = state.info["kurr_ohne_sturz"] + 1
            um = ohne >= int(round(self._config.kurrikulum_auf_s / self.dt))
            auf = um & (weg >= self._config.kurrikulum_auf_m) & ~sturz
            stuerze = jp.where(sturz, state.info["kurr_stuerze"] + 1, jp.where(um, 0, state.info["kurr_stuerze"]))
            ab = stuerze >= self._config.kurrikulum_ab_stuerze
            stufe = jp.clip(state.info["kurr_stufe"] + auf.astype(jp.int32) - ab.astype(jp.int32), 0, self._config.kurrikulum_stufen - 1)
            state.info["kurr_stuerze"] = jp.where(ab, 0, stuerze)
            state.info["kurr_xy"] = xy
            state.info["kurr_weg"] = jp.where(um | sturz, 0.0, weg)
            state.info["kurr_ohne_sturz"] = jp.where(um | sturz, 0, ohne)
            state.info["kurr_stufe"] = stufe
            state.metrics["kurrikulum_stufe"] = stufe.astype(jp.float32)
            state.metrics["kurrikulum_schritt"] = jp.ones(())
            if "first_state" in state.info:
                state.info["rng"], k_platz, k_basis = jax.random.split(state.info["rng"], 3)
                fs = state.info["first_state"]
                a = self._floating_base_qpos_addr
                neu = fs.qpos.at[a:a + 7].set(self._kurr_basis(k_basis, self._kurr_platz(k_platz, stufe)))
                state.info["first_state"] = fs.replace(qpos=jp.where(auf | sturz, neu, fs.qpos))

        done = done.astype(reward.dtype)
        state = state.replace(data=data, obs=obs, reward=reward, done=done)
        return state

    def _get_termination(self, data: mjx.Data) -> jax.Array:
        fall_termination = self.get_gravity(data)[-1] < 0.0
        if not self._config.sturz_ende:                 # Aufstehen: Umkippen beendet die Episode nicht
            fall_termination = jp.zeros((), dtype=bool)
        return fall_termination | jp.isnan(data.qpos).any() | jp.isnan(data.qvel).any()

    def _kmd_schritte(self, rng):
        """Schritte bis zum nächsten Fahrbefehl (Standard 10 s = 500 Schritte wie im Original)."""
        a, b = self._config.kommando_wechsel_range
        return jp.round(jax.random.uniform(rng, minval=a, maxval=b) / self.dt).astype(jp.int32)

    def _get_obs(
        self, data: mjx.Data, info: dict[str, Any], contact: jax.Array
    ) -> mjx_env.Observation:

        gyro = self.get_gyro(data)
        info["rng"], noise_rng = jax.random.split(info["rng"])
        noisy_gyro = (
            gyro
            + (2 * jax.random.uniform(noise_rng, shape=gyro.shape) - 1)
            * self._config.noise_config.level
            * self._config.noise_config.scales.gyro
        )

        accelerometer = self.get_accelerometer(data)
        # accelerometer[0] += 1.3 # TODO testing
        accelerometer.at[0].set(accelerometer[0] + 1.3)

        info["rng"], noise_rng = jax.random.split(info["rng"])
        noisy_accelerometer = (
            accelerometer
            + (2 * jax.random.uniform(noise_rng, shape=accelerometer.shape) - 1)
            * self._config.noise_config.level
            * self._config.noise_config.scales.accelerometer
        )

        gravity = data.site_xmat[self._site_id].T @ jp.array([0, 0, -1])
        info["rng"], noise_rng = jax.random.split(info["rng"])
        noisy_gravity = (
            gravity
            + (2 * jax.random.uniform(noise_rng, shape=gravity.shape) - 1)
            * self._config.noise_config.level
            * self._config.noise_config.scales.gravity
        )

        # Handle IMU delay
        imu_history = jp.roll(info["imu_history"], 3).at[:3].set(noisy_gravity)
        info["imu_history"] = imu_history
        imu_idx = jax.random.randint(
            noise_rng,
            (1,),
            minval=self._config.noise_config.imu_min_delay,
            maxval=self._config.noise_config.imu_max_delay,
        )
        noisy_gravity = imu_history.reshape((-1, 3))[imu_idx[0]]

        # joint_angles = data.qpos[7:]

        # Handling backlash
        joint_angles = self.get_actuator_joints_qpos(data.qpos)
        joint_backlash = self.get_actuator_backlash_qpos(data.qpos)

        for i in self.backlash_idx_to_add:
            joint_backlash = jp.insert(joint_backlash, i, 0)

        joint_angles = joint_angles + joint_backlash
        if self._config.kopf_jetson:                 # Hals und Kopf: Stellung aus der Meldung des Jetson, nicht vom Servo
            joint_angles = joint_angles.at[5:9].set(info["kj_mel"])

        info["rng"], noise_rng = jax.random.split(info["rng"])
        noisy_joint_angles = (
            joint_angles
            + (2.0 * jax.random.uniform(noise_rng, shape=joint_angles.shape) - 1.0)
            * self._config.noise_config.level
            * self._qpos_noise_scale
        )

        # joint_vel = data.qvel[6:]
        joint_vel = self.get_actuator_joints_qvel(data.qvel)
        if self._config.kopf_jetson:                 # wie KopfVomJetson.geschw_jetzt: nur solange die Meldung frisch ist
            joint_vel = joint_vel.at[5:9].set(jp.where(info["kj_mel_t"] <= self._config.kopf_j_frisch_s, info["kj_mel_v"], 0.0))
        info["rng"], noise_rng = jax.random.split(info["rng"])
        noisy_joint_vel = (
            joint_vel
            + (2.0 * jax.random.uniform(noise_rng, shape=joint_vel.shape) - 1.0)
            * self._config.noise_config.level
            * self._config.noise_config.scales.joint_vel
        )

        linvel = self.get_local_linvel(data)
        # info["rng"], noise_rng = jax.random.split(info["rng"])
        # noisy_linvel = (
        #     linvel
        #     + (2 * jax.random.uniform(noise_rng, shape=linvel.shape) - 1)
        #     * self._config.noise_config.level
        #     * self._config.noise_config.scales.linvel
        # )

        state = jp.hstack(
            [
                # noisy_linvel,  # 3
                # noisy_gyro,  # 3
                # noisy_gravity,  # 3
                noisy_gyro,  # 3
                noisy_accelerometer,  # 3
                info["command"],  # 3
                noisy_joint_angles - self._default_actuator,  # 10
                noisy_joint_vel * self._config.dof_vel_scale,  # 10
                info["last_act"][:self._actuators],  # 14 (Bein, Kopf)
                info["last_last_act"][:self._actuators],  # 14
                info["last_last_last_act"][:self._actuators],  # 14
                self._motor_obs(info),  # 14
                contact,  # 2
                # info["current_reference_motion"],
                # info["imitation_i"],
                info["imitation_phase"],
            ]
        )

        accelerometer = self.get_accelerometer(data)
        global_angvel = self.get_global_angvel(data)
        feet_vel = data.sensordata[self._foot_linvel_sensor_adr].ravel()
        root_height = data.qpos[self._floating_base_qpos_addr + 2]

        privileged_state = jp.hstack(
            [
                state,
                gyro,  # 3
                accelerometer,  # 3
                gravity,  # 3
                linvel,  # 3
                global_angvel,  # 3
                joint_angles - self._default_actuator,
                joint_vel,
                root_height,  # 1
                data.actuator_force[self._pol_ids],  # 14
                contact,  # 2
                feet_vel,  # 4*3
                info["feet_air_time"],  # 2
                info["current_reference_motion"],
                info["imitation_i"],
                info["imitation_phase"],
            ]
        )

        if self._config.arme_policy:
            # hinten angehängt: Armwinkel und -geschwindigkeit, letzte Arm-Aktion, Schalter „Nutzer steuert“ je Arm (32)
            arme = jp.hstack([
                data.qpos[self._arm_qpos_addr] - self._arm_ruhe,
                data.qvel[self._arm_qvel_addr] * self._config.dof_vel_scale,
                info["last_act"][self._actuators:],
                info["arm_nutzer"],
            ])
            state = jp.hstack([state, arme])
            privileged_state = jp.hstack([privileged_state, arme])
        if self._config.befehle_erweitert:
            zusatz = jp.hstack([info["haltung"], self._ball_beob(data, info)])   # 2 + 5
            state = jp.hstack([state, zusatz])
            privileged_state = jp.hstack([privileged_state, zusatz])
        return {
            "state": state,
            "privileged_state": privileged_state,
        }

    def _get_reward(
        self,
        data: mjx.Data,
        action: jax.Array,
        info: dict[str, Any],
        metrics: dict[str, Any],
        done: jax.Array,
        first_contact: jax.Array,
        contact: jax.Array,
    ) -> dict[str, jax.Array]:
        del metrics  # Unused.

        haltung_an = jp.maximum(jp.max(info["haltung"]), info["ball_modus"])
        ret = {
            # Im Ballmodus ist der Fahrbefehl 0; „Tempo folgen“ belohnt dann Stillstand und schlug in Stufe 22 die Ballbelohnung. Mit ball_tracking_aus zählt es im Ballmodus nicht.
            "tracking_lin_vel": reward_tracking_lin_vel(
                info["command"],
                self.get_local_linvel(data),
                self._config.reward_config.tracking_sigma,
            ) * self._ohne_ball(info),
            "tracking_ang_vel": reward_tracking_ang_vel(
                info["command"],
                self.get_gyro(data),
                self._config.reward_config.tracking_sigma,
            ) * self._ohne_ball(info),
            # "orientation": cost_orientation(self.get_gravity(data)),
            "torques": cost_torques(data.actuator_force[self._pol_ids] * (self._ohne_kopf if self._config.kopf_jetson else 1.0)),
            "action_rate": cost_action_rate(action, info["last_act"]),
            "alive": reward_alive(),
            "imitation": reward_imitation(  # FIXME, this reward is so adhoc...
                self.get_floating_base_qpos(data.qpos),  # floating base qpos
                self.get_floating_base_qvel(data.qvel),  # floating base qvel
                self.get_actuator_joints_qpos(data.qpos),
                self.get_actuator_joints_qvel(data.qvel),
                contact,
                info["current_reference_motion"],
                info["command"],
                USE_IMITATION_REWARD,
            ) * (1.0 - haltung_an) * self._nachahmung_anteil(info),   # beim Hinsetzen keine Laufvorlage; über der Vorlage ausblenden
            "stand_still": cost_stand_still(
                # info["command"], data.qpos[7:], data.qvel[6:], self._default_pose
                info["command"],
                self.get_actuator_joints_qpos(data.qpos),
                self.get_actuator_joints_qvel(data.qvel),
                self._default_actuator,
                ignore_head=self._config.reward_config.scales.tracking_head > 0 or self._config.kopf_direkt,  # sonst zieht „stand_still“ den Kopf zur Mitte
            ) * (1.0 - haltung_an),                                  # beim Hinsetzen nicht zur Grundhaltung ziehen
            # Momo: Kopf (Hals, Nicken, Gieren, Rollen = Policy-Gelenke 5…8) folgt dem Kopfbefehl command[3:7]
            "arme_ruhe": self._arme_ruhe(data, action, info),
            "sanft": self._sanft(data),
            "aufrichten": jp.clip(self.get_gravity(data)[-1], 0.0, 1.0)
            * jp.clip(data.qpos[self._floating_base_qpos_addr + 2] / 0.165, 0.0, 1.0),
            "pfad": self._pfad(data),
            "haltung": self._haltung_lohn(data, info),
            "weich": jp.max(info["haltung"]) * jp.square(data.qvel[self._floating_base_qvel_addr + 2]),
            "ball": self._ball_lohn(data, info),
            "rumpf_lage": jp.sum(jp.square(self.get_gravity(data)[:2])) + 0.05 * jp.sum(jp.square(self.get_gyro(data)[:2])),
            "seitschwanken": jp.square(self.get_local_linvel(data)[1] - info["command"][1]),
            "fusshoehe": jp.sum(first_contact * jp.exp(-jp.square((info["swing_peak"] - self._config.fusshoehe_ziel) / 0.01))),
            "stillstand": self._stillstand(data, info),
            "tempo_genau": self._tempo_genau(data, info),
            "tracking_head": jp.exp(
                -jp.sum(jp.square(self.get_actuator_joints_qpos(data.qpos)[5:9] - self._default_actuator[5:9] - info["command"][3:7]))
                / self._config.reward_config.head_sigma
            ),
        }

        return ret

    def _arme_ruhe(self, data, action, info):
        """Wie weit die freien Arme (von der Policy gestellt, Greifer ausgenommen) aus der Grundstellung sind und wie viel
        sie sich bewegen – gewichtet mit „Momo ist sicher“: aufrecht, ruhig, kein Stoß kurz vorher. Kippt er, kostet der
        Armeinsatz fast nichts; läuft er sauber, kostet jede Armbewegung."""
        if not self._config.arme_policy:
            return jp.zeros(())
        c = self._config.reward_config
        frei = jp.repeat(info["arm_nutzer"] < 0.5, 5) & ~jp.tile(jp.array([False, False, False, False, True]), 2)
        abw = jp.sum(jp.where(frei, jp.square(data.qpos[self._arm_qpos_addr] - self._arm_ruhe), 0.0))
        tempo = jp.sum(jp.where(frei, jp.square(data.qvel[self._arm_qvel_addr]), 0.0))
        aend = jp.sum(jp.where(frei, jp.square(action[self._actuators:] - info["last_act"][self._actuators:]), 0.0))
        g = data.site_xmat[self._site_id].T @ jp.array([0.0, 0.0, -1.0])
        neigung = jp.arccos(jp.clip(-g[2], -1.0, 1.0))
        drehrate = jp.linalg.norm(self.get_gyro(data)[:2])
        seit_stoss = jp.mod(info["push_step"], info["push_interval_steps"]) * self.dt
        sicher = jp.exp(-jp.square(neigung / c.arme_ruhe_neigung) - jp.square(drehrate / c.arme_ruhe_drehrate)) \
            * (1.0 - jp.exp(-seit_stoss / c.arme_ruhe_nach_stoss))
        return sicher * (abw + 0.01 * tempo + 0.1 * aend)

    def _stillstand(self, data, info):
        """Je befohlener Achse (|Befehl| > 0,01): Fehlbetrag ²  als Anteil des Befehls – stehen bleiben kostet 1, halbes Tempo
        0,25, falsche Richtung mehr als 1. Unabhängig von der Größe des Befehls, damit auch 0,03 m/s zählt."""
        soll = info["command"][:3]
        ist = jp.hstack([self.get_local_linvel(data)[:2], self.get_gyro(data)[2]])
        an = jp.abs(soll) > 0.01
        anteil = jp.where(an, ist / jp.where(an, soll, 1.0), 1.0)
        return jp.sum(jp.where(an, jp.square(jp.maximum(1.0 - anteil, 0.0)), 0.0))

    def _tempo_genau(self, data, info):
        """Je befohlener Achse (|Befehl| > 0,01): (Ist/Befehl − 1)², höchstens 4, seitwärts mit tempo_genau_seit gewichtet.
        Anders als stillstand kostet auch zu schnell (12.6: 0,03 m/s seitwärts befohlen, 0,13 m/s gelaufen)."""
        soll = info["command"][:3]
        ist = jp.hstack([self.get_local_linvel(data)[:2], self.get_gyro(data)[2]])
        an = jp.abs(soll) > 0.01
        anteil = jp.where(an, ist / jp.where(an, soll, 1.0), 1.0)
        w = jp.array([1.0, self._config.tempo_genau_seit, 1.0])
        genau = jp.sum(jp.where(an, w * jp.minimum(jp.square(anteil - 1.0), 4.0), 0.0))
        # Nullbefehl: stillstehen (1 cm/s bzw. 0,05 rad/s kosten fast nichts), nicht im Ball- oder Haltungsmodus (dort ist der
        # Fahrbefehl absichtlich 0)
        frei = 1.0 - jp.maximum(jp.max(info["haltung"]), info["ball_modus"])
        null = jp.minimum(jp.square(jp.linalg.norm(ist[:2]) / 0.03) + jp.square(ist[2] / 0.15), 4.0) * (~jp.any(an)) * frei
        return genau + self._config.null_gewicht * null

    def _nachahmung_anteil(self, info):
        """1 bis nachahmung_bis, darüber linear auf 0 bei +0,08 m/s (die Vorlage kennt kein schnelleres Gehen)."""
        if not self._config.nachahmung_bis:
            return 1.0
        v = jp.linalg.norm(info["command"][:2])
        return jp.clip(1.0 - (v - self._config.nachahmung_bis) / 0.08, 0.0, 1.0)

    def _sanft(self, data):
        """Kosten für hartes Bewegen: Rumpf schneller als sanft_vz_max auf/ab (gilt immer, auch beim Fallen und Aufstehen),
        Policy-Gelenke über sanft_anteil ihres Höchsttempos, Momente über sanft_anteil der Servogrenze. 0, solange alles sanft ist."""
        c = self._config
        vz = data.qvel[self._floating_base_qvel_addr + 2]
        rumpf = jp.square(jp.maximum(jp.abs(vz) - c.sanft_vz_max, 0.0) / 0.1)
        qv = jp.abs(data.qvel[self._pol_qvel_addr]) / c.max_motor_velocity
        gelenke = jp.sum(jp.square(jp.maximum(qv - c.sanft_anteil, 0.0) / (1.0 - c.sanft_anteil)))
        tau = jp.abs(data.actuator_force[self._pol_ids]) / self._tau_max
        momente = jp.sum(jp.square(jp.maximum(tau - c.sanft_anteil, 0.0) / (1.0 - c.sanft_anteil)))
        # Arme ebenso
        tau_arm = jp.abs(data.actuator_force[self._arm_ids]) / self._tau_max_arm
        arme = jp.sum(jp.square(jp.maximum(tau_arm - c.sanft_anteil, 0.0) / (1.0 - c.sanft_anteil)))
        return rumpf + gelenke + momente + arme

    def _haltung_lohn(self, data, info):
        """Rumpf auf der Höhe der befohlenen Haltung und aufrecht; 0 ohne Haltungsbefehl."""
        if not self._config.befehle_erweitert:
            return jp.zeros(())
        soll = info["haltung"][0] * self._config.sitz_hoehe + info["haltung"][1] * self._config.lieg_hoehe
        z = data.qpos[self._floating_base_qpos_addr + 2]
        # Stufe 21 scheiterte: bei 1,5 cm Breite ist die Belohnung auf Standhöhe (6 cm über dem Sitzziel) praktisch
        # 0, die Policy merkt nicht, dass Absenken hilft. haltung_sigma breiter und haltung_fortschritt (linear vom Stand bis
        # zum Ziel) geben überall eine Richtung; Standard wie bisher.
        c = self._config
        ziel = jp.exp(-jp.square((z - soll) / c.haltung_sigma))
        stand = self._init_q[self._floating_base_qpos_addr + 2]
        fortschritt = jp.clip((stand - z) / jp.maximum(stand - soll, 1e-3), 0.0, 1.0)
        return jp.max(info["haltung"]) * (ziel + c.haltung_fortschritt * fortschritt) * jp.clip(self.get_gravity(data)[-1], 0.0, 1.0)

    def _ball_beob(self, data, info):
        """Ball im Rumpf-System: Ort x, y, Geschwindigkeit x, y, gesehen (0/1). Ohne Ball in der Szene: alles 0."""
        if self._ball_q is None:
            return jp.zeros(5)
        b = self._floating_base_qpos_addr
        q = data.qpos[b + 3:b + 7]
        gier = jp.arctan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))
        c, s_ = jp.cos(gier), jp.sin(gier)
        d = data.qpos[self._ball_q:self._ball_q + 2] - data.qpos[b:b + 2]
        v = data.qvel[self._ball_v:self._ball_v + 2] - data.qvel[self._floating_base_qvel_addr:self._floating_base_qvel_addr + 2]
        return jp.array([c * d[0] + s_ * d[1], -s_ * d[0] + c * d[1], c * v[0] + s_ * v[1], -s_ * v[0] + c * v[1], 1.0]) * info["ball_modus"]

    def _ohne_ball(self, info):
        if not self._config.ball_tracking_aus or self._ball_q is None:
            return jp.ones(())
        return 1.0 - info["ball_modus"]

    def _ball_lohn(self, data, info):
        """Ball rollt in Zielrichtung (Blickrichtung beim Start), Momo nah am Ball (Reichweite ball_reichweite), dazu mit
        ball_anlauf: Momo geht auf den Ball zu (Rumpftempo in Richtung Ball, bis 0,3 m/s) – wirkt auch aus der Ferne."""
        if self._ball_q is None:
            return jp.zeros(())
        c = self._config
        v = data.qvel[self._ball_v:self._ball_v + 2]
        rumpf = data.qpos[self._floating_base_qpos_addr:self._floating_base_qpos_addr + 2]
        d = data.qpos[self._ball_q:self._ball_q + 2] - rumpf
        abstand = jp.linalg.norm(d)
        richtung = d / jp.maximum(abstand, 1e-3)
        v_rumpf = data.qvel[self._floating_base_qvel_addr:self._floating_base_qvel_addr + 2]
        anlauf = jp.clip(jp.dot(v_rumpf, richtung), 0.0, 0.3) / 0.3 * (abstand > 0.12)
        return info["ball_modus"] * (jp.clip(jp.dot(v, info["ball_ziel"]), 0.0, 0.5) * 2.0 + 0.5 * jp.exp(-abstand / c.ball_reichweite)
                                     + c.ball_anlauf * anlauf)

    def _pfad(self, data):
        """1, wenn der Rumpf über einem Balken (Geom kante_balken_*) steht, fällt mit dem Abstand zur Balkenmitte ab."""
        if self._balken is None:
            return jp.zeros(())
        b = self._balken
        p = data.qpos[self._floating_base_qpos_addr:self._floating_base_qpos_addr + 2]
        dx = jp.maximum(jp.abs(p[0] - b[:, 0]) - b[:, 2], 0.0)
        dy = jp.maximum(jp.abs(p[1] - b[:, 1]) - b[:, 3], 0.0)
        return jp.exp(-jp.square(jp.min(jp.hypot(dx, dy)) / 0.04))

    def _boden_unter(self, p_f):
        """Höhe der Quader-Oberkante unter jedem Fuß (0 ohne Quader oder neben den Quadern)."""
        if self._kanten is None:
            return jp.zeros(p_f.shape[:-1])
        k = self._kanten
        drin = (jp.abs(p_f[:, None, 0] - k[:, 0]) <= k[:, 2]) & (jp.abs(p_f[:, None, 1] - k[:, 1]) <= k[:, 3])
        return jp.max(jp.where(drin, k[:, 4], 0.0), axis=1)

    def _kontakt(self, data):
        """Fuß auf dem Boden (Kollision mit floor) oder auf einem Quader (Fußpunkt höchstens KANTE_KONTAKT über der Oberkante)."""
        def fuss(teile, k):
            return functools.reduce(jp.logical_or, [geoms_colliding(data, g, k) for g in teile])
        boden = jp.array([fuss(teile, self._floor_geom_id) for teile in self._fuss_teile])
        for k in self._keil_ids:
            boden = boden | jp.array([fuss(teile, k) for teile in self._fuss_teile])
        if self._kanten is None:
            return boden
        p_f = data.site_xpos[self._feet_site_id]
        unter = self._boden_unter(p_f)
        auf = (unter > 0) & (p_f[:, 2] - unter - self._fuss_null < KANTE_KONTAKT)
        return boden | auf

    def _motor_obs(self, info):
        """Motorziele in der Beobachtung. Hals am Jetson: wie das Rückenmark sie rechnet (Grundstellung + Kopf-Ausgabe × Skala +
        Kopfbefehl, rueckenmark.Laeufer.schritt), nicht das Ziel, das der Jetson wirklich fährt."""
        mt = info["motor_targets"][self._pol_ids]
        if self._config.kopf_jetson:
            mt = mt.at[5:9].set(self._default_actuator[5:9] + jp.array(self._config.kopf_j_aktion) * self._config.action_scale
                                + info["command"][3:7])
        return mt

    # Zielarten für „Ziel verfolgen“: Katze, Hund, Mensch (Höhe m, Tempo bis m/s, Zeit bis zum nächsten Verhalten s)
    _ZIEL_H = ((0.1, 0.3), (0.3, 0.7), (1.0, 1.8))
    _ZIEL_V = (1.5, 1.2, 1.2)
    _ZIEL_S = ((0.3, 1.5), (0.5, 2.5), (1.0, 4.0))

    def _ziel_neu(self, rng, mitte):
        r = jax.random.split(rng, 4)
        art = jax.random.randint(r[0], (), 0, 3)
        h = jp.array(self._ZIEL_H)[art]
        w = jax.random.uniform(r[1], maxval=2 * jp.pi)
        xy = mitte + jax.random.uniform(r[2], minval=0.5, maxval=4.0) * jp.array([jp.cos(w), jp.sin(w)])
        return xy, jax.random.uniform(r[3], minval=h[0], maxval=h[1]), art

    def _kopf_jetson_start(self, rng, qpos):
        c = self._config
        r = jax.random.split(rng, 3)
        fb = self._floating_base_qpos_addr
        xy, h, art = self._ziel_neu(r[0], qpos[fb:fb + 2])
        return {
            "kj_v": jp.zeros(4),
            "kj_fall": jp.zeros((), dtype=jp.int32),
            "kj_t": jp.zeros(()),
            "kj_halb": jax.random.bernoulli(r[1], c.kopf_j_halb_p).astype(jp.float32),
            "kj_teil": jp.zeros(()),
            "kj_sub": jp.zeros(4),
            "kj_sub_rest": jp.zeros((), dtype=jp.int32),
            "kj_aus": jp.zeros(()),
            "kj_mel": self.get_actuator_joints_qpos(qpos)[5:9],
            "kj_mel_v": jp.zeros(4),
            "kj_mel_t": jp.zeros(()),
            "kj_takt": jp.zeros(()),
            "kj_hz": jax.random.uniform(r[2], minval=c.kopf_j_meldung_hz[0], maxval=c.kopf_j_meldung_hz[1]),
            "kj_ziel_xy": xy,
            "kj_ziel_v": jp.zeros(2),
            "kj_ziel_h": h,
            "kj_ziel_art": art,
            "kj_ziel_rest": jp.zeros((), dtype=jp.int32),
        }

    def _ziel_schritt(self, rng, info, mitte):
        """Bewegtes Ziel (Mensch oder Tier) um Momo: geht, bleibt stehen, wechselt die Richtung, ab und zu ein anderes Ziel."""
        r = jax.random.split(rng, 6)
        art = info["kj_ziel_art"]
        neu = info["kj_ziel_rest"] <= 0
        steht = jax.random.bernoulli(r[0], 0.35)
        w = jax.random.uniform(r[1], maxval=2 * jp.pi)
        v = jax.random.uniform(r[2], minval=0.2, maxval=jp.array(self._ZIEL_V)[art]) * jp.array([jp.cos(w), jp.sin(w)])
        info["kj_ziel_v"] = jp.where(neu, jp.where(steht, 0.0, v), info["kj_ziel_v"])
        s = jp.array(self._ZIEL_S)[art]
        dauer = jp.round(jax.random.uniform(r[3], minval=s[0], maxval=s[1]) / self.dt).astype(jp.int32)
        info["kj_ziel_rest"] = jp.where(neu, dauer, info["kj_ziel_rest"] - 1)
        xy = info["kj_ziel_xy"] + info["kj_ziel_v"] * self.dt
        d = xy - mitte
        abst = jp.linalg.norm(d) + 1e-6
        xy = mitte + d / abst * jp.clip(abst, 0.5, 4.0)
        sprung = neu & jax.random.bernoulli(r[4], 0.1)
        xy2, h2, art2 = self._ziel_neu(r[5], mitte)
        info["kj_ziel_xy"] = jp.where(sprung, xy2, xy)
        info["kj_ziel_h"] = jp.where(sprung, h2, info["kj_ziel_h"])
        info["kj_ziel_art"] = jp.where(sprung, art2, art)

    def _kopf_jetson(self, rng, info, data):
        """Kopfverlauf wie hals.py auf dem Jetson (höchstens kopf_j_v_grad, Anfahren/Bremsen kopf_j_a_grad, Momos Grenzen) und
        die Meldung an das Rückenmark im Takt kj_hz. Kopf-Werte relativ zur Grundstellung (Gelenkgrad 0 = Bauplan)."""
        c, dt = self._config, self.dt
        r = jax.random.split(rng, 12)
        fb = self._floating_base_qpos_addr
        d0 = self._default_actuator[5:9]
        halb = jp.where(info["kj_halb"] > 0.5, 0.5, 1.0)
        g = jp.deg2rad(jp.array(c.kopf_j_grad)) * halb
        lo, hi = g[:, 0] - d0, g[:, 1] - d0
        s_lo, s_hi = (jp.deg2rad(x) * halb for x in c.kopf_j_summe_grad)

        def roll_max(summe):                     # stetig wie kopf_verlauf.roll_max (gesten: Summe < −20° → Rollen ≤ 15°)
            return jp.deg2rad(15.0) + jp.deg2rad(15.0) * jp.clip((summe - jp.deg2rad(-20.0)) / jp.deg2rad(10.0), 0.0, 1.0)

        def grenzen(k, rand=0.0):                # rand: Soll so weit innen, dass das Bremsen nie über die Grenze schwingt
            k = jp.clip(k, lo + rand, hi - rand)
            summe = k[0] + d0[0] + jp.clip(k[1] + d0[1], s_lo + rand - k[0] - d0[0], s_hi - rand - k[0] - d0[0])
            k = k.at[1].set(summe - k[0] - d0[0] - d0[1])
            rm = roll_max(summe)
            return k.at[3].set(jp.clip(k[3], jp.maximum(lo[3], -rm) + rand, jp.minimum(hi[3], rm) - rand))

        neu_fall = info["kopf_rest"] <= 0
        p = jp.array(c.kopf_j_fall_p) / sum(c.kopf_j_fall_p)
        fall = jax.random.choice(r[0], len(c.kopf_j_fall_p), p=p)
        dauer = jax.random.uniform(r[1], minval=c.kopf_j_fall_s[0], maxval=c.kopf_j_fall_s[1])
        dauer = jp.where((fall == 4) | (fall == 5), jp.maximum(dauer, 3.2), dauer)
        info["kj_fall"] = jp.where(neu_fall, fall, info["kj_fall"])
        info["kopf_rest"] = jp.where(neu_fall, jp.round(dauer / dt).astype(jp.int32), info["kopf_rest"] - 1)
        info["kj_t"] = jp.where(neu_fall, 0.0, info["kj_t"] + dt)
        info["kj_aus"] = jp.where(neu_fall, jax.random.bernoulli(r[2], c.kopf_j_meldung_aus_p).astype(jp.float32), info["kj_aus"])
        teil = jax.random.uniform(r[3], maxval=0.5) * jax.random.bernoulli(r[4], 0.5)
        info["kj_teil"] = jp.where(neu_fall, teil, info["kj_teil"])
        info["kj_sub_rest"] = jp.where(neu_fall, 0, info["kj_sub_rest"] - 1)
        laeuft = jp.linalg.norm(info["command"][:3]) > 0.01
        f = info["kj_fall"]
        f = jp.where(laeuft & ((f == 4) | (f == 5)), 1, f)           # Gesten nie beim Laufen (hals.py)

        mitte = data.qpos[fb:fb + 2]
        self._ziel_schritt(r[5], info, mitte)
        q = data.qpos[fb + 3:fb + 7]
        gier = jp.arctan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))
        dz = info["kj_ziel_xy"] - mitte
        az = jp.arctan2(dz[1], dz[0]) - gier
        az = jp.arctan2(jp.sin(az), jp.cos(az))
        el = jp.arctan2(info["kj_ziel_h"] - (data.qpos[fb + 2] + 0.13), jp.linalg.norm(dz))
        blick = grenzen(jp.array([info["kj_teil"] * el, (1 - info["kj_teil"]) * el, az, 0.0]) - d0)

        ist = info["kopf_ist"]
        t = info["kj_t"]
        grad = jp.deg2rad
        laufblick = jp.array([0.0, grad(-10.0), jp.clip(grad(15.0) * info["command"][2], grad(-15.0), grad(15.0)), 0.0]) - d0
        nicken = jp.array([0.0, jp.where((t < 2.0) & (jp.mod(t, 1.0) < 0.5), grad(-6.0), 0.0), 0.0, 0.0]) - d0
        schuetteln = jp.array([0.0, 0.0, jp.where(t < 2.8, jp.where(jp.mod(t, 1.4) < 0.7, grad(6.0), grad(-6.0)), 0.0), 0.0]) - d0

        # Unterziele: Folgen (Kamerabild), Umschauen (Blick halten), Rand (Ecken und Zufall im ganzen Bereich)
        neu_sub = info["kj_sub_rest"] <= 0
        folgen = ist + 0.6 * (blick - ist)
        seite = jax.random.uniform(r[6], minval=grad(10.0), maxval=grad(30.0)) * jp.where(jax.random.bernoulli(r[7]), 1.0, -1.0)
        umschauen = jp.where(jax.random.bernoulli(r[8], 0.25), jp.zeros(4),
                             jp.array([0.0, jax.random.uniform(r[9], minval=grad(-15.0), maxval=grad(8.0)), seite, 0.0])) - d0
        zuf = jax.random.uniform(r[10], (4,), minval=lo, maxval=hi)
        ecke = jp.where(jax.random.bernoulli(jax.random.fold_in(r[10], 1), 0.5, (4,)), lo, hi)
        rand = jp.where(jax.random.bernoulli(jax.random.fold_in(r[10], 2), 0.4, (4,)), ecke, zuf)
        sub = jp.select([f == 2, f == 3], [folgen, umschauen], rand)
        sub_s = jp.select([f == 2, f == 3], [jax.random.uniform(r[11], minval=c.kopf_j_bild_s[0], maxval=c.kopf_j_bild_s[1]),
                                             jax.random.uniform(r[11], minval=1.2, maxval=2.5)],
                          jax.random.uniform(r[11], minval=c.kopf_wechsel_range[0], maxval=c.kopf_wechsel_range[1]))
        info["kj_sub"] = jp.where(neu_sub, grenzen(sub), info["kj_sub"])
        info["kj_sub_rest"] = jp.where(neu_sub, jp.round(sub_s / dt).astype(jp.int32), info["kj_sub_rest"])

        soll = jp.select([f == 0, f == 1, f == 4, f == 5, f == 6], [ist, laufblick, nicken, schuetteln, blick], info["kj_sub"])
        rand = grad(0.2)
        soll = jp.where(f == 0, ist, grenzen(soll, rand))
        rm = roll_max(jp.minimum(ist[0] + ist[1], soll[0] + soll[1]) + d0[0] + d0[1])   # Rollen vorher auf die strengere Grenze
        soll = soll.at[3].set(jp.clip(soll[3], -rm + rand - d0[3], rm - rand - d0[3]))

        vmax, amax = grad(c.kopf_j_v_grad), grad(c.kopf_j_a_grad)
        e = soll - ist
        # Bremskurve für feste Schritte: mit höchstens amax genau zum Stehen, ohne Überschwingen (kopf_verlauf.profil)
        v_soll = jp.sign(e) * jp.minimum(vmax, amax * dt * (jp.sqrt(0.25 + 2 * jp.abs(e) / (amax * dt * dt)) - 0.5))
        v = info["kj_v"] + jp.clip(v_soll - info["kj_v"], -amax * dt, amax * dt)
        neu_ist = grenzen(ist + v * dt)
        info["kj_v"] = (neu_ist - ist) / dt
        info["kopf_ist"] = neu_ist

        # Meldung an das Rückenmark (KopfVomJetson): gemessene Stellung im Takt kj_hz, Geschwindigkeit aus zwei Meldungen
        kq = self.get_actuator_joints_qpos(data.qpos)[5:9]
        takt = info["kj_takt"] + dt * info["kj_hz"]
        seit = info["kj_mel_t"] + dt
        melden = (takt >= 1.0) & (info["kj_aus"] < 0.5)
        info["kj_mel_v"] = jp.where(melden, (kq - info["kj_mel"]) / seit, info["kj_mel_v"])
        info["kj_mel"] = jp.where(melden, kq, info["kj_mel"])
        info["kj_mel_t"] = jp.where(melden, 0.0, seit)
        info["kj_takt"] = jp.where(takt >= 1.0, takt - 1.0, takt)
        info["command"] = info["command"].at[3:7].set(info["kj_mel"] - d0)

    def _kopf_schritt(self, rng: jax.Array, info: dict[str, Any]) -> None:
        """Kopf direkt: neues Zufallsziel nach kopf_wechsel_range Sekunden, Ist folgt mit kopf_tempo (wie Studio sim.py
        _kopf_ziel). Das Ist steht in command[3:7], also in der Beobachtung, und wird im nächsten Schritt gestellt."""
        c = self._config
        r_ziel, r_ruhe, r_dauer = jax.random.split(rng, 3)
        unten = jp.array([c.kopf_hals[0], c.kopf_nicken[0], c.kopf_gieren[0], c.kopf_rollen[0]])
        oben = jp.array([c.kopf_hals[1], c.kopf_nicken[1], c.kopf_gieren[1], c.kopf_rollen[1]])
        neu = jp.where(jax.random.bernoulli(r_ruhe, c.kopf_ruhe_p), jp.zeros(4),
                       jax.random.uniform(r_ziel, (4,), minval=unten, maxval=oben))
        dauer = jp.round(jax.random.uniform(r_dauer, minval=c.kopf_wechsel_range[0], maxval=c.kopf_wechsel_range[1]) / self.dt)
        wechsel = info["kopf_rest"] <= 0
        info["kopf_ziel"] = jp.where(wechsel, neu, info["kopf_ziel"])
        # Kopf-Automatik wie im Studio (sim._kopf_ziel ohne Kopfeingabe): schaut in Dreh- und Laufrichtung, Anteil kopf_auto_p
        auto_neu = jax.random.bernoulli(jax.random.fold_in(r_ruhe, 5), c.kopf_auto_p).astype(jp.float32)
        info["kopf_auto"] = jp.where(wechsel, auto_neu, info["kopf_auto"])
        info["kopf_rest"] = jp.where(wechsel, dauer.astype(jp.int32), info["kopf_rest"] - 1)
        laeuft = jp.linalg.norm(info["command"][:3]) > 0.01
        soll = info["kopf_ziel"] * jp.where(laeuft, c.kopf_laufen_faktor, 1.0)
        vx, vy, wz = info["command"][0], info["command"][1], info["command"][2]
        grenze = jp.deg2rad(c.kopf_auto_gier_grad)
        gier = jp.clip(c.kopf_auto_vorhalt_s * wz + 0.5 * jp.arctan2(vy, jp.abs(vx) + 1e-6), -grenze, grenze)
        f = jp.where(laeuft, c.kopf_laufen_faktor, 1.0)                 # wie sim._kopf_ziel: danach Kopfbereich × laufen_faktor
        gier = jp.clip(gier, c.kopf_gieren[0] * f, c.kopf_gieren[1] * f)
        soll = jp.where(info["kopf_auto"] > 0.5, jp.array([0.0, 0.0, 1.0, 0.0]) * gier, soll)
        schritt = c.kopf_tempo * self.dt
        info["kopf_ist"] = info["kopf_ist"] + jp.clip(soll - info["kopf_ist"], -schritt, schritt)
        info["command"] = info["command"].at[3:7].set(info["kopf_ist"])

    def sample_command(self, rng: jax.Array) -> jax.Array:
        rng1, rng2, rng3, rng4, rng5, rng6, rng7, rng8 = jax.random.split(rng, 8)

        lin_vel_x = jax.random.uniform(
            rng1, minval=self._config.lin_vel_x[0], maxval=self._config.lin_vel_x[1]
        )
        lin_vel_y = jax.random.uniform(
            rng2, minval=self._config.lin_vel_y[0], maxval=self._config.lin_vel_y[1]
        )
        ang_vel_yaw = jax.random.uniform(
            rng3,
            minval=self._config.ang_vel_yaw[0],
            maxval=self._config.ang_vel_yaw[1],
        )

        neck_pitch = jax.random.uniform(
            rng5,
            minval=self._config.neck_pitch_range[0] * self._config.head_range_factor,
            maxval=self._config.neck_pitch_range[1] * self._config.head_range_factor,
        )

        head_pitch = jax.random.uniform(
            rng6,
            minval=self._config.head_pitch_range[0] * self._config.head_range_factor,
            maxval=self._config.head_pitch_range[1] * self._config.head_range_factor,
        )

        head_yaw = jax.random.uniform(
            rng7,
            minval=self._config.head_yaw_range[0] * self._config.head_range_factor,
            maxval=self._config.head_yaw_range[1] * self._config.head_range_factor,
        )

        head_roll = jax.random.uniform(
            rng8,
            minval=self._config.head_roll_range[0] * self._config.head_range_factor,
            maxval=self._config.head_roll_range[1] * self._config.head_range_factor,
        )

        # With 10% chance, set everything to zero.
        head_pitch = jp.clip(  # Momo: Hals + Kopf nicken in −30 … +20°
            head_pitch,
            self._config.head_pitch_sum_range[0] - neck_pitch,
            self._config.head_pitch_sum_range[1] - neck_pitch,
        )

        kmd = jp.where(
            jax.random.bernoulli(rng4, p=0.1),
            jp.zeros(7),
            jp.hstack(
                [
                    lin_vel_x,
                    lin_vel_y,
                    ang_vel_yaw,
                    neck_pitch,
                    head_pitch,
                    head_yaw,
                    head_roll,
                ]
            ),
        )
        if self._config.langsam_p > 0:
            # Stufe 12.6: mit langsam_p ein einzelner kleiner Befehl, gleich verteilt auf vor, zurück, links, rechts und
            # beide Drehrichtungen (|v| 0,02–0,08 m/s, |ω| 0,1–0,4 rad/s)
            k1, k2, k3 = jax.random.split(jax.random.fold_in(rng4, 17), 3)
            achse = jax.random.randint(k1, (), 0, 6)
            vz = jp.where(achse % 2 == 0, 1.0, -1.0)
            betrag = jp.where(achse < 4, jax.random.uniform(k2, minval=0.02, maxval=0.08), jax.random.uniform(k2, minval=0.1, maxval=0.4))
            klein = jp.zeros(3).at[achse // 2].set(vz * betrag)
            kmd = jp.where(jax.random.bernoulli(k3, self._config.langsam_p), kmd.at[:3].set(klein), kmd)
        if self._config.null_p > 0:
            # nach langsam_p, sonst wird der Nullbefehl dort fast ganz verdrängt (12.6 lief bei Nullbefehl 17 cm in 10 s)
            kmd = jp.where(jax.random.bernoulli(jax.random.fold_in(rng4, 23), self._config.null_p), kmd.at[:3].set(0.0), kmd)
        return kmd
