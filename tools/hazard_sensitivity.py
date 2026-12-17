"""Partial derivatives of each hazard model, with respect to its inputs.

Computed by central finite difference on the shipped kernels, at the
Austrian window's own operating point, so the numbers describe the models
where they are actually being used rather than at some nominal condition.

For each model and each forcing variable the output is three things:

* **dI/dx** - the partial derivative of the index with respect to that
  input, averaged over every cell-day. The local slope.
* **elasticity** - (dI/dx)(x/I), the percentage change in the index for a
  one per cent change in the input. Dimensionless, so wind in m/s and
  temperature in degrees can be ranked against each other, which the raw
  derivatives cannot.
* **sign agreement** - the share of cell-days where the derivative has the
  model's majority sign. A model whose derivative flips sign across the
  country is non-monotone there, and a single averaged slope is hiding it.

The last one matters more than it sounds. Galloping and frost heave both
have interior optima, so their mean derivative is near zero while their
local derivative is large and of either sign - reporting only the mean
would say "wind does not matter to galloping", which is the opposite of
true.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

OUT = Path(__file__).resolve().parent.parent / "assets" / "hazard-sensitivity.json"

# The forcing a reader can reason about, and the step used to difference
# it. Steps are physically meaningful rather than relative: half a metre
# per second of wind, a fifth of a degree, a tenth of a millimetre.
INPUTS = {
    "wind": ("wind speed", 0.5, "m/s"),
    "gust": ("gust speed", 0.5, "m/s"),
    "t_mean": ("mean temperature", 0.2, "°C"),
    "t_min": ("minimum temperature", 0.2, "°C"),
    "t_max": ("maximum temperature", 0.2, "°C"),
    "precip": ("precipitation", 0.1, "mm"),
    "snowfall": ("snowfall water equivalent", 0.1, "mm"),
    "rh": ("relative humidity", 1.0, "%"),
}


def _perturb(forcing: dict, key: str, delta: float) -> dict:
    out = dict(forcing)
    out[key] = np.asarray(forcing[key], dtype=float) + delta
    return out


def sensitivities(forcing: dict, sample: int = 4000) -> dict:
    """Central differences on every model, for every input."""
    import austria_hazards as ah

    rng = np.random.default_rng(0)
    n = np.asarray(forcing["wind"]).shape[1]
    take = rng.choice(n, size=min(sample, n), replace=False)
    small = {
        k: (v[:, take] if isinstance(v, np.ndarray) and v.ndim == 2 else v)
        for k, v in forcing.items()
    }
    for k in ("lat", "elevation", "exposure", "model_elevation"):
        if isinstance(forcing.get(k), np.ndarray) and forcing[k].ndim == 1:
            small[k] = forcing[k][take]

    base = ah.run(small)
    scales = {}
    for name, field in base.items():
        finite = np.asarray(field, float)
        finite = finite[np.isfinite(finite)]
        scales[name] = float(np.nanpercentile(finite, 99.5)) if finite.size else 1.0

    out = {name: {"inputs": {}} for name in base}
    for key, (label, step, unit) in INPUTS.items():
        if key not in small:
            continue
        hi = ah.run(_perturb(small, key, step))
        lo = ah.run(_perturb(small, key, -step))
        for name in base:
            hv = np.asarray(hi[name], float) / (scales[name] or 1.0)
            lv = np.asarray(lo[name], float) / (scales[name] or 1.0)
            bv = np.asarray(base[name], float) / (scales[name] or 1.0)
            d = (hv - lv) / (2 * step)
            ok = np.isfinite(d) & np.isfinite(bv)
            if not ok.any():
                continue
            dd = d[ok]
            x = np.asarray(small[key], float)
            x = np.broadcast_to(x, bv.shape)[ok]
            i = bv[ok]
            nz = np.abs(i) > 1e-6
            elast = float(np.mean(dd[nz] * x[nz] / i[nz])) if nz.any() else 0.0
            pos = float((dd > 0).mean())
            out[name]["inputs"][key] = {
                "label": label,
                "unit": unit,
                "d": float(np.mean(dd)),
                "d_abs": float(np.mean(np.abs(dd))),
                "elasticity": elast,
                "share_positive": pos,
                "monotone": bool(max(pos, 1 - pos) > 0.97),
            }
    for name, entry in out.items():
        ranked = sorted(
            entry["inputs"].items(), key=lambda kv: -abs(kv[1]["d_abs"])
        )
        entry["ranked"] = [k for k, _ in ranked]
    return out


def main() -> None:
    import austria_network as an
    import build_austria as ba
    import fetch_austria
    import fetch_austria_forcing
    import fetch_dem_tiles
    import h3

    net = an.build(fetch_austria.build())
    weather = json.loads(fetch_austria_forcing.WEATHER_CACHE.read_text())
    terrain = fetch_dem_tiles.fetch(9.3, 46.3, 17.3, 49.1)
    days = weather["days"]
    cells = an.cover(net.polygon, ba.GRID_RES)
    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    forcing = ba.forcing_at(ll[:, 1], ll[:, 0], weather, terrain, days)

    data = sensitivities(forcing)
    OUT.write_text(json.dumps(data, indent=1))
    print(f"{len(data)} models -> {OUT}")
    for name, d in data.items():
        top = d["ranked"][:3]
        bits = []
        for k in top:
            v = d["inputs"][k]
            bits.append(f"{k} e={v['elasticity']:+.2f}{'' if v['monotone'] else '*'}")
        print(f"  {name:24s} {'  '.join(bits)}")


if __name__ == "__main__":
    main()
