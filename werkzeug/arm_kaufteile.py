# Aufruf: python3 werkzeug/arm_kaufteile.py "<unsere Eigenen Teile>/arme_v7" quelle_netze/arme_kaufteile   (braucht cadquery)
"""Erzeugt die Kaufteil-Netze der Arme v7 (Servos, Hörner, Lager, Stecker, Kabel) aus arme_v7.py, ohne Druckteile zu schreiben."""
import os, sys, importlib.util
import numpy as np, cadquery as cq
QUELLE, ZIEL = sys.argv[1], sys.argv[2]
os.makedirs(ZIEL, exist_ok=True)
spec = importlib.util.spec_from_file_location("arme_v7", os.path.join(QUELLE, "arme_v7.py"))
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
for n, (g, f) in A.KAUFTEILE_CQ.items():
    for seite in ("links", "rechts"):
        cq.exporters.export(A.welt(f(), seite), os.path.join(ZIEL, f"{n}_{seite}.stl"), tolerance=0.05, angularTolerance=0.1)
    print(n, g)
for n, (g, L) in A.KAUFTEILE_MESH.items():
    m = A.feetech(L).apply_translation(A.URSPRUNG_WELT)
    m.export(os.path.join(ZIEL, f"{n}_links.stl"))
    r = m.copy(); r.apply_transform(np.diag([1.0, -1.0, 1.0, 1.0])); r.invert()
    r.export(os.path.join(ZIEL, f"{n}_rechts.stl"))
    print(n, g)
