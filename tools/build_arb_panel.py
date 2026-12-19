"""The dispatch explorer: a settled year of CAISO, and a battery in it.

Run with arb's interpreter, which carries ``plat`` and ``mkt``:

    ~/Documents/repos/profile/arb/.venv/bin/python tools/build_arb_panel.py

The page is a :class:`plat.Panel` rather than a map, because a dispatch
trace against a price series has no geography in it and shipping a GPU
map engine to draw two lines would be a third of a megabyte spent on
nothing.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "maps"
DATA = HERE.parent / "assets" / "caiso-year.json"
MODEL = HERE / "arb_dispatch_model.js"

MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


YEAR = 2025


def month_starts(start: datetime, year: int = YEAR) -> list[int]:
    """Hour index of each month boundary of ``year``, relative to ``start``.

    Anchored on the asset's own declared start rather than on the year,
    because the two stopped being the same thing. The file grew a second
    year for nodal's backtests, and offsets measured from January 2025
    then addressed January 2024 - so "August" drew August of the wrong
    year, with a page around it still naming 2025. Nothing raised.
    """
    out = []
    for m in range(1, 13):
        out.append(int((datetime(year, m, 1, tzinfo=UTC) - start).total_seconds() // 3600))
    out.append(int((datetime(year + 1, 1, 1, tzinfo=UTC) - start).total_seconds() // 3600))
    if out[0] < 0:
        raise ValueError(f"{DATA.name} starts {start:%Y-%m-%d}, after the start of {year}")
    return out


def build(mode: str = "light"):
    import plat

    raw = json.loads(DATA.read_text())
    order = list(raw["nodes"])
    start = datetime.fromisoformat(raw["start"]).astimezone(UTC)
    bounds = month_starts(start)
    data = {
        "nodes": raw["nodes"],
        "order": order,
        "monthStart": bounds,
        "monthName": MONTHS,
    }
    hours = len(next(iter(raw["nodes"].values()))["values"])
    if bounds[-1] > hours:
        raise ValueError(
            f"{DATA.name} holds {hours} hours from {start:%Y-%m-%d}, which does not "
            f"reach the end of {YEAR} (needs {bounds[-1]})"
        )
    for v in data["nodes"].values():
        v.pop("gaps", None)

    panel = plat.Panel(
        title="CAISO 2025 · what a battery could have earned",
        subtitle=(
            "A settled year of day-ahead prices at three nodes, 8,760 hours "
            "each with no gaps. The dispatch is solved in the browser against "
            "whichever month and machine you choose, and scored against its "
            "own perfect-foresight upper bound - because a revenue number "
            "with no denominator cannot be argued with."
        ),
        mode=mode,
        data=data,
        compute=plat.Compute(
            title="dispatch",
            button="solve the month",
            auto_run=True,
            note=(
                "Dynamic programming over a discretized state of charge, which "
                "is exact on its own grid. The offline library solves the same "
                "problem as a linear program; the two agree to within the "
                "discretization, and that check is what makes this worth "
                "running rather than illustrating."
            ),
            params=[
                plat.Param(
                    "node", "node", 0, 0, 2,
                    choices=tuple(order),
                    hint=(
                        "NP15 is the northern hub, SP15 the southern one where "
                        "the solar is, PGEB a PG&E Bay sub-LAP that carries "
                        "congestion the hubs do not."
                    ),
                ),
                plat.Param(
                    "month", "month", 7, 0, 11,
                    choices=tuple(m[:3] for m in MONTHS),
                    hint="August held the highest price of the year; April the flattest.",
                ),
                plat.Param("power", "power", 25, 5, 100, 5, " MW"),
                plat.Param(
                    "duration", "duration", 4, 1, 8, 1, " h",
                    hint="Energy is power times duration, so this moves both.",
                ),
                plat.Param(
                    "efficiency", "round trip", 86, 70, 98, 1, "%",
                    hint=(
                        "Split evenly between charge and discharge. It is the "
                        "square root that each leg actually sees."
                    ),
                ),
                plat.Param(
                    "cycle_cost", "cycle cost", 5, 0, 40, 1, " $/MWh",
                    hint=(
                        "Charged against energy discharged. At zero the model "
                        "will cycle for a spread of one cent, which is a "
                        "schedule no operator would run."
                    ),
                ),
                plat.Param(
                    "forecast_error", "forecast error", 0, 0, 60, 5, "%",
                    hint=(
                        "Lognormal noise on the price the policy sees, settled "
                        "at the true price. Zero is the oracle, and the capture "
                        "rate is the ratio between them."
                    ),
                ),
                plat.Param(
                    "sweep", "re-solve every duration", 1, 0, 1,
                    choices=("off", "on"),
                    hint=(
                        "Solves the month eight times to price the marginal "
                        "hour of storage. Slower, and it is the number a "
                        "developer actually needs."
                    ),
                ),
            ],
            source=MODEL.read_text(),
        ),
    )
    return panel


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        path = OUT / f"caiso-dispatch-{mode}.html"
        build(mode).save(str(path))
        print(f"  {path.name}  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
