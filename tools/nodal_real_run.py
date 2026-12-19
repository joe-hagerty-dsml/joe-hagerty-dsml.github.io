"""The leaderboard on two settled years of CAISO, at three nodes.

Every model on identical folds, ranked by CRPS, with coverage reported beside
the ranking because a score and a calibration are different questions.

    ~/Documents/repos/profile/nodal/.venv/bin/python tools/nodal_real_run.py

Writes ``assets/nodal-leaderboard.json`` for the page to read.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ASSET = HERE.parent / "assets" / "caiso-year.json"
OUT = HERE.parent / "assets" / "nodal-leaderboard.json"

HORIZON = 24
INITIAL = 24 * 90  # a quarter of training before the first fold
SCENARIOS = 200

# Weekly rather than daily folds, and the reason is the regime model.
#
# Measured at the full two-year window: seasonal naive and the jump diffusion
# fit in 0.01 s, the regime switcher in 7.85 s - eight hundred times more,
# because EM refits a hidden Markov model from scratch on an expanding window,
# so the cost grows with the series. Daily folds would be 641 of them and about
# two hours of wall clock, nearly all of it re-deriving the same two states.
#
# Weekly folds keep every model on identical folds, which is the only thing
# that makes a leaderboard a comparison. 92 folds and 2,208 scored hours per
# model per node is enough for a ranking. The evaluation panel runs daily
# folds, where the regime model is not in the field.
STEP = 168


def _models():
    from nodal import MeanRevertingJumpDiffusion, RegimeSwitchingAR, SeasonalNaive

    return {
        "seasonal naive": SeasonalNaive(season=168),
        "jump diffusion": MeanRevertingJumpDiffusion(seasonal=True),
        "jump diffusion, pre-0.3 fit": MeanRevertingJumpDiffusion(
            seasonal=True, drop_reversions=True
        ),
        "jump diffusion, no deseasonalizing": MeanRevertingJumpDiffusion(seasonal=False),
        "regime switching": RegimeSwitchingAR(),
    }


def main() -> None:
    from nodal import RollingOrigin, run_leaderboard
    from nodal.leaderboard import nominal_coverage_gap

    payload = json.loads(ASSET.read_text())
    start = np.datetime64(payload["start"][:13], "h")
    out: dict[str, object] = {
        "horizon": HORIZON, "initial": INITIAL, "step": STEP, "nodes": {},
    }

    splitter = RollingOrigin(horizon=HORIZON, initial=INITIAL, step=STEP)
    for label, node in payload["nodes"].items():
        values = np.array(node["values"], dtype=float)
        index = start + np.arange(values.size) * np.timedelta64(1, "h")
        print(f"\n{'=' * 72}\n{label}  ({node['node']})  {values.size} hours, "
              f"{splitter.n_folds(values.size)} folds\n{'=' * 72}")
        # Serial. The parallel path hung here: a forkserver pool that started
        # its server, never asked it to fork, and sat in an untimed wait with
        # one second of CPU after thirteen minutes. Two runs behaved the same
        # way, while a pool started from the figure script in the same
        # interpreter worked - so it is a condition of this process rather
        # than of the library, and not one worth chasing to run a leaderboard.
        #
        # Worth recording either way: map_solves falls back to serial on
        # BrokenExecutor, RuntimeError, ImportError and AttributeError, and a
        # pool that hangs raises none of them. A fallback that covers every
        # failure except silence is the one a long run meets.
        board = run_leaderboard(
            values, index, _models(), splitter,
            n_scenarios=SCENARIOS, reference="seasonal naive", n_jobs=1,
        )
        print(board.table())
        gaps = nominal_coverage_gap(board)
        rows = []
        for entry in board.ranked():
            rows.append({
                "name": entry.name,
                "crps": entry.crps,
                "pinball_10": entry.pinball_10,
                "pinball_90": entry.pinball_90,
                "coverage_80": entry.coverage_80,
                "n_folds": entry.n_folds,
                "skill": board.skill(entry),
                "coverage_gap": gaps.get(entry.name),
            })
        failed = [
            {"name": e.name, "failed": e.failed} for e in board.entries if not e.ok
        ]
        if failed:
            print("  failures:")
            for f in failed:
                print(f"    {f['name']}: {f['failed']}")
        out["nodes"][label] = {"node": node["node"], "ranked": rows, "failed": failed}

    OUT.write_text(json.dumps(out, separators=(",", ":"), default=float))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e3:.1f} kB")


if __name__ == "__main__":
    main()
