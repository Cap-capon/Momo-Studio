#!/usr/bin/env bash
# Original-Repos ohne Docker holen (fester Stand wie im Dockerfile) → 09_code/zwilling/extern/
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p extern && cd extern
holen() { [[ -d $1 ]] || { git init -q "$1"; git -C "$1" remote add origin "$2"; }; git -C "$1" fetch -q --depth 1 origin "$3"; git -C "$1" checkout -q FETCH_HEAD; }
holen Open_Duck_Mini https://github.com/apirrone/Open_Duck_Mini.git b23317a485b3cec7d8417f352478778b3475173c
holen Open_Duck_Playground https://github.com/apirrone/Open_Duck_Playground.git b9be205ac64488c23504ca42e5ec790337adeec3
ln -sfn ../../../playground_momo/momo Open_Duck_Playground/playground/momo
echo "ok: extern/ – danach: pip install jax==0.7.0 -r docker/requirements.txt"
