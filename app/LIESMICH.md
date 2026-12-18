# Momo Studio – Desktop-App

Das Momo-Studio als installierbares Programm für Windows, macOS (Apple-Chip) und Linux. Kein Docker nötig:
Die App bringt ihr eigenes Python mit MuJoCo und onnxruntime mit, startet das Studio im Hintergrund und zeigt es in
einem eigenen Fenster (Electron, Chromium – damit geht der Xbox-Controller überall gleich).

Das Studio selbst wird **nicht** verändert. Die App packt den aktuellen Stand aus `09_code/zwilling` ein.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `main.js` | Fenster, Arbeitsordner einrichten, Studio starten und beenden |
| `start_studio.py` | startet `momo_zwilling.studio.server`; Server nur auf 127.0.0.1, unter Windows „bauen/prüfen“ ohne bash |
| `ladebild.html` | Ladebild, bis das Modell geladen ist (zeigt Fehler mit Protokoll) |
| `build/vorbereiten.py` | Python 3.12 (python-build-standalone über uv) + Bibliotheken, Original-Repos, Modell bauen, Vorlage Arbeitsordner |
| `build/icon.png` | Symbol (aus `bilder/momo_vorn.png`) |
| `github/app.yml` | GitHub Actions: baut alle drei Systeme, bei Tag `app-v*` als Release (der Export legt sie nach `.github/workflows/`) |
| `policies/` | wird beim GitHub-Export gefüllt: Policies der bestandenen Stufen aus `ausgabe/training_kette/` |

## Arbeitsordner

`Dokumente/Momo Studio` (oder `MOMO_STUDIO_ORDNER`). Dort liegen Studio-Code, Modell, Welt, Trainingsrechner, Policies,
Trainingsergebnisse und `studio_app.log`. Bei einer neuen App-Version wird nur der Programmteil ersetzt; Welt
(`daten/studio_welt.json`), Trainingsrechner (`daten/studio_server.json`), eigene Stufen und alles unter `ausgabe/`
(außer `ausgabe/modell`) bleiben. Neue Policies holt das Studio wie bisher per SSH vom Trainingsrechner.

## Bauen

Auf GitHub (normal): im Repo Momo-Studio einen Tag `app-v0.1.0` pushen → Release mit `.dmg`, `.exe`, `.AppImage`, `.deb`.
Oder Actions → „App bauen“ → Run workflow (nur Artefakte, ohne Release).

Von Hand (im GitHub-Paket, Ordner `app/` neben `momo_zwilling/`):

```bash
uv run --python 3.12 --no-project app/build/vorbereiten.py
cd app && npm install && npx electron-builder --mac   # bzw. --win, --linux
```

## Bekannte Grenzen

- Nicht bei Apple/Microsoft signiert: beim ersten Start einmal bestätigen (macOS: Rechtsklick → Öffnen; Windows: „Weitere Informationen“ → „Trotzdem ausführen“).
- macOS nur Apple-Chip (arm64).
- Training per SSH: braucht `ssh` und `rsync` auf dem Rechner. Unter Windows fehlt rsync → Policies holen geht dort noch nicht.
- Training selbst läuft weiter auf dem Trainingsrechner (NVIDIA, Docker-Image), nicht in der App.
