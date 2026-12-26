"""Momo-Studio: Laufstände der K-Runden (versuch_k4, K41) mit eigener Ansteuerung, wie playground_momo/momo/joystick.py dort.

Die Policy korrigiert eine feste Folge (Referenz, 112 Takte), statt Ziele um die Grundstellung zu stellen:
    Beinziel = Referenz · Blende + Stehpose · (1 − Blende) + Aktion · Skala, Knöchel im Stand zusätzlich die Grundreaktion.
Die Blende läuft in 25 Takten zwischen 0 (Stand) und 1 (Gehen), Skala 1° je Aktionseinheit beim Gehen, an den Knöcheln im
Stand 2°. Im Stand hält die Schrittuhr am Takt uhr_takt. Trainiert ist nur das Tempo 0,01 m/s, jeder Fahrbefehl über der
Schwelle wird deshalb zu genau diesem Tempo.

Neben der ONNX liegt <onnx>.k.json (Werte aus training_stufen.yaml der Runde und der Stehpose ihres Modells) und die Referenz.
Ohne diese Datei lädt das Studio die Policy wie bisher. Nicht nachgebildet: Spiel der Beinservos (0,25°) und die Streuung.

versuch_h120 ("anlauf": true im k.json): Der erste Doppelschritt aus dem Stand kommt aus der Anlauftabelle der Referenz statt aus der
überblendeten Folge, wie KorrekturReferenz.erster in joystick.py. Mit "befehl_voll" geht er nur bei klar vorwärts gerichtetem Befehl,
alles andere heißt stehen, wie befehl() in korrektur.py des Rückenmarks.
"""
import json
import math
import os

import numpy as np

from .sim import Laeufer

BEINE = np.r_[0:5, 9:14]            # in POLICY_JOINTS
BEIN_REFERENZ = np.r_[0:5, 11:16]   # in den 40 Werten je Takt der Referenz
KNOECHEL = np.array([4, 9])         # in BEINE
SPIEGEL_REIHE = np.array([5, 6, 7, 8, 9, 0, 1, 2, 3, 4])
SPIEGEL_VZ = np.array([-1, -1, -1, 1, 1] * 2, dtype=float)


def uebergang_werte(onnx_pfad):
    """<onnx>.uebergang.json (K41_uebergang.k.json des Trainings): Start in der alten Stehpose, dann weich in die des Beiblatts."""
    p = onnx_pfad + ".uebergang.json"
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def k_werte(onnx_pfad):
    """Inhalt von <onnx>.k.json oder None, wenn die Policy keine aus einer K-Runde ist."""
    p = onnx_pfad + ".k.json"
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        w = json.load(f)
    w["referenz"] = os.path.join(os.path.dirname(onnx_pfad), w["referenz"])
    return w


class KLaeufer(Laeufer):
    def __init__(self, m, d, onnx_pfad, werte=None, k=None):
        self.k = k or k_werte(onnx_pfad)
        if self.k is None:
            raise RuntimeError(f"{onnx_pfad}.k.json fehlt")
        z = np.load(self.k["referenz"])
        self.ref = np.asarray(z["ref"], dtype=float)[:, BEIN_REFERENZ]
        self.laenge = len(self.ref)
        self.anlauf = None
        if self.k.get("anlauf"):
            a = np.asarray(z["anlauf"], dtype=float)
            if a.shape != (self.laenge, 10) or int(self.k.get("periode") or self.laenge) != self.laenge:
                raise RuntimeError("Anlauftabelle passt nicht zur Referenz")
            self.start = int(self.k.get("uhr_takt", 0))
            self.anlauf = a[:, SPIEGEL_REIHE] * SPIEGEL_VZ if self.start >= self.laenge // 2 else a
        self.k_qpos = np.asarray(self.k["stehpose_qpos"], dtype=float)
        self.k_ctrl = np.asarray(self.k["stehpose_ctrl"], dtype=float)
        if len(self.k_ctrl) != m.nu:
            raise RuntimeError(f"Stehpose hat {len(self.k_ctrl)} Stellziele, das Modell {m.nu}")
        super().__init__(m, d, onnx_pfad, werte)
        if not self.erweitert:
            raise RuntimeError("K-Laufstand erwartet 140 Beobachtungswerte")
        self.perioden_schritte = int(self.k.get("periode") or self.laenge)
        self.default_full = self.k_ctrl.copy()
        self.default_act = self.default_full[self.pol_ids]
        self.heim = self.default_act[BEINE].copy()
        # Tiefere Stehpose (versatz_grad): verschiebt Grundstellung und Folge am Servo, das Netz sieht weiter die alte Pose.
        # Gelenkwinkel zählen gegen die neue Stehpose, von den Motorzielen in der Beobachtung geht die Verschiebung wieder ab.
        self.versatz = np.zeros(len(self.pol_ids))
        self.versatz[BEINE] = np.radians(self.k.get("versatz_grad") or np.zeros(10))
        g = self.k.get("grenzen_ziel_grad")
        self.grenzen = np.radians(np.asarray(g, dtype=float)).T if g else None
        self.hals_echt = self.k.get("hals_meldung") == "echt"
        self.ue = uebergang_werte(onnx_pfad)
        if self.ue:
            self.v_tief = self.versatz.copy()
            self.v_alt = np.zeros(len(self.pol_ids))
            self.v_alt[BEINE] = np.radians(self.ue["stehpose_alt_grad"]) - np.asarray(self.k["grundstellung_rad"], dtype=float)[BEINE]
        self.hinweis_fest = self.k.get("hinweis_studio", "")
        self.hinweis_text = self.hinweis_fest
        self.kopf_jetson = True
        self.zuruecksetzen()

    def _ue_mischen(self):
        self.ue_s = 0.5 - 0.5 * math.cos(math.pi * self.ue_u)
        self.versatz = self.v_alt + self.ue_s * (self.v_tief - self.v_alt)

    def uebergang_weiter(self, richtung):
        """Pose einen Takt weiter: +1 zur tiefen, −1 zur alten, 0 halten. Wie k41_uebergang.py: zuerst die Pose, dann rechnen.
        Die schon gebaute Beobachtung zieht um die Änderung nach (Gelenkwinkel und Motorziele zählen gegen die neue Pose)."""
        if richtung and (self.mix > 0 or self.i != int(self.k.get("uhr_takt", 0))):
            richtung = 0
        vorher = self.versatz.copy()
        self.ue_u = min(1.0, max(0.0, self.ue_u + richtung * 0.02 / float(self.ue["dauer_s"])))
        self._ue_mischen()
        p = len(self.pol_ids)
        self.obs[13:13 + p] -= (self.versatz - vorher).astype(np.float32)
        self.obs[83:83 + p] -= (self.versatz - vorher).astype(np.float32)

    def _uebergang_regel(self):
        """Richtung für diesen Takt nach UEBERGANG.md: über 3,8° Neigung anhalten, unter 3,3° weiter, 2 s am Stück angehalten: zurück."""
        r = self.ue
        if self.ue_zurueck:
            return -1
        if self.kipp_grad > r.get("halt_grad", 3.8):
            self.ue_halt = True
        elif self.kipp_grad < r.get("weiter_grad", 3.3):
            self.ue_halt = False
        if self.ue_halt and self.ue_u < 1.0:
            self.ue_halt_takte += 1
            if self.ue_halt_takte * 0.02 >= r.get("zurueck_nach_s", 2.0):
                self.ue_zurueck = True
                return -1
            return 0
        self.ue_halt_takte = 0
        return 1

    def _ue_hinweis(self):
        if not self.ue:
            return ""
        if self.ue_zurueck:
            return "Übergang abgebrochen: Momo stand zu schief und ist in die alte Pose zurück." if self.ue_u <= 0 else "Momo kippt zu stark und geht zurück in die alte Pose."
        if self.ue_u < 1.0:
            return f"Momo senkt sich in die tiefe Pose ({100 * self.ue_s:.0f} %). Gehen geht erst danach."
        return ""

    def _index(self, i):
        return (i * self.laenge) // self.perioden_schritte % self.laenge

    def _skala(self, mix):
        geh = np.full(10, float(self.k["korrektur_grad"]))
        stand = geh.copy()
        stand[KNOECHEL] = float(self.k["knoechel_stand_grad"]) or geh[KNOECHEL]
        return np.radians(stand + mix * (geh - stand))

    def zuruecksetzen(self):
        if not hasattr(self, "heim"):            # Aufruf aus Laeufer.__init__, die Stehpose ist noch nicht gesetzt
            return super().zuruecksetzen()
        import mujoco
        mujoco.mj_resetDataKeyframe(self.m, self.d, self.key)
        self.d.qpos[2] += self.k_qpos[2] - self.m.key_qpos[self.key][2]     # gleicher Ort in der Welt, Höhe der Stehpose
        self.d.qpos[7:len(self.k_qpos)] = self.k_qpos[7:]
        if self.ue:
            self.ue_u, self.ue_halt, self.ue_halt_takte, self.ue_zurueck = 0.0, False, 0, False
            self._ue_mischen()
        self.d.qpos[self.qadr] += self.versatz
        self.motor = self.default_full.copy()
        self.motor[self.pol_ids] += self.versatz
        self.d.qvel[:] = 0
        self.d.ctrl[:] = self.motor
        mujoco.mj_forward(self.m, self.d)
        self.d.qpos[2] -= float(self.d.site_xpos[self.fuss_sites, 2].min()) - self.fuss_null     # Füße auf dem Boden
        mujoco.mj_forward(self.m, self.d)
        self.akt1 = np.zeros(len(self.pol_ids) + len(self.arm_ids))
        self.akt2 = np.zeros_like(self.akt1)
        self.akt3 = np.zeros_like(self.akt1)
        self.i = int(self.k.get("uhr_takt", 0))
        if self.anlauf is not None:                         # versuch_h120: die Uhr beginnt bei 0 und läuft bis zu ihrem Haltetakt, wie nach reset()
            self.i = 0
        self.schritte = 0
        self.phase = np.zeros(2)                            # nach einem Reset steht im Training (0, 0) in der Beobachtung
        self.befehl = np.zeros(7)
        self.kj_mel = self.default_act[5:9].copy()
        self.kj_mel_v, self.kj_mel_t, self.kj_takt = np.zeros(4), 0.0, 0.0
        if self.bremse:
            self.bremse.start(self.motor)
        self.lage_verlauf = []
        self.k_akt = [np.zeros(len(self.pol_ids)) for _ in range(4)]
        self.akt_verlauf = [self.akt1] * (self.verz_ziel + 1)
        n = max(self.verz_ziel + 1, 3)
        self.mix = 0.0
        self.erst = 0
        self.k_ziele = [self.heim.copy() for _ in range(n)]
        self.k_mixe = [0.0] * n
        self.k_grund = [0.0] * n
        self.obs = self._beobachtung()
        self.liegt = 0
        self.kipp_grad = 0.0

    def _beobachtung(self):
        if not hasattr(self, "versatz"):         # Aufruf aus Laeufer.__init__
            return super()._beobachtung()
        sd = self.d.sensordata
        lage = np.hstack([sd[self.gyro], sd[self.accel]])
        self.lage_verlauf = ([lage] + (self.lage_verlauf or [lage] * self.verz_lage))[:self.verz_lage + 1]
        winkel, tempo = self.d.qpos[self.qadr].copy(), self.d.qvel[self.dadr].copy()
        if not self.hals_echt:                              # der Jetson meldet sein Ziel (kopf_j_meldet_ziel)
            winkel[5:9], tempo[5:9] = self.default_act[5:9] + self.befehl[3:7], 0.0
        return self.k_beobachtung(self.lage_verlauf[-1], winkel, tempo, self._kontakt())

    def k_beobachtung(self, lage, winkel, tempo, fuss):
        """Policy-Eingang aus Lage (Kreisel, Beschleunigung), absoluten Gelenkwinkeln und -geschwindigkeiten (rad, rad/s) und
        Fußschaltern, dazu Befehl, letzte Aktionen, letztem Motorziel und Phase aus dem Zustand. Gelenkwinkel zählen gegen die
        Stehpose am Gerät, von den Motorzielen geht der Versatz ab, Hals und Kopf darin sind Grundstellung + Kopfbefehl."""
        p = len(self.pol_ids)
        motor = self.motor[self.pol_ids] - self.versatz
        motor[5:9] = self.default_act[5:9] + self.befehl[3:7]
        return np.hstack([lage, self.befehl, np.asarray(winkel) - self.default_act - self.versatz,
                          np.asarray(tempo) * self.V_SKALA, *(x[:p] for x in self.k_akt[1:4]), motor,
                          fuss, self.phase, np.zeros(30), np.ones(2), np.zeros(7)]).astype(np.float32)

    def k_grundreaktion(self):
        return math.radians(float(np.clip(self.k["grund_knoechel_grad"], *self.k.get("grund_grenzen_grad", [-2.0, 1.0]))))

    def k_korrektur(self, aktion, blende, grund):
        """Korrektur der zehn Beinziele (rad) aus der Netzausgabe (Beine auf 0–4, 9–13) bei Blende b:
        Aktion × Skala (1°, Knöchel im Stand 2°) + Knöchel (1 − b) × Grundreaktion."""
        korrektur = np.asarray(aktion, dtype=float)[BEINE] * self._skala(blende)
        korrektur[KNOECHEL] += (1.0 - blende) * grund
        return korrektur

    def k_takt(self, obs, geht):
        """Ein Takt der K-Ansteuerung ohne Physik: Netz, Uhr, Blende, Ziel, Tempoklemme, Grenzen. Ändert Uhr, Blende, Aktionen
        und self.motor[pol_ids]. → Zwischenstufen je Takt (14 Gelenke, rad), dieselbe Rechnung für Simulation und Wiedergabe."""
        k = self.k
        if self.anlauf is not None:                         # vor dem Weiterstellen der Uhr, wie step() im Training
            if geht and self.mix <= 0.0 and self.i == self.start:
                self.erst = 1
            elif self.erst > 0 and geht and self.erst < self.laenge - 1:
                self.erst += 1
            else:
                self.erst = 0
        if geht or self.i != int(k.get("uhr_takt", 0)):
            self.i = (self.i + 1) % self.perioden_schritte
        w = self.i / self.perioden_schritte * 2 * math.pi
        self.phase = np.array([math.cos(w), math.sin(w)])
        u = max(int(k["ueberblend"]), 1)
        self.mix += float(np.clip(geht - self.mix, -1.0 / u, 1.0 / u))
        roh_ref = self.ref[self._index(self.i)]
        if self.anlauf is not None and self.erst > 0:      # die Anlauftabelle beginnt in der Stehpose, dort braucht es keine Blende
            self.mix, roh_ref = 1.0, self.anlauf[self.erst]
        vorlage = self.heim + self.mix * (roh_ref - self.heim)
        roh_netz = np.asarray(self.sitzung.run(None, {self.eingang: [obs]})[0][0], dtype=float)
        a = roh_netz.copy()
        a[5:9] = 0.0                                        # Kopf-Ausgabe wirkt am Gerät nicht
        self.akt_verlauf = [a, *self.akt_verlauf[:self.verz_ziel]]
        a_servo = self.akt_verlauf[-1]
        v = self.verz_ziel
        self.k_ziele = [vorlage, *self.k_ziele[:-1]]
        self.k_mixe = [self.mix, *self.k_mixe[:-1]]
        grund = self.k_grundreaktion()
        self.k_grund = [grund, *self.k_grund[:-1]]
        korrektur = self.k_korrektur(a_servo, self.k_mixe[v], self.k_grund[v])
        roh = self.default_act + a_servo[:len(self.pol_ids)] * self.AKTION_SKALA
        roh[BEINE] = self.k_ziele[v] + korrektur + self.versatz[BEINE]
        roh[5:9] = self.default_act[5:9] + self.befehl[3:7]
        alt = self.motor[self.pol_ids]
        ziel = np.clip(roh, alt - self.MAX_V * self.CTRL_DT, alt + self.MAX_V * self.CTRL_DT)
        nach_tempo = ziel.copy()
        if self.grenzen is not None:                         # Softwaregrenzen des Geräts (Rückenmark klemmt jedes Ziel)
            ziel = np.clip(ziel, *self.grenzen)
        self.motor[self.pol_ids] = ziel
        self.k_akt = [a, *self.k_akt[:3]]                  # das Netz sieht davon 1–3, wie im Training (neueste zuerst)
        return {"netz_roh": roh_netz, "aktion": a, "uhr": self.i, "erst": self.erst, "blende": self.mix, "vorlage": vorlage,
                "korrektur": korrektur, "ziel_vor_klemme": roh,
                "ziel_vor_grenzen": nach_tempo, "ziel": ziel.copy()}

    def geht_befehl(self, kommando):
        """1.0, wenn der Läufer gehen soll. Mit befehl_voll (versuch_h120) nur, wenn vx über der Schwelle liegt und, auf den Vollausschlag
        bezogen, mindestens so groß ist wie |vy| und |wz|: rückwärts, seitwärts und Drehen heißen stehen."""
        k = self.k
        vx, vy, wz = (float(x) for x in np.asarray(kommando, dtype=float)[:3])
        voll = k.get("befehl_voll")
        if not voll:
            return float(math.sqrt(vx * vx + vy * vy + wz * wz) > k["befehl_schwelle"])
        fx, fy, fw = (float(x) for x in voll)
        return float(vx > k["befehl_schwelle"] and vx / fx >= abs(vy) / fy and vx / fx >= abs(wz) / fw)

    def schritt(self, kommando, gesten_ziel, kopf=None, kopf_direkt=True, arm_nutzer=(True, True)):
        import mujoco
        k = self.k
        self.schritte += 1
        geht = self.geht_befehl(kommando)
        if self.ue:
            self.uebergang_weiter(self._uebergang_regel())
            if self.ue_u < 1.0:
                geht = 0.0                                  # Gehbefehl erst in der tiefen Pose
            self.hinweis_text = self._ue_hinweis() or self.hinweis_fest
        self.befehl[:3] = [k["tempo"] * geht, 0.0, 0.0]
        self.befehl[3:7] = 0.0 if kopf is None else kopf
        self.obs[6:13] = self.befehl
        self.k_takt(self.obs, geht)
        self.motor[self.ges_ids] = np.clip(gesten_ziel, self.motor[self.ges_ids] - self.MAX_V * self.CTRL_DT,
                                           self.motor[self.ges_ids] + self.MAX_V * self.CTRL_DT)
        self.d.ctrl[:] = self.motor
        for _ in range(self.n_sub):
            if self.bremse:
                self.bremse.schritt(self.m, self.d, self.motor)
            else:
                mujoco.mj_step(self.m, self.d)
        self.obs = self._beobachtung()
        oben = self.d.site_xmat[self.imu].reshape(3, 3).T @ np.array([0, 0, -1.0])
        self.kipp_grad = math.degrees(math.acos(float(np.clip(-oben[2], -1.0, 1.0))))
        boden = float(self.d.site_xpos[self.fuss_sites, 2].min()) - self.fuss_null
        gefallen = oben[2] > -0.5 or self.d.qpos[2] - boden < 0.09 or not np.isfinite(self.d.qpos).all()
        self.liegt = self.liegt + 1 if gefallen else 0
        return self.liegt > 20
