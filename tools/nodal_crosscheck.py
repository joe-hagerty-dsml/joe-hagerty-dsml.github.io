"""Does the browser engine agree with the library?

``tools/nodal_eval_model.js`` re-implements nodal's models and filt's scores
so the page can be interactive. That is a second implementation of work this
suite already does correctly, and a second implementation is worth exactly as
much as the evidence that it agrees with the first.

Run with nodal's interpreter, which has ``nodal``, ``filt`` and ``mkt``:

    ~/Documents/repos/profile/nodal/.venv/bin/python tools/nodal_crosscheck.py

Three comparisons, in descending order of how exact they should be:

1. **The seasonal profile.** Pure arithmetic over medians, no randomness.
   These must agree to floating point, and a disagreement means the
   hour-of-week arithmetic or the tie-breaking differs.
2. **Point forecasts.** The hour-of-week center and the seasonal-naive path
   are deterministic given a training window. Same standard.
3. **CRPS of the stochastic models.** These cannot agree exactly: numpy's
   PCG64 and the page's mulberry32 are different streams, so the two draw
   different paths from the same fitted parameters. What must agree is the
   *score*, to within Monte Carlo error - and the error is estimated here
   rather than asserted, by re-running the Python side at several seeds and
   taking the spread of its own answers as the yardstick.
"""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "nodal_eval_model.js"

NODE = "TH_NP15_GEN-APND"
START = datetime(2025, 1, 1, tzinfo=UTC)
END = datetime(2025, 4, 1, tzinfo=UTC)  # a quarter is plenty to compare on

HORIZON = 24
INITIAL = 24 * 45
SCENARIOS = 200


def _prices() -> tuple[np.ndarray, np.ndarray]:
    from nodal.iso import MktSource

    index, prices = MktSource().hourly("CAISO", NODE, START.strftime("%Y-%m-%d"),
                                       END.strftime("%Y-%m-%d"))
    return index, prices


def _js(payload: dict) -> dict:
    """Run one comparison through node and return its answer."""
    script = f"""
    const M = require({str(ENGINE)!r});
    const inp = {json.dumps(payload)};
    const prices = Float64Array.from(inp.prices);
    const out = {{}};

    // 1. the profile, fitted on the same training window
    const trainHours = Float64Array.from(
      {{length: inp.trainEnd}}, (_, i) => inp.startHour + i);
    const prof = M.fitProfile(prices.subarray(0, inp.trainEnd), trainHours);
    out.level = prof.level;
    out.profile = Array.from(prof.profile);

    // 2. point forecasts over the first test window
    const testHours = Float64Array.from(
      {{length: inp.horizon}}, (_, h) => inp.startHour + inp.testStart + h);
    const center = Array.from(testHours, (h) => prof.expected(h));
    out.center = center;

    const naive = M.MODELS.naive();
    naive.fit(prices.subarray(0, inp.trainEnd), trainHours);
    out.naivePath = Array.from(
      naive.predict(testHours, 1, M.rngFrom(0))[0]);

    // 3. the jump diffusion fitted on exactly the window Python uses.
    // Taking these from runBacktest instead compares the *last* fold's
    // parameters against Python's *first*, which looks like a broken
    // estimator and is a broken comparison.
    const jd = M.MODELS.jump({{threshold: 3, reversionWindow: 3}});
    jd.fit(prices.subarray(0, inp.trainEnd), trainHours);
    out.fitted = Object.assign({{}}, jd.params);

    // 4. fitted jump-diffusion parameters and the pooled CRPS.
    // Keyed under `scores` rather than at the top level: one of the
    // model names is 'profile', which silently overwrote the seasonal
    // profile array above and made the first comparison compare a
    // profile against a dict of scores.
    out.scores = {{}};
    for (const model of ['naive', 'profile', 'jump']) {{
      const run = M.runBacktest(prices, inp.startHour, {{
        model, horizon: inp.horizon, initial: inp.trainEnd, step: inp.horizon,
        embargo: 0, nScenarios: inp.scenarios, seed: 11,
        threshold: 3, reversionWindow: 3,
      }});
      out.scores[model] = {{
        crps: M.crpsEnsemble(run.truth, run.ens),
        foldMean: run.foldCrps.reduce((a, b) => a + b, 0) / run.foldCrps.length,
        nFolds: run.nFolds,
        fitted: run.fitted || null,
      }};
    }}
    process.stdout.write(JSON.stringify(out));
    """
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def main() -> None:
    index, prices = _prices()
    start_hour = int(index[0].astype("datetime64[h]").astype(np.int64))
    n = prices.size
    print(f"{NODE}  {n} hours  {START:%Y-%m-%d} to {END:%Y-%m-%d}")

    payload = {
        "prices": [float(v) for v in prices],
        "startHour": start_hour,
        "trainEnd": INITIAL,
        "testStart": INITIAL,
        "horizon": HORIZON,
        "scenarios": SCENARIOS,
    }
    js = _js(payload)

    # ---------------------------------------------------------------- 1
    from nodal.models.seasonal import HourOfWeekProfile, hour_of_week

    prof = HourOfWeekProfile().fit(prices[:INITIAL], index[:INITIAL])
    d_level = abs(prof.level - js["level"])
    d_prof = np.max(np.abs(prof.profile - np.array(js["profile"])))
    print("\n1. the seasonal profile")
    print(f"   level          python {prof.level:10.4f}   js {js['level']:10.4f}   d {d_level:.2e}")
    print(f"   profile, worst of 168 buckets                        d {d_prof:.2e}")

    hw_py = hour_of_week(index[:5])
    print(f"   hour-of-week   python {list(hw_py)}")

    # ---------------------------------------------------------------- 2
    test = slice(INITIAL, INITIAL + HORIZON)
    centre_py = prof.expected(index[test])
    d_centre = np.max(np.abs(centre_py - np.array(js["center"])))

    from nodal.models.baselines import SeasonalNaive

    naive = SeasonalNaive().fit(prices[:INITIAL])
    path_py = naive.predict(HORIZON, index[test], n_scenarios=1).values[0]
    d_naive = np.max(np.abs(path_py - np.array(js["naivePath"])))
    print("\n2. point forecasts over the first test window")
    print(f"   hour-of-week center, worst of {HORIZON} hours            d {d_centre:.2e}")
    print(f"   seasonal-naive path, worst of {HORIZON} hours            d {d_naive:.2e}")

    # ---------------------------------------------------------------- 3
    from nodal import MeanRevertingJumpDiffusion, RollingOrigin, evaluate
    from nodal.models.seasonal import HourOfWeekProfile as Prof

    jd = MeanRevertingJumpDiffusion().fit(prices[:INITIAL], index[:INITIAL])
    print("\n3. jump diffusion, fitted on the same window - deterministic, so exact")
    fitted = js["fitted"]
    for name, got in (
        ("alpha", "alpha"), ("mu", "mu"), ("sigma", "sigma"),
        ("lam", "lam"), ("jump_scale", "jumpScale"), ("jump_sign", "jumpSign"),
    ):
        py = getattr(jd, name)
        js_val = fitted.get(got, float("nan"))
        rel = abs(py - js_val) / max(abs(py), 1e-12)
        print(f"   {name:11s}   python {py:10.4f}   js {js_val:10.4f}   rel {rel:.2e}")

    splitter = RollingOrigin(horizon=HORIZON, initial=INITIAL, step=HORIZON)
    print(f"\n5. pooled CRPS, {splitter.n_folds(n)} folds python / {js['scores']['jump']['nFolds']} js")

    # The Python side is re-run at several seeds so its own spread becomes
    # the tolerance, rather than a tolerance being chosen to pass.
    spread = []
    for seed in (0, 1, 2, 3, 4):
        model = MeanRevertingJumpDiffusion(seed=seed)
        spread.append(evaluate(prices, model, splitter, index, n_scenarios=SCENARIOS)["crps"])
    lo, hi = min(spread), max(spread)
    print(f"   jump diffusion   python {np.mean(spread):8.4f}  "
          f"(seeds 0-4 span {lo:.4f}-{hi:.4f})")
    print(f"                    js     {js['scores']['jump']['foldMean']:8.4f}")
    inside = lo - (hi - lo) <= js["scores"]["jump"]["foldMean"] <= hi + (hi - lo)
    print(f"   js within the python seed spread, widened by its own width: {inside}")

    for name, model in (("seasonal naive", SeasonalNaive()),
                        ("hour-of-week", _ProfileForecaster())):
        got = evaluate(prices, model, splitter, index, n_scenarios=SCENARIOS)["crps"]
        key = "naive" if "naive" in name else "profile"
        print(f"   {name:16s} python {got:8.4f}   js {js['scores'][key]['foldMean']:8.4f}   "
              f"rel {abs(got - js['scores'][key]['foldMean']) / got:.3%}")

    _ = Prof  # imported for the symmetry of the comparison above


class _ProfileForecaster:
    """The hour-of-week profile as a forecaster, which the library does not ship.

    ``HourOfWeekProfile`` is a transform rather than a model - every stochastic
    model in nodal uses it to deseasonalize and then forecasts the residual.
    Scoring the profile alone is still worth doing, because it is the honest
    benchmark: the skill a model claims over seasonal naive is mostly the
    profile's, and separating the two says how much the stochastic part earned.
    """

    def __init__(self) -> None:
        self._prof = None
        self._spread = 0.0

    def fit(self, y, index):
        from nodal.models.jump_diffusion import _robust_sigma
        from nodal.models.seasonal import HourOfWeekProfile

        self._prof = HourOfWeekProfile().fit(y, index)
        self._spread = _robust_sigma(self._prof.transform(y, index))
        return self

    def predict(self, horizon, index, n_scenarios=200):
        from filt import ScenarioSet

        center = self._prof.expected(index)
        rng = np.random.default_rng(0)
        draws = center[None, :] + rng.normal(0, self._spread, (n_scenarios, horizon))
        return ScenarioSet(draws, index, "USD/MWh", {"model": "hour_of_week_profile"})


if __name__ == "__main__":
    main()
