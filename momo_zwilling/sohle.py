"""Fußsohle als vier Kugeln an den Ecken der Sohlen-Unterseite.

Der Quader (Hüllquader der Sohle, seit 02.12.) traf am Höhenfeld an Zellgrenzen die Seitenwand des Nachbarprismas: auf
4° Schräge 131 N waagrecht, in MJX wie im CPU-MuJoCo . Kugeln gleiten über Zellkanten; in der
Messung null waagrechte Kontakte auf Rampe, Keil und Uneben, MJX 6167 statt 5524 Steuerschritte/s. Der Quader bleibt mit
Namen und Lage im Modell, aber ohne Kollision; die Kugeln heißen <quader>_0 … _3, Unterkante = Quader-Unterseite.
Aufruf auf ein fertiges Modell: python -m momo_zwilling.sohle <momo.xml> (ändert nichts, wenn die Kugeln schon da sind)."""
import sys
import xml.etree.ElementTree as ET

import numpy as np

R_KUGEL = 0.006


def _rot(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def kugeln(root):
    """Ersetzt die Kollision der Sohlen-Quader (*_foot_bottom_tpu, type box) durch vier Kugeln. → Anzahl umgebauter Füße"""
    n = 0
    for b in root.iter("body"):
        for g in list(b.findall("geom")):
            name = g.get("name") or ""
            if not name.endswith("_foot_bottom_tpu") or g.get("type") != "box":
                continue
            if b.find(f"geom[@name='{name}_0']") is not None:
                continue
            p = np.array([float(x) for x in g.get("pos").split()])
            R = _rot(np.array([float(x) for x in g.get("quat").split()]))
            s = np.array([float(x) for x in g.get("size").split()])
            unten = -np.sign(R[1, 0])                   # dünne Achse; Unterseite zeigt im Fuß-Körper nach −y (Stand)
            u = -unten * R[:, 0]
            g.set("contype", "0")
            g.set("conaffinity", "0")
            i = list(b).index(g) + 1
            for k, (w1, w2) in enumerate(((-1, -1), (-1, 1), (1, -1), (1, 1))):
                c = p + R @ np.array([unten * s[0], w1 * (s[1] - R_KUGEL), w2 * (s[2] - R_KUGEL)]) + R_KUGEL * u
                e = ET.Element("geom", {"type": "sphere", "class": "collision", "name": f"{name}_{k}",
                                        "pos": " ".join(f"{x:.6f}" for x in c), "size": f"{R_KUGEL}", "mass": "0",
                                        "rgba": "0.31 0.3 0.28 1"})
                e.tail = g.tail
                b.insert(i + k, e)
            n += 1
    return n


if __name__ == "__main__":
    pfad = sys.argv[1]
    baum = ET.parse(pfad, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    n = kugeln(baum.getroot())
    if n:
        baum.write(pfad, encoding="utf-8", xml_declaration=False)
    print(f"Sohle: {n} Füße auf Kugeln umgebaut ({pfad})")
