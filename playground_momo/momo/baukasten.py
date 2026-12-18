# Copyright 2026 Koreva eG. Apache 2.0.
"""Baukasten: eigene Trainingsstufen aus festen Bausteinen (Nutzer und Schulkinder stellen im Studio
eigene Stufen zusammen; Sicherheitsgrenzen bleiben gesperrt). Ablage daten/eigene_stufen.yaml, nicht im Lernplan.

Die Datei trägt `art: eigene_stufen`. lernplan.lesen() erkennt sie und baut daraus über ausbauen() einen vollständigen
Lernplan: erlaubte Werte des Nutzers werden geprüft, alles andere (Belohnungen, Gelenk- und Momentgrenzen, Sanft-Grenzen,
Kopf und Arme, Sturzregeln, Masse) kommt immer aus der Vorlagestufe des Lernplans. Unbekannte Schlüssel und Werte außerhalb
der Bereiche lehnt der Trainer mit BaukastenFehler ab, bevor etwas trainiert wird.

"""
import json
import os

VORLAGE_NR = 6.6                 # Umgebung und Prüfung (fest) aus dieser Stufe des Lernplans
NR_AB = 100                      # eigene Stufen ab Nummer 100, damit sie keine Lernplan-Stufe überschreiben
SCHRITTE = (5_000_000, 100_000_000)

# Gelände je Viertel: art → {Schlüssel: (min, max)}; Herkunft der Grenze in Klammern
VIERTEL_ARTEN = {
    "eben": {},
    "uneben": {"hoehe": (0.0, 0.010)},                           # Stufe 4 bestanden (1 cm)
    "huegel": {"grad": (1.0, 6.0)},                              # 6.2 (8° Rampe) noch nicht bestanden
    "rampen": {"grad": (1.0, 8.0)},                              # Stufe 6 bestanden (lange Hänge im Höhenfeld)
    "stufen": {"hoehe": (0.005, 0.020), "breite": (0.3, 0.6)},   # Stufe 5 bestanden (2 cm)
    "schwellen": {"hoehe": (0.005, 0.015)},                      # Stufe 5 bestanden
    "treppe": {"hoehe": (0.01, 0.04), "breite": (0.3, 0.4), "stufen": (2, 3)},   # Stufe 15 bestanden
}
VIERTEL = ("nordost", "nordwest", "suedwest", "suedost")
# Gegenstände aus Studio/Training (gelaende.WOHNUNG, gelaende.DRAUSSEN); höchstens so viele je Stufe
DINGE_MAX = 16
SCHUBSER = {"aus": [0.0, 0.0], "leicht": [0.1, 0.5], "normal": [0.1, 1.0]}   # m/s, wie push_config.magnitude_range
TEMPO = {"vor": (0.05, 0.30), "zurueck": (0.05, 0.25), "seit": (0.05, 0.20), "drehen": (0.2, 1.0)}   # Fahrkurve des Studios
LANGSAM = (0.0, 0.5)
STILLSTAND = (0.15, 0.4)                                         # mindestens 15 % Nullbefehl (Policy 12.6 lief sonst von allein)
REIBUNG = (0.1, 1.5)                                             # Stufe 11 bis 0,08 bestanden, Studio ab 0,1
WEICH = (0.02, 0.05)                                             # 6.5 (bis 0,08) nicht bestanden
PRUEF = {"stuerze": (0, 4), "weg_m": (0.2, 1.0)}

ERLAUBT = {"name", "nr", "start", "schritte", "beschreibung", "gelaende", "tempo", "langsam_anteil", "stillstand_anteil",
           "schubser", "reibung", "weich", "pruefung"}
GELAENDE_ERLAUBT = {"viertel", "dinge", "ball"}


class BaukastenFehler(ValueError):
    pass


def _zahl(fehler, wo, wert, bereich):
    try:
        x = float(wert)
    except (TypeError, ValueError):
        fehler.append(f"{wo}: {wert!r} ist keine Zahl")
        return None
    if not bereich[0] <= x <= bereich[1]:
        fehler.append(f"{wo}: {x:g} liegt außerhalb {bereich[0]:g} … {bereich[1]:g}")
        return None
    return x


def _bereich(fehler, wo, wert, grenzen):
    if not (isinstance(wert, (list, tuple)) and len(wert) == 2):
        fehler.append(f"{wo}: [min, max] erwartet")
        return None
    a, b = (_zahl(fehler, wo, v, grenzen) for v in wert)
    if a is not None and b is not None and a > b:
        fehler.append(f"{wo}: min größer als max")
        return None
    return [a, b] if a is not None and b is not None else None


def _dinge_arten():
    from . import gelaende
    return set(gelaende.WOHNUNG) | set(gelaende.DRAUSSEN)


def start_fertig(start, ausgabe=None):
    """Startstand (Ordner relativ zu ausgabe/) ist nur erlaubt, wenn seine neueste Policy Prüfung und Studio-Abnahme
    bestanden hat (<onnx>.abnahme.json mit fertig: true, schreibt abnahme.sh). → (ok, Text)"""
    ausgabe = ausgabe or os.environ.get("MOMO_AUSGABE") or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "ausgabe")
    ordner = os.path.normpath(os.path.join(ausgabe, start))
    if not ordner.startswith(os.path.normpath(ausgabe) + os.sep):
        return False, "Startstand muss unter ausgabe/ liegen"
    if not os.path.isdir(ordner):
        return False, f"Startstand {start} gibt es nicht"
    onnx = sorted((f for f in os.listdir(ordner) if f.endswith(".onnx")), key=lambda f: os.path.getmtime(os.path.join(ordner, f)))
    if not onnx:
        return False, f"in {start} liegt keine Policy"
    try:
        j = json.load(open(os.path.join(ordner, onnx[-1] + ".abnahme.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return False, f"{start}: keine Studio-Abnahme zur neuesten Policy"
    return (True, onnx[-1]) if j.get("fertig") else (False, f"{start}: neueste Policy nicht fertig (Prüfung oder Studio-Abnahme nicht bestanden)")


def pruefen_stufe(e, vorlage, nummern, start_pruefen=True):
    """Eine eigene Stufe prüfen und zu einer vollständigen Lernplan-Stufe ausbauen. → (stufe, fehler)"""
    fehler = []
    wo = f"Stufe {e.get('name') or e.get('nr') or '?'}"
    if not isinstance(e, dict):
        return None, [f"{wo}: Eintrag ist kein Block"]
    for k in e:
        if k not in ERLAUBT:
            fehler.append(f"{wo}: Schlüssel „{k}“ ist im Baukasten nicht erlaubt")
    if not str(e.get("name") or "").strip():
        fehler.append(f"{wo}: name fehlt")
    nr = e.get("nr")
    if not isinstance(nr, (int, float)) or nr < NR_AB:
        fehler.append(f"{wo}: nr muss eine Zahl ab {NR_AB} sein")
    elif nr in nummern:
        fehler.append(f"{wo}: nr {nr} doppelt")
    start = str(e.get("start") or "")
    if not start:
        fehler.append(f"{wo}: start fehlt (Ordner einer fertigen Policy, z. B. kette/stufe14)")
    elif start_pruefen:
        ok, text = start_fertig(start)
        if not ok:
            fehler.append(f"{wo}: {text}")
    schritte = _zahl(fehler, f"{wo} schritte", e.get("schritte", 50_000_000), SCHRITTE)

    g = e.get("gelaende") or {}
    for k in g:
        if k not in GELAENDE_ERLAUBT:
            fehler.append(f"{wo} gelaende: Schlüssel „{k}“ ist nicht erlaubt")
    gel = {"raster": 100, "quader": True, "quader_bis": 3.0, "stossquader": True}
    viertel = g.get("viertel") or {}
    for v in viertel:
        if v not in VIERTEL:
            fehler.append(f"{wo} gelaende.viertel: „{v}“ gibt es nicht (nordost, nordwest, suedwest, suedost)")
    for v in VIERTEL:
        p = dict(viertel.get(v) or {"art": "eben"})
        art = p.pop("art", "eben")
        if art not in VIERTEL_ARTEN:
            fehler.append(f"{wo} {v}: Gelände „{art}“ gibt es nicht ({', '.join(VIERTEL_ARTEN)})")
            continue
        aus = {"art": art}
        for k, wert in p.items():
            if k not in VIERTEL_ARTEN[art]:
                fehler.append(f"{wo} {v}: „{k}“ passt nicht zu {art}")
                continue
            x = _zahl(fehler, f"{wo} {v}.{k}", wert, VIERTEL_ARTEN[art][k])
            if x is not None:
                aus[k] = int(x) if k == "stufen" else x
        gel[v] = aus
    dinge = g.get("dinge") or []
    if not isinstance(dinge, list) or len(dinge) > DINGE_MAX:
        fehler.append(f"{wo} gelaende.dinge: Liste mit höchstens {DINGE_MAX} Gegenständen erwartet")
        dinge = []
    bekannt = _dinge_arten()
    from . import gelaende as G
    wohnung = [d for d in dinge if d in G.WOHNUNG]
    draussen = [d for d in dinge if d in G.DRAUSSEN]
    for d in dinge:
        if d not in bekannt:
            fehler.append(f"{wo} gelaende.dinge: „{d}“ gibt es nicht")
    if wohnung:
        gel["wohnung"] = {"arten": wohnung, "saat": int(nr or 0)}
    if draussen:
        if gel.get("suedost", {}).get("art") != "eben":
            fehler.append(f"{wo}: Draußen-Gegenstände brauchen suedost: eben")
        gel["draussen"] = {"arten": draussen, "saat": int(nr or 0)}
    if g.get("ball"):
        gel.update(ball=True, ball_durchmesser=0.10)

    u = dict(vorlage.get("umgebung") or {})
    t = e.get("tempo") or {}
    for k in t:
        if k not in TEMPO:
            fehler.append(f"{wo} tempo: „{k}“ gibt es nicht ({', '.join(TEMPO)})")
    vor = _zahl(fehler, f"{wo} tempo.vor", t.get("vor", 0.30), TEMPO["vor"])
    zur = _zahl(fehler, f"{wo} tempo.zurueck", t.get("zurueck", 0.25), TEMPO["zurueck"])
    seit = _zahl(fehler, f"{wo} tempo.seit", t.get("seit", 0.20), TEMPO["seit"])
    dreh = _zahl(fehler, f"{wo} tempo.drehen", t.get("drehen", 1.0), TEMPO["drehen"])
    if None not in (vor, zur, seit, dreh):
        u.update(lin_vel_x=[-zur, vor], lin_vel_y=[-seit, seit], ang_vel_yaw=[-dreh, dreh])
    langsam = _zahl(fehler, f"{wo} langsam_anteil", e.get("langsam_anteil", 0.3), LANGSAM)
    still = _zahl(fehler, f"{wo} stillstand_anteil", e.get("stillstand_anteil", 0.15), STILLSTAND)
    if langsam is not None:
        u["langsam_p"] = langsam
    if still is not None:
        u["null_p"] = still
    sb = e.get("schubser", "normal")
    if sb not in SCHUBSER:
        fehler.append(f"{wo} schubser: „{sb}“ (erlaubt: {', '.join(SCHUBSER)})")
    else:
        u["push_config.enable"] = sb != "aus"
        u["push_config.magnitude_range"] = SCHUBSER[sb]
    if gel.get("ball"):
        u.update(ball_modus_p=0.3, ball_tracking_aus=True, ball_reichweite=1.0, ball_anlauf=1.0)
        u.setdefault("reward_config.scales.ball", 6.0)

    z = dict(vorlage.get("zufall") or {})                       # masse, oberschenkel_kg bleiben aus der Vorlage
    r = _bereich(fehler, f"{wo} reibung", e.get("reibung", [0.4, 1.2]), REIBUNG)
    w = _bereich(fehler, f"{wo} weich", e.get("weich", [0.02, 0.04]), WEICH)
    if r:
        z["reibung"] = r
    if w:
        z["weich"] = w

    pr = dict(vorlage.get("pruefung") or {})
    pr.pop("anstossen", None)
    pr["stillstand"] = {"zeit_s": 10, "drift_max": 0.05}
    pu = e.get("pruefung") or {}
    for k in pu:
        if k not in PRUEF:
            fehler.append(f"{wo} pruefung: „{k}“ ist nicht erlaubt ({', '.join(PRUEF)})")
    for k, b in PRUEF.items():
        if k in pu:
            x = _zahl(fehler, f"{wo} pruefung.{k}", pu[k], b)
            if x is not None:
                pr[k] = int(x) if k == "stuerze" else x
    pr["richtungen"] = [45, 135, 225, 315]

    stufe = dict(nr=nr, name=str(e.get("name", "")).strip()[:80], kann=str(e.get("beschreibung", "")).strip()[:300],
                 basis=start, schritte=int(schritte or 0), gelaende=gel, umgebung=u, zufall=z, pruefung=pr,
                 studio_abnahme=["gehen"] + (["ball"] if gel.get("ball") else []) + (["wohnung"] if wohnung else []) + (["draussen"] if draussen else []),
                 eigene=True)
    return stufe, fehler


def ausbauen(eigen, lernplan_plan, start_pruefen=True):
    """Aus daten/eigene_stufen.yaml (art: eigene_stufen) einen Lernplan bauen: kopf:/arme: und feste Werte aus dem Lernplan.
    Wirft BaukastenFehler mit allen Fehlern auf einmal."""
    if not isinstance(eigen, dict) or eigen.get("art") != "eigene_stufen":
        raise BaukastenFehler("Datei ist keine Baukasten-Datei (art: eigene_stufen fehlt)")
    fehler = [f"Schlüssel „{k}“ oben in der Datei ist nicht erlaubt" for k in eigen if k not in ("art", "stufen")]
    vorlage = next((s for s in lernplan_plan["stufen"] if s.get("nr") == VORLAGE_NR), None)
    if vorlage is None:
        raise BaukastenFehler(f"Vorlagestufe {VORLAGE_NR} fehlt im Lernplan")
    stufen, nummern = [], set()
    for e in eigen.get("stufen") or []:
        st, f = pruefen_stufe(e, vorlage, nummern, start_pruefen)
        fehler += f
        if st and isinstance(st.get("nr"), (int, float)):
            nummern.add(st["nr"])
            stufen.append(st)
    if fehler:
        raise BaukastenFehler("Baukasten abgelehnt:\n  " + "\n  ".join(fehler))
    plan = {k: v for k, v in lernplan_plan.items() if k != "stufen"}     # kopf:, arme: usw. wie im Lernplan
    plan["stufen"] = stufen
    return plan
