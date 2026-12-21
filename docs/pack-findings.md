# pack — measured findings

Tested against the **Oxford Battery Degradation Dataset 1**: eight Kokam
SLPB533459H4 740 mAh pouch cells, cycled at 40 °C on an Artemis urban drive
profile, characterised every 100 cycles to end of life. Published by the Howey
group at the University of Oxford under the Open Database License.

Reproduce with `tools/pack_oxford_run.py`.

## The cells

| cell | characterisations | last cycle | retention | fit RMSE |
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

So two of the things the plan wanted from pack are not available here:

- **A severity floor per fault type** needs a detector, and `pack/monitoring`
  is an empty directory. The fault kinds exist in the simulator; nothing
  consumes them yet.
- **Fault injection into real telemetry** needs telemetry at a cadence this
  archive does not publish. It gives characterisation sweeps every 100 cycles,
  not a continuous operating record, so there is no residual series to inject
  into.

Both are real work rather than missing data, and neither is claimed on the page.
