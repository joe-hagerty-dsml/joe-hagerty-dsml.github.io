"""Does the browser engine agree with the library?

    ~/Documents/repos/profile/plant/.venv/bin/python \
        tools/plant_protection_crosscheck.py

The panel re-implements plant.sku.protection and
plant.interconnect.coordination in JavaScript so the page runs without a
server. That is a second implementation of the physics, and a second
implementation that is not checked is a liability rather than a feature: it
drifts, and the page keeps rendering.

So both are run over the same grid and the worst relative difference is
reported. Node is required; if it is absent the check says so and exits
non-zero rather than passing quietly.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODEL = HERE / "plant_protection_model.js"

VOLTAGE_KV = 12.47
FAULT_MVA = 150.0
FEEDER_OHM = 1.30
PICKUP_A = 600.0
TIME_DIAL = 1.0
LIMIT_PU = 1.2

GRID = [
    {"plantMw": mw, "poiPositionPu": pos}
    for mw in (1.0, 2.0, 5.0, 10.0, 20.0)
    for pos in (0.1, 0.25, 0.5, 0.75, 0.9)
]


def _javascript() -> list[dict]:
    node = shutil.which("node") or shutil.which("nodejs")
    if node is None:
        print("node not found; cannot verify the browser engine", file=sys.stderr)
        raise SystemExit(2)

    script = f"""
import {{ infeed, relayTime, fuseMinMelt, FUSE_100K, fuseSavingCrossoverA }}
  from {json.dumps(str(MODEL))};
const grid = {json.dumps(GRID)};
const out = grid.map((g) => {{
  const r = infeed({{
    voltageKv: {VOLTAGE_KV}, faultMva: {FAULT_MVA}, feederOhm: {FEEDER_OHM},
    poiPositionPu: g.poiPositionPu, faultDistancePu: 1.0,
    plantMw: g.plantMw, limitPu: {LIMIT_PU},
    curve: "very_inverse", pickupA: {PICKUP_A}, timeDial: {TIME_DIAL},
  }});
  return {{
    relayKa: r.relayKa, totalKa: r.totalKa, plantKa: r.plantKa,
    baselineS: r.baselineS, relayS: r.relayS, extraS: r.extraS,
  }};
}});
const extras = {{
  relay5x: relayTime("very_inverse", {PICKUP_A}, {TIME_DIAL}, 5 * {PICKUP_A}),
  melt1kA: fuseMinMelt(FUSE_100K, 1000.0),
  crossover: fuseSavingCrossoverA(FUSE_100K, 0.05),
}};
console.log(JSON.stringify({{ out, extras }}));
"""
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        raise SystemExit(result.returncode)
    return json.loads(result.stdout)


def _python() -> list[dict]:
    from plant.interconnect.coordination import infeed_effect
    from plant.interconnect.fault import PointOfInterconnection, contribution
    from plant.sku.protection import CurveShape, CurveStandard, TimeCurrentCurve
    from plant.tech.registry import build

    poi = PointOfInterconnection(
        voltage_kv=VOLTAGE_KV, utility_fault_mva=FAULT_MVA, x_over_r=4.0,
        line_section_peak_mw=8.0, line_section_minimum_mw=2.0,
    )
    relay = TimeCurrentCurve(
        standard=CurveStandard.IEEE, shape=CurveShape.VERY_INVERSE,
        pickup_a=PICKUP_A, time_dial=TIME_DIAL, label="utility feeder 51",
    )
    rows = []
    for case in GRID:
        tech = build(
            "bess_lfp", label="x",
            power_w=case["plantMw"] * 1e6, energy_wh=case["plantMw"] * 4e6,
        )
        effect = infeed_effect(
            poi,
            [contribution(tech, voltage_kv=VOLTAGE_KV, current_limit_pu=LIMIT_PU)],
            relay,
            feeder_ohm=FEEDER_OHM,
            poi_position_pu=case["poiPositionPu"],
        )
        rows.append({
            "relayKa": effect.utility_seen_ka,
            "totalKa": effect.total_fault_ka,
            "plantKa": effect.plant_ka,
            "baselineS": effect.baseline_time_s,
            "relayS": effect.utility_time_s,
            "extraS": effect.extra_time_s,
        })

    from plant.sku import FUSES
    fuse = FUSES["fuse-100k-15kv"].curve()
    extras = {
        "relay5x": float(relay.operating_time_s(np.asarray(5 * PICKUP_A))),
        "melt1kA": float(fuse.min_melt_s(np.asarray(1000.0))),
        "crossover": float(
            (fuse.min_melt_coefficient / (0.05 + 0.2)) ** (1.0 / fuse.min_melt_exponent)
        ),
    }
    return rows, extras


def main() -> None:
    js = _javascript()
    py_rows, py_extras = _python()

    print(f"{len(GRID)} cases, six quantities each, plus three spot checks")
    print()
    print(f"  {'quantity':<12} {'worst relative difference':>26}")
    print("  " + "-" * 40)

    worst_overall = 0.0
    for key in ("relayKa", "totalKa", "plantKa", "baselineS", "relayS", "extraS"):
        worst = 0.0
        for a, b in zip(js["out"], py_rows, strict=True):
            denominator = max(abs(b[key]), 1e-12)
            worst = max(worst, abs(a[key] - b[key]) / denominator)
        worst_overall = max(worst_overall, worst)
        print(f"  {key:<12} {worst:>26.3e}")

    for key, value in py_extras.items():
        difference = abs(js["extras"][key] - value) / max(abs(value), 1e-12)
        worst_overall = max(worst_overall, difference)
        print(f"  {key:<12} {difference:>26.3e}")

    print()
    if worst_overall < 1e-12:
        print(f"Agreement to {worst_overall:.1e}: the port is the same arithmetic.")
    else:
        print(f"WORST DISAGREEMENT {worst_overall:.3e} - the port has drifted.")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
