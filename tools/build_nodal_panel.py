"""The evaluation explorer: two settled years of CAISO, scored in the browser.

Run with nodal's interpreter, which carries ``plat``:

    ~/Documents/repos/profile/nodal/.venv/bin/python tools/build_nodal_panel.py

A :class:`plat.Panel` rather than a map, because a score against a price
series has no geography in it.

The engine is a re-implementation of nodal's models and filt's scores, which
is a liability and is treated as one: ``tools/nodal_crosscheck.py`` scores the
same folds both ways and the agreement is published rather than assumed. The
profile and the point forecasts agree exactly, the fitted jump parameters to
1e-14, and the stochastic scores to inside the span Python's own seeds produce.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "maps"
DATA = HERE.parent / "assets" / "caiso-year.json"
ENGINE = HERE / "nodal_eval_model.js"
PANEL = HERE / "nodal_eval_panel.js"

MODELS = ("naive", "profile", "jump", "jump_raw", "leak")
MODEL_LABELS = (
    "seasonal naive",
    "hour-of-week",
    "jump diffusion",
    "jump, no deseasonalizing",
    "jump, leaking",
)


def build(mode: str = "light"):
    import plat

    raw = json.loads(DATA.read_text())
    start = datetime.fromisoformat(raw["start"]).replace(tzinfo=UTC)
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    data = {
        "nodes": {k: {"node": v["node"], "values": v["values"]} for k, v in raw["nodes"].items()},
        "order": list(raw["nodes"]),
        "models": list(MODELS),
        "startHour": int((start - epoch).total_seconds() // 3600),
    }

    panel = plat.Panel(
        title="CAISO day-ahead · what a forecast is actually worth",
        subtitle=(
            "Two settled years at three nodes, 17,544 hours each with no "
            "gaps, backtested through the same rolling-origin harness the "
            "library uses and scored with proper rules. The ranking reverses "
            "depending on which hours you ask about, which is the thing a "
            "single skill number cannot tell you."
        ),
        mode=mode,
        data=data,
        compute=plat.Compute(
            title="backtest",
            button="run the backtest",
            auto_run=True,
            note=(
                "Fitted and scored in the browser, fold by fold. Nothing is "
                "precomputed: change the training length and every parameter "
                "is re-estimated on the window you chose."
            ),
            params=[
                plat.Param(
                    "node", "node", 0, 0, 2,
                    choices=tuple(data["order"]),
                    hint=(
                        "NP15 is the northern hub, SP15 the southern one where "
                        "the solar is, PGEB a PG&E Bay sub-LAP."
                    ),
                ),
                plat.Param(
                    "model", "model", 2, 0, 4,
                    choices=MODEL_LABELS,
                    hint=(
                        "Seasonal naive wins the headline at every node and "
                        "loses the top 1% of hours at every node."
                    ),
                ),
                plat.Param(
                    "horizon", "horizon", 24, 1, 48, 1, " h",
                    hint="Twenty-four is the day-ahead market's own horizon.",
                ),
                plat.Param(
                    "train", "training window", 90, 14, 365, 7, " d",
                    hint=(
                        "The minimum before the first fold. The window expands "
                        "from there, so later folds see more."
                    ),
                ),
                plat.Param(
                    "step", "fold spacing", 24, 24, 168, 24, " h",
                    hint=(
                        "Twenty-four gives non-overlapping daily folds and about "
                        "640 of them over two years."
                    ),
                ),
                plat.Param(
                    "embargo", "embargo", 0, 0, 48, 6, " h",
                    hint=(
                        "Hours discarded between training and test. It blunts "
                        "leakage through a slow-moving feature, and it cannot "
                        "touch a feature that reads the test window directly."
                    ),
                ),
                plat.Param(
                    "scenarios", "scenarios", 100, 20, 400, 20,
                    hint=(
                        "CRPS falls as the ensemble grows and converges from "
                        "above, so comparing two models at different sizes "
                        "flatters the larger one."
                    ),
                ),
                plat.Param(
                    "threshold", "jump threshold", 3.0, 2.0, 6.0, 0.5, " sd",
                    hint=(
                        "Robust standard deviations a one-step change must "
                        "exceed to count as a jump. Lower absorbs ordinary "
                        "volatility into the jump component."
                    ),
                ),
                plat.Param(
                    "refresh", "re-anchor the leak every", 24, 1, 24, 1, " h",
                    hint=(
                        "Only read by the leaking model. At 24 it never looks "
                        "inside a day-ahead window and the forecast is honest."
                    ),
                ),
                plat.Param(
                    "seed", "seed", 3, 1, 50, 1,
                    hint=(
                        "The stochastic models draw paths. Move it to see how "
                        "much of a difference between two models is sampling."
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
        path = OUT / f"nodal-evaluation-{mode}.html"
        build(mode).save(str(path))
        print(f"  {path.name}  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
