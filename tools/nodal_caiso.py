r"""nodal's page, on two settled years of CAISO.

Every number here comes from one fetch - day-ahead prices at three nodes for
2024 and 2025, 17,544 hours each with no gaps, through ``mkt`` - and from the
library's own harness run over it. The interactive page beside it re-implements
the models and the scores in the browser, and the agreement between the two is
measured rather than asserted: see ``tools/nodal_crosscheck.py``.

The findings are written up in ``docs/nodal-findings.md`` and reproduced by
``tools/nodal_claims.py``.
"""

from __future__ import annotations

PANEL = "../maps/nodal-evaluation-light.html"

DATA = (
    r"""
<p class="lede">Everything below is two years. CAISO day-ahead, calendar 2024 and 2025, at
three nodes chosen to differ rather than to agree: <b>NP15</b>, the northern hub;
<b>SP15</b>, the southern hub where the solar is; and <b>SLAP_PGEB</b>, a PG&amp;E Bay
sub-LAP that carries congestion the hubs do not. <b>17,544 hours each, no gaps at any of
the three.</b></p>

<p>Two years rather than one, and the reason is not thoroughness. A single year of this
market produced a finding that a second year deleted — a far-tail asymmetry at
<i>p</i>&nbsp;=&nbsp;0.032 on 2025 alone, which fell to nothing once 2024 was added. The
second year is the control, and the section below on what was wrong starts with that one.</p>

<p>The prices arrive through <a href="mkt.html">mkt</a>. A forecasting library should not
also be a download manager, and several libraries here want the same series. CAISO and ERCOT
go to its hand-rolled loaders; MISO, PJM and SPP go through its gridstatus wrapper, so
<code>MktSource</code> routes nine markets and owns none of the fetching.</p>

<h3>The two years are not the same market</h3>

<table><thead><tr><th>node</th><th>hours</th><th>mean</th><th>p99</th><th>max</th>
<th>hours below zero</th></tr></thead><tbody>
<tr><td>NP15 hub</td><td>17,544</td><td>$39.5</td><td>$108.8</td><td>$582.6</td><td>559</td></tr>
<tr><td>SP15 hub</td><td>17,544</td><td>$32.5</td><td>$91.8</td><td>$614.4</td><td><b>2,145</b></td></tr>
<tr><td>PG&amp;E Bay sub-LAP</td><td>17,544</td><td>$43.1</td><td>$114.4</td><td>$607.1</td><td>367</td></tr>
</tbody></table>

<p>2025 on its own tops out near $110 at every node. 2024 reached <b>$582 to $614</b>. A
model fitted and scored inside 2025 never sees a scarcity event worth the name, and a
backtest confined to it would report calibration that the following year would not
support. SP15 spends <b>2,145 hours below zero</b> — a quarter of a year of negative
prices — which is the solar, and which is why its volatile regime is the cheap one rather
than the expensive one.</p>
"""
)

HARNESS = (
    r"""
<p class="lede">Published price-forecasting results are mostly not comparable with one
another. Different ISO, different period, different split, different metric, and often
enough a look at the future that nobody mentions because nobody noticed. A model that
beats a baseline under an evaluation it chose for itself has demonstrated very little.</p>

<p>So the backtest harness is the primary thing here and the models are its clients. Every
model gets identical folds. Every model returns the same scenario type, so a seasonal-naive
baseline and a regime-switching model are interchangeable at the call site. Ranking is by
CRPS, with pinball loss at the tenth and ninetieth percentiles for the tails.</p>

<p><code>RollingOrigin</code> owns the splits, and a test asserts that no fold's training
window reaches past its test window. That test exists because the assertion is cheap and
the failure is silent.</p>
"""
)

LEAK = (
    r"""
<p class="lede">The page used to claim the harness makes leakage hard. Claiming it is
cheap, so here is one instead, running in the browser, with a dial on it.</p>

<p>A day-ahead forecast is made <em>once</em>, before the day, from information ending at
the fold boundary. The leaking model is identical to the honest one except that it is
re-anchored to the previous <em>actual</em> hour every so often, which is a feature built
from a lag shorter than the horizon — the leak that actually happens in price work, and
the one <code>lagged()</code> refuses at construction rather than leaving to be noticed in
a score.</p>

<p>NP15, 641 daily folds, 100 scenarios — the explorer's own defaults, so these are the
numbers it prints:</p>

<table><thead><tr><th>re-anchored every</th><th>CRPS</th>
<th>apparent improvement</th></tr></thead><tbody>
<tr><td>24 h — never inside its own window</td><td>$7.77</td><td>honest</td></tr>
<tr><td>12 h</td><td>$7.46</td><td>4.0%</td></tr>
<tr><td>6 h</td><td>$5.23</td><td>32.7%</td></tr>
<tr><td>3 h</td><td>$4.51</td><td>41.9%</td></tr>
<tr><td><b>1 h</b></td><td><b>$2.96</b></td><td><b>62.0%</b></td></tr>
</tbody></table>

<p><b>Nothing about the leaking output looks wrong.</b> The PIT histogram does not flatten
suspiciously, the coverage does not blow out, the parameters are unremarkable. It looks
like a better model, which is the entire problem: there is no diagnostic on the output
side that distinguishes a good forecast from a forecast that cheated. The only defense is
structural, which is why the lag check is at construction and why the splitter owns the
folds rather than advising on them.</p>

<p><b>The embargo does not help here</b>, and the dial will show you that too. Measured at
0, 6, 12, 24 and 48 hours of embargo, the leak's advantage stays between 60 and 69% and
moves non-monotonically, which is sampling rather than signal. An embargo blunts leakage
through a slow-moving feature that straddles the boundary; it cannot touch a feature that
reads inside the test window directly. Two different failures, and only one of them has a
knob — which is worth knowing before an embargo is offered as the answer to a leakage
question.</p>

<p class="muted"><a href='""" + PANEL + r"""'><b>The evaluation explorer</b></a> runs
every model, fold by fold, in the browser — change the node, the horizon, the training
window, the embargo or the leak and watch every number move.</p>
"""
)

STRUCTURE = (
    r"""
<p>A power price reverts to a level, it spikes, and the spikes decay. That last property
decides what kind of model you need, and it rules out the obvious alternative before you
have written any code.</p>
"""
)

STRUCTURE_TAIL = (
    r"""
<p>You could fit something with heavy-tailed independent innovations instead. It would
match the marginal distribution of prices essentially perfectly and be useless, because it
generates a $600 hour and then treats the next hour as a fresh draw. Real scarcity decays
over hours. Measured at these nodes, an hour after a jump <b>1.14 to 1.25 of it is still
there</b>, and six hours after, 0.86 to 0.95. The jump enters the state and leaves slowly.</p>

<p>That measurement is also what caught the library's own test fixture. The synthetic
source every jump test was fitted against added its spikes to the price <em>after</em>
building the mean-reverting state, which made them one-period outliers: in full for an
hour, gone entirely the next — 1.00 then 0.00. It was precisely the alternative the module
docstring opens by arguing is useless, and it had been the test data for the argument.</p>

<h3>The half-life the documentation predicted, and the estimator that would not produce it</h3>

<p><code>half_life_hours</code> is documented as the number to sanity check against the
market, expecting single-digit hours for a spiky nodal market. It came back at <b>42 to 63
hours</b> at all three nodes. The expectation was right about the market; the estimator was
what did not deliver it.</p>

<p>The fit classifies jumps on a robust scale, then withholds from the AR(1) both the jump
<em>and</em> every large move inside the reversion window after it. Those withheld moves are
the fastest reversions in the series, and an AR(1) slope is driven by its extremes:</p>

<table><thead><tr><th>node</th><th>as fitted</th><th>jump withheld, reversion kept</th>
<th>nothing withheld</th><th>ratio</th><th>share of moves dropped</th></tr></thead><tbody>
<tr><td>NP15</td><td>46.11 h</td><td><b>9.09 h</b></td><td>7.72 h</td><td>5.97&times;</td><td>2.3%</td></tr>
<tr><td>SP15</td><td>62.51 h</td><td><b>5.82 h</b></td><td>5.60 h</td><td>11.17&times;</td><td>6.4%</td></tr>
<tr><td>PG&amp;E Bay</td><td>41.83 h</td><td><b>7.64 h</b></td><td>7.27 h</td><td>5.75&times;</td><td>2.4%</td></tr>
</tbody></table>

<p>Dropping two to six per cent of the transitions moved the headline interpretable
parameter by a factor of six to eleven. The middle column is the defensible choice and the
argument is internal to the model rather than a matter of taste: there is no separate
jump-decay process here, so a jump enters the state and decays through the
Ornstein–Uhlenbeck term. The move after a jump <em>is</em> the reversion mechanism the
parameter measures, and withholding it discards the best evidence about the quantity being
estimated. Withholding the jump itself stays right — that one is genuinely not a diffusion
step.</p>

<p>Corrected, the middle column reads 5.8 to 9.1 hours, which is the single-digit figure
the documentation had predicted all along.</p>
"""
)

WRONG = (
    r"""
<p class="lede">Three more claims this library made about itself, tested against the two
years above. All three were wrong, and the first was a finding of mine that a second year of
data deleted.</p>

<h3>A finding that did not survive its own control</h3>

<p>The jump model carries an asymmetry parameter, and the comment explaining it says a
symmetric jump model "puts mass on negative spikes that do not occur." Measured on 2025
alone, the far tail did lean upward: 68.9% of moves beyond 5&sigma; were up,
<i>p</i>&nbsp;=&nbsp;0.032, and I wrote that down as the finding — the asymmetry is real
but lives further out than the model looks.</p>

<p>Adding 2024 — the year carrying the $582 to $614 prints, so the year that should have
<em>supplied</em> the upward tail — took it to 51.7%.</p>

<table><thead><tr><th>threshold</th><th>distinct hours</th><th>upward</th>
<th>95% CI</th><th><i>p</i></th></tr></thead><tbody>
<tr><td>&gt;3&sigma; — the model's own</td><td>196</td><td>57.7%</td><td>[50.7%, 64.4%]</td><td>0.076</td></tr>
<tr><td>&gt;4&sigma;</td><td>118</td><td>55.1%</td><td>[46.1%, 63.8%]</td><td>0.62</td></tr>
<tr><td>&gt;5&sigma;</td><td>87</td><td>51.7%</td><td>[41.4%, 61.9%]</td><td>1.00</td></tr>
<tr><td>&gt;6&sigma;</td><td>68</td><td>51.5%</td><td>[39.8%, 62.9%]</td><td>1.00</td></tr>
</tbody></table>

<p>Nothing is distinguishable from a coin, and the asymmetry does not strengthen as the
tail is cut further out — which is what it would do if the effect were real and merely
diluted. The single-year version rested on 45 events and its significance was mostly the
multiplicity of having tried four thresholds. One hour per distinct hour, incidentally,
not one per node: NP15 and PG&amp;E Bay overlap 70% of their tail events, and counting per
node would have called one move three.</p>

<p>The intuition is not baseless, it is from somewhere else — scarcity pricing in
real-time markets. This is <b>day-ahead</b> in a solar-heavy system, where the large
one-step moves are mostly midday collapses rather than scarcity, and where scarcity
largely shows up in real time instead. Seasonally the sign does flip, Q1 at SP15 being 36%
upward against Q3's 65%, and a parameter fitted on a year averages the two to nothing.
That part survived the second year.</p>

<h3>Advice that sends the reader after a bug that is not there</h3>

<p>The user guide's troubleshooting table said a symmetric <code>jump_sign</code> means a
spike's reversion was counted as a second, opposite jump, and to raise
<code>reversion_window</code>. Raising it from one hour to twenty-four moves the upward
share by nothing at all, while jumps per day more than halves — so the window is
demonstrably working and the symmetry is not an artifact of it. The row now says so.</p>

<h3>The volatile regime is the cheap one</h3>

<p><code>filt.markov</code> resolves label switching by ordering states by mean. That is
deterministic and is the right convention for the job, and it says nothing about which
state is volatile. The regime model described its two states as calm and scarce, and the
tests asserted that the higher-mean state was the more volatile one. At two of three nodes
it is the other way around:</p>

<table><thead><tr><th>node</th><th>&sigma; state 0</th><th>&sigma; state 1</th>
<th>volatile state</th><th>its share of hours</th></tr></thead><tbody>
<tr><td>NP15</td><td>41.8</td><td>8.2</td><td><b>0</b>, the cheaper one</td><td>22.8%</td></tr>
<tr><td>SP15</td><td>39.7</td><td>8.2</td><td><b>0</b>, the cheaper one</td><td>28.2%</td></tr>
<tr><td>PG&amp;E Bay</td><td>8.2</td><td>45.8</td><td>1</td><td>19.4%</td></tr>
</tbody></table>

<p>The cause is physical rather than numerical. In a solar-heavy day-ahead market the
volatile regime is the midday collapse — prices falling toward and through zero — not a
scarcity event. The high-mean state is the calm evening peak. "Scarce" was the wrong name,
and code reading state 1 as the scarce one is wrong at two of these three nodes.
<code>summary()</code> now reports <code>volatile_state</code> outright. The regime holds
19 to 28% of hours at every node, which is also why the old assertion that it holds under
10% could only ever have passed against a fixture whose spikes lasted an hour.</p>
"""
)

HOURS = (
    r"""
<p class="lede">This is the part worth the two years. Scored over 641 daily folds with
hour classes cut on the <em>observed</em> price — so every model is graded on the same
hours rather than on its own worst ones — the ranking reverses.</p>

<table><thead><tr><th>node</th><th>model</th><th>all hours</th><th>calm 90%</th>
<th>top 10%</th><th>top 1%</th></tr></thead><tbody>
<tr><td rowspan="3">NP15</td><td>seasonal naive</td><td><b>7.52</b></td><td><b>6.48</b></td><td>16.86</td><td>68.04</td></tr>
<tr><td>hour-of-week</td><td>8.49</td><td>7.29</td><td>19.30</td><td>77.72</td></tr>
<tr><td>jump diffusion</td><td>7.77</td><td>7.23</td><td><b>12.64</b></td><td><b>46.53</b></td></tr>
<tr><td rowspan="3">SP15</td><td>seasonal naive</td><td><b>8.82</b></td><td><b>7.88</b></td><td>17.29</td><td>70.31</td></tr>
<tr><td>hour-of-week</td><td>9.48</td><td>8.60</td><td>17.42</td><td>75.15</td></tr>
<tr><td>jump diffusion</td><td>10.51</td><td>9.88</td><td><b>16.21</b></td><td><b>46.08</b></td></tr>
<tr><td rowspan="3">PG&amp;E Bay</td><td>seasonal naive</td><td><b>8.02</b></td><td><b>6.82</b></td><td>18.78</td><td>73.87</td></tr>
<tr><td>hour-of-week</td><td>8.35</td><td>7.00</td><td>20.47</td><td>83.32</td></tr>
<tr><td>jump diffusion</td><td>8.15</td><td>7.54</td><td><b>13.64</b></td><td><b>51.04</b></td></tr>
</tbody></table>

<p>CRPS in USD/MWh, lower better. <b>Seasonal naive wins the headline at all three nodes.
On the top 1% of hours it loses at all three, by 32%, 34% and 31%.</b></p>

<p>So a leaderboard ranked on mean CRPS says the structural model is not worth its
complexity, and the hours a battery or a tail product actually lives in say the opposite
by about a third. Both numbers are correct. They are answers to different questions, and
only one of them is usually printed.</p>

<p>The mechanism is in the same table. The jump model carries a persistent state and a fat
upper tail, so its interval is too wide on a calm night — it pays for that in every one of
the 90% of hours that are calm — and close to right on the rare ones. Seasonal naive has
no state and a bootstrap spread, so it is sharp where sharpness is free and hopeless where
it is not.</p>

<p><b>None of this is visible in a skill score.</b> Skill is a ratio of means, and a ratio
of means over a skewed distribution is dominated by the common case. The worst 1% of hours
carries 7 to 14% of total CRPS and the worst 10% carries 30 to 43% — the tail is not large
enough to move the mean much, which is exactly why the mean cannot answer a question about
the tail.</p>
"""
)

PROVES = (
    r"""
<p>A leakage-safe harness does not make a model good. It makes a comparison honest, and on
this data the honest comparison is uncomfortable in three directions at once: a trivial
baseline wins the average and loses the hours anyone is paying for; the one structural model
that wins outright wins by 2 to 6 per cent rather than the 40 the synthetic fixture
advertised; and the largest effect on the whole board is a preprocessing step that is still
leaving a daily cycle in its own output.</p>

<p>Two years of one market is still two years of one market. Nothing above should be cited
as a property of electricity prices; the point of the harness is that the same comparison
re-runs on whichever period and node the reader actually cares about, and the explorer is
there so that is a slider rather than a request.</p>

<p>What does generalize is the method, and most of it is about what to do when a result
disagrees with you:</p>

<ul class="body">
  <li><b>Fix the evaluation before the models</b>, and demonstrate the leak rather than
      claiming the harness prevents it.</li>
  <li><b>Report the hour classes, not only the mean.</b> A ratio of means over a skewed
      distribution answers a question about the common case, whatever it was asked.</li>
  <li><b>Measure the agreement of any second implementation</b> rather than trusting it.
      Writing that check here found the first version of the check was wrong.</li>
  <li><b>When one more year deletes your finding, the year is worth more than the finding.</b>
      The far-tail asymmetry above was significant on 2025 and gone on 2024&ndash;2025.</li>
  <li><b>When a fix makes the score worse, follow it.</b> Correcting the half-life cost CRPS
      at two nodes, and following that is what turned up a residual with two timescales in
      it and a deseasonalizer that leaves a daily cycle behind — neither of which was
      visible from the thing being fixed.</li>
</ul>
"""
)

RESULTS = (
    r"""
<p class="lede">Every model on identical folds: two years, 92 weekly folds, 200 scenarios,
seasonal naive as the reference. Weekly rather than daily because the regime model refits a
hidden Markov model from scratch on an expanding window and costs 7.85 s a fold against the
jump diffusion's 0.01 s — eight hundred times more, nearly all of it re-deriving the same
two states.</p>

<table><thead><tr><th>node</th><th>model</th><th>CRPS</th><th>skill</th>
<th>p10</th><th>p90</th><th>MAE</th><th>cov80</th></tr></thead><tbody>
<tr><td rowspan="5">NP15</td><td><b>regime switching</b></td><td><b>7.338</b></td><td>+6.0%</td><td>2.817</td><td>2.388</td><td>9.533</td><td>86.9%</td></tr>
<tr><td>seasonal naive</td><td>7.809</td><td>ref</td><td>3.016</td><td>3.126</td><td>9.712</td><td><b>43.8%</b></td></tr>
<tr><td>jump diffusion, pre-0.3 fit</td><td>8.014</td><td>&minus;2.6%</td><td>2.361</td><td>3.687</td><td>10.083</td><td>79.4%</td></tr>
<tr><td>jump diffusion</td><td>8.390</td><td>&minus;7.4%</td><td>3.220</td><td>3.334</td><td>9.454</td><td>92.7%</td></tr>
<tr><td>jump diffusion, raw prices</td><td>11.383</td><td>&minus;45.8%</td><td>3.657</td><td>4.458</td><td>14.515</td><td>87.1%</td></tr>
<tr><td rowspan="5">SP15</td><td><b>regime switching</b></td><td><b>8.873</b></td><td>+2.2%</td><td>3.053</td><td>3.188</td><td>11.870</td><td>85.7%</td></tr>
<tr><td>seasonal naive</td><td>9.070</td><td>ref</td><td>3.593</td><td>3.580</td><td>11.199</td><td><b>42.9%</b></td></tr>
<tr><td>jump diffusion</td><td>9.779</td><td>&minus;7.8%</td><td>3.653</td><td>3.655</td><td>11.849</td><td>93.3%</td></tr>
<tr><td>jump diffusion, pre-0.3 fit</td><td>10.658</td><td>&minus;17.5%</td><td>3.814</td><td>4.131</td><td>13.906</td><td>77.7%</td></tr>
<tr><td>jump diffusion, raw prices</td><td>16.335</td><td>&minus;80.1%</td><td>4.876</td><td>5.725</td><td>22.570</td><td>86.3%</td></tr>
<tr><td rowspan="5">PG&amp;E Bay</td><td><b>regime switching</b></td><td><b>7.679</b></td><td>+6.5%</td><td>2.987</td><td>2.450</td><td>9.966</td><td>85.6%</td></tr>
<tr><td>seasonal naive</td><td>8.213</td><td>ref</td><td>3.201</td><td>3.290</td><td>10.191</td><td><b>42.3%</b></td></tr>
<tr><td>jump diffusion, pre-0.3 fit</td><td>8.408</td><td>&minus;2.4%</td><td>2.431</td><td>3.791</td><td>10.747</td><td>79.2%</td></tr>
<tr><td>jump diffusion</td><td>8.621</td><td>&minus;5.0%</td><td>3.247</td><td>3.306</td><td>9.987</td><td>92.3%</td></tr>
<tr><td>jump diffusion, raw prices</td><td>11.178</td><td>&minus;36.1%</td><td>3.643</td><td>4.247</td><td>14.080</td><td>86.1%</td></tr>
</tbody></table>

<p>Three readings, in ascending order of how much they should change your mind.</p>

<p><b>Deseasonalizing is worth more than the rest of the model.</b> Turning <code>seasonal</code>
off costs 36 to 80 per cent — the largest single effect on the board, and it is a
preprocessing step rather than a model.</p>

<p><b>The baseline's nominal 80% interval covers 42 to 44% of outcomes.</b> It places second
or third on CRPS while being wrong about its own uncertainty by nearly half, because a
bootstrap around a seasonal mean has no representation of a spike in it at all. A ranking
that printed CRPS alone would recommend it.</p>

<p><b>Regime switching wins everywhere, by 2 to 6 per cent.</b> On three months of synthetic
prices the same comparison showed +40%. The distance between those two numbers is most of
what a real dataset buys, and it is why the previous version of this page should not have
been read as a result.</p>
"""
)

TIMESCALES = (
    r"""
<p class="lede">The half-life correction above made the score <em>worse</em> at two of three
nodes. Following that is how the page ends up somewhere more interesting than a fix.</p>

<p>The pre-0.3 fit beats the corrected one at NP15 and PG&amp;E Bay while reporting a
half-life of 46 and 42 hours against a measured 12. A parameter can be wrong and the
forecast built on it can score better:</p>

<table><thead><tr><th>node</th><th>setting</th><th>&alpha;</th><th>half-life</th>
<th>&sigma;</th><th>stationary SD</th><th>cov80</th></tr></thead><tbody>
<tr><td rowspan="2">NP15</td><td>corrected</td><td>0.0762</td><td>9.09 h</td><td>7.39</td><td>19.65</td><td>92.7%</td></tr>
<tr><td>pre-0.3</td><td>0.0150</td><td>46.11 h</td><td>3.17</td><td>18.42</td><td><b>79.4%</b></td></tr>
<tr><td rowspan="2">SP15</td><td>corrected</td><td>0.1191</td><td>5.82 h</td><td>9.37</td><td>20.36</td><td>93.3%</td></tr>
<tr><td>pre-0.3</td><td>0.0111</td><td>62.51 h</td><td>3.05</td><td>20.57</td><td>77.7%</td></tr>
<tr><td rowspan="2">PG&amp;E Bay</td><td>corrected</td><td>0.0907</td><td>7.64 h</td><td>8.18</td><td>20.08</td><td>92.3%</td></tr>
<tr><td>pre-0.3</td><td>0.0166</td><td>41.83 h</td><td>3.40</td><td>18.83</td><td><b>79.2%</b></td></tr>
</tbody></table>

<p><b>The two fits describe the same long-run spread by opposite routes</b> — slow reversion
with small shocks, or fast reversion with large ones — and their stationary standard
deviations agree to within a point. They are nearly observationally equivalent in the
marginal, which is the identification problem the model's own first paragraph warns about.</p>

<p>Over a day they are not equivalent. Started from the last observed residual, a 46-hour
half-life stays near its anchor and covers 79.4% against a nominal 80%; a 9-hour half-life
reaches most of its stationary width inside the forecast window and covers 92.7%. <b>The old
estimator was wrong twice in ways that cancelled at a 24-hour horizon.</b> Correcting the
exclusion rule fixed the half-life and broke the cancellation, because &sigma; is now
estimated from residuals that include the jump reversions and absorbs their magnitude as
diffusion.</p>

<p>The obvious refinement does not work either. Taking the slope from the transitions that
keep the reversions and &sigma; from those that do not gives the right half-life with
&sigma; near 3.5 — and a stationary spread of 7.7 to 8.9 against an observed residual
standard deviation of about 21. Those reversions carry variance the process needs.</p>

<h3>There is no single half-life to estimate</h3>

<p>If one Ornstein&ndash;Uhlenbeck process generated the residual its autocorrelation would
be exponential, and the half-life implied at every lag would be the same number. It is not:</p>

<table><thead><tr><th>node</th><th>h=1</th><th>h=3</th><th>h=12</th><th>h=24</th>
<th>h=96</th><th>h=168</th><th>h=720</th></tr></thead><tbody>
<tr><td>NP15</td><td>7.7</td><td>7.3</td><td>14.2</td><td>96.5</td><td>98.6</td><td>142.2</td><td>358.2</td></tr>
<tr><td>SP15</td><td>5.6</td><td>5.0</td><td>8.7</td><td>85.8</td><td>102.2</td><td>143.7</td><td>411.2</td></tr>
<tr><td>PG&amp;E Bay</td><td>7.3</td><td>6.9</td><td>13.3</td><td>87.1</td><td>88.5</td><td>128.2</td><td>322.4</td></tr>
</tbody></table>

<p>It rises by a factor of fifty across the range. These are superposed timescales — scarcity
resolving over hours, fuel and hydro conditions over weeks — and a single AR(1) has to pick a
compromise between them. <b>Which compromise is exactly what the exclusion rule was deciding:</b>
dropping the fastest reversions pushed the estimate toward the slow component, keeping them
pulls it toward the fast one.</p>

<p>So "the half-life" was the wrong thing to have been arguing about. Both numbers are real
features of the series and neither is the parameter, because the parameter does not exist.
The honest fix is a two-component model, which is a larger change than a flag, and that
belongs on a roadmap rather than in a footnote.</p>

<h3>And the profile leaves a daily cycle behind</h3>

<p>The residual autocorrelation around the daily lag, where a smooth decay has nothing:</p>

<table><thead><tr><th>node</th><th>h=20</th><th>h=22</th><th>h=23</th><th>h=24</th>
<th>h=25</th><th>h=26</th><th>h=28</th></tr></thead><tbody>
<tr><td>NP15</td><td>0.649</td><td>0.720</td><td>0.789</td><td><b>0.842</b></td><td>0.777</td><td>0.701</td><td>0.616</td></tr>
<tr><td>SP15</td><td>0.549</td><td>0.642</td><td>0.747</td><td><b>0.824</b></td><td>0.729</td><td>0.619</td><td>0.518</td></tr>
<tr><td>PG&amp;E Bay</td><td>0.627</td><td>0.704</td><td>0.774</td><td><b>0.826</b></td><td>0.759</td><td>0.682</td><td>0.593</td></tr>
</tbody></table>

<p>A sharp peak at exactly 24 hours, 1.33 to 1.54 times the mean of its neighbours at lags 20
and 28. The series has been deseasonalized and still has a daily cycle in it, because the
profile is additive and estimated once: a median per hour-of-week bucket removes the
<em>average</em> daily shape but not day-to-day variation in that shape's amplitude — and the
amplitude of a Californian daily cycle varies enormously with how much solar is on the
system.</p>

<p>This matters more than it looks. The jump model's docstring is explicit that fitting raw
prices "measures the diurnal cycle as if it were mean reversion, and reports a half-life of a
few hours for every market on earth," and the deseasonalizing option exists to prevent
precisely that. <b>A partial removal does a partial version of the same thing</b>, and the
short-lag half-life estimates above are contaminated by it. The leaderboard says removing the
shape at all is worth 36 to 80 per cent, so removing it <em>well</em> is where the next
improvement is — not in the jump classifier that three of these findings have been about.</p>
"""
)
