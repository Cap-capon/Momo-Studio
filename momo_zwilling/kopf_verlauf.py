"""Kopfverläufe wie hals.py auf dem Jetson, für die CPU-Prüfung (kette.pruefen) mit Hals am Jetson. Gleiche Grenzen, gleiches
Tempo und gleiche Fälle wie joystick._kopf_jetson im Training. Winkel in rad relativ zur Grundstellung (Kopf: 0 = Bauplan).
Ein Verlauf ist eine Funktion t → Kopfstellung, die kette.fall direkt an die Kopfservos gibt (selbst = True: eigenes Profil)."""
import math

import numpy as np

GRAD = np.array([[-20.0, 35.0], [-40.0, 45.0], [-35.0, 35.0], [-30.0, 30.0]])   # Hals, nicken, drehen, rollen
SUMME_GRAD = (-30.0, 20.0)
V_GRAD, A_GRAD = 30.0, 120.0
FAELLE = ("laufblick", "folgen", "umschauen", "nicken", "schuetteln", "ziel", "rand", "still")


RAND_SOLL = math.radians(0.2)       # Soll so weit innerhalb der Grenzen: das Bremsen schwingt nie über die Grenze


def grenzen(k, halb=1.0, rand=0.0):
    g = np.radians(GRAD) * halb
    k = np.clip(np.asarray(k, float), g[:, 0] + rand, g[:, 1] - rand)
    lo, hi = (math.radians(x) * halb for x in SUMME_GRAD)
    k[1] = np.clip(k[1], lo + rand - k[0], hi - rand - k[0])
    # Rollen höchstens 15°, wenn Hals + nicken unter −20° (gesten.regelverstoesse). Stetig gemacht: von −10° bis −20° geht
    # die Rollgrenze von 30° auf 15° zurück, sonst springt die Grenze beim Überschreiten und mit ihr die Beschleunigung.
    rm = roll_max(k[0] + k[1])
    k[3] = np.clip(k[3], -rm + rand, rm - rand)
    return k


def roll_max(summe):
    return math.radians(15.0) + math.radians(15.0) * min(max((summe - math.radians(-20.0)) / math.radians(10.0), 0.0), 1.0)


def ecken(halb=1.0):
    """Ränder des Bereichs: Summe ganz oben und ganz unten, drehen und rollen am Anschlag."""
    r = np.radians
    return [grenzen(r(p), halb) for p in ([35, -15, 0, 0], [0, 20, 35, 0], [-20, -10, -35, 0], [0, -30, 0, 15],
                                          [0, 0, 35, 30], [0, 0, -35, -30], [35, -15, -35, 0], [0, -30, 35, -15])]


class Verlauf:
    """fall aus FAELLE. kommando(t) → (vx, vy, wz) für den Laufblick, d = MjData (Momos Lage für „ziel“ und „folgen“)."""
    selbst = True

    def __init__(self, fall, d, dt, kommando=lambda t: (0.0, 0.0, 0.0), seed=0, halb=1.0):
        assert fall in FAELLE, fall
        self.fall, self.d, self.dt, self.kommando, self.halb = fall, d, dt, kommando, halb
        self.meldung_aus = fall == "still"
        self.rng = np.random.default_rng(seed)
        self.ist, self.v, self.sub, self.sub_rest = np.zeros(4), np.zeros(4), np.zeros(4), 0.0
        self.ecken = ecken(halb)
        self.ziel, self.ziel_v, self.ziel_rest = None, np.zeros(2), 0.0   # Ziel erst beim ersten Schritt, nach dem Zurücksetzen

    def _ziel_neu(self):
        art = self.rng.integers(3)
        self.art = art
        w = self.rng.uniform(0, 2 * math.pi)
        self.ziel = self.d.qpos[0:2] + self.rng.uniform(0.5, 4.0) * np.array([math.cos(w), math.sin(w)])
        self.ziel_h = self.rng.uniform(*((0.1, 0.3), (0.3, 0.7), (1.0, 1.8))[art])

    def _ziel_schritt(self):
        if self.ziel is None:
            self._ziel_neu()
        mitte = self.d.qpos[0:2]
        self.ziel_rest -= self.dt
        if self.ziel_rest <= 0:
            if self.rng.random() < 0.1:
                self._ziel_neu()
            w = self.rng.uniform(0, 2 * math.pi)
            self.ziel_v = 0.0 if self.rng.random() < 0.35 else self.rng.uniform(0.2, (1.5, 1.2, 1.2)[self.art]) * np.array([math.cos(w), math.sin(w)])
            self.ziel_rest = self.rng.uniform(*((0.3, 1.5), (0.5, 2.5), (1.0, 4.0))[self.art])
        d = self.ziel + self.ziel_v * self.dt - mitte
        r = max(np.hypot(*d), 1e-6)
        self.ziel = mitte + d / r * np.clip(r, 0.5, 4.0)
        q = self.d.qpos[3:7]
        gier = math.atan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))
        az = math.atan2(d[1], d[0]) - gier
        az = math.atan2(math.sin(az), math.cos(az))
        el = math.atan2(self.ziel_h - (self.d.qpos[2] + 0.13), r)
        return grenzen([0.0, el, az, 0.0], self.halb)

    def __call__(self, schritt):
        t = schritt * self.dt
        r = math.radians
        f = self.fall
        if f in ("nicken", "schuetteln") and np.linalg.norm(self.kommando(t)) > 0.01:
            f = "laufblick"                                    # Gesten nie beim Laufen (hals.py)
        if f == "laufblick":
            soll = [0.0, r(-10), float(np.clip(r(15) * self.kommando(t)[2], r(-15), r(15))), 0.0]
        elif f == "nicken":
            soll = [0.0, r(-6) if t < 2.0 and t % 1.0 < 0.5 else 0.0, 0.0, 0.0]
        elif f == "schuetteln":
            soll = [0.0, 0.0, (r(6) if t % 1.4 < 0.7 else r(-6)) if t < 2.8 else 0.0, 0.0]
        elif f == "ziel":
            soll = self._ziel_schritt()
        elif f == "still":
            soll = self.ist
        else:
            blick = self._ziel_schritt()
            self.sub_rest -= self.dt
            if self.sub_rest <= 0:
                if f == "folgen":
                    self.sub, self.sub_rest = self.ist + 0.6 * (blick - self.ist), self.rng.uniform(0.25, 0.6)
                elif f == "umschauen":
                    seite = self.rng.uniform(r(10), r(30)) * self.rng.choice([-1, 1])
                    self.sub = np.zeros(4) if self.rng.random() < 0.25 else np.array([0.0, self.rng.uniform(r(-15), r(8)), seite, 0.0])
                    self.sub_rest = self.rng.uniform(1.2, 2.5)
                else:                                          # rand: Ecken der Reihe nach, je 1,5 s halten
                    self.sub, self.sub_rest = self.ecken[int(t / 1.5) % len(self.ecken)], 1.5
            soll = self.sub
        self.ist, self.v = profil(self.ist, self.v, grenzen(soll, self.halb, RAND_SOLL), self.dt, self.halb)
        return self.ist.copy()


def profil(ist, v, soll, dt, halb=1.0):
    """Ein Schritt zum Soll mit höchstens V_GRAD und A_GRAD (Anfahren und Bremsen), wie hals.py. → (ist, v)"""
    vmax, amax = math.radians(V_GRAD), math.radians(A_GRAD)
    soll = np.array(soll, float)
    rm = roll_max(min(ist[0] + ist[1], soll[0] + soll[1]))   # Rollen schon vorher auf die strengere Grenze bringen
    soll[3] = np.clip(soll[3], -rm + RAND_SOLL, rm - RAND_SOLL)
    e = soll - ist
    # Bremskurve für feste Schritte: kommt mit höchstens amax genau zum Stehen, ohne Überschwingen (sonst schneidet die
    # Grenze am Rand die Bewegung ab, und die Beschleunigung springt)
    v_soll = np.sign(e) * np.minimum(vmax, amax * dt * (np.sqrt(0.25 + 2 * np.abs(e) / (amax * dt * dt)) - 0.5))
    v = v + np.clip(v_soll - v, -amax * dt, amax * dt)
    neu = grenzen(ist + v * dt, halb)
    return neu, (neu - ist) / dt


class Ziele:
    """Feste Zielstellungen (ziel(schritt) → Kopf) mit dem Profil des Jetson angefahren, für die bisherigen Kopffälle."""
    selbst = True
    meldung_aus = False

    def __init__(self, ziel, dt, halb=1.0):
        self.ziel, self.dt, self.halb = ziel, dt, halb
        self.ist, self.v = np.zeros(4), np.zeros(4)

    def __call__(self, schritt):
        self.ist, self.v = profil(self.ist, self.v, grenzen(self.ziel(schritt), self.halb, RAND_SOLL), self.dt, self.halb)
        return self.ist.copy()
