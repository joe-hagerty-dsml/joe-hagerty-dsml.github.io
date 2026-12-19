"""Austria: every applicable hazard model, over the transmission network.

The circuit study could treat the weather as a constant and let the
terrain do all the spatial work. A country cannot. Two downscaling steps
carry the national version:

**Temperature is lapse-corrected off ERA5's own terrain.** The reanalysis
reports a temperature at the elevation of *its* model surface, which in
the Alps can be several hundred meters from the ground. A tower at 1,900 m
sitting in an ERA5 cell whose model elevation is 1,100 m is roughly five
degrees colder than the raw field says, and five degrees is the difference
between rain and glaze.

**Wind is terrain-adjusted** by the platform's own exposure kernels -
roughness, slope, topographic position - over the real DEM, which is the
same chain the circuit study used, just over a bigger grid.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

MAPS = Path(__file__).resolve().parent.parent / "maps"
# r6 hexagons are 7.5 km across, which is wider than most alpine valleys
# are long: a single cell swallowed the Inn valley floor and the ridges on
# both sides and reported one number for them. r7 is 2.8 km, which is the
# finest the page can carry at fifteen models and is comparable to the
# 400 m DEM it samples.
GRID_RES = 7
COARSER = (5, 6)
# The corridor rides at r8 - 1.07 km cells, three across for a 3.2 km band.
# r9 would be a 1.2 km band at 400 m cells and 26,000 of them, which is
# more page than the detail is worth at national scale.
# A corridor at every size the grid offers, plus r8 which only a corridor
# can afford: all four together are 14,628 cells, 2.7 MB raw.
CORRIDOR_RES = (5, 6, 7, 8)
CORRIDOR_RINGS = 1
LAPSE_C_PER_M = -0.0065


def _interp_weather(w: dict, lon: np.ndarray, lat: np.ndarray) -> dict:
    """ERA5 variables at arbitrary points, by linear interpolation."""
    from scipy.interpolate import griddata

    src = np.column_stack([np.asarray(w["lon"], float), np.asarray(w["lat"], float)])
    dst = np.column_stack([lon, lat])
    out = {}
    for key, values in w["daily"].items():
        arr = np.asarray(values, dtype=float)  # (n_points, n_days)
        got = np.empty((arr.shape[1], len(lon)))
        for d in range(arr.shape[1]):
            got[d] = griddata(src, arr[:, d], dst, method="linear")
            holes = ~np.isfinite(got[d])
            if holes.any():  # outside the convex hull, at the border
                got[d, holes] = griddata(src, arr[:, d], dst[holes], method="nearest")
        out[key] = got
    model_elev = griddata(
        src, np.asarray(w["model_elevation_m"], float), dst, method="linear"
    )
    holes = ~np.isfinite(model_elev)
    if holes.any():
        model_elev[holes] = griddata(
            src, np.asarray(w["model_elevation_m"], float), dst[holes], method="nearest"
        )
    return out, model_elev


def _terrain(t: dict, lon: np.ndarray, lat: np.ndarray, ring_m: float = 1000.0):
    """Elevation and the platform's exposure factor at arbitrary points."""
    import hazard_platform.hazards.wind.kernels as wk
    from fetch_forcing import interpolate

    glat = np.asarray(t["lats"], float)
    glon = np.asarray(t["lons"], float)
    grid = np.asarray(t["elevation_m"], float)
    # The tile mosaic is north-up, and the bilinear lookup searchsorts the
    # latitude axis, which needs it ascending. Reading it the wrong way
    # round does not raise: it silently returns the Danube plain's
    # elevation for the Hohe Tauern, which is how Grossglockner came back
    # at 484 m instead of 3,521.
    if glat[0] > glat[-1]:
        glat = glat[::-1]
        grid = grid[::-1, :]
    elev = interpolate(glat, glon, grid, lat, lon)

    dlat = ring_m / 111_320.0
    dlon = dlat / max(np.cos(np.deg2rad(float(np.mean(lat)))), 1e-6)
    ring = np.empty((6, lon.size))
    for k in range(6):
        a = k * np.pi / 3.0
        ring[k] = interpolate(
            glat,
            glon,
            grid,
            np.clip(lat + dlat * np.sin(a), glat[0], glat[-1]),
            np.clip(lon + dlon * np.cos(a), glon[0], glon[-1]),
        )
    neighbor = ring.mean(axis=0)
    slope = np.arctan2(np.abs(elev[None, :] - ring).max(axis=0), ring_m)
    position = wk.topographic_position_weight(elev - neighbor)
    f_r = wk.roughness_factor(np.full(lon.size, 0.03))
    return elev, wk.exposure_factor(f_r, wk.slope_factor(slope, position=position))


def forcing_at(lon, lat, weather, terrain, days, bearing=None):
    """Everything the models need, downscaled to these points."""
    import hazard_platform.hazards.wind.kernels as wk

    lon = np.asarray(lon, float)
    lat = np.asarray(lat, float)
    w, model_elev = _interp_weather(weather, lon, lat)
    elev, exposure = _terrain(terrain, lon, lat)

    # The correction that makes an alpine result mean anything.
    drop = LAPSE_C_PER_M * (elev - model_elev)
    doy = np.array(
        [
            int(np.datetime64(d, "D").astype("datetime64[D]").astype(int) % 365)
            for d in days
        ]
    )

    wind = np.vstack(
        [
            wk.terrain_adjusted_speed(w["wind_speed_10m_max"][d] / 3.6, exposure)
            for d in range(len(days))
        ]
    )
    return {
        "wind": wind,
        "gust": w["wind_gusts_10m_max"] / 3.6,
        "t_mean": w["temperature_2m_mean"] + drop,
        "t_min": w["temperature_2m_min"] + drop,
        "t_max": w["temperature_2m_max"] + drop,
        "precip": w["precipitation_sum"],
        "snowfall": w["snowfall_sum"] * 7.0,  # cm of snow to mm water equivalent
        "rh": np.clip(w["relative_humidity_2m_mean"], 1.0, 100.0),
        "lat": lat,
        "doy": doy,
        "bearing": bearing,
        "elevation": elev,
        "exposure": exposure,
        "model_elevation": model_elev,
    }


def _bearing(a, b) -> float:
    import math

    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    d = lon2 - lon1
    y = math.sin(d) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(d)
    return math.degrees(math.atan2(y, x)) % 360.0


def build_terrain(mode: str = "light", decimate: int = 2):
    """The DEM on its own, which is where every spatial pattern comes from.

    The hazard fields are driven by two things: a weather field at 25 km,
    and this. At 25 km the weather is nearly flat across a country 600 km
    wide, so almost all of the structure in the maps next door is terrain -
    which makes the terrain worth looking at directly rather than only
    through what was derived from it.
    """
    import austria_network as an
    import fetch_austria
    import fetch_dem_tiles
    import plat

    net = an.build(fetch_austria.build())
    t = fetch_dem_tiles.fetch(9.3, 46.3, 17.3, 49.1)
    lats = np.asarray(t["lats"], float)
    lons = np.asarray(t["lons"], float)
    elev = np.asarray(t["elevation_m"], float)[::decimate, ::decimate]
    lats = lats[::decimate]
    lons = lons[::decimate]
    # Row 0 north, which is what RasterFrame documents and expects.
    if lats[0] < lats[-1]:
        lats = lats[::-1]
        elev = elev[::-1, :]

    frame = plat.RasterFrame(
        elev, float(lons.min()), float(lats.min()), float(lons.max()), float(lats.max())
    )
    dx, dy = frame.pixel_size_m()
    m = plat.Map(
        title="Austria · terrain",
        subtitle=(
            f"{elev.shape[0]}x{elev.shape[1]} raster at {dx:.0f}x{dy:.0f} m · "
            f"{elev.min():.0f}–{elev.max():.0f} m · Terrarium tiles · "
            "the field every hazard model on the national cube resolves over"
        ),
        mode=mode,
    )
    m.add(
        plat.RasterLayer(
            name="Elevation",
            unit="m",
            opacity=0.9,
            frame=frame,
            description="Terrarium elevation tiles, decoded and decimated.",
        ),
        legend="m",
    )
    m.add(
        plat.PathLayer(
            name="Austria",
            frame=plat.PathFrame([np.asarray(r, dtype=float) for r in net.outline]),
            color=plat.categorical(7, mode),
            width_m=900.0,
            opacity=0.6,
        )
    )
    m.add(
        plat.PathLayer(
            name="Transmission",
            frame=plat.PathFrame([s["route"] for s in net.sections]),
            color=plat.categorical(1, mode),
            width_m=800.0,
            opacity=0.85,
        )
    )
    MAPS.mkdir(parents=True, exist_ok=True)
    path = MAPS / f"austria-terrain-{mode}.html"
    m.save(str(path))
    return path


# IEC 60617 single-line symbols, drawn in a 24-unit box with the asset's
# center at (12, 12). Stroked and never filled, because a single-line
# diagram is a drawing of connectivity and a filled glyph reads as a data
# point rather than as a device.
SYMBOLS = {
    "transformer": {
        "label": "power transformer",
        "title": (
            "Two magnetically coupled windings. The count is of transformer units, "
            "not of banks: a three-phase bank mapped as three units counts three."
        ),
        "symbol": (
            "M16.2 8.4A4.2 4.2 0 1 1 7.8 8.4A4.2 4.2 0 1 1 16.2 8.4"
            "M16.2 15.6A4.2 4.2 0 1 1 7.8 15.6A4.2 4.2 0 1 1 16.2 15.6"
        ),
    },
    "par": {
        "label": "phase angle regulator",
        "title": (
            "A transformer that shifts phase rather than voltage, used to push flow "
            "onto one path instead of another."
        ),
        "symbol": (
            "M16.2 8.4A4.2 4.2 0 1 1 7.8 8.4A4.2 4.2 0 1 1 16.2 8.4"
            "M16.2 15.6A4.2 4.2 0 1 1 7.8 15.6A4.2 4.2 0 1 1 16.2 15.6"
            "M4.2 20.4L19.8 4.6M19.8 4.6L15.2 5.4M19.8 4.6L19 9.2"
        ),
    },
    "reactor": {
        "label": "shunt reactor",
        "title": (
            "An inductor across the bus. A lightly loaded 380 kV line generates "
            "reactive power and pushes voltage up; the reactor absorbs it."
        ),
        "symbol": (
            "M12 3.2V6.6M12 6.6a2.9 2.9 0 0 1 0 5.8M12 12.4a2.9 2.9 0 0 1 0 5.8"
            "M12 18.2V21"
        ),
    },
    "breaker": {
        "label": "circuit breaker",
        "title": (
            "The only device here that interrupts fault current. Where the breakers "
            "are is where the protection zones end."
        ),
        "symbol": "M12 2.6V8.6M12 15.4V21.4M8.2 8.2L15.8 15.8M15.8 8.2L8.2 15.8",
    },
    "disconnector": {
        "label": "disconnector",
        "title": (
            "An isolator. It makes a visible break for safe working and must not be "
            "opened on load, which is why it is drawn as a hinged blade and not a cross."
        ),
        "symbol": "M12 2.6V8.4M12 21.4V15.8M12 15.8L18.2 7.4",
    },
    "earth": {
        "label": "earthing switch",
        "title": (
            "Bonds an isolated circuit to ground so it cannot be made live while it "
            "is being worked on."
        ),
        "symbol": (
            "M12 2.6V8.4M12 15.8L18.2 7.4M12 15.8V17.6"
            "M7.6 18.4H16.4M9.6 20.3H14.4M11.2 22H12.8"
        ),
    },
    "gis": {
        "label": "gas-insulated switchgear",
        "title": (
            "A switchyard sealed in SF6 instead of open air. It fits where an "
            "air-insulated yard will not, and it is weather-independent in a way an "
            "open yard is not."
        ),
        "symbol": (
            "M4.6 6.6H19.4V17.4H4.6Z M12 2.4V6.6M12 17.4V21.6"
            "M14.8 12A2.8 2.8 0 1 1 9.2 12A2.8 2.8 0 1 1 14.8 12"
        ),
    },
    "switchgear": {
        "label": "switchgear bay",
        "title": "An enclosed bay whose insulating medium is not recorded.",
        "symbol": "M4.6 6.6H19.4V17.4H4.6Z M12 2.4V6.6M12 17.4V21.6",
    },
    "ct": {
        "label": "current transformer",
        "title": (
            "Instrument transformer: it feeds protection and metering, and the relay "
            "settings downstream depend on its ratio."
        ),
        "symbol": "M9.4 2.5V21.5M18.3 12A4.2 4.2 0 1 1 9.9 12A4.2 4.2 0 1 1 18.3 12",
    },
    "generator": {
        "label": "generating unit",
        "title": "A machine behind the busbar rather than a load in front of it.",
        "symbol": "M20 12A8 8 0 1 1 4 12A8 8 0 1 1 20 12M8 13.6q2-4.2 4 0t4 0",
    },
    "switch": {
        "label": "switch, type not recorded",
        "title": (
            "Mapped as a switch without saying which kind. Drawn as a plain gap "
            "rather than guessed into a breaker, because the difference is whether "
            "it can interrupt a fault."
        ),
        "symbol": "M12 2.6V9.4M12 21.4V14.6M9.6 9.4H14.4M9.6 14.6H14.4",
    },
    "busbar": {
        "label": "busbar",
        "title": "The node everything in the yard connects to.",
        "symbol": "M3 12H21M8 12V17.4M16 12V6.6",
    },
    "terminal": {
        "label": "termination",
        "title": "Where a conductor ends on equipment.",
        "symbol": (
            "M12 3V9.4M12 14.6V21M14.6 12A2.6 2.6 0 1 1 9.4 12A2.6 2.6 0 1 1 14.6 12"
        ),
    },
    "transition": {
        "label": "overhead to underground",
        "title": (
            "The point where the circuit leaves the air. Every overhead hazard on "
            "this map stops here and a different set begins."
        ),
        "symbol": "M12 2.4V11M4.6 11H19.4M12 11V21.6",
    },
    "insulator": {
        "label": "insulator",
        "title": "The disc string that holds the conductor off the steel.",
        "symbol": "M12 2.4V6M7.8 6H16.2M7.8 9.6H16.2M7.8 13.2H16.2M12 13.2V21.6",
    },
    "portal": {
        "label": "portal",
        "title": "The dead-end gantry at the yard boundary, where the line lands.",
        "symbol": "M4 21.4V7.2H20V21.4M4 10.6H20",
    },
}

# What a structure *is*, as opposed to what is standing inside it. These
# are drawn on the map; the equipment symbols above are drawn in the
# dossier and in the key. Same 24-unit box, same stroked convention.
STRUCTURE_SYMBOLS = {
    "tower": {
        "size_m": 240,
        "label": "suspension tower",
        "title": (
            "The conductor hangs from this one and it carries transverse load only. "
            "Four in five structures on this network are suspension."
        ),
        "symbol": "M12 3V21.4M6.2 21.4L12 9M17.8 21.4L12 9M6.6 7.4H17.4M8.8 4.2H15.2",
    },
    "tower-tension": {
        "size_m": 240,
        "label": "tension tower",
        "title": (
            "The conductor terminates on this one, so it takes an unbalanced "
            "longitudinal pull. Drawn with a doubled crossarm, as a dead-end is."
        ),
        "symbol": (
            "M12 3V21.4M5.6 21.4L12 9M18.4 21.4L12 9"
            "M6.2 7.2H17.8M6.2 9.8H17.8M8.8 4.2H15.2"
        ),
    },
    "portal": {
        "size_m": 360,
        "label": "portal",
        "title": "The dead-end gantry at a switchyard boundary, where the line lands.",
        "symbol": "M5 21.4V6.6H19V21.4M5 10.2H19",
    },
    "substation": {
        "size_m": 1500,
        "label": "substation",
        "title": (
            "A switchyard. What is inside it is a list rather than a place, so it "
            "is in the dossier and in the key, not drawn on the map."
        ),
        "symbol": "M4.4 5.6H19.6V18.4H4.4Z M7.4 11.2H16.6M7.4 14.4H16.6",
    },
}


# What decides a site when it holds several kinds. A yard with transformers
# is a transformer station whatever else is in it; a yard whose only mapped
# equipment is a portal has told us nothing but where the line lands.
BADGE_ORDER = (
    "transformer",
    "par",
    "reactor",
    "gis",
    "breaker",
    "switchgear",
    "disconnector",
    "ct",
    "generator",
    "earth",
    "switch",
    "busbar",
    "transition",
    "terminal",
    "insulator",
    "portal",
)


def build(mode: str = "light", grid_res: int = GRID_RES, *, save: bool = True):
    """The national page: fifteen models, on a grid and on the network."""
    import json

    import austria_hazards as ah
    import hazard_math
    import austria_network as an
    import fetch_austria
    import fetch_austria_forcing
    import h3
    import plat

    net = an.build(fetch_austria.build())
    import fetch_dem_tiles

    # Weather from the archive API, terrain from Terrarium tiles. Two
    # services because they publish in different shapes: a point API for a
    # national DEM is eighty requests of quota for 4 km, and the tiles are
    # eighty requests of no quota for 400 m.
    weather = json.loads(fetch_austria_forcing.WEATHER_CACHE.read_text())
    terrain = fetch_dem_tiles.fetch(9.3, 46.3, 17.3, 49.1)
    forcing = {"weather": weather, "terrain": terrain}
    days = forcing["weather"]["days"]

    # The grid. r6 is about 3.2 km across, which is already finer than
    # ERA5's 25 km and comparable to the DEM sampling; r7 would quadruple
    # the page for detail the forcing cannot support.
    cells = an.cover(net.polygon, grid_res)
    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    grid_forcing = forcing_at(
        ll[:, 1], ll[:, 0], forcing["weather"], forcing["terrain"], days
    )
    grid_models = ah.run(grid_forcing)

    # Cells snapped to the conductor, three across.
    corridors = {}
    for res in CORRIDOR_RES:
        cc = an.corridor_cells(net.sections, res, CORRIDOR_RINGS)
        cl = np.array([h3.cell_to_latlng(c) for c in cc])
        corridors[res] = (
            cc,
            ah.run(
                forcing_at(
                    cl[:, 1], cl[:, 0], forcing["weather"], forcing["terrain"], days
                )
            ),
        )

    # The network. Towers carry their own series; a section carries the
    # worst of the spans along it, sampled at both ends and the middle.
    towers = net.towers
    tlon = np.array([t["lon"] for t in towers])
    tlat = np.array([t["lat"] for t in towers])
    subs = net.substations
    plon = np.concatenate([tlon, [s["lon"] for s in subs]])
    plat_ = np.concatenate([tlat, [s["lat"] for s in subs]])
    point_forcing = forcing_at(
        plon, plat_, forcing["weather"], forcing["terrain"], days
    )
    point_models = ah.run(point_forcing)

    sections = net.sections
    sample_pts, owner = [], []
    for i, s in enumerate(sections):
        r = s["route"]
        picks = [r[0], r[len(r) // 2], r[-1]]
        for p in picks:
            sample_pts.append(p)
            owner.append(i)
    sample_pts = np.asarray(sample_pts, dtype=float)
    owner = np.asarray(owner)
    sec_bearing = np.array([_bearing(s["route"][0], s["route"][-1]) for s in sections])
    line_forcing = forcing_at(
        sample_pts[:, 0],
        sample_pts[:, 1],
        forcing["weather"],
        forcing["terrain"],
        days,
        bearing=sec_bearing[owner],
    )
    line_models = ah.run(line_forcing)

    pclass = np.array(["tower"] * len(towers) + ["substation"] * len(subs))

    def describe_tower(t):
        # Everything OSM actually recorded about this structure, in the
        # order an engineer would read it: what it is, then what it is made
        # of, then which number it carries on the line.
        # A handful of line vertices coincide with equipment inside a
        # switchyard - a transformer bay, a disconnector. Calling one a
        # "tension transformer" would be nonsense, so it is a structure
        # standing at that equipment instead.
        kind = t.get("kind", "tower")
        at = "" if kind in ("tower", "portal") else f" at a {kind}"
        noun = kind if kind in ("tower", "portal") else "structure"
        frame = t.get("frame")
        head = f"{t['id']} · {t['kv']:.0f} kV {t['structure']} {noun}{at}"
        bits = [head if not frame else f"{head} ({frame})"]
        if t.get("structure_source") == "surveyed":
            bits.append("role surveyed")
        if t.get("design"):
            # OSM joins design words with underscores, and "donau" is a
            # proper noun - the Danube-crossing head these lines are named
            # for - so it reads wrong in lower case.
            design = t["design"].replace("_", " ")
            design = design.replace("donau", "Donau")
            bits.append(f"{design} head")
        if t.get("material"):
            bits.append(t["material"])
        if t.get("height_m"):
            bits.append(f"{t['height_m']:.0f} m")
        if t.get("ref"):
            bits.append(f"no. {t['ref']}")
        bits.append(
            f"{len(t['sections'])} section{'s' if len(t['sections']) > 1 else ''}"
        )
        if t.get("operator"):
            bits.append(t["operator"])
        return " · ".join(bits)

    plabels = [describe_tower(t) for t in towers] + [
        f"{s['id']} · {s['name'] or 'substation'}, {s['kv']:.0f} kV" for s in subs
    ]

    def describe(sec):
        bits = [f"{sec['id']} · {sec['length_m'] / 1000:.1f} km, {sec['kv']:.0f} kV"]
        if sec.get("circuits"):
            bits.append(f"{sec['circuits']}-circuit")
        if sec.get("wires"):
            bits.append(f"{sec['wires']} bundle")
        elif sec.get("cables"):
            bits.append(f"{sec['cables']} conductors")
        if sec.get("operator"):
            bits.append(sec["operator"])
        if sec.get("name"):
            bits.append(sec["name"])
        return " · ".join(bits)

    slabels = [describe(s) for s in sections]

    # Relative width from voltage. 220 kV is the floor of what was fetched,
    # so it draws at the thin end rather than at nothing - every circuit on
    # this map is bulk transmission and none of it should look incidental.
    def vwidth(kv):
        return float(np.clip((float(kv) - 220.0) / 160.0, 0.0, 1.0))

    pwidth = np.array(
        [vwidth(t["kv"]) for t in towers] + [vwidth(x["kv"]) for x in subs]
    )
    swidth = np.array([vwidth(x["kv"]) for x in sections])

    # Badges mark what resides at an asset. Towers carry conductors and
    # almost never carry equipment, so the symbols land where the equipment
    # is: the switchyards, plus the handful of line structures that stand on
    # switchgear.
    STRUCTURE_BADGE = {"transformer": "transformer", "switch": "switch"}
    pbadges = [
        tuple(k for k in (STRUCTURE_BADGE.get(t.get("kind")),) if k) for t in towers
    ] + [tuple(sorted(x.get("equipment") or {}, key=BADGE_ORDER.index)) for x in subs]
    # A structure's own identity, which is what the map draws.
    psymbols = [
        "portal"
        if t.get("kind") == "portal"
        else "tower-tension"
        if t["structure"] == "tension"
        else "tower"
        for t in towers
    ] + ["substation"] * len(subs)
    SYMBOL_CATALOG = {
        k: dict(STRUCTURE_SYMBOLS[k]) for k in STRUCTURE_SYMBOLS if k in set(psymbols)
    }

    used = {k for b in pbadges for k in b}
    BADGES = {k: dict(SYMBOLS[k]) for k in BADGE_ORDER if k in used and k in SYMBOLS}

    m = plat.Map(
        title="Austria · transmission hazard cube",
        subtitle=(
            f"{len(cells):,} H3 r{grid_res} cells over {len(days)} days · "
            f"{net.circuit_km():,.0f} km of 220 and 380 kV overhead line, "
            f"{len(towers):,} towers, {len(sections):,} sections, "
            f"{len(subs)} substations · {len(grid_models)} hazard models · "
            "ERA5 lapse-corrected onto Copernicus terrain, 24 Nov – 6 Dec 2023"
        ),
        mode=mode,
    )

    for name, values in grid_models.items():
        finite = values[np.isfinite(values)]
        hi = float(np.nanpercentile(finite, 99.5)) if finite.size else 1.0
        if hi <= 0:
            hi = 1.0

        def unit(a):
            return np.clip(np.asarray(a, dtype=float) / hi, 0.0, 1.0)

        pts = point_models[name].astype(float)
        for cls in ("tower", "substation"):
            if name not in ah.EXPOSURE[cls]:
                pts[:, pclass == cls] = np.nan
        secs = np.full((len(days), len(sections)), np.nan)
        if name in ah.EXPOSURE["span"]:
            raw = line_models[name]
            for i in range(len(sections)):
                secs[:, i] = np.nanmax(raw[:, owner == i], axis=1)
            if name == "Line slap":
                # Subconductors cannot clash where there is only one of
                # them. OSM tags the bundle on 36.5% of ways; a section
                # known to be single-wire is blanked, and one with no tag
                # is left in rather than guessed away - 220 kV and above
                # in this network is bundled far more often than not.
                single = np.array(
                    [
                        str(sec.get("wires") or "").lower() == "single"
                        for sec in sections
                    ]
                )
                secs[:, single] = np.nan

        m.add(
            plat.CubeLayer(
                name=name,
                description=ah.DESCRIPTIONS.get(name, ""),
                math=hazard_math.html_for(name),
                frame=plat.CubeFrame(np.array(cells, dtype=object), days, unit(values)),
                resolutions=COARSER,
                coarsen_how="max",
                corridors={
                    res: plat.CubeFrame(
                        np.array(cc, dtype=object), days, unit(cm[name])
                    )
                    for res, (cc, cm) in corridors.items()
                },
                threshold=0.25,
                # The stack leans about tan(52 deg) of its own height
                # across the screen. At 9,000 m a step the volume stood
                # 108 km tall and the upper slices were drawn over Bohemia,
                # which reads as a hazard map of the wrong country. Sized
                # instead so the lean stays a tenth of the footprint.
                slice_height_m=3200.0,
                opacity=0.72,
                network=plat.NetworkCubeFrame(
                    plon,
                    plat_,
                    unit(pts),
                    [s["route"] for s in sections],
                    unit(secs),
                    days,
                    point_labels=plabels,
                    segment_labels=slabels,
                    point_width=pwidth,
                    segment_width=swidth,
                    point_badges=pbadges,
                    badges=BADGES,
                    point_symbols=psymbols,
                    symbols=SYMBOL_CATALOG,
                ),
            )
        )

    # Context, not data. These draw the network under the hex and raster
    # views, where the network cube is not showing; the cube itself carries
    # the routes at full fidelity, so these are simplified hard rather than
    # shipped twice at tower spacing.
    def coarse(route, tol_deg=0.002):
        from shapely.geometry import LineString

        if len(route) < 3:
            return [list(p) for p in route]
        return [list(c) for c in LineString(route).simplify(tol_deg).coords]

    m.add(
        plat.PathLayer(
            name="Austria",
            frame=plat.PathFrame([coarse(r, 0.01) for r in net.outline]),
            color=plat.categorical(7, mode),
            width_m=900.0,
            opacity=0.5,
        )
    )
    m.add(
        plat.PathLayer(
            name="220 kV",
            stands_in_for_network=True,
            frame=plat.PathFrame(
                [coarse(s["route"]) for s in sections if s["kv"] < 300]
            ),
            color=plat.categorical(0, mode),
            width_m=700.0,
            opacity=0.75,
        )
    )
    m.add(
        plat.PathLayer(
            name="380 kV",
            stands_in_for_network=True,
            frame=plat.PathFrame(
                [coarse(s["route"]) for s in sections if s["kv"] >= 300]
            ),
            color=plat.categorical(1, mode),
            width_m=1100.0,
            opacity=0.9,
        )
    )

    stats = {
        "cells": len(cells),
        "days": len(days),
        "models": len(grid_models),
        "towers": len(towers),
        "sections": len(sections),
        "substations": len(subs),
        "corridor_cells": {r: len(c) for r, (c, _) in corridors.items()},
        "circuit_km": round(net.circuit_km()),
    }
    # The composed map is returned as well as written, so another builder
    # can take the same cube and add to it rather than rebuild it. The
    # risk map is the hazard map plus a model, and recomputing fifteen
    # hazard fields to say so would be four minutes of nothing.
    if not save:
        return m, stats
    MAPS.mkdir(parents=True, exist_ok=True)
    path = MAPS / f"austria-hazard-cube-{mode}.html"
    m.save(str(path))
    return path, stats


if __name__ == "__main__":
    for mode in ("light", "dark"):
        tp = build_terrain(mode)
    print(f"  {tp.name}  {tp.stat().st_size / 1048576:.2f} MB")
    for mode in ("light", "dark"):
        p, info = build(mode)
        size = p.stat().st_size / 1048576
        print(f"  {p.name}  {size:.2f} MB")
    print("  ", info)
