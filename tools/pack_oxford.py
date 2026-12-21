r"""pack's page, on the Oxford degradation archive.

Every number here comes from the Oxford Battery Degradation Dataset 1 — eight
Kokam SLPB533459H4 740 mAh pouch cells, cycled at 40 °C on an Artemis urban
drive profile and characterised every 100 cycles to end of life, published by
the Howey group under the Open Database License. Reproduced by
``tools/pack_oxford_run.py``; the findings are written up in
``docs/pack-findings.md``.

Two of the page's existing claims met this data. One survived exactly and for
a reason the page did not give; the other did not survive at all.
"""

from __future__ import annotations

CELLS = (
    r"""
<p class="lede">Two of the aging claims on this page were written from the
model. Here they are against eight real cells that ran to end of life &mdash; one
of them holds <b>exactly</b>, for a reason the page did not give, and the other
is <b>wrong by half an exponent</b>.</p>

<p>The archive is eight Kokam 740&nbsp;mAh pouch cells on one drive profile at one
temperature, characterised every 100 cycles until they stopped. Seven land
between 74% and 80% retention. Cell5 reaches 62% in 5,000 cycles and carries
double everyone else's fit residual:</p>

<table><thead><tr><th>cell</th><th>characterisations</th><th>last cycle</th>
<th>retention</th><th>fit RMSE</th></tr></thead><tbody>
<tr><td>Cell1</td><td>78</td><td>8,200</td><td>75.9%</td><td>0.0140</td></tr>
<tr><td>Cell2</td><td>73</td><td>7,700</td><td>74.2%</td><td>0.0232</td></tr>
<tr><td>Cell3</td><td>76</td><td>8,100</td><td>77.0%</td><td>0.0168</td></tr>
<tr><td>Cell4</td><td>47</td><td>5,100</td><td>79.2%</td><td>0.0157</td></tr>
<tr><td><b>Cell5</b></td><td>46</td><td>5,000</td><td><b>62.0%</b></td><td><b>0.0335</b></td></tr>
<tr><td>Cell6</td><td>46</td><td>5,000</td><td>79.0%</td><td>0.0163</td></tr>
<tr><td>Cell7</td><td>77</td><td>8,100</td><td>80.0%</td><td>0.0140</td></tr>
<tr><td>Cell8</td><td>76</td><td>8,100</td><td>76.8%</td><td>0.0204</td></tr>
</tbody></table>

<p>That is real cell-to-cell spread in a batch of eight from one manufacturer
on one profile. Worth holding onto before quoting any single fade number as a
property of a chemistry.</p>
"""
)

IDENTIFIABILITY = (
    r"""
<p class="lede">The page says the calendar-versus-cycle split &ldquo;cannot be
recovered from a constant-duty history no matter how much data you have.&rdquo;
This archive <i>is</i> a constant-duty history, which makes it the right place
to test the claim rather than a convenient one.</p>

<p>Sweeping the entire range of splits &mdash; all-calendar to all-cycling, total
damage held fixed &mdash; and measuring how the fit responds gives a largest
change in residual, across every split and all eight cells, of
<b>6.9&times;10<sup>&minus;18</sup></b>. That is floating-point zero. The claim
holds <b>exactly</b> rather than approximately, and the length of the record is
irrelevant: these cells ran to 8,200 cycles and it changes nothing.</p>

<p>The reason is algebra, not statistics. Under constant duty the cycle count is
proportional to elapsed time, and the library gives both mechanisms the same
square-root exponent, so the two damages collapse into one term and the data
constrain only the combination. Two regressors, one regressor.</p>
"""
)

IDENTIFIABILITY_NOTE = (
    "<p>And that exactness is a property of the <i>parameterization</i> as much "
    "as of the experiment, which the page did not say. If calendar fade really "
    "went as t<sup>0.5</sup> and cycling as N<sup>0.75</sup>, the two would be "
    "distinct basis functions even at constant duty and the split would be "
    "identifiable in principle. The claim as written attributes to the data a "
    "limitation it shares with the model &mdash; which matters, because the next "
    "finding is that the exponent is wrong.</p>"
)

EXPONENT = (
    r"""
<p class="lede">Both fade models default to an exponent of 0.5 and the damages
combine in quadrature, so the library predicts fade going as
N<sup>0.500</sup>. Fitted per cell against the real curves, the exponent runs
<b>0.702 to 0.777, mean 0.747</b>. A free exponent fits better on
<b>eight cells out of eight</b>.</p>

<table><thead><tr><th>cell</th><th>exponent</th><th>R&sup2;</th>
<th>RMSE at the fit</th><th>RMSE at 0.5</th></tr></thead><tbody>
<tr><td>Cell1</td><td>0.718</td><td>0.997</td><td>0.0050</td><td>0.0140</td></tr>
<tr><td>Cell2</td><td>0.769</td><td>0.994</td><td>0.0108</td><td>0.0232</td></tr>
<tr><td>Cell3</td><td>0.740</td><td>0.996</td><td>0.0037</td><td>0.0168</td></tr>
<tr><td>Cell4</td><td>0.777</td><td>0.997</td><td>0.0043</td><td>0.0157</td></tr>
<tr><td>Cell5</td><td>0.741</td><td>0.973</td><td>0.0283</td><td>0.0335</td></tr>
<tr><td>Cell6</td><td>0.762</td><td>0.997</td><td>0.0042</td><td>0.0163</td></tr>
<tr><td>Cell7</td><td>0.702</td><td>0.994</td><td>0.0033</td><td>0.0140</td></tr>
<tr><td>Cell8</td><td>0.771</td><td>0.993</td><td>0.0048</td><td>0.0204</td></tr>
</tbody></table>

<p>The power law itself is in good shape &mdash; R&sup2; from 0.973 to 0.997. It is
the <i>exponent</i> that is wrong, and it is wrong in the direction that costs
money: 0.75 means fade accelerates relative to a square root rather than
flattening, so a model calibrated at 0.5 and extrapolated will
<b>under-predict end-of-life fade</b>.</p>

<p>What this does not establish is which mechanism carries the wrong exponent.
The 0.747 is the exponent of the <i>combined</i> fade and, by the finding
above, this data cannot attribute it. It falsifies the pair &mdash; both at 0.5,
combined in quadrature &mdash; without saying which half to change. Separating them
needs what this archive deliberately does not have: cells at more than one
duty.</p>
"""
)

NORMALIZATION_NOTE = (
    "<p>Fade here is measured against each cell's <b>own first "
    "characterisation</b>, not against the 740&nbsp;mAh nameplate. That is what "
    "fade means, and it is not a detail: these cells arrive between 727 and "
    "739&nbsp;mAh, so normalising by nameplate folds up to 1.7 points of "
    "manufacturing spread into a first measurement where the fade is only 1 to "
    "3 points to begin with. Done the wrong way the fitted exponent comes out "
    "0.55&ndash;0.70 and the disagreement with 0.5 looks half its real size. The "
    "first version of the figure on this page did exactly that.</p>"
)

LIMITS = (
    r"""
<p class="lede">Worth stating plainly, because the plan for this page expected
otherwise. It assumed the archive would show duty genuinely varying, and so let
the calendar-cycle split be recovered. It does the opposite: every cell runs
one profile at one temperature, which is why it <i>tests</i> the claim instead
of defeating it.</p>

<p>The same constraint rules out one more thing. Injecting faults into real
telemetry needs telemetry at a cadence this archive does not publish &mdash; it
gives characterisation sweeps every 100 cycles, not a continuous operating
record, so there is no residual series to inject into. The fault work on this
page therefore runs on simulated telemetry, and says so where it appears.</p>

<p>What the archive is good for is exactly what it was used for above: two
claims about aging, tested against cells that ran to end of life, one of which
did not survive.</p>
"""
)
