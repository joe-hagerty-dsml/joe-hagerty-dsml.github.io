"""The hazard model reference, grounded in the Austrian window.

Every number quoted here comes from one run - thirteen days, 24 November to
6 December 2023, fifteen models on 16,418 hex cells and again on 11,386
structures and 574 line sections of the 220 and 380 kV network. The same run
produces the figures (``build_austria_figures.py``) and the time cube
(``build_austria.py``), so a figure, a sentence and the map cannot disagree
with each other without the physics having changed underneath all three.

It lives beside ``content.py`` rather than inside it because it is forty
thousand characters of one page's copy, and a module that has to be scrolled
past to reach six other libraries is a module in the wrong place.
"""

from __future__ import annotations

from build_pages import cube, fig

# Day indices into the window, so a link says what it means.
NOV25, NOV28, DEC01, DEC02, DEC04, DEC05, DEC06 = 1, 4, 7, 8, 10, 11, 12

WINDOW = (
    r"""
<p>Everything below is one run. Thirteen days over Austria, 24 November to 6 December 2023,
fifteen models on a 2.8 km hex grid and again on <b>11,386 structures and 574 line
sections</b> of the 220 and 380 kV network. Every figure on this page is computed from that
run, and every claim links into <a href="../maps/austria-hazard-cube-light.html"><b>the same
time cube</b></a> at the step being described, so a reader can check a sentence against the
data it came from rather than take it.</p>

<p>The window was chosen because it is ordinary. It is not a named storm and nothing on the
Austrian system failed during it. That is the point. A model that only says something during
a disaster is a disaster detector, and the useful question is what these say on a fortnight
where the answer is not obvious.</p>
"""
    + fig(
        "hzrd/austria-window",
        "Fifteen models down, thirteen days across, shaded by national mean on the cube's "
        "own scale. Two events: a wind day on 25 November, and a mild wet spell from "
        "1 December that the icing, snow and water models answer at once.",
    )
    + r"""
<p>Two things happened. On <b>25 November</b> a westerly pushed gusts across the whole
country: wind loading and wind fatigue both top out that day and almost nothing else moves.
Then from <b>1 December</b> a mild, wet spell, in which wet snow accretion, icing
opportunity, rain-on-snow and conductor heating all peak within a day of each other - while
the accumulating models, ice load and snow shedding and soil saturation, keep climbing to
the end of the window because they integrate rather than reset.</p>

<p>One day shows this better than the description does. Open the cube on
<a href='"""
    + cube(0, t=NOV25)
    + r"""'><b>wind loading, 25 November</b></a> and then on
<a href='"""
    + cube(5, t=DEC01)
    + r"""'><b>wet snow, 1 December</b></a>: the same country,
six days apart, with the hazard in entirely different places.</p>

<h3>The finding: the icing family lives in the foothills, not the Alps</h3>

<p>The intuition most people bring to an alpine grid is that the mountains get the ice. They
do not - not in this window, and not for reasons peculiar to it. Correlating each model's
window mean against ground elevation across all 16,418 cells splits the fifteen into two
families with almost no overlap.</p>
"""
    + fig(
        "hzrd/austria-elevation-signature",
        "Correlation of each model's window mean with ground elevation. The split is clean: "
        "wind and ground ice climb with the terrain, and the whole icing and wetness family "
        "runs the other way.",
    )
    + r"""
<p><b>Frost heave (r = +0.74)</b> and <b>wind loading (r = +0.70)</b> climb with the
terrain, as do conductor heating (+0.53) and soil saturation surplus (+0.47). The icing and
wetness family runs the other way: <b>wet snow accretion (−0.79)</b>, <b>time of wetness
(−0.74)</b>, <b>galloping onset (−0.68)</b>, water deficit and snow shedding (−0.59), line
slap (−0.57), ice load (−0.49).</p>

<p>The mechanism is a temperature band, and it shows directly when the same models are
averaged into elevation bins instead of correlated.</p>
"""
    + fig(
        "hzrd/austria-elevation-bands",
        "Mean hazard by elevation band. The icing family peaks at 400 to 800 m and is "
        "effectively gone above 1600 m; wind loading and frost heave rise all the way up. "
        "Same cells, same thirteen days.",
    )
    + r"""
<p>Wet snow sticks in a narrow window just above freezing. Glaze needs liquid water arriving
on a surface near zero rather than far below it. Galloping needs an ice deposit with an
aerodynamically awkward shape, which needs those same marginal temperatures. All three peak
in the <b>400–800 m band</b> - the Alpine foreland, the Mur and Mürz valleys, the Danube
corridor - and all three are near nothing above 1600 m, where it is simply too cold for any
of it. Ice load falls from 0.449 in that band to <b>0.064 above 1600 m</b>; wet snow from
0.209 to 0.015; line slap from 0.069 to effectively zero.</p>

<p>That inverts the maintenance intuition. The high alpine crossings are a wind and
foundation problem. The icing problem is in the valleys, where the lines are easier to reach,
closer to load, and - because the terrain is gentler - carry longer spans between
structures.</p>

<p>It also says something about aggregation. The two families are separated by a few hundred
metres of elevation, which at 2.8 km hexagons is one or two cells. Coarsen to r5 and the
foothill band averages into the mountain, which is the lie the
<a href='"""
    + cube(5, level=0, t=DEC01)
    + r"""'>resolution control</a> exists to let a
reader watch happen.</p>
"""
)


LOADING = (
    r"""
<p>Nine of the fifteen put something on the conductor or push against it. They share a
structure: a <em>driver</em> from the forcing, a <em>gate</em> that decides whether the
mechanism can run at all, and an <em>accumulator</em> where damage is a history rather than
a state. Where a model has no gate it says so, and where it has no memory it resets each
day.</p>

<h3>Wind loading — the only one that is just a force</h3>

<p><b>Physics.</b> Dynamic pressure, <i>q</i> = ½ρV², on the gust rather than the mean. A
structure feels a load, not a speed, and because the relation is quadratic the distinction
is not cosmetic: a 20% faster gust is a 44% larger load. The model takes the larger of two
gust estimates - the terrain-adjusted mean scaled by a gust factor, and ERA5's own gust
field scaled by the same terrain exposure.</p>

<p><b>Parameter estimation.</b> One free constant, the gust factor of <b>1.45</b>, which is
the ratio of gust to mean a terrain-adjusted boundary layer supports; ERA5's raw ratio runs
2.88, which is a flat-terrain open-water number and the reason the two estimates have to be
exposed on the same footing before they are compared. Air density is standard. Nothing here
is fitted to outcomes, because a dynamic pressure is not an empirical index.</p>

<p><b>Austria.</b> Peaks on <b>25 November</b> and is the most terrain-faithful model on the
page: <b>r = +0.70</b> with elevation, rising from 0.163 below 400 m to <b>0.332 above
1600 m</b>. <b>99.4% of structures</b> crossed a quarter of scale at least once. See it
<a href='"""
    + cube(0, t=NOV25)
    + r"""'>on the grid</a>, or
<a href='"""
    + cube(0, geometry="network", t=NOV25, view="flat")
    + r"""'>on the structures
themselves</a>.</p>

<p><b>What it would mean.</b> Nothing on 25 November was near a design gust - Austrian
380 kV towers are built for far more. The value of the field is comparative: it says which
of 11,386 structures saw the top decile of load this week, and if you are choosing where to
send a climbing inspection after a wind event, that ranking is the entire question. The
alpine crossings dominate it, and they are also the ones where access is a helicopter.</p>

<h3>Wind fatigue cycles — damage as a count, not a peak</h3>

<p><b>Physics.</b> Aeolian vibration: a steady low wind sheds vortices off a conductor at
the Strouhal frequency, <i>f</i> = <i>St</i>·V/<i>d</i>, and the conductor answers in
high-frequency, low-amplitude bending at its clamps. Damage is Miner's rule - cycles
accumulated, not stress exceeded - so the hazard is a <em>count</em> and a quiet week can do
more than a violent one.</p>

<p><b>Parameter estimation.</b> Strouhal number and conductor diameter come from the
conductor config, not from this window; the wind window (roughly 1–7 m/s with a soft edge)
is the band in which vortex shedding locks onto a structural mode, and the edge is a sigma
rather than a cliff because the lock-in does not switch on at a speed.</p>

<p><b>Austria.</b> The mirror image of wind loading. It peaks on the same day, 25 November,
but correlates <b>negatively</b> with elevation (r = −0.43), falling from 0.669 below 400 m
to 0.493 above 1600 m, and it touches <b>every one of the 11,386 structures</b>.
<a href='"""
    + cube(1, t=NOV25)
    + r"""'>Compare it with wind loading on the same day</a> -
two wind models, one storm, opposite maps.</p>

<p><b>What it would mean.</b> Fatigue is the hazard that never shows up in an outage report
on the day it is caused. It presents years later as a strand break at a suspension clamp, and
the lowland spans accumulating it fastest are precisely the ones a storm-driven inspection
programme never visits.</p>

<h3>Two wind models, two answers, and the reason</h3>

<p>Wind loading climbs with the terrain and wind fatigue falls with it, from the same storm.
That is not a contradiction in the physics but a disagreement about which wind to use, and it
is worth stating plainly because it limits what the page can claim.</p>

<p>In this forcing, <b>ERA5's mean wind falls with elevation (r = −0.48)</b> while its gust
field rises (<b>+0.54</b>). The reanalysis resolves alpine terrain as drag on a 25 km mean
flow, and the terrain exposure kernel - which does climb with height, r = +0.60 - recovers
part of that but not all. So a model that consumes the gust gets an alpine signal and a model
that consumes the mean wind gets a lowland one. Both are faithful to their input. Only one of
them is likely faithful to a real ridge.</p>

<p>This is a downscaling limitation, not a model error, and it is the single thing on this
page most worth checking against observations before anyone acts on the fatigue ranking.</p>

<h3>Icing opportunity — the gate, and how often it opened</h3>

<p><b>Physics.</b> Liquid water arriving while the surface can freeze it. Two things have to
be simultaneously true, so the index is a product: a freezing opportunity from the daily
temperature triple, and liquid precipitation, taken as total precipitation minus the snowfall
water equivalent rather than assumed.</p>

<p><b>Parameter estimation.</b> Almost none - that is the design. It is a gate, so it is
built from the forcing's own quantities and leaves magnitude to the accumulator downstream.</p>

<p><b>Austria.</b> The rarest model in the window by a wide margin: <b>only 19.2% of
structures</b> ever crossed a quarter of scale, against 88–100% for most of the page, and the
national mean never exceeds 0.024 in any elevation band. It opened briefly on
<a href='"""
    + cube(2, t=DEC01)
    + r"""'><b>1 December</b></a> and barely otherwise.</p>

<p><b>What it would mean.</b> This is the honest answer for the fortnight: there was no
icing event. A platform that reported a reassuring low number here would be right, and the
reason to trust it is that the same platform reports 0.86 for conductor heating on the same
days. The models are not all agreeing because they all read the same thermometer.</p>

<h3>Ice load — the accumulator, and why it peaks on the last day</h3>

<p><b>Physics.</b> Opportunity integrated over the window with a wind factor, because
accretion rate scales with the flux of supercooled droplets past the conductor. It is the
only monotone field on the page: ice does not un-accrete, so the map on the last day is the
map of everything the window deposited.</p>

<p><b>Parameter estimation.</b> A Gaussian opportunity centered just below freezing, a wind
factor clipped to 0.2–2.0 around an 8 m/s reference, and a rate constant. These are shape
parameters rather than fitted coefficients, and the index is <em>relative</em>: it ranks
cells, and does not claim a millimetre of radial ice.</p>

<p><b>Austria.</b> Peaks on <b>6 December</b>, the last step, because it accumulates. The
elevation signature is the band structure in its clearest form: 0.269 below 400 m, <b>0.449
at 400–800 m</b>, 0.378 at 800–1200, then 0.236 and <b>0.064 above 1600 m</b>.
<a href='"""
    + cube(3, t=DEC06)
    + r"""'>Watch it build</a> with the stack control -
it is the one model where "build up" is the natural way to read the map.</p>

<p><b>What it would mean.</b> A foothill circuit accumulating steadily while the alpine
crossing 40 km away accumulates nothing is the operational picture this inverts. Ice load is
also the input to galloping below, so where this is zero, galloping cannot physically
occur - which is how the two models stay consistent instead of being two opinions.</p>

<h3>Galloping onset — the most non-monotone thing here</h3>

<p><b>Physics.</b> Den Hartog instability. An iced conductor is an aerofoil with an awkward
section; when the slope of the lift curve plus the drag coefficient goes negative, the
damping is negative and a low-frequency, high-amplitude oscillation builds - metres of
amplitude, phase-to-phase flashover, and occasionally hardware torn off. The model computes
an ice eccentricity, forms the Den Hartog margin against it, and gates the result by a wind
band and by the presence of ice at all.</p>

<p><b>Parameter estimation.</b> The lift-slope gain, drag coefficient, load reference and
thickness-symmetry scale are the galloping config's own defaults; the glaze temperature and
its sigma set where the deposit is awkwardly shaped rather than cylindrical. The wind window
has a soft edge for the same reason the fatigue window does.</p>

<p><b>Austria.</b> Peaks <b>2 December</b>, strongly lowland (r = −0.68), reaching
<b>89.6% of structures</b> at some point - but with its mass in the 400–800 m band (0.486)
and essentially absent above 1600 m (0.042).
<a href='"""
    + cube(4, geometry="network", t=DEC02, view="flat")
    + r"""'>On the spans</a>
is the right view: galloping is a conductor phenomenon and the structures only inherit it.</p>
"""
    + fig(
        "hzrd/austria-galloping",
        "Mean galloping onset against temperature and against wind, binned over every "
        "cell-day in the window. Both are windows rather than slopes: too cold and the "
        "deposit is the wrong shape, too windy and the oscillation does not organize.",
    )
    + r"""
<p><b>What it would mean.</b> Galloping is the mechanism on this page most likely to cause a
same-day outage, and the least likely to leave evidence: the conductor returns to position
and the line reports a transient fault. A ranking that puts the Danube corridor above the
Tauern crossings would look wrong to an engineer who has only seen the alpine spans in
winter, and the physics says the ranking is right.</p>

<h3>Wet snow accretion — a two-degree window</h3>

<p><b>Physics.</b> Snow sticks when it is partly melted. Below about −1 °C it is dry and
bounces; above about +2 °C it is water and runs off. In between, the liquid fraction acts as
an adhesive and a sleeve builds on the conductor, which is the classic mechanism for European
overhead-line collapse. The model multiplies a temperature band by a sticking efficiency that
also takes humidity and wind, then scales by snowfall water equivalent.</p>

<p><b>Parameter estimation.</b> The band and the efficiency come from the snow kernels'
published form; the snowfall conversion uses a <b>7:1</b> depth-to-water-equivalent ratio,
which is a stated assumption and the largest single lever on the magnitude here.</p>

<p><b>Austria.</b> The <b>most lowland model on the page, r = −0.79</b>. Peaks 1 December.
<b>96% of structures</b> touched it, but the band means collapse from 0.209 at 400–800 m to
<b>0.015 above 1600 m</b>.</p>
"""
    + fig(
        "hzrd/austria-wet-snow",
        "Mean accretion against air temperature, with the share of the country's cell-days "
        "overlaid. The hazard sits in a narrow band just above freezing, and most of "
        "Austria was not in it during this window.",
    )
    + r"""
<p><b>What it would mean.</b> This is the hazard that takes lines down in central Europe, and
the figure shows why it is so hard to plan for: the dangerous band is narrow, and whether a
given fortnight puts a given valley inside it is a question of a degree or two. The same
storm 300 m higher is harmless.
<a href='"""
    + cube(5, t=DEC01)
    + r"""'>1 December</a> is the day to look at.</p>

<h3>Snow shedding — needing a load and a trigger</h3>

<p><b>Physics.</b> An accreted sleeve releasing, which unloads a span asymmetrically and
makes it jump. Two conditions: there has to be something to shed, and something to release
it - warming through zero, or wind. A presence gate handles the first and a trigger the
second, so the model cannot fire on a bare conductor.</p>

<p><b>Parameter estimation.</b> A presence threshold of <b>0.5 kg/m²</b>, and a trigger
built from warming and wind with explicit scales. The accumulated load comes from the wet
snow model above rather than from a second snow estimate, which is what keeps shedding and
accretion from disagreeing.</p>

<p><b>Austria.</b> Peaks <b>6 December</b>, as the mild air arrives over the load the first
days built. Reaches 68.8% of structures - the gate does real work here - and is sharply
lowland (−0.59), 0.106 at 400–800 m against <b>0.001 above 1600 m</b>.
<a href='"""
    + cube(6, t=DEC06)
    + r"""'>The last step</a> is where it lives.</p>

<p><b>What it would mean.</b> Shedding is the clearest example of a hazard that is a
<em>sequence</em>, not a day: the risk on 6 December was manufactured on 1 December. A system
that only scores today's weather cannot see it, which is the argument for a cube rather than
a map.</p>

<h3>Line slap — the model that knows about bundles</h3>

<p><b>Physics.</b> When one subconductor of a bundle sheds and its neighbour does not, the
two swing differently and can clash. Phase-to-phase contact at 380 kV is a fault; repeated
contact is strand damage. The driver is asymmetric unloading, scaled by wind.</p>

<p><b>Parameter estimation.</b> The probability and intensity kernels carry the shape; the
important parameter is not numeric at all. <b>A single-conductor line cannot slap</b>, so the
model is gated on the OSM <code>wires</code> tag and returns not-a-number where the bundle is
single, rather than a small number that looks like a low risk.</p>

<p><b>Austria.</b> The most selective model after icing opportunity: <b>50.6% of
structures</b>, peaking 28 November, and zero above 1600 m. Half the network is excluded on
the physics rather than on the weather.
<a href='"""
    + cube(7, geometry="network", t=NOV28, view="flat")
    + r"""'>The span view</a>
shows the gaps where the gate fired.</p>

<p><b>What it would mean.</b> The gap is the result. A map with holes in it, where the holes
are quad-bundle sections that physically cannot exhibit the mechanism, is more useful than a
complete map that quietly assigns them a number.</p>

<h3>Conductor heating — the only model that knows which way the line runs</h3>

<p><b>Physics.</b> A conductor's temperature is a heat balance: solar gain in, convective
cooling out, resistive heating from the current the model does not have. Sag follows
temperature, and clearance follows sag. The one term here that is a property of the
<em>asset</em> rather than the weather is the angle between the span and the wind: wind
across a conductor cools it efficiently, wind along it leaves the conductor in its own wake.</p>

<p><b>Parameter estimation.</b> Absorptivity 0.8 for a weathered conductor; natural and
forced convection coefficients and a 0.52 exponent from the thermal-sag config; extraterrestrial
radiation computed in closed form from latitude and day of year by FAO-56 rather than taken
from a reanalysis variable. A span with no surveyed bearing is given the mean of |sin| over
all angles - the expectation, not the best case - and a <b>parallel floor of 0.35</b> keeps a
perfectly aligned span from being modelled as having no cooling at all.</p>
"""
    + fig(
        "hzrd/austria-conductor-heating",
        "Mean conductor heating against the angle between a span's surveyed bearing and the "
        "prevailing westerly. Spans lying along the wind run hotter than spans across it. "
        "This is a property of the asset, and a hex grid cannot have it.",
    )
    + r"""
<p><b>Austria.</b> Reads high everywhere - 0.685 below 400 m to <b>0.856 above 1600 m</b>,
touching every structure - and that is a weakness worth naming. A field that is 0.69 to 0.86
across an entire country is not telling anyone where to look. Its correlation with elevation
(+0.53) turns out to be almost entirely inherited: <b>heating correlates −0.98 with the mean
wind</b>, and the mean wind falls with elevation in this forcing. The index here is close to
a restatement of inverse wind speed.</p>

<p><b>What it would mean.</b> The national field is not the useful product; the
<a href='"""
    + cube(8, geometry="network", t=DEC01, view="flat")
    + r"""'>per-span
field</a> is. Two parallel circuits in the same valley, one running east–west and one
north–south, differ by the direction factor alone - and in a thermal rating context that is
the difference between a line that can carry the transfer and one that is sagging into its
clearance limit.</p>
"""
)


GROUND = (
    r"""
<p>Four models never touch the conductor. They act on the footing, and they share a property
that makes them awkward to report: their state today is a function of weeks, so a thirteen-day
window sees them mid-sentence. Where that limits what can be claimed, it is said.</p>

<h3>Frost heave — an optimum, not a threshold</h3>

<p><b>Physics.</b> Frost heave is not frozen water expanding by 9%. It is <em>ice lens
growth</em>: as a freezing front advances into fine-grained soil, capillary suction draws
unfrozen water <em>to</em> the front, where it freezes and lifts everything above it. The
lift can be centimetres, far more than expansion alone, and it is enough to jack a tower
footing. The chain here is air freezing index → frost depth → penetration rate →
segregation potential → heave rate, with capillary supply from the soil saturation state.</p>

<p><b>Parameter estimation.</b> A Stefan-type coefficient of <b>0.045 m per √degree-day</b>
and a maximum depth of 2.5 m; capillary rise 1.5 m, split 0.6/0.4 between saturation and
groundwater; an optimal penetration rate of <b>10 mm/day with a sigma of 8</b>. That optimum
is the physically important parameter, and it is why the model is non-monotone: advance too
slowly and no lens forms, advance too fast and the water cannot be drawn to the front before
it is overtaken.</p>
"""
    + fig(
        "hzrd/austria-frost-heave",
        "Mean frost heave against daily minimum temperature, over every cell-day in the "
        "window. The damage peaks a few degrees below freezing and falls away under harder "
        "cold, which is the opposite of what a threshold model would say.",
    )
    + r"""
<p><b>Austria.</b> The <b>most alpine model on the page, r = +0.74</b>, climbing from 0.086
below 400 m to <b>0.297 above 1600 m</b>, peaking 5 December and reaching 99.5% of
structures. <a href='"""
    + cube(13, t=DEC05)
    + r"""'>Its map</a> is close to an inverted
image of wet snow's.</p>

<p><b>What it would mean.</b> This is a foundation problem on exactly the structures that are
hardest to reach and most expensive to remediate. A heaved footing does not fail; it tilts,
and the tilt shows up years later as a conductor clearance that no longer matches the
as-built drawing. It is also the clearest case for the per-asset view: heave depends on the
soil under one footing, and a 2.8 km hexagon averaging a valley floor with a rock face is
describing neither.</p>

<h3>Soil saturation surplus — what makes a footing soft</h3>

<p><b>Physics.</b> Moisture held above field capacity. Not the water deficit inverted - that
is a different quantity with a different sign convention and a different consequence. Surplus
is what reduces the bearing capacity of a foundation and what makes an access track
impassable to the vehicle carrying the repair.</p>

<p><b>Parameter estimation.</b> A field capacity of <b>0.6</b>, with the saturation state
accumulated from effective precipitation against reference evapotranspiration over a 60 mm
store. The store size is the parameter a longer baseline would pin down properly.</p>

<p><b>Austria.</b> Climbs all window to peak on <b>6 December</b>, correlates +0.47 with
elevation, and reaches 75.3% of structures - 0.141 below 400 m rising to <b>0.438 above
1600 m</b>. <a href='"""
    + cube(14, t=DEC06)
    + r"""'>See the last step</a>.</p>

<p><b>What it would mean.</b> The operationally interesting overlap on this page is
saturation surplus with wind loading, because both peak in the Alps. A saturated footing and
a top-decile gust load on the same structure in the same week is the combination that turns
a tilt into a lean. Neither model knows about the other - combining them is the risk
framework's job, not the hazard model's.</p>

<h3>Water deficit — the slow one</h3>

<p><b>Physics.</b> Reference evapotranspiration against effective precipitation, positive
when the atmosphere is taking more than the ground receives. On an overhead line the
consequence is indirect and slow: desiccated clay shrinks, and shrink-swell around a
foundation is a fatigue mechanism measured in seasons.</p>

<p><b>Parameter estimation.</b> Hargreaves ET₀, which needs extraterrestrial radiation -
computed in closed form, not assumed - and effective precipitation with a runoff coefficient
of 0.35 and a 25 mm store.</p>

<p><b>Austria.</b> Lowland (−0.59), peaking 4 December, 99.4% of structures. In a wet
December fortnight, the honest reading is that this model is reporting a small number
correctly: 0.240 below 400 m and <b>0.060 above 1600 m</b>.
<a href='"""
    + cube(11, t=DEC04)
    + r"""'>The map</a> is mostly a map of where it is not
raining.</p>

<p><b>What it would mean.</b> Very little, in thirteen days in December. This is the clearest
case on the page of a model whose window is wrong for it, and reporting it anyway - rather
than hiding it - is how a reader can tell the difference between a quiet model and an absent
one.</p>

<h3>Wet-dry cycling — a damage count, and the one most limited by the window</h3>

<p><b>Physics.</b> Clay swells wet and shrinks dry, and the strain reverses with it. Damage
accumulates per cycle with a power law, so a soil that crosses back and forth does more harm
than one that stays at either extreme.</p>

<p><b>Parameter estimation.</b> Strain per unit saturation <b>0.03</b>, a plasticity proxy
of 0.6, and a reference strain of 0.01 with <b>exponent 2.0</b> - a Coffin-Manson form, where
the exponent is what makes a few large reversals worse than many small ones.</p>

<p><b>Austria.</b> Nearly flat with elevation (+0.15), peaking 1 December, and reaching only
51.3% of structures. <a href='"""
    + cube(12, t=DEC01)
    + r"""'>Its map</a> is the least
structured on the page, and that is the correct answer: thirteen days contain almost no
wet-dry reversals. The model needs a season and has been given a fortnight.</p>

<p><b>What it would mean.</b> Nothing yet, and that is reportable. The number is real, the
mechanism is real, and the window cannot support a conclusion - which is a different
statement from the model being quiet.</p>
"""
)


CHEMISTRY = (
    r"""
<p>Two models measure how long conditions persist rather than how hard they hit. Both are
clocks.</p>

<h3>Time of wetness — the corrosion clock</h3>

<p><b>Physics.</b> Atmospheric corrosion is electrochemical and needs an electrolyte, so the
rate-determining variable is not temperature or pollution but <em>how many hours the surface
is wet</em>. ISO 9223 builds its corrosivity categories on exactly this. The daily index
counts hours above a relative humidity threshold while the surface is above freezing - ice is
not an electrolyte - with rainfall contributing directly.</p>

<p><b>Parameter estimation.</b> The humidity threshold and the freezing cut-off are the ISO
convention rather than fitted values; the dew-point proxy adds 7 points to the mean relative
humidity to approximate the daily maximum, which is the crudest assumption in this model and
is stated as such.</p>

<p><b>Austria.</b> Strongly lowland, <b>r = −0.74</b>, peaking on the very first day and
touching every structure: 0.618 below 400 m against 0.417 above 1600 m.
<a href='"""
    + cube(10, t=0)
    + r"""'>Day one</a> is its maximum. The alpine structures are
cold, and cold means the water on them is ice, and ice does not corrode steel.</p>

<p><b>What it would mean.</b> Galvanizing life is a function of this clock. Two towers of the
same age and the same specification, one in the Danube valley and one at 1,800 m, are not on
the same inspection cycle - and in this window the valley tower accumulated roughly <b>1.5×
the wetness hours</b>. Over forty years that is the difference between a tower due for
recoating and one that is not.</p>

<h3>Rain on snow — the amplifier</h3>

<p><b>Physics.</b> Rain falling onto lying snow releases far more water than the rain itself:
the rain is warm, it melts the pack, and the pack delivers the sum. For a line, the load
consequence is a snow sleeve that gains water weight rapidly; for the ground, it is a soil
that saturates faster than the precipitation record suggests.</p>

<p><b>Parameter estimation.</b> A wet-bulb proxy decides the phase - using wet-bulb rather
than dry-bulb matters, because precipitation falls as snow at dry-bulb temperatures above
zero when the air is dry - with a phase temperature of 1.0 °C and a slope of 1.6, and an
amplification capped at <b>2.0×</b>.</p>

<p><b>Austria.</b> Peaks 1 December, touches every structure, and is the flattest model on
the page with elevation (−0.34, and only 0.355 to 0.335 across the bands). It is also gated:
it needs lying snow, so it reports where the snow models put the pack.
<a href='"""
    + cube(9, t=DEC01)
    + r"""'>1 December</a>.</p>

<p><b>What it would mean.</b> This is the model that explains the 1 December cluster. Mild
air over a fresh pack is simultaneously a wet-snow event, a rain-on-snow event, a shedding
trigger and a saturation input, which is why five models move together that day. They are
not correlated by accident; they are reading one physical situation from four sides.</p>
"""
)


SYSTEM = (
    r"""
<p>Fifteen models over thirteen days on 11,386 structures is 2.2 million asset-days. The
question an owner asks of that is not "what is the hazard" but "what did it do to my
system", and the two are not the same question.</p>
"""
    + fig(
        "hzrd/austria-asset-exposure",
        "Share of Austria's 11,386 structures that crossed a quarter of each model's scale "
        "at least once in thirteen days. Exposure is not rarity: most models reach most of "
        "the network, which is why a threshold alone cannot prioritize anything.",
    )
    + r"""
<p>The first thing the figure says is uncomfortable. <b>Eight of the fifteen models touched
more than 95% of the network</b> at some point in a quiet fortnight, and four touched all of
it. If the operating question were "which structures were exposed", the answer would be "all
of them", and the exercise would be over without having helped anyone.</p>

<p>What separates the models is not reach but <em>selectivity</em>. Icing opportunity found
19.2% of structures. Line slap found 50.6%, half of them excluded on bundle geometry rather
than weather. Wet-dry cycling found 51.3% and should be disregarded, because the window is
too short for it. Those three are informative precisely because they say no.</p>

<h3>What a fortnight actually did</h3>

<p>Told as a sequence rather than as a table, the window goes like this.</p>

<p><b>24 November.</b> Mild, damp, unremarkable. Time of wetness is at its maximum for the
window on day one - the corrosion clock runs hardest when nothing else is happening, which is
the whole difficulty of chronic damage. Every structure in the country is accumulating, the
Danube valley at roughly 1.5× the rate of the high crossings, and no instrument anywhere
reports an event.</p>

<p><b>25 November.</b> The westerly. Wind loading peaks nationally and the alpine crossings -
Tauern, Westtirol, the Vorarlberg lines toward Bürs - take the top decile of structural load.
Simultaneously, and invisibly, the lowland spans are accumulating vortex-shedding cycles at
their own maximum. One storm, two wind hazards, opposite ends of the country.
<a href='"""
    + cube(0, geometry="both", t=NOV25)
    + r"""'>Both at once</a>.</p>

<p><b>28 November.</b> Line slap peaks. Half the network cannot exhibit it. The half that can
is the older 220 kV sections with lighter bundles, and they are mostly in the foreland.</p>

<p><b>1 December.</b> The mild wet spell arrives and five models move together: wet snow
accretion, icing opportunity, rain-on-snow, conductor heating and wet-dry cycling all peak
within a day. This is not fifteen independent models agreeing; it is one weather situation
being read from four sides, and the cube makes that legible in a way fifteen separate maps
could not. <a href='"""
    + cube(5, t=DEC01)
    + r"""'>The wet snow map</a> is the one to open:
a band of foothills lit up, the Alps dark, and the lowest valleys only moderate.</p>

<p><b>2 December.</b> Galloping onset peaks on the ice the previous days deposited. The
highest values are on long, lightly damped spans in the 400–800 m band. Nothing happened. The
mechanism was available.</p>

<p><b>4–6 December.</b> The accumulators finish. Ice load, snow shedding and soil saturation
surplus all top out on the last days, because they integrate: the risk at the end of the
window was manufactured at the start of it. Frost heave peaks on the 5th, in the Alps, on the
structures that spent the fortnight at the top of the wind-loading ranking as well.</p>

<h3>The thing the hazard models cannot tell you</h3>

<p>That last sentence is the point of the whole exercise, and also the point at which these
models stop. The alpine structures finished the fortnight with a top-decile wind load, a
rising saturation surplus under their footings, and the highest frost-heave rate on the
network. Each of those is individually unremarkable. Together they are a different statement,
and none of the fifteen models can make it, because each one models a mechanism and the
combination is not a mechanism.</p>

<p>Nor can they say what any of it is <em>worth</em>. A hazard index is dimensionless and
relative by construction; it ranks cells and structures and refuses to claim a millimetre of
ice or a newton of load. Turning a ranking into a decision needs three more things these
models deliberately do not contain: a fragility curve mapping hazard to failure probability
for a specific asset class, a consequence model for what that failure costs in load not
served, and an uncertainty treatment honest enough to say when the answer is a coin flip.</p>

<p>That is a different library. <b><a href="rsk.html">rsk</a></b> takes these hazard fields
as its input and carries the fragility, consequence and uncertainty layers - and it is where
the question "which of these 11,386 structures should I spend money on" is actually
answered. The hazard models tell you where the physics is. The risk framework tells you
what to do about it.</p>
"""
)


NON_MONOTONE = r"""
<p>Three of the fifteen are not monotone in their own driver: past a point, more of the thing
that causes the hazard causes less of it. This is the single most common way a hazard model
goes wrong, because the wrong version is the intuitive one, it is easier to implement, and it
agrees with the right version everywhere except where the answer matters.</p>

<p>All three are visible in the Austrian window rather than in a sketch, which is the reason
this section comes after the models and not before them.</p>

<h3>Galloping, in temperature and in wind</h3>

<p>More ice does not mean more galloping. A heavy, thick, roughly cylindrical deposit is
aerodynamically stable; the dangerous deposit is a thin eccentric one that gives the section a
negative lift slope. And more wind does not mean more galloping either - above the band, the
oscillation does not organize into a low-frequency mode.</p>

<p>The <a href="#loading">galloping figure above</a> is binned over every cell-day in the
window, and both panels turn over: a temperature window with a peak near the melting band,
and a wind band with a peak in the middle of its range. A model written as "galloping
increases with ice load" would have put its maximum on the <b>high alpine crossings, where
the measured value is 0.042</b> - the lowest of any elevation band.</p>

<h3>Frost heave, in cold</h3>

<p>Harder freezing does not mean more heave. Ice lens growth needs liquid water to migrate to
the freezing front, and a front that advances too fast outruns the capillary supply. The model
carries this as an optimal penetration rate with a sigma around it, and the
<a href="#ground">frost-heave figure</a> shows the realized consequence: a peak a few degrees
below freezing and a decline into harder cold.</p>

<p>The practical form of the error: a threshold model keyed on "days below −10 °C" would rank
the coldest alpine sites highest. In this window the coldest band is not the worst band.</p>

<h3>Wet snow, in snowfall</h3>

<p>More snow does not mean more accretion. Snow that falls at −8 °C does not stick to anything,
and snow that falls at +4 °C is rain. The sticking efficiency is a narrow band, and the
<a href="#loading">wet-snow figure</a> shows how narrow: the hazard is concentrated between
roughly 0 and +2 °C, while most of the country's cell-days in this fortnight sat outside it.</p>

<h3>Why this matters more than it sounds</h3>

<p>A monotone version of any of these three would correlate well with the correct version
across a whole country, score well on any aggregate metric, and be wrong in exactly the cells
an asset owner is paying to find. In Austria the three monotone errors would all have made the
same mistake - pushing the hazard up into the Alps, where the physics says it is not - and
they would have done it while agreeing with the correct model across the 11,000 structures
where nothing is happening.</p>

<p>That is the argument for computing a mechanism rather than fitting an index. A fitted index
reproduces the average case by construction. The cases that matter are not the average
case.</p>
"""
