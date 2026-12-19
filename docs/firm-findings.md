# firm — measured findings

Everything here was produced by testing a claim already published in this
library or on its page, against a settled year of CAISO renewables: three
trading hubs by two resource types, which sum to the hub and then to the ISO —
ten series, 8,759 hours, with CAISO's own metering as truth.

Four claims were tested. **All four came out differently from the published
figure, and two came out backwards.** Reproduce with `tools/firm_real_run.py`
and `tools/firm_probabilistic_run.py`.

## The fleet

| series | mean MW | max MW |
|---|---|---|
| SP15_Solar | 4,043 | 13,514 |
| SP15_Wind | 1,291 | 3,907 |
| ZP26_Solar | 779 | 2,967 |
| NP15_Solar | 643 | 2,340 |
| NP15_Wind | 436 | 1,258 |
| **ZP26_Wind** | **25** | **88** |

The last row matters more than its size suggests, and finding 3 is about it.

Two views of the same feed: `ACTUAL`, metered, 100% coverage; and `DAM`, the
day-ahead forecast the market cleared against, **8,088 of 8,760 intervals**.
`mkt` reports that shortfall rather than padding it, which is the only reason
the two views were aligned by timestamp instead of by position — a positional
join would have compared a forecast to the wrong hour, silently, with a
plausible answer.

## 1. The p99 overstatement is 14%, not 22% — and it shrinks in the far tail

The claim appears in the README, in `theory.md`, and twice on the site:
"adding the sites' own p99 values overstates this fleet's p99 by 22%." It is
the strongest single number in the suite, and it was measured on a simulated
fleet. No forecasting is involved in testing it — it is a property of the
observed fleet.

| quantile | sum of leaves | true fleet | overstated by |
|---|---|---|---|
| p90 | 19,948 | 17,393 | 14.7% |
| p95 | 21,532 | 18,536 | 16.2% |
| **p99** | **22,963** | **20,129** | **14.1%** |
| p99.9 | 23,723 | 21,770 | 9.0% |

The direction holds and the magnitude does not: **14.1%, not 22%.**

**A correction to the first version of this finding.** I wrote up the shape —
the overstatement peaking near p95 and falling to 9.0% by p99.9 — as something
the real data revealed. It is not. Running the same measurement on the
simulated fleet at its published configuration:

| quantile | simulated fleet | real fleet |
|---|---|---|
| p90 | 27.8% | 14.7% |
| p95 | **28.4%** | **16.2%** |
| p99 | 25.0% | 14.1% |
| p99.9 | 14.8% | 9.0% |

The same shape is in both. It is a general property of quantile subadditivity
under imperfect dependence — summing quantiles assumes every component peaks in
the same interval, extreme fleet output *requires* the components to peak
together, so dependence rises with the quantile and the error of assuming it
shrinks. Nobody had looked, which is the only reason it reads as new.

What the real fleet does establish is the thing that matters more: **the
magnitude is a property of the fleet's dependence structure and does not
transfer.** 25% on a simulated twelve-site fleet, 14.1% on CAISO's six-series
one. Quoting "22%" as though it characterizes fleets is the error — not the
number, which is about right for the fleet it was measured on.

One level down, where only two fuels combine into a hub, the effect is smaller
still — 9.0% at NP15, 10.6% at SP15, 2.4% at ZP26 — because two components
cannot diversify each other the way six can.

## 2. Reconciliation is a no-op unless the forecaster makes it one

The whole premise is that base forecasts are incoherent. Whether they are is a
property of **the forecaster**, not of the hierarchy, and nothing in the
library's documentation says so.

Fitting the same linear forecaster at every level — `HourlyClimatology`, which
firm ships — gives base forecasts that are already coherent: the mean of a sum
is the sum of the means, so the ISO prediction *is* the sum of the leaf
predictions. Every method on the ladder:

| method | RMSE | skill vs base |
|---|---|---|
| base | 1911.7 | 0.0% |
| ols | 1910.7 | 0.0% |
| wls_var | 1910.9 | 0.0% |
| wls_struct | 1911.0 | 0.0% |
| mint_shrink | 1911.6 | 0.0% |
| bottom_up | 1912.2 | −0.0% |

Six identical rows. A study built this way looks like it ran and measures
nothing, and the only reason this one did not get published as a result is that
`probabilistic_study` reports `coherence_before` — the library does check, and
the number was the tell.

Everything below uses an analog ensemble per series instead, matched on each
series' own lagged output. It is not linear in the data, so the historical hours
it matches for the ISO are not the hours it matches for a leaf, and the base
forecasts genuinely disagree across levels — by 130.9 MW on average.

## 3. MinT is the worst method on this fleet, and the documented reason is the wrong one

Point forecasts, 4,380 hours out of sample:

| method | RMSE | skill vs base | leaves | hubs | ISO |
|---|---|---|---|---|---|
| **ols** | **1174.9** | **+0.2%** | 770.5 | 1149.4 | 2505.5 |
| base | 1176.7 | 0.0% | 778.9 | 1154.4 | **2491.7** |
| wls_struct | 1181.6 | −0.4% | 772.7 | 1155.2 | 2525.1 |
| wls_var | 1182.3 | −0.5% | 773.3 | 1154.0 | 2528.8 |
| bottom_up | 1198.3 | −1.8% | 778.9 | 1171.7 | 2569.3 |
| **mint_shrink** | **1200.0** | **−2.0%** | 779.7 | 1173.1 | 2573.9 |

OLS, which estimates nothing at all, is the only method that beats doing
nothing — by 0.2%. MinT, the method the page presents as best, is **last**. And
at the ISO level, *every* method is worse than the base forecast.

The user guide's troubleshooting table explains a MinT loss as "small
hierarchy, short history." That diagnosis is wrong here, and three measurements
say so.

**More history makes it worse, not better.** Sweeping the covariance window:

| train fraction | covariance periods | MinT vs OLS |
|---|---|---|
| 0.3 | 1,314 | −0.04% |
| 0.5 | 2,190 | +0.82% |
| 0.7 | 3,066 | **+2.14%** |
| 0.9 | 3,942 | +1.39% |

**The covariance is badly conditioned, and shrinkage declines to fix it.** The
error standard deviations span **79×**, from 1,651 MW at the ISO to 21 MW at
ZP26_Wind. Two series are nearly collinear — ZP26 against ZP26_Solar at
ρ = +0.992, because ZP26_Wind contributes 21 MW of error against its sibling's
247, so the zone's error *is* the solar error. Condition number 4.0 × 10⁴.
Schäfer–Strimmer returns λ = 0.0029: it reads the off-diagonal as real and
regularizes almost nothing, which is correct as an estimator and useless as a
remedy.

**Removing the 25 MW series flips the result.** Drop ZP26_Wind and re-run:

| | MinT vs OLS |
|---|---|
| ten series | +2.14% worse |
| nine series, ZP26_Wind dropped | **−1.69% better** |

So MinT's failure mode on this fleet is **scale heterogeneity and a
structurally redundant aggregate**, not sample size. The guidance should say
that: check the condition number and the spread of error scale before trusting
MinT, and consider whether an aggregate whose error is 99% explained by one
child is carrying any information at all.

## 4. No method improves CRPS. The claim says MinT improves it by 22% at every level.

`theory.md` says "MinT improves CRPS at every level, by 22% overall." On the
real fleet, scored over 2,628 hours with the covariance estimated on an earlier
window that nothing scored overlaps:

| method | CRPS | vs base | ISO | hubs | leaves |
|---|---|---|---|---|---|
| **base** | **643.97** | — | 1222.54 | 451.03 | 258.35 |
| bottom_up | 659.64 | −2.4% | 1260.59 | 459.99 | 258.35 |
| mint_shrink | 667.04 | −3.6% | 1254.10 | 463.49 | 283.52 |
| ols | 680.34 | −5.6% | 1274.63 | 481.21 | 285.17 |
| wls_struct | 691.93 | −7.4% | 1326.09 | 475.53 | 274.18 |
| wls_var | 693.28 | −7.7% | 1326.61 | 479.80 | 273.43 |

**Not one method improves CRPS, at any level.** The best available outcome is
to lose 2.4%. The published claim is not off by a margin; it has the sign
wrong for this fleet.

## 5. The interval claim is inverted, and it harms the level that matters

The site's figure caption says reconciliation "narrows the plant-level 80%
interval by a third and drops its coverage from 81% to 73%" — a cost at the
leaves. On the real fleet both halves are wrong, and the harm lands elsewhere.

At the **leaves**, reconciliation mostly *widens* and *improves* coverage:

| method | leaf 80% width | coverage | vs base width |
|---|---|---|---|
| base | 1011.4 | 66.9% | — |
| wls_var | 946.8 | 71.6% | −6.4% |
| wls_struct | 1022.8 | 79.8% | +1.1% |
| ols | 1161.8 | 82.7% | +14.9% |
| mint_shrink | 1450.1 | 84.3% | +43.4% |

At the **fleet total** — which the library's own table footer calls "the series
a reserve is sized from" — it does the damage instead:

| method | fleet 80% width | coverage |
|---|---|---|
| base | 4140.0 | **63.0%** |
| bottom_up | 3695.5 | 55.1% |
| mint_shrink | 3365.2 | 51.0% |
| ols | 3004.2 | 46.8% |
| wls_var | 2398.4 | 38.3% |
| wls_struct | 2402.6 | **38.2%** |

Reconciliation moves dispersion **down the hierarchy**: it narrows the fleet
total, where the base was already under-covered at 63%, and widens the leaves,
where the base was under-covered at 67%. The published claim describes the
reverse.

The sign is not a property of reconciliation. It depends on whether the base
ensemble is over- or under-dispersed, and the simulated fleet the claim came
from evidently had a calibrated base. **An under-dispersed base is the common
case for an analog ensemble**, so the direction reported here is the one a
reader is more likely to meet — and either way the lesson is to measure
coverage at the level you will size from, which the library already provides
`coverage_gap` for.

## 6. The number that reframes all of the above

CAISO's own day-ahead forecast, over the same hours, on the same series:

| | RMSE overall | RMSE at the ISO |
|---|---|---|
| CAISO day-ahead | **476.6 MW** | **1,030.6 MW** |
| best base forecast here | 1,174.9 MW | 2,491.7 MW |

The operational forecast is **2.5 times better** than anything reconciled here,
because it uses numerical weather prediction and these base forecasts use
lagged output.

So: the choice of reconciliation method moves RMSE by about **2%**. The choice
of forecaster moves it by about **60%**. Both are measured on the same fleet,
over the same hours, in the same units. A page that spends six sections on the
first and none on the second has its emphasis exactly backwards, and the honest
framing of this library is that reconciliation buys **coherence** — three people
getting one number instead of three — and should be adopted for that, not for
accuracy.
