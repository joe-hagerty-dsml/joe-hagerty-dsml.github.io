"""H3 hazard maps over real distribution circuits.

Run with the rsk checkout's interpreter, which carries pandapower, pyproj,
h3, plat and the hazard kernels together:

    ~/Documents/repos/rsk/.venv/bin/python tools/build_circuit_maps.py

Three things here are real and one is not, and the captions say which.

Real: the circuit geometry, which is pandapower's ``mv_oberrhein`` - a
179-bus medium-voltage distribution network in the Upper Rhine with 108.7 km
of line and genuine WGS84 coordinates - and the IEEE European LV Test
Feeder, 907 buses, transformed out of British National Grid onto its actual
location near Manchester. Real: the H3 tessellation. Real: the hazard
physics, which is the shipped kernel each pipeline calls.

Synthetic: the weather. Driving these models properly needs gridded forcing
this script has no business downloading, so a storm is constructed with
plausible structure - a front crossing the region, wind falling off with
distance from the track - and run through the real kernels. The shapes are
the models'. The storm is not a storm that happened.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["svg.hashsalt"] = "jh-circuits"

import h3  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandapower.networks as pn  # noqa: E402
import plat  # noqa: E402
import matplotlib.patheffects as pe  # noqa: E402
from matplotlib.collections import LineCollection, PolyCollection  # noqa: E402
from plat import palette as plat_palette  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "assets" / "fig" / "circuits"
MAPS = Path(__file__).resolve().parent.parent / "maps"

THEME = {
    "light": {"surface": "#fcfcfb", "ink": "#0b0b0b", "ink2": "#52514e", "grid": "#e1e0d9",
              "line": "#2b2b2b", "s1": "#2a78d6", "s2": "#eb6834", "s3": "#1baf7a"},
    "dark": {"surface": "#1a1a19", "ink": "#ffffff", "ink2": "#c3c2b7", "grid": "#2c2c2a",
             "line": "#e8e8e3", "s1": "#3987e5", "s2": "#d95926", "s3": "#199e70"},
}

H3_RES = 9  # the platform's canonical grid, ~330 m across


# ----------------------------------------------------------------------
# circuit
# ----------------------------------------------------------------------
@dataclass
class Circuit:
    name: str
    bus_lon: np.ndarray
    bus_lat: np.ndarray
    segments: list  # list of (N,2) arrays of lon/lat
    line_km: float


def _coords(series):
    out = []
    for item in series:
        if item is None or (isinstance(item, float) and np.isnan(item)):
            out.append(None)
            continue
        geo = json.loads(item) if isinstance(item, str) else item
        out.append(geo["coordinates"] if isinstance(geo, dict) else geo)
    return out


def load_oberrhein() -> Circuit:
    """A real MV distribution network, already in WGS84."""
    net = pn.mv_oberrhein()
    pts = _coords(net.bus.geo)
    lon = np.array([p[0] if p else np.nan for p in pts])
    lat = np.array([p[1] if p else np.nan for p in pts])
    index = {b: i for i, b in enumerate(net.bus.index)}
    segs = []
    for _, row in net.line.iterrows():
        a, b = index.get(row.from_bus), index.get(row.to_bus)
        if a is None or b is None:
            continue
        if np.isnan(lon[a]) or np.isnan(lon[b]):
            continue
        segs.append(np.array([[lon[a], lat[a]], [lon[b], lat[b]]]))
    return Circuit("mv_oberrhein", lon, lat, segs, float(net.line.length_km.sum()))


def load_ieee_lv() -> Circuit:
    """The IEEE European LV Test Feeder, moved out of British National Grid."""
    import pyproj

    net = pn.ieee_european_lv_asymmetric()
    tf = pyproj.Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
    pts = _coords(net.bus.geo)
    lon, lat = [], []
    for p in pts:
        if p is None:
            lon.append(np.nan); lat.append(np.nan); continue
        x, y = tf.transform(p[0], p[1])
        lon.append(x); lat.append(y)
    lon, lat = np.array(lon), np.array(lat)
    index = {b: i for i, b in enumerate(net.bus.index)}
    segs = []
    for _, row in net.line.iterrows():
        a, b = index.get(row.from_bus), index.get(row.to_bus)
        if a is None or b is None or np.isnan(lon[a]) or np.isnan(lon[b]):
            continue
        segs.append(np.array([[lon[a], lat[a]], [lon[b], lat[b]]]))
    return Circuit("IEEE European LV Test Feeder", lon, lat, segs,
                   float(net.line.length_km.sum()))


def cover(circuit: Circuit, res: int = H3_RES, pad: float = 0.012) -> list[str]:
    """Every H3 cell the circuit touches, plus a margin."""
    lon, lat = circuit.bus_lon, circuit.bus_lat
    ok = ~np.isnan(lon)
    poly = h3.LatLngPoly(
        [(lat[ok].min() - pad, lon[ok].min() - pad), (lat[ok].min() - pad, lon[ok].max() + pad),
         (lat[ok].max() + pad, lon[ok].max() + pad), (lat[ok].max() + pad, lon[ok].min() - pad)]
    )
    return sorted(h3.polygon_to_cells(poly, res))


# ----------------------------------------------------------------------
# forcing: a constructed storm, run through the shipped kernels
# ----------------------------------------------------------------------
def storm_field(cells: list[str], n_days: int = 12, seed: int = 7):
    """Wind and temperature per cell per day for a front crossing the region.

    Structure only: a track that moves west to east, wind decaying with
    perpendicular distance from it, and a temperature dip as the front
    passes. No observation is being reproduced.
    """
    rng = np.random.default_rng(seed)
    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    lat, lon = ll[:, 0], ll[:, 1]
    lon0, lon1 = lon.min(), lon.max()
    span = max(lon1 - lon0, 1e-6)

    wind = np.zeros((n_days, len(cells)))
    temp = np.zeros((n_days, len(cells)))
    for d in range(n_days):
        # Front centre sweeps across and a little north over the window.
        cx = lon0 - 0.35 * span + (1.7 * span) * d / max(n_days - 1, 1)
        cy = lat.mean() + 0.02 * (d - n_days / 2) / n_days
        dist = np.hypot((lon - cx) / span, (lat - cy) / max(np.ptp(lat), 1e-6) * 0.6)
        peak = 26.0 * np.exp(-(((d - n_days * 0.45) / (n_days * 0.16)) ** 2))
        wind[d] = 3.5 + peak * np.exp(-(dist**2) / 0.14) + rng.normal(0, 0.6, len(cells))
        temp[d] = (
            6.0
            - 7.5 * np.exp(-(dist**2) / 0.30)
            + 2.0 * np.sin(2 * np.pi * d / n_days)
            + rng.normal(0, 0.35, len(cells))
        )
    return np.clip(wind, 0.0, None), temp


def ice_load_field(wind, temp):
    """Accumulated icing exposure, from the galloping model's own inputs.

    Deposit eccentricity is the shipped kernel. The load proxy is the
    accretion opportunity integrated over the window, which is what the Ice
    gold hands to galloping.
    """
    import hazard_platform.hazards.galloping.kernels as gk
    from hazard_platform.hazards.galloping.config import IceShapeConfig

    c = IceShapeConfig()
    ecc = np.vstack([
        gk.ice_eccentricity(
            temp[d], wind[d], glaze_temp_c=c.glaze_temp_c, glaze_sigma_c=c.glaze_sigma_c,
            wind_reference_mps=c.eccentricity_wind_reference_mps,
        )
        for d in range(temp.shape[0])
    ])
    # Accretion needs liquid water and a surface below freezing: strongest
    # just below zero, absent when it is warm or very cold.
    opportunity = np.exp(-((temp + 1.0) ** 2) / 8.0) * (temp < 2.0)
    load = np.cumsum(opportunity * np.clip(wind / 8.0, 0.2, 2.0), axis=0) * 0.45
    return ecc, load


# ----------------------------------------------------------------------
# rendering
# ----------------------------------------------------------------------
def _hex_polys(cells: list[str]) -> list[np.ndarray]:
    return [np.array([(lng, lat) for lat, lng in h3.cell_to_boundary(c)]) for c in cells]


def _scale(values: np.ndarray, mode: str, kind: str = "sequential"):
    """plat's own colour scale, so the maps here and the interactive ones
    drawn by plat agree on what a value looks like."""
    lo, hi = float(np.nanmin(values)), float(np.nanmax(values))
    if hi - lo < 1e-12:
        hi = lo + 1.0
    fn = plat.diverging if kind == "diverging" else plat.sequential
    return fn((lo, hi), mode)


def _rgba(scale, values: np.ndarray) -> np.ndarray:
    out = np.asarray(scale.to_rgba(np.asarray(values, dtype=float)), dtype=float)
    return out / 255.0 if out.max() > 1.5 else out


def map_axes(ax, t, circuit: Circuit, cells, values, mode, *, kind="sequential",
             line_width=1.0, show_buses=True):
    scale = _scale(values, mode, kind)
    hexes = PolyCollection(_hex_polys(cells), facecolors=_rgba(scale, values),
                           edgecolors=_rgba(scale, values), linewidths=0.35, zorder=1)
    hexes.set_rasterized(True)
    ax.add_collection(hexes)
    lines = LineCollection(circuit.segments, colors=t["line"], linewidths=line_width,
                           alpha=0.95, zorder=3)
    lines.set_path_effects(
        [pe.Stroke(linewidth=line_width + 1.6, foreground=t["surface"], alpha=0.75), pe.Normal()]
    )
    ax.add_collection(lines)
    if show_buses:
        ok = ~np.isnan(circuit.bus_lon)
        ax.scatter(circuit.bus_lon[ok], circuit.bus_lat[ok], s=3.0, c=t["line"],
                   linewidths=0, zorder=4, alpha=0.8)
    polys = _hex_polys(cells)
    allpts = np.vstack(polys)
    ax.set_xlim(allpts[:, 0].min(), allpts[:, 0].max())
    ax.set_ylim(allpts[:, 1].min(), allpts[:, 1].max())
    ax.set_aspect(1.0 / np.cos(np.radians(float(np.nanmean(circuit.bus_lat)))))
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color(t["grid"])
    return scale


def colorbar(fig, ax, scale, t, label):
    import matplotlib as mpl
    lo, hi = scale.domain
    xs = np.linspace(lo, hi, 128)
    cmap = mpl.colors.ListedColormap(_rgba(scale, xs))
    sm = mpl.cm.ScalarMappable(norm=mpl.colors.Normalize(lo, hi), cmap=cmap)
    cb = fig.colorbar(sm, ax=ax, fraction=0.035, pad=0.015)
    cb.set_label(label, color=t["ink2"], fontsize=9)
    cb.ax.tick_params(colors=t["ink2"], labelsize=8)
    cb.outline.set_edgecolor(t["grid"])
    return cb


def new_fig(mode, figsize, nrows=1, ncols=1, **kw):
    t = THEME[mode]
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, facecolor=t["surface"], **kw)
    for ax in np.atleast_1d(axes).ravel():
        ax.set_facecolor(t["surface"])
    return fig, axes, t


def save(fig, name, mode):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f"{name}-{mode}.svg", format="svg", metadata={"Date": None},
                bbox_inches="tight", pad_inches=0.06, dpi=170)
    plt.close(fig)


def title(ax, text, t, size=10.5):
    ax.set_title(text, color=t["ink"], fontsize=size, loc="left", pad=7)


# ----------------------------------------------------------------------
# figures
# ----------------------------------------------------------------------
def galloping_onset(cells, wind, temp):
    """Run the galloping chain over the whole grid, day by day."""
    import hazard_platform.hazards.galloping.kernels as gk
    from hazard_platform.hazards.galloping.config import (
        IceShapeConfig,
        WindConfig,
    )

    ish, wc = IceShapeConfig(), WindConfig()
    ecc, load = ice_load_field(wind, temp)
    n_days, n = wind.shape
    onset = np.zeros((n_days, n))
    for d in range(n_days):
        margin = gk.den_hartog_margin(
            ecc[d], load[d], lift_slope_gain=ish.lift_slope_gain,
            drag_coefficient=ish.drag_coefficient, load_reference=ish.load_reference,
            thickness_symmetry_scale=ish.thickness_symmetry_scale,
        )
        unstable = gk.instability(margin, scale=ish.instability_scale)
        window = gk.galloping_wind_window(
            wind[d], low_mps=wc.low_mps, high_mps=wc.high_mps,
            edge_sigma_mps=wc.edge_sigma_mps,
        )
        presence = np.clip(load[d] / ish.ice_presence_reference, 0.0, 1.0)
        onset[d] = gk.galloping_onset(
            unstable, window, presence, np.zeros(n), shelter_weight=wc.shelter_weight
        )
    return onset, load


def fig_circuit_grid(mode, circuit, cells, onset, load, peak):
    """The circuit sitting on the hazard grid, at the worst day."""
    fig, axes, t = new_fig(mode, (9.6, 4.6), ncols=2)
    left, right = axes
    s1 = map_axes(left, t, circuit, cells, load[peak], mode)
    colorbar(fig, left, s1, t, "accumulated ice load")
    title(left, "Ice load on day of peak accretion", t)
    s2 = map_axes(right, t, circuit, cells, onset[peak], mode)
    colorbar(fig, right, s2, t, "galloping onset")
    title(right, "Galloping onset, same cells, same day", t)
    fig.suptitle(
        f"{circuit.name} · {len(cells):,} H3 r{H3_RES} cells · {circuit.line_km:.0f} km of line",
        color=t["ink2"], fontsize=9.5, x=0.012, ha="left", y=1.02,
    )
    save(fig, "circuit-hazard-grid", mode)


def fig_time_cube(mode, circuit, cells, onset, days=(2, 4, 5, 6, 7, 9)):
    """The same grid across the storm, which is the axis a map loses."""
    fig, axes, t = new_fig(mode, (10.2, 6.2), nrows=2, ncols=3)
    vmax = float(onset.max())
    scale = plat.sequential((0.0, vmax), mode)
    for ax, d in zip(np.ravel(axes), days, strict=True):
        hexes = PolyCollection(_hex_polys(cells), facecolors=_rgba(scale, onset[d]),
                               edgecolors=_rgba(scale, onset[d]), linewidths=0.3, zorder=1)
        hexes.set_rasterized(True)
        ax.add_collection(hexes)
        lines = LineCollection(circuit.segments, colors=t["line"], linewidths=0.7,
                               alpha=0.95, zorder=3)
        lines.set_path_effects(
            [pe.Stroke(linewidth=2.0, foreground=t["surface"], alpha=0.7), pe.Normal()]
        )
        ax.add_collection(lines)
        pts = np.vstack(_hex_polys(cells))
        ax.set_xlim(pts[:, 0].min(), pts[:, 0].max())
        ax.set_ylim(pts[:, 1].min(), pts[:, 1].max())
        ax.set_aspect(1.0 / np.cos(np.radians(float(np.nanmean(circuit.bus_lat)))))
        ax.set_xticks([]); ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color(t["grid"])
        share = 100.0 * float((onset[d] > 0.25 * vmax).mean())
        title(ax, f"day {d}   ·   {share:4.1f}% of cells elevated", t, size=9.5)
    fig.suptitle(
        "One cell, twelve days: the axis a single map throws away",
        color=t["ink"], fontsize=11.5, x=0.012, ha="left", y=0.995,
    )
    save(fig, "circuit-time-cube", mode)


def fig_cell_history(mode, circuit, cells, onset, wind, temp, load):
    """Pull one cell out of the cube and show why its index moved."""
    # The cell that peaks highest, which is the one an operator would ask about.
    worst = int(np.argmax(onset.max(axis=0)))
    d = np.arange(onset.shape[0])
    fig, axes, t = new_fig(mode, (9.6, 4.4), ncols=2,
                           gridspec_kw={"width_ratios": [1.05, 1.5]})
    left, right = axes

    peak_day = int(np.argmax(onset[:, worst]))
    s = map_axes(left, t, circuit, cells, onset[peak_day], mode, line_width=0.7,
                 show_buses=False)
    poly = _hex_polys([cells[worst]])[0]
    left.plot(*np.vstack([poly, poly[:1]]).T, color=t["s2"], linewidth=2.2, zorder=6)
    title(left, f"cell {cells[worst][:9]}…, day {peak_day}", t)

    right.plot(d, wind[:, worst], color=t["s1"], linewidth=2.0, label="wind (m/s)")
    right.plot(d, temp[:, worst], color=t["s3"], linewidth=2.0, label="temperature (°C)")
    right.plot(d, load[:, worst], color=t["ink2"], linewidth=1.8, linestyle="--",
               label="ice load (index)")
    ax2 = right.twinx()
    ax2.fill_between(d, 0, onset[:, worst], color=t["s2"], alpha=0.22, linewidth=0)
    ax2.plot(d, onset[:, worst], color=t["s2"], linewidth=2.4, label="galloping onset")
    ax2.set_ylabel("galloping onset", color=t["ink2"], fontsize=9)
    ax2.tick_params(colors=t["ink2"], labelsize=8)
    for sp in list(right.spines.values()) + list(ax2.spines.values()):
        sp.set_color(t["grid"])
    right.set_facecolor(t["surface"])
    right.grid(True, color=t["grid"], linewidth=0.8, alpha=0.9)
    right.set_axisbelow(True)
    right.tick_params(colors=t["ink2"], labelsize=8.5)
    right.set_xlabel("day", color=t["ink2"], fontsize=9)
    h1, l1 = right.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    leg = right.legend(h1 + h2, l1 + l2, frameon=False, fontsize=8.5, loc="upper left")
    for txt in leg.get_texts():
        txt.set_color(t["ink2"])
    title(right, "Onset peaks before the wind does, and falls while ice is still accruing", t,
          size=10)
    save(fig, "circuit-cell-history", mode)


# ----------------------------------------------------------------------
# rsk: hazard on the grid becomes capital allocated to assets
# ----------------------------------------------------------------------
def risk_chain(circuit: Circuit, cells: list[str], onset: np.ndarray, seed: int = 11):
    """Drive the real rsk pipelines: fragility, loss, Euler allocation.

    Each bus is an asset. It inherits the hazard of the H3 cell it sits in,
    which is exactly how rsk consumes hzrd: snap to the grid, then read.
    """
    import pandas as pd
    from rsk.allocation import AllocationConfig, AllocationPipeline
    from rsk.fragility import FragilityConfig, FragilityPipeline
    from rsk.loss import LossConfig, LossPipeline

    rng = np.random.default_rng(seed)
    ok = ~np.isnan(circuit.bus_lon)
    idx = np.flatnonzero(ok)
    cell_of = {c: i for i, c in enumerate(cells)}
    # Snap each bus to its H3 cell, then take that cell's worst day.
    worst = onset.max(axis=0)
    bus_cells = [h3.latlng_to_cell(circuit.bus_lat[i], circuit.bus_lon[i], H3_RES) for i in idx]
    bus_hazard = np.array([worst[cell_of[c]] if c in cell_of else 0.0 for c in bus_cells])

    asset_id = [f"bus_{i:03d}" for i in idx]
    # Capacity stands in for how much load sits behind each node.
    capacity = np.round(rng.lognormal(mean=0.55, sigma=0.75, size=len(idx)), 3)

    # rsk resolves a fragility curve from the asset class triple, so all
    # three columns have to be present even when one value covers the fleet.
    registry = pd.DataFrame({
        "asset_id": asset_id, "capacity_mw": capacity,
        "asset_type": ["overhead_line"] * len(idx),
        "asset_subtype": ["distribution"] * len(idx),
        "voltage_class": ["mv"] * len(idx),
    })
    asset_hazard = pd.DataFrame({
        "asset_id": asset_id, "date": ["2026-01-15"] * len(idx),
        "asset_hazard_index": bus_hazard,
    })

    impact = FragilityPipeline(FragilityConfig()).run(asset_hazard, registry, hazard="wind")
    lcfg = LossConfig(n_sims=20_000, seed=seed)
    loss = LossPipeline(lcfg).run(impact, registry)
    alloc = AllocationPipeline(AllocationConfig()).run(loss, registry, loss_config=lcfg)
    return idx, bus_hazard, capacity, loss, alloc


def fig_risk_allocation(mode, circuit, cells, onset, chain):
    idx, bus_hazard, capacity, loss, alloc = chain
    # Euler-allocated capital, straight out of AllocationPipeline.
    table = alloc.asset_rate
    col = "capital_alloc_usd"
    contrib = table.set_index("asset_id")[col]
    values = np.array([contrib.get(f"bus_{i:03d}", 0.0) for i in idx], dtype=float)

    fig, axes, t = new_fig(mode, (9.8, 4.6), ncols=2,
                           gridspec_kw={"width_ratios": [1.25, 1.0]})
    left, right = axes

    # Hazard surface underneath, assets sized by what they contribute.
    scale = plat.sequential((0.0, float(onset.max())), mode)
    hexes = PolyCollection(_hex_polys(cells), facecolors=_rgba(scale, onset.max(axis=0)),
                           edgecolors=_rgba(scale, onset.max(axis=0)), linewidths=0.3, zorder=1)
    hexes.set_rasterized(True)
    left.add_collection(hexes)
    lines = LineCollection(circuit.segments, colors=t["line"], linewidths=0.8, alpha=0.9, zorder=3)
    lines.set_path_effects([pe.Stroke(linewidth=2.2, foreground=t["surface"], alpha=0.7), pe.Normal()])
    left.add_collection(lines)
    share = values / max(values.sum(), 1e-9)
    left.scatter(circuit.bus_lon[idx], circuit.bus_lat[idx],
                 s=12 + 900 * share, c=t["s2"], alpha=0.85,
                 edgecolors=t["surface"], linewidths=0.6, zorder=5)
    pts = np.vstack(_hex_polys(cells))
    left.set_xlim(pts[:, 0].min(), pts[:, 0].max()); left.set_ylim(pts[:, 1].min(), pts[:, 1].max())
    left.set_aspect(1.0 / np.cos(np.radians(float(np.nanmean(circuit.bus_lat)))))
    left.set_xticks([]); left.set_yticks([])
    for s in left.spines.values():
        s.set_color(t["grid"])
    title(left, "Buses sized by allocated capital", t)

    # Concentration: how much of the tail sits in how few assets.
    order = np.argsort(values)[::-1]
    cum = np.cumsum(values[order]) / max(values.sum(), 1e-9)
    x = np.arange(1, len(cum) + 1) / len(cum) * 100
    right.plot(x, 100 * cum, color=t["s2"], linewidth=2.4)
    right.plot([0, 100], [0, 100], color=t["ink2"], linewidth=1.2, linestyle="--",
               label="even across assets")
    for frac in (10, 20):
        k = max(int(len(cum) * frac / 100) - 1, 0)
        right.annotate(f"top {frac}% of buses → {100 * cum[k]:.0f}% of the tail",
                       xy=(frac, 100 * cum[k]), xytext=(10, -16), textcoords="offset points",
                       color=t["ink2"], fontsize=8.5,
                       arrowprops=dict(arrowstyle="-", color=t["grid"], linewidth=0.9))
    right.set_facecolor(t["surface"]); right.grid(True, color=t["grid"], linewidth=0.8, alpha=0.9)
    right.set_axisbelow(True); right.tick_params(colors=t["ink2"], labelsize=8.5)
    for s in right.spines.values():
        s.set_color(t["grid"])
    right.set_xlabel("buses, ranked by contribution (%)", color=t["ink2"], fontsize=9)
    right.set_ylabel("cumulative share of the tail (%)", color=t["ink2"], fontsize=9)
    leg = right.legend(frameon=False, fontsize=8.5, loc="lower right")
    for txt in leg.get_texts():
        txt.set_color(t["ink2"])
    title(right, "How concentrated the tail actually is", t)
    fig.tight_layout()
    save(fig, "circuit-risk-allocation", mode)
    return col, values


# ----------------------------------------------------------------------
# interactive, drawn by plat itself
# ----------------------------------------------------------------------
def interactive_maps(circuit: Circuit, cells, onset, chain):
    """Emit plat's own WebGL maps alongside the static panels.

    These are the real article: pan, zoom, hover. They are kept out of the
    page body because plat's output loads deck.gl and maplibre from a CDN,
    and the rest of this site deliberately fetches nothing at view time.
    """
    MAPS.mkdir(parents=True, exist_ok=True)
    idx, bus_hazard, capacity, loss, alloc = chain
    cell_arr = np.array(cells, dtype=object)
    written = []

    for mode in ("light", "dark"):
        m = plat.Map(
            title="Galloping onset over mv_oberrhein",
            subtitle=f"H3 r{H3_RES} · {len(cells):,} cells · worst day of a constructed storm",
            mode=mode,
        )
        m.add(plat.HexLayer(name="Galloping onset",
                            frame=plat.HexFrame(cell_arr, onset.max(axis=0))),
              legend="onset")
        m.add(plat.PathLayer(name="Circuit",
                             frame=plat.PathFrame([s.tolist() for s in circuit.segments])))
        path = MAPS / f"circuit-hazard-{mode}.html"
        m.save(str(path))
        written.append(path)

        table = alloc.asset_rate.set_index("asset_id")["capital_alloc_usd"]
        vals = np.array([table.get(f"bus_{i:03d}", 0.0) for i in idx], dtype=float)
        r = plat.Map(title="Allocated capital by bus",
                     subtitle="Euler contributions from rsk, on the same circuit", mode=mode)
        r.add(plat.HexLayer(name="Galloping onset",
                            frame=plat.HexFrame(cell_arr, onset.max(axis=0))), legend="onset")
        r.add(plat.PointLayer(
            name="Buses",
            frame=plat.PointFrame(circuit.bus_lon[idx], circuit.bus_lat[idx], vals)),
            legend="USD")
        path = MAPS / f"circuit-risk-{mode}.html"
        r.save(str(path))
        written.append(path)
    return written


def main() -> None:
    circuit = load_oberrhein()
    cells = cover(circuit)
    wind, temp = storm_field(cells)
    onset, load = galloping_onset(cells, wind, temp)
    peak = int(np.argmax(onset.mean(axis=1)))
    chain = risk_chain(circuit, cells, onset)

    for mode in ("light", "dark"):
        fig_circuit_grid(mode, circuit, cells, onset, load, peak)
        fig_time_cube(mode, circuit, cells, onset)
        fig_cell_history(mode, circuit, cells, onset, wind, temp, load)
        fig_risk_allocation(mode, circuit, cells, onset, chain)
    print(f"  4 static figures x 2 modes -> {OUT}")

    try:
        paths = interactive_maps(circuit, cells, onset, chain)
        print(f"  {len(paths)} interactive maps -> {MAPS}")
    except Exception as exc:
        print(f"  interactive maps FAILED: {type(exc).__name__}: {exc}")

    print(f"  circuit: {circuit.name}, {len(cells):,} H3 r{H3_RES} cells, "
          f"{circuit.line_km:.0f} km of line, peak day {peak}")


if __name__ == "__main__":
    main()
