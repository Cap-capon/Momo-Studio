# Momo – digitaler Zwilling (MuJoCo, Open_Duck_Playground-Fork „momo“)
#   Mac (Apple Silicon, ohne GPU):   docker build -t momo-studio:cpu  --build-arg VARIANTE=cpu  .
#   GPU-Workstation (NVIDIA, amd64): docker build -t momo-studio:cuda --build-arg VARIANTE=cuda --build-arg BASIS=nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04 .
# Normal über ../momo_zwilling.sh image [--cuda]. Der Code (09_code/zwilling) und der Projektordner werden beim Start eingehängt,
# im Image stehen nur Bibliotheken und die Original-Repos (gepinnt wie in konfig.yaml).
ARG BASIS=python:3.12-slim-bookworm
FROM ${BASIS}
ARG VARIANTE=cpu
ARG ODM_COMMIT=b23317a485b3cec7d8417f352478778b3475173c
ARG ODP_COMMIT=b9be205ac64488c23504ca42e5ec790337adeec3
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1 PIP_BREAK_SYSTEM_PACKAGES=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        git ca-certificates ffmpeg libosmesa6 libgl1 libegl1 libglib2.0-0 openssh-client rsync \
        $( [ "$VARIANTE" = "cuda" ] && echo python3 python3-pip python3-venv python-is-python3 ) \
    && rm -rf /var/lib/apt/lists/*

# Feste Versionen aus den Lock-Dateien (uv pip compile, nur fertige Wheels → kein Compiler im Image nötig)
COPY lock_*.txt /tmp/
RUN (python -m pip install uv==0.10.12 || pip install uv==0.10.12) \
 && ARCH=$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/') \
 && LOCK=/tmp/lock_${VARIANTE}_${ARCH}.txt \
 && test -f "$LOCK" || { echo "keine Lock-Datei $LOCK (cuda nur amd64)"; exit 1; } \
 && uv pip install --system --break-system-packages --only-binary :all: -r "$LOCK"

# Original-Repos, fester Stand (Apache 2.0)
RUN mkdir -p /opt/extern && cd /opt/extern \
 && git init -q Open_Duck_Mini && cd Open_Duck_Mini && git remote add origin https://github.com/apirrone/Open_Duck_Mini.git \
 && git fetch -q --depth 1 origin ${ODM_COMMIT} && git checkout -q FETCH_HEAD && cd .. \
 && git init -q Open_Duck_Playground && cd Open_Duck_Playground && git remote add origin https://github.com/apirrone/Open_Duck_Playground.git \
 && git fetch -q --depth 1 origin ${ODP_COMMIT} && git checkout -q FETCH_HEAD \
 && ln -s /zwilling/playground_momo/momo /opt/extern/Open_Duck_Playground/playground/momo

ENV MOMO_EXTERN=/opt/extern MOMO_PROJEKT=/projekt MOMO_AUSGABE=/zwilling/ausgabe MOMO_MODELL=/zwilling/ausgabe/modell \
    PYTHONPATH=/zwilling:/opt/extern/Open_Duck_Playground MOMO_VARIANTE=${VARIANTE}
ENV MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa TF_CPP_MIN_LOG_LEVEL=2
RUN if [ "$VARIANTE" = "cuda" ]; then echo 'export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl' >> /etc/profile.d/momo.sh; fi
WORKDIR /zwilling
ENTRYPOINT ["python", "-m", "momo_zwilling.befehl"]
CMD ["hilfe"]
