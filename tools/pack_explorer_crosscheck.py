"""Does the browser's detector agree with pack's?

    ~/Documents/repos/profile/pack/.venv/bin/python tools/pack_explorer_crosscheck.py

The panel re-implements the CUSUM in JavaScript so the page can run without a
server, and a re-implementation that is almost right is worse than no page at
all - it would publish a severity floor that pack does not agree with. So every
one of the forty-four runs is detected twice, once through pack and once
through the shipped engine under node, at several tunings, and the trip indices
are compared exactly.

They should agree exactly rather than approximately: the statistic is a
sequential loop over the same float64 residuals in the same order, with no
reduction whose associativity could differ.

A second stage checks the panel against the *published* floor table rather
than against pack's detector, which is a different claim: the two could agree
on every detection and still disagree about the floor if the panel shipped a
different set of severities, or a different default tuning than the sweep ran.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "assets" / "pack-explorer.json"
TABLE = HERE.parent / "assets" / "pack-detector.json"
ENGINE = HERE / "pack_detect_model.js"
PANEL = HERE / "pack_detect_panel.js"

# What the page publishes as the default, and what the sweep ran at.
DEFAULT_THRESHOLD = 20.0
DEFAULT_DRIFT = 2.0

TUNINGS = [(100.0, 5.0), (50.0, 3.0), (20.0, 2.0), (12.0, 1.5), (8.0, 1.0)]


def main() -> None:
    from filt.changepoint import cusum

    payload = json.loads(DATA.read_text())
    burn_in = payload["burn_in"]

    # pack's answer, from the same residuals the panel ships.
    expected = []
    for kind in payload["order"]:
        block = payload["faults"][kind]
        for i, series in enumerate(block["z"]):
            for threshold, drift in TUNINGS:
                trips = cusum(
                    series, threshold=threshold, drift=drift, target=0.0, sd=1.0
                )
                after = [t for t in trips if t >= burn_in]
                expected.append(
                    {
                        "kind": kind,
                        "severity_index": i,
                        "threshold": threshold,
                        "drift": drift,
                        "trip": after[0] if after else -1,
                    }
                )

    with tempfile.TemporaryDirectory() as tmp:
        exp_path = Path(tmp) / "expected.json"
        exp_path.write_text(json.dumps(expected))
        script = Path(tmp) / "check.js"
        script.write_text(
            ENGINE.read_text()
            + f"""
const fs = require('fs');
const D = JSON.parse(fs.readFileSync({str(DATA)!r}, 'utf8'));
const expected = JSON.parse(fs.readFileSync({str(exp_path)!r}, 'utf8'));
let bad = 0;
for (const e of expected) {{
  const z = D.faults[e.kind].z[e.severity_index];
  const got = cusumFirstTrip(z, e.threshold, e.drift, D.burn_in);
  if (got !== e.trip) {{
    bad++;
    if (bad <= 10) {{
      console.log(`DIFFER ${{e.kind}} sev#${{e.severity_index}} `
        + `thr ${{e.threshold}} drift ${{e.drift}}: pack ${{e.trip}}, panel ${{got}}`);
    }}
  }}
}}
console.log(`compared ${{expected.length}} detections, ${{bad}} differ`);
process.exit(bad ? 1 : 0);
"""
        )
        # check=False: a non-zero exit means the engines disagreed, which this
        # script reports and propagates rather than raises on.
        proc = subprocess.run(
            ["node", str(script)], check=False, capture_output=True, text=True
        )
        print(proc.stdout.strip() or proc.stderr.strip())
        if proc.returncode:
            raise SystemExit(proc.returncode)

        # --- stage two: the panel against the published floor table --------
        table = json.loads(TABLE.read_text())
        published = {
            r["kind"]: (r["floor"], r["latency_at_floor_s"]) for r in table["rows"]
        }
        floors_path = Path(tmp) / "floors.json"
        floors_path.write_text(json.dumps(published))
        script2 = Path(tmp) / "floors.js"
        script2.write_text(
            ENGINE.read_text()
            + "\n"
            + PANEL.read_text()
            + f"""
const fs = require('fs');
const D = JSON.parse(fs.readFileSync({str(DATA)!r}, 'utf8'));
const published = JSON.parse(fs.readFileSync({str(floors_path)!r}, 'utf8'));
let bad = 0;
for (let k = 0; k < D.order.length; k++) {{
  const kind = D.order[k];
  const block = D.faults[kind];
  let floor = null, latency = null;
  for (let i = 0; i < block.severities.length; i++) {{
    const out = platCompute({{data: D}}, {{
      kind: k, severity: i,
      threshold: {DEFAULT_THRESHOLD}, drift: {DEFAULT_DRIFT},
    }});
    const detected = out.summary.find(r => r[0] === 'detected')[1];
    if (detected === 'yes' && floor === null) {{
      floor = block.severities[i];
      latency = out.summary.find(r => r[0] === 'latency')[1];
    }}
  }}
  const [pf, pl] = published[kind];
  const want = pl === null ? '\u2014' : (pl / 3600).toFixed(2) + ' h';
  const got = latency === null ? '\u2014' : latency;
  if (pf !== floor || want !== got) {{
    bad++;
    console.log(`DIFFER ${{kind}}: table floor ${{pf}} latency ${{want}}, `
      + `panel floor ${{floor}} latency ${{got}}`);
  }}
}}
console.log(`compared ${{D.order.length}} floors against the published table, `
  + `${{bad}} differ`);
process.exit(bad ? 1 : 0);
"""
        )
        proc2 = subprocess.run(
            ["node", str(script2)], check=False, capture_output=True, text=True
        )
        print(proc2.stdout.strip() or proc2.stderr.strip())
        raise SystemExit(proc2.returncode)


if __name__ == "__main__":
    main()
