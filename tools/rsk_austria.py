"""The risk chain write-up, grounded in the Austrian run.

Same discipline and the same window as the hazard page. The fragility,
loss, capital and allocation numbers quoted here come from one run of the
shipped rsk pipelines over the 574 line sections of the Austrian 220 and
380 kV network, driven by the hazard fields that feed the time cube
(``austria_risk.py``, ``build_rsk_austria_figures.py``).
"""

from __future__ import annotations

import json
from pathlib import Path

from build_pages import cube, fig

F = json.loads(
    (
        Path(__file__).resolve().parent.parent / "assets" / "austria-risk.json"
    ).read_text()
)


def m(x: float) -> str:
    """Dollars, in the unit the number deserves."""
    return f"${x / 1e6:,.0f}M" if x < 1e9 else f"${x / 1e9:,.2f}bn"


CHAIN = (
    r"""
<p>A hazard index is dimensionless. It ranks cells and assets and refuses, by construction,
to claim a millimetre of ice or a newton of load. That is the right behaviour for a physics
library and it is useless to anyone holding a budget, because the question is not which
structure is worst but <em>how much to spend and where</em>.</p>

<p>This page is the chain that closes that gap, run end to end on the same thirteen days and
the same network as <a href="hzrd.html">the hazard page</a>: 574 line sections of the
Austrian 220 and 380 kV system, """
    + f"{F['km_total']:,.0f}"
    + r""" km, with the four hazards a conductor is
most exposed to - <a href='"""
    + cube(0, geometry="network", t=1, view="flat")
    + r"""'>wind loading</a>,
<a href='"""
    + cube(3, geometry="network", t=12, view="flat")
    + r"""'>ice load</a>,
<a href='"""
    + cube(5, geometry="network", t=7, view="flat")
    + r"""'>wet snow</a> and
<a href='"""
    + cube(4, geometry="network", t=8, view="flat")
    + r"""'>galloping</a>.</p>

<p>Four steps, each a shipped pipeline rather than a notebook. <b>Fragility</b> maps the
index to a daily outage probability. <b>Loss</b> turns that into a Poisson event rate and
simulates twenty thousand years of compound-Poisson severity. <b>Capital</b> reads a
solvency number off the tail of that distribution. <b>Allocation</b> splits the capital back
to the assets by their Euler contributions, which is the only step whose output anybody can
act on.</p>

<p>The honest headline, before any of the detail: on this network and this calibration the
chain returns an average annual loss of <b>"""
    + m(F["aal_usd"])
    + r"""</b>, a 1-in-250-year loss of
<b>"""
    + m(F["rp250_usd"])
    + r"""</b>, and <b>"""
    + m(F["capital_total_usd"])
    + r"""</b> of allocated
capital - of which <b>"""
    + f"{F['top10pct_share']:.0%}"
    + r""" sits on a tenth of the sections</b>. That last
number is the product. Everything before it is machinery.</p>
"""
)


INTERACTIVE = (
    r"""
<p>Everything above is an offline run with its parameters baked in, which is the normal
arrangement and the weaker one: the reader gets the author's answer and has to take the
author's word for the inputs. <a href="../maps/austria-risk-light.html"><b>The risk
map</b></a> is the other arrangement. It carries the same hazard cube - same forcing, same
kernels, same quantized fields - and runs <em>the risk chain itself in the browser</em>
when you press the button.</p>

<p>What runs is the chain in this page's order. It calibrates the fragility median by
bisection against the fault rate on the slider, computes a union outage probability per
section per day, turns that into a Poisson rate, simulates years of compound-Poisson
severity, takes the mean loss beyond the confidence quantile as capital, and allocates it
back to the 574 sections by their contribution to those tail years. On a laptop that is
<b>about two tenths of a second</b>.</p>

<p><b>The corridors are the output, not the grid.</b> The sections carrying the worst of the
allocated capital are walked cell by cell along their own route - not reduced to the cell
containing their midpoint, which turns a 25 km circuit into a blob beside itself - padded by
one ring, and then <em>dissolved</em>: the union of several thousand hexagons becomes a few
polygons with edges. Two bands are drawn, the tight one carrying the share you choose and a
wider one carrying 90%. Move the fault rate, the dispersion or the confidence level and the
corridor changes shape, because its boundary is a level set of a risk model and not a
property of the hexagons underneath it.</p>

<h3>Cumulative history against the contemporaneous value</h3>

<p>Every hazard has two forms, and which one drives the risk is a modelling choice that is
usually made silently. Its <b>spot</b> form is what the conductor is carrying today - the
field as the cube ships it. Its <b>cumulative</b> form is what the window has put on it by
today. For an accumulator the shipped field already <em>is</em> the running total, and
integrating it again would be double counting; for everything else the cumulative form is
the running integral of the daily values, rescaled onto the same range. Which models
accumulate is measured at build time rather than assumed - of the fifteen, exactly one, ice
load, is strictly monotone.</p>

<p>The map builds both composites, calibrates each against the same observed fault rate so
they are comparable, and draws both sets of corridors - spot in red, cumulative in blue.
The result is the most useful thing on the page.</p>

<p><b>The two agree on the money and disagree on the assets.</b> Spot returns an average
annual loss of $66.0M and $159.1M of capital; cumulative returns $66.3M and $160.9M. They
have to agree there, because both are pinned to the same sixteen faults a year. But their
tight corridors - the sections carrying half the capital - <b>agree on only 5 of 16</b>.</p>

<p>The per-hazard split shows why. Under the spot driver, <b>galloping carries 71%</b> of
the eastern corridor's hazard and ice load 5%: the risk is an event, and the event was
2 December. Under the cumulative driver on its own corridor, <b>ice load carries 49%</b> and
galloping 30%: the risk is a fortnight of accumulation, and what matters is the load that
built up rather than the day it peaked. Same network, same thirteen days, same calibration -
and a different work plan.</p>

<p>Which is right depends on the failure mode, which is exactly the judgement a hazard index
cannot make for you. A flashover from a galloping conductor is a spot question. A collapsed
tower under accumulated ice is a cumulative one. The map lets you ask both and see how far
apart the answers are, rather than shipping one of them and calling it the risk.</p>

<h3>A simulated year has to be a draw of weather, not a draw of noise</h3>

<p>The first version fixed each section's annual fault rate from the thirteen observed days
and then drew Poisson events against it, giving every peril its own random stream. The
arithmetic was right and the result was worthless for anything about dependence: year seven
for ice and year seven for wind shared nothing but an index. The copulas came out uniform
and the measured tail dependence was <b>0.10 at a decile</b> — which is exactly what
independence gives. <b>The simulation had manufactured the independence it was being asked
to measure.</b></p>

<p>Two things vary between years, and only one of them is measurable from a fortnight.</p>

<p><b>Which days co-occur</b> is read straight off the window: a year is built from
three-day blocks resampled from the thirteen, shared by every peril, so a day that is bad
for wet snow and bad for galloping lands in the same years for both. Blocks rather than
single days because storms last days. On its own this is almost no variation at all —
drawing 365 days from thirteen gives an annual rate with a coefficient of variation of
<b>0.048</b>, because the draw averages the fortnight's spread away. That number is the
sampling error of one window, not inter-annual weather, and assuming otherwise would be
assuming every future winter is a reshuffle of this one.</p>

<p><b>How much winters differ</b> is not measurable here at all. Some bring three icing
events and some bring none, and thirteen days cannot see that. So it is a mixing
distribution: the frequency is multiplied by a mean-one gamma factor shared by every asset
and every peril, which makes the count negative binomial with
<span class="eq">Var[N] = λ + c²λ²</span>. Mean one matters — it moves the spread and the
dependence and never the expected loss, which is what makes the dispersion safe to turn up.
It is a slider on the map rather than a constant in the code, set at 0.45, and it is the
first number to replace with an owner's own outage history.</p>

<p>That now lives in <b>rsk's own loss pipeline</b> rather than in a page that calls it. The
shock is drawn once per run, before the hazard loop, from its own random stream — once,
because a bad year has to be bad for every peril simultaneously, and drawing it per hazard
would make the perils independent again. It defaults to off, because turning it on changes
every tail number a caller has already published, and a library should not make that choice
for them. The default being off does not make it optional: a study that leaves it at zero is
assuming no two assets ever have a bad year together.</p>

<p><b>What it does to this book.</b> The mean is untouched, as it must be. The tail is not:
the 1-in-250 year goes from $187M to <b>"""
    + m(F["rp250_usd"])
    + r"""</b> and the allocated capital from $365M to <b>"""
    + m(F["capital_total_usd"])
    + r"""</b>. Concentration falls a little — the top tenth of sections carried 81% before
and <b>"""
    + f"{F['top10pct_share']:.0%}"
    + r"""</b> now — because a shock that lifts every section at once is, by
construction, less concentrated than one section's own bad luck.</p>

<p><b>The dependence that appears has the structure the physics demands.</b> Kendall's τ runs
from <b>0.09 to 0.20</b> across the six pairs, and the ordering is the day pattern showing
through the common shock: wet snow against galloping is strongest at <b>0.20</b>, the whole
snow family sits above the wind pairs, and wind against ice is weakest at <b>0.09</b> — the
westerly was 25 November and the mild wet spell was 1 December, so those two compete for
days inside a year even while a bad winter lifts them both.</p>

<p>And the two engines now agree where they could not before. The browser's 1-in-250 reads
<b>$226M</b> against the library's """
    + m(F["rp250_usd"])
    + r""" — within two per cent, where the
gap used to be sixteen. Both are running the same model now; only the sample size and the
mixer's implementation differ.</p>

<p><b>Where they still differ is the sample.</b> The browser reproduces the offline
calibration to two decimal places — median <b>3.70</b> against """
    + f"{F['median']:.2f}"
    + r""" — and the mean
annual loss to three per cent. The tail is where a browser's two thousand simulated years
show: the 99.5th percentile is estimated from the handful that landed beyond it, which is
why the simulated-years slider is on the panel rather than hidden. Drag it up and watch the
tail estimate steady while the mean does not move.</p>
"""
)


CALIBRATION = (
    r"""
<p>Every number on this page rests on one curve, and the first run of it was wrong by a
factor of about two hundred. That is worth walking through, because the failure is silent:
the chain completes, the tables balance, the Euler contributions sum exactly, and the answer
is nonsense.</p>

<p><b>The model.</b> A lognormal fragility, <i>P</i> = Φ(ln(<i>index</i> / <i>median</i>) /
<i>β</i>). The median is the index at which an asset has a 50% chance of an outage; β is the
dispersion. The library ships <b>median 0.6, β 0.4</b>, which are reasonable defaults for an
index scaled to a physical intensity.</p>

<p><b>What went wrong.</b> A hazard index out of hzrd is not a physical intensity. It is
normalized to its own 99.5th percentile, so its working range across a country is roughly
0.2 to 0.5. Against a median of 0.6 that implies a <em>daily</em> outage probability of 15%
or more for a typical section - which annualizes to 55 events a year, hits the library's
52-per-year frequency cap, and pins every one of the 574 sections to the same number. The
run returned <b>"""
    + m(64e9)
    + r""" of capital</b> with essentially no spread between assets: the
top three sections differed by under half a per cent. A ranking in which everything ties is
not a ranking.</p>

<p><b>The fix is a calibration, not a fudge.</b> The median is not taken from the config; it
is solved for, by bisection, against the one quantity in the whole chain that can be checked
against the outside world - how often these lines actually fail. Published fault rates for
European 220–400 kV overhead line run at roughly <b>0.3 to 1.0 faults per 100 km per
year</b>; the midpoint, 0.5, over """
    + f"{F['km_total']:,.0f}"
    + r""" km gives a target of
<b>"""
    + f"{F['target_faults_per_year']:.0f}"
    + r""" faults a year</b> for the whole network. Bisecting for the median that reproduces
that gives <b>"""
    + f"{F['median']:.2f}"
    + r"""</b>.</p>
"""
    + fig(
        "rsk/austria-fragility-calibration",
        "Left: the shipped curve against the calibrated one. Right: the fault rate each "
        "median implies for the whole network, against the rate actually observed. The "
        "library default misses it by more than two orders of magnitude.",
    )
    + r"""
<p><b>The second error, which the first one hid.</b> Calibrating each hazard separately to
the network's whole fault rate gives the portfolio four times the faults anyone has observed,
because a section can fail from wind <em>or</em> ice <em>or</em> snow <em>or</em> galloping
and each curve had been told it was responsible for all of them. It survives every internal
check, because each hazard looks correct on its own. The calibration is therefore done once,
jointly, on the probability that a section fails from <em>any</em> of the four - and the
difference is a factor of four in every dollar on this page.</p>

<h3>What the calibrated median actually says</h3>

<p>The solved median is <b>"""
    + f"{F['median']:.2f}"
    + r"""</b>, which is well outside the index's own 0-to-1 range. That is not a bug and it
is worth being plain about what it means: the fragility curve is operating entirely in its
lower tail, and it is doing the work of converting a <em>relative</em> ranking into an
<em>absolute</em> rate. The hazard index says which section is worse than which. The
calibration says what "worse" is worth in events per year. Those are genuinely different
jobs, and pretending the index already carries an absolute scale is what produced the
hundred-billion-dollar answer.</p>

<p>The practical consequence: <b>the ranking is robust and the euros are not</b>. Changing
the assumed fault rate from 0.3 to 1.0 per 100 km moves every number on this page by a
factor of three and reorders nothing. Anyone using this to prioritize work is on solid
ground; anyone using it to set a budget needs their own fault statistics.</p>
"""
)


LOSS = (
    r"""
<p><b>Frequency and severity are kept apart</b>, because they answer to different physics and
they fail in different ways. Frequency comes from the fragility curve: a mean daily outage
probability per section, times 365, capped. Severity is simulated per event.</p>

<p><b>The severity model.</b> Each event draws a restoration duration from a lognormal with a
<b>median of 24 hours</b> and β 0.6, capped at 720; lost revenue is capacity × duration ×
price; a repair cost of <b>$5,000 fixed</b> per event is added. On top of that sits a gamma
multiplier with a <b>coefficient of variation of 0.7</b> - secondary uncertainty, the
loss-given-event dispersion that real catastrophe models carry and that a bare
frequency-severity product does not.</p>

<p><b>Capacity and price are mine, not the library's.</b> Each section gets a thermal rating
from its voltage class - 1,700 MVA per circuit at 380 kV, 550 at 220, times circuit count,
at 0.9 power factor - rather than the library's 30 MW placeholder. Energy is valued at a
flat <b>$"""
    + f"{F['price_usd_mwh']:.0f}"
    + r"""/MWh</b>. Austrian day-ahead prices in this fortnight were not flat, and a real
study would couple to them; one number here means the absolute euros are indicative while
the ranking between sections is not sensitive to it.</p>

<p><b>The result.</b> Twenty thousand simulated years. Average annual loss <b>"""
    + m(F["aal_usd"])
    + r"""</b>, which against """
    + f"{F['target_faults_per_year']:.0f}"
    + r""" faults a year is about """
    + m(F["aal_usd"] / F["target_faults_per_year"])
    + r""" an event - the right order for a
multi-hundred-MW circuit out for a day at this price. The tail is where the money is: the
99th percentile year is <b>"""
    + m(F["var99_usd"])
    + r"""</b> and the 1-in-250 year is <b>"""
    + m(F["rp250_usd"])
    + r"""</b>, roughly three times the mean.</p>
"""
    + fig(
        "rsk/austria-exceedance",
        "The simulated loss distribution the capital number is read off. A 1-in-250 year "
        "costs about three times the average year, which is the shape that makes holding "
        "capital necessary in the first place.",
    )
)


CAPITAL = (
    r"""
<p>A distribution is not a decision. Capital turns it into one number, and the choice of
<em>which</em> number is a policy question wearing a statistical costume.</p>

<p><b>Value-at-risk versus tail value-at-risk.</b> VaR at 99% is the loss exceeded in one
year in a hundred. TVaR is the <em>mean of the losses beyond</em> that point, so it answers
"when it goes wrong, how wrong" rather than "where is the line". TVaR is coherent -
subadditive, so splitting a portfolio can never create capital out of nothing - and VaR is
not. This matters immediately below, because an allocation built on a non-coherent measure
can hand an asset a negative contribution.</p>

<p><b>On this network.</b> Economic capital at 99% TVaR, against an average annual loss of
"""
    + m(F["aal_usd"])
    + r""", carries the portfolio to a solvency position at the Solvency-II 1-in-200 level,
with a 1-in-250 stress loss of <b>"""
    + m(F["rp250_usd"])
    + r"""</b> and a cost of capital of 8% a year on whatever is held. The gap between the
mean year and the stress year - a factor of about """
    + f"{F['rp250_usd'] / F['aal_usd']:.1f}"
    + r""" - is the entire reason a transmission owner carries reserves rather than paying
losses out of revenue.</p>
"""
)


ALLOCATION = (
    r"""
<p>This is the step that produces something a planner can act on, and it is the only step
whose output is an asset list.</p>

<p><b>Euler contributions.</b> Capital is allocated to each section by its marginal
contribution to the portfolio tail: the expected loss of that section <em>conditional on the
portfolio being in its bad tail</em>. The property that makes this the right method rather
than a plausible one is that Euler contributions <b>sum exactly</b> to the portfolio capital
- no residual, no rescaling - which holds because TVaR is positively homogeneous and
Euler's theorem then applies to it. A section that is individually risky but only ever
suffers on days the rest of the network is fine gets a small allocation, correctly.</p>

<p><b>The answer.</b> <b>"""
    + m(F["capital_total_usd"])
    + r"""</b> across 574 sections, and it is severely concentrated: the top tenth carry
<b>"""
    + f"{F['top10pct_share']:.0%}"
    + r"""</b> and the top quarter carry <b>"""
    + f"{F['top25pct_share']:.0%}"
    + r"""</b>.</p>
"""
    + fig(
        "rsk/austria-allocation",
        "Left: concentration. A tenth of the sections carry four fifths of the capital. "
        "Right: allocated capital against section length - related, but length alone does "
        "not determine it, which is the point of running the chain.",
    )
    + r"""
<p><b>What is at the top, and why.</b> The largest single allocation is <b>"""
    + F["top_sections"][0]["id"]
    + r"""</b>, """
    + f"{F['top_sections'][0]['km']:.0f}"
    + r""" km of 380 kV, at <b>"""
    + m(F["top_sections"][0]["capital_usd"])
    + r"""</b>. Behind it sit the eastern 380 kV corridors - Bisamberg–Sarasdorf,
Wien-Südost–Südburgenland - and the Bürs–Westtirol crossing in the west.</p>

<p>The eastern concentration is not an accident of the simulation, and it is the hazard
page's finding arriving in the money. Those corridors sit in the <b>Danube basin and the
Burgenland lowlands at 150–400 m</b>, which is exactly where
<a href='"""
    + cube(4, geometry="network", t=8, view="flat")
    + r"""'>galloping</a> and
<a href='"""
    + cube(5, geometry="network", t=7, view="flat")
    + r"""'>wet snow</a> concentrate - and galloping alone carries <b>"""
    + m(F["by_hazard_capital"]["galloping"])
    + r"""</b> of the total, more than wind and ice combined. They are also the longest,
highest-capacity circuits on the system, so when the physics and the exposure point at the
same asset the allocation compounds.</p>

<p><b>The qualitative reading.</b> An engineer looking at the Austrian system in winter
would expect the Tauern and Westtirol alpine crossings to dominate a risk register: they are
the hardest to reach, the most spectacular, and the ones that appear in photographs. One of
them does appear, fifth. The four above it are valley circuits an hour from Vienna. If this
chain is right, a maintenance budget spent on the obvious alpine spans is spent in the wrong
place - and the reason is upstream in the physics, not here: wet snow and galloping need a
temperature the high Alps do not have.</p>

<p><b>What would change the answer.</b> Capacity enters severity linearly, so doubling an
assumed rating doubles that section's loss and moves it up the list. The eastern corridors
are 380 kV double-circuit and carry the largest ratings on the network, so part of their
position is the capacity assumption rather than the hazard. Separating those two is the
obvious next piece of work, and a real study would do it with metered flows rather than
nameplate.</p>
"""
)


UNCERTAINTY = (
    r"""
<p>Twenty thousand simulated years is itself an estimate, and the part of it that matters
most is the part that converges slowest.</p>
"""
    + fig(
        "rsk/austria-convergence",
        "Relative standard error of three statistics against the number of simulated years. "
        "The median settles early; the 99.5th percentile is still moving when the median has "
        "been stable for an order of magnitude.",
    )
    + r"""
<p>The median annual loss is pinned down with a few hundred years of simulation. The 99.5th
percentile - the number the solvency capital is actually read off - needs orders of
magnitude more to reach the same relative precision, because it is estimated from the
handful of simulated years that landed in the tail. Reporting a capital figure to three
significant figures off a short run is a precision claim the simulation cannot support, and
the convergence curve is how you find out before someone else does.</p>

<p>The library carries the machinery for saying so: Monte Carlo standard error, bootstrap
confidence intervals on any statistic of the sample, and Sobol indices for which input the
answer is actually sensitive to. The useful discipline is to report the capital number with
its own error bar and let the reader see that the <em>ranking</em> of assets is stable long
before the <em>magnitude</em> is.</p>
"""
)


LIMITS = (
    r"""
<p>Four places this chain is weakest, in the order I would attack them.</p>

<p><b>The fault rate is one number and it carries everything.</b> Every euro on this page is
proportional to the assumed 0.5 faults per 100 km per year. The published range is 0.3 to
1.0, so the honest statement of the capital figure is not """
    + m(F["capital_total_usd"])
    + r""" but something closer to """
    + m(F["capital_total_usd"] * 0.6)
    + r""" to """
    + m(F["capital_total_usd"] * 2.0)
    + r""", with the ranking unchanged throughout. A real deployment replaces this with the
owner's own outage history, which they have and I do not.</p>

<p><b>The hazards are treated as independent.</b> The joint calibration fixes the
double-count, but the loss simulation still draws each section's events without a
correlation structure between sections. Real weather does not work that way: the whole point
of the <a href='"""
    + cube(5, t=7)
    + r"""'>1 December map</a> is that one system hit a whole band of the country at once.
Independence understates the tail - the 1-in-250 number is too small, and by an amount this
run cannot quantify. rsk carries a dependence module for exactly this; wiring it to the
spatial field is the single largest correctness gap on the page.</p>

<p><b>Consequence stops at lost energy.</b> Severity is revenue plus a flat repair cost. It
contains no load-not-served model, no cascading, no contingency analysis - an N-1 secure
system loses a circuit without losing customers, and this chain cannot tell the difference
between a redundant circuit and a radial one. That is a power-flow question, and the
network model to answer it is sitting right there in the section geometry.</p>

<p><b>Only four hazards.</b> Fifteen were modelled; four enter the risk chain, because the
others have no defensible fragility curve for a conductor. Frost heave acts on foundations
over years, corrosion over decades, and mapping either to a daily outage probability would
be inventing the part that matters.</p>

<h3>Where this goes next</h3>

<p>The chain ends with an asset list and a number against each. What it does not have is any
observation of the assets themselves - whether the structure carrying """
    + m(F["top_sections"][0]["capital_usd"])
    + r""" of allocated capital is in the condition the model assumes. Allocation says where
the exposure is; it says nothing about which of those assets is already degrading.</p>

<p>That is <b><a href="pack.html">pack</a></b>, which takes asset condition and monitoring
data and asks the complementary question: not "where is the risk" but "what is this
particular asset's remaining life, and how confident can anyone be about that". Risk points
at the asset. Condition monitoring tells you whether the model was right about it.</p>
"""
)
