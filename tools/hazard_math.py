"""The expression each hazard model evaluates, for the map to show.

Transcribed from the kernel calls in ``austria_hazards.run`` rather than
from a paper, so what a reader sees is what the pipeline computes,
including the parameter values it was actually run with. The partial
derivatives beside each one are measured on those same kernels by
``hazard_sensitivity.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

SENS = Path(__file__).resolve().parent.parent / "assets" / "hazard-sensitivity.json"

# expression, then what the pieces are.
MATH = {
    "Wind loading": (
        "q = ½ · ρ · max(G·V, g·Vgust)²\n"
        "  ρ = 1.225 kg/m³     G = 1.45 gust factor\n"
        "  V = terrain-adjusted mean,  g = terrain exposure",
        "Dynamic pressure. Quadratic in speed, so its elasticity with respect "
        "to gust is exactly 2 - a 1% stronger gust is a 2% larger load - and "
        "the measurement below recovers that, which is the check that the "
        "differencing is right.",
    ),
    "Wind fatigue cycles": (
        "N = W(V) · f,   f = St·V/d\n"
        "  St = 0.2 Strouhal,  d = conductor diameter\n"
        "  W = soft window on V in [1, 7] m/s",
        "Cycles, not stress: damage accumulates by Miner's rule. The window "
        "makes it non-monotone in wind - too slow and nothing sheds, too fast "
        "and the lock-in is lost.",
    ),
    "Icing opportunity": (
        "I = F(T, Tmin, Tmax) · L,   L = max(P − S, 0)",
        "A product of two gates, so it is zero unless both are open: liquid "
        "water arriving, and a surface able to freeze it.",
    ),
    "Ice load": (
        "A(t) = exp(−(T+1)²/8) · 1[T<2] · clip(P/2, 0, 2)\n"
        "L(t) = 0.45 · Σ_{s≤t} A(s) · clip(V/8, 0.2, 2)",
        "The only cumulative sum on the page. The Gaussian centered just below "
        "freezing is the accretion window; the wind factor is the droplet flux "
        "past the conductor.",
    ),
    "Galloping onset": (
        "margin = ∂C_L/∂α + C_D   (Den Hartog)\n"
        "g = Φ(margin/s) · W(V) · clip(L/L₀, 0, 1)",
        "Negative aerodynamic damping. Non-monotone in both ice and wind: the "
        "dangerous deposit is thin and eccentric, not thick, and the "
        "oscillation needs a wind band rather than a maximum.",
    ),
    "Wet snow accretion": (
        "a = B(T) · η(B, RH, V) · clip(S/3, 0, 2)\n  B = band on T just above 0 °C",
        "Sticking efficiency. The band is narrow - roughly 0 to +2 °C - which "
        "is why its temperature elasticity is the largest of the loading "
        "models and why it is a lowland hazard.",
    ),
    "Snow shedding": (
        "p = σ(trigger · gate(L ≥ 0.5 kg/m²))\n"
        "  trigger = clip((T+1)/3, 0, 1) · clip(V/12, 0, 1)",
        "Needs a load and a release. The gate is what stops it firing on a "
        "bare conductor, and it is the reason this model reaches fewer "
        "structures than the accretion that feeds it.",
    ),
    "Line slap": (
        "asym = clip(a/a_max, 0, 1) · clip(V/15, 0, 1)\n"
        "slap = intensity(p(trigger, asym), L/L_max)\n"
        "  returns NaN where wires = single",
        "Subconductors clash only if there are subconductors. The gate is "
        "geometric rather than numerical: a single-conductor line cannot "
        "exhibit the mechanism at all.",
    ),
    "Conductor heating": (
        "ΔT ∝ q_sun / h(V, φ)\n"
        "  q_sun = α · R_a · 11.6,  α = 0.8\n"
        "  h = 3.645 + 1.01 · V^0.52 · φ,  φ ≥ 0.35",
        "A heat balance: solar gain over convective cooling. φ is the angle "
        "between span and wind - the one term that is a property of the asset. "
        "Its wind elasticity is negative, which is why this field is close to "
        "a restatement of inverse wind speed.",
    ),
    "Rain on snow": (
        "f = liquid_fraction(T_wet, 1.0 °C, slope 1.6)\n"
        "ros = amplify(clip(P·f/10, 0, 1) · clip(L, 0, 1), ≤ 2×)",
        "Wet-bulb decides the phase, not dry-bulb: snow falls at dry-bulb "
        "temperatures above zero when the air is dry. Capped at double, "
        "because the pack can only release what it holds.",
    ),
    "Time of wetness": (
        "TOW = hours(RH ≥ 80%) · 1[T > 0] + rain contribution",
        "ISO 9223's corrosion clock. Ice is not an electrolyte, which is the "
        "whole reason the freezing cut-off is there and why the alpine "
        "structures read low.",
    ),
    "Water deficit": (
        "D = max(ET₀ − P_eff, 0)\n"
        "  ET₀ = Hargreaves(T, Tmin, Tmax, R_a)\n"
        "  P_eff = P·(1 − 0.35) capped at 25 mm",
        "Extraterrestrial radiation is computed in closed form from latitude "
        "and day of year rather than taken from a reanalysis field.",
    ),
    "Wet-dry cycling": (
        "ε = 0.03 · |Δθ| · PI,  PI = 0.6\nD = (ε/0.01)²",
        "A Coffin-Manson form: the square is what makes a few large "
        "reversals worse than many small ones. Thirteen days contain almost "
        "no reversals, so this model is reporting correctly and saying little.",
    ),
    "Frost heave": (
        "AFI = Σ max(−T, 0),  z = 0.045·√AFI  (≤ 2.5 m)\n"
        "SP = f(supply, ż; ż* = 10 mm/day, σ = 8)\n"
        "heave = 12 · SP · grad(T, z)/10 · 1[T<0]",
        "Ice lens growth, not water expanding. The optimum in penetration "
        "rate is why the derivative below is near zero on average and large "
        "locally: freeze too fast and the water cannot reach the front.",
    ),
    "Soil saturation surplus": (
        "θ(t) = clip(Σ(P_eff − ET₀)/60 + 0.5, 0, 1)\nS = max(θ − 0.6, 0) accumulated",
        "Surplus above field capacity, which is what softens a foundation. "
        "Deliberately not the deficit inverted - that is a different quantity "
        "with a different consequence.",
    ),
}


def html_for(name: str) -> str:
    """The expression, the reading, and the measured partials."""
    expr, note = MATH.get(name, ("", ""))
    if not expr:
        return ""
    sens = {}
    if SENS.exists():
        sens = json.loads(SENS.read_text()).get(name, {})
    rows = []
    for key in (sens.get("ranked") or [])[:5]:
        v = sens["inputs"][key]
        flip = "" if v["monotone"] else ' <span class="flip">sign flips</span>'
        rows.append(
            f'<div class="srow"><span>∂I/∂{key}&nbsp;·&nbsp;elasticity</span>'
            f"<span>{v['d']:+.3f} /{v['unit']}&nbsp;·&nbsp;"
            f"{v['elasticity']:+.2f}{flip}</span></div>"
        )
    flips = [k for k in (sens.get("ranked") or []) if not sens["inputs"][k]["monotone"]]
    tail = ""
    if flips:
        tail = (
            "<p>The derivative changes sign across the country for "
            + ", ".join(flips[:3])
            + ". A single averaged slope hides that, which is why the share of "
            "cell-days carrying the majority sign is what decides the label "
            "rather than the mean.</p>"
        )
    return f'<h3>what it evaluates</h3><div class="expr">{expr}</div><p>{note}</p>' + (
        f"<h3>partial derivatives, at this window</h3>{''.join(rows)}{tail}"
        if rows
        else ""
    )
