"""arb's page, on a settled year of CAISO.

Every number here comes from one fetch - 2025 day-ahead at three nodes,
8,760 hours each with no gaps, through ``mkt`` - and from the library's
own linear program run over it. The interactive page beside it solves
the same problem a second way, which is what lets the two be held
against each other rather than believed separately.
"""

from __future__ import annotations

PANEL = "../maps/caiso-dispatch-light.html"

YEAR = (
    r"""
<p>Everything below is one year. CAISO day-ahead, calendar 2025, at three nodes chosen to
differ rather than to agree: <b>NP15</b>, the northern hub a capture rate is usually quoted
against; <b>SP15</b>, the southern hub where the solar is; and <b>SLAP_PGEB</b>, a PG&amp;E
Bay sub-LAP that carries congestion the hubs do not. <b>8,760 hours each, no gaps at any of
the three</b> — which is worth stating because a backtest run over a series with a silent
hole in it reports a capture rate no battery could have achieved.</p>

<p>The prices arrive through <a href="mkt.html">mkt</a>, which exists because several
libraries in this suite want the same data and the one that <em>consumes</em> prices should
not also be the one that <em>owns</em> them. These loaders were <code>arb.markets</code>
until they moved out; the module is gone rather than left behind to drift, and the 174 tests
that covered it ran green on both sides of the move.</p>

<h3>The node with the cheapest power is the node worth the most</h3>

<table><thead><tr><th>node</th><th>mean</th><th>p99</th><th>max</th>
<th>hours below zero</th><th>a 25 MW / 4 h battery, perfect foresight</th></tr></thead><tbody>
<tr><td>NP15 hub</td><td>$38.2</td><td>$72.1</td><td>$106.4</td><td>288</td>
<td>$755,333</td></tr>
<tr><td><b>SP15 hub</b></td><td><b>$32.2</b></td><td>$70.5</td><td>$112.6</td>
<td><b>976</b></td><td><b>$1,165,053</b></td></tr>
<tr><td>PG&amp;E Bay sub-LAP</td><td>$41.7</td><td>$75.2</td><td>$112.0</td><td>204</td>
<td>$709,494</td></tr>
</tbody></table>

<p>SP15 has the <em>lowest</em> average price of the three and earns <b>54% more</b> than
NP15 and <b>64% more</b> than the sub-LAP. Storage is not paid for the level of the price,
it is paid for the spread, and SP15 spent <b>976 hours below zero</b> — eleven per cent of
the year — against 288 at NP15. Those are hours a battery is paid to charge. An asset sited
on average price would have picked the wrong node.</p>

<h3>And the spread is narrower than it used to be</h3>

<p>Across all 8,760 hours of 2025, the day-ahead price at NP15 <b>never once exceeded
$106/MWh</b>. A single January day in 2024 cleared at $224. The scarcity hours that
arbitrage lives on have been flattened — by the storage fleet itself, among other things —
and a capture rate quoted from an older year is quoting a market that no longer exists.
That is the strongest argument on this page for keeping the denominator and the data
together rather than carrying a headline number forward.</p>
"""
)

PANEL_SECTION = (
    r"""
<p>The page you are reading is the output of one run with parameters I chose.
<a href='""" + PANEL + r"""'><b>The dispatch explorer</b></a> is the other arrangement: the
whole settled year ships with the page, and the battery is solved in your browser against
whichever node, month and machine you pick. Power, duration, round-trip efficiency, cycle
cost and forecast error are all sliders, and the capture rate re-reports on every change.</p>

<p><b>It solves the problem a second way on purpose.</b> The library uses a linear program.
The page uses dynamic programming over a discretized state of charge, which is exact on its
own grid and — this is the point — <em>wrong in a direction theory can predict</em>. A DP can
only reach a subset of the schedules an LP can, so it must under-report. On an August month
at NP15 the two agree to <b>1.26%</b>, one-sided. Two methods, one answer, and a check that
runs every time either changes.</p>

<h3>What that check caught</h3>

<p>The gap started at <b>2.87%</b> and I assumed the state grid was too coarse. Raising it
from 41 levels to 81 changed the answer by <em>nothing at all</em>, which is what said the
grid was never the problem.</p>

<p>It was the inverter limit. The library's state-of-charge balance is
<span class="eq">e<sub>t</sub> − e<sub>t−1</sub> − η<sub>c</sub>c<sub>t</sub> +
d<sub>t</sub>/η<sub>d</sub> = 0</span>, which makes the discharge variable <b>grid-side</b> —
<span class="eq">d<sub>t</sub></span> is what reaches the meter and
<span class="eq">d<sub>t</sub>/η<sub>d</sub></span> is what it costs the cells. I had capped
the <em>storage-side</em> draw instead, so the browser machine delivered 0.93 P where the
library delivered P: a battery quietly derated by its own efficiency. Fixing it closed the
gap to 1.26% and brought the duration result below into exact agreement with the LP, 76%
against 76%, by two methods that share no code.</p>

<p>The honest reading of the residual 1.26% is that it is the discretization, now that
nothing else is left in it, and that it is small enough to be beneath the questions anyone
brings to the page.</p>
"""
)

DURATION = (
    r"""
<p>A developer sizing a battery does not want the revenue of a four-hour system. They want
the revenue of the fourth hour, because that is the one they are deciding whether to buy.</p>

<p>So the month is re-solved at every duration from one hour to eight, at perfect foresight,
and the marginal series is the difference between neighbours. At NP15 in August, with a
25 MW machine at 86% round trip and a $5/MWh cycle cost:</p>

<table><thead><tr><th>hour of duration</th><th>worth, against the first</th></tr></thead>
<tbody>
<tr><td>first</td><td>100%</td></tr>
<tr><td>second</td><td><b>76%</b></td></tr>
<tr><td>fourth</td><td><b>41%</b></td></tr>
</tbody></table>

<p>The curve is concave and it is concave for a structural reason rather than an empirical
one: the first hour of storage captures the single widest spread in each day, and every hour
after it captures a narrower one, because the day only has so many hours and they have
already been sorted. A battery is a device for selling the top of the price distribution,
and the distribution runs out.</p>

<p>That shape is also why the answer moves with the node and the month. <a href='"""
    + PANEL
    + r"""'>Run April at SP15</a> and the fourth hour is worth less still; the duck curve is
deep but it is one trough a day, and a longer machine has nothing extra to do with it.</p>
"""
)

CYCLE = (
    r"""
<p>Degradation enters the objective as a cost per MWh discharged. The obvious expectation is
that raising it makes the battery do less of the same thing. It does not — it makes the
battery do something different.</p>

<table><thead><tr><th>cycle cost</th><th>discharged over the year</th>
<th>share in its best four hours of the day</th></tr></thead><tbody>
<tr><td>$0/MWh</td><td>42,415 MWh</td><td>58.4%</td></tr>
<tr><td>$5/MWh</td><td>32,901 MWh</td><td>66.9%</td></tr>
<tr><td>$20/MWh</td><td>18,731 MWh</td><td>68.1%</td></tr>
</tbody></table>

<p>Volume falls by more than half, which is expected. But the <em>shape</em> moves too: with
the hour-of-day profile normalized so volume is divided out, the distance between the
zero-cost and $20 profiles is <b>0.29 in L1</b>, and the concentration into the best four
hours rises from 58% to 68%. A cycle cost does not scale a schedule down. It makes the
battery abandon the marginal spreads first and keep only the ones that clear the toll,
which is a different schedule, not a smaller one.</p>

<p>The practical consequence is that a degradation assumption cannot be bolted on afterwards
by discounting a revenue number. It has to be inside the optimization, because it changes
which hours the asset is in the market at all — and therefore its ancillary availability,
its warranty exposure and its throughput, none of which scale with revenue.</p>
"""
)

FORECAST = (
    r"""
<p>Here is the question the whole suite exists to answer: what is a better forecast worth, in
dollars, to somebody dispatching an asset? Not in CRPS — in dollars.</p>

<p>The full 2025 year at NP15, the same 25 MW / 100 MWh machine throughout, a $5/MWh cycle
cost, and the only thing changing is the skill of the forecaster. The ensemble members are
the truth plus lognormal noise, so CRPS is measured on the same ensembles that drive the
dispatch and the x-axis is a forecast property rather than a tuning knob.</p>

<table><thead><tr><th>forecast error σ</th><th>CRPS</th><th>capture rate</th></tr></thead>
<tbody>
<tr><td>0% (oracle)</td><td>0.00</td><td>100%</td></tr>
<tr><td>5%</td><td>1.31</td><td>96.1%</td></tr>
<tr><td>10%</td><td>2.61</td><td>88.6%</td></tr>
<tr><td>20%</td><td>5.23</td><td>65.1%</td></tr>
<tr><td>30%</td><td>7.84</td><td>40.2%</td></tr>
<tr><td>50%</td><td>13.07</td><td><b>3.1%</b></td></tr>
</tbody></table>

<p>Two things worth taking from it. <b>The exchange rate is steep and it is not linear.</b>
Over the first ten points of error, each point of σ costs a little over a point of capture;
by thirty points, the same improvement is worth twice that. A forecasting team arguing for
budget should be quoting the local slope at the skill they actually have, not the average
across the range.</p>

<p><b>And at 50% error the asset earns essentially nothing — 3.1% of its own upper bound.</b>
That is not a battery doing badly. That is a battery that would have been better off
switched off, because a schedule built on a forecast that wrong buys high and sells low often
enough to cancel almost all of the value it captures the rest of the time. The denominator is
what makes that visible; a revenue number alone would have shown a positive figure and looked
like a result.</p>

<p class="muted">The oracle row reads 100.1% before rounding, because the bound is solved with
a terminal state-of-charge constraint and the rolling policy is not. It is a 0.1% artifact of
the comparison rather than free money, and it is left in rather than quietly clipped.</p>
"""
)
