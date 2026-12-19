"""The two probabilistic claims, on the real fleet.

    ~/Documents/repos/profile/firm/.venv/bin/python tools/firm_probabilistic_run.py

* "MinT improves CRPS at every level, by 22% overall."
* "Reconciliation narrows the plant-level 80% interval by a third and drops
  its coverage from 81% to 73%."

Three windows, not two, because ``probabilistic_study`` is explicit that
residuals overlapping the scored window are leakage and inflate MinT
specifically: the analog archive is the first half of the year, the error
covariance comes from the next fifth, and the last 30% is scored. Nothing the
covariance saw is scored, and nothing scored was in the archive.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from firm_real_run import _load  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "assets" / "firm-probabilistic.json"
N_MEMBERS = 50
LAGS = (24, 48, 168)


def _analog_ensembles(hierarchy, actual, hours, archive_end):
    """Full ensembles per series, archive strictly before every target."""
    from firm.models.analog import AnalogEnsemble

    n_periods, n_series = actual.shape
    start = max(LAGS)
    ens = np.full((N_MEMBERS, n_periods, n_series), np.nan)
    for j in range(n_series):
        y = actual[:, j]
        X = np.column_stack([np.roll(y, lag) for lag in LAGS])
        X[:start] = np.nan
        usable = np.isfinite(X).all(axis=1) & np.isfinite(y)
        arch = usable.copy()
        arch[archive_end:] = False
        model = AnalogEnsemble(n_members=N_MEMBERS, window=1, match_hour=True, seed=j).fit(
            predictors=X[arch], observed=y[arch], hours=hours[arch]
        )
        target = usable.copy()
        target[:archive_end] = False
        fc = model.predict(predictors=X[target], hours=hours[target])
        ens[:, target, j] = fc.values
    scored = np.isfinite(ens).all(axis=(0, 2))
    return ens, scored


def main() -> None:
    from firm import probabilistic_study

    hierarchy, actual, dam, payload, axis = _load()
    complete = np.isfinite(actual).all(axis=1)
    actual, axis = actual[complete], axis[complete]
    hours = axis % 24
    n = actual.shape[0]

    archive_end = n // 2
    ens, scored = _analog_ensembles(hierarchy, actual, hours, archive_end)
    idx = np.flatnonzero(scored)
    split = int(0.4 * idx.size)  # of the forecast span, first 40% -> covariance
    cov_idx, score_idx = idx[:split], idx[split:]

    print(f"{n} hours total | archive {archive_end} | covariance window "
          f"{cov_idx.size} | scored {score_idx.size}")

    residuals = actual[cov_idx] - ens[:, cov_idx, :].mean(axis=0)
    study = probabilistic_study(
        hierarchy, actual[score_idx], ens[:, score_idx, :], residuals
    )

    print("\n" + study.table())

    print("\n" + "=" * 72)
    print('CLAIM  "MinT improves CRPS at every level, by 22% overall"')
    print("=" * 72)
    print(f"\nbase ensembles violate coherence by {study.coherence_before:,.1f} MW on "
          f"average - non-zero, so there is something to reconcile")

    def overall(scores):
        return float(np.mean([v.crps for v in scores.values()]))

    base_overall = overall(study.base)
    rows = []
    print(f"\n{'method':<14s} {'CRPS':>9s} {'vs base':>9s} "
          + "".join(f"{('level ' + str(lv)):>10s}" for lv in sorted(study.base, reverse=True)))
    for name, scores in [("base", study.base)] + sorted(
        study.scores.items(), key=lambda kv: overall(kv[1])
    ):
        o = overall(scores)
        skill = 0.0 if name == "base" else 1 - o / base_overall
        per_level = {str(lv): scores[lv].crps for lv in scores}
        rows.append({"method": name, "crps": o, "skill": skill, "by_level": per_level,
                     "leaf_coverage_80": scores[0].coverage_80,
                     "leaf_width_80": scores[0].width_80})
        print(f"{name:<14s} {o:>9.2f} {skill:>8.1%} "
              + "".join(f"{scores[lv].crps:>10.2f}" for lv in sorted(scores, reverse=True)))

    print("\n" + "=" * 72)
    print('CLAIM  "reconciliation narrows the leaf 80% interval by a third, '
          "coverage 81% -> 73%\"")
    print("=" * 72)
    width_rows = []
    b = study.base[0]
    print(f"\n{'method':<14s} {'leaf 80% width':>15s} {'coverage':>10s} "
          f"{'vs base width':>14s} {'gap to nominal':>15s}")
    for name, scores in [("base", study.base)] + list(study.scores.items()):
        lf = scores[0]
        width_rows.append({"method": name, "width_80": lf.width_80,
                           "coverage_80": lf.coverage_80})
        rel = "" if name == "base" else f"{lf.width_80 / b.width_80 - 1:+.1%}"
        print(f"{name:<14s} {lf.width_80:>15.1f} {lf.coverage_80:>9.1%} "
              f"{rel:>14s} {lf.coverage_gap:>+14.1f}pp")

    OUT.write_text(json.dumps(
        {"crps": rows, "intervals": width_rows,
         "coherence_before": float(study.coherence_before),
         "n_scored": int(score_idx.size), "n_cov": int(cov_idx.size)},
        separators=(",", ":"), default=float))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e3:.1f} kB")


if __name__ == "__main__":
    main()
