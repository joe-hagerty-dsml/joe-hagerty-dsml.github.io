"""Do filt's backends agree on real series, and by how much?

    ~/Documents/repos/profile/filt/.venv/bin/python tools/filt_backend_run.py

The depth plan said this was "already tested in CI - surface it." It was not.
``tests/test_backend.py`` sets ``BACKENDS = available_backends()`` at import
time and CI installs only ``.[dev]``, so the accelerated backends are absent
there: the tests parametrized over ``BACKENDS`` run once, numpy against numpy,
and the three parametrized over ``OTHERS`` collect zero cases and never run at
all. An empty parametrize list does not fail - it quietly collects nothing.

So this runs the kernels on real inputs under every backend present and
reports the worst-case relative difference against numpy. Real inputs matter
here for a specific reason: the test fixtures are ``default_rng`` draws on the
order of unity, and a Kalman recursion on a series that spans $-67 to $614
exercises a different part of the floating-point range.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

PRICES = Path(__file__).resolve().parent.parent / "assets" / "caiso-dam.json"
RENEW = Path(__file__).resolve().parent.parent / "assets" / "caiso-renewables.json"
OUT = Path(__file__).resolve().parent.parent / "assets" / "filt-backends.json"


def _rel(a, b) -> float:
    """Worst-case relative difference, guarded for near-zero references."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    scale = np.maximum(np.abs(b), 1e-12)
    return float(np.nanmax(np.abs(a - b) / scale))


def main() -> None:
    import filt.backend as bk
    from filt.kalman import KalmanFilter
    from filt.scoring import coverage, crps_ensemble, pinball_loss

    prices = np.array(json.loads(PRICES.read_text())["nodes"]["SP15"]["values"], dtype=float)
    prices = prices[np.isfinite(prices)]
    renew = json.loads(RENEW.read_text())["views"]["ACTUAL"]["SP15_Solar"]["values"]
    renew = np.array([v for v in renew if v is not None], dtype=float)

    backends = bk.available_backends()
    print(f"backends present: {backends}")
    print(f"inputs: SP15 price {prices.size} hours, ${prices.min():.0f} to "
          f"${prices.max():.0f}; SP15 solar {renew.size} hours, "
          f"{renew.min():.0f} to {renew.max():.0f} MW")

    # A local-level model on the price series: the recursion that actually
    # accumulates floating-point error, over 17,544 steps.
    kf = KalmanFilter(F=[[1.0]], H=[[1.0]], Q=[[25.0]], R=[[100.0]])
    rng = np.random.default_rng(0)
    ens = renew[None, :] + rng.normal(0, 150.0, (60, renew.size))

    def kernels():
        return {
            "kalman x (17,544 steps)": kf.filter(prices, x0=[prices[0]], P0=[[1.0]])["x"],
            "kalman loglik": kf.filter(prices, x0=[prices[0]], P0=[[1.0]])["loglik"],
            "crps_ensemble": crps_ensemble(renew, ens),
            "crps chunked": crps_ensemble(renew, ens, chunk=7),
            "pinball q10": pinball_loss(renew, np.quantile(ens, 0.1, axis=0), 0.1),
            "pinball q90": pinball_loss(renew, np.quantile(ens, 0.9, axis=0), 0.9),
            "coverage 80%": coverage(
                renew, np.quantile(ens, 0.1, axis=0), np.quantile(ens, 0.9, axis=0)
            ),
        }

    with bk.use_backend("numpy"):
        reference = kernels()

    rows = []
    for name in backends:
        if name == "numpy":
            continue
        with bk.use_backend(name):
            got = kernels()
        print(f"\nnumpy against {name}:")
        print(f"  {'kernel':<26s} {'numpy':>16s} {'worst rel. diff':>17s}")
        for key, ref in reference.items():
            d = _rel(bk.to_numpy(got[key]), np.asarray(bk.to_numpy(ref)))
            shown = float(np.ravel(bk.to_numpy(ref))[0]) if np.ndim(ref) else float(ref)
            rows.append({"backend": name, "kernel": key, "rel_diff": d})
            print(f"  {key:<26s} {shown:>16.6f} {d:>17.3e}")
        worst = max(r["rel_diff"] for r in rows if r["backend"] == name)
        print(f"  worst case across kernels: {worst:.3e}")

    # Where the equivalence stops. Bit-identical at float64 is a statement
    # about CPU double precision and nothing else; the comparison a reader
    # needs is the one that fails.
    print("\n" + "=" * 60)
    print("the same kernels at single precision")
    print("=" * 60)
    for name in backends:
        with bk.use_backend(name, precision="float32"):
            got = kernels()
        worst = 0.0
        for key, ref in reference.items():
            d = _rel(bk.to_numpy(got[key]), np.asarray(bk.to_numpy(ref)))
            rows.append({"backend": f"{name}/float32", "kernel": key, "rel_diff": d})
            worst = max(worst, d)
        print(f"  {name + ', float32 against numpy float64':<44s} worst {worst:.3e}")

    if len(backends) == 1:
        print("\nOnly numpy is present, so nothing was compared. That is exactly the "
              "condition CI runs in.")

    OUT.write_text(json.dumps({"backends": backends, "rows": rows},
                              separators=(",", ":"), default=float))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e3:.1f} kB")


if __name__ == "__main__":
    main()
