"""Settled CAISO day-ahead prices, cached once for everything downstream.

Run with arb's interpreter, which has ``mkt`` installed:

    ~/Documents/repos/profile/arb/.venv/bin/python tools/fetch_caiso.py

OASIS caps a request at roughly a month and rate limits on top of that,
so a year arrives in thirteen pieces with a pause between them. The
cache is ``mkt``'s own, under ``~/.cache/mkt``, which means this is slow
exactly once and every later build - figures, the dispatch panel, the
page copy - reads it for free.

Three nodes, chosen to differ rather than to agree:

* ``TH_NP15_GEN-APND`` - the northern hub. Liquid, and the thing a
  capture rate is usually quoted against.
* ``TH_SP15_GEN-APND`` - the southern hub, where the solar is. The
  duck curve is deeper here and negative prices are common.
* ``SLAP_PGEB-APND`` - a PG&E Bay sub-LAP. Carries congestion the hub
  does not, which is what makes basis a measurable quantity.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

# Named for the market rather than the span: it held one year, then two, and
# a file called caiso-year.json holding two is the kind of thing that makes a
# consumer measuring month offsets from January address the wrong January.
OUT = Path(__file__).resolve().parent.parent / "assets" / "caiso-dam.json"

NODES = {
    "NP15": "TH_NP15_GEN-APND",
    "SP15": "TH_SP15_GEN-APND",
    "PGEB": "SLAP_PGEB-APND",
}
# Two years. One is enough to fit on and score; two is what a rolling-origin
# backtest needs before the folds stop overlapping each other's training data,
# and it is the only way to ask whether a model learned the year or the market.
START = datetime(2024, 1, 1, tzinfo=UTC)
END = datetime(2026, 1, 1, tzinfo=UTC)


def main() -> None:
    from mkt import caiso

    out: dict[str, object] = {
        "start": START.isoformat(),
        "end": END.isoformat(),
        "nodes": {},
    }
    for label, node in NODES.items():
        s = caiso.load_lmp(node, START, END, market="DAM")
        cov = s.coverage()
        out["nodes"][label] = {
            "node": node,
            "values": [round(float(v), 2) for v in s.values],
            "coverage": cov,
            "gaps": s.gaps()[:10],
        }
        print(f"  {label:5s} {s.describe().splitlines()[-1]}")
        if cov["missing"]:
            print(f"        {cov['missing']} missing intervals, first gaps: {s.gaps()[:3]}")
        # Same hourly grid for all three nodes, so it is recorded once rather
        # than per node - repeating it would triple the file for nothing.
        out["hours"] = int(s.values.size)


    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    mb = OUT.stat().st_size / 1e6
    print(f"\n  {OUT.name}  {mb:.2f} MB")


if __name__ == "__main__":
    main()
