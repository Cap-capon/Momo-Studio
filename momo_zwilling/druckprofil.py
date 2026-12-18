"""Druckprofil je Teil aus der Bambu-3MF (Momo_alle_Teile.3mf): Material, Wände, Infill, Netzvolumen."""
import json
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
NS_P = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}"


def _volumen(z, path, objid):
    sub = ET.fromstring(z.read(path))
    for so in sub.iter(NS + "object"):
        if so.get("id") != objid:
            continue
        mesh = so.find(NS + "mesh")
        v = np.array([[float(x.get(k)) for k in "xyz"] for x in mesh.find(NS + "vertices")])
        f = np.array([[int(x.get(k)) for k in ("v1", "v2", "v3")] for x in mesh.find(NS + "triangles")])
        a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
    return 0.0


def lesen(datei, konfig):
    """{name: dict(material, waende, infill, volumen_cm3, anzahl, quelle)}"""
    z = zipfile.ZipFile(datei)
    ps = json.loads(z.read("Metadata/project_settings.config"))
    std_w = int(ps["wall_loops"])
    std_i = float(ps["sparse_infill_density"].rstrip("%")) / 100
    ms = ET.fromstring(z.read("Metadata/model_settings.config"))
    meta = {}
    for o in ms.findall("object"):
        md = {m.get("key"): m.get("value") for m in o.findall("metadata")}
        meta[o.get("id")] = md
    root = ET.fromstring(z.read("3D/3dmodel.model"))
    out = {}
    for obj in root.iter(NS + "object"):
        md = meta.get(obj.get("id"))
        comps = obj.find(NS + "components")
        if md is None or comps is None:
            continue
        vol = sum(_volumen(z, c.get(NS_P + "path").lstrip("/"), c.get("objectid")) for c in comps.findall(NS + "component"))
        n = md["name"]
        e = int(md.get("extruder", 1))
        w = int(md.get("wall_loops", std_w))
        i = float(md.get("sparse_infill_density", f"{std_i * 100}%").rstrip("%")) / 100
        if n in out:
            out[n]["anzahl"] += 1
            continue
        out[n] = dict(material=konfig["druck"]["extruder"][e], waende=w, infill=i, volumen_cm3=round(vol / 1000, 3), anzahl=1,
                      quelle=f"Momo_alle_Teile.3mf (Extruder {e}, {w} Wände, {i * 100:.0f} % {ps['sparse_infill_pattern']})")
    return out


def wanddicke_mm(waende, konfig):
    d = konfig["druck"]
    return d["linie_aussen_mm"] + d["linie_innen_mm"] * (waende - 1)
