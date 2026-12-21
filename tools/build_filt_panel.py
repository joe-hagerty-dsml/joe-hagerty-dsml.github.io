"""The tail playground: extreme value fitting with the threshold as a slider.

Run with filt's interpreter, which carries ``plat``:

    ~/Documents/repos/profile/filt/.venv/bin/python tools/build_filt_panel.py

The threshold choice is the central practical difficulty in extreme value
theory and is almost always demonstrated on simulated data, where the right
answer is known and the figure's job is to show the estimator finding it. Here
it is a slider over two settled years of CAISO day-ahead prices, there is no
right answer to find, and what moves with it is the shape parameter, both of
its confidence intervals, the return level somebody would quote, and the
diagnostic that is supposed to justify the choice in the first place.

The engine re-implements filt's generalized Pareto fit so the page can run
without a server. ``tools/filt_evt_crosscheck.py`` measures the agreement
across twelve fits: the likelihood matches to 6e-16, the fitted parameters to
1e-05, and the profile interval endpoints to 1e-05.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "maps"
DATA = HERE.parent / "assets" / "caiso-dam.json"
ENGINE = HERE / "filt_evt_model.js"
PANEL = HERE / "filt_evt_panel.js"

LABELS = {"NP15": "NP15 hub", "SP15": "SP15 hub", "PGEB": "PG&E Bay sub-LAP"}


def build(mode: str = "light"):
    import plat

    raw = json.loads(DATA.read_text())
    order = list(raw["nodes"])
    data = {
        "nodes": {k: {"node": v["node"], "values": v["values"]} for k, v in raw["nodes"].items()},
        "order": order,
    }

    panel = plat.Panel(
        title="The threshold is the model · CAISO price tails",
        subtitle=(
            "Two settled years of day-ahead prices at three nodes. Fitting a "
            "generalized Pareto distribution to the exceedances needs a "
            "threshold, nobody can tell you which one, and the ten-year return "
            "level moves by a factor of twenty-eight across the defensible "
            "range. Every number here is refitted in the browser when you move "
            "the slider."
        ),
        mode=mode,
        data=data,
        compute=plat.Compute(
            title="fit the tail",
            button="refit",
            auto_run=True,
            note=(
                "Maximum likelihood with the scale profiled out of the search, "
                "then the interval read off the likelihood ratio. The same "
                "arithmetic filt does offline, checked against it across twelve "
                "fits: the likelihood agrees to 6e-16 and the interval endpoints "
                "to 1e-05."
            ),
            params=[
                plat.Param(
                    "node", "node", 0, 0, 2,
                    choices=tuple(LABELS[k] for k in order),
                    hint=(
                        "SP15 is the solar hub and spends a quarter of the year "
                        "below zero; PG&E Bay carries congestion the hubs do not."
                    ),
                ),
                plat.Param(
                    "threshold", "threshold percentile", 98.0, 90.0, 99.5, 0.5, "th",
                    hint=(
                        "Too low and the Pareto approximation does not hold; too "
                        "high and there is nothing left to fit. There is no "
                        "procedure that picks it for you, which is the point of "
                        "this page."
                    ),
                ),
                plat.Param(
                    "level", "interval level", 1, 0, 1,
                    choices=("90%", "95%"),
                    hint=(
                        "Both intervals are computed at whichever you choose, so "
                        "the comparison between them is like for like."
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
        path = OUT / f"caiso-tails-{mode}.html"
        build(mode).save(str(path))
        print(f"  {path.name}  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
