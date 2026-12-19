"""The mkt page: the fetch, and why it is its own library."""

from __future__ import annotations

WHY = r"""
<p class="lede">Four libraries in this suite want the same prices. <a href="arb.html">arb</a>
scores a dispatch against them, <a href="nodal.html">nodal</a> forecasts them,
<a href="firm.html">firm</a> needs the generation published beside them, and
<a href="filt.html">filt</a> wants their tails.</p>

<p>The loaders used to live inside <code>arb</code>. That made the one library which
<em>consumes</em> prices also the library that <em>owns</em> them, so anything else wanting a
year of CAISO had a choice between depending on a dispatch optimizer and writing the fetch a
second time. Neither is a good answer, and the second is the one that actually happens.</p>

<p>So the fetch, the cache and the normalization moved out and nothing else came with them.
<b>There is no modelling here, deliberately.</b> A package that both retrieves data and has
opinions about it is one you cannot audit by looking at the data — any disagreement between
two studies becomes a question about which layer introduced it. Keeping the boundary at the
edge of the network means a number is either what the ISO published or it is the model's, and
you can always tell which.</p>

<p>The move itself was done the only way it is safe to do one: <a href="arb.html">arb</a>'s
174 tests ran green before and after, the test file was split along the same line the code
was — the loader contract and the ERCOT parsers went with the loaders, the basis arithmetic
stayed — and the vendored copy was deleted rather than left behind to drift.</p>
"""

CONVENTIONS = r"""
<p>Two conventions do real work, and both belong at the edge rather than in any consumer,
because the edge is the only place they can be applied once.</p>

<h3>Timestamps are UTC and interval-beginning</h3>

<p>ISOs disagree about both. CAISO publishes GMT interval bounds alongside an operating hour
numbered 1 to 24 in <em>Pacific prevailing time</em>; ERCOT publishes local time with a
separate daylight-saving flag. Only the GMT columns are read here.</p>

<p>The local hour is ambiguous twice a year. On a fall-back day there are two 1 a.m. hours
and a loader that keys on the local label will silently overwrite one with the other — and
the schedule that comes out charges in an hour that happened twice and is settled against a
price from the hour it did not run in. That is not a rounding error, it is a battery doing
something physically impossible, and it will not announce itself: the revenue number is
merely wrong by a plausible amount.</p>

<h3>A gap is a gap</h3>

<p>Missing intervals are <code>nan</code>. Never forward-filled, never dropped, and
<code>PriceSeries.coverage()</code> reports how many there are and
<code>gaps()</code> reports them as runs rather than as a count — because one four-hour
outage and four scattered hours are different problems and a count cannot tell them apart.</p>

<p>A backtest cannot distinguish a quiet market from a failed request. Forward-filling a hole
hands the optimizer a flat price it will decline to trade, which looks like prudence;
dropping the hole shortens the series and shifts every subsequent hour by one, which looks
like nothing at all. Both report a capture rate no asset could have achieved. The 2025 year
behind the <a href="arb.html">arb</a> page came back <b>100% complete at all three nodes</b>,
and the only reason that sentence can be written is that the loader would have said so if it
had not.</p>
"""

TRAPS = r"""
<p>Two things in CAISO's data cost real time to find, and both are the kind of thing that
produces a plausible wrong answer rather than an error.</p>

<h3>The LMP decomposes, and the parts are published</h3>

<p>Every interval carries <code>LMP</code> alongside <code>MCE</code> (energy),
<code>MCC</code> (congestion) and <code>MCL</code> (losses), and the three sum to the first.
Most code throws the components away and then reconstructs basis as a residual between a node
and its hub — which conflates congestion with losses and with whatever the reconstruction got
wrong. Keeping them makes nodal basis a <em>measured</em> quantity, and makes the
decomposition checkable: it either closes or the loader is wrong.</p>

<h3>Three of the four ancillary regions are structural zeros</h3>

<p>OASIS accepts <code>AS_CAISO</code>, <code>AS_SP26</code>, <code>AS_NP26</code> and
<code>AS_CAISO_EXP</code> and answers all four. The first three are reporting aggregates
rather than procurement regions, and they come back as <b>0.00 for every product and every
hour</b>. A revenue stack built on one of them prices reserve at exactly nothing and looks
like a market with no ancillary value in it — which is a conclusion somebody could publish.</p>

<p>Checked against 9 July 2025, a summer peak: <code>AS_CAISO_EXP</code> cleared reg-down at
4.44 and reg-up at 2.68 USD/MW-h while all three of the others sat flat at zero across the
whole day. It is the default here, and the reason is in the source rather than in a
changelog.</p>
"""

TESTS = r"""
<p>Twenty-seven tests run offline against recorded shapes, because a suite that needs a
working internet connection fails for reasons unrelated to the code. They cover the parsing
traps: a blank price is <code>nan</code> and not zero, because zero is a real clearing price
and treating an absent one as zero puts free energy into a backtest; hour-ending 24 is the
last hour of a day and not the first of the next; the repeated fall-back hour is separated by
its flag; sub-hourly averages up rather than being sampled, because five-minute and hourly are
different products.</p>

<p><b>Two tests hit the live endpoint, and they are marked rather than removed.</b> A data
package whose fetch is never exercised is tested everywhere except where it breaks. They pull
one settled January day at NP15 and check it comes back as 24 hourly intervals at 100%
coverage inside a sane price range, and that the second call does not go out to the network
at all. CI can deselect them with <code>-m "not live"</code>; a person should not.</p>

<p class="muted">ERCOT is here with the same shapes and behind an API key the public endpoint
now requires. Its parsers are tested; its request path is tested nowhere, because the account
that would exercise it does not have a key. That is the honest state of it and it is written
down rather than discovered.</p>
"""

ONE_BUG = r"""
<p>One bug came out of the move, and it is a small one worth keeping on the page because of
what kind of bug it is.</p>

<p><code>Cache</code> took a root directory and used it as <code>self.root / iso /
...</code>. Passed a string — which is the obvious thing to pass — it accepted the argument
without complaint and then failed several frames later inside <code>path()</code> with a
<code>TypeError</code> about dividing one <code>str</code> by another. The message named
neither the cache nor the caller's mistake.</p>

<p>It coerces now. The general form of that bug is a constructor that accepts anything and a
method that requires something specific, and the cost is always the same: the error surfaces
far from the cause and says nothing useful when it does. The fix is two lines, and it was
found by using the library rather than by testing it — <code>tmp_path</code> in pytest is
already a <code>Path</code>, so the tests could never have caught it.</p>
"""
