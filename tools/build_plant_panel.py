"""The coordination explorer: what a plant does to protection already there.

Run with any interpreter that carries ``plat`` - filt's does:

    ~/Documents/repos/profile/filt/.venv/bin/python tools/build_plant_panel.py

Deliberately *not* plant's interpreter. This builder imports no part of
``plant``: the physics is in the JavaScript engine beside it, and the only
Python here is the panel's layout. Keeping it that way is what lets the
cross-check be the single place the two implementations are compared, rather
than having the builder quietly agree with the library by importing it.

The interconnection screens ask whether a plant's fault contribution exceeds a
fraction of the circuit's duty. This panel lets a reader hold a plant far
inside every screen and watch the feeder's protection stop working anyway -
the utility relay desensitized by infeed, and a fuse-saving scheme defeated by
a plant two orders of magnitude below the fault-duty threshold.

The engine re-implements ``plant.sku.protection`` and
``plant.interconnect.coordination`` so the page runs without a server.
``tools/plant_protection_crosscheck.py`` measures the agreement across
twenty-five cases and six quantities: the port matches the library to 1.6e-16,
which is to say it is the same arithmetic.
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "maps"
ENGINE = HERE / "plant_protection_model.js"
PANEL = HERE / "plant_protection_panel.js"


def _engine_source() -> str:
    """The model, with its ES module exports stripped.

    The panel bundle is concatenated rather than imported, so ``export``
    keywords would be a syntax error in that context. Stripping them here
    keeps the model file a real module that the cross-check can import
    directly - which matters, because a model the check cannot import is a
    model the check cannot verify.
    """
    text = ENGINE.read_text()
    return text.replace("export function ", "function ").replace("export const ", "const ")


def build(mode: str = "light"):
    import plat

    return plat.Panel(
        title="A plant that passes every screen · feeder protection",
        subtitle=(
            "A 12.47 kV feeder, 150 MVA at the bus, with an inverter-coupled "
            "plant on it. Every number is recomputed in the browser when you "
            "move a slider. Start at 1 MW: it passes both conventional screens "
            "with its fault contribution at 8% of the threshold, and it still "
            "defeats the fuse-saving scheme on the lateral."
        ),
        mode=mode,
        data={},
        compute=plat.Compute(
            title="run the coordination study",
            button="recompute",
            auto_run=True,
            note=(
                "Infeed by nodal analysis at the plant bus, with the inverter as "
                "the current source it physically is; relay curves by IEEE "
                "C37.112 with the published constants; the fuse as the two curves "
                "it actually has. The same arithmetic the library does offline, "
                "checked against it across twenty-five cases to 1.6e-16."
            ),
            params=[
                plat.Param(
                    "plantMw", "plant rating", 1.0, 0.5, 30.0, 0.5, " MW",
                    hint=(
                        "The penetration screen on this feeder allows 1.2 MW and "
                        "the fault-contribution screen allows far more. Both are "
                        "reported below so you can watch them stay green."
                    ),
                ),
                plat.Param(
                    "position", "plant position", 25.0, 2.0, 95.0, 1.0, "%",
                    hint=(
                        "How far along the feeder the plant connects. The effect "
                        "is largest near the substation, not near the fault, "
                        "which is the result most people get backwards."
                    ),
                ),
                plat.Param(
                    "feederOhm", "feeder impedance", 1.30, 0.2, 4.0, 0.05, " ohm",
                    hint=(
                        "End to end. About 1.3 ohm is 10 km of 500 kcmil "
                        "aluminium. The answer scales with this, which is why the "
                        "library refuses to default it."
                    ),
                ),
                plat.Param(
                    "curve", "relay curve", 1, 0, 2,
                    choices=("moderately inverse", "very inverse", "extremely inverse"),
                    hint=(
                        "IEEE C37.112. These are different curves under names IEC "
                        "60255-151 also uses, and a study that mixes the two "
                        "coordinates on paper and not in the field."
                    ),
                ),
                plat.Param(
                    "pickupA", "relay pickup", 600.0, 200.0, 1200.0, 25.0, " A",
                    hint=(
                        "Set above peak load. Move it close to the fault current "
                        "and watch the same plant cost far more time - the "
                        "milliseconds depend on where on the curve you land."
                    ),
                ),
                plat.Param(
                    "timeDial", "time dial", 1.0, 0.1, 5.0, 0.1, "",
                    hint="Scales the whole curve. Coordination margin buys itself here.",
                ),
                plat.Param(
                    "lateralA", "lateral fault current", 700.0, 300.0, 1500.0, 10.0, " A",
                    hint=(
                        "The fuse-saving question is asked at a lateral fault, not "
                        "at the feeder end. Above about 726 A the fuse beats any "
                        "fast curve and the scheme cannot work regardless."
                    ),
                ),
            ],
            source=_engine_source() + "\n" + PANEL.read_text(),
        ),
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        path = OUT / f"plant-coordination-{mode}.html"
        build(mode).save(str(path))
        print(f"  {path.name}  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
