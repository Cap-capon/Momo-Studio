# Momo – digitaler Zwilling (Trainings-Werkzeug)

Stand: 24.11.2026 · Ordner `` · Grundlage: Open_Duck_Playground (Open Duck Mini v2, Apache 2.0)

Das Werkzeug baut Momo als Simulationsmodell (MuJoCo) nach. Es rechnet die Masse aller Teile, setzt sie zu einem Modell mit
26 Gelenken zusammen, prüft das Modell, filmt es und trainiert die Laufpolicy. Ein Befehl startet alles.

---

## 1. Was du brauchst

| Was | Wofür |
|---|---|
| Mac mit Apple-Chip (M1 … M4) | Modell bauen, prüfen, Videos, kurzer Probelauf |
| **Docker Desktop**, gestartet (Wal-Symbol oben in der Menüleiste) | Das Werkzeug läuft in einem Container. Auf dem Mac musst du sonst nichts installieren |
| Ordner `projekt/` (liegt bei) | alle Teile, Druckprofil, Gesten |
| Für das echte Training: Linux-Rechner mit NVIDIA-Grafikkarte, Docker und NVIDIA Container Toolkit | Training dauert Stunden, auf dem Mac geht das nicht (Docker auf dem Mac hat keine GPU) |

**Deine Eingaben:** Beim ersten Start kopiert das Skript `daten/` und `konfig.yaml` nach `eigene/daten/`. Ändere nur diese
Kopie. Wo hier `daten/…` oder `konfig.yaml` steht, ist sie gemeint. Updates mit `git pull` lassen sie in Ruhe. Andere Ordner legst du in
`mein_studio.env` fest, Vorlage: `mein_studio.beispiel.env`.

## 2. Starten (Mac)

1. **Terminal** öffnen (Spotlight: `cmd` + Leertaste, „Terminal“ tippen, Enter).
2. In den Ordner wechseln, dazu diese Zeile einfügen und Enter drücken:
   ```bash
   cd Momo-Studio
   ```
3. Starten:
   ```bash
   ./momo_zwilling.sh
   ```
4. Beim **ersten Mal** baut Docker das Werkzeug. Das dauert 10–20 Minuten und lädt ca. 3 GB, danach nicht mehr.
5. Danach läuft alles von selbst durch (ca. 5 Minuten): Massen → Modell → Prüfung → Videos.
6. Am Ende steht im Terminal **„Bestanden“** oder, welche Prüfung nicht bestanden ist.

## 3. Ergebnisse ansehen

Alles liegt in `ausgabe/` (im Finder öffnen):

| Datei | Inhalt |
|---|---|
| `pruefbericht.md` | Prüfungen mit ✅ / ⚠️ / ❌ |
| `momo_massen.yaml` | Masse, Schwerpunkt, Trägheit je Körper und je Teil, mit Quelle; Vergleich mit deinen Wiegewerten |
| `modell/momo.xml`, `modell/scene_flat_terrain.xml` | das MuJoCo-Modell (26 Gelenke) |
| `videos/stand.mp4` | Momo steht 4 s (Physik) |
| `videos/gesten.mp4` | alle Gesten aus `gesten.json` an Kopf, Antennen und Armen |
| `videos/policy.mp4` | nach `probelauf`/`training`: die trainierte Policy |
| `training/<Datum>/` | Checkpoints und `.onnx` (die Policy für die Runtime) |

Bedeutung im Prüfbericht: ✅ bestanden · ❌ nicht bestanden (Modell nicht verwenden, Grund steht daneben) · ⚠️ Hinweis, kein Fehler.

## 4. Die anderen Befehle

```bash
./momo_zwilling.sh pruefen      # nur prüfen
./momo_zwilling.sh video        # nur Videos
./momo_zwilling.sh bauen        # nur Massen + Modell
./momo_zwilling.sh probelauf    # kurzes Training auf dem Mac (ca. 5–15 min): zeigt, dass die Kette läuft
./momo_zwilling.sh umgebung     # Trainingsumgebung einmal starten (1 s Simulation)
./momo_zwilling.sh fusion       # Gegenprobe mit Fusion (siehe Abschnitt 7)
./momo_zwilling.sh image        # Werkzeug neu bauen (nur nötig, wenn docker/ geändert wurde)
./momo_zwilling.sh shell        # Kommandozeile im Container (für Fehlersuche)
./momo_zwilling.sh ansehen      # Momo im 3D-Fenster (siehe unten)
```

**3D-Fenster (`ansehen`):** öffnet den MuJoCo-Viewer direkt auf dem Mac (Docker kann dort keine Fenster zeigen). Beim
ersten Mal richtet es ein kleines Python-Umfeld in `.venv_ansicht/` ein (ca. 30 MB). Maus links = drehen, rechts =
verschieben, Rad = zoomen, Leertaste = Simulation an/aus. Rechts im Fenster unter „Control“ lässt sich jedes der 26 Gelenke
mit einem Schieberegler bewegen. Farben wie gedruckt: Filamentfarbe der Druckplatte (`konfig.yaml → materialien.*.farbe`),
Kaufteile fast schwarz, Hörner und Lager metallisch, einzelne Kaufteile mit `farbe:` in `daten/kaufteile.yaml`.

Der Probelauf trainiert absichtlich nur ein paar Tausend Schritte. Die Policy daraus läuft **nicht**, sie beweist nur, dass
Umgebung, Training, Speichern und ONNX-Export funktionieren.

## 5. Werte eintragen (das machst du, nicht der Rechner)

Alle Eingaben stehen in `daten/` und `konfig.yaml`. Nach jeder Änderung einfach wieder `./momo_zwilling.sh` starten.

### Wiegewerte → `daten/wiegen.yaml`
Je Wiegung die Masse in Gramm eintragen, z. B. für den fertigen Momo:
```yaml
W7: {name: "Momo komplett, betriebsbereit", masse_g: 5230.0, koerper: ["*"], abgleich: true}
```
Was zu einer Wiegung gehört, steht in derselben Zeile (`koerper`, `plus`, `minus`). Wenn du anders gewogen hast
(z. B. mit Kabel), dort anpassen oder mir sagen.

**So gleicht das Werkzeug ab:** Liegt die Rechnung höchstens 5 % neben der Waage, wird das Modell genau auf den Wiegewert
gebracht. Die Differenz landet vor allem auf den unsicheren Posten (Kabel, Schrauben, Schätzungen), kaum auf Servos und Akku.
Liegt sie weiter daneben, gleicht das Werkzeug **nicht** ab, sondern meldet es. Dann stimmt meist die Zuordnung nicht
(was lag auf der Waage?) oder ein Teil wurde anders gedruckt.

### Anders gedruckt → `daten/druck_abweichungen.yaml`
Standard ist das Druckprofil aus `druckpakete/export/Momo_alle_Teile.3mf` (Material, Wände, Infill je Teil).
Wenn ein Teil anders gedruckt wurde:
```yaml
teile:
  body_middle_bottom: {material: PETG-CF, waende: 4, infill: 0.20, bemerkung: "schwarz gedruckt, W9-Foto"}
```

### Kaufteile → `daten/kaufteile.yaml`
Masse je Stück mit Quelle. Wenn du ein Teil gewogen hast: `masse_g` eintragen, `art: messung`, `unsicherheit: 0.01`.

### Kopf → `konfig.yaml`
`kopf: v2` (neuer Druck, Standard) oder `v5_alt` (der gedruckte alte Kopf).

## 6. Echtes Training (GPU-Workstation)

Training braucht eine NVIDIA-Karte unter Linux (amd64). Docker und das NVIDIA Container Toolkit müssen
installiert sein.

1. **Auf dem Mac** zuerst `./momo_zwilling.sh` laufen lassen, bis „Bestanden“ dasteht. Das Training nimmt das Modell aus
   `ausgabe/modell/`.
2. **Ordner kopieren:** Für das Training reicht dieser Ordner (mit `ausgabe/modell/`), z. B.
   ```bash
   rsync -a --exclude ausgabe/training --exclude ausgabe/cache ./ benutzer@workstation:momo-studio/
   ```
3. **Freie Karte wählen:** `nvidia-smi` zeigt, welche Karte frei ist (wenig „Memory-Usage“). Läuft dort ein Sprachmodell
   (vLLM), belegt es meist alle Karten; dann für die Trainingszeit stoppen oder eine Karte freigeben. JAX nimmt sich sonst
   den Speicher und bricht ab.
4. **In `tmux` starten**, damit das Training weiterläuft, wenn die SSH-Verbindung abbricht:
   ```bash
   tmux new -s momo
   cd ~/momo-studio
   MOMO_GPU=device=0 ./momo_zwilling.sh training
   ```
   Beim ersten Mal baut es das CUDA-Image (einige GB Download), dann trainiert es 150 Mio. Schritte (Standard des
   Originals, auf einer A100 mehrere Stunden). Kürzer zum Testen: `MOMO_SCHRITTE=20000000`.
   Fenster verlassen: `Strg+B`, dann `D`. Wieder hinein: `tmux attach -t momo`.
5. **Fortschritt:** regelmäßig steht `STEP: … reward: …` im Terminal. Die Belohnung soll steigen und sich dann einpendeln.
6. **Ergebnis:** `ausgabe/training/<Datum>/` mit Checkpoints und `.onnx`. Den Ordner zurück auf den Mac kopieren und dort
   `./momo_zwilling.sh video` → `videos/policy.mp4` zeigt die neueste Policy in der Simulation.
7. **Erst danach am echten Momo**, am Ständer und mit Not-Aus in der Hand. Die `.onnx`
   läuft auf dem Rückenmark mit der Open_Duck_Mini_Runtime (gleiche 14 Gelenke, gleiche 101 Beobachtungswerte).

Solange die Servo-Messung (BAM) fehlt, trainiert das Werkzeug mit Startwerten für die Motoren. Das ist gut, um die Kette
zu testen; eine Policy für den echten Momo erst mit gemessenen Servowerten trainieren.

## 7. Gegenprobe mit Fusion

1. In Fusion „Momo – Gesamtbaugruppe“ öffnen.
2. Dienstprogramme → Skripte und Add-Ins → `06_fusion/zwilling_export.py` ausführen. Es schreibt
   `fusion_export/fusion_koerper.json` (ändert nichts am Modell).
3. `./momo_zwilling.sh fusion` → `ausgabe/fusion_abgleich.md`: jedes Teil des Zwillings mit seinem Fusion-Körper
   (Schwerpunkt ≤ 1 mm, Volumen ≤ 2 % = passt).

## 8. Was ehrlich noch fehlt (Stand 24.11.2026 abends)

| Was | Folge | Wie es reinkommt |
|---|---|---|
| Servomodelle aus BAM (STS3215 12 V, STS3032 5 V) | Aktuatoren sind **Startwerte** (Original 7,4 V hochgerechnet), im Modell markiert `STARTWERT_BIS_BAM` | Prüfstand messen (Checkliste Abschnitt 6), Werte in `konfig.yaml` → `aktuatoren` |
| Schwerpunkt des fertigen Momo gemessen | nur gerechnet (5,7 mm vor Fußmitte, 248 mm hoch) | Stift-Methode (Checkliste Abschnitt 3), in `wiegen.yaml` → `schwerpunkt` |
| Momo komplett mit Jetson (W7) | Masse über Körper + Kopf + Jetson zusammengesetzt (4,91 kg) | nach dem Einbau einmal wiegen |
| Referenzbewegung (Imitation) | stammt vom Original; Beine sind gleich, Momo ist aber schwerer | später mit dem Reference Motion Generator für Momo neu erzeugen |
| Sensoren VL53L1X, Kamera, Hindernis- und Greif-Szenen | noch nicht im Modell | nach dem ersten Lauftraining |

Masse ist seit 24.11. auf die Wiegungen abgeglichen (Arme, Kopf mit Hals und Kabeln, Körper, Akkupack, Jetson, Deckel).

## 9. Wenn etwas nicht geht

| Meldung | Lösung |
|---|---|
| `Docker läuft nicht` | Docker Desktop starten, warten bis der Wal ruhig ist, Befehl wiederholen |
| `permission denied: ./momo_zwilling.sh` | einmal `chmod +x momo_zwilling.sh` |
| `Fehlt: …Momo_alle_Teile.3mf` | Druckpakete neu erzeugen (`druckpakete/export_alle.py`) |
| `Volumen …: Netz … ≠ Druckprofil …` | STL und 3MF nicht auf demselben Stand: Druckpakete neu erzeugen |
| Training bricht mit `CUDA`/`GPU` ab | `nvidia-smi` prüfen, NVIDIA Container Toolkit installieren |
| Image-Bau scheitert beim Herunterladen | Internet prüfen, `./momo_zwilling.sh image` wiederholen |

## 10. Aufbau (für Entwickler)

```

  momo_zwilling.sh          Startbefehl (Docker)
  konfig.yaml               Material, Druckprofil, Aktuatoren, Abgleich
  daten/                    Eingaben: kaufteile, druckteile, druck_abweichungen, wiegen; Studio: studio_server.json,
                            gesten_studio.json, studio_welt.json, controller_belegung.json (legt das Studio an)
  momo_zwilling/            Python: teile, voxel, massen, koerper, modell, pruefen, video, fusion_abgleich, befehl
  momo_zwilling/studio/     Momo-Studio: server, sim, welt, bewegungen, steuerung, fern, daten; web/ (Oberfläche)
  playground_momo/momo/     Fork-Umgebung „momo“ für Open_Duck_Playground (joystick, randomize, runner)
  quelle_netze/             erzeugte Kaufteil-Netze der Arme (werkzeug/arm_kaufteile.py aus arme_v7.py)
  werkzeug/                 Hilfsskripte (Arm-Kaufteile, Original-Repos ohne Docker holen)
  docker/                   Dockerfile, requirements.txt (feste Versionen)
  ausgabe/                  ERZEUGT – nicht von Hand ändern
```

Andere Ordner, Ports und Docker-Namen: `mein_studio.beispiel.env` nach `mein_studio.env` kopieren und ausfüllen. Ohne diese Datei gilt
alles wie bisher.

Regeln: Eingaben nur in `daten/` und `konfig.yaml`. Alles in `ausgabe/` wird neu erzeugt. Die Policy steuert wie im
Original 14 Gelenke (Beine, Hals/Kopf) mit derselben Beobachtung (101 Werte), damit sie auf dem Rückenmark mit der
Open_Duck_Mini_Runtime läuft. Antennen und Arme fahren im Training zufällige Gesten aus `gesten.json`.

## 11. Momo-Studio (Browser)

Eine Oberfläche für alles, was oben per Befehl geht, dazu Steuern mit dem Xbox-Controller, Gesten-Editor, Gegenstände
und Training auf dem Windows-PC.

```bash
./momo_zwilling.sh studio
```
Öffnet nach etwa 15 s `http://localhost:8080` (Chrome oder Safari). Beenden mit Strg+C im Terminal. Beim ersten Start
nach dieser Änderung baut Docker das Image neu (neu: `openssh-client`, `rsync`), das dauert 10–20 min.
Docker Desktop braucht mindestens 6 GB Arbeitsspeicher (Einstellungen → Resources → Memory): Das Modell mit den feinen
Netzen belegt beim Laden gut 2 GB.

| Seite | Was man dort macht |
|---|---|
| Modell | Momo in 3D in Druckfarben, Gelenke per Regler, Gesten abspielen, Physik, Stehtest 3 s |
| Gesten | Gesten der Bibliothek ansehen, ändern, neue anlegen (Zeitleiste mit Keyframes, Regler je Gelenk in den Grenzen von `gesten.py`, Vorschau). Gespeichert wird in `daten/gesten_studio.json`; `gesten.json` bleibt unverändert |
| Steuern & Welt | Bühne mit Momo. „Los!“ weckt ihn (neuester Trainingsstand), „Vorführen“ lässt ihn von selbst laufen. Drei Modi für die Knüppel: Laufen · Kopf · Arme (Y am Controller, Tasten 1 2 3 oder antippen). Knüppel auch im Bild (Maus, Finger). Gesten-Leiste, Raum (Zimmer, Halle, Draußen, leerer Raum – nur das Bild), Gegenstände einsetzen, anklicken, schieben, drehen |
| Training | Server prüfen, Modell zum Server schicken, Training starten (auch ab letztem Zwischenstand), Lernkurve, Zwischenstand ansehen, anhalten, Ergebnisse holen nach `ausgabe/training_trainingsrechner/` |
| Prüfen & Daten | Prüfbericht als Ampel, Wiegungen Waage gegen Rechnung, Eingabedateien bearbeiten, „Bauen und prüfen“ |
| Servo-Einrichtung | Entwurf, noch ohne Verbindung zu Momo (offene Entscheidung E-4) |

**Xbox-Controller:** einmal in den macOS-Einstellungen unter Bluetooth koppeln (Xbox-Taste einschalten, dann die
Koppeltaste oben halten, bis die Xbox-Taste schnell blinkt). Im Studio eine Taste drücken, dann steht links
„Controller verbunden“. Linker Knüppel laufen (bis 0,15 m/s vor, 0,2 m/s seitwärts), rechter Knüppel drehen (bis 1 rad/s),
LT/RT Antennen; die übrigen Tasten wie am Gerät. Sätze und Musik zeigt die Simulation als Meldung.

**Gesicht:** Auf dem Display am Kopf zeichnet das Studio Momos Gesicht (Augen, Mund, Blinzeln). Jede Geste hat einen Ausdruck (froh, traurig, wütend, staunen, verliebt, zwinkern, müde, schlafen, denken, Angst, verlegen); bei einem Satz bewegt sich der Mund.

**Kopf und Arme:** Im Modus Kopf stellt das Studio die vier Kopfservos direkt (bis ±30° drehen, 18° hoch, 20° runter, ±12° neigen; beim Laufen ein Viertel davon), weil die Policy vom 25.11. Kopf-Befehlen nicht folgt. Im Modus Arme: je Knüppel ein Arm (hoch, zur Seite), LT/RT Ellbogen, LB/RB Hand auf. Y schaltet nur im Studio um; am Gerät ist Y „Musik aus“.

**Innenleben:** Akku, Jetson, Pi, Bus-Adapter und Stecker sind im Bild sichtbar (`sichtbar: true` in `daten/kaufteile.yaml`); nach der Änderung einmal „Bauen und prüfen“.

**Laufen:** Die Policy läuft im Studio auf CPU-MuJoCo Schritt für Schritt wie in der Trainingsumgebung (101 Beobachtungen,
20 ms), aber ohne Rauschen und Schubser. Ein Probelauf steht nur; laufen lernt Momo im echten Training.

**Gegenstände** sind feste Hindernisse (`daten/studio_welt.json` → `ausgabe/modell/scene_studio.xml`). Liegt etwas in der
Welt, bekommen Rumpf und Kopf je einen Stoßquader, damit Momo gegen eine Kiste stößt. Die Laufpolicy sieht nichts und hat
nur ebenen Boden geübt: Berichtigt 25.11. 18:45: Die frühere Angabe „fällt schon an 1 cm Stufe und 4° Rampe“ kam zum Teil von einem Fehler im Studio (Fußkontakt auf dem Boden wurde nie gemeldet, `sim.py`). Nach der Korrektur: Rampe 4°/8°, Stufe 2 cm und Kiste ohne Sturz, an Kanten (Stufe 1 cm, Pfosten) bleibt sie hängen und fällt gelegentlich. Sicher wird das erst mit dem Lernplan (Abschnitt 12).

**Training per SSH:** Server stehen in `daten/studio_server.json` (Vorgabe: `trainingsrechner`). Das Studio nutzt die SSH-Schlüssel
des Macs (`~/.ssh`, nur lesend eingehängt) und den Eintrag `Host trainingsrechner` in `~/.ssh/config`. Einrichtung des PCs:

Ohne Docker, zum Entwickeln: `MOMO_PROJEKT=… python -m momo_zwilling.studio.server 8080` mit einer Umgebung nach
`docker/lock_cpu_*.txt`. Der frühere Entwurf `studio_entwurf/sim.py` ist durch `momo_zwilling/studio/sim.py` ersetzt.

## 12. Lernplan (Trainingskette)

Momo lernt in Stufen. Der Plan steht in `daten/training_stufen.yaml`: je Stufe die Schritte, der Boden (Höhenfeld), die
Einstellungen der Trainingsumgebung und die Prüfung. Jede Stufe setzt auf dem Zwischenstand der letzten bestandenen Stufe
auf; Stufe 1 ist das erste Training auf ebenem Boden (neuester Lauf unter `ausgabe/training*/`).

```bash
./momo_zwilling.sh kette            # auf dem Trainingsrechner: alle offenen Stufen der Reihe nach
./momo_zwilling.sh kette 4 6        # nur Stufe 4 bis 6
./momo_zwilling.sh kette pruefen 4  # Stufe 4 noch einmal prüfen, ohne Training
```
Im Studio: Seite Training → „Lernplan starten“ (kopiert das Modell auf den Server und startet dort die tmux-Sitzung
`momo-studio-kette`, Protokoll `ausgabe/kette.log`). „Gelerntes auf den Mac holen“ legt die Ergebnisse nach
`ausgabe/training_kette/`; sie erscheinen auf der Seite Momo als Trainingsstand.

| Stufe | Momo lernt | Boden |
|---|---|---|
| 2 | Kopf folgt dem Befehl (neue Belohnung `tracking_head`) | eben |
| 3 | Schubser bis 2,0, schnellere Gesten | eben |
| 4 | Unebenheiten bis 1 cm | Höhenfeld |
| 5 | Stufen bis 2 cm, Schwellen 1,5 cm | Höhenfeld |
| 6 | Rampen 4° und 8° | Höhenfeld |
| 7 | Reibung 0,2 … 1,4 | Höhenfeld |
| 8 | bis 150 g je Hand | Höhenfeld |
| 9 | Aufstehen nach einem Sturz | gesperrt: eigene Policy, nicht gebaut |
| 10 | Härtung für den echten Momo | gesperrt: braucht die BAM-Messung |

**Boden:** `playground_momo/momo/gelaende.py` ersetzt den ebenen Boden durch ein Höhenfeld (10 × 10 m, Raster 2,5 cm,
Geom heißt weiter `floor` wie im Original). Die Mitte (Radius 0,45 m) ist eben, dort startet Momo; die vier Viertel tragen je
eine Art Gelände, damit eine Stufe Früheres nicht verlernt.

**Prüfung** (`momo_zwilling/kette.py`, CPU-MuJoCo wie im Studio, 10 s je Fall): stehen, vor, zurück, seitwärts, drehen,
auf Gelände in jedes Viertel einmal; Kopfbefehl nur als Befehl (nicht direkt an die Servos), Abweichung nach 3 s. Bestanden,
wenn Stürze, Weg und Kopfabweichung die Grenzen der Stufe einhalten. Fällt eine Stufe durch, hält die Kette an.
Stand: `ausgabe/kette/stand.json`.

Ehrlich: Die Stufen sind in der Cloud nur als Probelauf geprüft (Umgebung baut, Training läuft an, Prüfung rechnet). Ob Momo
eine Stufe wirklich lernt, zeigt erst der Lauf auf der 4090; Schritte und Grenzen im Plan sind Startwerte.

