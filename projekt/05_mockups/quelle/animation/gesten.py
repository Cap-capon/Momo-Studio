"""Gestenbibliothek Momo: Keyframes je Geste, Grundlage für Bewegungstest und Animation.

  Hals/Kopf nicken  + = nach oben (Kopf in den Nacken)      Kopf gieren + = nach links    Kopf rollen + = nach links
  Antennen          0 = senkrecht, + = nach außen kippen (120 = hängt), − = nach innen
  Arm Gelenk 1      − = nach vorne/oben                      Gelenk 2 + = seitlich nach außen
  Arm Gelenk 3      − = Ellbogen beugen                      Gelenk 5 −90 = Greifer offen, 0 = zu
  Hüfte nicken      links + = Bein nach vorne, rechts − = Bein nach vorne (gespiegelt)
  Knie              + = Unterschenkel nach vorne (beide Seiten)
  Fuß waagerecht    links Knöchel = −(Hüfte + Knie), rechts Knöchel = Hüfte − Knie
Grundhaltung der Beine ist der Stand der Laufpolicy (Hocke, STAND). Alle Stellungen bleiben in den Software-Grenzen
(Prüfbericht, Gelenkgrenzen).
Aufruf: python3 gesten.py  → gesten.json (Gesten mit Keyframes) und zeitleiste.json (alles hintereinander, 30 Bilder/s)
"""
import json
import math
import os

HIER = os.path.dirname(os.path.abspath(__file__))
# Stand: Grundhaltung der Laufpolicy (init_pos aus Open_Duck_Mini experiments/v2, Radiant → Grad). Das Original steht in
# der Hocke, nicht mit gestreckten Beinen (Nullstellung des Modells).
STAND = {'left_hip_yaw': 0.1, 'left_hip_roll': 3.0, 'left_hip_pitch': -36.1, 'left_knee': 78.4, 'left_ankle': -44.9,
         'right_hip_yaw': -0.2, 'right_hip_roll': -3.7, 'right_hip_pitch': 36.4, 'right_knee': 79.0, 'right_ankle': -45.6}
RUHE = dict({'arm_l_2': 8, 'arm_r_2': 8, 'arm_l_3': -45, 'arm_r_3': -45, 'antenne_l': 10, 'antenne_r': 10}, **STAND)   # Ellbogen 45° gebeugt, Arme schleifen sonst fast am Boden
FPS = 30

# Software-Grenzen (Prüfbericht, Gelenkgrenzen). Beine: Laufbereich des Trainings
# neck_pitch +35 → +45 (Hals-Kerben im Joch, Tom); Hals + Kopf bleibt auf ≤ +20 begrenzt (Kopf/Rucksack)
# zurück auf +35: Deckel über dem Joch geschlossen, ab ca. +37° schwenkt der Nick-Servo über die vorderen Deckelschrauben
GRENZEN = {
    'neck_pitch': (-20, 35), 'head_pitch': (-40, 45), 'head_yaw': (-35, 35), 'head_roll': (-30, 30),
    'antenne_l': (-15, 130), 'antenne_r': (-15, 130),
    # Beine: Arbeitsbereich um den Stand (Hüfte nicken ±20°, Knie bis 90° mechanisch, rollen ±8°, gieren ±17°)
    'left_hip_yaw': (-17, 17), 'left_hip_roll': (-5, 12), 'left_hip_pitch': (-56, -16), 'left_knee': (55, 90), 'left_ankle': (-64, 46),
    'right_hip_yaw': (-17, 17), 'right_hip_roll': (-12, 5), 'right_hip_pitch': (16, 56), 'right_knee': (55, 90), 'right_ankle': (-64, 46),
}
for _s in 'lr':
    GRENZEN.update({f'arm_{_s}_1': (-120, 30), f'arm_{_s}_2': (5, 70), f'arm_{_s}_3': (-110, 20), f'arm_{_s}_4': (-90, 90), f'arm_{_s}_5': (-90, 0)})


def regelverstoesse(q):
    """Bedingte Grenzen aus dem Prüfbericht. Liefert Liste der verletzten Regeln."""
    f = []
    for g, (a, b) in GRENZEN.items():
        if g in q and not a - 1e-6 <= q[g] <= b + 1e-6:
            f.append(f'{g}={q[g]:.1f} außerhalb {a} … {b}')
    s = q.get('neck_pitch', 0) + q.get('head_pitch', 0)
    if not -30 <= s <= 20:
        f.append(f'Hals + Kopf nicken = {s:.1f}')
    if s < -20 and abs(q.get('head_roll', 0)) > 15:
        f.append('Summe < −20° mit Rollen > 15°')
    if q.get('neck_pitch', 0) > 35 and abs(q.get('head_roll', 0)) > 15:   # Hals > 35° mit Kopf rollen ±30 → Kopfschale an Deckel/Rucksack
        f.append('Hals > 35° mit Rollen > 15°')
    if q.get('antenne_l', RUHE['antenne_l']) + q.get('antenne_r', RUHE['antenne_r']) < ANT_SUMME_MIN - 1e-6:
        f.append(f"Antennen beide innen (Summe {q.get('antenne_l', 0) + q.get('antenne_r', 0):.1f} < {ANT_SUMME_MIN}): stoßen aneinander")
    for a in ('antenne_l', 'antenne_r'):
        if q.get(a, RUHE[a]) > 90 and abs(q.get('head_roll', 0)) > 0.5:
            f.append(f'{a} > 90° bei gerolltem Kopf')
        if q.get(a, RUHE[a]) > 80 and abs(q.get('head_roll', 0)) > 20:
            f.append(f'{a} > 80° bei Kopf rollen > 20° (Antenne an der Schulter)')
    for s_, a in (('l', 'antenne_l'), ('r', 'antenne_r')):
        if q.get(f'arm_{s_}_1', 0) < -80 and q.get(a, RUHE[a]) > 45:
            f.append(f'Arm {s_} über Schulterhöhe mit {a} > 45°')
    for s_ in 'lr':
        if q.get(f'arm_{s_}_3', 0) < -90 and q.get(f'arm_{s_}_1', 0) < -45:
            f.append(f'Ellbogen {s_} weiter als −90° bei Arm vorn/oben (Hand am Kopf)')
        if q.get(f'arm_{s_}_5', 0) < -45 and not (q.get(f'arm_{s_}_2', RUHE[f'arm_{s_}_2']) >= 25 or q.get(f'arm_{s_}_1', 0) <= -30):
            f.append(f'Greifer {s_} weiter als −45° am Körper')
    return f


def fuss_flach(q):
    """Knöchel so setzen, dass die Füße waagerecht bleiben."""
    q = dict(q)
    if 'left_hip_pitch' in q or 'left_knee' in q:
        q['left_ankle'] = -(q.get('left_hip_pitch', 0) + q.get('left_knee', 0))
    if 'right_hip_pitch' in q or 'right_knee' in q:
        q['right_ankle'] = q.get('right_hip_pitch', 0) - q.get('right_knee', 0)
    return q


def arm(s, a1=0, a2=None, a3=0, a4=0, a5=0):
    return {f'arm_{s}_1': a1, f'arm_{s}_2': RUHE[f'arm_{s}_2'] if a2 is None else a2, f'arm_{s}_3': a3, f'arm_{s}_4': a4, f'arm_{s}_5': a5}


def kopf(n=0, k=0, y=0, r=0):
    return {'neck_pitch': n, 'head_pitch': k, 'head_yaw': y, 'head_roll': r}


ANT_SUMME_MIN = 10     # MESSEN: kleinste Summe beider Antennenwinkel, bei der sich die Antennen noch nicht berühren.
                       # Tom am echten Teil: „er haut seine Antennen immer aneinander“ (beide nach innen,
                       # z. B. −8/−8 beim Zuhören, −15/−15 beim Erschrecken). Eine Antenne darf nach innen, wenn die andere
                       # entsprechend weiter außen steht.


def ant(l=10, r=10):
    # beide zu weit innen: gemeinsam nach außen schieben, bis die Summe passt (Form der Bewegung bleibt)
    d = max(0.0, (ANT_SUMME_MIN - (l + r)) / 2)
    return {'antenne_l': l + d, 'antenne_r': r + d}


def M(*teile):
    out = {}
    for t in teile:
        out.update(t)
    return out


def schwingen(t0, dauer, n, basis, gelenk, amp, periode):
    """Keyframes einer Schwingung um basis[gelenk]."""
    k = []
    schritte = int(dauer / periode * 4)
    for i in range(schritte + 1):
        t = t0 + i * periode / 4
        q = dict(basis)
        q[gelenk] = basis.get(gelenk, 0) + amp * math.sin(i * math.pi / 2)
        k.append((round(t, 3), q))
    return k


G = {}          # Name → dict(gruppe, dauer, keyframes [(t, q)])


def geste(name, gruppe, keys, text=''):
    keys = [(t, fuss_flach(M(RUHE, q))) for t, q in keys]
    G[name] = dict(gruppe=gruppe, text=text, dauer=keys[-1][0], keyframes=keys)


R = {}
# ------------------------------------------------------------------ Kopf, Antennen (Gesten aus 04_Software_Gehirn.md)
geste('Begrüßen', 'Kopf', [(0, R), (0.4, M(kopf(10, 5), ant(-10, -10))), (0.6, M(kopf(10, 5), ant(5, -10))), (0.8, M(kopf(10, 5), ant(-10, 5))),
                           (1.0, M(kopf(10, 5), ant(-10, -10))), (1.4, M(kopf(-8, -10), ant(-10, -10))), (1.8, M(kopf(4, 2), ant(0, 0))), (2.3, R)],
      'Antennen hoch, kurzes Wackeln, Nicken')
geste('Zustimmen', 'Kopf', [(0, R), (0.3, M(kopf(0, -15), ant(0, 0))), (0.6, M(kopf(0, 5), ant(0, 0))), (0.9, M(kopf(0, -15), ant(0, 0))),
                            (1.2, M(kopf(0, 3), ant(0, 0))), (1.6, R)], 'zweimal nicken')
geste('Ablehnen', 'Kopf', [(0, R), (0.3, M(kopf(y=25), ant(10, 60))), (0.6, M(kopf(y=-25), ant(10, 60))), (0.9, M(kopf(y=25), ant(10, 60))),
                           (1.2, M(kopf(y=-25), ant(10, 60))), (1.5, M(kopf(), ant(10, 60))), (1.9, R)], 'Kopfschütteln, eine Antenne runter')
geste('Fragen', 'Kopf', [(0, R), (0.5, M(kopf(0, 5, 0, 20), ant(-10, 45))), (1.6, M(kopf(0, 5, 0, 20), ant(-10, 45))), (2.1, R)],
      'Kopf neigen, eine Antenne hoch, eine schräg')
geste('Nachdenken', 'Kopf', [(0, R), (0.6, M(kopf(15, 5, 20, -8), ant(-10, 35))), (1.8, M(kopf(15, 5, 25, -8), ant(-10, 40))), (2.4, R)],
      'Blick nach oben, eine Antenne hoch')
geste('Freuen', 'Kopf', [(0, R)] + [(0.15 + 0.15 * i, M(kopf(0, -8 if i % 2 else 6), ant(-5 if i % 2 else 30, 30 if i % 2 else -5))) for i in range(8)]
      + [(1.6, R)], 'schnelles Nicken, Antennen wackeln')
geste('Stolz', 'Kopf', [(0, R), (0.5, M(kopf(10, 8), ant(-5, -5))), (1.6, M(kopf(10, 8), ant(-5, -5))), (2.1, R)], 'Kinn hoch, Antennen aufrecht')
geste('Traurig', 'Kopf', [(0, R), (0.9, M(kopf(-10, -15), ant(110, 110))), (2.0, M(kopf(-10, -15), ant(115, 115))), (2.8, R)],
      'Kopf senken, Antennen hängen')
geste('Wütend (gespielt)', 'Kopf', [(0, R), (0.3, M(kopf(-5, -5), ant(-15, -15)))] +
      [(0.42 + 0.12 * i, M(kopf(-5, -5, 12 if i % 2 else -12), ant(-15, -15))) for i in range(5)] + [(1.2, M(kopf(-5, -5), ant(-15, -15))), (1.6, R)],
      'kurzes Schütteln, Antennen nach innen')
geste('Erschrecken', 'Kopf', [(0, R), (0.12, M(kopf(10, 8), ant(-15, -15))), (0.9, M(kopf(10, 8), ant(-15, -15))), (1.5, R)],
      'zurückzucken, Antennen ruckartig hoch')
# Angst: Antennen flach und sie zittern.
# Zittern = ±4° um 84° im 80-ms-Takt, gegenläufig; keine andere Geste zittert.
geste('Angst', 'Kopf', [(0, R), (0.5, M(kopf(-5, -5, 30, 10), ant(84, 84)))]
      + [(round(0.58 + 0.08 * i, 2), M(kopf(-5, -5, 31, 11), ant(88, 80) if i % 2 == 0 else ant(80, 88))) for i in range(16)]
      + [(1.9, M(kopf(-5, -5, 32, 12), ant(84, 84))), (2.5, R)],
      'wegdrehen, Antennen flach und zitternd')
geste('Verlegen', 'Kopf', [(0, R), (0.6, M(kopf(-8, -6, -25, 15), ant(30, 75))), (1.7, M(kopf(-8, -6, -25, 15), ant(30, 75))), (2.3, R)],
      'wegschauen, Kopf neigen, Antennen ungleich')
geste('Verliebt', 'Kopf', [(0, R), (0.5, M(kopf(0, 0, 0, -18), ant(20, 20))), (0.9, M(kopf(0, 0, 0, -18), ant(35, 5))),
                           (1.3, M(kopf(0, 0, 0, -18), ant(5, 35))), (1.7, M(kopf(0, 0, 0, -18), ant(35, 5))), (2.2, R)], 'Kopf neigen, Antennen wiegen')
geste('Zwinkern', 'Kopf', [(0, R), (0.2, M(kopf(0, 0, 0, 10), ant(10, -15))), (0.35, M(kopf(0, 0, 0, 10), ant(10, 10))), (0.7, R)], 'kurz neigen, eine Antenne zuckt')
geste('Gähnen', 'Kopf', [(0, R), (0.8, M(kopf(15, 5), ant(40, 40))), (1.6, M(kopf(15, 5), ant(60, 60))), (2.6, M(kopf(-10, -10), ant(80, 80))), (3.2, R)],
      'Kopf hoch, dann sinken, Antennen sinken langsam')
geste('Einschlafen', 'Kopf', [(0, R), (1.5, M(kopf(-15, -15), ant(110, 110))), (2.5, M(kopf(-18, -12), ant(125, 125))),
                              (3.2, M(kopf(-15, -15), ant(125, 125))), (4.2, R)], 'Kopf ab, Antennen ganz unten')
geste('Umschauen', 'Kopf', [(0, R), (0.8, kopf(5, 0, 35)), (1.6, kopf(5, 0, 35)), (2.6, kopf(5, 0, -35)), (3.4, kopf(5, 0, -35)), (4.0, R)],
      'gieren ±35°')
# Tanzen. Eine Stellung je Schlag, hier mit
# 0,5 s je Schlag (120 je Minute) notiert; antennen.tanzschritt() fährt sie im Takt der Musik an (musik.py findet den Takt).
# Kopf nickt leicht mit, sobald die Kopf-Servos laufen. Antennen bleiben unter 80°, Kopf rollt nicht (Regeln oben).
geste('Tanzen Wippen', 'Kopf', [(0, R), (0.5, M(kopf(4, 4), ant(40, 40))), (1.0, M(kopf(-3, -3), ant(-10, -10))),
                                (1.5, M(kopf(4, 4), ant(40, 40))), (2.0, M(kopf(-3, -3), ant(-10, -10))), (2.5, R)],
      'beide Antennen wippen im Takt')
geste('Tanzen Wechsel', 'Kopf', [(0, R), (0.5, M(kopf(3, 2, 8), ant(50, -10))), (1.0, M(kopf(3, 2, -8), ant(-10, 50))),
                                 (1.5, M(kopf(3, 2, 8), ant(50, -10))), (2.0, M(kopf(3, 2, -8), ant(-10, 50))), (2.5, R)],
      'Antennen abwechselnd links und rechts')
geste('Tanzen Welle', 'Kopf', [(0, R), (0.5, M(kopf(4, 3, 6), ant(65, 15))), (1.0, M(kopf(0, 0, 0), ant(15, 65))),
                               (1.5, M(kopf(-3, -2, -6), ant(-10, 15))), (2.0, M(kopf(0, 0, 0), ant(15, -10))), (2.5, R)],
      'Welle von einer Antenne zur anderen')
geste('Tanzen Feiern', 'Kopf', [(0, R), (0.5, M(kopf(-6, -6), ant(-15, -15))), (1.0, M(kopf(5, 4), ant(70, 70))),
                                (1.5, M(kopf(-6, -6), ant(-15, -15))), (2.0, M(kopf(5, 4), ant(30, 30))), (2.5, R)],
      'Antennen hoch und weit, Kopf geht mit')

# ------------------------------------------------------------------ Arme (10_Arme_Greifer.md: winken, zeigen, Arme hoch, Schulterzucken)
geste('Winken rechts', 'Arme', [(0, R), (0.7, arm('r', -110, 35, -45)), (0.7, arm('r', -110, 35, -45))]
      + [(0.7 + 0.3 * (i + 1), arm('r', -110, 35 + (12 if i % 2 == 0 else -12), -45)) for i in range(6)] + [(3.2, R)],
      'Arm hoch, seitlich winken')
geste('Winken links', 'Arme', [(0, R), (0.7, arm('l', -110, 35, -45))]
      + [(0.7 + 0.3 * (i + 1), arm('l', -110, 35 + (12 if i % 2 == 0 else -12), -45)) for i in range(6)] + [(3.2, R)], 'Arm hoch, seitlich winken')
geste('Zeigen', 'Arme', [(0, R), (0.7, M(arm('r', -75, 12, -10), kopf(0, -5, -10))), (1.8, M(arm('r', -75, 12, -10), kopf(0, -5, -10))), (2.4, R)],
      'rechter Arm nach vorn, Kopf schaut mit')
geste('Arme hoch', 'Arme', [(0, R), (0.9, M(arm('l', -120, 25, -15), arm('r', -120, 25, -15), kopf(10, 5), ant(-10, -10))),
                            (1.8, M(arm('l', -120, 30, -15), arm('r', -120, 30, -15), kopf(10, 5), ant(-10, -10))), (2.6, R)], 'Jubel')
geste('Schulterzucken', 'Arme', [(0, R), (0.5, M(arm('l', -20, 25, -80, 0, -40), arm('r', -20, 25, -80, 0, -40), kopf(0, 0, 0, 12), ant(45, 45))),
                                 (1.4, M(arm('l', -20, 30, -80, 0, -40), arm('r', -20, 30, -80, 0, -40), kopf(0, 0, 0, 12), ant(45, 45))), (2.0, R)],
      'Unterarme vor, Hände offen, Kopf schief')
geste('Hände öffnen', 'Arme', [(0, R), (0.6, M(arm('l', -45, 15, -60, 0, 0), arm('r', -45, 15, -60, 0, 0))),
                               (1.2, M(arm('l', -45, 15, -60, 0, -90), arm('r', -45, 15, -60, 0, -90))), (1.8, M(arm('l', -45, 15, -60, 0, 0), arm('r', -45, 15, -60, 0, 0))),
                               (2.4, R)], 'Greifer auf und zu')
geste('Annehmen und zurückgeben', 'Arme', [(0, R), (0.8, M(arm('r', -70, 12, -35, 0, -80), kopf(0, -10, -8))), (1.4, M(arm('r', -70, 12, -35, 0, -80), kopf(0, -10, -8))),
                                           (1.8, M(arm('r', -70, 12, -35, 0, -15), kopf(0, -10, -8))), (2.6, M(arm('r', -40, 12, -90, 0, -15), kopf(0, -5, -15))),
                                           (3.4, M(arm('r', -70, 12, -35, 0, -15), kopf(0, -10, -8))), (3.8, M(arm('r', -70, 12, -35, 0, -80), kopf(0, -10, -8))),
                                           (4.5, R)], 'Hand auf, greifen, heranholen, zurückgeben')
geste('Handgelenk drehen', 'Arme', [(0, R), (0.6, arm('l', -60, 12, -50)), (1.2, arm('l', -60, 12, -50, 90)), (2.0, arm('l', -60, 12, -50, -90)),
                                    (2.6, arm('l', -60, 12, -50)), (3.1, R)], '±90°')

# Hand geben und Hallo.
# Hand geben: rechter Arm nach vorn, Greifer halb offen (Hand zum Einschlagen), 2 s warten (Zeit zum Zugreifen), zweimal sanft auf und ab,
# zurück. Kopf schaut auf die Hand. Später: erst schütteln, wenn die Hand gefasst ist (Last am Servo), MESSEN am echten Arm.
geste('Hand geben', 'Arme', [(0, R), (1.0, M(arm('r', -55, 12, -25, 0, -35), kopf(0, -8, -5))), (3.0, M(arm('r', -55, 12, -25, 0, -35), kopf(0, -8, -5)))]
      + [(3.0 + 0.35 * (i + 1), M(arm('r', -55 + (7 if i % 2 == 0 else -7), 12, -25, 0, -35), kopf(0, -8, -5))) for i in range(4)]
      + [(4.8, M(arm('r', -55, 12, -25, 0, -35), kopf(0, -8, -5))), (5.4, M(arm('r', -55, 12, -25, 0, -35), kopf(0, -8, -5))), (6.4, R)],
      'rechte Hand nach vorn reichen, sanft schütteln, zurück')
# Hallo: Winken rechts, dazu Kopf leicht hoch und zur Seite geneigt, Antennen hoch (wie Begrüßen). Das Display zeigt dazu Freude (gesten_echt.py).
geste('Hallo', 'Arme', [(0, R), (0.7, M(arm('r', -110, 35, -45), kopf(0, 6, 0, 8), ant(5, 5)))]
      + [(0.7 + 0.3 * (i + 1), M(arm('r', -110, 35 + (12 if i % 2 == 0 else -12), -45), kopf(0, 6, 0, 8), ant(-2 if i % 2 else 15, 15 if i % 2 else -2)))
         for i in range(6)] + [(3.2, R)], 'rechte Hand winkt, Kopf schief, Antennen hoch')

# Tanzen mit Armen.
# Notiert mit 0,5 s je Schlag (120 je Minute), 8 Schläge; am Gerät streckt tanz_figur() (gestik_anschluss.py) die Zeit auf den
# gefundenen Takt. Je Schlag ändert sich ein Arm-Gelenk höchstens um 20° (weicher Übergang: 60 °/s, 480 °/s² bei 120 je Minute,
# Grenze am Gerät 120 °/s, 480 °/s²), der Kopf nur über Kopf nicken/gieren und höchstens 5° je Schlag (Grenze 30 °/s, 120 °/s²).
# Hals bleibt 0, Arme bleiben unter Schulterhöhe (Gelenk 1 ≥ −45°), Greifer zu, Antennen in Ruhe (die tanzen über antennen.tanzschritt).
# Nur im Stand (gesten_echt: Arm-Gesten nie beim Gehen).
def _takt(posen):
    return [(0, R)] + [(0.5 * (i + 1), q) for i, q in enumerate(posen)] + [(0.5 * (len(posen) + 1), R)]


_SCHW = [M(arm('l', -15, 8, -50), arm('r', 5, 8, -40), kopf(0, 3)), M(arm('l', 5, 8, -40), arm('r', -15, 8, -50), kopf(0, -2))]
geste('Tanzen Arme Schwingen', 'Tanzen', _takt(_SCHW * 3 + [M(arm('l', -10, 8, -45), arm('r', -10, 8, -45), kopf(0, 2))]),
      'Arme schwingen im Takt gegeneinander vor und zurück, Kopf nickt mit')
_PUMP = [M(arm('l', -10, 10, -65), arm('r', -10, 10, -65), kopf(0, -2)), M(arm('l', -10, 10, -45), arm('r', -10, 10, -45), kopf(0, 3))]
geste('Tanzen Arme Pumpen', 'Tanzen', _takt(_PUMP * 3 + [M(arm('l', -5, 9, -55), arm('r', -5, 9, -55), kopf(0, 1))]),
      'Unterarme pumpen im Takt, Kopf nickt')
_SEITE = [M(arm('l', -5, 25, -45), arm('r', 0, 8, -45), kopf(0, 2, 2.5)), M(arm('l', 0, 8, -45), arm('r', -5, 25, -45), kopf(0, 2, -2.5))]
geste('Tanzen Arme Seite', 'Tanzen', _takt(_SEITE * 3 + [M(arm('l', -5, 15, -45), arm('r', -5, 15, -45), kopf(0, 1))]),
      'abwechselnd einen Arm zur Seite, Kopf schaut mit')
_JUBEL = [M(arm('l', -20, 15, -40), arm('r', -20, 15, -40), kopf(0, 3)), M(arm('l', -40, 20, -35), arm('r', -40, 20, -35), kopf(0, 5)),
          M(arm('l', -20, 15, -40), arm('r', -20, 15, -40), kopf(0, 2)), M(arm('l', -5, 10, -45), arm('r', -5, 10, -45), kopf(0, -1))]
geste('Tanzen Arme Jubel', 'Tanzen', _takt(_JUBEL * 2), 'beide Arme gehen über zwei Schläge nach vorn hoch und wieder runter')

# ------------------------------------------------------------------ Körper (Beine im Laufbereich, Körper fest)
def laufen(t0, schritte, T=0.9, hub=12, schwung=12, roll=4):
    k = []
    n = int(schritte * T * FPS / 3)
    for i in range(n + 1):
        t = i * 3 / FPS
        ph = 2 * math.pi * t / T
        hl = schwung * math.sin(ph)                 # links vor/zurück
        kl = hub * max(0.0, math.sin(ph + math.pi / 2)) ** 1.5
        kr = hub * max(0.0, math.sin(ph - math.pi / 2)) ** 1.5
        q = {'left_hip_pitch': STAND['left_hip_pitch'] + hl, 'left_knee': STAND['left_knee'] - 4 + kl,
             'right_hip_pitch': STAND['right_hip_pitch'] + hl, 'right_knee': STAND['right_knee'] - 4 + kr,   # rechts gespiegelt: + = zurück
             'left_hip_roll': STAND['left_hip_roll'] + roll * math.sin(ph), 'right_hip_roll': STAND['right_hip_roll'] + roll * math.sin(ph),
             'arm_l_1': -10 * math.sin(ph), 'arm_r_1': 10 * math.sin(ph), 'head_roll': 3 * math.sin(ph)}
        k.append((round(t0 + t, 3), q))
    return k


geste('Laufen', 'Körper', [(0, R)] + laufen(0.4, 5) + [(0.4 + 5 * 0.9 + 0.5, R)], '5 Schritte, Arme pendeln (Körper im Bild fest)')
def B(**d):
    """Beine relativ zum Stand: B(lp=…, lk=…, rp=…, rk=…, lr=…, rr=…, ly=…, ry=…)."""
    k = {'lp': 'left_hip_pitch', 'lk': 'left_knee', 'rp': 'right_hip_pitch', 'rk': 'right_knee', 'lr': 'left_hip_roll', 'rr': 'right_hip_roll',
         'ly': 'left_hip_yaw', 'ry': 'right_hip_yaw'}
    return {k[a]: STAND[k[a]] + v for a, v in d.items()}


geste('Drehen', 'Körper', [(0, R), (0.6, M(B(ly=15, ry=15), {'head_yaw': 20})), (1.4, M(B(ly=-15, ry=-15), {'head_yaw': -20})),
                           (2.0, R)], 'Hüfte gieren ±15°')
geste('Wippen', 'Körper', [(0, R)] + [(0.4 + 0.4 * i, M(B(lp=-8, lk=10, rp=8, rk=10) if i % 2 == 0 else B(lp=6, lk=-12, rp=-6, rk=-12),
                                                         ant(30, 30) if i % 2 == 0 else ant(-5, -5))) for i in range(6)]
      + [(3.0, R)], 'in die Knie, Antennen im Takt')
geste('Verbeugen', 'Körper', [(0, R), (0.8, M(B(lp=-12, lk=10, rp=12, rk=10), kopf(-5, -20),
                                             arm('l', -15, 8, -30), arm('r', -15, 8, -30))),
                              (1.8, M(B(lp=-12, lk=10, rp=12, rk=10), kopf(-5, -20),
                                      arm('l', -15, 8, -30), arm('r', -15, 8, -30))), (2.6, R)], 'in die Knie, Kopf runter')

# ------------------------------------------------------------------ Bereiche (jedes Gelenk bis an seine Software-Grenze)
def bereich(name, gelenke, dauer=1.0):
    k = [(0, R)]
    t = 0
    for g in gelenke:
        a, b = GRENZEN[g]
        r0 = RUHE.get(g, 0)
        for w in (a, b):
            t += dauer
            k.append((round(t, 3), {g: w}))
        t += dauer * 0.6
        k.append((round(t, 3), {g: r0}))
    geste(name, 'Bereiche', k)


geste('Bereich Kopf', 'Bereiche', [(0, R), (0.9, kopf(35, -15)), (1.8, kopf(-20, 0)), (2.7, kopf(10, -40)), (3.6, kopf(-20, 40)), (4.4, R),
                                   (5.2, kopf(y=35)), (6.2, kopf(y=-35)), (7.0, R), (7.8, kopf(r=30)), (8.8, kopf(r=-30)), (9.6, R)],
      'Hals −20 … +35°, Kopf −40 … +45° (Summe −30 … +20°), gieren ±35°, rollen ±30°')
geste('Bereich Antennen', 'Bereiche', [(0, R), (0.8, ant(-15, -15)), (1.8, ant(90, 90)), (2.8, ant(130, 130)), (3.8, ant(-15, 130)), (4.8, ant(130, -15)), (5.6, R)])
bereich('Bereich Arm rechts', ['arm_r_1', 'arm_r_2', 'arm_r_3', 'arm_r_4'])
geste('Bereich Greifer', 'Bereiche', [(0, R), (0.6, M(arm('l', -45, 12, -50), arm('r', -45, 12, -50))),
                                      (1.2, M(arm('l', -45, 12, -50, 0, -90), arm('r', -45, 12, -50, 0, -90))), (1.8, M(arm('l', -45, 12, -50), arm('r', -45, 12, -50))), (2.4, R)])
geste('Bereich Beine', 'Bereiche', [(0, R), (0.8, B(lp=19, rp=-19)), (1.6, B(lp=-19, rp=19)), (2.4, B(lr=8, rr=8)), (3.2, B(lr=-8, rr=-8)),
                                    (4.0, B(ly=16.5, ry=-16.5)), (4.8, B(ly=-16.5, ry=16.5)), (5.6, B(lp=10, lk=-23, rp=-10, rk=-23)), (6.4, R)],
      'um den Stand: nicken ±19°, rollen ±8°, gieren ±17°, strecken')


def glatt(x):
    return x * x * (3 - 2 * x)


def stellung(geste_, t):
    """Stellung zur Zeit t (s) mit weichem Übergang zwischen den Keyframes."""
    k = geste_['keyframes']
    if t <= k[0][0]:
        return dict(k[0][1])
    for (t0, q0), (t1, q1) in zip(k, k[1:]):
        if t0 <= t <= t1:
            u = 0 if t1 == t0 else glatt((t - t0) / (t1 - t0))
            alle = set(q0) | set(q1)
            return {g: q0.get(g, 0) + (q1.get(g, 0) - q0.get(g, 0)) * u for g in alle}
    return dict(k[-1][1])


REIHENFOLGE = ['Begrüßen', 'Winken rechts', 'Umschauen', 'Zustimmen', 'Ablehnen', 'Fragen', 'Nachdenken', 'Freuen', 'Arme hoch', 'Stolz',
               'Zeigen', 'Annehmen und zurückgeben', 'Hände öffnen', 'Handgelenk drehen', 'Schulterzucken', 'Verlegen', 'Verliebt', 'Zwinkern',
               'Wütend (gespielt)', 'Erschrecken', 'Angst', 'Traurig', 'Laufen', 'Drehen', 'Wippen', 'Verbeugen', 'Winken links',
               'Bereich Kopf', 'Bereich Antennen', 'Bereich Arm rechts', 'Bereich Greifer', 'Bereich Beine', 'Gähnen', 'Einschlafen',
               'Tanzen Wippen', 'Tanzen Wechsel', 'Tanzen Welle', 'Tanzen Feiern', 'Hand geben', 'Hallo',
               'Tanzen Arme Schwingen', 'Tanzen Arme Pumpen', 'Tanzen Arme Seite', 'Tanzen Arme Jubel']   # Tanzen fehlte, Assert brach ab


def zeitleiste(pause=0.35):
    """Alle Gesten hintereinander: Liste (t, Name, Stellung) mit FPS Bildern pro Sekunde."""
    out, t0 = [], 0.0
    for name in REIHENFOLGE:
        g = G[name]
        n = int(round((g['dauer'] + pause) * FPS))
        for i in range(n):
            t = i / FPS
            out.append((round(t0 + t, 3), name, stellung(g, min(t, g['dauer']))))
        t0 += n / FPS
    return out


if __name__ == '__main__':
    assert set(REIHENFOLGE) == set(G), set(G) ^ set(REIHENFOLGE)
    fehler = 0
    for name, g in G.items():
        for i in range(int(g['dauer'] * FPS) + 1):
            f = regelverstoesse(stellung(g, i / FPS))
            if f:
                fehler += 1
                print(name, round(i / FPS, 2), f)
                break
    json.dump(G, open(os.path.join(HIER, 'gesten.json'), 'w'), ensure_ascii=False, indent=1)
    z = zeitleiste()
    json.dump(dict(fps=FPS, bilder=z), open(os.path.join(HIER, 'zeitleiste.json'), 'w'), ensure_ascii=False)
    print(len(G), 'Gesten', len(z), 'Bilder', round(len(z) / FPS, 1), 's', 'Regelverstöße:', fehler)
