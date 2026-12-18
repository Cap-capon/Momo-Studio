"""Momo-Studio-App (Unreal): alle Texte der Oberfläche auf Deutsch und Englisch, an einer Stelle.

zwei Sprachen (Deutsch, Englisch), weitere über öffentliche GitHub-Issues.
Ton: einfach, freundlich, kindgerecht, alltagsnahe Namen statt Technik. Knöpfe kurz (Deutsch ist länger: Platz lassen).

  python -m momo_zwilling.studio.app_texte <zielordner>
erzeugt
  ST_Momo.csv        Unreal String Table (Key,SourceString,Comment), Quelle Englisch → in Unreal importieren (/Game/Momo/UI/ST_Momo)
  de/ST_Momo.po      deutsche Übersetzung im PO-Format des Localization Dashboards (msgctxt "<Namensraum>,<Key>")
  momo_texte.csv     Übersicht für Übersetzer (Schlüssel;Deutsch;English;Hinweis), Vorlage für Issues mit neuen Sprachen
Platzhalter in geschweiften Klammern ({name}, {zahl}) sind FText::Format-Argumente und bleiben unübersetzt.
"""
import csv
import os
import sys

NAMENSRAUM = "ST_Momo"          # String-Table-ID; bei anderer Ablage in Unreal hier anpassen (msgctxt der .po-Datei)

# (Schlüssel, Deutsch, Englisch, Hinweis)
T = [
    # ---- Hauptmenü und Bereiche
    ("Menu.Momo", "Momo", "Momo", "Hauptbereich: Momo laufen lassen"),
    ("Menu.Gestures", "Gesten", "Gestures", ""),
    ("Menu.Training", "Training", "Training", ""),
    ("Menu.Builder", "Eigenes Training", "My training", "Baukasten"),
    ("Menu.Objects", "Gegenstände", "Objects", ""),
    ("Menu.Rooms", "Orte", "Places", "Zimmer, Haus, Trainingsraum, Draußen"),
    ("Menu.Settings", "Einstellungen", "Settings", ""),
    ("Menu.Workshop", "Werkstatt", "Workshop", "Gelenke, Prüfen, Servos (für Fortgeschrittene)"),
    ("Menu.Help", "Hilfe", "Help", ""),
    ("Menu.Quit", "Beenden", "Quit", ""),
    ("Menu.Pause", "Pause", "Pause", ""),
    ("Menu.Resume", "Weiter", "Resume", ""),
    ("Menu.Back", "Zurück", "Back", ""),

    # ---- Momo steuern
    ("Momo.Start", "Los!", "Go!", "Momo aufwecken und laufen lassen"),
    ("Momo.Stop", "Stopp", "Stop", ""),
    ("Momo.WakingUp", "Momo wacht auf …", "Momo is waking up …", ""),
    ("Momo.Waiting", "Momo wartet", "Momo is waiting", ""),
    ("Momo.Awake", "Momo ist wach", "Momo is awake", ""),
    ("Momo.Demo", "Momo führt vor", "Momo is showing off", ""),
    ("Momo.StandUp", "Aufstellen", "Stand up", "Momo nach Sturz wieder hinstellen"),
    ("Momo.SelfStandUp", "Selbst aufstehen", "Get up by himself", ""),
    ("Momo.Stand", "Stehen", "Stand", ""),
    ("Momo.Sit", "Sitzen", "Sit", ""),
    ("Momo.Lie", "Liegen", "Lie down", ""),
    ("Momo.PushBall", "Ball schieben", "Push the ball", ""),
    ("Momo.More", "Mehr", "More", ""),
    ("Momo.Less", "Weniger", "Less", ""),
    ("Momo.Fell", "Hoppla, Momo ist umgefallen.", "Oops, Momo fell over.", ""),
    ("Momo.NeedsStage", "Das kann Momo ab Stufe {stufe}.", "Momo can do this from stage {stufe}.", ""),
    ("Momo.NotTrained", "Noch nicht trainiert", "Not trained yet", "Gegenstand außerhalb des trainierten Bereichs"),
    ("Momo.SendToRobot", "Auf Momo übertragen", "Send to Momo", "Policy auf den echten Roboter"),
    ("Momo.Eyes", "Momos Augen", "Momo's eyes", "Bild der Kopfkamera"),
    ("Momo.EyesPhoto", "Foto speichern", "Save photo", ""),

    # ---- Kamera
    ("Camera.Follow", "Kamera folgt Momo", "Camera follows Momo", ""),
    ("Camera.Home", "Zurück zu Momo", "Back to Momo", ""),
    ("Camera.Face", "Ins Gesicht schauen", "Look at his face", ""),
    ("Camera.Free", "Frei umschauen", "Look around", ""),

    # ---- Controller / Hilfe beim Laufen
    ("Pad.Connected", "Controller verbunden", "Controller connected", ""),
    ("Pad.None", "Kein Controller", "No controller", ""),
    ("Pad.Hint", "Links laufen, rechts drehen. A B X Y: Gesten. Menü: Pause.",
     "Left stick walks, right stick turns. A B X Y: gestures. Menu: pause.", "kurz, wird nach ein paar Sekunden ausgeblendet"),
    ("Pad.HintKeyboard", "Tastatur: W A S D laufen, Pfeile drehen, 1–4 Gesten.", "Keyboard: W A S D walk, arrows turn, 1–4 gestures.", ""),
    ("Pad.ShowButtons", "Knöpfe zeigen", "Show buttons", ""),
    ("Pad.HideButtons", "Knöpfe ausblenden", "Hide buttons", ""),
    ("Pad.HeadOnly", "Nur Kopf drehen", "Turn head only", ""),
    ("Pad.Arms", "Arme", "Arms", ""),
    ("Pad.Hands", "Hände", "Hands", ""),

    # ---- Orte
    ("Room.Empty", "Leerer Raum", "Empty room", ""),
    ("Room.Room", "Zimmer", "Room", ""),
    ("Room.House", "Haus", "House", "Modern House, mehrere Räume"),
    ("Room.Hall", "Trainingsraum", "Training room", ""),
    ("Room.Outside", "Draußen", "Outside", ""),
    ("Room.TimeOfDay", "Tageszeit", "Time of day", ""),
    ("Weather.Title", "Wetter", "Weather", ""),
    ("Weather.Sun", "Sonne", "Sunny", ""),
    ("Weather.Clouds", "Wolken", "Cloudy", ""),
    ("Weather.Rain", "Regen", "Rain", ""),

    # ---- Gegenstände (Schlüssel = welt.ARTEN)
    ("Obj.kiste", "Kiste", "Box", ""),
    ("Obj.stufe", "Stufe", "Step", ""),
    ("Obj.rampe", "Rampe", "Ramp", ""),
    ("Obj.ball", "Ball", "Ball", ""),
    ("Obj.stange", "Stange", "Pole", ""),
    ("Obj.schwelle", "Türschwelle", "Door sill", ""),
    ("Obj.teppich", "Teppich", "Rug", ""),
    ("Obj.kabel", "Kabel", "Cable", ""),
    ("Obj.spielzeug", "Spielzeugauto", "Toy car", ""),
    ("Obj.bauklotz", "Bauklotz", "Building block", ""),
    ("Obj.kissen", "Kissen", "Cushion", ""),
    ("Obj.stuhl", "Stuhl", "Chair", ""),
    ("Obj.tisch", "Tisch", "Table", ""),
    ("Obj.schrank", "Schrank", "Cupboard", ""),
    ("Obj.wand", "Wand", "Wall", ""),
    ("Obj.spiegel", "Spiegel", "Mirror", ""),
    ("Obj.glas", "Glastür", "Glass door", ""),
    ("Obj.rasen", "Rasen", "Lawn", ""),
    ("Obj.weg", "Weg", "Path", ""),
    ("Obj.pfuetze", "Pfütze", "Puddle", ""),
    ("Obj.absatz", "Absatz", "Ledge", "kleine Kante draußen"),
    ("Obj.bank", "Parkbank", "Park bench", ""),
    ("Obj.baum", "Baum", "Tree", ""),
    ("Obj.kuscheltier", "Kuscheltier", "Cuddly toy", ""),
    ("Obj.becher", "Becher", "Cup", ""),
    ("Obj.stift", "Stift", "Pen", ""),
    ("Obj.schaumwuerfel", "Schaumstoffwürfel", "Foam cube", ""),
    ("Obj.ring", "Stapelring", "Stacking ring", ""),
    ("Obj.kegel", "Kegel", "Skittle", "wie beim Kegeln"),
    ("Obj.wuerfel_gross", "Großer Schaumwürfel", "Big foam cube", ""),
    ("Obj.huegel", "Hügel", "Hill", ""),
    ("Obj.kies", "Kies", "Gravel", ""),
    ("Obj.Add", "Hinstellen", "Place", ""),
    ("Gelenke.Echt", "Echter Momo", "Real Momo", "Karte auf der Seite Gelenke"),
    ("Gelenke.Holen", "Vom Momo holen", "Get from Momo", "Gelenk-Datei vom Roboter holen"),
    ("Gelenke.Einrichten", "Gelenke einrichten", "Set up joints", "öffnet die Seite im Dashboard des Roboters"),
    ("Gelenke.SpiegelAus", "Mitzeigen beenden", "Stop mirroring", ""),
    ("Gelenke.Erklaerung", "Nach dem Einrichten die Gelenke hier holen. Dann bewegt sich der Zwilling nur so weit wie Momo selbst.",
     "After setting up, get the joints here. Then the twin only moves as far as the real Momo can.", ""),
    ("Gelenke.Stand", "{fertig} von {alle} Gelenken eingerichtet", "{fertig} of {alle} joints set up", ""),
    ("Gelenke.NichtEingerichtet", "Auf Momo sind die Gelenke noch nicht eingerichtet.", "Momo's joints are not set up yet.", ""),
    ("Gelenke.KeineWerte", "Keine Werte von Momo. Ist die Seite „Gelenke einrichten“ im Dashboard offen?",
     "No values from Momo. Is the “Set up joints” page open in the dashboard?", ""),
    ("Obj.Remove", "Wegnehmen", "Remove", ""),
    ("Obj.Size", "Größe", "Size", ""),
    ("Obj.Weight", "wiegt {gramm} g", "weighs {gramm} g", ""),
    ("Obj.CanCarry", "Momo kann es tragen, sobald die Stufe „Tragen“ geschafft ist.",
     "Momo can carry it once he has passed the \"Carry\" stage.", ""),
    ("Obj.TooHeavy", "Zu schwer für Momos Hand.", "Too heavy for Momo's hand.", ""),
    ("Obj.Pickable", "Zum Aufheben", "Can be picked up", "Gruppe greifbar"),
    ("Obj.SeeOnly", "Nur zum Anschauen", "Just to look at", "Tiere, Blumen: ohne Berührung"),
    ("Obj.Limit", "Höchstens {zahl} Gegenstände.", "At most {zahl} objects.", ""),

    # ---- Gesten (eingebaute; eigene Gesten behalten den Namen des Nutzers)
    ("Gesture.Begruessen", "Begrüßen", "Say hello", ""),
    ("Gesture.Zustimmen", "Zustimmen", "Nod yes", ""),
    ("Gesture.Ablehnen", "Ablehnen", "Shake no", ""),
    ("Gesture.Fragen", "Fragen", "Ask", ""),
    ("Gesture.Nachdenken", "Nachdenken", "Think", ""),
    ("Gesture.Freuen", "Freuen", "Be happy", ""),
    ("Gesture.Stolz", "Stolz", "Proud", ""),
    ("Gesture.Traurig", "Traurig", "Sad", ""),
    ("Gesture.Wuetend", "Wütend (gespielt)", "Angry (pretend)", ""),
    ("Gesture.Erschrecken", "Erschrecken", "Startled", ""),
    ("Gesture.Angst", "Angst", "Scared", ""),
    ("Gesture.Verlegen", "Verlegen", "Shy", ""),
    ("Gesture.Verliebt", "Verliebt", "In love", ""),
    ("Gesture.Zwinkern", "Zwinkern", "Wink", ""),
    ("Gesture.Gaehnen", "Gähnen", "Yawn", ""),
    ("Gesture.Einschlafen", "Einschlafen", "Fall asleep", ""),
    ("Gesture.Umschauen", "Umschauen", "Look around", ""),
    ("Gesture.WinkenRechts", "Winken rechts", "Wave right", ""),
    ("Gesture.WinkenLinks", "Winken links", "Wave left", ""),
    ("Gesture.Zeigen", "Zeigen", "Point", ""),
    ("Gesture.ArmeHoch", "Arme hoch", "Arms up", ""),
    ("Gesture.Schulterzucken", "Schulterzucken", "Shrug", ""),
    ("Gesture.HaendeOeffnen", "Hände öffnen", "Open hands", ""),
    ("Gesture.Annehmen", "Annehmen und zurückgeben", "Take and give back", ""),
    ("Gesture.Handgelenk", "Handgelenk drehen", "Turn wrist", ""),
    ("Gesture.Wippen", "Wippen", "Bounce", ""),
    ("Gesture.Verbeugen", "Verbeugen", "Bow", ""),
    ("Gesture.New", "Neue Geste", "New gesture", ""),
    ("Gesture.Record", "Aufnehmen", "Record", ""),
    ("Gesture.Play", "Abspielen", "Play", ""),
    ("Gesture.Save", "Speichern", "Save", ""),
    ("Gesture.Delete", "Löschen", "Delete", ""),

    # ---- Training
    ("Train.Title", "Momo lernt", "Momo is learning", ""),
    ("Train.WhatLearned", "Was Momo gelernt hat", "What Momo has learned", ""),
    ("Train.Stage", "Stufe {nr}", "Stage {nr}", ""),
    ("Train.Passed", "Geschafft", "Passed", ""),
    ("Train.Running", "Läuft gerade", "Running", ""),
    ("Train.Queued", "Wartet", "Waiting", ""),
    ("Train.Start", "Training starten", "Start training", ""),
    ("Train.Stop", "Training anhalten", "Stop training", ""),
    ("Train.Continue", "Weiter trainieren", "Continue training", ""),
    ("Train.Progress", "Fortschritt", "Progress", ""),
    ("Train.Duration", "Dauert etwa {stunden} Stunden", "Takes about {stunden} hours", ""),
    ("Train.Size", "Trainingsgröße", "Training size", ""),
    ("Train.Size.keins", "Hier nicht möglich", "Not possible here", "kein NVIDIA-Grafikkarte"),
    ("Train.Size.klein", "Klein", "Small", ""),
    ("Train.Size.mittel", "Mittel", "Medium", ""),
    ("Train.Size.gross", "Groß", "Large", ""),
    ("Train.Size.sehr_gross", "Sehr groß", "Very large", ""),
    ("Train.NoGpu", "Dieser Rechner hat keine passende Grafikkarte. Verbinde einen Trainingsrechner.",
     "This computer has no suitable graphics card. Connect a training computer.", ""),
    ("Train.Blocked.Running", "Es läuft schon ein Training.", "A training is already running.", ""),
    ("Train.Blocked.Unreal", "Momo Studio ist auf dem Trainingsrechner offen. Erst schließen, dann trainieren.",
     "Momo Studio is open on the training computer. Close it first, then train.", "Unreal und Training nie gleichzeitig"),
    ("Train.Watch", "Zuschauen", "Watch", "Zwischenstand vorführen"),

    # ---- Baukasten (eigenes Training)
    ("Builder.Title", "Eigenes Training bauen", "Build your own training", ""),
    ("Builder.Name", "Name", "Name", ""),
    ("Builder.Ground", "Boden", "Ground", ""),
    ("Builder.Quarter", "Viertel", "Quarter", "Boden ist in vier Viertel geteilt"),
    ("Builder.Flat", "Eben", "Flat", ""),
    ("Builder.Bumpy", "Uneben", "Bumpy", ""),
    ("Builder.Hills", "Hügel", "Hills", ""),
    ("Builder.Ramps", "Rampen", "Ramps", ""),
    ("Builder.Steps", "Stufen", "Steps", ""),
    ("Builder.Sills", "Schwellen", "Sills", ""),
    ("Builder.Stairs", "Treppe", "Stairs", ""),
    ("Builder.Speed", "Tempo", "Speed", ""),
    ("Builder.Pushes", "Schubser", "Pushes", ""),
    ("Builder.Push.aus", "Keine", "None", ""),
    ("Builder.Push.leicht", "Leicht", "Gentle", ""),
    ("Builder.Push.normal", "Normal", "Normal", ""),
    ("Builder.Slippery", "Rutschig", "Slippery", "Reibung"),
    ("Builder.Soft", "Weich", "Soft", ""),
    ("Builder.Test", "Prüfung", "Test", ""),
    ("Builder.MaxFalls", "Höchstens {zahl} Stürze", "At most {zahl} falls", ""),
    ("Builder.Locked", "Gesperrt, damit Momo sich nicht verletzt.", "Locked so Momo doesn't get hurt.", "Sicherheitsgrenzen"),
    ("Builder.StartFrom", "Starten von", "Start from", ""),
    ("Builder.Save", "Speichern", "Save", ""),
    ("Builder.Delete", "Löschen", "Delete", ""),
    ("Builder.Run", "Trainieren", "Train it", ""),

    # ---- Einstellungen
    ("Set.Language", "Sprache", "Language", ""),
    ("Set.Language.de", "Deutsch", "Deutsch", "Name der Sprache in ihr selbst"),
    ("Set.Language.en", "English", "English", ""),
    ("Set.Graphics", "Grafik", "Graphics", ""),
    ("Set.Graphics.auto", "Automatisch", "Automatic", ""),
    ("Set.Graphics.niedrig", "Niedrig", "Low", ""),
    ("Set.Graphics.mittel", "Mittel", "Medium", ""),
    ("Set.Graphics.hoch", "Hoch", "High", ""),
    ("Set.Graphics.episch", "Sehr hoch", "Epic", ""),
    ("Set.Graphics.Detected", "Erkannt: {stufe}", "Detected: {stufe}", ""),
    ("Set.Controls", "Steuerung", "Controls", ""),
    ("Set.SwapSticks", "Knüppel tauschen", "Swap sticks", ""),
    ("Set.Sensitivity", "Empfindlichkeit", "Sensitivity", ""),
    ("Set.Hints", "Hinweise zeigen", "Show hints", ""),
    ("Set.MyMomo", "Mein Momo", "My Momo", ""),
    ("Set.TrainingPc", "Trainingsrechner", "Training computer", ""),
    ("Set.ThisComputer", "Dieser Rechner", "This computer", ""),
    ("Set.Gpu", "Grafikkarte", "Graphics card", ""),
    ("Set.Memory", "Arbeitsspeicher", "Memory", ""),
    ("Set.Version", "Version {version}", "Version {version}", ""),
    ("Set.Translate", "Fehler gefunden oder neue Sprache? Schreib uns auf GitHub.",
     "Found a mistake or want a new language? Tell us on GitHub.", "Link auf Issues"),

    # ---- Erststart-Assistent
    ("Setup.Welcome", "Hallo! Ich bin Momo Studio.", "Hi! I'm Momo Studio.", ""),
    ("Setup.Intro", "Hier trainierst du Momo. Was er hier lernt, kann der echte Momo danach auch.",
     "This is where you train Momo. What he learns here, the real Momo can do too.", ""),
    ("Setup.ChooseLanguage", "Welche Sprache möchtest du?", "Which language would you like?", ""),
    ("Setup.FindMomo", "Momo finden", "Find Momo", ""),
    ("Setup.Searching", "Ich suche Momo in deinem Netz …", "Looking for Momo on your network …", ""),
    ("Setup.Found", "Gefunden: {name}", "Found: {name}", ""),
    ("Setup.NotFound", "Ich finde Momo nicht. Ist er eingeschaltet und im selben WLAN?",
     "I can't find Momo. Is he switched on and on the same Wi-Fi?", ""),
    ("Setup.EnterAddress", "Adresse selbst eingeben", "Enter address yourself", ""),
    ("Setup.Address", "Adresse", "Address", "z. B. momo.local"),
    ("Setup.User", "Benutzer", "User", ""),
    ("Setup.Password", "Momos Passwort", "Momo's password", ""),
    ("Setup.PasswordNote", "Ich brauche es nur einmal und speichere es nicht.", "I only need it once and won't save it.", ""),
    ("Setup.HowConnect", "Wie willst du dich verbinden?", "How do you want to connect?", ""),
    ("Setup.Ssh", "Zuhause (selbes WLAN)", "At home (same Wi-Fi)", "SSH-Schlüssel"),
    ("Setup.SshText", "Am einfachsten. Ich lege einen Schlüssel auf Momo ab, danach geht es ohne Passwort.",
     "Easiest. I put a key on Momo, after that no password is needed.", ""),
    ("Setup.Tailscale", "Von überall (Tailscale)", "From anywhere (Tailscale)", ""),
    ("Setup.TailscaleText", "Tailscale verbindet deinen Rechner und Momo sicher, auch unterwegs oder in der Schule. Das Konto ist kostenlos.",
     "Tailscale connects your computer and Momo safely, even on the go or at school. The account is free.", ""),
    ("Setup.TailscaleInstall", "Tailscale installieren", "Install Tailscale", ""),
    ("Setup.TailscaleLogin", "Bei Tailscale anmelden", "Sign in to Tailscale", ""),
    ("Setup.TailscaleMomo", "Momo bei Tailscale anmelden", "Sign Momo in to Tailscale", ""),
    ("Setup.Fingerprint", "Zum ersten Mal verbunden. Stimmt dieser Fingerabdruck mit dem auf Momos Bildschirm überein?",
     "First time connecting. Does this fingerprint match the one on Momo's screen?", "Sicherheit"),
    ("Setup.FingerprintYes", "Ja, stimmt", "Yes, it matches", ""),
    ("Setup.FingerprintNo", "Nein, abbrechen", "No, cancel", ""),
    ("Setup.Changed", "Achtung: Dieses Gerät meldet sich anders als beim letzten Mal. Ich habe abgebrochen.",
     "Warning: this device looks different from last time. I stopped.", ""),
    ("Setup.WrongPassword", "Benutzer oder Passwort stimmen nicht.", "User or password is wrong.", ""),
    ("Setup.NoAnswer", "Momo antwortet nicht. Ist er eingeschaltet und im selben Netz?",
     "Momo isn't answering. Is he switched on and on the same network?", ""),
    ("Setup.Testing", "Ich prüfe die Verbindung …", "Checking the connection …", ""),
    ("Setup.Connected", "Verbunden mit {name}!", "Connected to {name}!", ""),
    ("Setup.Harden", "Nur noch mit Schlüssel erlauben", "Allow key only", "Passwort-Login abschalten"),
    ("Setup.HardenText", "Sicherer: Danach kommt niemand mehr nur mit dem Passwort auf Momo.",
     "Safer: after this, nobody can get onto Momo with just the password.", ""),
    ("Setup.Hardened", "Erledigt. Momo nimmt nur noch deinen Schlüssel an.", "Done. Momo only accepts your key now.", ""),
    ("Setup.TrainingPcAsk", "Hast du einen Rechner mit starker NVIDIA-Grafikkarte zum Trainieren?",
     "Do you have a computer with a strong NVIDIA graphics card for training?", ""),
    ("Setup.Later", "Später", "Later", ""),
    ("Setup.Next", "Weiter", "Next", ""),
    ("Setup.Done", "Fertig", "Done", ""),
    ("Setup.WithoutMomo", "Momo Studio geht auch ohne Momo. Nur „Auf Momo übertragen“ braucht die Verbindung.",
     "Momo Studio works without Momo too. Only \"Send to Momo\" needs the connection.", ""),

    # ---- Allgemein
    ("Common.Ok", "OK", "OK", ""),
    ("Common.Cancel", "Abbrechen", "Cancel", ""),
    ("Common.Yes", "Ja", "Yes", ""),
    ("Common.No", "Nein", "No", ""),
    ("Common.Close", "Schließen", "Close", ""),
    ("Common.Loading", "Lädt …", "Loading …", ""),
    ("Common.Error", "Da ist etwas schiefgegangen.", "Something went wrong.", ""),
    ("Common.ServiceDown", "Der Momo-Dienst antwortet nicht. Ich starte ihn neu …", "The Momo service isn't answering. Restarting it …", ""),
    ("Common.Unsigned", "Diese Alpha-Version ist nicht signiert. Dein System warnt deshalb beim ersten Start.",
     "This alpha version is not signed. Your system will warn you on first start.", ""),
]


def pruefen():
    schl = [t[0] for t in T]
    doppelt = {k for k in schl if schl.count(k) > 1}
    if doppelt:
        raise ValueError(f"doppelte Schlüssel: {sorted(doppelt)}")
    import re
    for k, de, en, _ in T:
        if set(re.findall(r"\{(\w+)\}", de)) != set(re.findall(r"\{(\w+)\}", en)):
            raise ValueError(f"Platzhalter passen nicht: {k}")


def _po(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def schreiben(ziel):
    pruefen()
    os.makedirs(os.path.join(ziel, "de"), exist_ok=True)
    with open(os.path.join(ziel, "ST_Momo.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["Key", "SourceString", "Comment"])
        for k, de, en, h in T:
            w.writerow([k, en, h])
    with open(os.path.join(ziel, "de", "ST_Momo.po"), "w", encoding="utf-8") as f:
        f.write('msgid ""\nmsgstr ""\n"Language: de\\n"\n"MIME-Version: 1.0\\n"\n"Content-Type: text/plain; charset=UTF-8\\n"\n"Content-Transfer-Encoding: 8bit\\n"\n\n')
        for k, de, en, h in T:
            if h:
                f.write(f"#. {h}\n")
            f.write(f"msgctxt {_po(NAMENSRAUM + ',' + k)}\nmsgid {_po(en)}\nmsgstr {_po(de)}\n\n")
    with open(os.path.join(ziel, "momo_texte.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Schlüssel", "Deutsch", "English", "Hinweis"])
        w.writerows(T)
    return len(T)


if __name__ == "__main__":
    print(schreiben(sys.argv[1] if len(sys.argv) > 1 else "app_texte"), "Texte")
