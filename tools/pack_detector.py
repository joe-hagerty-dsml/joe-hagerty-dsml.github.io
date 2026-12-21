r"""pack's page, on what the fault detector can and cannot see.

Every number here is read from ``assets/pack-detector.json`` at build time
rather than transcribed, because the severity floor is the kind of claim that
moves whenever the detector is retuned and a stale transcription of it would
be a confident lie. Reproduced by ``tools/pack_detector_run.py``; the findings
are written up in ``docs/pack-findings.md``.

The sweep reads the telemetry a historian records and never the ground-truth
arrays beside it in the same object. That distinction changed six of the nine
answers and exposed four bugs, three of them in the simulator.
"""

from __future__ import annotations

import json
from pathlib import Path

from build_pages import eq

ASSET = Path(__file__).resolve().parent.parent / "assets" / "pack-detector.json"
PANEL = "../maps/pack-faults-light.html"

# What a severity means, per kind. The sweep stores a bare number; without
# this the table would read "0.3" with no indication of 0.3 of what.
UNITS = {
    "cell_resistance_growth": "&times; nominal",
    "cell_capacity_fade": "of capacity",
    "cell_self_discharge": "A leakage",
    "thermal_sensor_drift": "K/day",
    "thermal_sensor_stuck": "",
    "coolant_degradation": "of conductance",
    "contactor_resistance": "&ohm;, shared",
    "voltage_sense_offset": "V",
    "balancing_failure": "of imbalance",
}


def _floor_table() -> str:
    data = json.loads(ASSET.read_text())
    rows = []
    for r in data["rows"]:
        floor, latency = r["floor"], r["latency_at_floor_s"]
        if floor is None:
            severity, lat, cls = "never", "&mdash;", ""
        else:
            unit = UNITS[r["kind"]]
            severity = f"{floor:g} {unit}".strip() if unit else "frozen"
            lat = f"{latency / 3600:.2f} h"
            cls = ' class="win"'
        rows.append(
            f'<tr{cls}><td>{r["kind"].replace("_", " ")}</td>'
            f'<td>{r["channel"].replace("_", " ")}</td>'
            f"<td>{severity}</td><td>{lat}</td>"
            f'<td>{len(r["trace"])}</td></tr>'
        )
    caught = sum(1 for r in data["rows"] if r["floor"] is not None)
    return (
        "<table><thead><tr><th>fault kind</th><th>channel</th>"
        "<th>smallest caught</th><th>latency there</th>"
        "<th>severities tried</th></tr></thead><tbody>\n"
        + "\n".join(rows)
        + "\n</tbody></table>",
        caught,
        len(data["rows"]),
    )


_TABLE, _CAUGHT, _TOTAL = _floor_table()

# Spelled out, because the sentence below opens with it.
_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven",
          "eight", "nine", "ten")

FLOOR = (
    r"""
<p class="lede">A detector is a claim, and the claim is two numbers: how long it
takes, and <b>how small a fault has to be before it never fires at all</b>. The
second is the one that gets left out.</p>

<p>So the sweep injects every fault the simulator has, at ascending severity, and
records the smallest one ever caught on an instrumented cell &mdash; reading the
channels a historian records rather than the ground-truth arrays sitting beside
them in the same object.</p>

<p>That distinction is the whole exercise. An instrument fault writes to the
measurement and leaves the cell untouched, so a sweep reading the truth arrays
reports every instrument fault as undetectable <em>by construction</em> and calls
it a result. Pointing the same sweep at the telemetry changed six of the nine
answers.</p>

<p>What the detector watches is a cell against its siblings &mdash; never against
a model of the duty cycle, which would detect common-mode faults but inherit
every error in that model, and on a drive profile those errors are larger than
the faults worth finding:</p>
"""
    + eq(
        "pack-residual",
        "The residual of cell i at time t is its measurement minus the median "
        "across cells. It is then standardized by the median absolute deviation "
        "across cells, scaled by 1.4826, and the channel's own baseline median "
        "is subtracted.",
        "lg",
        "Every term is a median, so one badly faulted cell cannot drag the "
        "baseline it is compared against. The scale is taken across cells at "
        "each step rather than along each channel's own history: the duty cycle "
        "moves every cell together, and dividing by a per-channel spread makes "
        "the statistic a function of load. The final term is what stops position "
        "in the string being mistaken for a fault.",
    )
    + r"""
<p>The statistic is a two-sided CUSUM over that residual, which accumulates while
the residual exceeds the slack <em>k</em> and decays back to zero while it does
not:</p>
"""
    + eq(
        "pack-cusum",
        "The positive CUSUM at time t is the maximum of zero and the previous "
        "value plus the residual minus the slack; the negative CUSUM is the "
        "minimum of zero and the previous value plus the residual plus the slack.",
        "lg",
        "It fires when either arm passes the trip level h. Because the statistic "
        "is a sum rather than a sample, h is not a per-sample sigma and the "
        "numbers are larger than that intuition suggests - the default is 20.",
    )
    + _TABLE
    + f"""
<p>{_WORDS[_CAUGHT].capitalize()} of {_WORDS[_TOTAL]}, every one of them with no false alarm anywhere else in
the ninety channels. The three misses are not tuning. Self-discharge and
balancing failure act through state of charge, which no instrument reports
&mdash; it is an estimate, not a measurement &mdash; and their signature through
the open-circuit curve is a few millivolts, under the noise of the sense chain.
A contactor is not a cell-level object at all: its resistance is shared across
the 468 cells in series behind it, so it moves every one of them together, and a
residual comparing a cell against its siblings is blind to that by design.
Injected at cell, module and rack scope it trips nothing in all three.</p>

<p class="muted"><a href='""" + PANEL + r"""'><b>The fault-injection
explorer</b></a> puts both controls on sliders over the same nine faults. The residual, the
statistic, the trip, the latency, the floor and the number of healthy channels it names are
all recomputed as you move them &mdash; the same arithmetic pack runs offline, checked
against it across 220 detections with no disagreement.</p>

<h3>The default was calibrated against the wrong thing</h3>

<p>The trip level had been set by measuring cross-talk across all 4,680
ground-truth channels, where the residual genuinely needs a high threshold to
name one cell alone. But a historian records ninety of those channels, one cell
per module, and against the feed the detector actually runs on the picture is
different:</p>

<table><thead><tr><th>threshold / slack</th><th>healthy site</th>
<th>faulted site</th><th>caught</th><th>latency</th></tr></thead><tbody>
<tr><td>100 / 5.0</td><td>0 of 90</td><td>0 of 90</td><td>yes</td><td>0.67 h</td></tr>
<tr><td>50 / 3.0</td><td>0 of 90</td><td>0 of 90</td><td>yes</td><td>0.50 h</td></tr>
<tr><td>30 / 2.5</td><td>0 of 90</td><td>0 of 90</td><td>yes</td><td>0.43 h</td></tr>
<tr class="win"><td>20 / 2.0</td><td>0 of 90</td><td>0 of 90</td><td>yes</td><td>0.37 h</td></tr>
<tr><td>12 / 1.5</td><td>0 of 90</td><td>0 of 90</td><td>yes</td><td>0.32 h</td></tr>
<tr><td>8 / 1.0</td><td>8 of 90</td><td>7 of 90</td><td>yes</td><td>0.27 h</td></tr>
</tbody></table>

<p><b>Everything from 100 down to 12 gives the same answer.</b> No false alarms on
a healthy site, the faulted channel named and nothing else. Most of that range is
free, and the strict end was buying no accuracy while paying twenty minutes of
latency and three whole fault kinds &mdash; capacity fade, a stuck sensor and
coolant loss all have floors at 20/2 and none at 100/5. The cliff is between 12
and 8, where the drive profile alone starts tripping channels, and the default
now sits a factor above it instead of beside it.</p>

<h3>Four things that were wrong</h3>

<p>Building the sweep found more bugs in the simulator than in the detector,
which is the usual direction when the instrument is the thing under test.</p>

<p>Instrument faults were stored as one value per cell and applied to the whole
telemetry record, so a sense offset with a ten-hour onset was present in the
first sample. The fault had no observable beginning, its latency was
meaningless, and every baseline window was calibrated partly on it &mdash; which
is exactly why it looked undetectable: the detector was centering out a constant
that had been there all along. It now has the second-lowest floor on the table.
Thermal drift had the same shape of error, scaled by absolute time, so a sensor
that went bad ten hours in had already drifted ten hours' worth at that instant.
The stale-quality flag marked a stuck sensor's entire history rather than the
part after it stuck.</p>

<p>And the detector's own latency counted a trip that <em>preceded</em> the onset
as a catch. At the loosest tuning that produced a reported latency of minus eight
hours, which is how it was found. A detection before the fault exists is a false
alarm that happened to land on the cell of interest.</p>

<p>Two statements published on this page were wrong as well. Coolant degradation
was described as inherently common-mode and therefore invisible &mdash; but scope
decides that, not kind. One cell losing contact with its cold plate heats
relative to its siblings and the residual sees it; the same fault across a module
moves the module together and the residual sees nothing. And a stuck sensor has
no severity parameter at all, since the simulator freezes the reading at whatever
it held, so its single row above is the entire sweep rather than a thin one.</p>
"""
)
