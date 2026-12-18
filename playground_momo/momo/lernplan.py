# Copyright 2026 Koreva eG. Apache 2.0.
"""Lernplan daten/training_stufen.yaml lesen: Stufen mit fertiger Umgebung für joystick.py.

Die Blöcke kopf: und arme: stehen in Grad (dort trägt Tom gemessene Werte ein) und werden hier in die Umgebungswerte
kopf_* und arme_* in rad übersetzt, für Stufen mit kopf_direkt bzw. arme_direkt. Werte in umgebung der Stufe gehen vor.
Benutzt von runner.py (Training) und momo_zwilling/kette.py (Kette, Prüfung); ohne jax, damit die Prüfung leicht bleibt.
"""
import math
import os

import yaml

KOPF_ACHSEN = ("hals", "nicken", "gieren", "rollen")
ARM_ACHSEN = ("schulter_nicken", "schulter_seit", "ellbogen", "handgelenk", "greifer")     # Reihenfolge wie GESTEN_JOINTS je Arm


def pfad():
    return os.environ.get("MOMO_STUFEN", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))),
                                                      "daten", "training_stufen.yaml"))


def lernplan_pfad():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "daten", "training_stufen.yaml")


def lesen(datei=None):
    """Lernplan lesen. Eine Baukasten-Datei (art: eigene_stufen, z. B. MOMO_STUFEN=daten/eigene_stufen.yaml) wird geprüft und
    mit den festen Werten des Lernplans zu einem vollständigen Plan ausgebaut (baukasten.py); Verstöße brechen hier ab."""
    plan = yaml.safe_load(open(datei or pfad(), encoding="utf-8"))
    if isinstance(plan, dict) and plan.get("art") == "eigene_stufen":
        from . import baukasten
        plan = baukasten.ausbauen(plan, yaml.safe_load(open(lernplan_pfad(), encoding="utf-8")))
    return plan


def _rad(werte):
    return [math.radians(float(x)) for x in werte]


def umgebung(plan, st):
    u = dict(st.get("umgebung") or {})
    if u.get("kopf_direkt"):
        k = plan.get("kopf") or {}
        for achse in KOPF_ACHSEN:
            u.setdefault(f"kopf_{achse}", _rad(k.get(f"{achse}_grad", (0, 0))))
        u.setdefault("kopf_tempo", float(k.get("tempo_rad_s", 1.0)))
        u.setdefault("kopf_laufen_faktor", float(k.get("laufen_faktor", 1.0)))
    if u.get("arme_direkt"):
        a = plan.get("arme") or {}
        grenzen = [_rad(a.get(f"{achse}_grad", (0, 0))) for achse in ARM_ACHSEN]
        u.setdefault("arme_unten", [g[0] for g in grenzen])
        u.setdefault("arme_oben", [g[1] for g in grenzen])
        u.setdefault("arme_ecken_p", float(a.get("ecken_p", 0.3)))
    return u


def stufen(datei=None):
    """Alle Stufen, umgebung fertig übersetzt."""
    plan = lesen(datei)
    return [dict(st, umgebung=umgebung(plan, st)) for st in plan["stufen"]]
