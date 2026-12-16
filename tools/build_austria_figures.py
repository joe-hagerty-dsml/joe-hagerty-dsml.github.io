"""Figures for the Austrian window, from the run that feeds the time cube.

Nothing here is drawn from a sketch or a textbook curve. Every panel is
computed from the same forcing and the same hazard kernels that produce
``maps/austria-hazard-cube-*.html``, so a figure and the map cannot
disagree: if the physics changes, both move together.

    ~/Documents/repos/rsk/.venv/bin/python tools/build_austria_figures.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["svg.hashsalt"] = "jh-austria"

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_hzrd_figures import legend, save, styled, title

OUT = Path(__file__).resolve().parent.parent / "assets" / "fig" / "hzrd"

# Model order is the cube's dropdown order, so a figure index and a deep
# link into the map refer to the same thing.
ORDER = [
    "Wind loading",
    "Wind fatigue cycles",
    "Icing opportunity",
    "Ice load",
    "Galloping onset",
    "Wet snow accretion",
    "Snow shedding",
    "Line slap",
    "Conductor heating",
    "Rain on snow",
    "Time of wetness",
    "Water deficit",
    "Wet-dry cycling",
    "Frost heave",
    "Soil saturation surplus",
]

BANDS = [(0, 400), (400, 800), (800, 1200), (1200, 1600), (1600, 3800)]
BAND_LABELS = ["<400", "400-800", "800-1200", "1200-1600", ">1600"]


def load():
    """The run itself, not a cached summary of it."""
    import austria_hazards as ah
    import austria_network as an
    import fetch_austria
    import fetch_austria_forcing
    import fetch_dem_tiles
    import h3
    from build_austria import GRID_RES, _bearing, forcing_at

    net = an.build(fetch_austria.build())
    weather = json.loads(fetch_austria_forcing.WEATHER_CACHE.read_text())
    terrain = fetch_dem_tiles.fetch(9.3, 46.3, 17.3, 49.1)
    days = weather["days"]
    cells = an.cover(net.polygon, GRID_RES)
    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    gf = forcing_at(ll[:, 1], ll[:, 0], weather, terrain, days)
    grid = ah.run(gf)

    towers = net.towers
    tf = forcing_at(
        np.array([t["lon"] for t in towers]),
        np.array([t["lat"] for t in towers]),
        weather,
        terrain,
        days,
    )
    tm = ah.run(tf)

    secs = net.sections
    pts, owner = [], []
    for i, s in enumerate(secs):
        r = s["route"]
        for p in (r[0], r[len(r) // 2], r[-1]):
            pts.append(p)
            owner.append(i)
    pts = np.asarray(pts, float)
    owner = np.asarray(owner)
    bearing = np.array([_bearing(s["route"][0], s["route"][-1]) for s in secs])
    lf = forcing_at(
        pts[:, 0], pts[:, 1], weather, terrain, days, bearing=bearing[owner]
    )
    lm = ah.run(lf)
    return {
        "days": [str(d)[:10] for d in days],
        "grid": grid,
        "gf": gf,
        "towers": tm,
        "tf": tf,
        "lines": lm,
        "lf": lf,
        "owner": owner,
        "net": net,
    }


def unit(a):
    """The same 99.5th-percentile scaling the cube ships, so a number read
    off a figure is the number the map shows."""
    a = np.asarray(a, float)
    finite = a[np.isfinite(a)]
    hi = float(np.nanpercentile(finite, 99.5)) if finite.size else 1.0
    return np.clip(a / (hi or 1.0), 0.0, 1.0)


# ---------------------------------------------------------------------------
# 1. Which hazards live high and which live low
# ---------------------------------------------------------------------------
def fig_elevation_signature(D, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 5.6))
    elev = np.asarray(D["gf"]["elevation"], float)
    rows = []
    for name in ORDER:
        u = unit(D["grid"][name])
        m = np.nanmean(u, axis=0)
        ok = np.isfinite(m)
        rows.append((name, float(np.corrcoef(elev[ok], m[ok])[0, 1])))
    rows.sort(key=lambda r: r[1])
    y = np.arange(len(rows))
    vals = [r[1] for r in rows]
    colors = [t["s1"] if v >= 0 else t["s2"] for v in vals]
    ax.barh(y, vals, color=colors, height=0.68)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=8.5, color=t["ink2"])
    ax.axvline(0, color=t["ink2"], linewidth=0.9)
    ax.set_xlabel("correlation of hazard with ground elevation")
    ax.set_xlim(-1, 1)
    title(ax, "Every model's elevation signature, over the same thirteen days", t)
    # Positive bars are at the top because the sort runs upward, so the
    # annotations have to follow the bars rather than the reading order.
    ax.text(
        0.97,
        0.955,
        "wind and ground ice\nclimb with the terrain",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=8.5,
        color=t["s1"],
    )
    ax.text(
        0.03,
        0.045,
        "the icing family\nlives in the lowlands",
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        fontsize=8.5,
        color=t["s2"],
    )
    save(fig, "austria-elevation-signature", mode)


# ---------------------------------------------------------------------------
# 2. The window, model by model and day by day
# ---------------------------------------------------------------------------
def fig_window(D, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 5.4))
    grid = np.array([np.nanmean(unit(D["grid"][n]), axis=1) for n in ORDER])
    im = ax.imshow(
        grid,
        aspect="auto",
        cmap="Blues",
        vmin=0,
        vmax=1,
        interpolation="nearest",
    )
    ax.set_yticks(np.arange(len(ORDER)))
    ax.set_yticklabels(ORDER, fontsize=8.5, color=t["ink2"])
    ax.set_xticks(np.arange(len(D["days"])))
    ax.set_xticklabels(
        [d[5:] for d in D["days"]], fontsize=8, rotation=45, color=t["ink2"]
    )
    ax.grid(False)
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.set_label("national mean, on the cube's own scale", color=t["ink2"], fontsize=9)
    cb.ax.tick_params(colors=t["ink2"], labelsize=8)
    title(ax, "Two storms, and the models that answered each", t)
    save(fig, "austria-window", mode)


# ---------------------------------------------------------------------------
# 3. The icing family is banded by height
# ---------------------------------------------------------------------------
def fig_elevation_bands(D, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 4.2))
    elev = np.asarray(D["gf"]["elevation"], float)
    picks = [
        ("Wet snow accretion", t["s2"], "-o"),
        ("Galloping onset", t["s4"], "-s"),
        ("Ice load", t["s3"], "-^"),
        ("Wind loading", t["s1"], "-D"),
        ("Frost heave", t["ink2"], "--v"),
    ]
    x = np.arange(len(BANDS))
    for name, c, style in picks:
        u = np.nanmean(unit(D["grid"][name]), axis=0)
        ys = [float(np.nanmean(u[(elev >= lo) & (elev < hi)])) for lo, hi in BANDS]
        ax.plot(x, ys, style, color=c, label=name, linewidth=1.8, markersize=5)
    ax.set_xticks(x)
    ax.set_xticklabels(BAND_LABELS)
    ax.set_xlabel("ground elevation, metres")
    ax.set_ylabel("mean hazard over the window")
    legend(ax, t, loc="upper center", ncol=3)
    title(ax, "Wet snow and galloping need a temperature the Alps do not have", t)
    save(fig, "austria-elevation-bands", mode)


# ---------------------------------------------------------------------------
# 4. What the network was actually exposed to
# ---------------------------------------------------------------------------
def fig_asset_exposure(D, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 5.4))
    n_t = len(D["net"].towers)
    rows = []
    for name in ORDER:
        u = unit(D["towers"][name])
        peak = np.nanmax(u, axis=0)
        rows.append((name, float(np.nansum(peak >= 0.25)) / n_t))
    rows.sort(key=lambda r: r[1])
    y = np.arange(len(rows))
    ax.barh(y, [r[1] for r in rows], color=t["s1"], height=0.68)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=8.5, color=t["ink2"])
    ax.set_xlabel(
        "share of the 11,386 structures that crossed a quarter of scale, at least once"
    )
    ax.set_xlim(0, 1.02)
    title(ax, "Exposure is not rarity: most models touch most of the network", t)
    save(fig, "austria-asset-exposure", mode)


# ---------------------------------------------------------------------------
# 5. Galloping is not monotone in anything
# ---------------------------------------------------------------------------
def fig_galloping(D, mode):
    fig, axes, t = styled(mode, figsize=(7.4, 3.6), ncols=2)
    g = unit(D["grid"]["Galloping onset"]).ravel()
    tm = np.broadcast_to(D["gf"]["t_mean"], D["grid"]["Galloping onset"].shape).ravel()
    wind = np.broadcast_to(D["gf"]["wind"], D["grid"]["Galloping onset"].shape).ravel()
    for ax, x, lab, lo, hi in (
        (axes[0], tm, "mean air temperature, °C", -14, 12),
        (axes[1], wind, "terrain-adjusted wind, m/s", 0, 18),
    ):
        ok = np.isfinite(x) & np.isfinite(g)
        edges = np.linspace(lo, hi, 26)
        idx = np.digitize(x[ok], edges)
        mids, means = [], []
        for b in range(1, len(edges)):
            m = idx == b
            if m.sum() > 60:
                mids.append(0.5 * (edges[b - 1] + edges[b]))
                means.append(float(np.nanmean(g[ok][m])))
        ax.plot(mids, means, "-o", color=t["s2"], linewidth=1.8, markersize=4)
        ax.set_xlabel(lab)
    axes[0].set_ylabel("mean galloping onset")
    title(axes[0], "A window in temperature", t, size=10)
    title(axes[1], "and a band in wind", t, size=10)
    save(fig, "austria-galloping", mode)


# ---------------------------------------------------------------------------
# 6. Wet snow: the narrow band above freezing, as Austria realized it
# ---------------------------------------------------------------------------
def fig_wet_snow(D, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 3.8))
    shape = D["grid"]["Wet snow accretion"].shape
    v = unit(D["grid"]["Wet snow accretion"]).ravel()
    tm = np.broadcast_to(D["gf"]["t_mean"], shape).ravel()
    ok = np.isfinite(tm) & np.isfinite(v)
    edges = np.linspace(-12, 10, 45)
    idx = np.digitize(tm[ok], edges)
    mids, means, counts = [], [], []
    for b in range(1, len(edges)):
        m = idx == b
        if m.sum() > 40:
            mids.append(0.5 * (edges[b - 1] + edges[b]))
            means.append(float(np.nanmean(v[ok][m])))
            counts.append(int(m.sum()))
    ax.plot(mids, means, color=t["s2"], linewidth=2.0, label="wet snow accretion")
    ax.axvspan(0.0, 2.0, color=t["s2"], alpha=0.12)
    ax.text(
        1.0, max(means) * 0.92, "0 to +2 °C", ha="center", fontsize=8.5, color=t["s2"]
    )
    ax2 = ax.twinx()
    ax2.plot(
        mids,
        np.array(counts) / sum(counts),
        color=t["ink2"],
        linewidth=1.0,
        linestyle=":",
        label="share of cell-days",
    )
    ax2.set_ylabel("share of cell-days", color=t["ink2"], fontsize=9)
    ax2.tick_params(colors=t["ink2"], labelsize=8)
    ax2.grid(False)
    ax.set_xlabel("mean air temperature, °C")
    ax.set_ylabel("mean accretion")
    legend(ax, t, loc="upper left")
    title(
        ax, "The hazard sits in a two-degree band; most of the country was not in it", t
    )
    save(fig, "austria-wet-snow", mode)


# ---------------------------------------------------------------------------
# 7. Frost heave has an optimum, not a threshold
# ---------------------------------------------------------------------------
def fig_frost_heave(D, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 3.8))
    shape = D["grid"]["Frost heave"].shape
    v = unit(D["grid"]["Frost heave"]).ravel()
    tmin = np.broadcast_to(D["gf"]["t_min"], shape).ravel()
    ok = np.isfinite(tmin) & np.isfinite(v)
    edges = np.linspace(-22, 8, 40)
    idx = np.digitize(tmin[ok], edges)
    mids, means = [], []
    for b in range(1, len(edges)):
        m = idx == b
        if m.sum() > 40:
            mids.append(0.5 * (edges[b - 1] + edges[b]))
            means.append(float(np.nanmean(v[ok][m])))
    ax.plot(mids, means, "-o", color=t["s3"], linewidth=1.9, markersize=4)
    k = int(np.argmax(means))
    ax.axvline(mids[k], color=t["s2"], linewidth=1.2, linestyle="--")
    ax.text(
        mids[k],
        max(means) * 0.96,
        f"  peak near {mids[k]:.0f} °C",
        color=t["s2"],
        fontsize=9,
        va="top",
    )
    ax.set_xlabel("daily minimum air temperature, °C")
    ax.set_ylabel("mean frost heave")
    title(ax, "Hard freezing stops the water moving, so the damage falls away", t)
    save(fig, "austria-frost-heave", mode)


# ---------------------------------------------------------------------------
# 8. The one model that knows which way the line runs
# ---------------------------------------------------------------------------
def fig_conductor_heating(D, mode):
    fig, ax, t = styled(mode, figsize=(7.4, 3.8))
    v = unit(D["lines"]["Conductor heating"])
    bearing = np.asarray(D["lf"]["bearing"], float)
    mean = np.nanmean(v, axis=0)
    rel = np.abs(((bearing - 270.0 + 180.0) % 360.0) - 180.0)
    edges = np.linspace(0, 180, 19)
    idx = np.digitize(rel, edges)
    mids, means = [], []
    for b in range(1, len(edges)):
        m = idx == b
        if m.sum() > 8:
            mids.append(0.5 * (edges[b - 1] + edges[b]))
            means.append(float(np.nanmean(mean[m])))
    ax.plot(mids, means, "-o", color=t["s1"], linewidth=1.9, markersize=5)
    ax.set_xlabel("angle between the span and the prevailing westerly, degrees")
    ax.set_ylabel("mean conductor heating")
    ax.set_xticks([0, 45, 90, 135, 180])
    title(ax, "A span lying along the wind sits in its own wake", t)
    save(fig, "austria-conductor-heating", mode)


FIGURES = (
    fig_elevation_signature,
    fig_window,
    fig_elevation_bands,
    fig_asset_exposure,
    fig_galloping,
    fig_wet_snow,
    fig_frost_heave,
    fig_conductor_heating,
)


def main() -> None:
    D = load()
    for mode in ("light", "dark"):
        for f in FIGURES:
            f(D, mode)
    print(f"{len(FIGURES) * 2} figures written to {OUT}")


if __name__ == "__main__":
    main()
