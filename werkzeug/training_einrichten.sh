#!/usr/bin/env bash
# Momo Studio: Docker mit NVIDIA-Grafikkarte für das Training einrichten (Ubuntu, auch in WSL2 unter Windows).
# Startet das Studio unter Einstellungen → „Wo trainiert Momo?“ → Einrichten. Fragt einmal nach dem Ubuntu-Passwort (sudo).
# Installiert nur Pakete aus Ubuntu (docker.io) und das offizielle NVIDIA Container Toolkit; ändert sonst nichts am System.
set -euo pipefail

echo "Momo Studio richtet das Training ein. Gleich fragt Ubuntu einmal nach deinem Passwort."
echo

if ! command -v docker >/dev/null 2>&1; then
  echo ">>> Docker installieren"
  sudo apt-get update -qq
  sudo apt-get install -y -qq docker.io curl gnupg
fi
sudo usermod -aG docker "$USER" || true

if ! command -v nvidia-ctk >/dev/null 2>&1; then
  echo ">>> NVIDIA Container Toolkit installieren (Zugriff auf die Grafikkarte aus Docker)"
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor --yes -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null
  sudo apt-get update -qq
  sudo apt-get install -y -qq nvidia-container-toolkit
fi
sudo nvidia-ctk runtime configure --runtime=docker
if command -v systemctl >/dev/null 2>&1 && systemctl is-system-running >/dev/null 2>&1; then
  sudo systemctl enable --now docker
  sudo systemctl restart docker
else
  sudo service docker restart || sudo dockerd >/dev/null 2>&1 &
fi
mkdir -p ~/momo
echo
echo ">>> Prüfung: Grafikkarte in Docker"
if sudo docker run --rm --gpus all ubuntu:24.04 bash -c "ls /dev/nvidia* >/dev/null 2>&1 || ls /usr/lib/wsl/lib/libcuda* >/dev/null 2>&1" ; then
  echo "Fertig. Momo kann auf diesem Rechner trainieren. Dieses Fenster kannst du schließen."
else
  echo "Docker läuft, sieht die Grafikkarte aber noch nicht. Ubuntu einmal neu starten (in Windows: wsl --shutdown) und im Studio „Neu prüfen“."
fi
read -r -p "Enter zum Schließen …" _ || true
