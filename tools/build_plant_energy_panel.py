"""The energy explorer: a loss waterfall by cause, with the design as sliders.

Run with any interpreter that carries ``plat`` - filt's does:

    ~/Documents/repos/profile/filt/.venv/bin/python tools/build_plant_energy_panel.py

Phase 8 of plant's roadmap. The spec asked for sliders over the plant design,
an 8,760-hour energy model re-run in the browser, and losses reported **by
cause rather than as one derate** - and for the browser model to be validated
against the Python, one-sided and stated.

It is stated and it is not one-sided, which is in the output rather than
hidden: the browser model overstates delivered energy by 0.23%, essentially
all of it the converter's DC input current limit, left out rather than
approximated because approximating it came out 233% wrong. See
``tools/plant_energy_crosscheck.py``.

This builder imports no part of ``plant``. The physics is in the JavaScript
engine beside it and the data file; the only Python here is the panel's
layout. That keeps the cross-check the single place the two implementations
are compared.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "maps"
DATA = HERE.parent / "assets" / "plant-energy.json"
ENGINE = HERE / "plant_energy_model.js"
PANEL = HERE / "plant_energy_panel.js"


def _engine_source() -> str:
    """The model with its module exports stripped, since the panel bundle is
    concatenated rather than imported. Stripping here keeps the file a real
    module that the cross-check can import - and a model the check cannot
    import is a model the check cannot verify."""
    return (
        ENGINE.read_text()
        .replace("export function ", "function ")
        .replace("export const ", "const ")
    )


def build(mode: str = "light"):
    import plat

    data = json.loads(DATA.read_text())

    return plat.Panel(
        title="Losses by cause · a plant from its parts",
        subtitle=(
            "A clear-sky year at a southwest site, through the single-diode "
            "model, then through whatever plant you build with the sliders. "
            "Twelve loss terms rather than one derate — because a single "
            "percentage cannot represent transformer no-load loss, which is "
            "paid at night when the quantity it would multiply is zero."
        ),
        mode=mode,
        data=data,
        compute=plat.Compute(
            title="re-run the year",
            button="recompute",
            auto_run=True,
            note=(
                "8,760 hours, recomputed in your browser on every change. The "
                "array's DC output is shipped rather than re-derived — it comes "
                "from the diode model and no slider except the mount changes "
                "it. Everything downstream is live, and is measured against "
                "plant.electrical.simulate across five designs and twelve "
                "terms: transformer no-load agrees exactly, delivered energy to "
                "0.23%."
            ),
            params=[
                plat.Param(
                    "mount", "mount", 1, 0, 1,
                    choices=("fixed tilt, 25°", "single-axis tracking"),
                    hint=(
                        "Tracking buys about 21% more plane-of-array irradiance "
                        "on this site and costs a mechanism that can fail. The "
                        "capacity-credit argument for it is separate and is on "
                        "the page."
                    ),
                ),
                plat.Param(
                    "gcr", "ground cover ratio", 1, 0, 3,
                    choices=("0.25", "0.33", "0.40", "0.50"),
                    hint=(
                        "Tracking only. A tracker backtracks harder when rows "
                        "are closer, so this genuinely changes the irradiance — "
                        "7.3% between 0.25 and 0.50 — rather than only changing "
                        "how much land the plant sits on."
                    ),
                ),
                plat.Param(
                    "dcAcRatio", "DC/AC ratio", 1.30, 1.00, 1.80, 0.05, "",
                    hint=(
                        "The single largest energy decision on the plant. More "
                        "DC buys morning and evening generation and pays for it "
                        "in clipping, which is a choice rather than a fault."
                    ),
                ),
                plat.Param(
                    "poiMw", "POI limit", 15.0, 3.0, 22.0, 0.5, " MW",
                    hint=(
                        "Curtailment is paid for twice: once as the energy, and "
                        "again as the transformer losses the plant incurred "
                        "carrying it before throwing it away."
                    ),
                ),
                plat.Param(
                    "padKva", "pad-mount rating", 0, 0, 2,
                    choices=("2500 kVA", "3000 kVA", "2000 kVA"),
                    hint=(
                        "No-load loss rises with rating and is paid every hour "
                        "of the year; load loss falls with it and is paid only "
                        "when generating. Oversizing trades one for the other."
                    ),
                ),
                plat.Param(
                    "dcWire", "DC conductor", 0, 0, 2,
                    choices=("2 AWG copper", "1/0 AWG copper", "3/0 AWG copper"),
                    hint=(
                        "I²R to the inverter. Bigger wire is a capital cost "
                        "against an energy loss paid for thirty years, and the "
                        "crossover is not where intuition puts it."
                    ),
                ),
            ],
            source=_engine_source() + "\n" + PANEL.read_text(),
        ),
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        path = OUT / f"plant-energy-{mode}.html"
        build(mode).save(str(path))
        print(f"  {path.name}  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
