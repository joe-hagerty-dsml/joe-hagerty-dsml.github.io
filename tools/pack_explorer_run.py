"""Data for the fault-injection explorer.

    ~/Documents/repos/profile/pack/.venv/bin/python tools/pack_explorer_run.py

What ships is the *standardized residual* for the faulted channel of every
run, not the detection. The residual depends only on the telemetry, so the
browser can run the CUSUM over it at whatever trip level and slack you ask
for and get exactly the answer pack would get offline - which is the point,
because the trip level is the choice the page is about.

False alarms need the other eighty-nine channels, and shipping their residuals
too would be most of a megabyte for a number that is a single count. Instead
the healthy site is run once and each channel's *peak* CUSUM is recorded over
a grid of slack values. A count of channels above the trip level is then a
comparison rather than a simulation, and it is exact: the peak is the only
feature of the statistic the count depends on.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent.parent / "assets" / "pack-explorer.json"

STEPS = 1200
DT_S = 60.0
ONSET_STEP = STEPS // 2
RAMP_S = 1800.0
CELL = 0
BASELINE_FRAC = 0.1

# Slack values the browser can ask for. Fine enough to feel continuous,
# coarse enough that the healthy peaks stay small.
DRIFT_GRID = [round(0.5 + 0.25 * i, 2) for i in range(23)]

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

SEVERITIES = {
    "cell_resistance_growth": [1.1, 1.25, 1.5, 2.0, 3.0, 5.0, 10.0],
    "cell_capacity_fade": [0.02, 0.05, 0.1, 0.2, 0.3, 0.5],
    "cell_self_discharge": [0.001, 0.005, 0.01, 0.05, 0.1, 0.5],
    "thermal_sensor_drift": [0.1, 0.5, 1.0, 5.0, 10.0, 50.0],
    "thermal_sensor_stuck": [1.0],
    "coolant_degradation": [0.05, 0.1, 0.25, 0.5, 0.9],
    "contactor_resistance": [1.5, 2.0, 5.0, 10.0, 50.0],
    "voltage_sense_offset": [0.001, 0.005, 0.01, 0.05, 0.1],
    "balancing_failure": [0.1, 0.5, 1.0],
}

UNIT = {
    "cell_resistance_growth": "x nominal",
    "cell_capacity_fade": "of capacity",
    "cell_self_discharge": "A leakage",
    "thermal_sensor_drift": "K/day",
    "thermal_sensor_stuck": "",
    "coolant_degradation": "of conductance",
    "contactor_resistance": "ohm, shared",
    "voltage_sense_offset": "V",
    "balancing_failure": "of imbalance",
}


def _z(result, signal: str) -> tuple[np.ndarray, list[str]]:
    """The detector's input, exactly as pack.monitoring.detect builds it."""
    from pack.monitoring import hold_last, measured_cells, pack_residual, standardize

    values, tags = measured_cells(result.telemetry, signal)
    values = hold_last(values)
    stop = max(10, int(BASELINE_FRAC * values.shape[0]))
    return standardize(pack_residual(values), axis="cells", baseline=slice(0, stop)), tags


def _peak_cusum(series: np.ndarray, drift: float) -> float:
    """Largest excursion of the two-sided statistic, without resetting.

    filt's cusum resets on every trip because it returns trip indices. The
    peak before any reset is what decides whether a given trip level is ever
    crossed, so this is the quantity a count can be read off.
    """
    pos = neg = 0.0
    peak = 0.0
    for v in series:
        pos = max(0.0, pos + v - drift)
        neg = min(0.0, neg + v + drift)
        peak = max(peak, pos, -neg)
    return peak


def main() -> None:
    from pack import Fault, FaultKind, SiteSimulator

    sim = SiteSimulator()
    # The same four-hour drive profile the severity sweep runs on, so the
    # explorer and the published floor table are the same experiment.
    power = 400e3 * np.sin(2 * np.pi * np.arange(STEPS) / 240)
    onset_s = ONSET_STEP * DT_S
    stop = max(10, int(BASELINE_FRAC * STEPS))

    print("Healthy site, for the false alarm count.")
    healthy = sim.run(power, DT_S, faults=[])
    peaks = {}
    for signal in ("cell_voltage", "module_temperature"):
        z, tags = _z(healthy, signal)
        z = np.nan_to_num(z, nan=0.0)
        # Only the part after the burn-in counts, the same way detect() only
        # accepts trips at or after it.
        rows = []
        for drift in DRIFT_GRID:
            rows.append([
                round(_peak_cusum(z[stop:, c], drift), 2) for c in range(z.shape[1])
            ])
        peaks[signal] = rows
        print(f"  {signal}: {z.shape[1]} channels over {len(DRIFT_GRID)} slack values")

    faults = {}
    for kind in FaultKind:
        name = str(kind.value)
        signal = CHANNEL[name]
        want = f"RACK00.MOD00.CELL{CELL:03d}." if signal == "cell_voltage" else "RACK00.MOD00."
        series = []
        for sev in SEVERITIES[name]:
            fault = Fault(kind=kind, onset_s=onset_s, severity=sev, ramp_s=RAMP_S,
                          rack=0, module=0, cell=CELL)
            result = sim.run(power, DT_S, faults=[fault])
            z, tags = _z(result, signal)
            col = next(i for i, t in enumerate(tags) if want in t)
            series.append([round(float(v), 2) for v in np.nan_to_num(z[:, col], nan=0.0)])
        faults[name] = {
            "signal": signal,
            "unit": UNIT[name],
            "severities": SEVERITIES[name],
            "z": series,
        }
        print(f"  {name:<26s} {len(series)} runs")

    payload = {
        "time_h": [round(i * DT_S / 3600.0, 3) for i in range(STEPS)],
        "onset_h": onset_s / 3600.0,
        "burn_in": stop,
        "drift_grid": DRIFT_GRID,
        "healthy_peaks": peaks,
        "faults": faults,
        "order": [str(k.value) for k in FaultKind],
    }
    OUT.write_text(json.dumps(payload, separators=(",", ":")))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
