"""firm's claims, tested against a settled year of CAISO renewables.

    ~/Documents/repos/profile/firm/.venv/bin/python tools/firm_real_run.py

Four things this library says about itself, every one of them currently
measured on a simulated fleet:

1. Adding site-level quantiles overstates the fleet p99 by 22%.
2. MinT improves CRPS at every level, by 22% overall.
3. MinT loses to OLS on a small hierarchy with a short history.
4. Reconciliation narrows the plant-level 80% interval by a third and drops
   its coverage from 81% to 73%.

The fleet here is CAISO's: three trading hubs by two resource types, which
sum to the hub and then to the ISO - ten series over a genuine three-level
structure. Truth is CAISO's own metering. Claim 1 needs no forecasting at all,
which is why it is the cleanest of the four to settle.

Base forecasts are produced *independently per series*, every one by the same
method, which is the standard hierarchical-forecasting setup: it is the only
arrangement that isolates what reconciliation does from what the forecaster
does. CAISO's own day-ahead forecast is reported beside it as context, not as
the base - it exists only at the leaves, so summing it would give coherent
aggregates and nothing to reconcile.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ASSET = Path(__file__).resolve().parent.parent / "assets" / "caiso-renewables.json"
OUT = Path(__file__).resolve().parent.parent / "assets" / "firm-reconciliation.json"

TRAIN = 0.7
N_SCENARIOS = 200


def _load():
    from firm import Hierarchy

    payload = json.loads(ASSET.read_text())
    spec = payload["hierarchy"]
    hierarchy = Hierarchy(leaves=spec["leaves"], parents=spec["parents"])

    # One hour axis for both views, taken from the metered series, which is
    # the only one that covers the year. The DAM view publishes 8,088 of the
    # 8,760 intervals, so aligning by position would compare a forecast to
    # the wrong hour - silently, and with a plausible answer.
    axis = sorted({h for name in spec["leaves"] for h in payload["views"]["ACTUAL"][name]["hours"]})
    at = {h: i for i, h in enumerate(axis)}

    def matrix(view: str) -> np.ndarray:
        block = payload["views"][view]
        out = np.full((len(axis), len(spec["leaves"])), np.nan)
        for j, name in enumerate(spec["leaves"]):
            for h, v in zip(block[name]["hours"], block[name]["values"], strict=True):
                if v is not None and h in at:
                    out[at[h], j] = v
        return out

    actual_leaves = matrix("ACTUAL")
    dam_leaves = matrix("DAM")
    S = hierarchy.summing_matrix()
    # Aggregates are built from the leaves, which is what the structure means.
    actual = actual_leaves @ S.T
    dam = dam_leaves @ S.T
    return hierarchy, actual, dam, payload, np.asarray(axis)


def claim_quantiles_do_not_add(hierarchy, actual) -> dict:
    """Adding the leaves' own p99 overstates the fleet's p99 - by how much?

    No forecasting involved: this is a property of the observed fleet. Summing
    quantiles assumes every site peaks in the same interval, so the gap is a
    direct measure of how far the fleet is from perfect dependence.
    """
    names = hierarchy.names
    iso = names.index("CAISO")
    leaf_idx = [names.index(n) for n in hierarchy.leaves]

    rows = []
    for q in (0.9, 0.95, 0.99, 0.999):
        summed = sum(np.nanquantile(actual[:, i], q) for i in leaf_idx)
        true = np.nanquantile(actual[:, iso], q)
        rows.append(
            {
                "quantile": q,
                "summed_leaves": float(summed),
                "true_fleet": float(true),
                "overstatement": float(summed / true - 1.0),
            }
        )

    # Same question one level up, where there are only two children per hub:
    # fewer, larger, more correlated components should overstate less.
    hub_rows = []
    for hub in sorted(h for h in hierarchy.parents if h != "CAISO"):
        kids = [names.index(k) for k in hierarchy.parents[hub]]
        summed = sum(np.nanquantile(actual[:, i], 0.99) for i in kids)
        true = np.nanquantile(actual[:, names.index(hub)], 0.99)
        hub_rows.append(
            {"hub": hub, "summed": float(summed), "true": float(true),
             "overstatement": float(summed / true - 1.0)}
        )

    print("\n" + "=" * 72)
    print('CLAIM  "adding site quantiles overstates this fleet\'s p99 by 22%"')
    print("=" * 72)
    print(f"\n{'quantile':>10s} {'sum of leaves':>15s} {'true fleet':>12s} {'overstated by':>15s}")
    for r in rows:
        print(f"{r['quantile']:>10.3f} {r['summed_leaves']:>15.0f} {r['true_fleet']:>12.0f} "
              f"{r['overstatement']:>14.1%}")
    print("\nOne level down, summing two fuels into a hub:")
    for r in hub_rows:
        print(f"  {r['hub']:6s} {r['summed']:>9.0f} vs {r['true']:>9.0f}  {r['overstatement']:>8.1%}")
    return {"fleet": rows, "hubs": hub_rows}


def _base_forecasts(hierarchy, actual, hours, n_train):
    """One independent forecast per series, all by the same method.

    Produced over the whole span, not just the test window: the study
    estimates the error covariance from training-window residuals, so it
    needs real forecasts there. Those are in-sample, which is what MinT
    assumes - the covariance is a property of the forecaster, estimated on
    the data the forecaster has seen.
    """
    from firm.models.climatology import HourlyClimatology

    n_periods, n_series = actual.shape
    point = np.empty((n_periods, n_series))
    ensembles = np.empty((n_series, N_SCENARIOS, n_periods - n_train))
    for j in range(n_series):
        y = actual[:n_train, j]
        keep = np.isfinite(y)
        model = HourlyClimatology(seed=j).fit(y[keep], hours[:n_train][keep])
        full = model.predict(hours, np.arange(n_periods), n_scenarios=N_SCENARIOS)
        point[:, j] = full.values.mean(axis=0)
        ensembles[j] = full.values[:, n_train:]
    return point, ensembles, slice(n_train, n_periods)


def _analog_forecasts(hierarchy, actual, hours, archive_end):
    """A forecaster whose output is genuinely incoherent.

    Climatology is linear in the data, so the mean of the ISO forecast is
    already the sum of the leaf forecasts and reconciliation has nothing to
    correct. An analog ensemble is not: it picks the historical hours that
    most resemble the current trajectory *of that series*, and the hours it
    picks for the ISO are not the hours it picks for a leaf. That is the
    situation hierarchical reconciliation exists for, and the realistic one -
    a system operator's aggregate forecast is not the sum of its site models.

    Predictors are the series' own lagged output at 24, 48 and 168 hours,
    which is what a day-ahead forecast actually has. The archive ends before
    anything that gets scored, so every forecast here is out of sample and
    the error covariance is estimated on out-of-sample residuals.
    """
    from firm.models.analog import AnalogEnsemble

    n_periods, n_series = actual.shape
    lags = (24, 48, 168)
    start = max(lags)
    point = np.full((n_periods, n_series), np.nan)

    for j in range(n_series):
        y = actual[:, j]
        X = np.column_stack([np.roll(y, lag) for lag in lags])
        X[:start] = np.nan
        usable = np.isfinite(X).all(axis=1) & np.isfinite(y)
        arch = usable.copy()
        arch[archive_end:] = False
        model = AnalogEnsemble(n_members=25, window=1, match_hour=True, seed=j).fit(
            predictors=X[arch], observed=y[arch], hours=hours[arch]
        )
        target = usable.copy()
        target[:archive_end] = False
        fc = model.predict(predictors=X[target], hours=hours[target])
        point[target, j] = fc.values.mean(axis=0)

    scored = np.isfinite(point).all(axis=1)
    return point, scored


def _ladder(label, note, hierarchy, actual, base, rows_out):
    from firm import reconciliation_study

    print("\n" + "=" * 72)
    print(f"RECONCILIATION  {label}")
    print("=" * 72)
    print(note)
    study = reconciliation_study(hierarchy, actual, base, train=TRAIN)
    print(f"\n{'method':<14s} {'RMSE':>9s} {'skill vs base':>14s} "
          f"{'leaves':>9s} {'hubs':>9s} {'ISO':>9s} {'shrinkage':>10s}")
    ordered = [("base", study.base)] + sorted(study.scores.items(), key=lambda kv: kv[1].rmse)
    for name, sc in ordered:
        lv = {k: v.rmse for k, v in sc.by_level.items()}
        rows_out.append({
            "regime": label, "method": name, "rmse": sc.rmse,
            "skill": sc.skill_vs_base,
            "by_level": {str(k): v.rmse for k, v in sc.by_level.items()},
            "shrinkage": sc.shrinkage,
        })
        print(f"{name:<14s} {sc.rmse:>9.1f} {sc.skill_vs_base:>13.1%} "
              f"{lv.get(0, float('nan')):>9.1f} {lv.get(1, float('nan')):>9.1f} "
              f"{lv.get(2, float('nan')):>9.1f} "
              f"{'' if sc.shrinkage is None else format(sc.shrinkage, '.3f'):>10s}")
    print(f"\nbest overall: {study.best()}   best at the ISO level: {study.best(level=2)}")
    return study


def main() -> None:
    from firm import reconciliation_study

    hierarchy, actual, dam, payload, axis = _load()

    # One metered hour is missing from ZP26_Wind, which makes that row's
    # aggregates nan and poisons every RMSE computed over the column. Dropped
    # rather than filled: inventing a value to keep a row is the thing this
    # suite spends its time catching.
    complete = np.isfinite(actual).all(axis=1)
    dropped = int((~complete).sum())
    if dropped:
        print(f"dropping {dropped} hour(s) with an unpublished leaf value")
        actual, dam, axis = actual[complete], dam[complete], axis[complete]

    n_periods = actual.shape[0]
    # Hour of day from the real timestamp, not from position - the two
    # differ the moment a single interval is missing.
    hours = axis % 24
    n_train = int(TRAIN * n_periods)

    print(f"CAISO renewables, {n_periods} hours, {hierarchy.n_series} series "
          f"({len(hierarchy.leaves)} leaves)")
    print(f"series: {', '.join(hierarchy.names)}")

    results: dict[str, object] = {"n_periods": n_periods, "n_train": n_train}
    results["quantiles"] = claim_quantiles_do_not_add(hierarchy, actual)

    # ----------------------------------------------------------------
    point, ensembles, test = _base_forecasts(hierarchy, actual, hours, n_train)
    truth_test = actual[test]

    rows: list[dict] = []
    _ladder(
        "climatology everywhere",
        "The same linear forecaster at every level. Its ISO prediction is\n"
        "already the sum of its leaf predictions, so the base is coherent and\n"
        "there is nothing to reconcile. The row to read is the skill column.",
        hierarchy, actual, point, rows,
    )

    # ---------------------------------------------------------------
    archive_end = n_periods // 2
    analog, scored = _analog_forecasts(hierarchy, actual, hours, archive_end)
    keep = scored
    print(f"\nanalog regime: archive is the first {archive_end} hours; "
          f"{int(keep.sum())} hours forecast out of sample")
    study = _ladder(
        "analog ensemble per series",
        "A forecaster that is not linear in the data: the historical hours it\n"
        "matches for the ISO are not the hours it matches for a leaf, so the\n"
        "base forecasts genuinely disagree across levels.",
        hierarchy, actual[keep], analog[keep], rows,
    )
    results["reconciliation"] = rows
    results["best_overall"] = study.best()
    results["best_at_iso"] = study.best(level=2)
    results["analog_hours"] = int(keep.sum())

    # ----------------------------------------------------------------
    # CAISO's own day-ahead forecast, for scale. Coherent by construction,
    # so it is a benchmark rather than a rung on the ladder.
    dam_rmse = float(np.sqrt(np.nanmean((dam[test] - truth_test) ** 2)))
    iso = hierarchy.names.index("CAISO")
    dam_iso = float(np.sqrt(np.nanmean((dam[test, iso] - truth_test[:, iso]) ** 2)))
    print(f"\nCAISO's own day-ahead forecast over the same window: "
          f"RMSE {dam_rmse:.1f} MW overall, {dam_iso:.1f} MW at the ISO level")
    results["caiso_dam"] = {"rmse": dam_rmse, "rmse_iso": dam_iso}

    OUT.write_text(json.dumps(results, separators=(",", ":"), default=float))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e3:.1f} kB")


if __name__ == "__main__":
    main()
