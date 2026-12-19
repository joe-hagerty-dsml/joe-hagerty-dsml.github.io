# nodal — measured findings

Everything here was produced by testing a claim already written down in the
library, against two settled years of CAISO day-ahead prices - 17,544 hours,
100% coverage, 2024 and 2025 - at
`TH_NP15_GEN-APND`, `TH_SP15_GEN-APND` and `SLAP_PGEB-APND`. Reproduce with
`tools/nodal_crosscheck.py` and the scripts named per section.

## 1. The browser engine agrees with the library

`tools/nodal_eval_model.js` re-implements the models and the scores so the page
can be interactive. Measured agreement, Q1 2025 at NP15, 45 folds:

| what | agreement |
|---|---|
| hour-of-week profile, level and all 168 buckets | exact, 0.00e+00 |
| hour-of-week point forecast over a test window | exact, 0.00e+00 |
| seasonal-naive path over a test window | exact, 0.00e+00 |
| jump-diffusion parameters on the same window | 1e-14, floating point |
| CRPS, seasonal naive | 0.214% |
| CRPS, hour-of-week | 0.102% |
| CRPS, jump diffusion | inside the span Python's own seeds 0–4 produce |

The stochastic models cannot agree exactly — numpy's PCG64 and the page's
mulberry32 are different streams — so the tolerance is Python's own spread
across seeds rather than a number chosen to pass.

## 2. "Price jumps are overwhelmingly upward" is not true at the threshold the model uses

`jump_diffusion.py` carries an asymmetry parameter, and the comment explaining
it says a symmetric jump model "puts mass on negative spikes that do not
occur." A year of settled day-ahead prices does not support that at the 3σ
threshold the model classifies jumps at.

Counting one vote per distinct hour, so that NP15 and PGEB — which overlap 70%
of their tail events — are not counted as two independent observations:

| threshold | distinct hours | upward | 95% CI | p |
|---|---|---|---|---|
| >3σ (the default) | 196 | 57.7% | [50.7%, 64.4%] | 0.076 |
| >4σ | 118 | 55.1% | [46.1%, 63.8%] | 0.62 |
| >5σ | 87 | 51.7% | [41.4%, 61.9%] | 1.00 |
| >6σ | 68 | 51.5% | [39.8%, 62.9%] | 1.00 |

Nothing here is distinguishable from a coin, and the asymmetry does not
strengthen as the tail is cut further out — which is what it would do if the
effect were real and merely diluted at the lower thresholds.

**This finding was itself wrong once, and the correction is the more useful
half.** Measured on 2025 alone the same table read 68.9% upward beyond 5σ at
p = 0.032, and the first write-up said the asymmetry was real but lived further
out than the model looks. Adding 2024 — the year carrying the $582 to $614
prints, so the year that should have supplied the upward tail — brought it to
51.7%. The single-year result rested on 45 events, and its significance was
mostly the multiplicity of having tried four thresholds. One extra year of the
same market was enough to delete it.

Why the intuition is still right somewhere: it comes from scarcity pricing in
real-time markets. This is **day-ahead** in a solar-heavy system, where the
large one-step moves are mostly midday collapses rather than scarcity, and
where scarcity largely shows up in real-time instead. Seasonally the sign
flips — Q1 at SP15 is 36% upward, Q3 is 65% — and a parameter fitted on a year
averages the two to nothing. That seasonal reversal is the part that survived
the second year.

Reproduce: `tools/nodal_claims.py`.

## 3. The user guide's diagnosis for a symmetric `jump_sign` does not work

The troubleshooting table says a symmetric `jump_sign` means a spike's
reversion was counted as a second, opposite jump, and to raise
`reversion_window`. Raising it from 1 to 24 hours moves the upward share by
nothing at all, while jumps per day more than halves — so the window is working
and the symmetry is not an artifact of it:

| node | w=1 | w=3 | w=6 | w=12 | w=24 |
|---|---|---|---|---|---|
| NP15 | 52.4% | 57.7% | 59.3% | 54.9% | 52.0% |
| SP15 | 49.5% | 47.1% | 48.0% | 51.1% | 47.1% |
| PGEB | 52.5% | 57.1% | 59.2% | 58.1% | 54.6% |

Jumps per day over the same sweep falls from 1.36 to 0.52 at NP15, so the
window is demonstrably doing its job while the share does not move.

The advice would send a reader chasing a bug that is not there, past a
measurement that is correct.

## 4. The half-life estimator is biased long by its own exclusion rule

`half_life_hours` is documented as the number to sanity check against the
market, expecting "single-digit hours for a spiky nodal market." It reports
29–45 hours at all three nodes. The expectation is right about the market; the
estimator is what does not deliver it.

The fit excludes both the jump and every large move inside `reversion_window`
after it. Those excluded moves are the fastest reversions in the series, and
the AR(1) slope is driven by exactly such extremes:

| node | as fitted | jump excluded, reversion kept | all moves | ratio |
|---|---|---|---|---|
| NP15 | 46.11 h | 9.09 h | 7.72 h | 5.97× |
| SP15 | 62.51 h | 5.82 h | 5.60 h | 11.17× |
| PGEB | 41.83 h | 7.64 h | 7.27 h | 5.75× |

It discards 2.3–6.4% of transitions and moves the headline interpretable
parameter by a factor of six to eleven.

The middle column is the striking part: **5.8 to 9.1 hours is exactly the
single-digit figure the documentation predicted.** The expectation was right
about the market from the start, and the estimator was the only thing standing
between it and the measurement.

The middle column is the defensible choice, and the argument is internal to the
model rather than a matter of taste. There is no separate jump-decay process
here: a jump enters the state and decays through the OU term. So the move after
a jump *is* the reversion mechanism being measured, and excluding it removes
the best evidence about the parameter being estimated. Excluding the jump
itself remains right — it is not a diffusion step.

Changed in nodal 0.3. `drop_reversions=True` restores the old behavior for
reproducing an earlier run.

Reproduce: `tools/nodal_claims.py`.

## 5. The test fixture contradicted the premise of the model it tested

`jump_diffusion.py` opens by arguing that what makes a mean-reverting jump
diffusion worth the trouble is that **the jumps revert too**, and that the
obvious alternative — heavy-tailed i.i.d. innovations — is useless because it
"produces a $3,000/MWh hour followed by another $3,000/MWh hour with the same
probability as any other."

`SyntheticSource`, the fixture every one of those tests fitted against, added
its spikes to the price after the mean-reverting state was built. They were
exactly the i.i.d. innovations the docstring rejects: present in full for one
hour, gone entirely the next.

Residual level relative to the jump size, in the hours after a jump:

| series | t+1 | t+2 | t+3 | t+6 |
|---|---|---|---|---|
| NP15 | 1.14 | 1.04 | 0.99 | 0.86 |
| SP15 | 1.25 | 1.01 | 0.85 | 0.95 |
| PGEB | 1.16 | 1.06 | 1.00 | 0.86 |
| fixture, before | 0.00 | 0.00 | 0.00 | 0.00 |
| fixture, after | 0.99 | 0.95 | 0.91 | 0.75 |

Fixing it moved four assertions, and each had been passing for a reason worth
knowing:

- **`spike_size` had to fall from $900 to $30.** The two numbers mean different
  things. As a one-period outlier $900 stood in for a scarcity print; as a
  shock to a persistent state it stays above the jump-detection threshold for
  about thirty hours, so one spike is recovered as ten. The replacement is
  calibrated against the measured ratio of jump size to residual scale — about
  4 at these nodes, 7 in the fixture, 300 before.
- **"Recovers the generator's nine spikes exactly" became "recovers the ones
  larger than the noise."** Sizes are drawn from an exponential, so three of
  nine land under $10 against a robust one-step scale of $3.24. Asserting all
  nine asserts that a classifier can separate a $5 jump from $5 of noise. At
  3.5σ six of nine clear the threshold and exactly six are found; at 4σ, four
  and four.
- **The profile's calm-hour R² bound of `> 0.5` was unreachable.** No real node
  gets there: 0.286 at NP15, 0.476 at SP15, 0.262 at PGEB. The fixture was more
  seasonal than the market, which flatters the hour-of-week profile — the one
  error a benchmark suite exists to prevent.
- **The volatile regime's "under 10% of hours" was unreachable too.** See below.

## 6. The volatile regime is not the expensive one, and position does not identify it

`filt.markov` resolves label switching by ordering states by mean. That is
deterministic and correct for the job, and it says nothing about which state is
volatile. `regime.py` described its two states as calm and scarce, and the
tests asserted `sigma[1] > sigma[0]` — that the higher-mean state is also the
more volatile one. Over two settled years the two orderings disagree at two of
three nodes:

| node | σ state 0 | σ state 1 | volatile state | its share of hours |
|---|---|---|---|---|
| NP15 | 41.8 | 8.2 | **0**, the cheaper one | 22.8% |
| SP15 | 39.7 | 8.2 | **0**, the cheaper one | 28.2% |
| PGEB | 8.2 | 45.8 | 1 | 19.4% |

The cause is physical rather than numerical. In a solar-heavy day-ahead market
the volatile regime is the midday collapse — prices falling toward and through
zero — not a scarcity event. The high-mean state is the calm evening peak. So
"scarce" was the wrong name for it, and any code reading state 1 as the scarce
one is wrong at two of the three nodes here.

`summary()` now reports `volatile_state` outright rather than leaving it to be
inferred from position, and the regime occupies 19–28% of hours at every node —
which is why the old `< 0.1` assertion could only ever have passed against a
fixture whose spikes lasted an hour.

## 7. The leaderboard's ranking reverses on the hours anyone cares about

Scored over two years, 641 daily folds, 100 scenarios, hour classes defined by
the **observed** price so the same hours are compared across models. CRPS in
USD/MWh, lower better:

| node | model | all hours | calm 90% | top 10% | top 1% |
|---|---|---|---|---|---|
| NP15 | seasonal naive | **7.52** | **6.48** | 16.86 | 68.04 |
| NP15 | hour-of-week | 8.49 | 7.29 | 19.30 | 77.72 |
| NP15 | jump diffusion | 7.77 | 7.23 | **12.64** | **46.53** |
| SP15 | seasonal naive | **8.82** | **7.88** | 17.29 | 70.31 |
| SP15 | hour-of-week | 9.48 | 8.60 | 17.42 | 75.15 |
| SP15 | jump diffusion | 10.51 | 9.88 | **16.21** | **46.08** |
| PGEB | seasonal naive | **8.02** | **6.82** | 18.78 | 73.87 |
| PGEB | hour-of-week | 8.35 | 7.00 | 20.47 | 83.32 |
| PGEB | jump diffusion | 8.15 | 7.54 | **13.64** | **51.04** |

Seasonal naive wins the headline at all three nodes. On the top 1% of hours it
loses at all three, by 32%, 34% and 31%.

A leaderboard ranked on mean CRPS therefore says the structural model is not
worth its complexity, and the hours a battery or a tail product actually lives
in say the opposite by about a third. Both numbers are correct — they are
answers to different questions, and only one of them is usually printed.

The mechanism is visible in the same table. The jump model carries a persistent
state and a fat upper tail, so its interval is too wide on a calm night — it
pays for that in every one of the 90% of hours that are calm — and close to
right on the rare ones. Seasonal naive has no state and a bootstrap spread, so
it is sharp where sharpness is free and hopeless where it is not.

**None of this is visible in a skill score.** Skill is a ratio of means, and a
ratio of means over a skewed distribution is dominated by the common case. The
worst 1% of hours carries 7–14% of total CRPS and the worst 10% carries 30–43%,
so the tail is not large enough to move the mean much — which is exactly why
the mean cannot be used to answer a question about the tail.

Reproduce: the panel at `maps/nodal-evaluation-{light,dark}.html`, or
`tools/nodal_eval_model.js` directly under node.
