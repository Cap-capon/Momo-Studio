"""Zwischenstand einer Stufe ohne Arme (14 Aktionen) für die Stufe mit Armen in der Policy (arme_policy, 24) umrechnen.

Die Beobachtung mit arme_policy hängt 32 Werte hinten an (state und privileged_state), die Aktion 10 Armgelenke.
Übernommen wird alles Vorhandene; neue Eingänge bekommen Gewicht 0 (Normierung Mittel 0, Streuung 1), neue
Arm-Ausgänge Gewicht 0 und Mittelwert 0 → die umgerechnete Policy gibt für Beine und Kopf genau dieselben Werte wie
die alte und hält die Arme in der Grundstellung. Die Streuung der neuen Ausgänge (Erkundung) wie der Mittelwert der alten.

  python -m playground.momo.warmstart_arme <alter_checkpoint> <neuer_checkpoint> [neue_beobachtungen=32] [neue_aktionen=10] [--nur-wenn-noetig]
  python -m playground.momo.warmstart_arme <alter_checkpoint> <neuer_checkpoint> --ziel <beobachtungen> <aktionen>
--ziel: auf genau diese Größen erweitern (z. B. 140 24 für Stufe 21/22: Arme + Haltungsbefehl + Ball); stimmen sie schon,
wird nichts geschrieben. Auch hier hängen die neuen Werte hinten an und starten bei 0.
"""
import sys

import jax
import numpy as np
import orbax.checkpoint as ocp
from flax.training import orbax_utils


def laden(pfad):
    c = ocp.PyTreeCheckpointer()
    meta = c.metadata(pfad)
    baum = getattr(getattr(meta, "item_metadata", meta), "tree", getattr(meta, "item_metadata", meta))
    return c.restore(pfad, restore_args=jax.tree.map(lambda _: ocp.RestoreArgs(restore_type=np.ndarray), baum))


def umrechnen(alt, n_obs=32, n_akt=10):
    norm, pol, val = alt
    norm = dict(norm)
    count = np.asarray(norm["count"])
    for feld, neu in (("mean", 0.0), ("std", 1.0), ("summed_variance", None)):
        d = dict(norm[feld])
        for k in d:
            wert = np.full(n_obs, float(count) if neu is None else neu, np.float32)
            d[k] = np.concatenate([np.asarray(d[k]), wert.astype(np.asarray(d[k]).dtype)])
        norm[feld] = d

    def erste_schicht(p):
        p = {k: dict(v) for k, v in p["params"].items()}
        k0 = np.asarray(p["hidden_0"]["kernel"])
        p["hidden_0"]["kernel"] = np.concatenate([k0, np.zeros((n_obs, k0.shape[1]), k0.dtype)], 0)
        return p

    pp = erste_schicht(pol)
    letzte = sorted(k for k in pp if k.startswith("hidden_"))[-1]
    k, b = np.asarray(pp[letzte]["kernel"]), np.asarray(pp[letzte]["bias"])
    a = k.shape[1] // 2                                              # Ausgang = [Mittel je Aktion, Streuung je Aktion]
    k_neu = np.concatenate([k[:, :a], np.zeros((k.shape[0], n_akt), k.dtype), k[:, a:], np.zeros((k.shape[0], n_akt), k.dtype)], 1)
    b_neu = np.concatenate([b[:a], np.zeros(n_akt, b.dtype), b[a:], np.full(n_akt, b[a:].mean(), b.dtype)])
    pp[letzte] = {"kernel": k_neu, "bias": b_neu}
    vp = erste_schicht(val)
    return (norm, {"params": pp}, {"params": vp})


def speichern(baum, pfad):
    ocp.PyTreeCheckpointer().save(pfad, baum, force=True, save_args=orbax_utils.save_args_from_target(baum))


def hat_arme(baum, n_akt=10):
    letzte = sorted(k for k in baum[1]["params"] if k.startswith("hidden_"))[-1]
    return np.asarray(baum[1]["params"][letzte]["bias"]).shape[0] == 2 * (14 + n_akt)


def groessen(baum):
    letzte = sorted(k for k in baum[1]["params"] if k.startswith("hidden_"))[-1]
    return np.asarray(baum[0]["mean"]["state"]).shape[0], np.asarray(baum[1]["params"][letzte]["bias"]).shape[0] // 2


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    alt = laden(a[0])
    if "--ziel" in sys.argv:
        o, k = groessen(alt)
        do, dk = int(a[2]) - o, int(a[3]) - k
        if do == 0 and dk == 0:
            print("schon passend, keine Umrechnung:", a[0], flush=True)
            sys.exit(0)
        if do < 0 or dk < 0:
            raise SystemExit(f"Zwischenstand ist größer als das Ziel ({o}/{k} gegen {a[2]}/{a[3]}) – so nicht umrechenbar")
        speichern(umrechnen(alt, do, dk), a[1])
        print(f"umgerechnet {o}/{k} → {a[2]}/{a[3]}:", a[0], "→", a[1], flush=True)
        sys.exit(0)
    if "--nur-wenn-noetig" in sys.argv and hat_arme(alt):
        print("schon mit Armen, keine Umrechnung:", a[0], flush=True)
        sys.exit(0)
    neu = umrechnen(alt, int(a[2]) if len(a) > 2 else 32, int(a[3]) if len(a) > 3 else 10)
    speichern(neu, a[1])
    print("umgerechnet:", a[0], "→", a[1], flush=True)
