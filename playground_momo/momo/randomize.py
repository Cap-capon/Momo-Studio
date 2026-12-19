# Copyright 2025 DeepMind Technologies Limited / Antoine Pirrone - Steve Nguyen; Anpassung 2026 Koreva eG. Apache 2.0.
"""Domain Randomization für Momo (abgeleitet von playground/common/randomize.py).

Bereiche nach Checkliste „Digitaler Zwilling“, Abschnitt 9 (Vorschlag, nach dem ersten Training bestätigen):
Gesamtmasse ±8 %, je Körper ±15 %, Schwerpunkt Rumpf ±8 mm (x, y) / ±10 mm (z), Kopf ±5 mm,
Servo-Parameter ±10 %, Bodenreibung 0,4 … 1,2. Verzögerung über noise_config (action/imu delay) in joystick.py.
Unterschied zum Original: Rumpf-Index nach Namen (Original nahm Körper 1 = 'base' ohne Masse).
"""
import jax
import jax.numpy as jp
import mujoco
from mujoco import mjx


def ball_masse_parameter():
    """(Masse bei 4 cm, Exponent) der Ballmasse m = m0 · (d / 4 cm)^k aus welt.ball_masse des Studios, damit Training und Studio
    gleich rechnen; ohne Studio-Code 3 g und 2,43 (Tischtennis 4 cm 3 g … Softball 20 cm 150 g)."""
    import math
    try:
        from momo_zwilling.studio import welt as W
        m0, m1 = float(W.ball_masse(0.04)), float(W.ball_masse(0.20))
        return m0, math.log(m1 / m0) / math.log(5.0)
    except Exception:
        return 0.003, 2.43


def make(mj_model: mujoco.MjModel, reibung=(0.4, 1.2), greifer_last_kg=0.0, weich=None, akku=None, motor_schwach_p=0.0,
         motor_schwach=(0.5, 0.8), masse=None, oberschenkel_kg=0.0, ball_dm=None, gitter_reibung=None):
    """reibung: Bereich der Bodenreibung; greifer_last_kg: zufällige Last 0 … Wert in jeder Hand (Trainingskette);
    weich: Bereich der Zeitkonstante des Bodens (solref[0], s; MuJoCo 0,02 = hart, größer = nachgiebig wie Teppich oder Sand).
    akku: Bereich eines gemeinsamen Faktors auf alle Servo-Kräfte (schwacher Akku: kleinere Spannung, weniger Kraft);
    motor_schwach_p: Anteil der Umgebungen, in denen ein zufälliger Servo nur motor_schwach × seiner Kraft hat (Robustheit).
    masse: Bereich der Gesamtmasse als Faktor auf die Nominalmasse, genau eingehalten (die Streuung je Körper verschiebt nur die
    Verteilung); ohne Angabe wie bisher Gesamt ±8 % mal je Körper ±15 %. oberschenkel_kg: dazu je Oberschenkel 0 … Wert. Mit Nominal 4,64 kg, masse [0,98, 1,02] und 0,06 kg: 4,55–4,85 kg."""
    finger = jp.array([mj_model.body(n).id for n in ("left_finger", "right_finger")])
    oberschenkel = jp.array([mj_model.body(n).id for n in ("left_roll_to_pitch_assembly", "right_roll_to_pitch_assembly")])
    boden = jp.array([mj_model.geom("floor").id] + [i for i in range(mj_model.ngeom) if (mj_model.geom(i).name or "").startswith(("kante_", "keil_"))])
    # Teppich und Kissen der Wohnung (keil_weich_*) behalten ihre eigene Weichheit, nur die Reibung folgt dem Boden
    boden_hart = jp.array([mj_model.geom("floor").id] + [i for i in range(mj_model.ngeom) if (mj_model.geom(i).name or "").startswith(("kante_", "keil_")) and "_weich_" not in (mj_model.geom(i).name or "")])
    # ball_dm: Balldurchmesser je Umgebung zufällig, Masse passend (Tischtennis 4 cm 3 g …
    # Softball 20 cm 150 g: m = 3 g · (d / 4 cm)^2,43), Trägheit einer Hohlkugel 2/3 · m · r². Die Szene legt den größten Ball an
    # (Hüllkugel für die Kollisionssuche); reset setzt den Ball auf seinen Radius (joystick.py).
    # gitter_reibung: Rampen, Treppen, Stangen des Geländegitters (Namen *_gitter*) bekommen
    # eine eigene Reibung, damit jede Rampe schaffbar bleibt (15° braucht mindestens tan 15° = 0,27, beim Gehen mehr);
    # die Ebene darf weiter glatt sein (Studio „glatt“). Ohne Angabe: wie der Boden.
    gitter = jp.array([i for i in range(mj_model.ngeom) if "_gitter" in (mj_model.geom(i).name or "")], dtype=int)
    hat_ball = ball_dm is not None and mujoco.mj_name2id(mj_model, mujoco.mjtObj.mjOBJ_GEOM, "ball_geom") >= 0
    if hat_ball:
        ball_m0, ball_k = ball_masse_parameter()
        ball_geom = mj_model.geom("ball_geom").id
        ball_koerper = int(mj_model.geom_bodyid[ball_geom])
    rumpf = mj_model.body("trunk_assembly").id
    # Momos eigene Körper (Masse zufällig, Gesamtmasse normiert); Ball und Spielzeugauto behalten ihre Masse
    roboter = jp.array(mj_model.body_rootid == mj_model.body_rootid[rumpf])
    # Spielzeugauto (ding_*_aufbau/_rad_*): Reibung = Bodenreibung der Umgebung wie im Studio (welt.szene)
    mit_boden = jp.array([i for i in range(mj_model.ngeom) if (mj_model.geom(i).name or "").startswith("ding_") and mj_model.geom_bodyid[i] != 0], dtype=int)
    kopf = mj_model.body("head_assembly").id
    nu = mj_model.nu
    dof_addr = jp.array([mj_model.jnt_dofadr[mj_model.actuator_trnid[i, 0]] for i in range(nu)])
    joint_addr = jp.array([mj_model.jnt_qposadr[mj_model.actuator_trnid[i, 0]] for i in range(nu)])

    def domain_randomize(model: mjx.Model, rng: jax.Array):
        @jax.vmap
        def rand(rng):
            k = jax.random.split(rng, 12)
            k2 = jax.random.split(jax.random.fold_in(rng, 99), 4)   # eigene Schlüssel: die 12 von oben bleiben wie bisher
            mu = jax.random.uniform(k[0], minval=reibung[0], maxval=reibung[1])
            geom_friction = model.geom_friction.at[boden, 0].set(mu).at[mit_boden, 0].set(mu)
            if gitter_reibung and gitter.shape[0]:
                mu_g = jax.random.uniform(jax.random.fold_in(rng, 93), minval=gitter_reibung[0], maxval=gitter_reibung[1])
                geom_friction = geom_friction.at[gitter, 0].set(mu_g)
            solref = model.geom_solref
            if weich:
                solref = solref.at[boden_hart, 0].set(jax.random.uniform(k[11], minval=weich[0], maxval=weich[1]))
            fl = model.dof_frictionloss.at[dof_addr].set(model.dof_frictionloss[dof_addr] * jax.random.uniform(k[1], (nu,), minval=0.9, maxval=1.1))
            arm = model.dof_armature.at[dof_addr].set(model.dof_armature[dof_addr] * jax.random.uniform(k[2], (nu,), minval=0.9, maxval=1.1))
            dmp = model.dof_damping.at[dof_addr].set(model.dof_damping[dof_addr] * jax.random.uniform(k[3], (nu,), minval=0.9, maxval=1.1))
            ipos = model.body_ipos.at[rumpf].add(jax.random.uniform(k[4], (3,), minval=jp.array([-0.008, -0.008, -0.010]),
                                                                    maxval=jp.array([0.008, 0.008, 0.010])))
            ipos = ipos.at[kopf].add(jax.random.uniform(k[5], (3,), minval=-0.005, maxval=0.005))
            gesamt = jax.random.uniform(k[6], minval=0.92, maxval=1.08)
            je = jp.where(roboter, jax.random.uniform(k[7], (model.nbody,), minval=0.85, maxval=1.15), 1.0)
            if masse:
                je_masse = model.body_mass * je
                f_gesamt = jax.random.uniform(jax.random.fold_in(rng, 77), minval=masse[0], maxval=masse[1])
                mass = jp.where(roboter, je_masse * (f_gesamt * jp.sum(model.body_mass * roboter) / jp.sum(je_masse * roboter)), model.body_mass)
                mass = mass.at[oberschenkel].add(jax.random.uniform(jax.random.fold_in(rng, 78), (2,), minval=0.0, maxval=oberschenkel_kg))
            else:
                mass = jp.where(roboter, model.body_mass * gesamt * je, model.body_mass)
            mass = mass.at[finger].add(jax.random.uniform(k[10], (2,), minval=0.0, maxval=greifer_last_kg))
            qpos0 = model.qpos0.at[joint_addr].add(jax.random.uniform(k[8], (nu,), minval=-0.03, maxval=0.03))
            f = jax.random.uniform(k[9], (nu,), minval=0.9, maxval=1.1)
            if akku:
                f = f * jax.random.uniform(k2[0], minval=akku[0], maxval=akku[1])
            if motor_schwach_p > 0:
                welcher = jax.random.randint(k2[1], (), 0, nu)
                schwach = jax.random.uniform(k2[2], minval=motor_schwach[0], maxval=motor_schwach[1])
                ja = jax.random.bernoulli(k2[3], motor_schwach_p)
                f = f.at[welcher].multiply(jp.where(ja, schwach, 1.0))
            kp = model.actuator_gainprm[:, 0]
            gain = model.actuator_gainprm.at[:, 0].set(kp * f)
            bias = model.actuator_biasprm.at[:, 1].set(-kp * f)
            gsize, inertia = model.geom_size, model.body_inertia
            if hat_ball:
                dm = jax.random.uniform(jax.random.fold_in(rng, 91), minval=ball_dm[0], maxval=ball_dm[1])
                mb = ball_m0 * (dm / 0.04) ** ball_k
                gsize = gsize.at[ball_geom, 0].set(dm / 2)
                mass = mass.at[ball_koerper].set(mb)
                inertia = inertia.at[ball_koerper].set(jp.full(3, 2.0 / 3.0 * mb * (dm / 2) ** 2))
            return geom_friction, solref, ipos, fl, arm, dmp, mass, qpos0, gain, bias, gsize, inertia

        friction, solref, ipos, fl, arm, dmp, mass, qpos0, gain, bias, gsize, inertia = rand(rng)
        in_axes = jax.tree_util.tree_map(lambda x: None, model)
        in_axes = in_axes.tree_replace({"geom_friction": 0, "geom_solref": 0, "body_ipos": 0, "dof_frictionloss": 0, "dof_armature": 0, "dof_damping": 0,
                                        "body_mass": 0, "qpos0": 0, "actuator_gainprm": 0, "actuator_biasprm": 0,
                                        **({"geom_size": 0, "body_inertia": 0} if hat_ball else {})})
        model = model.tree_replace({"geom_friction": friction, "geom_solref": solref, "body_ipos": ipos, "dof_frictionloss": fl, "dof_armature": arm,
                                    "dof_damping": dmp, "body_mass": mass, "qpos0": qpos0, "actuator_gainprm": gain, "actuator_biasprm": bias,
                                    **({"geom_size": gsize, "body_inertia": inertia} if hat_ball else {})})
        return model, in_axes

    return domain_randomize
