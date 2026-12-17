"""The risk chain over the Austrian transmission system.

Nothing here reimplements rsk. It drives the shipped pipelines -
``FragilityPipeline``, ``LossPipeline``, ``CapitalPipeline``,
``AllocationPipeline`` - on the hazard fields that produce the Austrian time
cube, so the capital number and the map are downstream of the same physics.

Two parameter choices are the author's rather than the library's, and both
scale the answer without reordering it:

* **Capacity.** A circuit's MW, from its voltage and circuit count at a
  stated thermal rating, rather than the library's 30 MW placeholder. This
  is a nameplate assumption, not a measured rating.
* **Price.** One flat energy price for lost revenue. Austrian day-ahead
  prices in this window ran far from flat, and using one number means the
  absolute euros are indicative while the *ranking* between assets - which
  is what the allocation is for - is not sensitive to it.

Everything else is the library's own default, quoted in the write-up.
"""

from __future__ import annotations

import numpy as np

# Thermal ratings per circuit, MVA. Round numbers from the voltage class
# rather than from a datasheet: a 380 kV circuit on quad bundle is roughly
# this, and the point of the number is scale, not precision.
RATING_MVA = {380.0: 1700.0, 400.0: 1700.0, 220.0: 550.0}
TOWER_MW = 0.0  # a structure carries no energy itself; its loss is the span's

# One price for the window. Stated, not estimated.
PRICE_USD_MWH = 90.0

# Lognormal dispersion, kept at the library default.
BETA = 0.4

# Year-to-year variation in the frequency itself, shared by every section
# and every peril. Without it each section's count is an independent
# Poisson draw, 574 of them diversify away almost all of the portfolio's
# volatility, and the tail comes out too thin - a property of the model
# rather than of Austrian weather.
#
# This number is a judgement, and the measurement next to it says why it
# has to be. Resampling the thirteen observed days in three-day blocks -
# which is what the live model on the map does - gives an annual rate
# with a coefficient of variation of only 0.048, because 365 days drawn
# from 13 averages almost all of the day-to-day spread away (the
# across-day cv is 0.909, divided by the root of a hundred-odd block
# draws). That 0.048 is not inter-annual variability; it is the sampling
# error of one fortnight, and it assumes every future winter is a
# reshuffle of this one.
#
# Real year-to-year variation in weather-driven transmission faults is
# far larger - some winters bring three icing events and some bring
# none - and a thirteen-day extract cannot measure it. 0.45 sits in the
# range published fault statistics imply for an overdispersed annual
# count, and it is the first number to replace with an owner's own
# outage history.
MIXING_CV = 0.45


# Weather-related fault rate for European EHV overhead line, faults per
# 100 km per year. Published ranges for 220-400 kV sit at roughly 0.3 to
# 1.0 depending on country and on how a "fault" is counted; 0.5 is the
# anchor used here, and it is the single number the whole money chain is
# pinned to. Changing it moves every euro on the page proportionally and
# moves no asset's position in the ranking.
FAULTS_PER_100KM_YR = 0.5


def calibrate_median(panels, *, beta: float, target_faults_per_year: float) -> float:
    """Find the one fragility median that reproduces an observed fault rate.

    Two things this gets right that the obvious version does not.

    The library ships ``median=0.6``, meaning an index of 0.6 implies a
    coin-flip chance of an outage *that day*. Against a normalized index
    whose working range is 0.2 to 0.5 that implies tens of outages per line
    per year: every asset pins to the frequency cap, the spread between
    assets vanishes, and the allocation reports tens of billions of dollars
    with no information in it. So the median is solved for rather than
    assumed - by bisection on the one quantity that can be checked against
    the outside world, which is how often these lines actually fail.

    And it is solved *once, jointly*, on the probability that a section
    fails from any of the hazards rather than from each in turn. Calibrating
    each hazard separately to the whole network's fault rate gives the
    portfolio four times the faults anybody has ever observed, which is a
    double count that survives every internal check because each hazard
    looks right on its own.
    """
    from scipy.stats import norm

    panels = [np.asarray(p, dtype=float) for p in panels]

    def rate(median: float) -> float:
        survive = np.ones_like(panels[0])
        for panel in panels:
            with np.errstate(divide="ignore", invalid="ignore"):
                z = np.log(np.where(panel > 0, panel, np.nan) / median) / beta
            p = np.where(np.isfinite(z), norm.cdf(z), 0.0)
            survive = survive * (1.0 - p)
        union = 1.0 - survive
        return float((union.mean(axis=0) * 365.0).sum())

    lo, hi = 1e-4, 1e4
    for _ in range(200):
        mid = (lo * hi) ** 0.5
        if rate(mid) > target_faults_per_year:
            lo = mid
        else:
            hi = mid
    return (lo * hi) ** 0.5


def _capacity_mw(kv: float, circuits) -> float:
    base = RATING_MVA.get(float(kv), 550.0)
    try:
        n = max(1, int(float(circuits)))
    except (TypeError, ValueError):
        n = 1
    return base * min(n, 4) * 0.9  # MVA to MW at 0.9 power factor


def build(
    net,
    hazard_by_asset: dict[str, np.ndarray],
    days,
    *,
    seed: int = 11,
    n_sims: int = 20_000,
):
    """Run fragility, loss, capital and allocation over the sections.

    ``hazard_by_asset`` maps a hazard name to an ``(n_days, n_sections)``
    array already on the cube's 0-to-1 scale. Each section is one asset; a
    section is the unit a work order is written against, which is why the
    allocation is reported per section rather than per span.

    The whole daily panel goes in, one row per asset per day. That is the
    contract ``LossPipeline`` expects - it takes the *mean* outage
    probability per asset and turns it into a Poisson rate - and collapsing
    the window to its worst day first puts every asset at the frequency cap
    and returns a hundred billion dollars of capital with no spread in it.
    Averaging the probability rather than the index also preserves the
    nonlinearity: a curve of the mean is not the mean of the curve.
    """
    import pandas as pd
    from rsk.allocation import AllocationConfig, AllocationPipeline
    from rsk.capital import CapitalConfig, CapitalPipeline
    from rsk.fragility import FragilityConfig, FragilityPipeline
    from rsk.loss import LossConfig, LossPipeline

    secs = net.sections
    asset_id = [s["id"] for s in secs]
    capacity = np.array([_capacity_mw(s["kv"], s.get("circuits")) for s in secs])
    registry = pd.DataFrame(
        {
            "asset_id": asset_id,
            "capacity_mw": capacity,
            "asset_type": ["overhead_line"] * len(secs),
            "asset_subtype": ["transmission"] * len(secs),
            "voltage_class": ["ehv" if s["kv"] >= 300 else "hv" for s in secs],
        }
    )

    km = np.array([s["length_m"] / 1000.0 for s in secs])
    target_faults = FAULTS_PER_100KM_YR * km.sum() / 100.0

    # One curve for the fleet, calibrated once against the union of the
    # hazards rather than once per hazard.
    panels = [
        np.where(np.isfinite(np.asarray(f, dtype=float)), f, 0.0)
        for f in hazard_by_asset.values()
    ]
    median = calibrate_median(panels, beta=BETA, target_faults_per_year=target_faults)

    out = {
        "_target_faults_per_year": target_faults,
        "_km": km,
        "_median": median,
        "_medians": {},
    }
    lcfg = LossConfig(
        n_sims=n_sims,
        seed=seed,
        lmp_usd_mwh=PRICE_USD_MWH,
        mixing={"cv": MIXING_CV},
    )
    for hazard, field in hazard_by_asset.items():
        field = np.where(np.isfinite(np.asarray(field, dtype=float)), field, 0.0)
        n_days = field.shape[0]
        asset_hazard = pd.DataFrame(
            {
                "asset_id": np.tile(np.asarray(asset_id, dtype=object), n_days),
                "date": np.repeat([str(d)[:10] for d in days], len(secs)),
                "asset_hazard_index": field.reshape(-1),
            }
        )
        worst = field.max(axis=0)
        cfg = FragilityConfig()
        cfg.default.fragility.median = median
        cfg.default.fragility.beta = BETA
        impact = FragilityPipeline(cfg).run(asset_hazard, registry, hazard=hazard)
        loss = LossPipeline(lcfg).run(impact, registry)
        alloc = AllocationPipeline(AllocationConfig()).run(
            loss, registry, loss_config=lcfg
        )
        out["_medians"][hazard] = median
        out[hazard] = {
            "worst": worst,
            "impact": impact,
            "loss": loss,
            "alloc": alloc,
        }

    # Capital is a portfolio statement, so it is computed once on the
    # summed annual-loss matrix rather than per hazard and added up.
    cap = CapitalPipeline(CapitalConfig())
    out["_registry"] = registry
    out["_capacity"] = capacity
    out["_capital_pipeline"] = cap
    out["_loss_config"] = lcfg
    return out
