r"""filt's page, on real CAISO price tails and real backends.

Every number here comes from two settled years of CAISO day-ahead prices at
three nodes, through ``mkt``, and from filt's own estimators run over them.
The findings are reproduced by ``tools/filt_tails_run.py``,
``tools/filt_backend_run.py`` and ``tools/filt_evt_crosscheck.py``.
"""

from __future__ import annotations

PANEL = "../maps/caiso-tails-light.html"

THRESHOLD = (
    r"""
<p class="lede">Fitting a tail needs a threshold. Nothing in the theory picks it, nothing
in the data announces it, and the number everyone actually wants &mdash; the level exceeded
once per decade &mdash; moves by a factor of <b>twenty-eight</b> across the range a careful
analyst would call defensible.</p>

<p>That is measured on CAISO NP15, two years of settled day-ahead prices, refitting the
generalized Pareto distribution at every threshold from the 90th to the 99.5th percentile:</p>

<table><thead><tr><th>node</th><th>lowest ten-year level</th><th>highest</th>
<th>ratio</th></tr></thead><tbody>
<tr><td>NP15 hub</td><td>$396</td><td>$13,615</td><td><b>34&times;</b></td></tr>
<tr><td>SP15 hub</td><td>$662</td><td>$12,436</td><td>19&times;</td></tr>
<tr><td>PG&amp;E Bay sub-LAP</td><td>$388</td><td>$15,287</td><td><b>39&times;</b></td></tr>
</tbody></table>

<p>Every one of those is a defensible answer from the same data. Pick the threshold and you
have picked the number; the fit afterwards is arithmetic.</p>

<p>This is the part of extreme value theory that is nearly always demonstrated on simulated
data, where the true tail index is known and the figure's job is to show the estimator
finding it. That demonstrates the estimator works. It cannot demonstrate the thing that
makes the method hard, because the hard part is choosing k or u when no answer exists to
find.</p>

<p class="muted"><a href='""" + PANEL + r"""'><b>The tail playground</b></a> puts the
threshold on a slider over the same two years. The shape parameter, both of its intervals,
four return levels and the mean-excess diagnostic all refit as you move it.</p>
"""
)

INTERVALS = (
    r"""
<p class="lede">This page used to say a profile-likelihood interval beats a Wald interval
for a tail index, because the log-likelihood is asymmetric and a symmetric interval
understates how heavy the tail might be. Measured across three nodes and five thresholds,
that is true in one regime and not the other, and the width claim is backwards.</p>

<table><thead><tr><th>regime</th><th>fits</th><th>profile upper arm over lower</th>
<th>profile width over Wald</th></tr></thead><tbody>
<tr><td>&xi; &gt; 0.5 &mdash; a clearly heavy tail</td><td>7</td><td><b>1.08&times;</b>, which is
to say symmetric</td><td>0.91&ndash;0.96</td></tr>
<tr><td>|&xi;| &lt; 0.25 &mdash; near the boundary</td><td>6</td><td><b>1.52&times;</b></td>
<td>0.91&ndash;1.00</td></tr>
</tbody></table>

<p>So the asymmetry is real, and only near &xi;&nbsp;=&nbsp;0. Where the tail is plainly
heavy &mdash; &xi; of 0.67 to 0.84 at the 90th to 95th percentile thresholds, which is to
say infinite variance &mdash; the two intervals nearly coincide and Wald is fine.</p>

<p>And the profile interval is <b>narrower</b> than Wald in almost every case, by nought to
nine per cent. What differs between them is where the interval sits, not how long it is.
The old claim had the direction of the width wrong while being right about the asymmetry,
which is what happens when a figure is drawn once on a sample with a known answer.</p>

<h3>The case for the profile interval is what it does when the fit fails</h3>

<p>At two of the fifteen thresholds &mdash; both with &xi; below zero, which bounds the
distribution above &mdash; <b>the Wald interval is undefined</b>. The information matrix is
not invertible and it returns nothing at all. The profile interval still returns endpoints,
and filt warns that they are truncated at the search grid and understate the tail rather
than bounding it.</p>

<p>That is the argument. Not that one interval is wider or narrower, but that one of them
degrades with a diagnostic attached and the other returns <code>NaN</code>.</p>
"""
)

BUG = (
    r"""
<p class="lede">Re-implementing the fit in JavaScript for the playground turned up a bug in
the library, and the way it surfaced is the part worth keeping.</p>

<p>Twelve fits were compared between the two implementations on real exceedances. Ten
agreed to five parts in a million. Two did not, and on those two <b>the JavaScript was
right</b>.</p>

<p>Above the 99th percentile at NP15, <code>gpd_mle</code> returned
&xi;&nbsp;=&nbsp;&minus;0.3101 with &beta;&nbsp;=&nbsp;101.3. A negative shape bounds the
distribution at &minus;&beta;/&xi;, which is <b>327</b>, and two of the 176 exceedances are
larger than <b>474</b>. Nelder-Mead had walked into the region where the largest
observations have zero likelihood, found <code>inf</code> at every trial point, and stopped
there. It reported <code>loglik = -inf</code> and <code>converged = False</code> honestly,
and returned the infeasible point anyway.</p>

<p>Then the next function consumed it. <code>gpd_profile_interval</code> used that
<code>-inf</code> as the maximum, so the likelihood-ratio cut was also
<code>-inf</code>, every point on the search grid cleared it, and the interval became the
entire search span &mdash; <b>[&minus;77.1, +76.5]</b>, delivered with a warning blaming a
barely-identified shape parameter when the actual cause was a fit that did not exist.</p>

<p>Both fixed. The fit now retries with the scale profiled out of the search, which works
for a reason worth stating: feasibility requires &beta;&nbsp;&gt;&nbsp;&minus;&xi;&nbsp;max(y)
whenever &xi; is negative, so bounding the inner search there makes every point it evaluates
feasible by construction. NP15 converges to &xi;&nbsp;=&nbsp;&minus;0.1146 with its bound at
746 against a largest exceedance of 474, and the interval is
<b>[&minus;0.174, &minus;0.032]</b>. The profile interval refuses an unconverged fit outright
rather than inverting a ratio against a maximum that is not there.</p>

<p>Three regression tests, on a sample shaped like the exceedances that found it: the fit
must lie inside the support it implies, the profiled fallback is what puts it there, and the
interval refuses rather than inventing one.</p>

<p class="muted">The cross-check needed fixing too, and that one was mine. Its first version
coerced non-finite differences to zero before taking the worst case &mdash; which hid
precisely the disagreement it existed to find. A non-finite difference is the strongest
disagreement there is.</p>
"""
)

BACKENDS = (
    r"""
<p class="lede">The suite's plan said backend agreement was already tested in CI and only
needed surfacing. It was not tested at all, and the way it was not tested is a trap worth
knowing.</p>

<p><code>BACKENDS = available_backends()</code> resolves at import to whatever is installed,
and CI installed only the dev extra &mdash; the accelerated backends are opt-in. So every
test parametrized over <code>BACKENDS</code> ran once, numpy against numpy, and the
<b>three</b> parametrized over the others collected <b>zero cases and never ran</b>, from
0.1 through 0.3. An empty parametrize list does not fail; it quietly collects nothing. The
suite looked like it covered five backends and covered one.</p>

<p>CI installs the torch CPU wheel now, which takes the collected count in that file from
14 to 18, and the placeholder carries an explicit skip so a numpy-only laptop reports
<em>skipped: no accelerated backend</em> instead of reporting nothing. A machine with numpy
alone is a supported configuration; what it must not do is pass while claiming to have
checked agreement.</p>

<h3>They agree, which is the good half</h3>

<p>Run on real series &mdash; two years of prices and a year of solar, seven kernels
including a Kalman recursion over 17,544 steps:</p>

<table><thead><tr><th>comparison</th><th>worst-case relative difference</th></tr></thead><tbody>
<tr><td>numpy against torch, float64</td><td><b>0.000e+00</b> &mdash; bit for bit</td></tr>
<tr><td>either backend at float32, against float64</td><td>7.473e&minus;05</td></tr>
</tbody></table>

<p>So the backend choice costs nothing at double precision and the precision choice costs
seven parts in a hundred thousand. Those are different decisions, and only one of them is
worth thinking about.</p>

<p class="muted">One honest limit: that is CPU float64 against CPU float64. A GPU reorders
reductions and would give something near 1e&minus;15 rather than exactly zero. This checked
what it could run.</p>
"""
)
