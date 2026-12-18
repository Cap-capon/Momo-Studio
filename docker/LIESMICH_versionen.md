# Versionen ändern

`requirements.txt` = was wir wollen (von Hand). `lock_*.txt` = genau installierte Stände je Plattform (erzeugt):

```bash
(echo "jax==0.7.0"; grep -v '^#' requirements.txt) > /tmp/r_cpu.txt
(echo "jax[cuda12]==0.7.0"; grep -v '^#' requirements.txt) > /tmp/r_cuda.txt
uv pip compile /tmp/r_cpu.txt  --python-version 3.12 --python-platform aarch64-manylinux_2_28 --only-binary :all: -o lock_cpu_arm64.txt
uv pip compile /tmp/r_cpu.txt  --python-version 3.12 --python-platform x86_64-manylinux_2_28  --only-binary :all: -o lock_cpu_amd64.txt
uv pip compile /tmp/r_cuda.txt --python-version 3.12 --python-platform x86_64-manylinux_2_28  --only-binary :all: -o lock_cuda_amd64.txt
```
Danach `../momo_zwilling.sh image` (baut neu, weil die Lock-Datei neuer ist als das Image).
