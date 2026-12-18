"""Masse, Schwerpunkt und Trägheit eines gedruckten Teils aus dem Netz und dem Druckprofil.

Modell: Voxelgitter im Teil. Alles, was näher als die Wandstärke an der Oberfläche liegt, ist voll (Wandbahnen, Deck- und
Bodenlagen), der Kern zählt mit dem Infill-Anteil (Gyroid 20 % → 0,20 der Dichte). Abstand isotrop (3D), weil die
Druckrichtung je Teil hier nicht bekannt ist. Deck-/Bodenlagen sind im Druck dünner (5 × 0,2 bzw. 4 × 0,2 mm) als die
Wandbahnen; die Rechnung liefert darum zusätzlich die Masse mit der dünneren Schale als untere Grenze (`masse_min_kg`).
Einheiten: Netz in mm, Ergebnis in kg und m (Schwerpunkt) bzw. kg·m² (Trägheit um den Schwerpunkt, Achsen wie das Netz).
"""
import numpy as np
from scipy import ndimage

MAX_VOXEL = 12_000_000


def _gitter(mesh, pitch):
    lo = mesh.bounds[0] - 2 * pitch
    n = np.ceil((mesh.bounds[1] + 2 * pitch - lo) / pitch).astype(int)
    return lo, n


def innen(mesh, pitch):
    """Voxel (Mitte) innerhalb des Netzes. Spaltenweise Umlaufzahl entlang z: robust bei überlappenden Teilkörpern."""
    lo, n = _gitter(mesh, pitch)
    tri = mesh.triangles - lo                                      # (T, 3, 3) in Gitterkoordinaten · pitch
    nz = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 2]
    ok = np.abs(nz) > 1e-12
    tri, nz = tri[ok], nz[ok]
    diff = np.zeros((n[0], n[1], n[2] + 1), np.int32)
    # Spaltenmitten (i + 0,5) · pitch, leicht versetzt gegen Treffer genau auf Kanten
    eps = 1.234e-4
    xmin = np.ceil(tri[:, :, 0].min(1) / pitch - 0.5 - eps).astype(int)
    xmax = np.floor(tri[:, :, 0].max(1) / pitch - 0.5 - eps).astype(int)
    ymin = np.ceil(tri[:, :, 1].min(1) / pitch - 0.5 - 2 * eps).astype(int)
    ymax = np.floor(tri[:, :, 1].max(1) / pitch - 0.5 - 2 * eps).astype(int)
    nx_, ny_ = np.maximum(xmax - xmin + 1, 0), np.maximum(ymax - ymin + 1, 0)
    cnt = nx_ * ny_
    sel = np.nonzero(cnt)[0]
    # in Blöcken, damit der Speicher klein bleibt
    blk = 200_000
    start = 0
    while start < len(sel):
        acc = 0
        end = start
        while end < len(sel) and acc < blk:
            acc += cnt[sel[end]]
            end += 1
        ids = sel[start:end]
        rep = cnt[ids]
        t = np.repeat(ids, rep)
        off = np.arange(rep.sum()) - np.repeat(np.cumsum(rep) - rep, rep)
        ix = xmin[t] + off % nx_[t]
        iy = ymin[t] + off // nx_[t]
        px = (ix + 0.5 + eps) * pitch
        py = (iy + 0.5 + 2 * eps) * pitch
        a, b, c = tri[t, 0], tri[t, 1], tri[t, 2]
        d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
        l1 = ((b[:, 1] - c[:, 1]) * (px - c[:, 0]) + (c[:, 0] - b[:, 0]) * (py - c[:, 1])) / d
        l2 = ((c[:, 1] - a[:, 1]) * (px - c[:, 0]) + (a[:, 0] - c[:, 0]) * (py - c[:, 1])) / d
        l3 = 1 - l1 - l2
        hit = (l1 >= 0) & (l2 >= 0) & (l3 >= 0)
        z = l1 * a[:, 2] + l2 * b[:, 2] + l3 * c[:, 2]
        ix, iy, z, w = ix[hit], iy[hit], z[hit], -np.sign(nz[t][hit]).astype(np.int32)
        k = np.clip(np.ceil(z / pitch - 0.5), 0, n[2]).astype(int)   # erste Voxelmitte oberhalb des Durchstoßpunkts
        ok2 = (ix >= 0) & (ix < n[0]) & (iy >= 0) & (iy < n[1])
        np.add.at(diff, (ix[ok2], iy[ok2], k[ok2]), w[ok2])
        start = end
    wind = np.cumsum(diff, axis=2)[:, :, :n[2]]
    return wind > 0, lo


def massen(mesh, dichte_g_cm3, wand_mm, fuellung, schale_min_mm=None, pitch=None):
    """Masseeigenschaften eines gedruckten Teils. fuellung 0…1 (1 = voll)."""
    vol = abs(mesh.volume)
    if pitch is None:
        ext = mesh.extents + 4 * 0.3
        pitch = max(0.3, (np.prod(ext) / MAX_VOXEL) ** (1 / 3))
        pitch = min(pitch, max(0.3, wand_mm / 3))
    inn, lo = innen(mesh, pitch)
    if inn.sum() == 0:
        raise ValueError('Netz ohne Innenraum (nicht geschlossen?)')
    d = ndimage.distance_transform_edt(inn, sampling=pitch)        # Abstand der Voxelmitte zur nächsten Außenmitte
    rand = d - pitch / 2                                            # ≈ Abstand zur Oberfläche
    voll = rand < wand_mm
    rho = dichte_g_cm3 * 1e-3                                       # g/mm³
    w = np.where(voll, 1.0, fuellung) * inn
    # Voxelvolumen auf das exakte Netzvolumen skalieren (Diskretisierungsfehler an der Oberfläche)
    k_vol = vol / (inn.sum() * pitch ** 3) if mesh.is_volume else 1.0
    idx = np.nonzero(w)
    ww = w[idx] * rho * pitch ** 3 * k_vol                          # g je Voxel
    p = (np.stack(idx, 1) + 0.5) * pitch + lo                      # mm
    m = ww.sum()
    c = (ww[:, None] * p).sum(0) / m
    r = p - c
    I = np.zeros((3, 3))
    rr = (r ** 2).sum(1)
    for i in range(3):
        for j in range(3):
            I[i, j] = (ww * ((rr if i == j else 0) - r[:, i] * r[:, j])).sum()
    I += np.eye(3) * m * pitch ** 2 / 6                             # Eigenträgheit der Voxel
    m_min = None
    if schale_min_mm is not None and schale_min_mm < wand_mm:
        v2 = rand < schale_min_mm
        m_min = (np.where(v2, 1.0, fuellung) * inn).sum() * rho * pitch ** 3 * k_vol / 1000
    return dict(masse_kg=m / 1000, schwerpunkt_m=(c / 1000).tolist(), traegheit_kgm2=(I * 1e-9).tolist(),
                volumen_cm3=vol / 1000, anteil_voll=float((voll & inn).sum() / inn.sum()),
                masse_min_kg=m_min, pitch_mm=float(pitch), k_vol=float(k_vol))
