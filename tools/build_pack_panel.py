"""The fault-injection explorer: pick a fault, pick a tuning, watch it fire.

Run with pack's interpreter, which carries plat:

    ~/Documents/repos/profile/pack/.venv/bin/python tools/build_pack_panel.py

A monitoring claim is usually a sensitivity and a false alarm rate quoted
separately, which lets each be true at a tuning where the other is not. Here
they are two readouts from the same two controls, so moving the trip level to
catch a smaller fault visibly costs healthy channels in the panel beside it.

The residuals are precomputed by tools/pack_explorer_run.py; everything
downstream of them - the statistic, the trip, the latency, the floor, the
false alarm count - is recomputed in the browser. The engine agrees with pack
exactly across 220 detections, which tools/pack_explorer_crosscheck.py
measures.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "maps"
DATA = HERE.parent / "assets" / "pack-explorer.json"
ENGINE = HERE / "pack_detect_model.js"
PANEL = HERE / "pack_detect_panel.js"

LABELS = {
    "cell_resistance_growth": "cell resistance growth",
    "cell_capacity_fade": "cell capacity fade",
    "cell_self_discharge": "cell self-discharge",
    "thermal_sensor_drift": "thermal sensor drift",
    "thermal_sensor_stuck": "thermal sensor stuck",
    "coolant_degradation": "coolant degradation",
    "contactor_resistance": "contactor resistance",
    "voltage_sense_offset": "voltage sense offset",
    "balancing_failure": "balancing failure",
}


def build(mode: str = "light"):
    import plat

    data = json.loads(DATA.read_text())
    order = data["order"]
    most = max(len(data["faults"][k]["severities"]) for k in order)

    panel = plat.Panel(
        title="What the monitoring can and cannot see",
        subtitle=(
            "Nine fault kinds injected into a 3.7 MWh enclosure, read from the "
            "ninety channels a historian records rather than from the simulator's "
            "ground truth. Pick a fault and a tuning: the statistic, the trip, "
            "the latency and the number of healthy channels it names are all "
            "recomputed in the browser, from the same residuals pack detects on."
        ),
        mode=mode,
        data=data,
        compute=plat.Compute(
            title="inject a fault",
            button="detect",
            auto_run=True,
            note=(
                "A two-sided CUSUM over a cross-sectionally standardized sibling "
                "residual - the same arithmetic pack runs offline, checked against "
                "it across 220 detections with no disagreement at all. The "
                "statistic is a sequential loop, so it ports exactly rather than "
                "approximately."
            ),
            params=[
                plat.Param(
                    "kind", "fault kind", 0, 0, len(order) - 1,
                    choices=tuple(LABELS[k] for k in order),
                    hint=(
                        "Three of these have no floor at any severity. Two act "
                        "through state of charge, which no instrument reports, and "
                        "a contactor is shared across the cells in series behind "
                        "it - so it moves all of them together and a sibling "
                        "residual cannot see it."
                    ),
                ),
                plat.Param(
                    "severity", "severity", 0, 0, most - 1, 1,
                    hint=(
                        "An index over the severities tried for the selected kind, "
                        "because the useful values are decades apart. A stuck "
                        "sensor has exactly one: the simulator freezes the reading "
                        "at whatever it held, so severity is not a parameter."
                    ),
                ),
                plat.Param(
                    "threshold", "trip level", 20.0, 4.0, 120.0, 1.0,
                    hint=(
                        "The statistic accumulates, so this is not a per-sample "
                        "sigma. Everything from 120 down to about 12 names the "
                        "faulted channel and nothing else; below that the drive "
                        "profile alone starts tripping channels."
                    ),
                ),
                plat.Param(
                    "drift", "slack", 2.0, 0.5, 6.0, 0.25,
                    hint=(
                        "Per-step allowance before the statistic starts "
                        "accumulating. Raising it is how a detector ignores a duty "
                        "cycle; raising it too far is how it ignores the fault."
                    ),
                ),
            ],
            source=ENGINE.read_text() + "\n" + PANEL.read_text(),
        ),
    )
    return panel


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        path = OUT / f"pack-faults-{mode}.html"
        build(mode).save(str(path))
        print(f"  {path.name}  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
