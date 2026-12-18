#!/usr/bin/env python3
"""controller.py – Xbox-Controller über Bluetooth an Momo: koppeln, Tasten und Knüppel lesen, Belegung.

gesteuert wird
nur mit dem Xbox-Controller; Belegung wie im Original.

Koppeln (Seite „Controller“ der Live-Ansicht): suchen, koppeln, verbinden, trennen, vergessen. Dahinter steht
`bluetoothctl` (BlueZ). Der Benutzer momo braucht dafür die Gruppe „bluetooth“, zum Lesen der Tasten die Gruppe „input“
(beides setzt dienst_einrichten.sh).

senden wechselnde Adressen ohne Namen) werden gezählt, aber nicht gezeigt. Vorher standen die ersten 14 gefundenen Geräte
in der Liste, in der Reihenfolge des Funds; ein Controller dahinter fiel weg.

Tasten: Ein verbundener Controller erscheint unter Linux als /dev/input/js0. Ein Faden liest dessen Ereignisse (8 Byte:
Zeit, Wert, Art, Nummer). Jede Taste ist belegbar („alle Tasten belegen bzw. belegbar sein, wie im
Original“): ein Satz, der genauso behandelt wird wie ein getippter Satz in der Live-Ansicht, eine Musik-Taste, eine
Antennen-Geste, „Pause und weiter“ oder nichts. Steuerkreuz (vier Richtungen), Knüppel-Klick, Ansicht, Menü und die
Schultertasten zählen einzeln. Vorbelegt ist nach dem Original, soweit Momo das heute kann (TEILE); was abweicht, steht in den
Einstellungen (einstellungen.json, „belegung“). Die Schultertasten unten (LT, RT) bewegen als Vorgabe die Antennen wie im
Original. Laufen und Kopf kommen über das Rückenmark; die Knüppel-Stellungen stehen dafür schon in STAND["achsen"].

Belegung im Original: Open_Duck_Mini_Runtime (github.com/apirrone/Open_Duck_Mini_Runtime, Zweig v2, Stand 376de65 vom

„Failed to pair: org.bluez.Error.AuthenticationFailed“, danach „verbunden“, aber nicht gekoppelt). Vorher lief jeder Schritt als
eigener Aufruf von bluetoothctl; der Agent, der die Kopplung bestätigt, lebte dabei nur so lange wie der einzelne Aufruf. Jetzt läuft
das Koppeln in einer einzigen bluetoothctl-Sitzung mit eigenem Agenten (NoInputNoOutput: koppelt ohne Rückfrage, so wie es ein
Controller ohne Tastatur braucht): halbe Kopplung von vorher entfernen, suchen, koppeln, vertrauen, verbinden; scheitert der erste
Versuch, wird das Gerät entfernt und einmal neu versucht. Der Fortschritt wird an `bluetoothctl info` abgelesen, nicht an der
Ausgabe der Sitzung. Der Wortlaut eines Fehlschlags steht im Protokoll und unter „Diagnose“. „Entfernen“ gibt es für jedes Gerät
der Liste, auch für ein nur halb gekoppeltes. Ob das die Meldung am Gerät behebt, ist nicht geprüft (# MESSEN).

„Controller verbunden: Xbox Wireless Controller“, und LB, RB, A und X lösten die richtige Belegung aus. ERTM war dabei
eingeschaltet: die Vermutung von 15:20, ERTM sei schuld, ist damit widerlegt, das Einrichtungs-Skript fasst ERTM nicht an.
Der Controller ist ein Xbox One S ohne Teilen-Taste. Die Liste nennt „verbunden“ erst, wenn auch Tasten ankommen können.

MESSEN am Gerät: Erscheint der Controller als js0 (Kernel-Module joydev/hid, /dev/uhid)? Stimmen die Tastennummern
(XBOX_TASTEN) am Jetson? Bis dahin ist nur das Lesen der Ereignisse und der Ablauf mit bluetoothctl im Test belegt.
"""
import glob, json, os, re, struct, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor

MAC = re.compile(r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}")
JS_MUSTER = os.environ.get("MOMO_JS", "/dev/input/js*")
BT = os.environ.get("MOMO_BLUETOOTHCTL", "bluetoothctl")
PAUSE = 1.2                     # s zwischen zwei ausgelösten Sätzen (ein Druck = ein Satz)
SUCH_S = 12                     # s: so lange sucht „Controller suchen“
FINDEN_S, KOPPELN_S, VERBINDEN_S = 25, 25, 12
                                                   # Entfernen war der Controller in 15 s nicht wieder gefunden)
TASTEN_S = 6                    # s: so lange nach dem Verbinden muss das Eingabegerät (/dev/input/js*) da sein
KOPPEL_LETZT = {"zeit": "", "mac": "", "ergebnis": "", "versuch": 0, "ausgabe": []}       # letzter Koppelversuch, für „Diagnose“
STAND = {"verbunden": None, "taste": None, "taste_zeit": "", "achsen": [], "gedrueckt": 0, "tasten": [], "teile": [], "achse_bewegt": None, "bewegt": 0, "akku": None, "abbrueche": 0}
AKKU_ORDNER = os.environ.get("MOMO_AKKU_ORDNER", "/sys/class/power_supply")
AKKU_TAKT = 30.0                # s zwischen zwei Blicken auf den Akkustand
AKKU_SCHWACH = 15               # Prozent: darunter eine Zeile ins Protokoll (einmal je Verbindung)
AKTION = None                   # gespraech.py setzt: AKTION(satz) – behandelt den Satz wie getippten Text
ANTENNEN = None                 # gespraech.py setzt: ANTENNEN(l, r) in Grad, ANTENNEN(None, None) = wieder Momos eigene Haltung
_L = threading.Lock()

XBOX = re.compile(r"xbox", re.I)
PAD = re.compile(r"xbox|controller|game ?pad|dualsense|dualshock|8bitdo|joy-?con", re.I)
ARTEN = {"audio-headset": "Kopfhörer", "audio-headphones": "Kopfhörer", "audio-card": "Lautsprecher", "phone": "Telefon", "computer": "Rechner",
         "input-keyboard": "Tastatur", "input-mouse": "Maus"}

# Nummern am Controller. Aus dem Original (xbox_controller.py): A 0, B 1, X 3, Y 4, LB 6, RB 7; Knüppel links Achse 0/1, rechts 2/3,
# RT Achse 4, LT Achse 5. Annahme (# MESSEN am Jetson): Ansicht 10, Menü 11, Mitte 12, Knüppel-Klick 13/14, Steuerkreuz als Achsen 6/7.
# Weicht am Jetson etwas ab, lernt die Seite „Controller“ die Nummer an (Taste drücken) und speichert sie in den Einstellungen („nummern“).
TASTEN_VORGABE = {"A": 0, "B": 1, "X": 3, "Y": 4, "LB": 6, "RB": 7, "VW": 10, "MN": 11, "HM": 12, "L3": 13, "R3": 14}
ACHSEN_VORGABE = {"LX": 0, "LY": 1, "RX": 2, "RY": 3, "RT": 4, "LT": 5, "KX": 6, "KY": 7}
TASTEN_NR, ACHSEN_NR = dict(TASTEN_VORGABE), dict(ACHSEN_VORGABE)
ANT_AUS = 110.0                 # Grad: Antenne bei ganz gedrückter Schultertaste (0 = senkrecht, + = nach außen; Grenzen setzt antennen.py)
ZUG_AN = 0.6                    # Schultertaste unten gilt ab hier als gedrückt (0 … 1), wenn sie keinen Antennen-Auftrag hat
# Belegung: art „nichts“, „satz“ (wert = Satz, behandelt wie getippt), „musik“ (zurueck, stopp, weiter), „geste“ (Antennen-Geste),
# „pause“ (wie A im Original: schläft er, wacht er auf; ist er wach, legt er sich schlafen), „antenne“ (nur LT/RT: kippt mit).
ARTEN_BELEGUNG = ("nichts", "satz", "musik", "geste", "pause", "antenne", "gestik", "arm")
# Jedes Teil: Kennung, Name, Art (taste, zug = Schultertaste unten, kreuz, knueppel), was es im Original tut, Vorgabe bei Momo.
# Knüppel sind fest (Laufen und Drehen kommen mit Beinen und Rückenmark); alles andere ist belegbar.
# Belegung 1:1 wie im Momo Studio; Menü und Ansicht fest, damit Scharfschalten und Stromlos immer gehen
TEILE = [
    {"teil": "LT", "name": "LT (Schultertaste links unten)", "art": "zug", "original": "Rechte Antenne, je weiter gedrückt, desto weiter gekippt.", "vorgabe": {"art": "arm", "wert": "l"}},
    {"teil": "LB", "name": "LB (Schultertaste links oben)", "art": "taste", "original": "Gehalten: schnellere Schritte (Schrittfrequenz × 1,3).", "vorgabe": {"art": "gestik", "wert": "Winken links"}},
    {"teil": "LS", "name": "Linker Knüppel", "art": "knueppel", "original": "Laufen: vor und zurück bis 0,15 m/s, seitwärts bis 0,2 m/s. Im Kopf-Modus: Kopf drehen und nicken.", "fest": "Laufen, solange LB gehalten wird. Einschalten auf der Seite „Bewegung“."},
    {"teil": "L3", "name": "Linker Knüppel, gedrückt", "art": "taste", "original": "Nicht belegt.", "vorgabe": {"art": "geste", "wert": "Nachdenken"}},
    {"teil": "DU", "name": "Steuerkreuz hoch", "art": "kreuz", "original": "Schrittfrequenz um 0,05 erhöhen.", "vorgabe": {"art": "satz", "wert": "Momo, sprich lauter"}},
    {"teil": "DL", "name": "Steuerkreuz links", "art": "kreuz", "original": "Nicht belegt.", "vorgabe": {"art": "musik", "wert": "zurueck"}},
    {"teil": "DR", "name": "Steuerkreuz rechts", "art": "kreuz", "original": "Nicht belegt.", "vorgabe": {"art": "musik", "wert": "weiter"}},
    {"teil": "DD", "name": "Steuerkreuz runter", "art": "kreuz", "original": "Schrittfrequenz um 0,05 senken.", "vorgabe": {"art": "satz", "wert": "Momo, sprich leiser"}},
    {"teil": "VW", "name": "Ansicht-Taste", "art": "taste", "original": "Nicht belegt.", "fest": "1 Sekunde halten: Beine stromlos"},
    {"teil": "HM", "name": "Mittlere Taste", "art": "taste", "original": "Nicht belegt (schaltet den Controller ein und aus).", "vorgabe": {"art": "nichts", "wert": ""}},
    {"teil": "RT", "name": "RT (Schultertaste rechts unten)", "art": "zug", "original": "Linke Antenne, je weiter gedrückt, desto weiter gekippt.", "vorgabe": {"art": "arm", "wert": "r"}},
    {"teil": "RB", "name": "RB (Schultertaste rechts oben)", "art": "taste", "original": "Im Laufskript nicht belegt.", "vorgabe": {"art": "gestik", "wert": "Winken rechts"}},
    {"teil": "Y", "name": "Y", "art": "taste", "original": "Schaltet zwischen Laufen und Kopf-Modus um.", "vorgabe": {"art": "gestik", "wert": "Zwinkern"}},
    {"teil": "X", "name": "X", "art": "taste", "original": "Projektor an und aus.", "vorgabe": {"art": "gestik", "wert": "Begrüßen"}},
    {"teil": "B", "name": "B", "art": "taste", "original": "Spielt ein zufälliges Geräusch.", "vorgabe": {"art": "gestik", "wert": "Winken rechts"}},
    {"teil": "A", "name": "A", "art": "taste", "original": "Pause und weiter.", "vorgabe": {"art": "gestik", "wert": "Freuen"}},
    {"teil": "RS", "name": "Rechter Knüppel", "art": "knueppel", "original": "Drehen auf der Stelle bis 1 rad/s. Im Kopf-Modus: Kopf zur Seite neigen.", "fest": "Drehen beim Laufen, wenn auf der Seite „Bewegung“ alle Richtungen an sind."},
    {"teil": "R3", "name": "Rechter Knüppel, gedrückt", "art": "taste", "original": "Nicht belegt.", "vorgabe": {"art": "geste", "wert": "Tanzen Wippen"}},
    {"teil": "MN", "name": "Menü-Taste", "art": "taste", "original": "Nicht belegt.", "fest": "Scharf schalten (Beine an, er stellt sich hin), danach Pause und weiter, wie im Studio"},
]
_TEIL = {t["teil"]: t for t in TEILE}
BELEGBAR = [t["teil"] for t in TEILE if "vorgabe" in t]
BELEGUNG = {}                   # Teil → {"art", "wert"}: nur was von der Vorgabe abweicht (aus den Einstellungen)
# Vorschläge für die Auswahl auf der Seite (Name, art, wert); „Eigener Satz“ kommt dort dazu
VORSCHLAEGE = [("Nichts", "nichts", ""), ("Pause und weiter (schlafen, aufwachen)", "pause", ""), ("Aufwecken: „Hallo Momo“", "satz", "Hallo Momo"),
               ("Schlafen legen", "satz", "Momo, geh schlafen"), ("Witz erzählen", "satz", "Momo, erzähl einen Witz"), ("Sagen, was er sieht", "satz", "Momo, was siehst du?"),
               ("Lauter sprechen", "satz", "Momo, sprich lauter"), ("Leiser sprechen", "satz", "Momo, sprich leiser"),
               ("Musik an", "satz", "Momo, spiel Musik"), ("Musik aus", "musik", "stopp"), ("Musik: nächster Titel", "musik", "weiter"), ("Musik: Titel zurück", "musik", "zurueck"),
               ("Ausschalten: „Momo, schalt dich aus“", "satz", "Momo, schalt dich aus")]
MUSIK_NAME = {"zurueck": "Titel zurück", "stopp": "Musik aus", "weiter": "nächster Titel"}
MUSIK = None                    # gespraech.py setzt: MUSIK("zurueck" | "stopp" | "weiter")
GESTE = None                    # gespraech.py setzt: GESTE(name) – Antennen-Geste abspielen
GESTIK = None                   # gespraech.py setzt: GESTIK(name) – ganze Geste über gesten_dirigent (Kopf, Arme, Antennen, Display), Quelle „controller“
LAUFEN = None                   # laufsteuerung.py setzt: LAUFEN(teil) → True, wenn die Taste gerade zum Laufen gehört
PAUSE_TASTE = None              # gespraech.py setzt: PAUSE_TASTE() – schläft er, aufwachen; sonst schlafen legen


def gestik_namen():
    """Namen der ganzen Gesten (gesten_echt.json neben diesem Skript) für die Belegung „gestik“. → Liste, leer, wenn die Datei fehlt."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gesten_echt.json"), encoding="utf-8") as f:
            return sorted(json.load(f)["gesten"]) + ["Ruhe"]
    except Exception: return []


def gesten():
    """Namen der Antennen-Gesten (antennen_gesten.json neben diesem Skript). → Liste, leer, wenn die Datei fehlt."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "antennen_gesten.json"), encoding="utf-8") as f: return list(json.load(f)["gesten"])
    except (OSError, ValueError, KeyError):
        return []


def belegung_pruefen(v):
    """Belegung von der Seite prüfen. → sauberes dict Teil → {"art", "wert"}; ValueError mit Meldung, wenn etwas nicht stimmt."""
    if not isinstance(v, dict): raise ValueError("Die Belegung ist ungültig.")
    sauber = {}
    for teil, b in v.items():
        if teil not in BELEGBAR or not isinstance(b, dict): raise ValueError(f"„{teil}“ lässt sich nicht belegen.")
        art, wert = str(b.get("art", "")), " ".join(str(b.get("wert", "")).split())[:120]
        if art not in ARTEN_BELEGUNG: raise ValueError(f"Unbekannte Belegung für {teil}.")
        if art == "antenne" and _TEIL[teil]["art"] != "zug": raise ValueError("Antennen lassen sich nur auf LT und RT legen.")
        if art == "satz" and not wert: raise ValueError(f"Für {teil} fehlt der Satz.")
        if art == "musik" and wert not in MUSIK_NAME: raise ValueError(f"Unbekannte Musik-Taste für {teil}.")
        if art in ("geste", "gestik") and not wert: raise ValueError(f"Für {teil} fehlt die Geste.")
        sauber[teil] = {"art": art, "wert": wert if art in ("satz", "musik", "geste", "gestik") else ""}
    return sauber


def nummern_pruefen(v):
    """Angelernte Nummern prüfen. → {"tasten": {Teil: nr}, "achsen": {Name: nr}}; ValueError mit Meldung."""
    if not isinstance(v, dict): raise ValueError("Die Nummern sind ungültig.")
    sauber = {"tasten": {}, "achsen": {}}
    for art, erlaubt in (("tasten", TASTEN_VORGABE), ("achsen", ACHSEN_VORGABE)):
        for name, nr in (v.get(art) or {}).items():
            if name not in erlaubt or isinstance(nr, bool) or not isinstance(nr, int) or not 0 <= nr < 32: raise ValueError(f"Ungültige Nummer für {name}.")
            sauber[art][name] = nr
    return sauber


def einstellen(belegung=None, nummern=None):
    """Belegung und angelernte Nummern aus den Einstellungen übernehmen (gilt sofort)."""
    with _L:
        if belegung is not None:
            BELEGUNG.clear(); BELEGUNG.update(belegung)
        if nummern is not None:
            TASTEN_NR.clear(); TASTEN_NR.update(TASTEN_VORGABE); TASTEN_NR.update(nummern.get("tasten") or {})
            ACHSEN_NR.clear(); ACHSEN_NR.update(ACHSEN_VORGABE); ACHSEN_NR.update(nummern.get("achsen") or {})


def belegt(teil):
    """Was das Teil gerade tut → {"art", "wert"} (Einstellung, sonst Vorgabe; Knüppel: nichts)."""
    return BELEGUNG.get(teil) or _TEIL[teil].get("vorgabe") or {"art": "nichts", "wert": ""}


def beschreibung(b):
    """Belegung als kurzer Text für Schild und Tabelle."""
    return {"nichts": "nicht belegt", "satz": "„" + b["wert"] + "“", "musik": "Musik: " + MUSIK_NAME.get(b["wert"], b["wert"]),
            "geste": "Antennen: " + b["wert"], "pause": "Pause und weiter", "antenne": "Antenne kippt mit", "gestik": "Geste: " + b["wert"],
            "arm": ("Linken" if b["wert"] == "l" else "Rechten") + " Arm heben, je weiter gedrückt, desto höher"}[b["art"]]


def _bt(args, timeout=12):
    """bluetoothctl aufrufen. → (ok, Ausgabe)"""
    try:
        p = subprocess.run([BT] + args, capture_output=True, text=True, timeout=timeout)
        return p.returncode == 0, re.sub(r"\x1b\[[0-9;]*[A-Za-z]|\x01|\x02", "", p.stdout + p.stderr)
    except FileNotFoundError:
        return False, "bluetoothctl fehlt (Paket bluez)"
    except subprocess.TimeoutExpired as e:
        return False, re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")) + "\n(Zeit abgelaufen)"


def adapter():
    """Bluetooth am Jetson: da? an? → {"da", "an", "name", "fehler"}"""
    ok, aus = _bt(["show"], 6)
    if not ok or "No default controller" in aus or "Controller" not in aus:
        return {"da": False, "an": False, "name": "", "fehler": "Kein Bluetooth-Funkmodul gefunden." if "fehlt" not in aus else aus.strip()}
    m = re.search(r"Name: (.+)", aus)
    return {"da": True, "an": "Powered: yes" in aus, "name": m.group(1).strip() if m else "", "fehler": ""}


# Xbox-Controller melden je nach Firmware eine andere Produkt-Kennung: 02E0 und 02FD sind Xbox One S mit klassischem Bluetooth
# (Firmware vor 5.x), 0B20 derselbe Controller mit Bluetooth LE (Firmware ab 5.x), 0B13 Serie X|S, 0B05 und 0B22 Elite 2.
XBOX_KLASSISCH, XBOX_LE = ("02E0", "02FD"), ("0B20", "0B13", "0B05", "0B22")


def funkart(le_dienst, klassisch_dienst, kennung=""):
    """Wie spricht das Gerät? → "le" (Bluetooth LE), "klassisch" oder "" (unbekannt). Erst die Dienste, die BlueZ gelesen hat
    (0x1812 = Eingabegerät über LE, 0x1124 = klassisches Eingabegerät), sonst die Produkt-Kennung eines Xbox-Controllers."""
    if le_dienst: return "le"
    if klassisch_dienst: return "klassisch"
    m = re.search(r"v045Ep([0-9A-Fa-f]{4})", kennung or "")
    if m and m.group(1).upper() in XBOX_KLASSISCH: return "klassisch"
    if m and m.group(1).upper() in XBOX_LE: return "le"
    return ""


def _info(mac):
    """Einzelheiten zu einem Gerät → {"gekoppelt", "verbunden", "vertraut", "icon", "rssi", "pad", "xbox", "da"}
    pad: BlueZ kennt die Art schon aus der Funk-Ankündigung, auch ohne Namen (Icon input-gaming oder Erscheinung 0x03C4 Gamepad /
    0x03C3 Joystick). xbox: Hersteller-Kennung 045E (Microsoft) an einem Eingabegerät."""
    _, info = _bt(["info", mac], 5)
    r = re.search(r"RSSI:.*?(-\d+)", info)
    icon = (re.search(r"Icon: (\S+)", info) or [None, ""])[1]
    app = re.search(r"Appearance: (0x[0-9a-fA-F]+)", info)
    hid = bool(re.search(r"00001812-|00001124-", info))
    pad = "gaming" in icon or bool(app and int(app.group(1), 16) in (0x03C4, 0x03C3))
    ms = bool(re.search(r"Modalias: \S*v045E", info, re.I))
    ken = (re.search(r"Modalias: (\S+)", info) or [None, ""])[1]
    return {"gekoppelt": "Paired: yes" in info, "verbunden": "Connected: yes" in info, "vertraut": "Trusted: yes" in info,
            "icon": icon, "rssi": int(r.group(1)) if r else None, "pad": pad, "xbox": ms and (pad or hid),
            "kennung": ken, "funk": funkart("00001812-" in info, "00001124-" in info, ken), "dienste": "ServicesResolved: yes" in info,
            "da": bool(info.strip()) and "not available" not in info and "fehlt" not in info}


def uebersicht(alle=False):
    """Geräte, die BlueZ kennt (gekoppelt oder gerade gefunden). → {"geraete": [...], "ohne_namen": n, "andere": n}
    Ohne `alle` nur Controller (Xbox zuerst); mit `alle` auch andere Geräte mit Namen und, am Ende, die ohne Namen.
    Jedes Gerät: {"mac", "name", "art", "gekoppelt", "verbunden", "rssi", "pad", "xbox"}"""
    _, aus = _bt(["devices"], 6)
    benannt, namenlos = [], []
    for z in aus.splitlines():
        m = re.match(r"\s*Device (" + MAC.pattern + r") (.*)", z)
        if not m: continue
        mac, name = m.group(1).upper(), m.group(3).strip()
        if not name or MAC.fullmatch(name.replace("-", ":")): namenlos.append(mac)
        else: benannt.append((mac, name))
    # Auch ein Controller, dessen Name noch nicht angekommen ist, soll auffallen: BlueZ kennt seine Art aus der Funk-Ankündigung.
    fragen = benannt[:60] + [(mac, "") for mac in namenlos[:24]]
    with ThreadPoolExecutor(8) as pool:
        infos = list(pool.map(lambda g: _info(g[0]), fragen))
    liste = []
    for (mac, name), i in zip(fragen, infos):
        xbox = bool(XBOX.search(name)) or bool(i.get("xbox"))
        pad = xbox or bool(i.get("pad")) or "gaming" in i["icon"] or bool(PAD.search(name))
        if not name and not pad and not i["gekoppelt"]: continue
        liste.append({"mac": mac, "name": name or (("Xbox-Controller" if xbox else "Controller") + " (Name noch nicht empfangen)" if pad else "(ohne Namen)"),
                      "art": "Xbox-Controller" if xbox else "Controller" if pad else ARTEN.get(i["icon"], ""),
                      "gekoppelt": i["gekoppelt"], "verbunden": i["verbunden"], "rssi": i["rssi"], "pad": pad, "xbox": xbox})
    liste.sort(key=lambda g: (not g["xbox"], not g["pad"], not g["verbunden"], not g["gekoppelt"], -(g["rssi"] if g["rssi"] is not None else -999), g["name"].lower()))
    pads = [g for g in liste if g["pad"]]
    drin = {g["mac"] for g in liste}
    ohne = sum(1 for mac in namenlos if mac not in drin)
    zeigen = pads if not alle else liste + [{"mac": mac, "name": "(ohne Namen)", "art": "", "gekoppelt": False, "verbunden": False, "rssi": None, "pad": False, "xbox": False}
                                            for mac in namenlos if mac not in drin][:40]
    return {"geraete": zeigen, "ohne_namen": ohne, "andere": len(liste) - len(pads), "eingabe": bool(glob.glob(JS_MUSTER))}


def geraete(alle=False):
    """→ Liste der Geräte wie in uebersicht()."""
    return uebersicht(alle)["geraete"]


def suchen(sekunden=SUCH_S, alle=False):
    """Sucht `sekunden` lang nach Geräten in der Nähe. → {"geraete", "ohne_namen", "andere", "fehler"}"""
    a = adapter()
    if not a["da"]: return {"geraete": [], "ohne_namen": 0, "andere": 0, "fehler": a["fehler"]}
    if not a["an"]: _bt(["power", "on"], 6)
    _bt(["--timeout", str(int(sekunden)), "scan", "on"], sekunden + 6)
    u = uebersicht(alle)
    print(f"  Controller-Suche ({sekunden} s): {sum(1 for g in u['geraete'] if g['pad'])} Controller, {u['andere']} andere Geräte mit Namen, {u['ohne_namen']} ohne Namen")
    return dict(u, fehler="")


def _grund(aus):
    """Die Zeile, in der bluetoothctl den Grund nennt (für die Meldung auf der Seite)."""
    z = [x.strip() for x in aus.splitlines() if re.search(r"Failed|Error|not available|abgelaufen|Canceled|Rejected", x)]
    return (" Meldung: " + re.sub(r"^\[[^\]]*\][#>]?\s*", "", z[-1])[:120]) if z else ""


def _warte(bed, sekunden, schritt=0.5):
    """Wartet, bis bed() wahr ist, höchstens `sekunden`. → bool"""
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bed(): return True
        time.sleep(schritt)
    return bool(bed())


class _Sitzung:
    """Eine bluetoothctl-Sitzung mit eigenem Agenten. Läuft an einem Pseudo-Terminal, damit bluetoothctl Befehle zeilenweise
    annimmt und seine Ausgabe sofort schreibt. Die Ausgabe dient nur dem Protokoll; entschieden wird an `bluetoothctl info`."""
    def __init__(self):
        import pty
        self.aus = []
        self.m, sl = pty.openpty()
        try: self.p = subprocess.Popen([BT, "--agent", "NoInputNoOutput"], stdin=sl, stdout=sl, stderr=sl, close_fds=True, start_new_session=True)
        finally: os.close(sl)
        threading.Thread(target=self._lesen, daemon=True).start()

    def _lesen(self):
        while True:
            try: d = os.read(self.m, 4096)
            except OSError: break
            if not d: break
            self.aus.append(d.decode(errors="replace"))

    def lebt(self): return self.p.poll() is None

    def sag(self, befehl):
        try: os.write(self.m, (befehl + "\n").encode())
        except OSError: pass

    def text(self): return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]|\x01|\x02|\r", "", "".join(self.aus))

    def zeilen(self, mac):
        """Was für das Protokoll zählt: Zeilen zu diesem Gerät, zum Agenten und zu Fehlern (keine fremden Geräte aus der Suche)."""
        r = []
        for z in self.text().splitlines():
            z = re.sub(r"^\[[^\]]*\][#>]?\s*", "", z.strip())
            if not z or not (mac in z.upper() or re.search(r"gent|Failed|Error|Pairing|Request|Confirm|Authoriz|Connection|Attempting|Rejected|Canceled", z)): continue
            if not r or r[-1] != z: r.append(z[:160])
        return r[-18:]

    def ende(self):
        self.sag("quit")
        try: self.p.wait(3)
        except subprocess.TimeoutExpired: self.p.kill()
        try: os.close(self.m)
        except OSError: pass


def _koppeln_einfach(mac):
    """Der Weg jeder Schritt ein eigener Aufruf. Bleibt als Ausweg, wenn die Sitzung nicht startet."""
    suche = None
    try: suche = subprocess.Popen([BT, "--timeout", "40", "scan", "on"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError: pass
    try:
        ok, aus = _bt(["pair", mac], 25)
        if not ok and "AlreadyExists" not in aus and "Already" not in aus:
            return "Koppeln hat nicht geklappt. Ist der Controller noch im Kopplungsmodus (Leuchte blinkt schnell)?" + _grund(aus)
        _bt(["trust", mac], 6)
        ok, aus = _bt(["connect", mac], 20)
    finally:
        if suche:
            suche.terminate()
            try: suche.wait(3)
            except subprocess.TimeoutExpired: suche.kill()
    print(f"  Controller: {mac} gekoppelt, Verbindung {'steht' if ok else 'steht noch nicht'}")
    return "" if ok else "Gekoppelt, aber die Verbindung steht noch nicht. Controller einschalten und „Verbinden“ drücken." + _grund(aus)


def koppeln(mac):
    """Koppeln, als vertraut merken (verbindet sich später von selbst wieder) und verbinden. → Fehlertext oder leer.
    Eine bluetoothctl-Sitzung mit eigenem Agenten; die Suche läuft dabei weiter (BlueZ vergisst ein nur gefundenes Gerät sonst
    wieder). Ein Gerät, das von einem früheren Versuch halb hängt (Funkverbindung ohne Kopplung), wird vorher entfernt; scheitert
    der erste Versuch, wird entfernt und einmal neu versucht."""
    if not MAC.fullmatch(mac or ""): return "Unbekanntes Gerät."
    mac = mac.upper()
    try:
        s = _Sitzung(); time.sleep(0.4)
        if not s.lebt(): s.ende(); s = None
    except Exception as e:
        print(f"  Controller koppeln: Sitzung startet nicht ({repr(e)[:80]}), nehme den einfachen Weg"); s = None
    if s is None: return _koppeln_einfach(mac)
    grund, versuch, gefunden, verb = "", 0, True, False
    try:
        s.sag("power on"); s.sag("default-agent"); s.sag("scan on")
        for versuch in (1, 2):
            z = _info(mac)
            if z["gekoppelt"]: break
            if z["da"] and (z["verbunden"] or versuch == 2):         # halb hängen geblieben oder eben gescheitert: weg damit und neu finden
                s.sag("disconnect " + mac); s.sag("remove " + mac); time.sleep(1.5); z = _info(mac)
            if not z["da"]:
                gefunden = _warte(lambda: _info(mac)["da"], FINDEN_S)
                if not gefunden: break
            marke = len(s.text()); s.sag("pair " + mac)
            _warte(lambda: _info(mac)["gekoppelt"] or bool(re.search(r"Failed to pair|not available", s.text()[marke:])), KOPPELN_S)
            if _info(mac)["gekoppelt"]: break
            grund = _grund(s.text()[marke:]) or f" Keine Antwort in {KOPPELN_S} s."
        gek = _info(mac)["gekoppelt"]
        if gek:
            s.sag("trust " + mac); time.sleep(0.4)
            if not _info(mac)["verbunden"]: s.sag("connect " + mac)
            verb = _warte(lambda: _info(mac)["verbunden"], VERBINDEN_S)
        elif _info(mac)["verbunden"]: s.sag("disconnect " + mac)     # keine halbe Verbindung stehen lassen
        zeilen = s.zeilen(mac)
    finally:
        s.sag("scan off"); s.ende()
    ergebnis = ("gekoppelt und verbunden" if verb else "gekoppelt, Verbindung steht noch nicht") if gek else ("nicht gefunden" if not gefunden else "nicht gekoppelt." + grund)
    KOPPEL_LETZT.update(zeit=time.strftime("%d.%m. %H:%M:%S"), mac=mac, ergebnis=ergebnis, versuch=versuch, ausgabe=zeilen)
    print(f"  Controller: {mac} {ergebnis} (Versuch {versuch})")
    if not gek:
        for z in zeilen: print("    bluetoothctl: " + z)
        if not gefunden:
            return ("Der Controller wurde bei der Suche nicht gefunden. Koppeltaste oben am Controller drei Sekunden halten, bis die Leuchte "
                    "schnell blinkt (Kopplungsmodus), dann noch einmal „Koppeln“.")
        return ("Koppeln hat zweimal nicht geklappt. Ist der Controller noch im Kopplungsmodus (Leuchte blinkt schnell)? Sonst: Controller "
                "ausschalten, einschalten, Koppeltaste drei Sekunden halten, dann sofort „Koppeln“." + grund + " Einzelheiten unter „Diagnose“.")
    if not verb: return "Gekoppelt, aber die Verbindung steht noch nicht. Controller einschalten und „Verbinden“ drücken."
    return _tasten_da()


def _tasten_da():
    """Nach dem Verbinden: Kommt das Eingabegerät? → leer oder der Hinweis, dass die Funkverbindung allein nicht reicht."""
    if _warte(lambda: bool(glob.glob(JS_MUSTER)), TASTEN_S): return ""
    print("  Controller: Funkverbindung steht, aber kein Eingabegerät (/dev/input/js*)")
    return ("Gekoppelt, die Funkverbindung steht, aber es kommen noch keine Tasten an. Blinkt die Leuchte am Controller weiter, "
            "ist die Verbindung nicht fertig aufgebaut. „Diagnose“ zeigt, woran es liegt.")


def verbinden(mac):
    if not MAC.fullmatch(mac or ""): return "Unbekanntes Gerät."
    ok, aus = _bt(["connect", mac], 20)
    return _tasten_da() if ok else "Keine Verbindung. Ist der Controller an und in der Nähe?" + _grund(aus)


def trennen(mac):
    if not MAC.fullmatch(mac or ""): return "Unbekanntes Gerät."
    ok, _ = _bt(["disconnect", mac], 10)
    return "" if ok else "Trennen hat nicht geklappt."


def vergessen(mac):
    """Gerät aus BlueZ entfernen: Kopplung, Vertrauen und Funkverbindung sind danach weg. Geht für jedes Gerät der Liste, auch
    für ein nur gefundenes oder halb gekoppeltes. Ist es schon weg, gilt das als erledigt."""
    if not MAC.fullmatch(mac or ""): return "Unbekanntes Gerät."
    _bt(["disconnect", mac], 8)
    ok, aus = _bt(["remove", mac], 10)
    weg = ok or "not available" in aus
    print(f"  Controller: {mac} {'entfernt' if weg else 'ließ sich nicht entfernen'}")
    return "" if weg else "Das Gerät ließ sich nicht entfernen." + _grund(aus)


def _lies(pfad):
    try:
        with open(pfad) as f: return f.read().strip()
    except OSError:
        return None


def diagnose():
    """Was der Jetson braucht, damit ein Xbox-Controller über Bluetooth Tasten liefert. → [{"name", "ok": True|False|None, "text"}]
    ok None = nur Auskunft. Gelesen wird nur; geändert wird hier nichts."""
    a = adapter()
    module = _lies("/proc/modules") or ""
    geladen = [m for m in ("hid_xpadneo", "hid_microsoft", "xpad", "joydev", "uhid", "hidp") if re.search(rf"^{m}\s", module, re.M)]
    js = sorted(glob.glob(JS_MUSTER))
    ertm = _lies("/sys/module/bluetooth/parameters/disable_ertm")
    return _diagnose_grund(a, module, geladen, js, ertm) + _diagnose_mehr(module)


def eingabe_geraete(text):
    """Aus /proc/bus/input/devices: Controller, die der Kernel als Eingabegerät führt. → [(name, [handler, …])]"""
    r = []
    for block in (text or "").split("\n\n"):
        n = re.search(r'^N: Name="(.*)"', block, re.M); h = re.search(r"^H: Handlers=(.*)", block, re.M)
        if n and PAD.search(n.group(1)): r.append((n.group(1), h.group(1).split() if h else []))
    return r


def bluez_einstellungen(text):
    """Aus /etc/bluetooth/main.conf die Einträge, die für Xbox-Controller über Bluetooth LE genannt werden. → {schlüssel: wert}"""
    r = {}
    for k in ("Privacy", "JustWorksRepairing", "FastConnectable", "ControllerMode"):
        m = re.search(rf"^\s*{k}\s*=\s*(\S+)", text or "", re.M)
        if m: r[k] = m.group(1)
    return r


def baustein_stand(name, module, modinfo=None):
    """Ist ein Kernel-Baustein da? → (ok, text). Geladen (steht in /proc/modules), fest im Kernel (modinfo nennt „(builtin)“; ein fest
    vorhanden, aber nicht geladen, oder fehlend. modinfo: Ausgabe von `modinfo -F filename name` (für die Prüfung), sonst wird gefragt."""
    if re.search(rf"^{name}\s", module or "", re.M) or os.path.isdir(f"/sys/module/{name}"): return True, "geladen"
    if modinfo is None:
        try:
            p = subprocess.run(["modinfo", "-F", "filename", name], capture_output=True, text=True, timeout=5)
            modinfo = p.stdout.strip() if p.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired): return None, "nicht prüfbar (modinfo fehlt)"
    if "builtin" in modinfo: return True, "fest im Kernel"
    if modinfo: return False, "als Modul vorhanden, aber nicht geladen; lädt dienst_einrichten.sh (./momo_update.sh)"
    return False, "fehlt im Kernel"


def _diagnose_mehr(module):
    """Zweiter Teil der Diagnose: Zustand des Controllers in BlueZ und im Kernel, Einstellungen, letzter Versuch."""
    punkte, nur_le = [], False
    try: pads = [g for g in uebersicht()["geraete"] if g["pad"]]
    except Exception: pads = []
    for g in pads[:3]:
        i = _info(g["mac"])
        ja = lambda b: "ja" if b else "nein"
        punkte.append({"name": "BlueZ: " + g["name"][:28], "ok": bool(i["gekoppelt"] and i["verbunden"]) if i["gekoppelt"] or i["verbunden"] else None,
                       "text": f"gekoppelt {ja(i['gekoppelt'])}, vertraut {ja(i['vertraut'])}, Funkverbindung {ja(i['verbunden'])}, Dienste gelesen {ja(i['dienste'])}"
                               + (" – Funkverbindung ohne Kopplung: „Entfernen“, dann neu koppeln" if i["verbunden"] and not i["gekoppelt"] else "")})
        nur_le = nur_le or i["funk"] == "le"
        art = {"le": "Bluetooth LE", "klassisch": "klassisches Bluetooth (Firmware vor 5.x)", "": "noch unbekannt (BlueZ hat die Dienste nicht gelesen)"}[i["funk"]]
        punkte.append({"name": "Funkart des Controllers", "ok": None, "text": art + (f", Kennung {i['kennung']}" if i["kennung"] else "")})
    kern = eingabe_geraete(_lies("/proc/bus/input/devices"))
    punkte.append({"name": "Kernel sieht den Controller", "ok": (any(any(h.startswith("js") for h in hs) for _, hs in kern) if kern else None),
                   "text": "; ".join(f"{n}: {', '.join(hs) or 'ohne Handler'}" for n, hs in kern) if kern else "nein, gerade nicht (erst nach dem Koppeln zu erwarten; bricht die Funkverbindung ständig ab, steht hier mal ja, mal nein)"})
    for baustein, wozu in (("joydev", "ohne joydev gibt es kein /dev/input/js0"), ("hidp", "ohne hidp liefert ein Controller mit klassischem Bluetooth keine Tasten")):
        ok, text = baustein_stand(baustein, module)
        if baustein == "hidp" and nur_le and ok is False: ok, text = None, "nicht geladen, wird für diesen Controller nicht gebraucht (Bluetooth LE läuft über uhid)"
        punkte.append({"name": baustein, "ok": ok, "text": text + ("" if ok else f" ({wozu})" if ok is False else "")})
    conf = _lies("/etc/bluetooth/main.conf")
    e = bluez_einstellungen(conf)
    _, ver = _bt(["--version"], 4)
    punkte.append({"name": "BlueZ-Einstellungen", "ok": None,
                   "text": (", ".join(f"{k} = {v}" for k, v in e.items()) or ("keine der Einträge Privacy, JustWorksRepairing, FastConnectable gesetzt" if conf is not None else "main.conf nicht lesbar"))
                           + f"; {ver.strip()[:30] or 'Version unbekannt'}, Kernel {os.uname().release}"})
    if KOPPEL_LETZT["zeit"]:
        punkte.append({"name": "Letzter Koppelversuch", "ok": KOPPEL_LETZT["ergebnis"].startswith("gekoppelt und"),
                       "text": f"{KOPPEL_LETZT['zeit']}: {KOPPEL_LETZT['ergebnis']}" + (" | " + " | ".join(KOPPEL_LETZT["ausgabe"][-8:]) if KOPPEL_LETZT["ausgabe"] else "")})
    return punkte


def _diagnose_grund(a, module, geladen, js, ertm):
    return [
        {"name": "Bluetooth-Funkmodul", "ok": bool(a["da"] and a["an"]), "text": ("an" + (f" ({a['name']})" if a["name"] else "")) if a["da"] and a["an"] else (a["fehler"] or "ausgeschaltet")},
        {"name": "/dev/uhid", "ok": os.path.exists("/dev/uhid"),
         "text": "vorhanden" if os.path.exists("/dev/uhid") else "fehlt. Controller mit neuer Firmware (Bluetooth LE) bekommen ohne den Kernel-Baustein uhid kein Eingabegerät."},
        {"name": "Kernel-Module", "ok": None, "text": ", ".join(geladen) if geladen else "keines von hid_xpadneo, hid_microsoft, xpad, joydev, uhid, hidp geladen (können auch fest im Kernel stecken)"},
        {"name": "Eingabegerät", "ok": bool(js), "text": ", ".join(f"{os.path.basename(p)} ({_name(p)})" for p in js) if js else "kein /dev/input/js* – der Controller ist nicht verbunden, oder dem Kernel fehlt joydev"},
        {"name": "Tasten lesen", "ok": (os.access(js[0], os.R_OK) if js else None), "text": ("darf lesen" if os.access(js[0], os.R_OK) else "kein Leserecht (Gruppe input, dienst_einrichten.sh)") if js else "erst prüfbar, wenn ein Controller verbunden ist"},
        {"name": "ERTM", "ok": None, "text": {"Y": "abgeschaltet", "N": "eingeschaltet", None: "nicht lesbar"}.get(ertm, ertm) + " (Auskunft; bei älteren Xbox-Controllern ohne Bluetooth LE am echten Gerät prüfen, falls die Verbindung sofort wieder abreißt)"},
    ]


# ---------------------------------------------------------------- Akkustand
STUFEN = {"full": "voll", "high": "hoch", "normal": "mittel", "low": "niedrig", "critical": "fast leer"}


def akku_aus_sysfs(mac="", name="", ordner=None):
    """Akkustand des Controllers, wie ihn der Kernel meldet (/sys/class/power_supply). Genommen wird nur ein Eintrag, der zu
    einem Gerät am Rechner gehört (scope „Device“, also nicht der Akku des Rechners) und zum Controller passt: seine
    Bluetooth-Adresse im Namen des Eintrags, sein Name als Modell, oder ein Name wie ein Gamepad.
    → {"prozent": Zahl oder None, "stufe": Wort oder "", "laedt": True/False/None, "quelle": Text} oder None (nichts gemeldet)."""
    ordner = ordner or AKKU_ORDNER
    try: eintraege = sorted(os.listdir(ordner))
    except OSError: return None
    mac = (mac or "").lower()
    for n in eintraege:
        p = os.path.join(ordner, n)
        if (_lies(p + "/scope") or "").lower() != "device": continue
        modell = _lies(p + "/model_name") or ""
        if not ((mac and mac in n.lower()) or (name and modell == name) or PAD.search(n) or PAD.search(modell)): continue
        try: prozent = max(0, min(100, int(_lies(p + "/capacity"))))
        except (TypeError, ValueError): prozent = None
        stufe = STUFEN.get((_lies(p + "/capacity_level") or "").lower(), "")
        if prozent is None and not stufe: continue
        status = (_lies(p + "/status") or "").lower()
        return {"prozent": prozent, "stufe": stufe, "laedt": True if status == "charging" else False if status in ("discharging", "full", "not charging") else None, "quelle": "Kernel (" + n + ")"}
    return None


def akku_aus_bluez(mac):
    """Akkustand, wie ihn BlueZ meldet (`bluetoothctl info`, Zeile „Battery Percentage: 0x50 (80)“). → dict wie akku_aus_sysfs oder None."""
    if not MAC.fullmatch(mac or ""): return None
    _, info = _bt(["info", mac.upper()], 5)
    m = re.search(r"Battery Percentage:.*?\((\d+)\)", info)
    return {"prozent": max(0, min(100, int(m.group(1)))), "stufe": "", "laedt": None, "quelle": "Bluetooth"} if m else None


def _akku_lauf(lebt, pfad):
    """Sieht alle AKKU_TAKT nach dem Akkustand, solange der Controller verbunden ist: zuerst beim Kernel, sonst bei BlueZ.
    MESSEN am Jetson: ob und worüber der Xbox-Controller seinen Akku meldet, hängt an Treiber und Firmware."""
    mac = (_lies(f"/sys/class/input/{os.path.basename(pfad)}/device/uniq") or "").strip()
    gemeldet = False
    while lebt.is_set():
        try:
            a = akku_aus_sysfs(mac, STAND.get("verbunden") or "") or akku_aus_bluez(mac)
        except Exception as e:
            a = None; _melden("Akkustand", e)
        with _L: STAND["akku"] = a
        if a and a["prozent"] is not None and a["prozent"] <= AKKU_SCHWACH and not gemeldet:
            gemeldet = True; print(f"  Controller: Akku schwach ({a['prozent']} %)", flush=True)
        lebt_bis = time.monotonic() + AKKU_TAKT
        while lebt.is_set() and time.monotonic() < lebt_bis: time.sleep(0.5)


# ---------------------------------------------------------------- Tasten lesen
def _name(pfad):
    return _lies(f"/sys/class/input/{os.path.basename(pfad)}/device/name") or os.path.basename(pfad)


DOPPEL_S = 0.4                  # s: zweiter Druck auf RB in dieser Zeit = beide Arme hoch
_RB = [0.0]
ARM_HOCH = {"1": -120.0, "3": -15.0}          # Grad bei ganz gedrückter Taste, wie die Geste „Arme hoch“ (gesten_echt.json)


def _arme_lauf(lebt):
    """LT/RT heben den linken/rechten Arm stufenlos, wie im Studio. Loslassen: zurück in die
    Grundstellung. Nur eingeschaltete, eingerichtete Arme; beim Einrichten nichts."""
    try: import arme as A
    except ImportError: return
    aktiv = False
    while lebt.is_set():
        time.sleep(0.05)
        a_ = A.AKTIV
        if a_ is None or not a_.an or a_.werk: aktiv = False; continue
        with _L: ach = list(STAND["achsen"]); bewegt = STAND.get("zug_bewegt", False)
        if not bewegt: continue
        zug = {s: (_zug(ach, ACHSEN_NR[t]) if belegt(t) == {"art": "arm", "wert": s} else 0.0) for t, s in (("LT", "l"), ("RT", "r"))}
        if all(z < 0.06 for z in zug.values()):
            if aktiv: aktiv = False; a_.ruhe()
            continue
        if a_.ablauf_laeuft(): continue                 # eine Geste läuft gerade: nicht hineinfahren
        aktiv = True
        ziel = {}
        for s, z in zug.items():
            for i, voll in ARM_HOCH.items():
                n = f"arm_{s}_{i}"; ziel[n] = A.RUHE[n] + (voll - A.RUHE[n]) * z
        a_.ziel_setzen(ziel, flink=True)


def _zug(achsen, nr):
    """Schultertaste unten als 0 … 1 (die Achse liefert −1 = losgelassen bis 1 = ganz gedrückt)."""
    return max(0.0, min(1.0, (achsen[nr] + 1) / 2)) if nr < len(achsen) else 0.0


def _melden(text, e):
    print(f"  Controller: {text} –", repr(e)[:80])


def ausloesen(teil, letzte=None):
    """Die Belegung des Teils ausführen (ein Druck). letzte: Liste mit dem Zeitpunkt des letzten Satzes (ein Druck = ein Satz)."""
    if LAUFEN and LAUFEN(teil): return
    b = belegt(teil)
    art, wert = b["art"], b["wert"]
    if art in ("nichts", "antenne", "arm"): return
    # RB zweimal schnell
    jetzt_ = time.monotonic()
    if teil == "RB" and jetzt_ - _RB[0] <= DOPPEL_S: _RB[0] = 0.0; art, wert = "gestik", "Arme hoch"
    elif teil == "RB": _RB[0] = jetzt_
    jetzt = time.monotonic()
    if art in ("satz", "pause"):
        if letzte is not None:
            if jetzt - letzte[0] < PAUSE: return
            letzte[0] = jetzt
    tun = {"satz": (AKTION, (wert,)), "musik": (MUSIK, (wert,)), "geste": (GESTE, (wert,)), "pause": (PAUSE_TASTE, ()), "gestik": (GESTIK, (wert,))}[art]
    if not tun[0]: return
    print(f"  Controller: {_TEIL[teil]['name']} → {beschreibung(b)}")
    threading.Thread(target=tun[0], args=tun[1], daemon=True).start()


def _antennen_lauf(lebt):
    """Schultertasten unten → Antennen, wie im Original: RT kippt die linke, LT die rechte (nur, solange sie so belegt sind).
    Lässt man beide los, gehören die Antennen wieder Momo. Läuft nur, solange der Controller verbunden ist."""
    aktiv, zuletzt = False, None
    while lebt.is_set():
        time.sleep(0.1)
        if not ANTENNEN: continue
        with _L: a = list(STAND["achsen"]); bewegt = STAND.get("zug_bewegt", False)
        if not bewegt: continue                                  # joydev meldet eine Achse erst nach der ersten Bewegung richtig
        rt = _zug(a, ACHSEN_NR["RT"]) if belegt("RT")["art"] == "antenne" else 0.0
        lt = _zug(a, ACHSEN_NR["LT"]) if belegt("LT")["art"] == "antenne" else 0.0
        if rt < 0.06 and lt < 0.06:
            if aktiv:
                aktiv, zuletzt = False, None
                try: ANTENNEN(None, None)
                except Exception as e: _melden("Antennen", e)
            continue
        ziel = (round(rt * ANT_AUS), round(lt * ANT_AUS))
        if ziel != zuletzt:
            aktiv, zuletzt = True, ziel
            try: ANTENNEN(float(ziel[0]), float(ziel[1]))
            except Exception as e: _melden("Antennen", e)


def _achse(nr, wert, unten, letzte):
    """Eine Achse hat sich bewegt (wert −1 … 1). Steuerkreuz und Schultertasten unten zählen dabei als Tasten. unten: Menge der gedrückten Teile."""
    neu = set()
    if nr == ACHSEN_NR["KX"]: weg, neu = {"DL", "DR"}, ({"DL"} if wert < -0.5 else {"DR"} if wert > 0.5 else set())
    elif nr == ACHSEN_NR["KY"]: weg, neu = {"DU", "DD"}, ({"DU"} if wert < -0.5 else {"DD"} if wert > 0.5 else set())
    elif nr == ACHSEN_NR["LT"]: weg, neu = {"LT"}, ({"LT"} if (wert + 1) / 2 >= ZUG_AN else set())
    elif nr == ACHSEN_NR["RT"]: weg, neu = {"RT"}, ({"RT"} if (wert + 1) / 2 >= ZUG_AN else set())
    else: return
    frisch = neu - unten
    unten -= weg; unten |= neu
    for teil in frisch: ausloesen(teil, letzte)


def _lesen(pfad):
    """Liest Ereignisse, bis der Controller weg ist."""
    letzte, unten = [0.0], set()
    lebt = threading.Event(); lebt.set()
    with open(pfad, "rb", buffering=0) as f:
        with _L: STAND.update(verbunden=_name(pfad), achsen=[], taste=None, tasten=[], teile=[], zug_bewegt=False, gedrueckt=0, achse_bewegt=None, bewegt=0, akku=None)     # gezählt wird je Verbindung
        print(f"  Controller verbunden: {STAND['verbunden']}")
        threading.Thread(target=_antennen_lauf, args=(lebt,), daemon=True).start()
        threading.Thread(target=_arme_lauf, args=(lebt,), daemon=True).start()
        threading.Thread(target=_akku_lauf, args=(lebt, pfad), daemon=True).start()
        try:
            while True:
                roh = f.read(8)
                if len(roh) < 8: return
                _, wert, art, nr = struct.unpack("IhBB", roh)
                if art & 0x80: continue                              # Anfangszustand, kein Druck
                if art == 2:                                         # Knüppel/Achse: −1 … 1
                    w = round(wert / 32767.0, 2)
                    with _L:
                        a = STAND["achsen"]
                        while len(a) <= nr: a.append(0.0)
                        a[nr] = w
                        if nr in (ACHSEN_NR["RT"], ACHSEN_NR["LT"]): STAND["zug_bewegt"] = True
                        if abs(w) >= 0.8: STAND.update(achse_bewegt=nr, bewegt=STAND["bewegt"] + 1)     # zum Anlernen: welche Achse wurde zuletzt voll bewegt
                    _achse(nr, w, unten, letzte)
                    with _L: STAND["teile"] = sorted(unten)
                elif art == 1:                                       # Taste: 1 = gedrückt, 0 = losgelassen
                    teil = next((t for t, n in TASTEN_NR.items() if n == nr), None)
                    with _L:
                        nrn = set(STAND["tasten"]); (nrn.add if wert else nrn.discard)(nr); STAND["tasten"] = sorted(nrn)
                        if teil: (unten.add if wert else unten.discard)(teil)
                        STAND["teile"] = sorted(unten)
                        if wert == 1: STAND.update(taste=nr, taste_zeit=time.strftime("%H:%M:%S"), gedrueckt=STAND["gedrueckt"] + 1)
                    if wert == 1 and teil: ausloesen(teil, letzte)
        finally:
            lebt.clear()
            if ANTENNEN:
                try: ANTENNEN(None, None)
                except Exception as e: _melden("Antennen", e)


ABBRUCH_S = 5.0
_abbrueche = []


def _lauf():
    while True:
        start, pfade = time.monotonic(), []
        try:
            pfade = sorted(glob.glob(JS_MUSTER))
            if pfade: _lesen(pfade[0])
        except OSError as e:
            if STAND["verbunden"]: print("  Controller getrennt:", e.strerror or type(e).__name__)
        jetzt = time.monotonic()
        if pfade and jetzt - start < ABBRUCH_S: _abbrueche.append(jetzt)
        _abbrueche[:] = [t for t in _abbrueche if jetzt - t < 60]
        with _L: STAND.update(verbunden=None, achsen=[], tasten=[], teile=[], akku=None, abbrueche=len(_abbrueche))
        time.sleep(2.0)


_faden = []


def starten():
    """Den Lese-Faden starten (nur einmal: zwei Fäden würden sich die Ereignisse desselben Controllers teilen)."""
    if not _faden:
        _faden.append(threading.Thread(target=_lauf, daemon=True)); _faden[0].start()


def stand():
    with _L: return dict(STAND, achsen=list(STAND["achsen"]), tasten=list(STAND["tasten"]), teile=list(STAND["teile"]))


def lage():
    """Alles für die Seite „Controller“: Stand, jedes Teil mit Belegung und Nummer, Vorschläge, Gesten."""
    def nummer(t):
        k = t["teil"]
        if k in TASTEN_NR: return "Taste " + str(TASTEN_NR[k])
        return {"LS": f"Achse {ACHSEN_NR['LX']} und {ACHSEN_NR['LY']}", "RS": f"Achse {ACHSEN_NR['RX']} und {ACHSEN_NR['RY']}", "LT": f"Achse {ACHSEN_NR['LT']}", "RT": f"Achse {ACHSEN_NR['RT']}",
                "DU": f"Achse {ACHSEN_NR['KY']} (hoch)", "DD": f"Achse {ACHSEN_NR['KY']} (runter)", "DL": f"Achse {ACHSEN_NR['KX']} (links)", "DR": f"Achse {ACHSEN_NR['KX']} (rechts)"}[k]
    teile = []
    for t in TEILE:
        b = belegt(t["teil"])
        teile.append({"teil": t["teil"], "name": t["name"], "art": t["art"], "original": t["original"], "nummer": nummer(t), "fest": t.get("fest", ""),
                      "belegung": b, "text": t.get("fest") or beschreibung(b), "geaendert": t["teil"] in BELEGUNG})
    return {"stand": stand(), "teile": teile, "tasten": dict(TASTEN_NR), "achsen": dict(ACHSEN_NR), "vorschlaege": [list(v) for v in VORSCHLAEGE], "gesten": gesten(), "gestik": gestik_namen(),
            "musik": MUSIK_NAME, "angelernt": {"tasten": {k: v for k, v in TASTEN_NR.items() if TASTEN_VORGABE.get(k) != v}, "achsen": {k: v for k, v in ACHSEN_NR.items() if ACHSEN_VORGABE.get(k) != v}}}
