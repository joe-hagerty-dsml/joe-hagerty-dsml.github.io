"""filt's EVT claims, on real CAISO price exceedances.

    ~/Documents/repos/profile/filt/.venv/bin/python tools/filt_tails_run.py

The page claims a profile-likelihood interval beats a Wald interval when the
parameter is a tail index. That is a textbook statement and it is almost always
shown on simulated data where the answer is known. This measures it on two
settled years of CAISO day-ahead prices at three nodes - by how much, at which
thresholds, and where it stops mattering.

The threshold choice is the central practical difficulty in extreme value
theory: too low and the generalized Pareto approximation does not hold, too
high and there is nothing left to fit. Every number below is reported against
the threshold that produced it, because a shape parameter quoted without one
is not a measurement.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ASSET = Path(__file__).resolve().parent.parent / "assets" / "caiso-dam.json"
OUT = Path(__file__).resolve().parent.parent / "assets" / "filt-tails.json"


def _wald_interval(y: np.ndarray, xi: float, beta: float, level: float = 0.95):
    """Wald interval for xi from the observed information.

    Second differences of the negative log-likelihood rather than an analytic
    Hessian: the point is to reproduce what a practitioner gets from a generic
    optimizer, which is this.
    """
    from scipy.stats import norm

    from filt.evt import gpd_nll

    h_xi = max(1e-4, abs(xi) * 1e-3)
    h_b = max(1e-4, abs(beta) * 1e-3)

    def f(a, b):
        return gpd_nll((a, b), y)

    fxx = (f(xi + h_xi, beta) - 2 * f(xi, beta) + f(xi - h_xi, beta)) / h_xi**2
    fbb = (f(xi, beta + h_b) - 2 * f(xi, beta) + f(xi, beta - h_b)) / h_b**2
    fxb = (
        f(xi + h_xi, beta + h_b) - f(xi + h_xi, beta - h_b)
        - f(xi - h_xi, beta + h_b) + f(xi - h_xi, beta - h_b)
    ) / (4 * h_xi * h_b)
    info = np.array([[fxx, fxb], [fxb, fbb]])
    if not np.all(np.isfinite(info)):
        return (float("nan"), float("nan"))
    try:
        cov = np.linalg.inv(info)
    except np.linalg.LinAlgError:
        return (float("nan"), float("nan"))
    se = float(np.sqrt(max(cov[0, 0], 0.0)))
    z = norm.ppf(0.5 + level / 2)
    return (xi - z * se, xi + z * se)


def main() -> None:
    from filt.evt import gpd_mle, gpd_profile_interval, peaks_over_threshold, return_level

    payload = json.loads(ASSET.read_text())
    out: dict[str, object] = {"nodes": {}}

    for label, node in payload["nodes"].items():
        prices = np.array(node["values"], dtype=float)
        prices = prices[np.isfinite(prices)]
        print("\n" + "=" * 86)
        print(f"{label}  ({node['node']})  {prices.size} hours, "
              f"max ${prices.max():.0f}/MWh")
        print("=" * 86)
        print(f"\n{'threshold':>10s} {'n':>6s} {'xi':>8s} {'beta':>8s} "
              f"{'Wald 95%':>18s} {'profile 95%':>18s} {'width ratio':>12s} "
              f"{'1-in-10y':>10s}")

        rows = []
        for q in (0.90, 0.95, 0.98, 0.99, 0.995, 0.999):
            u = float(np.quantile(prices, q))
            y = peaks_over_threshold(prices, u)
            if y.size < 20:
                continue
            fit = gpd_mle(y)
            xi, beta = fit["xi"], fit["beta"]
            wlo, whi = _wald_interval(y, xi, beta)
            plo, phi = gpd_profile_interval(y, span=1.2)
            ratio = (phi - plo) / (whi - wlo) if np.isfinite(whi - wlo) else float("nan")
            zeta = y.size / prices.size
            rl = return_level(
                xi, beta, u, exceedance_rate=zeta, return_period=10 * 8760
            )
            rows.append({
                "quantile": q, "threshold": u, "n": int(y.size),
                "xi": xi, "beta": beta, "converged": bool(fit["converged"]),
                "wald": [wlo, whi], "profile": [plo, phi],
                "width_ratio": ratio, "return_level_10y": rl,
            })
            print(f"{u:>10.1f} {y.size:>6d} {xi:>8.3f} {beta:>8.2f} "
                  f"[{wlo:>7.3f},{whi:>7.3f}] [{plo:>7.3f},{phi:>7.3f}] "
                  f"{ratio:>12.2f} {rl:>10.0f}")
        out["nodes"][label] = rows

    OUT.write_text(json.dumps(out, separators=(",", ":"), default=float))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e3:.1f} kB")


if __name__ == "__main__":
    main()
