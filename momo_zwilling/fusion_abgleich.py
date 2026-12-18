"""Gegenprobe Zwilling ↔ Fusion: jedes Teil des Zwillings sucht seinen Körper in fusion_export/fusion_koerper.json
(erzeugt mit 06_fusion/zwilling_export.py) über Schwerpunkt und Volumen → ausgabe/fusion_abgleich.md

Passt:     Schwerpunkt ≤ 1 mm und Volumen ≤ 2 % auseinander
Abweichung: nächster Körper mit ähnlichem Volumen, aber Schwerpunkt 1 … 10 mm daneben → Lage oder Stand prüfen
Fehlt:     kein Fusion-Körper in der Nähe → Teil fehlt in Fusion oder Netz ist veraltet
Kaufteile: nur der Schwerpunkt zählt (≤ 3 mm), weil die Kaufteil-Netze unterschiedlich fein sind. Servohörner der
Original-Servos stecken in Fusion im Servokörper und werden nicht einzeln gesucht. Teile mit Lage aus Fusion
(kaufteile.yaml: fusion) sind per Definition gleich und werden übersprungen.
"""
import json
import os
import sys

import numpy as np

from . import pfade, teile as T

DATEI = os.path.join(pfade.ZWILLING, "fusion_export", "fusion_koerper.json")


def main():
    if not os.path.exists(DATEI):
        print(f"Fehlt: {DATEI}\nIn Fusion 06_fusion/zwilling_export.py ausführen (Dokument „Momo – Gesamtbaugruppe“ offen).")
        return 2
    fx = json.load(open(DATEI, encoding="utf-8"))
    fk = fx["koerper"]
    C = np.array([k["schwerpunkt_mm"] for k in fk])
    V = np.array([k["volumen_cm3"] for k in fk])
    kf = T.konfig()
    teile, _ = T.alle(kf)
    zeilen, zahl = [], {"passt": 0, "abweichung": 0, "fehlt": 0}
    for t in teile:
        if t["variante"] not in (None, kf["kopf"]) or t.get("quader"):
            continue
        if "palonier" in t["id"]:
            continue
        m = T.netz(t)
        if t["art"] == "kauf":
            c = m.bounds.mean(0) if not m.is_volume else m.center_mass
            d = np.linalg.norm(C - c, axis=1)
            i = int(d.argmin())
            if d[i] <= 3.0:
                zahl["passt"] += 1
                zeilen.append(f"| ✅ | {t['id']} (Kaufteil, nur Lage) | {fk[i]['pfad']} / {fk[i]['koerper']} | {d[i]:.2f} mm | – |")
            else:
                zahl["fehlt"] += 1
                zeilen.append(f"| ❌ | {t['id']} (Kaufteil, nur Lage) | nächster: {fk[i]['pfad']} / {fk[i]['koerper']} | {d[i]:.1f} mm | – |")
            continue
        if not m.is_volume:
            m = m.convex_hull
        c, v = m.center_mass, abs(m.volume) / 1000
        d = np.linalg.norm(C - c, axis=1)
        rel = np.abs(V - v) / max(v, 1e-6)
        kand = np.where(rel < 0.05)[0]
        if len(kand) and d[kand].min() <= 1.0 and rel[kand[d[kand].argmin()]] <= 0.02:
            i = kand[d[kand].argmin()]
            zahl["passt"] += 1
            zeilen.append(f"| ✅ | {t['id']} | {fk[i]['pfad']} / {fk[i]['koerper']} | {d[i]:.2f} mm | {rel[i] * 100:.1f} % |")
        elif len(kand) and d[kand].min() <= 10.0:
            i = kand[d[kand].argmin()]
            zahl["abweichung"] += 1
            zeilen.append(f"| ⚠️ | {t['id']} | {fk[i]['pfad']} / {fk[i]['koerper']} | {d[i]:.2f} mm | {rel[i] * 100:.1f} % |")
        else:
            i = int(d.argmin())
            zahl["fehlt"] += 1
            zeilen.append(f"| ❌ | {t['id']} | nächster: {fk[i]['pfad']} / {fk[i]['koerper']} | {d[i]:.1f} mm | {rel[i] * 100:.0f} % |")
    m = fx["meta"]
    txt = ["# Gegenprobe Zwilling ↔ Fusion", "", f"Fusion: {m['dokument']} v{m['version']}, Export {m['stand']}, {m['koerper']} Körper", "",
           f"Passt {zahl['passt']} · Abweichung {zahl['abweichung']} · fehlt {zahl['fehlt']}", "",
           "| | Teil im Zwilling | Fusion-Körper | Δ Schwerpunkt | Δ Volumen |", "|---|---|---|---|---|"] + sorted(zeilen)
    open(pfade.aus("fusion_abgleich.md"), "w", encoding="utf-8").write("\n".join(txt) + "\n")
    print("\n".join(txt[:6]))
    return 0 if zahl["fehlt"] == 0 and zahl["abweichung"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
