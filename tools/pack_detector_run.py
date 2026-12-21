"""What the monitoring can and cannot see, per fault kind.

    ~/Documents/repos/profile/pack/.venv/bin/python tools/pack_detector_run.py

For each fault the simulator can inject, sweep severity and record the smallest
one the detector ever catches and how long it takes. An honest monitoring page
states what it misses, and the floor is that statement.

Everything here reads ``result.telemetry`` - the channels a historian actually
records - and never the ground-truth arrays beside it. That distinction decides
the answer for a third of the fault kinds: an instrument fault writes to the
measurement and leaves the truth untouched, so a sweep reading the truth arrays
reports those kinds as undetectable by construction rather than as a result.

Two limits of the telemetry shape the table and are not detector tuning:

* The historian samples ``CELL000`` of each module - 90 channels for 4,680
  cells. Faults are injected on cell 0 so the sweep measures the detector
  rather than the sampling, and the floors below are floors *for an
  instrumented cell*. On any of the other 4,590 there is no floor at all.
* Temperature is reported per module, never per cell. A cell-level thermal
  fault is visible only through its effect on that aggregate, and detections
  are matched at module granularity for those kinds.

There is no state-of-charge channel, because SOC is an estimate rather than a
measurement. The four kinds whose physics lives in SOC are therefore watched in
cell voltage, through the OCV curve, which is how a real BMS would see them.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent.parent / "assets" / "pack-detector.json"

STEPS = 1200
DT_S = 60.0
ONSET_STEP = STEPS // 2
RAMP_S = 1800.0
CELL = 0  # the instrumented one; see the module docstring

# Which measured channel each kind is expected to appear in. Nothing here
# guesses at run time; the mapping is a claim about physics and the sweep
# tests it. Only two measurements exist - voltage per sampled cell and
# temperature per module - so every kind has to land in one of them.
CHANNEL = {
    "cell_resistance_growth": "cell_voltage",
    "cell_capacity_fade": "cell_voltage",
    "cell_self_discharge": "cell_voltage",
    "thermal_sensor_drift": "module_temperature",
    "thermal_sensor_stuck": "module_temperature",
    "coolant_degradation": "module_temperature",
    "contactor_resistance": "cell_voltage",
    "voltage_sense_offset": "cell_voltage",
    "balancing_failure": "cell_voltage",
}

# Trip level and per-step slack, strictest first. The default is the first.
TUNINGS = [(100.0, 5.0), (50.0, 3.0), (20.0, 2.0), (8.0, 1.0)]

SEVERITIES = {
    "cell_resistance_growth": [1.1, 1.25, 1.5, 2.0, 3.0, 5.0, 10.0],
    "cell_capacity_fade": [0.02, 0.05, 0.1, 0.2, 0.3, 0.5],
    "cell_self_discharge": [0.001, 0.005, 0.01, 0.05, 0.1, 0.5],
    "thermal_sensor_drift": [0.1, 0.5, 1.0, 5.0, 10.0, 50.0],
    # Severity is not a parameter for a stuck sensor: the simulator freezes
    # the reading at whatever it held when the fault began, so there is one
    # fault here and sweeping would report the same run six times.
    "thermal_sensor_stuck": [1.0],
    "coolant_degradation": [0.05, 0.1, 0.25, 0.5, 0.9],
    "contactor_resistance": [1.5, 2.0, 5.0, 10.0, 50.0],
    "voltage_sense_offset": [0.001, 0.005, 0.01, 0.05, 0.1],
    "balancing_failure": [0.1, 0.5, 1.0],
}


def main() -> None:
    from pack import Fault, FaultKind, SiteSimulator
    from pack.monitoring import detect

    sim = SiteSimulator()
    power = 400e3 * np.sin(2 * np.pi * np.arange(STEPS) / 240)
    onset_s = ONSET_STEP * DT_S

    print(f"Default site, {STEPS} steps of {DT_S:.0f}s on a drive profile. "
          f"Fault on cell {CELL} of rack 0 module 0 at step {ONSET_STEP}, "
          f"ramping over {RAMP_S:.0f}s. Read from telemetry.")
    print(f"\n{'fault kind':<26s} {'channel':<20s} {'floor':>8s} "
          f"{'latency at floor':>17s} {'false alarms':>13s}")

    rows = []
    for kind in FaultKind:
        name = str(kind.value)
        channel = CHANNEL[name]
        floor = floor_latency = false_at_floor = None
        trace = []
        for sev in SEVERITIES[name]:
            fault = Fault(
                kind=kind, onset_s=onset_s, severity=sev,
                ramp_s=RAMP_S, rack=0, module=0, cell=CELL,
            )
            result = sim.run(power, DT_S, faults=[fault])
            dets = detect(result, signal=channel)

            # Match the faulted object at the granularity its channel is
            # reported at: a cell tag for voltage, a module tag for
            # temperature. Anything else tripping is a false alarm.
            want = f"RACK00.MOD00.CELL{CELL:03d}." if channel == "cell_voltage" \
                else "RACK00.MOD00."
            target = next((d for d in dets if want in d.tag), None)
            others = sum(1 for d in dets if d.detected and (target is None or d.tag != target.tag))
            # A trip on the faulted channel before the fault began is a false
            # alarm that happens to land there, not a catch. Counting it as
            # one reports a negative latency, which is how it was found.
            hit = (
                target is not None
                and target.detected
                and target.time_s >= onset_s
            )
            latency = target.time_s - onset_s if hit else None
            trace.append({
                "severity": float(sev), "detected": bool(hit),
                "latency_s": latency,
                "peak": None if target is None else target.peak,
                "false_alarms": int(others),
            })
            if hit and floor is None:
                floor, floor_latency, false_at_floor = float(sev), latency, others

        rows.append({
            "kind": name, "channel": channel, "floor": floor,
            "latency_at_floor_s": floor_latency,
            "false_alarms_at_floor": false_at_floor,
            "trace": trace,
        })
        floor_s = "never" if floor is None else f"{floor:g}"
        lat_s = "-" if floor_latency is None else f"{floor_latency / 3600:.2f} h"
        fa_s = "-" if false_at_floor is None else str(false_at_floor)
        print(f"{name:<26s} {channel:<20s} {floor_s:>8s} {lat_s:>17s} {fa_s:>13s}")

    never = [r["kind"] for r in rows if r["floor"] is None]
    print(f"\nNo floor at any severity tried: {len(never)} of {len(rows)} kinds")
    for k in never:
        print(f"  {k}")

    # What the default tuning costs. The defaults are the strict end of the
    # trade - they name one channel out of ninety - and some of the misses
    # above are marginal rather than invisible. Loosening the trip level
    # catches them and names more channels, and both halves belong on the
    # page: a floor is a statement about a tuning, not about physics.
    print(f"\n{'fault kind':<26s} {'threshold/drift':>16s} {'caught':>7s} "
          f"{'latency':>9s} {'others tripped':>15s}")
    trade = []
    for name in never:
        channel = CHANNEL[name]
        kind = next(k for k in FaultKind if str(k.value) == name)
        sev = max(SEVERITIES[name])
        fault = Fault(kind=kind, onset_s=onset_s, severity=sev, ramp_s=RAMP_S,
                      rack=0, module=0, cell=CELL)
        result = sim.run(power, DT_S, faults=[fault])
        want = f"RACK00.MOD00.CELL{CELL:03d}." if channel == "cell_voltage" \
            else "RACK00.MOD00."
        for thr, dr in TUNINGS:
            dets = detect(result, signal=channel, threshold=thr, drift=dr)
            tgt = next((d for d in dets if want in d.tag), None)
            others = sum(1 for d in dets if d.detected
                         and (tgt is None or d.tag != tgt.tag))
            hit = tgt is not None and tgt.detected and tgt.time_s >= onset_s
            lat = tgt.time_s - onset_s if hit else None
            trade.append({
                "kind": name, "severity": float(sev), "threshold": thr,
                "drift": dr, "detected": bool(hit), "latency_s": lat,
                "false_alarms": int(others), "channels": len(dets),
            })
            lat_s = "-" if lat is None else f"{lat / 3600:.2f} h"
            print(f"{name:<26s} {f'{thr:g} / {dr:g}':>16s} "
                  f"{('yes' if hit else 'no'):>7s} {lat_s:>9s} "
                  f"{f'{others} of {len(dets)}':>15s}")
        print()

    OUT.write_text(json.dumps(
        {"rows": rows, "trade": trade, "steps": STEPS, "dt_s": DT_S,
         "cell": CELL, "onset_s": onset_s, "ramp_s": RAMP_S,
         "tunings": [{"threshold": t, "drift": d} for t, d in TUNINGS]},
        separators=(",", ":"), default=float))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e3:.1f} kB")


if __name__ == "__main__":
    main()
