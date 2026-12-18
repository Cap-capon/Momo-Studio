# Momo-Studio

**Deutsch** · [English](#english) (English version below)

Momo Studio ist das Werkzeug zum Momo-Roboter auf Basis von [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini):
Es baut Momo als MuJoCo-Modell nach (Massen aus Druckprofil und Kaufteilen, 26 Gelenke), prüft das Modell, filmt es und
trainiert die Laufpolicy. Im Browser zeigt das Studio Momo in 3D mit Gesten, Physik, Policy-Wiedergabe, Gegenständen,
Xbox-Controller und der Steuerung des Trainings auf einem eigenen NVIDIA-Rechner per SSH.

<p align="center">
  <img src="bilder/studio_zimmer.jpg" alt="Momo im Studio, Zimmer / Momo in the studio, room" width="48%">
  <img src="bilder/studio_draussen.jpg" alt="Momo im Studio, draußen / Momo in the studio, outdoors" width="48%">
  <img src="bilder/studio_rampe.jpg" alt="Momo im Studio vor einer Rampe / Momo in the studio at a ramp" width="48%">
  <img src="bilder/simulation_mujoco.jpg" alt="Momo als MuJoCo-Modell / Momo as a MuJoCo model" width="48%">
</p>

Studio und Training werden laufend weiterentwickelt. Gehirn-Software mit Dashboard, Aufbauanleitung DE/EN und Teileliste: [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard). Das Projekt im Überblick steht unten, alles Weitere in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware).

## Was du bekommst

- **Digitaler Zwilling:** Momo als MuJoCo-Modell mit 26 Gelenken. Die Massen kommen aus dem Druckprofil und den Kaufteilen
  und sind mit der Waage abgeglichen. Dazu Prüfbericht und Videos.
- **Studio im Browser:** Momo in 3D mit Gesten und Physik, eigene Welten aus einem Baukasten (Rampen, Stufen, Bälle, Räume,
  Gelände), Wiedergabe trainierter Laufpolicies, Steuerung mit dem Xbox-Controller.
- **Training:** Trainingsumgebung (Fork von Open_Duck_Playground) mit Stufenplan vom ebenen Boden bis zum Gelände; Start und
  Überwachung auf einem eigenen NVIDIA-Rechner per SSH.
- **Teile und Gesten** in `projekt/`, damit das Studio ohne den Rest des Projekts läuft.

Voraussetzungen: Docker auf einem Mac mit Apple-Chip oder unter Linux. Für das Training ein Linux-Rechner (oder Windows mit
WSL2) mit NVIDIA-Karte; wir trainieren auf einer RTX 4090 mit 24 GB. Oberfläche und Code-Kommentare sind Deutsch.

**Stand:** in Entwicklung. Eine fertig trainierte Laufpolicy für Momo ist noch nicht dabei. Die Trainingssteuerung haben wir bisher
nur mit unserem eigenen Rechner benutzt. Die Desktop-App des Studios ist noch nicht veröffentlicht.

## Was nicht dabei ist

- **Druckdateien:** STL, Bambu-Studio-Projekte und STEP liegen in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) und auf MakerWorld ([Link](https://makerworld.com/de/models/3805812)).
- **Hardware:** Alle Kaufteile stehen mit Shop-Link und Preis in der Teileliste (Repo [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard), Ordner `anleitung/`).
- **Support und Garantie:** Momo ist ein Hobby- und Forschungsprojekt. Die Software wird so weitergegeben, wie sie ist (Apache 2.0, ohne Gewährleistung). Fragen und Fehler gern als Issue.

## Starten

Voraussetzung: Docker (Mac mit Apple-Chip oder Linux). Für das Training: Linux mit NVIDIA-Karte, Docker und NVIDIA Container Toolkit.

```bash
git clone https://github.com/Cap-capon/Momo-Studio.git
cd Momo-Studio
./momo_zwilling.sh            # beim ersten Mal baut Docker das Werkzeug (10–20 min), dann Massen → Modell → Prüfung → Videos
./momo_zwilling.sh studio     # Studio im Browser: http://localhost:8080
```

Die Original-Repos Open_Duck_Mini und Open_Duck_Playground holt das Docker-Image. Alles Weitere: `LIESMICH.md`.

## Deine eigenen Ordner

Ohne Einstellung liegen die Ergebnisse in `ausgabe/` und deine Eingaben in `eigene/daten/`. Beide übergeht Git, ein `git pull`
überschreibt sie also nicht. Für andere Ordner:

```bash
cp mein_studio.beispiel.env mein_studio.env
```

| Eintrag in `mein_studio.env` | Was du damit festlegst |
|---|---|
| `MOMO_AUSGABE` | Ergebnisse: Modell, Prüfbericht, Videos, Training |
| `MOMO_DATEN` | deine Eingaben: Wiegewerte, Kaufteile, `konfig.yaml`, Welten und Gesten aus dem Studio |
| `MOMO_PROJEKT` | ganzer Projektordner, aufgebaut wie `projekt/` |
| `MOMO_TEILE`, `MOMO_DRUCKPROFIL`, `MOMO_GESTEN` | STL-Ordner, 3MF-Datei und Gesten-Ordner einzeln |
| `MOMO_STUDIO_PORT`, `MOMO_IMAGE`, `MOMO_CONTAINER` | Port und Docker-Namen, falls mehrere Studios auf einem Rechner laufen |
| `MOMO_SSH_ORDNER` | Ordner mit deinen SSH-Schlüsseln, nur lesend eingebunden; `aus` bindet keine ein |
| `MOMO_TRAINING_ORDNER` | Ordner auf dem Trainingsrechner |

Beispiel: `MOMO_AUSGABE=~/Roboter/Ergebnisse`. Jeder Eintrag geht auch einmalig vor dem Befehl:
`MOMO_STUDIO_PORT=8090 ./momo_zwilling.sh studio`.

Trainingsrechner: im Studio unter „Training“ oder in `eigene/daten/studio_server.json` (Beispiel liegt bei, der Rechner muss per SSH
erreichbar sein). Mit `"studio_ordner": "/pfad"` bekommt jeder Rechner seinen eigenen Ordner.

**Sicherheit:** Das Studio ist nur vom eigenen Rechner aus erreichbar und öffnet sich mit einem Schlüssel, der bei jedem Start neu ist.

## Lizenz

Apache 2.0 (`LICENSE`). `playground_momo/` ist ein Fork von Open_Duck_Playground (Apache 2.0). Fremddateien im Browser-Teil:
three.js und Vue (MIT, `momo_zwilling/studio/web/vendor/`), Raum-Modelle und Texturen von Poly Haven (CC0), Sofa und Pflanze aus den Khronos glTF-Sample-Assets (GlamVelvetSofa von Wayfair LLC und
DiffuseTransmissionPlant von DGG, beide CC BY 4.0), Servo-Form STS3215 aus SO-ARM100 (Apache 2.0), Schriften unter SIL Open Font License 1.1. Liste mit Quellen: `momo_zwilling/studio/web/raum/LIZENZ_UND_QUELLEN.txt`. Details: `NOTICE`.

## Das Projekt Momo

![Momo im CAD, vorne](bilder/01_robot_front.jpg)

Momo ist ein etwa 49 cm großer, zweibeiniger Roboter auf Basis von [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini)
von Antoine Pirrone. Die Beine stammen vom Original. Dazu kommen zwei Arme mit Greifern, ein Würfelkopf mit
5″-Touchdisplay als Gesicht, Kamera, Mikrofone, Lautsprecher, zwei bewegliche Antennen und ein Rucksack für ein NVIDIA Jetson.
Hören, Verstehen, Sprechen, Sehen und Gedächtnis laufen auf dem Roboter, ohne Cloud.

### Software

| Repo | Inhalt |
|---|---|
| [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard) | Gehirn-Software für den Jetson mit dem Dashboard im Browser, Inbetriebnahme, Firmware, Prüfsuite, Anleitungen und Teileliste |
| [Momo-Studio](https://github.com/Cap-capon/Momo-Studio) | Digitaler Zwilling: Momo als MuJoCo-Modell, Studio im Browser, Training der Laufpolicy |
| [Momo-Spine](https://github.com/Cap-capon/Momo-Spine) | Rückenmark auf dem Raspberry Pi: Laufen, Gleichgewicht, Reflexe, Leitung zum Jetson |
| [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) | Druckdateien: STL, Bambu-Studio-Projekte und STEP-Dateien |

Die Druckdateien liegen auch auf MakerWorld ([Link](https://makerworld.com/de/models/3805812)).

### Stand

Momo ist ein laufendes Projekt, kein fertiger Bausatz.

- Komplett zusammengebaut: Beine, Rumpf, Hals, Kopf mit Gesicht, Kamera und Mikrofonen, Antennen, zwei Arme mit Greifern.
- In Betrieb: Gehirn-Software mit Dashboard (Hören, Sprechen, Sehen, Gedächtnis), Gesicht, Rückenmark.
- Laufen: Die Laufpolicy für Momo wird im digitalen Zwilling trainiert (Repo [Momo-Studio](https://github.com/Cap-capon/Momo-Studio)). Die Gelenke sind eingerichtet, ein erstes Stehmodell wird am Roboter getestet. Laufen ist am Roboter noch gesperrt.
- Greifen: mechanisch fertig, Software folgt.
- Studio und Training werden laufend weiterentwickelt; die Repositories werden aus dem Projekt neu erzeugt.

### Datenschutz

Gedächtnis, Gesichter, Stimmabdrücke und Protokolle bleiben auf dem Roboter (`/opt/momo/…`) und gehören nicht in dieses Repository.
Momo merkt sich etwas über Menschen nur mit deren Erlaubnis, im Gäste-Modus gar nichts. Ein neu eingerichteter Momo kennt
niemanden, keinen Ort und keinen Erbauer; er lernt alles selbst. Unter Einstellungen → Erweitert lässt sich sein ganzes Gedächtnis
löschen (Haken setzen, Knopf drücken, LÖSCHEN oder ERASE eintippen). Die Prüfsuite nutzt erfundene Namen.

### Herkunft und Lizenz

Basiert auf [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini) und
[Open_Duck_Playground](https://github.com/apirrone/Open_Duck_Playground) von Antoine Pirrone, Apache License 2.0.
Momo-Software, Teile und Anleitungen: Apache License 2.0 (`LICENSE`). Fremddateien und ihre Lizenzen: `NOTICE`.

Entwickelt von Steffen Huntscha (Koreva eG, Magdeburg), gedruckt bei elbe3D.

Aufbau, Hardware, Videos, Anleitungen und Mitmachen: [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware).

---

<a id="english"></a>
## Momo-Studio (English)

Momo Studio is the tool for the Momo robot based on Open Duck Mini v2: it rebuilds Momo as a MuJoCo model (masses from the
print profile and purchased parts, 26 joints), checks the model, renders videos and trains the walking policy. The browser
studio shows Momo in 3D with gestures, physics, policy playback, objects, Xbox controller support, and controls training on
your own NVIDIA machine over SSH. Code comments and the UI are German. Studio and training are under active development.
Brain software with dashboard, build guides and parts list: [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard). Project overview below; full description in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware).

### What you get

- **Digital twin:** Momo as a MuJoCo model with 26 joints. Masses come from the print profile and the purchased parts and
  are matched to the scale. Plus check report and videos.
- **Browser studio:** Momo in 3D with gestures and physics, your own worlds from a construction kit (ramps, steps, balls,
  rooms, terrain), playback of trained walking policies, Xbox controller.
- **Training:** training environment (fork of Open_Duck_Playground) with a staged curriculum from flat floor to terrain,
  started and monitored on your own NVIDIA machine over SSH.
- **Parts and gestures** in `projekt/`, so the studio runs without the rest of the project.

Requirements: Docker on an Apple-silicon Mac or Linux. For training a Linux machine (or Windows with WSL2) with an NVIDIA GPU;
we train on an RTX 4090 with 24 GB. User interface and code comments are German.

**Status:** under development. A finished walking policy for Momo is not included yet. So far we have only used the
training control with our own machine. The desktop app of the studio is not published yet.

### Not included

- **Print files:** STL, Bambu Studio projects and STEP files are in [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) and on MakerWorld ([link](https://makerworld.com/de/models/3805812)).
- **Hardware:** every purchased part with shop link and price is in the parts list (repo [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard), folder `anleitung/`).
- **Support and warranty:** Momo is a hobby and research project. The software is provided as is (Apache 2.0, no warranty). Questions and bugs are welcome as issues.

**Run:** requires Docker (Apple-silicon Mac or Linux); training needs Linux with an NVIDIA GPU and the NVIDIA Container Toolkit.
`./momo_zwilling.sh` builds and checks the model, `./momo_zwilling.sh studio` opens `http://localhost:8080`.
The original Open_Duck_Mini and Open_Duck_Playground repos are fetched by the Docker image.

**Your own folders:** by default results go to `ausgabe/` and your inputs to `eigene/daten/`. Git ignores both, so `git pull` never
overwrites them. To change this, copy `mein_studio.beispiel.env` to `mein_studio.env` and set what you need: `MOMO_AUSGABE` (results),
`MOMO_DATEN` (your inputs), `MOMO_PROJEKT` (whole project folder, laid out like `projekt/`) or `MOMO_TEILE`, `MOMO_DRUCKPROFIL` and
`MOMO_GESTEN` (STL folder, 3MF file, gestures folder), `MOMO_STUDIO_PORT`, `MOMO_IMAGE`, `MOMO_CONTAINER` (port and Docker names),
`MOMO_SSH_ORDNER` (SSH keys, read-only; `aus` mounts none), `MOMO_TRAINING_ORDNER` (folder on the training machine). Each one also works
once in front of the command: `MOMO_STUDIO_PORT=8090 ./momo_zwilling.sh studio`.

**Security:** the studio is reachable from your own computer only and opens with a key that changes at every start.

**License:** Apache 2.0. `playground_momo/` is a fork of Open_Duck_Playground (Apache 2.0); three.js and Vue MIT; room assets from
Poly Haven (CC0); sofa and plant from the Khronos glTF Sample Assets (GlamVelvetSofa by Wayfair LLC and DiffuseTransmissionPlant by DGG, both CC BY 4.0); STS3215 servo shape from SO-ARM100 (Apache 2.0); fonts under SIL OFL 1.1. See `NOTICE`.

## The Momo project

Momo is a bipedal robot, about 49 cm tall, based on [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini) by Antoine Pirrone.
The legs come from the original. Added: two arms with grippers, a cube head with a 5″ touch display as face, camera,
microphones, speakers, two moving antennas and a backpack for an NVIDIA Jetson. Listening, understanding, speaking, vision and memory
run on the robot, without cloud.

### Software

| Repo | Contents |
|---|---|
| [Momo-Dashboard](https://github.com/Cap-capon/Momo-Dashboard) | Brain software for the Jetson with the browser dashboard, bring-up, firmware, test suite, build guides and parts list |
| [Momo-Studio](https://github.com/Cap-capon/Momo-Studio) | Digital twin: Momo as a MuJoCo model, browser studio, walking-policy training |
| [Momo-Spine](https://github.com/Cap-capon/Momo-Spine) | Spinal cord on the Raspberry Pi: walking, balance, reflexes, link to the Jetson |
| [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware) | Print files: STL, Bambu Studio projects and STEP files |

The print files are also on MakerWorld ([link](https://makerworld.com/de/models/3805812)).

### Status

Momo is a work in progress, not a finished kit.

- Fully assembled: legs, body, neck, head with face, camera and microphones, antennas, two arms with grippers.
- Running: brain software with dashboard (listening, speaking, vision, memory), face, spine.
- Walking: Momo's own walking policy is trained in the digital twin (repo [Momo-Studio](https://github.com/Cap-capon/Momo-Studio)). The joints are calibrated and a first standing model is being tested on the robot. Walking is still disabled on the robot.
- Grasping: mechanics done, software to follow.
- Studio and training are under active development; the repositories are regenerated from the project.

### Privacy

Memory, faces, voice prints and logs stay on the robot (`/opt/momo/…`) and do not belong in this repository. Momo only remembers
things about people with their consent, and nothing at all in guest mode. A freshly set up Momo knows nobody, no place and no
builder; he learns everything himself. Settings → Erweitert (advanced) erases his whole memory (tick the box, press the button,
type LÖSCHEN or ERASE). The test suite uses made-up names.

### Credits and license

Based on [Open Duck Mini v2](https://github.com/apirrone/Open_Duck_Mini) and
[Open_Duck_Playground](https://github.com/apirrone/Open_Duck_Playground) by Antoine Pirrone, Apache License 2.0.
Momo software, parts and documentation: Apache License 2.0 (`LICENSE`). Third-party files and their licenses: `NOTICE`. Designed by Steffen Huntscha (Koreva eG, Magdeburg, Germany), printed by elbe3D.

Architecture, hardware, videos, guides and how to contribute: [Momo-Hardware](https://github.com/Cap-capon/Momo-Hardware).
