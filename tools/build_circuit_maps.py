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
    segments: list  # list of (N,2) arrays of lon/lat, the surveyed routes
    line_km: float
    inventory: object = None  # circuit_assets.Inventory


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
    """A real MV distribution network, already in WGS84.

    The line table carries surveyed routes - two to nine vertices apiece,
    following roads and field boundaries. An earlier version of this drew
    straight lines between bus coordinates and threw that away, which put
    the conductor somewhere it is not and therefore sampled the terrain
    somewhere it is not either.
    """
    import circuit_assets

    net = pn.mv_oberrhein()
    pts = _coords(net.bus.geo)
    lon = np.array([p[0] if p else np.nan for p in pts])
    lat = np.array([p[1] if p else np.nan for p in pts])
    index = {b: i for i, b in enumerate(net.bus.index)}
    segs = []
    for _, row in net.line.iterrows():
        route = _coords([row.geo])[0]
        if route and len(route) >= 2:
            segs.append(np.asarray(route, dtype=float))
            continue
        a, b = index.get(row.from_bus), index.get(row.to_bus)
        if a is None or b is None or np.isnan(lon[a]) or np.isnan(lon[b]):
            continue
        segs.append(np.array([[lon[a], lat[a]], [lon[b], lat[b]]]))
    return Circuit(
        "mv_oberrhein", lon, lat, segs, float(net.line.length_km.sum()),
        inventory=circuit_assets.build(net),
    )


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
# forcing: real terrain, real weather, the platform's own terrain kernels
# ----------------------------------------------------------------------
def real_forcing(cells: list[str]):
    """Per-cell wind and temperature for a real storm over real terrain.

    The weather is ERA5 for 24 November to 6 December 2023, when the Upper
    Rhine turned cold and wet and iced up on the first. ERA5 is a ~25 km
    grid, so over a 14 km region it is effectively one number per day, and
    everything spatial in the result comes from the terrain instead.

    That is not a shortcut around missing data. It is the platform's own
    design: regional forcing arrives coarse, and the resolution and wind
    engines resolve it onto the hazard grid. Here that means the shipped
    wind kernels - roughness, slope, topographic position, exposure - over a
    real Copernicus DEM, and the platform's own lapse rate for temperature.
    """
    import hazard_platform.hazards.wind.kernels as wk
    from fetch_forcing import build

    forcing = build(cells)
    elev = np.asarray(forcing["elevation_m"], dtype=float)
    daily = forcing["daily"]
    days = daily["time"]
    n_days, n = len(days), len(cells)

    # Terrain descriptors from the DEM. Slope and topographic position come
    # from the elevation of each cell against its H3 neighbors, which is
    # the same k-ring the spatial framework uses.
    index = {c: i for i, c in enumerate(cells)}
    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    neighbor_mean = np.empty(n)
    slope_rad = np.empty(n)
    for i, c in enumerate(cells):
        ring = [index[d] for d in h3.grid_disk(c, 1) if d in index and d != c]
        if not ring:
            neighbor_mean[i] = elev[i]
            slope_rad[i] = 0.0
            continue
        neighbor_mean[i] = elev[ring].mean()
        # Rise over run against the neighbor centers, ~330 m apart at r9.
        drop = np.abs(elev[i] - elev[ring]).max()
        slope_rad[i] = np.arctan2(drop, 330.0)

    tpi = elev - neighbor_mean  # positive on ridges, negative in valleys
    position = wk.topographic_position_weight(tpi)
    # Roughness from land cover is not in the DEM, so it is held at the
    # open-country reference and the terrain signal comes from relief alone.
    f_r = wk.roughness_factor(np.full(n, 0.03))
    f_s = wk.slope_factor(slope_rad, position=position)
    f_e = wk.exposure_factor(f_r, f_s)

    LAPSE_C_PER_M = -0.0065  # hazard_platform.foundation.resolution default
    reference_elev = float(np.median(elev))

    wind = np.empty((n_days, n))
    temp = np.empty((n_days, n))
    precip = np.empty((n_days, n))
    for d in range(n_days):
        regional = float(daily["wind_speed_10m_max"][d]) / 3.6  # km/h -> m/s
        wind[d] = wk.terrain_adjusted_speed(np.full(n, regional), f_e)
        temp[d] = float(daily["temperature_2m_mean"][d]) + LAPSE_C_PER_M * (
            elev - reference_elev
        )
        precip[d] = float(daily["precipitation_sum"][d])
    return {
        "days": days, "wind": wind, "temp": temp, "precip": precip,
        "elevation": elev, "exposure": f_e, "source": forcing["source"],
        "daily": daily,
        # Carried so the network view can be built from the same DEM patch
        # and the same temperature datum. Re-deriving either would make the
        # two views differ for reasons that are not about location.
        "dem_grid": forcing["dem_grid"],
        "reference_elev": reference_elev,
    }


def ice_load_field(wind, temp, precip=None):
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
    # Accretion needs liquid water arriving at a surface near freezing, so
    # the opportunity is gated on real precipitation rather than inferred
    # from temperature alone.
    opportunity = np.exp(-((temp + 1.0) ** 2) / 8.0) * (temp < 2.0)
    if precip is not None:
        opportunity = opportunity * np.clip(np.asarray(precip) / 2.0, 0.0, 2.0)
    load = np.cumsum(opportunity * np.clip(wind / 8.0, 0.2, 2.0), axis=0) * 0.45
    return ecc, load


# ----------------------------------------------------------------------
# rendering
# ----------------------------------------------------------------------
def _hex_polys(cells: list[str]) -> list[np.ndarray]:
    return [np.array([(lng, lat) for lat, lng in h3.cell_to_boundary(c)]) for c in cells]


def _scale(values: np.ndarray, mode: str, kind: str = "sequential"):
    """plat's own color scale, so the maps here and the interactive ones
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
def galloping_onset(cells, wind, temp, precip=None):
    """Run the galloping chain over the whole grid, day by day."""
    import hazard_platform.hazards.galloping.kernels as gk
    from hazard_platform.hazards.galloping.config import (
        IceShapeConfig,
        WindConfig,
    )

    ish, wc = IceShapeConfig(), WindConfig()
    ecc, load = ice_load_field(wind, temp, precip)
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


def fig_time_cube(mode, circuit, cells, onset, labels=None, days=None):
    """The same grid across the storm, which is the axis a map loses."""
    vmax = float(onset.max())
    if days is None:
        # Six days around the event rather than six fixed indices: the two
        # days either side of the peak, plus the quietest day for contrast.
        mean = onset.mean(axis=1)
        peak = int(np.argmax(mean))
        picks = sorted({max(peak - 4, 0), max(peak - 2, 0), max(peak - 1, 0),
                        peak, min(peak + 1, onset.shape[0] - 1),
                        min(peak + 3, onset.shape[0] - 1)})
        while len(picks) < 6:
            for cand in range(onset.shape[0]):
                if cand not in picks:
                    picks.append(cand)
                    break
            picks = sorted(set(picks))
        days = tuple(picks[:6])
    fig, axes, t = new_fig(mode, (10.2, 6.2), nrows=2, ncols=3)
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
        lbl = labels[d][5:] if labels is not None else f"day {d}"
        title(ax, f"{lbl}   ·   {share:4.1f}% of cells elevated", t, size=9.5)
    span = f"{labels[0][5:]} to {labels[-1][5:]}" if labels is not None else "the window"
    fig.suptitle(
        f"The same grid across {span}: the axis a single map throws away",
        color=t["ink"], fontsize=11.5, x=0.012, ha="left", y=0.995,
    )
    save(fig, "circuit-time-cube", mode)


def fig_cell_history(mode, circuit, cells, onset, wind, temp, load, labels=None):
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
    when = labels[peak_day][5:] if labels is not None else f"day {peak_day}"
    title(left, f"cell {cells[worst][:9]}…, {when}", t)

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
        # The domain is the index's own scale, not the data's range.
        #
        # Left to itself a sequential scale spans (min, max), which for this
        # field is (0.76, 0.96) - every cell reaches a high onset on the
        # worst day. The pale end of plat's light ramp is designed to recede
        # into the page because in a sequential encoding that end means
        # "near zero", and here it did not: it meant an onset of 0.76, which
        # is a dangerous value rendered as background. The map read as empty
        # and was, for its whole first life, telling the reader nothing.
        #
        # Galloping onset is a 0-to-1 index, so (0, 1) is the domain it
        # actually has, and a cell at 0.76 now draws like one.
        onset_scale = plat.sequential((0.0, 1.0), mode)
        m.add(plat.HexLayer(name="Galloping onset",
                            frame=plat.HexFrame(cell_arr, onset.max(axis=0)),
                            scale=onset_scale),
              legend="onset")
        inv = circuit.inventory
        m.add(plat.PathLayer(
            name="Underground cable",
            frame=plat.PathFrame([c["route"] for c in inv.cables]),
            color=plat.categorical(6, mode), width_m=18.0, opacity=0.45))
        m.add(plat.PathLayer(
            name="Overhead line",
            frame=plat.PathFrame([s["route"] for s in inv.spans]),
            color=plat.categorical(1, mode), width_m=42.0, opacity=0.95))
        path = MAPS / f"circuit-hazard-{mode}.html"
        m.save(str(path))
        written.append(path)

        table = alloc.asset_rate.set_index("asset_id")["capital_alloc_usd"]
        vals = np.array([table.get(f"bus_{i:03d}", 0.0) for i in idx], dtype=float)
        r = plat.Map(
            title="Allocated capital by bus",
            subtitle=("Euler contributions from rsk, on the same circuit · "
                      "marker area is capital, hue is identity"),
            mode=mode,
        )
        r.add(plat.HexLayer(name="Galloping onset",
                            frame=plat.HexFrame(cell_arr, onset.max(axis=0)),
                            scale=onset_scale), legend="onset")
        # Capital is a magnitude with a real zero, so it is carried by area:
        # twice the capital is twice the ink. Hue carries identity only.
        #
        # Shading these by value as well put them on the same blue ramp as
        # the onset grid they sit on, which is the one thing palette.py says
        # never to do - a repeated hue claims two quantities are the same,
        # and capital in dollars and a 0-to-1 onset index are not. The
        # markers also disappeared into the grid, which is what that rule is
        # protecting against.
        #
        # No legend: Map.add only builds one for a HexLayer, so the "USD"
        # that used to be passed here was discarded in silence. The encoding
        # is in the subtitle instead, which is where it can be read.
        r.add(plat.PointLayer(
            name="Buses",
            frame=plat.PointFrame(circuit.bus_lon[idx], circuit.bus_lat[idx], vals),
            color=plat.categorical(1, mode),
            radius_by_value=True,
            radius_m=560.0))
        path = MAPS / f"circuit-risk-{mode}.html"
        r.save(str(path))
        written.append(path)
    return written


def main() -> None:
    circuit = load_oberrhein()
    cells = cover(circuit)
    forcing = real_forcing(cells)
    wind, temp, precip = forcing["wind"], forcing["temp"], forcing["precip"]
    onset, load = galloping_onset(cells, wind, temp, precip)
    peak = int(np.argmax(onset.mean(axis=1)))
    chain = risk_chain(circuit, cells, onset)

    for mode in ("light", "dark"):
        fig_circuit_grid(mode, circuit, cells, onset, load, peak)
        fig_time_cube(mode, circuit, cells, onset, forcing["days"])
        fig_cell_history(mode, circuit, cells, onset, wind, temp, load, forcing["days"])
        fig_risk_allocation(mode, circuit, cells, onset, chain)
    print(f"  4 static figures x 2 modes -> {OUT}")

    try:
        paths = interactive_maps(circuit, cells, onset, chain)
        print(f"  {len(paths)} interactive maps -> {MAPS}")
        forcing["daily"] = __import__("json").loads(
            (Path(__file__).resolve().parent / "forcing-cache.json").read_text()
        )["daily"]
        cubes = model_cubes(cells, forcing)
        for mode in ("light", "dark"):
            tpath = build_terrain_page(circuit, forcing, mode)
        print(f"  terrain raster -> {tpath.name}")
        for mode in ("light", "dark"):
            path, summaries = build_cube_page(circuit, cells, forcing, cubes, mode)
        print(f"  space-time cube: {len(cubes)} models -> {path.name}")
        for name, sm in summaries.items():
            print(f"    {name:<22} {sm['drawn']:>7,} of "
                  f"{sm['cells'] * sm['times']:,} drawn ({100 * sm['occupancy']:.1f}%)")
    except Exception as exc:
        print(f"  interactive maps FAILED: {type(exc).__name__}: {exc}")

    e = forcing["elevation"]
    print(f"  circuit: {circuit.name}, {len(cells):,} H3 r{H3_RES} cells, "
          f"{circuit.line_km:.0f} km of line")
    print(f"  terrain: {e.min():.0f}-{e.max():.0f} m, exposure factor "
          f"{forcing['exposure'].min():.2f}-{forcing['exposure'].max():.2f}")
    print(f"  weather: {forcing['source']['window'][0]} to "
          f"{forcing['source']['window'][1]}, peak hazard on day {peak} "
          f"({forcing['days'][peak]})")



# ----------------------------------------------------------------------
# the space-time cube: every model, over the same grid and window
# ----------------------------------------------------------------------
def model_cubes(cells: list[str], forcing: dict) -> dict[str, np.ndarray]:
    """Run six hazard models over the real forcing, on the same grid.

    One cube per model, all sharing cells and days, so switching between
    them in the viewer compares like with like. Each is normalized to its
    own range because the models do not share units - what is being compared
    is where and when each one lights up, not whose number is larger.
    """
    import hazard_platform.hazards.corrosion.kernels as ck
    import hazard_platform.hazards.snow.kernels as sk
    import hazard_platform.hazards.wind.kernels as wk
    import hazard_platform.hazards.wind_fatigue.kernels as fk
    from hazard_platform.hazards.wind_fatigue.config import ConductorConfig, FlowConfig

    wind, temp, precip = forcing["wind"], forcing["temp"], forcing["precip"]
    daily = forcing.get("daily", {})
    n_days, n = wind.shape
    out: dict[str, np.ndarray] = {}

    onset, load = galloping_onset(cells, wind, temp, precip)
    out["Galloping onset"] = onset

    # Wind: gust dynamic pressure, which is the load rather than the speed.
    gust = wk.gust_speed(wind, np.full_like(wind, 1.45))
    out["Wind loading"] = wk.dynamic_pressure(gust)

    # Wet snow: the sticky band against real precipitation.
    rh_series = daily.get("relative_humidity_2m_mean")
    rh = (np.array(rh_series, dtype=float)[:, None] * np.ones((1, n))
          if rh_series else np.full((n_days, n), 88.0))
    band = np.vstack([sk.wet_snow_temp_band(temp[d]) for d in range(n_days)])
    stick = np.vstack([sk.sticking_efficiency(band[d], rh[d], wind[d]) for d in range(n_days)])
    out["Wet snow accretion"] = stick * np.clip(precip / 3.0, 0.0, 2.0)

    out["Ice load"] = load

    # Wind fatigue: cycles delivered inside the aeolian band.
    flow, cond = FlowConfig(), ConductorConfig()
    win = np.vstack([
        fk.aeolian_wind_window(wind[d], low_mps=flow.low_mps, high_mps=flow.high_mps,
                               edge_sigma_mps=flow.edge_sigma_mps)
        for d in range(n_days)
    ])
    freq = np.vstack([
        fk.vortex_shedding_frequency(wind[d], np.full(n, cond.default_diameter_m),
                                     strouhal=cond.strouhal)
        for d in range(n_days)
    ])
    out["Wind fatigue cycles"] = win * freq

    # Corrosion: time of wetness, the clock the whole model runs on.
    out["Time of wetness"] = np.vstack([
        ck.time_of_wetness_daily(rh[d], np.minimum(rh[d] + 7.0, 100.0), precip[d], temp[d])
        for d in range(n_days)
    ])
    return out


# What each model measures, shown under the chooser in the viewer. A
# selector listing six names tells a reader which is on screen and nothing
# about what its number means, which is the difference between a control and
# a label.
MODEL_NOTES = {
    "Galloping onset": (
        "Den Hartog instability against ice shape, wind band and deposit "
        "presence. Non-monotone in both drivers: the eccentricity term peaks "
        "and falls, so more ice can mean less galloping."
    ),
    "Wind loading": (
        "Gust dynamic pressure, which is the load a structure feels rather "
        "than the speed a station reports. Scales with the square of wind, "
        "so it is the most spatially concentrated field here."
    ),
    "Wet snow accretion": (
        "Sticking efficiency through the narrow band just above freezing, "
        "gated on real precipitation. Nearly everything is zero: snow that "
        "does not stick is not a load."
    ),
    "Ice load": (
        "Accretion opportunity accumulated over the window. The only "
        "monotone field in the set - it never decreases, which is exactly "
        "why onset does not follow it."
    ),
    "Wind fatigue cycles": (
        "Vortex shedding frequency inside the aeolian window. Damage is "
        "Miner's rule against an endurance limit, so cycles below the limit "
        "contribute nothing rather than a little."
    ),
    "Time of wetness": (
        "Hours per day the surface is wet enough for corrosion to run. The "
        "clock the whole corrosion model is driven by, which is why it "
        "saturates over most of the circuit."
    ),
}

CUBE_RES = 8  # one step coarser than the hazard grid


def coarsen(cells: list[str], values: np.ndarray, res: int = CUBE_RES):
    """Aggregate the grid up one H3 resolution for the cube.

    A volume is geometry in three dimensions, so the cost grows with cells
    *times* time steps *times* models, and at r9 the six cubes here come to
    154,000 polygons and a five-megabyte page. One step coarser is a seventh
    of the cells and reads better anyway: the cube is for seeing where and
    when a model fires, and the detail view is the map.
    """
    parents = [h3.cell_to_parent(c, res) for c in cells]
    order = sorted(set(parents))
    at = {c: i for i, c in enumerate(order)}
    idx = np.array([at[p] for p in parents])
    out = np.zeros((values.shape[0], len(order)))
    counts = np.bincount(idx, minlength=len(order)).astype(float)
    for t in range(values.shape[0]):
        out[t] = np.bincount(idx, weights=values[t], minlength=len(order)) / counts
    return order, out


def asset_cubes(circuit: Circuit, forcing: dict):
    """Every model at every asset, masked by what can actually reach it.

    The same kernels and the same ``sample_forcing`` the grid and the
    raster use, evaluated at the assets - and then blanked wherever the
    hazard does not apply to how that asset is built. A cable at 0.8 m
    does not gallop, ice up or fatigue in the wind, so under those models
    it has no value rather than a low one, and the viewer draws nothing
    for it.

    That blanking is the point. Switch the model to galloping onset and
    99 km of this circuit disappears, because 99 km of it is buried. The
    earlier version of this map ran the overhead hazards over the whole
    network and reported a number for every metre of it.

    Returns ``(cubes, meta)`` where ``cubes[model]`` has ``points`` and
    ``spans`` arrays shaped ``(n_days, n_features)``.
    """
    import circuit_assets

    inv = circuit.inventory
    points, plabels, pclass = [], [], []
    for kind, items, fmt in (
        ("substation", inv.substations, lambda a: f"{a['id']} · {a['rating_mva']:.0f} MVA substation"),
        ("pole", inv.poles, lambda a: f"{a['id']} · {a['pole_class']} pole, {a['height_m']:.0f} m"),
        ("transformer", inv.transformers, lambda a: f"{a['id']} · {a['rating_kva']:.0f} kVA transformer"),
        ("switch", inv.switches, lambda a: f"{a['id']} · {a['device']}"
                                           + (" (normally open)" if a["normally_open"] else "")),
        ("generator", inv.generators, lambda a: f"{a['id']} · {a['rating_mw'] * 1000:.0f} kW {a['technology']}"),
    ):
        for a in items:
            points.append((a["lon"], a["lat"]))
            plabels.append(fmt(a))
            pclass.append(kind)

    lines, llabels, lclass, routes = [], [], [], []
    for kind, items, fmt in (
        ("span", inv.spans,
         lambda a: f"{a['id']} · {a['length_m']:.0f} m span, {a['conductor']}"),
        ("cable", inv.cables,
         lambda a: f"{a['id']} · {a['length_m']:.0f} m cable at "
                   f"{a['burial_depth_m']:.1f} m, {a['cable_type']}"),
    ):
        for a in items:
            routes.append(np.asarray(a["route"], dtype=float))
            llabels.append(fmt(a))
            lclass.append(kind)
            lines.append(a)

    pts = np.asarray(points, dtype=float)
    samples = np.vstack([densify(r) for r in routes])
    at_points = model_cubes([None] * len(pts), sample_forcing(pts[:, 0], pts[:, 1], forcing))
    at_samples = model_cubes(
        [None] * len(samples), sample_forcing(samples[:, 0], samples[:, 1], forcing)
    )

    pclass = np.asarray(pclass)
    lclass = np.asarray(lclass)
    out = {}
    for name in at_points:
        p = at_points[name].astype(float)
        # A span fails where the ice is thickest, not where the average is.
        line = np.nanmax(at_samples[name].reshape(-1, len(routes), SPAN_SAMPLES), axis=2)
        for cls in np.unique(pclass):
            if name not in circuit_assets.EXPOSURE[cls]:
                p[:, pclass == cls] = np.nan
        for cls in np.unique(lclass):
            if name not in circuit_assets.EXPOSURE[cls]:
                line[:, lclass == cls] = np.nan
        out[name] = {"points": p, "spans": line}
    return out, {
        "lon": pts[:, 0], "lat": pts[:, 1],
        "point_labels": plabels, "point_class": pclass,
        "routes": routes, "line_labels": llabels, "line_class": lclass,
    }


def build_terrain_page(circuit: Circuit, forcing: dict, mode: str) -> Path:
    """The DEM on its own, as the raster it arrived as.

    Every spatial feature in every model on this site comes from this one
    field, through the wind kernels - exposure, slope, topographic
    position. It is worth being able to look at the input directly rather
    than only at what was derived from it, and it is the clearest case for
    a raster layer: a measured grid, equal-area pixels, no cells involved.
    """
    MAPS.mkdir(parents=True, exist_ok=True)
    z, bbox = terrain_raster(forcing)
    dx, dy = plat.RasterFrame(z, *bbox).pixel_size_m()
    m = plat.Map(
        title="Copernicus terrain · mv_oberrhein",
        subtitle=(f"{z.shape[0]}×{z.shape[1]} raster at {dx:.0f}×{dy:.0f} m · "
                  f"{z.min():.0f}–{z.max():.0f} m · the field every hazard model "
                  "on this site resolves its wind over"),
        mode=mode,
    )
    m.add(
        plat.RasterLayer(
            name="Elevation",
            unit="m",
            opacity=0.88,
            frame=plat.RasterFrame(z, *bbox),
            description="Copernicus DEM, bilinearly resampled to a regular grid.",
        ),
        legend="m",
    )
    inv = circuit.inventory
    m.add(plat.PathLayer(
        name="Underground cable",
        frame=plat.PathFrame([c["route"] for c in inv.cables]),
        color=plat.categorical(6, mode), width_m=18.0, opacity=0.45))
    m.add(plat.PathLayer(
        name="Overhead line",
        frame=plat.PathFrame([s["route"] for s in inv.spans]),
        color=plat.categorical(1, mode), width_m=42.0, opacity=0.95))
    path = MAPS / f"circuit-terrain-{mode}.html"
    m.save(str(path))
    return path


def build_cube_page(circuit: Circuit, cells: list[str], forcing: dict,
                    cubes: dict[str, np.ndarray], mode: str) -> Path:
    """plat's space-time cube, one layer per model, fully interactive.

    Everything the viewer can change used to be a decision frozen into the
    file: which resolution the data was read at, what counted as present,
    which ramp carried magnitude, and whether the thing on screen was the
    ground or the network strung across it. The page ships values rather
    than colors so all four stay open, which also makes it smaller than the
    single-resolution version it replaces.
    """
    MAPS.mkdir(parents=True, exist_ok=True)
    days = [str(d) for d in forcing["days"]]
    net, meta = asset_cubes(circuit, forcing)
    ras, bbox = raster_cubes(circuit, cells, forcing)
    inv = circuit.inventory

    m = plat.Map(
        title="Space-time cube · mv_oberrhein",
        subtitle=(
            f"{len(cells):,} H3 r{H3_RES} cells, a "
            f"{ras[next(iter(ras))].shape[1]}×{ras[next(iter(ras))].shape[2]} raster at "
            f"{RASTER_PIXEL_M:.0f} m, and {sum(inv.counts().values()):,} assets — "
            f"{len(inv.poles)} poles, {len(inv.spans)} overhead spans "
            f"({inv.overhead_km():.1f} km), {len(inv.cables)} cable sections "
            f"({inv.cable_km():.0f} km), {len(inv.transformers)} transformers, "
            f"{len(inv.switches)} switches, {len(inv.substations)} substations · "
            f"{len(days)} days of ERA5 over Copernicus terrain, 24 Nov – 6 Dec 2023"
        ),
        mode=mode,
    )
    summaries = {}
    for name, values in cubes.items():
        finite = values[np.isfinite(values)]
        hi = float(np.nanpercentile(finite, 99.5)) if finite.size else 1.0
        if hi <= 0:
            hi = 1.0

        # Normalized per model against its own 99.5th percentile, because the
        # six do not share units and the question is where and when each one
        # fires rather than whose number is larger. The network is normalized
        # by the *grid's* divisor, not its own, or the two views would be on
        # different scales and every comparison between them would be an
        # artifact of the normalization.
        def unit(a):
            return np.clip(a / hi, 0.0, 1.0)

        layer = plat.CubeLayer(
            name=name,
            unit="",
            description=MODEL_NOTES.get(name, ""),
            frame=plat.CubeFrame(np.array(cells, dtype=object), days, unit(values)),
            resolutions=(7, 8),
            coarsen_how="max",
            threshold=0.22,
            slice_height_m=760.0,
            opacity=0.74,
            network=plat.NetworkCubeFrame(
                meta["lon"], meta["lat"], unit(net[name]["points"]),
                [r.tolist() for r in meta["routes"]], unit(net[name]["spans"]),
                days,
                point_labels=meta["point_labels"],
                segment_labels=meta["line_labels"],
            ),
            raster=plat.RasterFrame(unit(ras[name]), *bbox, times=days),
        )
        m.add(layer)
        summaries[name] = layer.summary()
    # Two base layers, not one. Drawing 109 km of circuit in a single color
    # says the whole thing is the same kind of asset, and the central fact
    # of this network is that it is not: 10 km of it is conductor in air and
    # 99 km of it is cable at 0.8 m, and that is what decides which of these
    # six models can reach it at all.
    m.add(plat.PathLayer(
        name="Underground cable",
        frame=plat.PathFrame([c["route"] for c in inv.cables]),
        color=plat.categorical(6, mode), width_m=18.0, opacity=0.45))
    m.add(plat.PathLayer(
        name="Overhead line",
        frame=plat.PathFrame([s["route"] for s in inv.spans]),
        color=plat.categorical(1, mode), width_m=42.0, opacity=0.95))
    path = MAPS / f"space-time-cube-{mode}.html"
    m.save(str(path))
    return path, summaries




# ----------------------------------------------------------------------
# the same models, run on the network instead of on the grid
# ----------------------------------------------------------------------
RING_M = 330.0  # the r9 neighbor spacing the grid version uses
SPAN_SAMPLES = 5


def _terrain_at(lons: np.ndarray, lats: np.ndarray, dem: dict) -> tuple[np.ndarray, np.ndarray]:
    """Elevation and exposure at arbitrary coordinates.

    Deliberately the same computation :func:`real_forcing` does on the hex
    grid, with one substitution: where that averages a cell against its six
    H3 neighbors, this averages a point against six points on a circle of
    the same radius. Keeping the length scale identical is the whole reason
    the two views can be compared at all - if the network used a different
    neighborhood, every disagreement between it and the grid would be an
    artifact of the method rather than a fact about the location.
    """
    import hazard_platform.hazards.wind.kernels as wk
    from fetch_forcing import interpolate

    glat = np.asarray(dem["lats"], dtype=float)
    glon = np.asarray(dem["lons"], dtype=float)
    grid = np.asarray(dem["elevation_m"], dtype=float)

    elev = interpolate(glat, glon, grid, lats, lons)
    dlat = RING_M / 111_320.0
    ring = np.empty((6, lons.size))
    for k in range(6):
        angle = k * np.pi / 3.0
        dlon = dlat / max(np.cos(np.deg2rad(float(np.mean(lats)))), 1e-6)
        ring[k] = interpolate(
            glat, glon, grid,
            np.clip(lats + dlat * np.sin(angle), glat[0], glat[-1]),
            np.clip(lons + dlon * np.cos(angle), glon[0], glon[-1]),
        )
    neighbor_mean = ring.mean(axis=0)
    drop = np.abs(elev[None, :] - ring).max(axis=0)
    slope_rad = np.arctan2(drop, RING_M)

    position = wk.topographic_position_weight(elev - neighbor_mean)
    f_r = wk.roughness_factor(np.full(lons.size, 0.03))
    f_s = wk.slope_factor(slope_rad, position=position)
    return elev, wk.exposure_factor(f_r, f_s)


def sample_forcing(lons: np.ndarray, lats: np.ndarray, forcing: dict) -> dict:
    """``real_forcing`` evaluated at points rather than at cell centers.

    The regional weather is the same ERA5 series - one number per day over a
    14 km region - so everything that varies in space still comes from the
    terrain, exactly as it does on the grid. The temperature reference is
    the grid's own median elevation rather than the network's, because a
    lapse rate measured from a different datum would shift every structure
    against every cell for no physical reason.
    """
    dem = forcing["dem_grid"]
    daily = forcing["daily"]
    days = daily["time"]
    elev, f_e = _terrain_at(lons, lats, dem)
    n_days, n = len(days), lons.size

    import hazard_platform.hazards.wind.kernels as wk

    LAPSE_C_PER_M = -0.0065
    reference_elev = forcing["reference_elev"]
    wind = np.empty((n_days, n))
    temp = np.empty((n_days, n))
    precip = np.empty((n_days, n))
    for d in range(n_days):
        regional = float(daily["wind_speed_10m_max"][d]) / 3.6
        wind[d] = wk.terrain_adjusted_speed(np.full(n, regional), f_e)
        temp[d] = float(daily["temperature_2m_mean"][d]) + LAPSE_C_PER_M * (
            elev - reference_elev
        )
        precip[d] = float(daily["precipitation_sum"][d])
    return {
        "days": days, "wind": wind, "temp": temp, "precip": precip,
        "elevation": elev, "exposure": f_e, "daily": daily,
    }


def densify(segment: np.ndarray, n: int = SPAN_SAMPLES) -> np.ndarray:
    """``n`` points spread along a polyline, endpoints included."""
    seg = np.asarray(segment, dtype=float)
    steps = np.r_[0.0, np.cumsum(np.hypot(*np.diff(seg, axis=0).T))]
    if steps[-1] <= 0:
        return np.repeat(seg[:1], n, axis=0)
    want = np.linspace(0.0, steps[-1], n)
    return np.column_stack([np.interp(want, steps, seg[:, k]) for k in (0, 1)])


def network_cubes(circuit: Circuit, forcing: dict) -> dict:
    """Every model, run at the structures and along the spans.

    Returns ``{model: {"points": (n_days, n_bus), "spans": (n_days, n_line)}}``.

    A span is sampled at five points and reduced by its maximum, which is
    the same claim :meth:`plat.CubeFrame.coarsen` makes one level up: a
    conductor fails where the ice is thickest, not where the average is. The
    mean would be defensible for an exposure budget and is the wrong
    statistic for an onset threshold, so it is not what runs here.
    """
    ok = ~np.isnan(circuit.bus_lon)
    blon, blat = circuit.bus_lon[ok], circuit.bus_lat[ok]

    span_pts = np.vstack([densify(s) for s in circuit.segments])
    point_forcing = sample_forcing(blon, blat, forcing)
    span_forcing = sample_forcing(span_pts[:, 0], span_pts[:, 1], forcing)

    # The identical entry point the grid uses. Nothing about these kernels
    # knows whether a column is a hexagon or a structure, which is the only
    # reason this comparison means anything.
    at_points = model_cubes([None] * blon.size, point_forcing)
    at_samples = model_cubes([None] * span_pts.shape[0], span_forcing)

    n_spans = len(circuit.segments)
    out: dict[str, dict[str, np.ndarray]] = {}
    for name in at_points:
        samples = at_samples[name].reshape(-1, n_spans, SPAN_SAMPLES)
        out[name] = {
            "points": at_points[name],
            "spans": np.nanmax(samples, axis=2),
        }
    return out, {"bus_lon": blon, "bus_lat": blat}




# ----------------------------------------------------------------------
# the same models, on a regular raster
# ----------------------------------------------------------------------
# H3 resolution 9 cells are about 330 m across, and that is the only pixel
# size at which comparing a raster to this grid means anything.
RASTER_PIXEL_M = 330.0


def raster_cubes(circuit: Circuit, cells: list[str], forcing: dict,
                 pixel_m: float = RASTER_PIXEL_M):
    """Every model again, on a regular lat/lon grid.

    Not a resampling of the hex output. The same kernels, through the same
    ``sample_forcing`` the structures and spans use, evaluated at regular
    grid centers - so the raster is a third independent run rather than a
    picture of the second one, and disagreement between the views is about
    geometry rather than about interpolation.

    The grid is sized from ``pixel_m`` rather than from a row and column
    count, because the property worth holding is the pixel size: a raster
    and a hex grid can only be compared where one pixel covers about as
    much ground as one cell.
    """
    lon = np.asarray([h3.cell_to_latlng(c)[1] for c in cells])
    lat = np.asarray([h3.cell_to_latlng(c)[0] for c in cells])
    west, east = float(lon.min()), float(lon.max())
    south, north = float(lat.min()), float(lat.max())

    mid = np.deg2rad((north + south) / 2.0)
    cols = max(2, int(round((east - west) * 111_320.0 * np.cos(mid) / pixel_m)))
    rows = max(2, int(round((north - south) * 110_540.0 / pixel_m)))

    # Row 0 is the northern edge, which is the convention every raster
    # consumer here already uses.
    lats = north - (np.arange(rows) + 0.5) * (north - south) / rows
    lons = west + (np.arange(cols) + 0.5) * (east - west) / cols
    gl, gt = np.meshgrid(lons, lats)
    grid_forcing = sample_forcing(gl.ravel(), gt.ravel(), forcing)
    out = model_cubes([None] * (rows * cols), grid_forcing)
    return (
        {k: v.reshape(v.shape[0], rows, cols) for k, v in out.items()},
        (west, south, east, north),
    )


def terrain_raster(forcing: dict, rows: int = 120, cols: int = 144):
    """The DEM itself, as the raster it arrived as.

    Every spatial feature in every model on this page comes from this one
    field, through the wind kernels. It is worth being able to look at
    directly rather than only at what was derived from it.
    """
    from fetch_forcing import interpolate

    dem = forcing["dem_grid"]
    glat = np.asarray(dem["lats"], dtype=float)
    glon = np.asarray(dem["lons"], dtype=float)
    grid = np.asarray(dem["elevation_m"], dtype=float)
    west, east = float(glon.min()), float(glon.max())
    south, north = float(glat.min()), float(glat.max())
    lats = north - (np.arange(rows) + 0.5) * (north - south) / rows
    lons = west + (np.arange(cols) + 0.5) * (east - west) / cols
    gl, gt = np.meshgrid(lons, lats)
    z = interpolate(glat, glon, grid, gt.ravel(), gl.ravel()).reshape(rows, cols)
    return z, (west, south, east, north)


# Everything this module defines has to appear above this guard: main() calls
# these functions by name at import time, so a definition appended below it
# is a NameError the moment the script is run rather than imported. That has
# now happened twice.
if __name__ == "__main__":
    main()
