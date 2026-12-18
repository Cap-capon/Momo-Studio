# Copyright 2025 DeepMind Technologies Limited
# Copyright 2025 Antoine Pirrone - Steve Nguyen
# Copyright 2026 Koreva eG (Momo-Anpassung)
#
# Licensed under the Apache License, Version 2.0 (the "License"); see LICENSE in Open_Duck_Playground.
"""Konstanten für Momo (abgeleitet von open_duck_mini_v2/constants.py)."""
import os

from etils import epath

ROOT_PATH = epath.Path(__file__).parent
# Modell aus dem Modellbauer (09_code/zwilling/ausgabe/modell), im Container /zwilling/ausgabe/modell
MODELL = epath.Path(os.environ.get("MOMO_MODELL", "/zwilling/ausgabe/modell"))
FLAT_TERRAIN_XML = MODELL / "scene_flat_terrain.xml"
STUDIO_XML = MODELL / "scene_studio.xml"          # Momo-Studio: Szene mit Gegenständen (momo_zwilling/studio/welt.py)


def task_to_xml(task_name: str) -> epath.Path:
    if task_name.startswith("gelaende:"):         # Trainingskette: Höhenfeld je Stufe (gelaende.py), z. B. gelaende:stufe4
        return MODELL / f"scene_gelaende_{task_name.split(':', 1)[1]}.xml"
    return {"flat_terrain": FLAT_TERRAIN_XML, "studio": STUDIO_XML}[task_name]


FEET_SITES = ["left_foot", "right_foot"]
LEFT_FEET_GEOMS = ["left_foot_bottom_tpu"]
RIGHT_FEET_GEOMS = ["right_foot_bottom_tpu"]
FEET_GEOMS = LEFT_FEET_GEOMS + RIGHT_FEET_GEOMS


def fuss_kontakt_geoms(m):
    """Geom-Ids, mit denen jeder Fuß den Boden berührt → [[links …], [rechts …]]. Seit vier Kugeln
    <quader>_0 … _3 (momo_zwilling/sohle.py); ältere Modelle: der Quader selbst."""
    aus = []
    for name in FEET_GEOMS:
        ids = [i for i in range(m.ngeom) if (m.geom(i).name or "").startswith(name + "_") and (m.geom(i).name or "")[len(name) + 1:].isdigit()]
        aus.append(ids or [m.geom(name).id])
    return aus
FEET_POS_SENSOR = [f"{site}_pos" for site in FEET_SITES]

# Gelenke, die die Laufpolicy steuert – gleiche Reihenfolge wie das Original (Beobachtung bleibt runtime-kompatibel)
POLICY_JOINTS = [
    "left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
    "neck_pitch", "head_pitch", "head_yaw", "head_roll",
    "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle",
]
# Gelenke, die Gesten fahren (nicht in der Policy): Antennen und Arme, gesteuert vom Gestenplan
GESTEN_JOINTS = [
    "left_antenna", "right_antenna",
    "left_shoulder_pitch", "left_shoulder_roll", "left_elbow", "left_wrist_roll", "left_gripper",
    "right_shoulder_pitch", "right_shoulder_roll", "right_elbow", "right_wrist_roll", "right_gripper",
]
# Armgelenke (Gesten-Gelenke ohne Antennen); mit arme_policy (Stufe 7) hängen sie als Aktionen 14–23 hinter POLICY_JOINTS
ARM_JOINTS = GESTEN_JOINTS[2:]
JOINTS_ORDER_NO_HEAD = [j for j in POLICY_JOINTS if not j.startswith(("neck", "head"))]

ROOT_BODY = "trunk_assembly"
GRAVITY_SENSOR = "upvector"
GLOBAL_LINVEL_SENSOR = "global_linvel"
GLOBAL_ANGVEL_SENSOR = "global_angvel"
LOCAL_LINVEL_SENSOR = "local_linvel"
ACCELEROMETER_SENSOR = "accelerometer"
GYRO_SENSOR = "gyro"
