"""The energy model's inputs, exported once so the browser can re-run it.

    ~/Documents/repos/profile/plant/.venv/bin/python tools/plant_energy_run.py

The panel lets a reader move the plant's *design* and watch the loss waterfall
move. What it does not re-derive in the browser is the array's DC output,
which comes from the single-diode model over a weather year and does not
depend on any slider except the mount. So two DC series are shipped, one
fixed-tilt and one single-axis tracking, and everything downstream of them is
recomputed live.

That split is the honest one. The physics that is expensive and settled ships
as data; the design choices that are cheap and contested are what the reader
gets to move. The panel says so rather than implying it re-solves the diode.

What the sliders then change, all of it recomputed in JavaScript:

- **DC/AC ratio** — inverter clipping and the conversion curve it sits on
- **transformer kVA** — no-load loss, which runs whether the plant generates
  or not, against load loss, which scales with the square of loading
- **conductor size** — I squared R on the LV and MV runs
- **POI limit** — curtailment, and how much of it the transformers still pay
  for
- **ground cover ratio** — row-to-row shading, which is the one term that
  reaches back into the DC series

``tools/plant_energy_crosscheck.py`` measures the browser model against
``plant.electrical.simulate`` across a grid of those settings.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "plant-energy.json"
sys.path.insert(0, str(Path.home() / "Documents/repos/profile/plant/tests"))

from plant.convert.single_diode import calcparams_cec, max_power_point  # noqa: E402
from plant.convert.thermal import sapm_cell  # noqa: E402
from plant.resource.site import ArrayGeometry, Site, hourly_index, plane_of_array  # noqa: E402

SITE = Site(
    latitude_deg=35.1,
    longitude_deg=-119.0,
    altitude_m=120.0,
    albedo=0.2,
    name="a representative southwest site",
)

#: Ground cover ratios to ship a series for. A tracker backtracks harder at
#: higher GCR, so the slider genuinely changes the plane-of-array irradiance
#: - 7.3% between 0.25 and 0.50 on this site - rather than only changing how
#: much land the same plant sits on. That is why four series are shipped
#: instead of one with a fudge factor.
GCRS = (0.25, 0.33, 0.40, 0.50)

GEOMETRY = {
    "fixed": ArrayGeometry(kind="fixed", tilt_deg=25.0, azimuth_deg=180.0),
    **{
        f"tracking-{gcr:.2f}": ArrayGeometry(
            kind="single_axis",
            axis_tilt_deg=0.0,
            axis_azimuth_deg=180.0,
            max_angle_deg=60.0,
            backtrack=True,
            gcr=gcr,
        )
        for gcr in GCRS
    },
}


def _baseline(fixture) -> dict:
    """The fixture plant, reduced to what the browser model needs.

    Two quantities are reduced to an equivalent resistance here rather than
    in the browser, because the reduction is exact and doing it once beats
    doing it 8,760 times.

    ``dcOhmPerInverter`` is the library's own ``external_resistance_ohm``:
    the string home runs are in parallel so one string's loop resistance
    appears divided by the string count, while the combiner run carries the
    whole block and appears whole.

    ``mvOhmEquivalent`` is the same idea on the medium-voltage side. Each
    segment of a radial feeder carries only the pads below it, so a segment
    carrying a fraction n/N of the plant contributes R(n/N)^2 to a loss
    written against the *total* plant current. Summed over every segment of
    every feeder it reproduces the per-segment answer exactly, which the
    cross-check confirms to 0.02%.
    """
    from plant.electrical.dc import external_resistance_ohm  # noqa: PLC0415

    plant = fixture.a_plant(poi_limit_mw=100.0)
    pads = [p for f in plant.feeders for n in f.nodes for p in n.pad_mounts]
    pad = pads[0]
    block = pad.blocks[0]

    mv_equivalent = 0.0
    for feeder in plant.feeders:
        nodes = list(feeder.nodes)
        for index, node in enumerate(nodes):
            if node.segment is None:
                continue
            downstream = sum(len(n.pad_mounts) for n in nodes[index:])
            resistance = (
                node.segment.conductor.r_at(50.0) * node.segment.length_m / 1000.0
            )
            mv_equivalent += resistance * (downstream / len(pads)) ** 2

    return {
        "inverterCount": sum(len(p.blocks) for p in pads),
        "dcOhmPerInverter": float(external_resistance_ohm(block, 50.0)),
        "powerFactor": plant.power_factor,
        "lvKv": pad.transformer.secondary_kv,
        "lvOhmPerPad": float(
            pad.lv_conductor.r_at(50.0)
            * pad.lv_length_m
            / 1000.0
            / pad.lv_parallel_sets
        ),
        "padCount": len(pads),
        "mvKv": plant.feeders[0].nominal_kv,
        "mvOhmEquivalent": float(mv_equivalent),
        "gsu": {
            "kva": plant.substation.gsu.kva,
            "no_load_loss_w": plant.substation.gsu.no_load_loss_w,
            "load_loss_w": plant.substation.gsu.load_loss_w,
        },
        "modulesPerInverter": block.string.modules_per_string
        * block.strings_per_block,
        "pad": {
            "kva": pad.transformer.kva,
            "no_load_loss_w": pad.transformer.no_load_loss_w,
            "load_loss_w": pad.transformer.load_loss_w,
        },
    }


def main() -> None:
    import test_electrical as fixture  # noqa: PLC0415

    module = fixture.MODULE
    inverter = fixture.INVERTER
    when = hourly_index(2023)

    payload: dict = {
        "site": {
            "latitude": SITE.latitude_deg,
            "longitude": SITE.longitude_deg,
            "altitude_m": SITE.altitude_m,
            "note": (
                "A clear-sky year rather than a TMY. The panel is about what "
                "the plant design does to the energy, not what the weather "
                "does, and a clear year makes the design terms legible "
                "instead of burying them in cloud."
            ),
        },
        "module": {
            "key": module.key,
            "stc_w": module.stc_w,
            "gamma_pmp": module.gamma_pmp,
        },
        "inverter": {
            "key": inverter.key,
            "paco_w": inverter.paco_w,
            "pdco_w": inverter.pdco_w,
            "vdco_v": inverter.vdco_v,
            "pso_w": inverter.pso_w,
            "c0": inverter.c0,
            "c1": inverter.c1,
            "c2": inverter.c2,
            "c3": inverter.c3,
            "pnt_w": inverter.pnt_w,
            "idc_max_a": inverter.idc_max_a,
            "mppt_low_v": inverter.mppt_low_v,
            "mppt_high_v": inverter.mppt_high_v,
        },
        "gcrs": list(GCRS),
        "design": _baseline(fixture),
        "mounts": {},
    }

    for label, geometry in GEOMETRY.items():
        poa = plane_of_array(when, SITE, geometry)
        cell = sapm_cell(
            poa.poa_global,
            22.0 + 8.0 * poa.poa_global / 1000.0,
            2.0,
            mount="open_rack_glass_polymer",
        )
        params = calcparams_cec(module, poa.poa_global, cell)
        _, _, p_mp = max_power_point(params)
        p_mp = np.where(poa.poa_global > 1.0, p_mp, 0.0)

        payload["mounts"][label] = {
            "poa_kwh_m2": round(float(np.sum(poa.poa_global)) / 1000.0, 2),
            # Cell temperature is deliberately not shipped. It is already
            # inside dc_w_per_module through the diode model, and sending it
            # as well would double the payload to let the browser recompute
            # something it cannot improve on.
            "dc_w_per_module": [round(float(v), 3) for v in p_mp],
            "mean_cell_c": round(float(np.mean(cell[poa.poa_global > 1.0])), 2),
            "mean_tilt_deg": round(float(np.mean(poa.surface_tilt_deg)), 2),
            "backtracking_hours": int(np.sum(poa.tracker_backtracking))
            if poa.tracker_backtracking is not None
            else 0,
            "gcr": geometry.gcr if geometry.kind == "single_axis" else None,
        }
        print(
            f"  {label:9} POA {np.sum(poa.poa_global) / 1000:8.1f} kWh/m2, "
            f"DC {np.sum(p_mp) / module.stc_w:7.1f} kWh/kWp"
        )

    OUT.write_text(json.dumps(payload, separators=(",", ":")))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e3:.1f} kB")


if __name__ == "__main__":
    main()
