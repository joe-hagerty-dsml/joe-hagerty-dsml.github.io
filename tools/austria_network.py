"""Austria's transmission network, clipped and resolved into assets.

The Overpass extract covers a bounding box, which over Austria means it
also contains Bavaria, Bohemia, Slovakia, Hungary, Slovenia, the Italian
Alps and eastern Switzerland. Half of what comes back is not Austrian, so
the first job here is the boundary.

The second is what OSM gives for free and most consumers throw away: a
``power=line`` way is drawn **through its towers**, so its vertices are
structure positions. Clipping the ways and then walking their vertices
yields the towers and the spans between them without any interpolation -
these are surveyed positions, not an 80 m ruling span applied to a
centreline.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

EARTH_R = 6_371_000.0

# Not every vertex on an OSM power line is a tower. Mappers add shape
# points to trace a curve, to mark a crossing, or where two ways meet, and
# on this extract a quarter of all vertices sit within 50 m of their
# neighbor while carrying 1.9% of the length. A 220 kV span is 200 to
# 400 m; anything under this is a drawing artifact, and treating it as a
# structure inflates the tower count by a third and fills the span
# histogram with a spike at zero.
MIN_SPAN_M = 50.0

# A suspension structure hangs the conductor and takes little transverse
# load; a tension structure terminates or turns it. The deviation at the
# vertex is what separates them, and line ends are always tension.
TANGENT_DEG = 5.0


def _haversine(a, b) -> float:
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(h)))


def austria_polygon(boundary_rings):
    """One polygon from a thousand unordered boundary fragments.

    The relation's members are way fragments in no particular order and
    with no guaranteed direction, so they are noded and polygonized rather
    than chained by hand - which is what shapely is for, and what makes
    the difference between a boundary and a pile of line segments.
    """
    from shapely.geometry import MultiLineString
    from shapely.ops import polygonize, unary_union

    merged = unary_union(MultiLineString([r for r in boundary_rings if len(r) > 1]))
    polys = list(polygonize(merged))
    if not polys:
        raise ValueError("the boundary fragments did not close into a polygon")
    from shapely.geometry import MultiPolygon

    return unary_union(MultiPolygon(polys) if len(polys) > 1 else polys[0])


@dataclass
class Transmission:
    """Everything the national map draws, after clipping."""

    name: str = "Austria"
    polygon: object = None
    outline: list = field(default_factory=list)
    towers: list = field(default_factory=list)
    spans: list = field(default_factory=list)
    sections: list = field(default_factory=list)
    substations: list = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {
            "line sections": len(self.sections),
            "towers": len(self.towers),
            "spans": len(self.spans),
            "substations": len(self.substations),
        }

    def circuit_km(self) -> float:
        return sum(s["length_m"] for s in self.spans) / 1000.0

    def by_voltage(self) -> dict[float, float]:
        out: dict[float, float] = {}
        for s in self.spans:
            out[s["kv"]] = out.get(s["kv"], 0.0) + s["length_m"] / 1000.0
        return dict(sorted(out.items()))


def build(extract: dict, *, simplify_outline_deg: float = 0.004) -> Transmission:
    from shapely.geometry import LineString, Point

    poly = austria_polygon(extract["boundary"])
    t = Transmission(polygon=poly)

    # A drawn outline does not need 129,000 points; the clip does.
    simple = poly.simplify(simplify_outline_deg, preserve_topology=True)
    geoms = getattr(simple, "geoms", [simple])
    for g in geoms:
        t.outline.append([list(c) for c in g.exterior.coords])

    seen_tower: dict[tuple[int, int], int] = {}

    for line in extract["lines"]:
        # Overhead only. OSM marks buried transmission with location=underground
        # and tunnels with line=... ; neither can gallop or ice up, and the
        # whole point of this map is the ones that can.
        if line.get("location") not in (None, "", "overhead"):
            continue
        route = [tuple(p) for p in line["route"]]
        if len(route) < 2:
            continue
        inside = poly.intersection(LineString(route))
        if inside.is_empty:
            continue
        pieces = [inside] if inside.geom_type == "LineString" else list(
            getattr(inside, "geoms", [])
        )
        for piece in pieces:
            if piece.geom_type != "LineString" or len(piece.coords) < 2:
                continue
            pts = _drop_shape_points(
                [(float(x), float(y)) for x, y in piece.coords], MIN_SPAN_M
            )
            if len(pts) < 2:
                continue
            section = {
                "id": f"LN-{len(t.sections) + 1:04d}",
                "osm_id": line["id"],
                "kv": line["kv"],
                "name": line["name"],
                "operator": line["operator"],
                "circuits": line.get("circuits"),
                "cables": line.get("cables"),
                "route": pts,
                "length_m": sum(_haversine(pts[i], pts[i + 1]) for i in range(len(pts) - 1)),
                "n_towers": len(pts),
            }
            t.sections.append(section)

            # Vertices are structures. The same tower carries several
            # circuits and appears in several ways, so it is deduplicated
            # on position - about a metre at this latitude.
            ids = []
            for k, p in enumerate(pts):
                key = (round(p[0], 5), round(p[1], 5))
                idx = seen_tower.get(key)
                if idx is None:
                    deviation = (
                        180.0 - _turn(pts[k - 1], p, pts[k + 1])
                        if 0 < k < len(pts) - 1
                        else 999.0  # a line end is a termination
                    )
                    idx = len(t.towers)
                    seen_tower[key] = idx
                    t.towers.append(
                        {
                            "id": f"TWR-{idx + 1:05d}",
                            "lon": p[0],
                            "lat": p[1],
                            "kv": line["kv"],
                            "structure": "suspension"
                            if deviation <= TANGENT_DEG
                            else "tension",
                            "sections": [section["id"]],
                        }
                    )
                else:
                    tw = t.towers[idx]
                    tw["kv"] = max(tw["kv"], line["kv"])
                    tw["sections"].append(section["id"])
                ids.append(idx)
            for k in range(len(pts) - 1):
                t.spans.append(
                    {
                        "id": f"SPN-{len(t.spans) + 1:05d}",
                        "section": section["id"],
                        "kv": line["kv"],
                        "route": [pts[k], pts[k + 1]],
                        "length_m": _haversine(pts[k], pts[k + 1]),
                        "from_tower": t.towers[ids[k]]["id"],
                        "to_tower": t.towers[ids[k + 1]]["id"],
                    }
                )

    # A tower where two sections meet is usually a through structure: OSM
    # splits a way wherever an attribute changes, not where the line
    # terminates. Taking every section endpoint as a termination made a
    # third of the network tension structures, against the eight to fifteen
    # per cent a real line carries. Three or more sections is a genuine
    # branch and stays tension.
    for tw in t.towers:
        joins = len(set(tw["sections"]))
        if tw["structure"] == "tension" and joins == 2:
            tw["structure"] = "suspension"
        tw["sections"] = sorted(set(tw["sections"]))

    for sub in extract["substations"]:
        if poly.contains(Point(sub["lon"], sub["lat"])):
            t.substations.append(
                {
                    "id": f"SUB-{len(t.substations) + 1:03d}",
                    "lon": sub["lon"],
                    "lat": sub["lat"],
                    "kv": sub["kv"],
                    "name": sub["name"],
                    "operator": sub["operator"],
                }
            )
    return t


def _drop_shape_points(pts, min_m: float):
    """Keep structures, drop the vertices that only describe a curve.

    Endpoints always survive: they are where the section terminates.
    """
    if len(pts) < 3:
        return pts
    kept = [pts[0]]
    for p in pts[1:-1]:
        if _haversine(kept[-1], p) >= min_m:
            kept.append(p)
    if _haversine(kept[-1], pts[-1]) < min_m and len(kept) > 1:
        kept[-1] = pts[-1]
    else:
        kept.append(pts[-1])
    return kept


def _bearing(a, b) -> float:
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlon = lon2 - lon1
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return math.degrees(math.atan2(y, x)) % 360.0


def _turn(prev, here, nxt) -> float:
    """Interior angle at a structure, in degrees. 180 is dead straight."""
    d = abs(_bearing(here, nxt) - _bearing(prev, here))
    return 180.0 - min(d, 360.0 - d)


def corridor_cells(sections, resolution: int, rings: int = 1) -> list[str]:
    """H3 cells that follow the conductor, ``2 * rings + 1`` across.

    The cells a line actually passes through, found by walking the grid
    between consecutive vertices, then widened by ``rings``. At one ring
    the corridor is three cells across, which at r8 is 3.2 km - a band you
    could send a patrol down, rather than a grid laid over a country.

    This is the reason a corridor can be fine where a national grid cannot:
    it covers about 8% of Austria, so the same page affords cells an order
    of magnitude smaller.
    """
    import h3

    core: set[str] = set()
    for s in sections:
        route = s["route"]
        for i in range(len(route) - 1):
            a = h3.latlng_to_cell(route[i][1], route[i][0], resolution)
            b = h3.latlng_to_cell(route[i + 1][1], route[i + 1][0], resolution)
            try:
                core.update(h3.grid_path_cells(a, b))
            except Exception:  # noqa: BLE001 - antimeridian or pentagon edge cases
                core.update([a, b])
    out: set[str] = set()
    for c in core:
        out.update(h3.grid_disk(c, rings))
    return sorted(out)


def cover(poly, resolution: int) -> list[str]:
    """Every H3 cell whose center falls inside the country."""
    import h3

    west, south, east, north = poly.bounds
    ring = [
        (south, west), (south, east), (north, east), (north, west),
    ]
    cells = h3.polygon_to_cells(h3.LatLngPoly(ring), resolution)
    from shapely.geometry import Point

    keep = []
    for c in cells:
        lat, lon = h3.cell_to_latlng(c)
        if poly.contains(Point(lon, lat)):
            keep.append(c)
    return sorted(keep)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fetch_austria

    t = build(fetch_austria.build())
    print("counts:", t.counts())
    print(f"overhead circuit length {t.circuit_km():,.0f} km")
    print("by voltage (km):", {k: round(v) for k, v in t.by_voltage().items()})
    from collections import Counter

    print("structures:", dict(Counter(x["structure"] for x in t.towers)))
    lens = np.array([s["length_m"] for s in t.spans])
    print(f"span length m: median {np.median(lens):.0f}  p5 {np.percentile(lens,5):.0f}"
          f"  p95 {np.percentile(lens,95):.0f}  max {lens.max():.0f}")
    for r in (5, 6, 7):
        print(f"  r{r} cells over Austria: {len(cover(t.polygon, r)):,}")
