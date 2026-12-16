"""Risk figures for the Austrian system, from the shipped rsk pipelines.

Same discipline as the hazard figures: the charts and the numbers in the
copy come from one run of the real pipelines over the same thirteen days
and the same 574 line sections that feed the time cube.

    ~/Documents/repos/rsk/.venv/bin/python tools/build_rsk_austria_figures.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["svg.hashsalt"] = "jh-rsk-austria"

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import austria_risk as ar
from build_austria_figures import load, unit
from build_hzrd_figures import legend, styled, title

OUT = Path(__file__).resolve().parent.parent / "assets" / "fig" / "rsk"


def save(fig, name, mode):
    """Write into rsk's own figure directory.

    ``build_hzrd_figures.save`` closes over the hazard library's output
    path, so importing it put these four charts in the wrong folder.
    """
    import matplotlib.pyplot as plt

    OUT.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(OUT / f"{name}-{mode}.svg", format="svg", metadata={"Date": None})
    plt.close(fig)


FACTS = Path(__file__).resolve().parent.parent / "assets" / "austria-risk.json"

# The hazards a line section is actually exposed to, named as rsk names
# them so the fragility registry can resolve a curve.
HAZARDS = {
    "wind": "Wind loading",
    "ice": "Ice load",
    "snow": "Wet snow accretion",
    "galloping": "Galloping onset",
}


def section_panel(D, name):
    """A model's field collapsed from sample points onto whole sections."""
    u = unit(D["lines"][name])
    owner = D["owner"]
    n = len(D["net"].sections)
    out = np.full((u.shape[0], n), np.nan)
    for i in range(n):
        m = owner == i
        out[:, i] = np.nanmax(u[:, m], axis=1)
    return out


def run():
    D = load()
    fields = {k: section_panel(D, v) for k, v in HAZARDS.items()}
    R = ar.build(D["net"], fields, D["days"], n_sims=20_000)
    return D, fields, R


# ---------------------------------------------------------------------------
# 1. The calibration, which is the whole argument
# ---------------------------------------------------------------------------
def fig_calibration(D, fields, R, mode):
    from scipy.stats import norm

    fig, axes, t = styled(mode, figsize=(7.4, 3.9), ncols=2)
    idx = np.linspace(0.001, 1.0, 400)
    shipped, fitted = 0.6, R["_median"]
    for median, c, lab in (
        (shipped, t["s2"], f"library default, median {shipped:.2f}"),
        (fitted, t["s1"], f"calibrated, median {fitted:.2f}"),
    ):
        axes[0].semilogy(
            idx,
            norm.cdf(np.log(idx / median) / ar.BETA),
            color=c,
            linewidth=2.0,
            label=lab,
        )
    axes[0].set_xlabel("hazard index")
    axes[0].set_ylabel("P(outage) on a given day")
    # Log, because over the index range a hazard field actually occupies
    # the two curves are five orders of magnitude apart. On a linear axis
    # the calibrated one is a flat line on the floor and the panel shows
    # nothing at all.
    axes[0].set_ylim(1e-7, 1.5)
    axes[0].axvspan(0.2, 0.5, color=t["ink2"], alpha=0.10)
    axes[0].text(
        0.35,
        3e-7,
        "where the index\nactually sits",
        ha="center",
        fontsize=8,
        color=t["ink2"],
    )
    legend(axes[0], t, loc="upper left")
    title(axes[0], "The curve", t, size=10)

    panels = [np.nan_to_num(v) for v in fields.values()]
    meds = np.geomspace(0.3, 30.0, 60)
    rates = []
    for m in meds:
        survive = np.ones_like(panels[0])
        for panel in panels:
            with np.errstate(divide="ignore", invalid="ignore"):
                z = np.log(np.where(panel > 0, panel, np.nan) / m) / ar.BETA
            survive = survive * (1.0 - np.where(np.isfinite(z), norm.cdf(z), 0.0))
        rates.append(((1.0 - survive).mean(axis=0) * 365.0).sum())
    axes[1].loglog(meds, rates, color=t["s1"], linewidth=2.0)
    axes[1].axhline(
        R["_target_faults_per_year"], color=t["ink2"], linestyle="--", linewidth=1.1
    )
    axes[1].axvline(shipped, color=t["s2"], linestyle=":", linewidth=1.2)
    axes[1].text(shipped * 1.15, 3e4, "library\ndefault", color=t["s2"], fontsize=8.5)
    axes[1].text(
        meds[0] * 1.1,
        R["_target_faults_per_year"] * 1.35,
        f"observed rate: {R['_target_faults_per_year']:.0f} faults/yr",
        color=t["ink2"],
        fontsize=8.5,
    )
    axes[1].set_ylim(1e-2, 1e6)
    axes[1].set_xlabel("fragility median")
    axes[1].set_ylabel("implied faults per year, whole network")
    title(axes[1], "and what it implies", t, size=10)
    save(fig, "austria-fragility-calibration", mode)


# ---------------------------------------------------------------------------
# 2. The loss distribution the capital is read off
# ---------------------------------------------------------------------------
def fig_exceedance(D, fields, R, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 4.0))
    total = None
    for h in HAZARDS:
        s = R[h]["loss"].portfolio_samples
        total = s.copy() if total is None else total + s
    s = np.sort(total)[::-1]
    p = np.arange(1, s.size + 1) / s.size
    ax.loglog(1.0 / p, np.maximum(s, 1.0), color=t["s1"], linewidth=1.9)
    for rp, c, lab in ((100, t["s2"], "1-in-100"), (250, t["s4"], "1-in-250")):
        v = float(np.quantile(total, 1 - 1 / rp))
        ax.axvline(rp, color=c, linestyle="--", linewidth=1.1)
        ax.text(
            rp * 1.06,
            v,
            f" {lab}\n ${v / 1e6:,.0f}M",
            color=c,
            fontsize=8.5,
            va="center",
        )
    ax.set_xlabel("return period, years")
    ax.set_ylabel("annual portfolio loss, USD")
    title(ax, "Twenty thousand simulated years of the Austrian network", t)
    save(fig, "austria-exceedance", mode)


# ---------------------------------------------------------------------------
# 3. Where the capital actually goes
# ---------------------------------------------------------------------------
def fig_allocation(D, fields, R, mode):
    fig, axes, t = styled(mode, figsize=(7.4, 3.9), ncols=2)
    cap = None
    for h in HAZARDS:
        a = R[h]["alloc"].asset_rate.set_index("asset_id")["capital_alloc_usd"]
        cap = a.copy() if cap is None else cap.add(a, fill_value=0.0)
    v = np.sort(cap.to_numpy())[::-1]
    share = np.cumsum(v) / v.sum()
    x = np.arange(1, v.size + 1) / v.size
    axes[0].plot(x * 100, share * 100, color=t["s1"], linewidth=2.0)
    axes[0].plot([0, 100], [0, 100], color=t["ink2"], linewidth=0.9, linestyle=":")
    for q in (0.1, 0.25):
        k = int(q * v.size)
        axes[0].plot([q * 100], [share[k] * 100], "o", color=t["s2"], markersize=5)
        axes[0].text(
            q * 100 + 2,
            share[k] * 100 - 4,
            f"top {q:.0%} carry {share[k]:.0%}",
            color=t["s2"],
            fontsize=8.5,
        )
    axes[0].set_xlabel("share of the 574 sections, ranked")
    axes[0].set_ylabel("share of allocated capital, %")
    title(axes[0], "Concentration", t, size=10)

    km = R["_km"]
    order = np.argsort(cap.to_numpy())[::-1]
    axes[1].scatter(
        km[order],
        cap.to_numpy()[order] / 1e6,
        s=9,
        color=t["s1"],
        alpha=0.55,
        edgecolors="none",
    )
    axes[1].set_xlabel("section length, km")
    axes[1].set_ylabel("allocated capital, $M")
    title(axes[1], "and what drives it", t, size=10)
    save(fig, "austria-allocation", mode)


# ---------------------------------------------------------------------------
# 4. The simulation is itself an estimate
# ---------------------------------------------------------------------------
def fig_convergence(D, fields, R, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 3.8))
    total = None
    for h in HAZARDS:
        s = R[h]["loss"].portfolio_samples
        total = s.copy() if total is None else total + s
    ns = np.unique(np.geomspace(200, total.size, 26).astype(int))
    rng = np.random.default_rng(7)
    for q, c, lab in (
        (0.5, t["s3"], "median"),
        (0.99, t["s1"], "99th percentile"),
        (0.995, t["s2"], "99.5th percentile"),
    ):
        se = []
        for n in ns:
            draws = [
                np.quantile(rng.choice(total, n, replace=True), q) for _ in range(40)
            ]
            se.append(np.std(draws) / max(np.mean(draws), 1e-9))
        ax.loglog(ns, se, "-o", color=c, markersize=3, linewidth=1.6, label=lab)
    ax.set_xlabel("simulated years")
    ax.set_ylabel("relative standard error of the estimate")
    legend(ax, t, loc="upper right")
    title(ax, "The tail is the expensive part of the answer to pin down", t)
    save(fig, "austria-convergence", mode)


FIGURES = (fig_calibration, fig_exceedance, fig_allocation, fig_convergence)


def main() -> None:
    D, fields, R = run()
    OUT.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        for f in FIGURES:
            f(D, fields, R, mode)

    total_samples = None
    cap = None
    for h in HAZARDS:
        s = R[h]["loss"].portfolio_samples
        total_samples = s.copy() if total_samples is None else total_samples + s
        a = R[h]["alloc"].asset_rate.set_index("asset_id")["capital_alloc_usd"]
        cap = a.copy() if cap is None else cap.add(a, fill_value=0.0)
    v = np.sort(cap.to_numpy())[::-1]
    secs = {s["id"]: s for s in D["net"].sections}
    top = cap.sort_values(ascending=False).head(5)
    facts = {
        "target_faults_per_year": R["_target_faults_per_year"],
        "median": R["_median"],
        "shipped_median": 0.6,
        "aal_usd": float(total_samples.mean()),
        "var99_usd": float(np.quantile(total_samples, 0.99)),
        "tvar995_usd": float(np.quantile(total_samples, 0.995)),
        "rp250_usd": float(np.quantile(total_samples, 1 - 1 / 250)),
        "capital_total_usd": float(v.sum()),
        "top10pct_share": float(np.cumsum(v)[int(0.1 * v.size)] / v.sum()),
        "top25pct_share": float(np.cumsum(v)[int(0.25 * v.size)] / v.sum()),
        "n_sections": int(v.size),
        "km_total": float(R["_km"].sum()),
        "by_hazard_capital": {
            h: float(R[h]["alloc"].asset_rate["capital_alloc_usd"].sum())
            for h in HAZARDS
        },
        "top_sections": [
            {
                "id": k,
                "capital_usd": float(x),
                "kv": secs[k]["kv"],
                "km": round(secs[k]["length_m"] / 1000, 1),
                "name": secs[k].get("name", ""),
            }
            for k, x in top.items()
        ],
        "price_usd_mwh": ar.PRICE_USD_MWH,
        "faults_per_100km_yr": ar.FAULTS_PER_100KM_YR,
    }
    FACTS.write_text(json.dumps(facts, indent=1))
    print(f"{len(FIGURES) * 2} figures -> {OUT}")
    print(f"facts -> {FACTS}")
    for k in ("aal_usd", "var99_usd", "rp250_usd", "capital_total_usd"):
        print(f"  {k:22s} ${facts[k]:,.0f}")
    print("  calibrated median:", round(facts["median"], 3))
    print(f"  top 10% carry {facts['top10pct_share']:.1%}")


if __name__ == "__main__":
    main()
