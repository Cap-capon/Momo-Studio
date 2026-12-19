#!/usr/bin/env bash
# Momo – digitaler Zwilling. Ein Befehl für alles (Mac mit Docker Desktop oder Linux-Workstation mit NVIDIA-GPU).
#
#   ./momo_zwilling.sh                 bauen + prüfen + Videos (Standard)
#   ./momo_zwilling.sh pruefen         nur Prüfungen
#   ./momo_zwilling.sh video           nur Videos
#   ./momo_zwilling.sh probelauf       kurzes Training auf der CPU (Kette testen, ca. 10–20 min)
#   ./momo_zwilling.sh training        echtes Training (nur GPU-Workstation, baut dort das CUDA-Image)
#   ./momo_zwilling.sh kette [von bis] Trainingskette: Lernplan daten/training_stufen.yaml Stufe für Stufe, mit Prüfung
#                                      MOMO_GPU=device=0 wählt eine Karte, MOMO_SCHRITTE=… die Länge
#   ./momo_zwilling.sh image [--cuda]  Docker-Image (neu) bauen
#   ./momo_zwilling.sh ansehen         Momo im 3D-Fenster (MuJoCo-Viewer, läuft direkt auf dem Mac, ohne Docker)
#   ./momo_zwilling.sh studio          Momo-Studio im Browser: http://localhost:8080 (Modell, Gesten, Steuern, Training per SSH)
#                                      MOMO_STUDIO_PORT=… anderer Port; SSH-Schlüssel aus ~/.ssh werden nur lesend eingehängt
#   ./momo_zwilling.sh shell           Kommandozeile im Container
#   ./momo_zwilling.sh hilfe
# Eigene Ordner, Ports und Namen: mein_studio.beispiel.env nach mein_studio.env kopieren und ändern.
# Ergebnisse: 09_code/zwilling/ausgabe/ (momo_massen.yaml, modell/momo.xml, pruefbericht.md, videos/, training/)
set -euo pipefail

HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Eigene Ordner und Ports stehen in mein_studio.env (Vorlage: mein_studio.beispiel.env). Die Datei wird nur gelesen, nie ausgeführt;
# eine gesetzte Umgebungsvariable gewinnt.
if [[ -f "$HIER/mein_studio.env" ]]; then
  while IFS= read -r zeile || [[ -n "$zeile" ]]; do
    zeile="${zeile%$'\r'}"
    [[ "$zeile" =~ ^(MOMO_[A-Z_]+)=(.*)$ ]] || continue
    name="${BASH_REMATCH[1]}"; wert="${BASH_REMATCH[2]}"
    [[ "$wert" =~ ^\"(.*)\"$ ]] && wert="${BASH_REMATCH[1]}"
    [[ -z "$wert" || -n "${!name:-}" ]] || export "$name=$wert"
  done < "$HIER/mein_studio.env"
fi
ordner() {   # absoluter Pfad; ~ am Anfang ist der eigene Benutzerordner, relative Pfade zählen ab diesem Ordner
  local p="$1"
  case "$p" in "~") p="$HOME" ;; "~/"*) p="$HOME/${p#"~/"}" ;; /*) ;; *) p="$HIER/$p" ;; esac
  printf '%s' "$p"
}
if [[ -n "${MOMO_PROJEKT:-}" ]]; then PROJEKT="$MOMO_PROJEKT"; elif [[ -d "$HIER/projekt" ]]; then PROJEKT="$HIER/projekt"; else PROJEKT="$(cd "$HIER/../.." && pwd)"; fi   # GitHub-Paket: projekt/ liegt daneben
[[ -z "${MOMO_PROJEKT:-}" ]] || PROJEKT="$(ordner "$MOMO_PROJEKT")"
[[ -d "$PROJEKT" ]] || { echo "Projektordner fehlt: $PROJEKT (MOMO_PROJEKT)"; exit 1; }
AUSGABE="$(ordner "${MOMO_AUSGABE:-ausgabe}")"
DATEN="$(ordner "${MOMO_DATEN:-eigene/daten}")"
for p in "$PROJEKT" "$AUSGABE" "$DATEN" "${MOMO_TEILE:-}" "${MOMO_DRUCKPROFIL:-}" "${MOMO_GESTEN:-}" "${MOMO_SSH_ORDNER:-}"; do
  [[ "$p" != *:* ]] || { echo "Doppelpunkt im Pfad geht mit Docker nicht: $p"; exit 1; }
done
BEFEHL="${1:-alles}"
shift || true

if [[ "$BEFEHL" == "ansehen" ]]; then
  # Docker kann auf dem Mac keine Fenster öffnen → Viewer direkt mit einem eigenen Python-Umfeld (einmalig ca. 30 MB)
  SZENE="$AUSGABE/modell/scene_flat_terrain.xml"
  [[ -f "$SZENE" ]] || { echo "Kein Modell: erst ./momo_zwilling.sh laufen lassen."; exit 1; }
  command -v python3 >/dev/null 2>&1 || { echo "python3 fehlt: im Terminal einmal 'xcode-select --install' ausführen."; exit 1; }
  VENV="$HIER/.venv_ansicht"
  if [[ ! -x "$VENV/bin/python" ]]; then
    echo ">>> Richte den Viewer ein (einmalig)"
    python3 -m venv "$VENV" && "$VENV/bin/pip" install -q --upgrade pip && "$VENV/bin/pip" install -q mujoco==3.3.5
  fi
  echo ">>> Fenster öffnet sich. Maus: links drehen, rechts verschieben, Rad zoomen. Leertaste: Simulation an/aus."
  echo "    Rechts im Fenster: Control (Gelenke per Schieberegler), links: Rendering/Visualisierung."
  exec "$VENV/bin/python" -m mujoco.viewer --mjcf="$SZENE"
fi

CUDA=0
[[ "$BEFEHL" == "training" || "$BEFEHL" == "kette" ]] && CUDA=1
[[ "${1:-}" == "--cuda" ]] && CUDA=1
if [[ $CUDA == 1 ]]; then
  IMAGE="${MOMO_IMAGE:-momo-studio}:cuda"; VARIANTE=cuda; PLATTFORM="linux/amd64"
  BASIS="nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04"; GPU=(--gpus "${MOMO_GPU:-all}")   # MOMO_GPU=device=2 → nur Karte 2
  # Studio und Training teilen sich die Karte. 60 % reichten den Gelände-Stufen nicht,
  # also JAX-Vorgabe 75 %; der ONNX-Export (TensorFlow) nimmt nur, was er braucht, statt des ganzen freien Rests
  GPU+=(-e XLA_PYTHON_CLIENT_MEM_FRACTION="${XLA_PYTHON_CLIENT_MEM_FRACTION:-0.5}" -e TF_FORCE_GPU_ALLOW_GROWTH=true)
else
  IMAGE="${MOMO_IMAGE:-momo-studio}:cpu"; VARIANTE=cpu; GPU=()
  BASIS="python:3.12-slim-bookworm"
  case "$(uname -m)" in arm64|aarch64) PLATTFORM="linux/arm64" ;; *) PLATTFORM="linux/amd64" ;; esac
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker fehlt. Mac: Docker Desktop installieren und starten (https://www.docker.com/products/docker-desktop/)."; exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Docker läuft nicht. Docker Desktop starten (Wal-Symbol oben in der Menüleiste) und den Befehl wiederholen."; exit 1
fi

image_bauen() {
  echo ">>> Baue $IMAGE ($PLATTFORM) – beim ersten Mal 10–20 Minuten"
  docker build --platform "$PLATTFORM" -t "$IMAGE" --build-arg VARIANTE="$VARIANTE" --build-arg BASIS="$BASIS" "$HIER/docker"
}

if [[ "$BEFEHL" == "image" ]]; then image_bauen; exit 0; fi
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then image_bauen; fi
# Image älter als Dockerfile/requirements? Dann neu bauen.
STEMPEL=$(docker image inspect -f '{{.Created}}' "$IMAGE" | cut -c1-19)
for f in "$HIER/docker/Dockerfile" "$HIER"/docker/lock_*.txt; do
  if [[ "$(date -u -r "$f" +%Y-%m-%dT%H:%M:%S 2>/dev/null || stat -c %y "$f" | cut -c1-19 | tr ' ' T)" > "$STEMPEL" ]]; then image_bauen; break; fi
done

mkdir -p "$AUSGABE" "$DATEN"
VOL=(-v "$PROJEKT:/projekt:ro" -v "$HIER:/zwilling")
[[ "$AUSGABE" == "$HIER/ausgabe" ]] || VOL+=(-v "$AUSGABE:/zwilling/ausgabe")
if [[ "$DATEN" != "$HIER/daten" ]]; then
  # Eigene Eingaben: Vorlagen einmal kopieren. Nach einem Update kommt die neue Vorlage nur dort hinein, wo die Datei noch
  # unverändert ist (Vergleich mit .vorlage/); geänderte Dateien bleiben, wie sie sind.
  mkdir -p "$DATEN/.vorlage"
  for f in "$HIER"/daten/* "$HIER/konfig.yaml"; do
    n="$(basename "$f")"; z="$DATEN/$n"; v="$DATEN/.vorlage/$n"
    [[ -f "$f" ]] || continue
    if [[ ! -e "$z" ]]; then cp "$f" "$z"
    elif ! cmp -s "$f" "$v"; then
      if cmp -s "$z" "$v"; then cp "$f" "$z"; else echo "Hinweis: neue Vorlage für $n, deine geänderte Datei bleibt. Vergleich: $f"; fi
    fi
    cp "$f" "$v"
  done
  VOL+=(-v "$DATEN:/zwilling/daten")
fi
einbinden() {   # <Variable> <Ziel im Container>: eigener Ordner oder eigene Datei, nur lesend
  [[ -n "${!1:-}" ]] || return 0
  local p; p="$(ordner "${!1}")"
  [[ -e "$p" ]] || { echo "Nicht gefunden: $p ($1)"; exit 1; }
  VOL+=(-v "$p:$2:ro" -e "$1=$2")
}
einbinden MOMO_TEILE /eigene_teile
einbinden MOMO_DRUCKPROFIL /eigenes_profil.3mf
einbinden MOMO_GESTEN /eigene_gesten
TTY=(); [[ -t 1 ]] && TTY=(-it)
# mujoco_playground klont die Menagerie bei jedem Containerstart von GitHub; liegt eine Kopie in ausgabe/, wird sie eingebunden
MENAGERIE=(); [[ -d "$AUSGABE/mujoco_menagerie" ]] && MENAGERIE=(-v "$AUSGABE/mujoco_menagerie:/usr/local/lib/python3.12/dist-packages/mujoco_playground/external_deps/mujoco_menagerie:ro")
# ${A[@]+"${A[@]}"}: leere Listen brechen im bash 3.2 von macOS sonst mit „unbound variable“ ab
LAUF=(docker run --rm ${TTY[@]+"${TTY[@]}"} ${GPU[@]+"${GPU[@]}"} --platform "$PLATTFORM"
      "${VOL[@]}"
      ${MENAGERIE[@]+"${MENAGERIE[@]}"}
      -e MOMO_SCHRITTE="${MOMO_SCHRITTE:-150000000}" -e MOMO_PROBE_SCHRITTE="${MOMO_PROBE_SCHRITTE:-4000}"
      -e MOMO_FORTSETZEN="${MOMO_FORTSETZEN:-}" -e MOMO_KETTE_SCHRITTE="${MOMO_KETTE_SCHRITTE:-}" -e MOMO_KETTE_PROBE="${MOMO_KETTE_PROBE:-}" -e MOMO_KETTE_BESTANDENE_AUSLASSEN="${MOMO_KETTE_BESTANDENE_AUSLASSEN:-}"
      ${MOMO_STUFEN:+-e MOMO_STUFEN="/zwilling/${MOMO_STUFEN#/zwilling/}"}
      ${MOMO_NAME:+--name "$MOMO_NAME"}
      "$IMAGE")

if [[ "$BEFEHL" == "studio" ]]; then
  PORT="${MOMO_STUDIO_PORT:-8080}"
  SSH_ARGS=()
  SSH_ORDNER="${MOMO_SSH_ORDNER:-~/.ssh}"                # „aus“: keine SSH-Schlüssel in den Container
  [[ "$SSH_ORDNER" == aus ]] || SSH_ORDNER="$(ordner "$SSH_ORDNER")"
  [[ -d "$SSH_ORDNER" ]] && SSH_ARGS+=(-v "$SSH_ORDNER:/root/.ssh-host:ro")
  if [[ "$(uname)" == "Darwin" && "$SSH_ORDNER" != aus ]]; then             # Docker Desktop: SSH-Agent des Macs (Schlüssel mit Passwort im Schlüsselbund)
    SSH_ARGS+=(-v /run/host-services/ssh-auth.sock:/run/host-services/ssh-auth.sock -e SSH_AUTH_SOCK=/run/host-services/ssh-auth.sock)
  fi
  TOKEN="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')" # Studio nur mit Schlüssel
  echo ">>> Momo-Studio: http://localhost:$PORT/?token=$TOKEN  (Beenden: Strg+C)"
  if command -v open >/dev/null 2>&1; then (sleep 12; open "http://localhost:$PORT/?token=$TOKEN") & fi
  exec docker run --rm ${TTY[@]+"${TTY[@]}"} --platform "$PLATTFORM" --name "${MOMO_CONTAINER:-momo-studio-offen}" -p "127.0.0.1:$PORT:8080" \
    -e MOMO_DIENST_TOKEN="$TOKEN" -e MOMO_STUDIO_PORT_AUSSEN="$PORT" \
    -e MOMO_TRAINING_ORDNER="${MOMO_TRAINING_ORDNER:-}" -e MOMO_WARTESCHLANGE="${MOMO_WARTESCHLANGE:-}" \
    "${VOL[@]}" ${SSH_ARGS[@]+"${SSH_ARGS[@]}"} "$IMAGE" studio 8080
fi

case "$BEFEHL" in
  shell) docker run --rm -it ${GPU[@]+"${GPU[@]}"} --platform "$PLATTFORM" "${VOL[@]}" --entrypoint bash "$IMAGE" ;;
  *) "${LAUF[@]}" "$BEFEHL" "$@" ;;
esac
