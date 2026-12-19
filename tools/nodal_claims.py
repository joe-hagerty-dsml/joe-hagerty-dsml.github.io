"""Test the claims nodal makes about itself, against settled CAISO prices.

Every section here takes a statement written in the library - in a docstring,
a comment, or the user guide's troubleshooting table - and measures it. Three
of the four turned out to be wrong, which is why the script is committed
rather than having been run once.

    ~/Documents/repos/profile/nodal/.venv/bin/python tools/nodal_claims.py

Findings are written up in ``docs/nodal-findings.md``; this is what produced
the numbers in it.
"""

from __future__ import annotations

import json
from math import comb
from pathlib import Path

import numpy as np

ASSET = Path(__file__).resolve().parent.parent / "assets" / "caiso-year.json"
THRESHOLDS = (3, 4, 5, 6)
WINDOWS = (1, 2, 3, 6, 12, 24)


def _binom_p(k: int, n: int) -> float:
    """Two-sided exact binomial test against p = 0.5."""
    probs = [comb(n, i) * 0.5**n for i in range(n + 1)]
    return min(1.0, 2 * sum(p for i, p in enumerate(probs) if p <= probs[k] + 1e-15))


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval - the normal approximation is unusable at n = 20."""
    if not n:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z**2 / n
    center = (p + z**2 / (2 * n)) / d
    half = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / d
    return (center - half, center + half)


def _nodes() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    payload = json.loads(ASSET.read_text())
    start = np.datetime64(payload["start"][:13], "h")
    out = {}
    for label, node in payload["nodes"].items():
        values = np.array(node["values"], dtype=float)
        index = start + np.arange(values.size) * np.timedelta64(1, "h")
        out[label] = (index, values)
    return out


def _residual_steps(index: np.ndarray, values: np.ndarray) -> np.ndarray:
    """One-step changes in the deseasonalized residual, as the model sees them."""
    from nodal.models.jump_diffusion import MeanRevertingJumpDiffusion

    model = MeanRevertingJumpDiffusion().fit(values, index)
    return np.diff(model._profile.transform(values, index))


def _classify(dx: np.ndarray, threshold: float, window: int) -> tuple[np.ndarray, np.ndarray]:
    """The model's own jump/reversion classification, lifted out so it can be varied."""
    from nodal.models.jump_diffusion import _robust_sigma

    candidate = np.abs(dx) > threshold * _robust_sigma(dx)
    is_jump = np.zeros_like(candidate)
    is_reversion = np.zeros_like(candidate)
    refractory = 0
    for i in range(candidate.size):
        if refractory > 0:
            refractory -= 1
            if candidate[i]:
                is_reversion[i] = True
            continue
        if candidate[i]:
            is_jump[i] = True
            refractory = window
    return is_jump, is_reversion


# ======================================================================
def claim_jumps_are_upward(nodes) -> None:
    """jump_diffusion.py: "Price jumps are overwhelmingly upward"."""
    print("\n" + "=" * 70)
    print('CLAIM  "Price jumps are overwhelmingly upward"  (jump_diffusion.py)')
    print("=" * 70)
    print("\nOne vote per distinct hour. NP15 and PGEB overlap most of their tail")
    print("events, so counting per node would treat one move as three.\n")
    print(f"{'threshold':>10s} {'hours':>7s} {'upward':>8s} {'95% CI':>18s} {'p':>8s}")
    for k in THRESHOLDS:
        signs: dict[int, list[int]] = {}
        for index, values in nodes.values():
            dx = _residual_steps(index, values)
            big = np.abs(dx) > k * np.std(dx)
            for h in np.flatnonzero(big):
                signs.setdefault(int(h), []).append(1 if dx[h] > 0 else -1)
        votes = [np.sign(sum(s)) for s in signs.values()]
        votes = [v for v in votes if v]
        n, up = len(votes), sum(1 for v in votes if v > 0)
        lo, hi = _wilson(up, n)
        print(f"{'>' + str(k) + ' sd':>10s} {n:7d} {up / n:8.1%} "
              f"  [{lo:6.1%}, {hi:6.1%}] {_binom_p(up, n):8.4f}")
    print("\nVERDICT  False, at every threshold tested. Nothing here is distinguishable")
    print("from a coin, and the asymmetry does not strengthen as the tail is cut")
    print("further out - which is what it would do if the effect were real and merely")
    print("diluted.")
    print("\nOn 2025 alone this table read 68.9% upward beyond 5 sd at p = 0.032, and")
    print("that is what the first write-up of this finding said. Adding 2024 - the")
    print("year with the $582 to $614 prints, so the year that should have supplied")
    print("the upward tail - took it to 51.7%. The single-year result was 45 events")
    print("and the significance was the multiplicity of having tried four thresholds.")
    print("The second year is what said so.")


def claim_symmetry_means_miscounting(nodes) -> None:
    """user-guide.md: a symmetric jump_sign means reversions are miscounted."""
    from nodal.models.jump_diffusion import MeanRevertingJumpDiffusion

    print("\n" + "=" * 70)
    print('CLAIM  "Symmetric jump_sign -> raise reversion_window"  (user-guide.md)')
    print("=" * 70)
    print("\nIf the diagnosis holds, the upward share climbs toward 1 as the window")
    print("grows. Jumps per day, in parentheses, must fall - that is the window")
    print("demonstrably doing its job.\n")
    print(f"{'node':6s}" + "".join(f"w={w}".rjust(16) for w in WINDOWS))
    for label, (index, values) in nodes.items():
        cells = []
        for w in WINDOWS:
            s = MeanRevertingJumpDiffusion(reversion_window=w).fit(values, index).summary()
            cells.append(f"{s['upward_share']:.1%} ({s['jumps_per_day']:.2f})")
        print(f"{label:6s}" + "".join(c.rjust(16) for c in cells))
    print("\nVERDICT  False. Twenty-four hours of refractory period moves the upward")
    print("share by nothing while halving the jump count. The advice sends a reader")
    print("chasing a bug that is not there, past a measurement that is correct.")


def claim_half_life_is_single_digit(nodes) -> None:
    """jump_diffusion.py: "single-digit hours for a spiky nodal market"."""
    print("\n" + "=" * 70)
    print('CLAIM  "single-digit hours for a spiky nodal market"  (half_life_hours)')
    print("=" * 70)
    print("\nThe fit drops the jump and every large move inside reversion_window after")
    print("it. Those are the fastest reversions in the series, and an AR(1) slope is")
    print("driven by extremes - so dropping them should report reversion too slow.\n")

    def half_life(x0, x1):
        b, a = np.polyfit(x0, x1, 1)
        return np.log(2.0) / -np.log(float(np.clip(b, 1e-6, 0.999999)))

    print(f"{'node':6s} {'as fitted':>10s} {'jump out only':>14s} {'all moves':>10s} "
          f"{'ratio':>7s} {'dropped':>9s}")
    for label, (index, values) in nodes.items():
        from nodal.models.jump_diffusion import MeanRevertingJumpDiffusion

        model = MeanRevertingJumpDiffusion().fit(values, index)
        x = model._profile.transform(values, index)
        dx = np.diff(x)
        is_jump, is_rev = _classify(dx, 3.0, 3)
        fitted = half_life(x[:-1][~(is_jump | is_rev)], x[1:][~(is_jump | is_rev)])
        jump_out = half_life(x[:-1][~is_jump], x[1:][~is_jump])
        every = half_life(x[:-1], x[1:])
        print(f"{label:6s} {fitted:9.2f}h {jump_out:13.2f}h {every:9.2f}h "
              f"{fitted / every:6.2f}x {is_rev.sum() / dx.size:9.1%}")
    print("\nVERDICT  The expectation is right about the market and the estimator was")
    print("what did not deliver it. Excluding 2-7% of transitions moves the headline")
    print("parameter by six to eleven times - and with the exclusion corrected the")
    print("middle column lands at 5.8 to 9.1 hours, which is the single-digit figure")
    print("the documentation predicted all along. Fixed in 0.3; drop_reversions=True")
    print("restores the old behavior.")
    print("\nThe middle column is the defensible choice, on an argument internal to the")
    print("model: there is no separate jump-decay process here, so a jump enters the")
    print("state and decays through the OU term. The move after a jump IS the")
    print("reversion being measured. Excluding the jump itself stays right - that one")
    print("is not a diffusion step.")


def main() -> None:
    if not ASSET.exists():
        raise SystemExit(f"{ASSET} is missing - run tools/fetch_caiso.py first")
    nodes = _nodes()
    span = next(iter(nodes.values()))[0]
    print(f"CAISO day-ahead, {len(nodes)} nodes, {span.size} hours "
          f"({span[0]} to {span[-1]})")
    claim_jumps_are_upward(nodes)
    claim_symmetry_means_miscounting(nodes)
    claim_half_life_is_single_digit(nodes)


if __name__ == "__main__":
    main()
