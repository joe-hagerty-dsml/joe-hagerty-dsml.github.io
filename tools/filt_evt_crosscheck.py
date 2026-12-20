"""Does the browser EVT engine agree with filt?

    ~/Documents/repos/profile/filt/.venv/bin/python tools/filt_evt_crosscheck.py

``tools/filt_evt_model.js`` re-implements filt's generalized Pareto fit so the
tail playground can run in a page. That is a second implementation of work this
suite already does correctly, and a second implementation is worth exactly as
much as the evidence that it agrees with the first.

Everything compared here is deterministic - a likelihood, an optimizer on a
unimodal objective, and a grid inversion - so the agreement should be tight.
Where it is not, the JS is wrong.
"""

from __future__ import annotations

import json
import subprocess
import warnings
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "filt_evt_model.js"
ASSET = HERE.parent / "assets" / "caiso-dam.json"


def main() -> None:
    from filt.evt import gpd_mle, gpd_nll, gpd_profile_interval, peaks_over_threshold

    payload = json.loads(ASSET.read_text())
    worst = {"nll": 0.0, "xi": 0.0, "beta": 0.0, "loglik": 0.0, "prof_lo": 0.0, "prof_hi": 0.0}
    rows = []
    nonfinite: list[tuple] = []
    unconverged: list[tuple] = []

    for label, node in payload["nodes"].items():
        prices = np.array(node["values"], dtype=float)
        prices = prices[np.isfinite(prices)]
        for q in (0.90, 0.95, 0.98, 0.99):
            u = float(np.quantile(prices, q))
            y = peaks_over_threshold(prices, u)
            if y.size < 20:
                continue

            py_fit = gpd_mle(y)
            if not py_fit["converged"]:
                unconverged.append((label, u, int(y.size), py_fit["xi"], py_fit["beta"]))
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                py_prof = gpd_profile_interval(y, span=1.2)
            # A likelihood value away from the optimum, to check the objective
            # itself rather than only the optimizer's answer.
            probe_nll = gpd_nll((0.25, float(np.mean(y))), y)

            script = f"""
            const M = require({str(ENGINE)!r});
            const y = Float64Array.from({json.dumps([float(v) for v in y])});
            const fit = M.gpdMle(y);
            const prof = M.profileInterval(fit, y, {{span: 1.2}});
            process.stdout.write(JSON.stringify({{
              xi: fit.xi, beta: fit.beta, loglik: fit.loglik,
              prof: [prof.lo, prof.hi], truncated: prof.truncated,
              probe: M.gpdNll(0.25, {float(np.mean(y))!r}, y),
            }}));
            """
            js = json.loads(
                subprocess.run(["node", "-e", script], capture_output=True,
                               text=True, check=True).stdout
            )

            def rel(a, b):
                return abs(a - b) / max(abs(b), 1e-12)

            d = {
                "nll": rel(js["probe"], probe_nll),
                "xi": abs(js["xi"] - py_fit["xi"]),
                "beta": rel(js["beta"], py_fit["beta"]),
                "loglik": rel(js["loglik"], py_fit["loglik"]),
                "prof_lo": abs(js["prof"][0] - py_prof[0]),
                "prof_hi": abs(js["prof"][1] - py_prof[1]),
            }
            for k, v in d.items():
                # Not `v if isfinite(v) else 0.0`. The first version of this
                # script did that, and a non-finite difference is the strongest
                # disagreement there is - zeroing it hid the two fits where
                # Python returns loglik = -inf and reports converged = False.
                if not np.isfinite(v):
                    nonfinite.append((label, u, k))
                    continue
                worst[k] = max(worst[k], v)
            rows.append((label, u, int(y.size), py_fit["xi"], js["xi"], d))
            print(f"{label:6s} u={u:7.1f} n={y.size:5d}  "
                  f"xi py={py_fit['xi']:+.4f} js={js['xi']:+.4f} (d={d['xi']:.1e})  "
                  f"profile py=[{py_prof[0]:+.3f},{py_prof[1]:+.3f}] "
                  f"js=[{js['prof'][0]:+.3f},{js['prof'][1]:+.3f}]")

    print("\nworst case across every threshold and node:")
    print(f"  log-likelihood at a probe point   {worst['nll']:.2e}  (relative)")
    print(f"  fitted xi                         {worst['xi']:.2e}  (absolute)")
    print(f"  fitted beta                       {worst['beta']:.2e}  (relative)")
    print(f"  maximized log-likelihood          {worst['loglik']:.2e}  (relative)")
    print(f"  profile interval, lower endpoint  {worst['prof_lo']:.2e}  (absolute)")
    print(f"  profile interval, upper endpoint  {worst['prof_hi']:.2e}  (absolute)")
    print(f"\n{len(rows)} fits compared.")
    if nonfinite:
        print(f"\n{len(nonfinite)} non-finite comparisons, excluded from the worst case "
              "above and listed because that is the whole point:")
        for label, u, k in nonfinite:
            print(f"  {label} u={u:.1f}: {k}")
    if unconverged:
        print(f"\n{len(unconverged)} fits where filt reported converged = False:")
        for label, u, n, xi, beta in unconverged:
            bound = -beta / xi if xi < 0 else float("inf")
            print(f"  {label} u={u:.1f} n={n}: xi={xi:+.4f} beta={beta:.1f}, "
                  f"implied upper bound {bound:.0f} - the returned point is outside "
                  "the support of its own likelihood")


if __name__ == "__main__":
    main()
