# pack — measured findings

Tested against the **Oxford Battery Degradation Dataset 1**: eight Kokam
SLPB533459H4 740 mAh pouch cells, cycled at 40 °C on an Artemis urban drive
profile, characterized every 100 cycles to end of life. Published by the Howey
group at the University of Oxford under the Open Database License.

Reproduce with `tools/pack_oxford_run.py`.

## The cells

| cell | characterizations | last cycle | retention | fit RMSE |
|---|---|---|---|---|
| Cell1 | 78 | 8,200 | 75.9% | 0.0140 |
| Cell2 | 73 | 7,700 | 74.2% | 0.0232 |
| Cell3 | 76 | 8,100 | 77.0% | 0.0168 |
| Cell4 | 47 | 5,100 | 79.2% | 0.0157 |
| **Cell5** | 46 | 5,000 | **62.0%** | **0.0335** |
| Cell6 | 46 | 5,000 | 79.0% | 0.0163 |
| Cell7 | 77 | 8,100 | 80.0% | 0.0140 |
| Cell8 | 76 | 8,100 | 76.8% | 0.0204 |

Seven cells land between 74% and 80% retention. Cell5 reaches 62% in 5,000
cycles and has double everyone else's fit residual — real cell-to-cell spread
in a batch of eight from one manufacturer on one profile, which is worth
keeping in mind before quoting any single fade number as a property of a
chemistry.

## 1. The identifiability claim is exactly true, and not for the reason implied

The page says the calendar-versus-cycle split "cannot be recovered from a
constant-duty history no matter how much data you have." This archive is a
constant-duty history: one temperature, one charge profile, one discharge
profile, every cell. So it is the right place to test the claim.

Sweeping the entire range of splits — from all-calendar to all-cycling, holding
the total fixed — and measuring how the fit responds:

| | residual spread across every split |
|---|---|
| worst of the eight cells | **6.9 × 10⁻¹⁸** |

That is floating-point zero. **The claim holds exactly rather than
approximately**, and the length of the record is irrelevant — these cells ran
to 8,200 cycles and it changes nothing.

The reason is algebraic. Under constant duty the cycle count is proportional to
elapsed time, and the library gives both mechanisms the same square-root
exponent, so

```
fade(N) = sqrt( (a·√N)² + (b·√N)² ) = sqrt(a²+b²)·√N
```

and the data constrain only `sqrt(a²+b²)`. The two regressors are one
regressor. No estimator can separate them, no quantity of data helps, and the
honest version of the page's caveat is that this is a rank deficiency rather
than a precision problem.

**But that exactness is a property of the parameterization as much as of the
experiment**, which the page does not say and the next finding is why it
matters. If calendar fade really went as t^0.5 and cycling as N^0.75, the two
would be distinct basis functions even at constant duty, and the split would be
identifiable in principle. The claim as written attributes to the data a
limitation that it shares with the model.

## 2. The square-root law is wrong for these cells, by a lot

`cycle_fade` and `calendar_fade` both default to an exponent of 0.5, and
`combine_fade` adds the damages in quadrature, so the model predicts a combined
fade going as **N^0.500** under constant duty. Fitted per cell by least squares
on log fade against log cycles:

| cell | exponent | R² | RMSE at the fitted exponent | RMSE at 0.5 |
|---|---|---|---|---|
| Cell1 | 0.718 | 0.997 | 0.0050 | 0.0140 |
| Cell2 | 0.769 | 0.994 | 0.0108 | 0.0232 |
| Cell3 | 0.740 | 0.996 | 0.0037 | 0.0168 |
| Cell4 | 0.777 | 0.997 | 0.0043 | 0.0157 |
| Cell5 | 0.741 | 0.973 | 0.0283 | 0.0335 |
| Cell6 | 0.762 | 0.997 | 0.0042 | 0.0163 |
| Cell7 | 0.702 | 0.994 | 0.0033 | 0.0140 |
| Cell8 | 0.771 | 0.993 | 0.0048 | 0.0204 |

**0.702 to 0.777, mean 0.747, against a predicted 0.500.** A free exponent fits
better on **eight cells out of eight**, and by a wide margin — it cuts the
residual by roughly three to four times on the six well-behaved cells.

The power law itself is in good shape: R² from 0.973 to 0.997. It is the
exponent that is wrong, and it is wrong in the direction that matters, because
0.75 means fade accelerates relative to a square root rather than flattening.
A model calibrated at 0.5 and extrapolated will under-predict end-of-life fade.

What this does *not* establish is which mechanism carries the wrong exponent.
The observed 0.747 is the exponent of the *combined* fade, and by finding 1
this data cannot attribute it. It falsifies the pair — both at 0.5, combined in
quadrature — without identifying which half to change. Separating them needs
what the archive deliberately does not have: cells at more than one duty.

## 3. What the archive cannot support

Worth stating plainly, because the depth plan expected otherwise. It assumed
this dataset would show duty "genuinely varying" and so let the calendar-cycle
split be recovered. It does the opposite: every cell runs one profile at one
temperature, which is why it tests the claim instead of defeating it.

One of the two things the plan wanted from pack is still not available here:
**fault injection into real telemetry** needs telemetry at a cadence this archive
does not publish. It gives characterization sweeps every 100 cycles, not a
continuous operating record, so there is no residual series to inject into. The
other — a severity floor per fault type — is below.

---

# The severity floor

Reproduce with `tools/pack_detector_run.py`. The detector is `pack.monitoring`: a
cell against its siblings, standardized cross-sectionally, accumulated by a CUSUM.

Everything here reads `result.telemetry` — the channels a historian records — and
never the ground-truth arrays beside it in the same object. That one decision
changed six of the nine answers, because an instrument fault writes to the
measurement and leaves the cell untouched: a sweep that reads the truth arrays
reports every instrument fault as undetectable *by construction* and calls it a
result.

Default site, 1,200 steps of 60 s on a drive profile, fault on cell 0 of rack 0
module 0 at step 600 ramping over 30 minutes, trip level 20 with slack 2.

| fault kind | channel | smallest caught | latency there | severities tried |
|---|---|---|---|---|
| cell resistance growth | cell voltage | **2 × nominal** | 0.68 h | 7 |
| cell capacity fade | cell voltage | **0.3 of capacity** | 1.90 h | 6 |
| cell self discharge | cell voltage | never | — | 6 |
| thermal sensor drift | module temperature | **5 K/day** | 2.32 h | 6 |
| thermal sensor stuck | module temperature | **frozen** | 1.10 h | 1 |
| coolant degradation | module temperature | **0.9 of conductance** | 8.10 h | 5 |
| contactor resistance | cell voltage | never | — | 5 |
| voltage sense offset | cell voltage | **0.005 V** | 0.65 h | 5 |
| balancing failure | cell voltage | never | — | 3 |

Six of nine, all with no false alarm anywhere in the ninety channels.

## Why the three misses are misses, with numbers

Not tuning. Measured peak |z| on the faulted channel, at the largest severity
tried, against a trip that needs sustained |z| above the slack:

| fault | severity | peak \|z\| | why |
|---|---|---|---|
| cell self discharge | 0.5 A | 2.70 | acts through SOC, which is not measured |
| balancing failure | 1.0 | 2.70 | same path, same few millivolts |
| contactor resistance | 50 Ω | 3.37 | shared over 468 series cells, so common-mode |

The contactor case is the designed blindness rather than a limit of tuning, and
it was checked at all three scopes — cell, module and rack. It trips nothing in
any of them, which is what a sibling residual should do with a fault that moves
every sibling equally.

## The default trip level was calibrated against the wrong thing

It had been set by measuring cross-talk across all 4,680 ground-truth channels,
where the residual genuinely needs a threshold that high to name one cell alone.
A historian records ninety of them. Against the feed the detector actually runs
on, with a single cell at 5× nominal resistance:

| threshold / slack | healthy site | faulted site | caught | latency |
|---|---|---|---|---|
| 100 / 5.0 | 0 of 90 | 0 of 90 | yes | 0.67 h |
| 50 / 3.0 | 0 of 90 | 0 of 90 | yes | 0.50 h |
| 30 / 2.5 | 0 of 90 | 0 of 90 | yes | 0.43 h |
| **20 / 2.0** | **0 of 90** | **0 of 90** | **yes** | **0.37 h** |
| 12 / 1.5 | 0 of 90 | 0 of 90 | yes | 0.32 h |
| 8 / 1.0 | 8 of 90 | 7 of 90 | yes | 0.27 h |

Everything from 100 down to 12 gives the same answer. The strict end bought no
accuracy, paid twenty minutes of latency, and cost three fault kinds that 20/2
catches with no false alarms. The default moved to 20/2 — a factor above the
cliff at 8, not beside it.

## Bugs this found

Four, three of them in the simulator rather than the detector. That is the usual
direction when the instrument is the thing under test.

1. **Instrument faults had no onset.** Sense offset, thermal bias and the frozen
   value were stored as one number per cell, and the telemetry builder applied
   the *final* value to the entire record. A fault beginning ten hours in was
   present in the first sample. Its latency was meaningless and every baseline
   window was calibrated partly on it — which is precisely why `voltage_sense_offset`
   looked undetectable: baseline centering was removing a constant that had been
   there all along. It now has the second-lowest floor in the table.
2. **Thermal drift was scaled by absolute time**, so a sensor that went bad ten
   hours into a run had already drifted ten hours' worth at that instant. It is
   measured from its own onset now.
3. **The stale flag marked a stuck sensor's whole history**, telling a consumer
   the channel was never trustworthy when in fact it went bad at a known time.
   Flagged only while frozen now. (Module temperature is already ~60% stale from
   deadband reporting alone, which is what makes the distinction matter.)
4. **A pre-onset trip counted as a detection.** At the loosest tuning the drive
   profile alone trips channels; one landed on the faulted cell and was reported
   as a catch with a latency of **−7.73 hours**. A negative latency is how it was
   found. It returns no detection now.

## Two claims on the page that were wrong

- **Coolant degradation is not inherently common-mode.** The page said the
  sibling residual was blind to it by construction. Scope decides that, not kind:
  the simulator scales the thermal conductance of whichever cells the fault
  addresses, so one cell losing contact with its cold plate heats relative to its
  siblings and is detected at 0.9 in 8.10 h. The same kind across a module moves
  the module together and is invisible. One fault kind, both answers.
- **A stuck sensor has no severity parameter.** The sweep tried one value and
  that read as thin coverage. It is not: the simulator freezes the reading at
  whatever it held when the fault began, so one run is the entire sweep.

## What the floors are floors *for*

An instrumented cell. The historian samples `CELL000` of each module — ninety
channels standing in for 4,680 cells, one in 52 — so a fault on any of the other
4,590 has no floor at any severity. Temperature is reported per module and never
per cell, so a cell-level thermal fault is visible only through its effect on
that aggregate. Both are modeled rather than assumed away, and neither is a
detector limitation.
