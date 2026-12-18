"""Knüppel → Fahrbefehl (vx, vy, wz), stufenlos mit Totzone, Expo-Kurve, Höchsttempo und Rampe. Werte aus daten/fahrkurve.yaml.

Ohne Abhängigkeiten außer der Standardbibliothek (yaml optional), damit dasselbe Modul im Studio und auf dem Gehirn läuft.
"""
import math
import os

VORGABE = {"totzone": 0.06, "expo": 0.5, "expo_wz": 0.0, "hoechst": {"vx_vor": 0.22, "vx_zurueck": 0.15, "vy": 0.11, "wz": 1.0},
           "rampe": {"vx": 0.8, "vy": 0.8, "wz": 4.0}}


def laden(pfad=None):
    pfad = pfad or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "daten", "fahrkurve.yaml")
    k = {**VORGABE, "hoechst": dict(VORGABE["hoechst"]), "rampe": dict(VORGABE["rampe"])}
    try:
        import yaml
        with open(pfad, encoding="utf-8") as f:
            d = yaml.safe_load(f) or {}
        for s in ("hoechst", "rampe"):
            k[s].update(d.get(s) or {})
        for s in ("totzone", "expo", "expo_wz"):
            if s in d:
                k[s] = float(d[s])
    except (OSError, ImportError):
        pass
    return k


def achse(x, totzone, expo):
    """−1 … 1 → −1 … 1: Totzone, danach stufenlos mit Expo-Kurve (stetig, am Rand der Totzone 0)."""
    x = max(-1.0, min(1.0, float(x)))
    if abs(x) <= totzone:
        return 0.0
    u = (abs(x) - totzone) / (1.0 - totzone)
    return math.copysign((1.0 - expo) * u + expo * u ** 3, x)


def befehl(vx, vy, wz, k, totzone=None):
    """Knüppelwerte (−1 … 1, vorwärts +) → Ziel-Fahrbefehl in m/s, m/s, rad/s. totzone=0, wenn die Eingabe schon eine hat."""
    t = k["totzone"] if totzone is None else totzone
    h = k["hoechst"]
    ax, ay, aw = achse(vx, t, k["expo"]), achse(vy, t, k["expo"]), achse(wz, t, k.get("expo_wz", k["expo"]))
    return (ax * (h["vx_vor"] if ax >= 0 else h["vx_zurueck"]), ay * h["vy"], aw * h["wz"])


def rampe(ist, ziel, dt, k):
    """Ist-Befehl höchstens um rampe × dt je Achse an das Ziel heranführen."""
    r = k["rampe"]
    return tuple(i + max(-g * dt, min(g * dt, z - i)) for i, z, g in zip(ist, ziel, (r["vx"], r["vy"], r["wz"])))
