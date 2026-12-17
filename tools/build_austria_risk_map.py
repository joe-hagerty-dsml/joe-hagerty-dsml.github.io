"""The Austrian risk map: the hazard cube, with the risk model on top of it.

Built on exactly the hzrd capability the hazard cube uses - same forcing,
same kernels, same quantized wire format - and then given the part that is
rsk's: a fragility curve, an actuarial loss simulation, a capital figure
and an Euler allocation, running in the reader's browser against the data
already on the page.

The reader presses a button. The model calibrates its own fragility curve
against an assumed fault rate, simulates years, allocates capital to the
574 line sections by their contribution to the tail, and dissolves the H3
cells carrying the worst of them into **risk corridors** - polygons whose
shape is an output of the risk model rather than of the grid.

    ~/Documents/repos/rsk/.venv/bin/python tools/build_austria_risk_map.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent.parent / "maps"
MODEL_JS = Path(__file__).resolve().parent / "austria_risk_model.js"

# The four a conductor is exposed to, by index in the cube's own chooser.
RISK_MODELS = (0, 3, 5, 4)  # wind loading, ice load, wet snow, galloping


def build(mode: str = "light"):
    import build_austria as ba
    import plat

    m, _stats = ba.build(mode=mode, save=False)

    net = _network(ba)
    km = [s["length_m"] / 1000.0 for s in net.sections]
    kv = [s["kv"] for s in net.sections]
    circuits = []
    for s in net.sections:
        try:
            circuits.append(int(float(s.get("circuits") or 1)))
        except (TypeError, ValueError):
            circuits.append(1)

    # The section geometry the model needs and the cube does not carry:
    # length, voltage and circuit count decide capacity, and capacity is
    # what turns an outage into money.
    # Which line a structure belongs to, so the allocation computed per
    # section can be read back onto the towers holding that section up.
    # Points are the towers followed by the substations, which is the
    # order the network frame was built in; a substation belongs to no
    # single line and is marked -1 rather than attached to an arbitrary
    # one.
    index_of = {sec["id"]: i for i, sec in enumerate(net.sections)}
    section_of_point = [
        next((index_of[sid] for sid in t.get("sections", []) if sid in index_of), -1)
        for t in net.towers
    ]
    # A substation belongs to no single line, but it is not exposed to
    # nothing either: it is exposed to the circuits that land on it. It
    # takes the nearest section endpoint within 5 km, which is how a
    # switchyard and the line reaching it are related on the ground.
    # Without this the whole equipment inventory - which lives in
    # switchyards - reports no exposure at all.
    for sub in net.substations:
        best, best_d = -1, 5000.0
        for j, sec in enumerate(net.sections):
            for end in (sec["route"][0], sec["route"][-1]):
                d = an_haversine((sub["lon"], sub["lat"]), end)
                if d < best_d:
                    best, best_d = j, d
        section_of_point.append(best)

    # Which of these accumulate. Measured rather than asserted: a model is
    # an accumulator if its field never falls, and whether a window-end
    # total or a spot value is the meaningful summary follows from that.
    cumulative = _cumulative_flags(ba, m)

    preamble = (
        f"window.RISK_MODELS = {list(RISK_MODELS)};\n"
        f"window.SECTION_KM = {json.dumps([round(x, 3) for x in km])};\n"
        f"window.SECTION_KV = {json.dumps(kv)};\n"
        f"window.SECTION_CIRCUITS = {json.dumps(circuits)};\n"
        f"window.MODEL_CUMULATIVE = {json.dumps(cumulative)};\n"
        f"window.SECTION_OF_POINT = {json.dumps(section_of_point)};\n"
    )
    m.title = "Austria · transmission risk"
    m.subtitle = (
        f"The hazard cube with the risk chain on top · {len(net.sections)} line "
        f"sections, {sum(km):,.0f} km of 220 and 380 kV · press run to calibrate "
        "a fragility curve, simulate years, allocate capital and dissolve the "
        "result into corridors"
    )
    m.compute = plat.Compute(
        title="risk model",
        button="run risk model",
        auto_run=True,
        note=(
            "Fragility is calibrated to the fault rate below, not assumed: the "
            "median is solved for every time you press run. Corridors are the "
            "cells carrying the worst sections, dissolved - their shape is an "
            "output of the model, not of the grid."
        ),
        params=[
            plat.Param(
                "perils",
                "perils in the composite",
                15,
                0,
                15,
                choices=("wind", "ice", "wet snow", "galloping"),
                multi=True,
                hint=(
                    "Every combination re-runs the whole chain: the calibration "
                    "is re-solved against the same fault rate, so dropping a "
                    "peril does not lower the risk, it redistributes it onto "
                    "the ones left. Watch the corridor move rather than shrink."
                ),
            ),
            plat.Param(
                "driver",
                "what drives the composite",
                2,
                0,
                2,
                choices=("spot", "cumulative", "both"),
                hint=(
                    "Spot asks each day's hazard. Cumulative asks what the window "
                    "has put on the conductor by that day - the shipped field "
                    "itself where a model already accumulates, its running integral "
                    "where it does not. Both are calibrated against the same "
                    "observed fault rate, so the corridors are comparable."
                ),
            ),
            plat.Param(
                "mix_cv",
                "year-to-year weather variation",
                0.45,
                0.0,
                1.0,
                0.05,
                hint=(
                    "Spread of a shared frequency multiplier: some winters bring "
                    "three icing events and some bring none. Thirteen days cannot "
                    "measure that - the day resampling on its own gives only "
                    "0.048 - so it is a judgement, and it is what sets how "
                    "strongly the perils fail together. Mean one, so it never "
                    "moves the expected loss."
                ),
            ),
            plat.Param(
                "fault_rate",
                "fault rate",
                0.5,
                0.2,
                1.2,
                0.05,
                " /100 km/yr",
                "Published European EHV range is roughly 0.3 to 1.0. "
                "Every euro scales with it; no ranking changes.",
            ),
            plat.Param("price", "energy price", 90, 20, 300, 10, " $/MWh"),
            plat.Param("restore_h", "restoration median", 24, 4, 96, 2, " h"),
            plat.Param(
                "beta",
                "fragility dispersion",
                0.4,
                0.2,
                1.0,
                0.05,
                "",
                "Lognormal log-std. Wider means the curve reaches "
                "further into the ordinary days.",
            ),
            plat.Param(
                "alpha",
                "capital confidence",
                0.99,
                0.90,
                0.995,
                0.005,
                "",
                "Capital is the mean loss beyond this quantile, so the "
                "allocation is a TVaR contribution and sums exactly.",
            ),
            plat.Param(
                "sims",
                "simulated years",
                2000,
                500,
                8000,
                500,
                "",
                "A browser gets a smaller sample than the offline run's "
                "20,000. The tail moves with it; watch it.",
            ),
            plat.Param("band1", "tight corridor", 50, 20, 80, 5, "% of capital"),
        ],
        source=preamble + MODEL_JS.read_text(),
    )
    return m


def an_haversine(a, b) -> float:
    """Metres between two lon/lat pairs, borrowed from the network module."""
    import austria_network

    return austria_network._haversine(a, b)


def _cumulative_flags(ba, m) -> dict:
    """``{model index: is it monotone in time}``, from the shipped codes.

    A hazard that only ever adds - ice on a conductor, water in a soil -
    is summarized by where it ended up. One that resets each day is
    summarized by its worst day. Reading that off the data means a model
    added later is classified correctly without anyone remembering to.
    """
    import plat

    flags = {}
    cubes = [lay for lay in m.layers if isinstance(lay, plat.CubeLayer)]
    for i, layer in enumerate(cubes):
        if i not in RISK_MODELS:
            continue
        net = layer.network
        if net is None:
            continue
        v = np.asarray(net.segment_values, dtype=float)
        v = np.where(np.isfinite(v), v, 0.0)
        rises = np.diff(v, axis=0)
        # "Never falls" with a tolerance, because the values arrive
        # quantized and a flat accumulator can wobble by one step.
        flags[int(i)] = bool((rises >= -1e-6).mean() > 0.995)
    return flags


def _network(ba):
    import austria_network as an
    import fetch_austria

    return an.build(fetch_austria.build())


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        m = build(mode)
        path = OUT / f"austria-risk-{mode}.html"
        path.write_text(m.to_html(), encoding="utf-8")
        print(f"  {path.name}  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
