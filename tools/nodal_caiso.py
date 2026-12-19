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
also be a download manager, and four libraries here want the same series.</p>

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
<p class="lede">Four claims this library made about itself, tested against the two years
above. Three were wrong, and one of the three was a finding of mine that a second year of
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
<p>A leakage-safe harness does not make a model good. It makes a comparison honest, and
on this data the honest comparison is that a trivial baseline wins the average and loses
the hours anyone is paying for.</p>

<p>Two years of one market is still two years of one market. Nothing above should be cited
as a property of electricity prices; the point of the harness is that the same comparison
re-runs on whichever period and node the reader actually cares about, and the explorer is
there so that is a slider rather than a request.</p>

<p>What does generalize is the method. Fix the evaluation before the models. Report the
hour classes, not only the mean. Measure the agreement between any second implementation
and the first rather than trusting it. And when the data contradicts something you have
already written down, the second year is worth more than the first finding.</p>
"""
)
