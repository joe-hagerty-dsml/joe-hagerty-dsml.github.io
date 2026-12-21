# Bringing the other six libraries to the depth hzrd and rsk reached

## What the gap actually is

Measured, not assumed. Every page already generates its figures by calling its
own library, so none of them are illustrated with sketches — that was the hzrd
problem and it is not this one.

| page | sections | chars | figures | interactive | real data |
|---|---|---|---|---|---|
| hzrd | 12 | 79,917 | 13 | yes — the cube | ERA5 + OSM + DEM, Austria |
| rsk | 8 | 25,378 | 4 | yes — the risk map | same, through the chain |
| arb | 7 | 23,385 | 9 | no | **partly** — CAISO loader exists |
| plat | 4 | 20,092 | 4 | the maps themselves | Austria, via hzrd |
| pack | 6 | 14,764 | 6 | no | synthetic |
| firm | 5 | 10,544 | 4 | no | synthetic (7× `default_rng`) |
| filt | 4 | 10,335 | 4 | no | synthetic |
| nodal | 4 | 8,543 | 4 | no | two ERCOT references |

So the gap is four things, in descending order of what they buy:

1. **A real dataset at scale.** Austria is why hzrd reads as work rather than
   as a demo. Five of six are running on `default_rng`.
2. **An interactive artifact** the reader can run and argue with.
3. **The mathematics**: the expression each model evaluates, the parameters it
   was run with, and *measured* partial derivatives — not quoted ones.
4. **Findings, including the errors.** The counterfactual sections are what
   make the rest believable. Every one of them came from testing a claim I had
   already written down.

## The data, verified reachable today

| source | key | verified | serves |
|---|---|---|---|
| CAISO OASIS (LMP day-ahead, real-time, AS) | none | **200, 21 KB CSV** | arb, nodal, firm, filt |
| CAISO renewables by fuel and zone | none | same endpoint family | firm |
| Oxford battery degradation archive | none | **200** | pack |
| EIA-930 hourly by balancing authority | free key | 403 without one | firm (fallback) |
| ERCOT MIS | key the account lacks | blocked | — stays out |

One fetch of CAISO serves four libraries. That is the single biggest lever in
the whole plan and it decides the ordering below.

## Phase 0 — the blocker, and the multiplier

`plat.Compute` and the figure kit are bound to `plat.Map`. Five of the six
artifacts below are not geographic — a dispatch trace, a reliability diagram, a
reconciliation ladder, a tail fit, a fault injection. None of them wants a
basemap.

**Build `plat.Panel`**: the same Compute host, the same figure kit, the same
undocking and 3-D surfaces, with no map underneath. Everything already written
for the risk map — sliders, bitmask pickers, report rows, pop-out windows,
canvas charts — is reused unchanged.

This is perhaps a day, and it is what makes the other five affordable instead
of each needing its own harness. Nothing else should start first.

---

## arb — storage dispatch

*Closest to ready: the CAISO loader already works and nine figures already call
the library.*

**Real run.** A full year of CAISO day-ahead and real-time LMP at three nodes
chosen to differ: NP15 hub (liquid), a congested sub-LAP (basis risk), and a
solar-heavy node (negative prices). Plus AS clearing prices, so the co-optimized
case is real rather than assumed.

**Artifact — the dispatch explorer.** Power rating, duration, round-trip
efficiency, cycle cost and forecast skill as sliders; the LP re-solves in the
browser over a chosen month and reports capture rate against perfect foresight.
Draws the price series with the state-of-charge trace over it, so a reader can
see *when* the strategy is wrong, not only by how much.

**Mathematics.** The LP objective and constraints in full; the dual on the
energy-balance constraint as the marginal value of storage; why the capture
rate needs the perfect-foresight denominator to mean anything;
∂revenue/∂(duration, efficiency, cycle cost) measured by re-solving.

**Findings to hunt.**
- The marginal value of the second hour of duration, in dollars, against the
  first — the number a developer actually needs.
- Whether cycle cost changes the *shape* of dispatch or only its volume.
  Testable: compare dispatch hour-histograms at two cycle costs with volume
  normalized out.
- The capture rate gained per 1% of forecast improvement, on real prices rather
  than on the synthetic study already published.
- **The guard to re-examine:** the simultaneous charge-and-discharge warning
  already in `colocated.py` fires on a binding grid-charging limit. Is the
  published co-location result standing on a schedule that is not operable?

---

## nodal — price forecasting

*Thinnest page in the suite, and the one with the most available data.*

**Real run.** Two years of CAISO LMP at the same three nodes, backtested through
the rolling-origin harness, at horizons the market actually trades: day-ahead,
and 1–4 hours for the real-time.

**Artifact — the evaluation explorer.** Pick node, horizon and model; get CRPS,
pinball loss by quantile, a reliability diagram, a PIT histogram and the
Hersbach decomposition into reliability, resolution and uncertainty, all
recomputed live.

**Mathematics.** CRPS and the sorted-ensemble identity; pinball loss and its
relation to the quantile it scores; the Hersbach decomposition; PIT and why a
flat histogram is necessary and not sufficient.

**Findings to hunt.**
- What share of total CRPS comes from the worst 1% of hours. Price spikes almost
  certainly dominate, which would mean the headline skill number is a statement
  about ordinary hours and nobody should price a tail product off it.
- **The leakage demonstration.** Deliberately leak the future into a feature,
  show the score improve, then show which harness check catches it. The page
  claims the harness makes leakage hard; this proves it instead.
- How much skill is calendar (hour, weekday, month) versus weather-driven.

---

## firm — generation forecasts, site to ISO

**Real run.** CAISO renewable output by fuel and zone, which gives a genuine
three-level hierarchy: plant group → zone → ISO. Replaces seven `default_rng`
calls.

**Artifact — the reconciliation ladder.** Show the three levels before and after
reconciliation, with the coherence violation drawn explicitly; let the reader
switch between OLS, WLS and MinT-shrink and watch accuracy *and* coherence move
in opposite directions where they do.

**Mathematics.** The summation matrix S; reconciliation as the projection
P = S(SᵀW⁻¹S)⁻¹SᵀW⁻¹; MinT's shrinkage target and why the covariance estimate
is the hard part; the proof that reconciliation cannot increase total squared
error under the right W, and the conditions where the estimate of W breaks it.

**Findings to hunt.**
- Re-derive the published 22% p99 overstatement from adding site quantiles, on
  real fleet data. If it survives, it is the strongest single number in the
  suite; if it does not, that is worth more than the original claim.
- Where MinT loses — the page already has a section asserting it. Make it a
  measurement on real data with the condition stated.

---

## filt — the numerical core

*Deliberately last, because by then three libraries have produced real series to
run it on, and a numerics library demonstrated on real inputs is worth far more
than one demonstrated on `default_rng`.*

**Real run.** CAISO price exceedances for the tails, Austrian hazard series for
changepoints, the nodal ensembles for scoring. No new fetch.

**Artifact — the tail playground.** Fit a GPD to real price exceedances; move
the threshold and watch the shape parameter, the Wald interval and the profile
likelihood interval all move. The threshold-choice problem is the central
practical difficulty in EVT and it is almost always shown on simulated data
where the answer is known.

**Mathematics.** Kalman recursions as written; the GPD log-likelihood; the
profile construction and why it beats Wald when the parameter is a tail index;
the CRPS sorted-ensemble identity.

**Findings to hunt.**
- The Wald-versus-profile interval difference on real exceedances, at several
  thresholds. The page claims profile is better; this measures by how much and
  where it stops mattering.
- Backend agreement: CPU against CUDA, XLA, numba on the same real series, as a
  table of worst-case relative difference. Already tested in CI — surface it.

---

## pack — battery monitoring

*Most independent, and the only one needing a dataset nobody else uses.*

**Real run.** The Oxford degradation archive (reachable, no key) for real aging
curves, with the in-repo fault simulator injecting faults into real telemetry
rather than into synthetic traces.

**Artifact — the fault-injection explorer.** Choose a fault type and severity;
watch the residual statistics respond and the detector fire; plot detection
latency against severity, which is the curve that tells an operator what the
monitoring can and cannot see.

**Mathematics.** The thermal and OCV models; R₀ growth; the residual definition;
the detection statistic and its threshold; ∂(detection latency)/∂severity.

**Findings to hunt.**
- The severity floor per fault type below which detection never happens. An
  honest monitoring page should state what it misses.
- The calendar-versus-cycle identifiability result the page already claims —
  that it cannot be recovered from a constant-duty history — demonstrated on
  real cycling data, where duty genuinely varies, so the claim is tested rather
  than asserted.

---

## plat — folded in, not scheduled separately

The plat page is four sections and predates everything built in the last stretch:
`Compute`, the figure kit, undocking, the 3-D density surface, the picking
radius, the fold mechanism, `Param.multi`. It should gain a section per
capability as that capability is used by another page, so the examples are real
uses rather than demos written for the occasion.

---

## Ordering, and why

```
Phase 0  plat.Panel ................ done - unblocked five artifacts
Phase 1  arb ....................... done - CAISO fetch landed here, plus mkt
Phase 2  nodal ..................... done - reused the CAISO data entirely
Phase 3  firm ...................... done - reconciliation, two claims reversed
Phase 4  filt ...................... done - the tail playground, on CAISO
Phase 5  pack ..................... done - Oxford archive, detector, explorer
```

All six are built. What pack's phase asked for and did not get is the second
finding: the calendar-versus-cycle split demonstrated on cycling data where
duty genuinely varies. The Oxford archive is one profile at one temperature,
so it cannot test that claim, and the page says so rather than implying the
claim was checked. It needs an archive with varying duty, which is a data
problem rather than a modeling one.

### What phases 0-2 actually cost, against the estimate

The plan said one CAISO fetch would serve four phases, and that held: nodal
added a second year and three nodes to the same file and wrote no fetch code at
all. What it did not anticipate was **mkt** - the fetch turned out to want its
own library rather than a module inside arb, because four consumers of the same
prices should not each normalize them. That was unplanned and is the reason
phase 1 ran long.

The plan also said the expensive part is "finding the four or five things that
were wrong once the model met real data," and that nodal would want a real
dataset, an interactive artifact, the mathematics and the findings. All four
landed. The findings were five rather than four, and the most useful one was a
finding of my own that a second year of data deleted - see
`docs/nodal-findings.md`, section 2. That was not in the estimate and is the
single best argument for the second year.

One cost the plan missed entirely: changing a test fixture is not a local
change. Correcting nodal's synthetic prices so its spikes decay - which they had
to, since the module docstring argues at length that the alternative is useless
- moved four assertions, every figure in the repository, the README's
leaderboard table and two pieces of alt text. Budget for that in phases 3-5,
because `SyntheticSource` is shared and `filt`'s fixtures will have the same
property.

One CAISO fetch serves phases 1–4. Running them in any other order pays for it
more than once.

## What this costs, honestly

hzrd and rsk each took a long sitting, and most of that time was not writing —
it was finding the four or five things that were wrong once the model met real
data. The counterfactuals on those pages exist because the first version of each
claim failed a test. That is the expensive part and it does not compress.

Six libraries at that depth is not one sitting. Phase 0 plus Phase 1 is a
realistic first commitment, and Phase 1 will reveal whether the arb loader
survives a full year of real prices — which is the kind of thing that decides
the rest of the schedule.
