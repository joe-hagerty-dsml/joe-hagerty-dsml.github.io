r"""firm's page, on a settled year of CAISO renewables.

Every number here comes from one fetch - the ``SLD_REN_FCST`` family, both the
metered view and the day-ahead forecast the market cleared against - and from
the library's own ladder run over it. The findings are written up in
``docs/firm-findings.md`` and reproduced by ``tools/firm_real_run.py`` and
``tools/firm_probabilistic_run.py``.

The page this replaces ran on ``simulate_fleet`` and published four claims
measured there. All four came out differently on the real fleet and two came
out backwards, which is most of what this page is now about.
"""

from __future__ import annotations

THREE_NUMBERS = (
    r"""
<p class="lede">The scheduler wants a forecast for the site. The trader wants one for the
zone. The reserve study wants one for the ISO. If those three numbers are produced
independently they will not add up, and three people are now acting on three different
descriptions of the same set of turbines.</p>

<p>That is the problem this library solves, and it is worth being precise that it is a
<em>consistency</em> problem rather than an accuracy problem. The measurements further down
are unambiguous on the point: on a real fleet, choosing a reconciliation method moves error
by about <b>2%</b>, and choosing a forecaster moves it by about <b>60%</b>. Reconciliation
buys coherence. Adopt it for that.</p>
"""
)

FLEET = (
    r"""
<p class="lede">The fleet is CAISO's own: three trading hubs by two resource types, which
sum to the hub and then to the ISO. Ten series, 8,759 hours, metered output as truth.</p>

<table><thead><tr><th>series</th><th>mean</th><th>max</th>
<th>error SD of the base forecast</th></tr></thead><tbody>
<tr><td>SP15_Solar</td><td>4,043 MW</td><td>13,514 MW</td><td>1,105 MW</td></tr>
<tr><td>SP15_Wind</td><td>1,291 MW</td><td>3,907 MW</td><td>823 MW</td></tr>
<tr><td>ZP26_Solar</td><td>779 MW</td><td>2,967 MW</td><td>247 MW</td></tr>
<tr><td>NP15_Solar</td><td>643 MW</td><td>2,340 MW</td><td>221 MW</td></tr>
<tr><td>NP15_Wind</td><td>436 MW</td><td>1,258 MW</td><td>294 MW</td></tr>
<tr><td><b>ZP26_Wind</b></td><td><b>25 MW</b></td><td><b>88 MW</b></td><td><b>21 MW</b></td></tr>
</tbody></table>

<p>The last row is 25 megawatts against SP15_Solar's four gigawatts, and it decides the
result of two of the sections below. A hierarchy with a 79-fold spread in error scale is
not a neutral input to a method that inverts a covariance matrix.</p>

<p>The data arrives through <a href="mkt.html">mkt</a>, which publishes two views of the
same feed: metered output at 100% coverage, and the day-ahead forecast at <b>8,088 of the
year's 8,760 intervals</b>. That shortfall is reported rather than padded, and it is the
only reason the two views were joined on their timestamps instead of by position — a
positional join compares a forecast to the wrong hour, silently, and returns a plausible
number.</p>
"""
)

PREMISE = (
    r"""
<p class="lede">Reconciliation corrects base forecasts that disagree across levels. Whether
they disagree is a property of <em>the forecaster</em>, not of the hierarchy — and nothing
in this library's documentation said so until this page was written.</p>

<p>Fit the same linear forecaster at every level and the base forecasts are already
coherent: the mean of a sum is the sum of the means, so the ISO prediction <em>is</em> the
sum of the leaf predictions. Running the full ladder on an hour-of-day climatology, the
library's own baseline:</p>

<table><thead><tr><th>method</th><th>RMSE</th><th>skill vs base</th></tr></thead><tbody>
<tr><td>base</td><td>1911.7</td><td>0.0%</td></tr>
<tr><td>ols</td><td>1910.7</td><td>0.0%</td></tr>
<tr><td>wls_var</td><td>1910.9</td><td>0.0%</td></tr>
<tr><td>wls_struct</td><td>1911.0</td><td>0.0%</td></tr>
<tr><td>mint_shrink</td><td>1911.6</td><td>0.0%</td></tr>
<tr><td>bottom_up</td><td>1912.2</td><td>&minus;0.0%</td></tr>
</tbody></table>

<p><b>Six identical rows.</b> A study built this way looks like it ran and measures nothing.
The only thing that caught it here is that <code>probabilistic_study</code> reports
<code>coherence_before</code> — the library does check, and the number was the tell.</p>

<p>So everything below uses an analog ensemble per series instead, matched on each series'
own lagged output at 24, 48 and 168 hours, which is what a day-ahead forecast actually has.
It is not linear in the data: the historical hours it matches for the ISO are not the hours
it matches for a leaf. The base forecasts disagree by <b>130.9 MW on average</b>, and that
disagreement is the premise of the exercise.</p>
"""
)

QUANTILES = (
    r"""
<p class="lede">Quantiles are not additive. Summing the sites' own p99 values assumes every
site peaks in the same interval, so the gap between that sum and the fleet's true p99 is a
direct measure of how far the fleet is from perfect dependence. This page used to say the
gap was 22%. On the real fleet it is 14.1%, and the shape is the more interesting part.</p>

<table><thead><tr><th>quantile</th><th>sum of the six leaves</th><th>true fleet</th>
<th>overstated by</th></tr></thead><tbody>
<tr><td>p90</td><td>19,948 MW</td><td>17,393 MW</td><td>14.7%</td></tr>
<tr><td>p95</td><td>21,532 MW</td><td>18,536 MW</td><td><b>16.2%</b></td></tr>
<tr><td>p99</td><td>22,963 MW</td><td>20,129 MW</td><td>14.1%</td></tr>
<tr><td>p99.9</td><td>23,723 MW</td><td>21,770 MW</td><td><b>9.0%</b></td></tr>
</tbody></table>

<p>The overstatement <b>peaks at p95 and falls to 9.0% by p99.9</b> — it is weakest exactly
where a tail product lives. That is the opposite of the natural assumption, and the reason
is the mechanism stated above: extreme fleet output <em>requires</em> the zones to peak
together, so dependence rises with the quantile and the error of assuming it shrinks.</p>

<p>That shape is <em>not</em> a discovery of the real data, and the first version of this
section said it was. Measured on the simulated fleet at the configuration the old figure
used, it runs 27.8% at p90, 28.4% at p95, 25.0% at p99 and 14.8% at p99.9 — the same
arc, a little higher throughout. It is a general property of quantile subadditivity, and
it reads as new only because nobody had looked.</p>

<p>What the real fleet does establish is the part that matters more: <b>the magnitude is a
property of the fleet's dependence structure and does not transfer.</b> Twenty-five per cent
on a simulated twelve-site fleet, 14.1% on CAISO's six-series one. The error was never the
number — it was quoting one fleet's number as though it characterized fleets.</p>

<p>One level down, where only two fuels combine into a hub, the effect is smaller again —
9.0% at NP15, 10.6% at SP15, 2.4% at ZP26. Two components cannot diversify each other the
way six can, which is the same statement from the other side.</p>

<p class="muted">The figure that used to sit here showed this on a simulated fleet, where
the number was 22%. It has been removed rather than recaptioned: a figure asserting a
measured result about "this fleet" has to be about the fleet the page is about.</p>
"""
)

LADDER = (
    r"""
<p class="lede">Five methods, 4,380 hours out of sample, against a base forecast that
genuinely disagrees across levels.</p>

<table><thead><tr><th>method</th><th>RMSE</th><th>skill vs base</th><th>leaves</th>
<th>hubs</th><th>ISO</th></tr></thead><tbody>
<tr><td><b>ols</b></td><td><b>1174.9</b></td><td><b>+0.2%</b></td><td>770.5</td><td>1149.4</td><td>2505.5</td></tr>
<tr><td>base</td><td>1176.7</td><td>0.0%</td><td>778.9</td><td>1154.4</td><td><b>2491.7</b></td></tr>
<tr><td>wls_struct</td><td>1181.6</td><td>&minus;0.4%</td><td>772.7</td><td>1155.2</td><td>2525.1</td></tr>
<tr><td>wls_var</td><td>1182.3</td><td>&minus;0.5%</td><td>773.3</td><td>1154.0</td><td>2528.8</td></tr>
<tr><td>bottom_up</td><td>1198.3</td><td>&minus;1.8%</td><td>778.9</td><td>1171.7</td><td>2569.3</td></tr>
<tr><td>mint_shrink</td><td>1200.0</td><td>&minus;2.0%</td><td>779.7</td><td>1173.1</td><td>2573.9</td></tr>
</tbody></table>

<p>OLS, which estimates nothing at all, is the only method that beats doing nothing — by
0.2%. MinT, which this page previously presented as the best of them, is <b>last</b>. And at
the ISO level every method is worse than the unreconciled base.</p>

<p>Read the whole table before reading the ranking. The spread from best to worst is 2.2%.
On a fleet where the operational forecast is two and a half times more accurate than any
base forecast here, a 2.2% spread is not where the decision is.</p>
"""
)

MINT = (
    r"""
<p class="lede">The user guide explained a MinT loss as "small hierarchy, short history."
That diagnosis is wrong on this fleet, and three measurements say so.</p>

<h3>More history makes it worse</h3>

<table><thead><tr><th>covariance window</th><th>periods</th><th>MinT against OLS</th></tr></thead><tbody>
<tr><td>30% of the span</td><td>1,314</td><td>&minus;0.04%</td></tr>
<tr><td>50%</td><td>2,190</td><td>+0.82%</td></tr>
<tr><td>70%</td><td>3,066</td><td><b>+2.14% worse</b></td></tr>
<tr><td>90%</td><td>3,942</td><td>+1.39%</td></tr>
</tbody></table>

<p>If the problem were an under-determined covariance, more of it would help. It does not.</p>

<h3>The covariance is badly conditioned, and the shrinkage declines to fix it</h3>

<p>The error standard deviations span <b>79&times;</b>, from 1,651 MW at the ISO to 21 MW at
ZP26_Wind. Two series are nearly collinear — <b>ZP26 against ZP26_Solar at
&rho;&nbsp;=&nbsp;+0.992</b> — because ZP26_Wind contributes 21 MW of error against its
sibling's 247, so the zone's error <em>is</em> the solar error and the aggregate carries
almost no independent information. The covariance condition number is
<b>4.0&nbsp;&times;&nbsp;10<sup>4</sup></b>.</p>

<p>Schäfer&ndash;Strimmer returns <b>&lambda;&nbsp;=&nbsp;0.0029</b>. It reads the
off-diagonal as real and regularizes almost nothing, taking the condition number only to
2.7&nbsp;&times;&nbsp;10<sup>4</sup>. That is correct behavior for an estimator — the
off-diagonal <em>is</em> real, with a median absolute correlation of 0.198 and a fifth of
the pairs above 0.5 — and it is useless as a remedy. The two jobs are not the same job.</p>

<h3>Removing one 25 MW series flips the result</h3>

<table><thead><tr><th>hierarchy</th><th>MinT against OLS</th></tr></thead><tbody>
<tr><td>ten series, as published</td><td>+2.14% worse</td></tr>
<tr><td>nine series, ZP26_Wind dropped</td><td><b>&minus;1.69% better</b></td></tr>
</tbody></table>

<p>So the failure mode here is <b>scale heterogeneity and a structurally redundant
aggregate</b>, not sample size. The guidance now says that: before trusting MinT, check the
condition number of the error covariance and the spread of error scale, and ask whether an
aggregate whose error is 99% explained by one child is carrying any information at all.</p>
"""
)

PROBABILISTIC = (
    r"""
<p class="lede">Two claims about the probabilistic path, both published from the simulated
fleet. The first is off by its sign; the second is off by its sign <em>and</em> by which
level it harms.</p>

<h3>No method improves CRPS</h3>

<p>The mathematical reference says "MinT improves CRPS at every level, by 22% overall."
Scored over 2,628 hours, with the covariance estimated on an earlier window that nothing
scored overlaps — the library is explicit that overlap is leakage and inflates MinT
specifically:</p>

<table><thead><tr><th>method</th><th>CRPS</th><th>vs base</th><th>ISO</th><th>hubs</th>
<th>leaves</th></tr></thead><tbody>
<tr><td><b>base</b></td><td><b>643.97</b></td><td>&mdash;</td><td>1222.54</td><td>451.03</td><td>258.35</td></tr>
<tr><td>bottom_up</td><td>659.64</td><td>&minus;2.4%</td><td>1260.59</td><td>459.99</td><td>258.35</td></tr>
<tr><td>mint_shrink</td><td>667.04</td><td>&minus;3.6%</td><td>1254.10</td><td>463.49</td><td>283.52</td></tr>
<tr><td>ols</td><td>680.34</td><td>&minus;5.6%</td><td>1274.63</td><td>481.21</td><td>285.17</td></tr>
<tr><td>wls_struct</td><td>691.93</td><td>&minus;7.4%</td><td>1326.09</td><td>475.53</td><td>274.18</td></tr>
<tr><td>wls_var</td><td>693.28</td><td>&minus;7.7%</td><td>1326.61</td><td>479.80</td><td>273.43</td></tr>
</tbody></table>

<p><b>Not one method improves CRPS, at any level.</b> The best available outcome is to lose
2.4%. The claim is not off by a margin — it has the sign wrong for this fleet.</p>

<h3>Reconciliation moves dispersion down the hierarchy</h3>

<p>The figure caption on the old page said reconciliation "narrows the plant-level 80%
interval by a third and drops its coverage from 81% to 73%" — a cost paid at the leaves. On
the real fleet, the leaves are where it <em>helps</em>:</p>

<table><thead><tr><th>method</th><th>leaf 80% width</th><th>leaf coverage</th>
<th>fleet 80% width</th><th>fleet coverage</th></tr></thead><tbody>
<tr><td>base</td><td>1011.4</td><td>66.9%</td><td>4140.0</td><td><b>63.0%</b></td></tr>
<tr><td>bottom_up</td><td>1011.4</td><td>66.9%</td><td>3695.5</td><td>55.1%</td></tr>
<tr><td>mint_shrink</td><td>1450.1</td><td><b>84.3%</b></td><td>3365.2</td><td>51.0%</td></tr>
<tr><td>ols</td><td>1161.8</td><td>82.7%</td><td>3004.2</td><td>46.8%</td></tr>
<tr><td>wls_var</td><td>946.8</td><td>71.6%</td><td>2398.4</td><td>38.3%</td></tr>
<tr><td>wls_struct</td><td>1022.8</td><td>79.8%</td><td>2402.6</td><td><b>38.2%</b></td></tr>
</tbody></table>

<p>Reconciliation <b>narrows the fleet total and widens the leaves</b>. The base was
under-dispersed at both ends — 63.0% at the fleet, 66.9% at the leaves, against a nominal
80% — and reconciliation brings the leaves to 80&ndash;84% while taking the fleet total down
to as low as 38%.</p>

<p>That matters more than the direction, because <b>the fleet total is the series a reserve
is sized from</b> — the library's own table footer says exactly that. A reader following the
old caption would have watched the leaves and missed it.</p>

<p>The sign is not a property of reconciliation. It depends on whether the base ensemble is
over- or under-dispersed, and the simulated fleet the claim came from evidently had a
calibrated base. An under-dispersed base is the common case for an analog ensemble, so the
direction measured here is the one a reader is more likely to meet. Either way the
instruction is the same, and the library already provides <code>coverage_gap</code> for it:
<b>measure coverage at the level you will size from.</b></p>
"""
)

PROVES = (
    r"""
<p>Four claims on this page were measured on a simulated fleet. Tested against a real one,
all four changed and two reversed. They are corrected above rather than deleted, because
which ones were wrong is the useful part.</p>

<p>The number that should govern how this page is read is not in the ladder at all. CAISO's
own day-ahead forecast, over the same hours and the same series:</p>

<table><thead><tr><th></th><th>RMSE overall</th><th>RMSE at the ISO</th></tr></thead><tbody>
<tr><td><b>CAISO day-ahead</b></td><td><b>476.6 MW</b></td><td><b>1,030.6 MW</b></td></tr>
<tr><td>best base forecast here</td><td>1,174.9 MW</td><td>2,491.7 MW</td></tr>
</tbody></table>

<p>Two and a half times better, because it uses numerical weather prediction and these base
forecasts use lagged output. <b>The reconciliation method is worth about 2%. The forecaster
is worth about 60%.</b> Same fleet, same hours, same units.</p>

<p>So the honest case for this library is not that it makes forecasts more accurate. On this
fleet it does not. It is that three people reading three numbers for the same turbines get
one answer instead of three, and that the cost of imposing that is small and now measured
rather than assumed. If the goal is accuracy, the money is in the forecaster, and
<a href="nodal.html">nodal</a> is the page about that.</p>
"""
)
