"""CAISO's own renewable forecast, and its own verification.

Run with firm's interpreter, which carries ``mkt``:

    ~/Documents/repos/profile/firm/.venv/bin/python tools/fetch_caiso_renewables.py

Two views of the same twelve months, from one endpoint family:

* ``DAM``    - the day-ahead forecast the market actually cleared against.
* ``ACTUAL`` - metered output after the fact.

That pairing is the whole reason this is worth fetching. A hierarchical
reconciliation study normally has to invent its own base forecasts, which means
the result is partly a statement about the inventor's modelling. Here the base
forecasts are CAISO's operational ones and the verification is CAISO's own
metering, so reconciliation is measured against a number somebody was paid to
get right.

Six series per view - three trading hubs by two resource types - and they are a
genuine three-level hierarchy: zone-fuel sums to zone, zone sums to the ISO.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "caiso-renewables.json"

START = datetime(2025, 1, 1, tzinfo=UTC)
END = datetime(2026, 1, 1, tzinfo=UTC)
VIEWS = ("DAM", "ACTUAL")


def main() -> None:
    import numpy as np
    from mkt import caiso

    payload: dict[str, object] = {
        "start": START.isoformat(),
        "end": END.isoformat(),
        "views": {},
    }
    for view in VIEWS:
        print(f"\n{view}")
        series = caiso.load_renewables(START, END, market=view)
        block: dict[str, object] = {}
        for name, s in series.items():
            values = np.asarray(s.values, dtype=float)
            cov = s.coverage()
            # Timestamps, not just values. The DAM view publishes fewer
            # intervals than the year contains - mkt reports the shortfall
            # rather than padding it - so the two views cannot be aligned by
            # position. Comparing a forecast to the wrong hour is the kind of
            # error that produces a plausible number and no warning.
            block[name] = {
                "hours": [
                    int(t.astype("datetime64[h]").astype("int64")) for t in s.timestamps
                ],
                "values": [None if np.isnan(v) else round(float(v), 1) for v in values],
                "coverage": cov,
            }
            finite = values[np.isfinite(values)]
            print(
                f"  {name:12s} n={values.size:5d} coverage={cov['coverage']:7.2%} "
                f"mean={finite.mean():8.1f} max={finite.max():8.1f} MW"
            )
        payload["views"][view] = block

    # The hierarchy is a property of the data rather than of the consumer, so
    # it is recorded beside it: anything reading this file gets the same
    # structure without re-deriving it from the key names.
    hubs = sorted({k.split("_")[0] for k in payload["views"]["ACTUAL"]})
    fuels = sorted({k.split("_")[1] for k in payload["views"]["ACTUAL"]})
    payload["hierarchy"] = {
        "leaves": [f"{h}_{f}" for h in hubs for f in fuels],
        "parents": {"CAISO": hubs, **{h: [f"{h}_{f}" for f in fuels] for h in hubs}},
    }

    OUT.write_text(json.dumps(payload, separators=(",", ":")))
    print(f"\n  {OUT.name}  {OUT.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
