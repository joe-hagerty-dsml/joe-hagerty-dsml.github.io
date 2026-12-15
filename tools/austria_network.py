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
        # OSM tags switchyard conductor as power=line too. A busbar is a
        # rigid bar in a yard and a bay is the drop from it to a line;
        # neither is a span between towers, and counting them put phantom
        # structures inside substations - 772 ways of the 1,347 inside
        # Austria, though only 69 km of the 3,327.
        if line.get("line_type") not in (None, "", "line", "bypass"):
            continue
        route = [tuple(p) for p in line["route"]]
        if len(route) < 2:
            continue
        inside = poly.intersection(LineString(route))
        if inside.is_empty:
            continue
        pieces = (
            [inside]
            if inside.geom_type == "LineString"
            else list(getattr(inside, "geoms", []))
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
                # Bundle configuration. It decides whether subconductors
                # can clash at all, so it gates the line-slap model.
                "wires": line.get("wires"),
                "route": pts,
                "length_m": sum(
                    _haversine(pts[i], pts[i + 1]) for i in range(len(pts) - 1)
                ),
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
                            "structure_source": "inferred",
                            "kind": "tower",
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

    _attach_structures(t.towers, extract.get("assets") or [])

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
    _attach_equipment(t.substations, extract)
    return t


# OSM's own word for how the conductor is held. ``anchor`` is a tension
# structure - the conductor terminates on it and the longitudinal pull is
# unbalanced; ``suspension`` and ``pin`` hang it and carry transverse load
# only. Where a surveyor recorded this, it beats anything inferred from the
# angle of the route, which is a proxy for it at best.
_ATTACHMENT = {"anchor": "tension", "suspension": "suspension", "pin": "suspension"}

# Carried through to the map so a reader can see what a structure is, not
# only where it is. ``structure`` in OSM is the frame - lattice, tubular,
# solid - which collides with our own word for the mechanical role, so it
# lands under ``frame``.
_ASSET_FIELDS = {
    "design": "design",
    "material": "material",
    "structure": "frame",
    "ref": "ref",
    "operator": "operator",
}


def _attach_structures(towers, assets) -> dict:
    """Join structure nodes onto the way vertices they sit under.

    Both sides are the same steel at the same coordinate, so the join is on
    position, rounded the same metre the tower deduplication uses.
    """
    index = {}
    for a in assets:
        index.setdefault((round(a["lon"], 5), round(a["lat"], 5)), a)
    found = {}
    for tw in towers:
        a = index.get((round(tw["lon"], 5), round(tw["lat"], 5)))
        if a is None:
            continue
        found["matched"] = found.get("matched", 0) + 1
        kind = a.get("power", "tower")
        tw["kind"] = kind
        for src, dst in _ASSET_FIELDS.items():
            if a.get(src):
                tw[dst] = str(a[src])
                found[dst] = found.get(dst, 0) + 1
        height = a.get("height")
        try:
            tw["height_m"] = float(str(height).split()[0])
            found["height_m"] = found.get("height_m", 0) + 1
        except (TypeError, ValueError):
            pass
        role = _ATTACHMENT.get(str(a.get("line_attachment", "")).lower())
        if role is None and kind == "portal":
            # A portal is a dead-end gantry at a substation entry. It is a
            # termination by construction, whatever the route angle says.
            role = "tension"
        if role:
            tw["structure"] = role
            tw["structure_source"] = "surveyed"
            found["structure"] = found.get("structure", 0) + 1
    return found


# What a piece of equipment is, as a key the map can draw a symbol for.
# OSM's class is the first word and its type the second, and the pair is
# what an engineer actually names: a ``power=switch`` is not useful, a
# circuit breaker is.
def _equipment_key(rec: dict) -> str | None:
    kind = rec.get("power")
    typ = str(rec.get("type") or "").lower()
    if kind == "transformer":
        if typ == "current":
            return "ct"
        if typ == "phase_angle_regulator":
            return "par"
        if typ in ("generator", "main", "distribution", "auxiliary", "", "yes"):
            return "transformer"
        return "transformer"
    if kind == "switch":
        if typ == "circuit_breaker":
            return "breaker"
        if typ == "earthing":
            return "earth"
        if typ == "disconnector":
            return "disconnector"
        return "switch"
    if kind == "compensator":
        if typ == "static_var":
            return "svc"
        return "reactor"
    if kind == "switchgear":
        return "gis" if typ == "yes" else "switchgear"
    if kind == "generator":
        return "generator"
    if kind == "converter":
        return "converter"
    if kind == "busbar":
        return "busbar"
    if kind == "transition":
        return "transition"
    if kind in ("terminal", "connection"):
        return "terminal"
    if kind == "insulator":
        return "insulator"
    if kind == "portal":
        return "portal"
    return None


def _attach_equipment(substations, extract) -> None:
    """Give each substation the equipment standing inside its fence.

    Equipment nodes carry no reference to the site they belong to, so the
    join is geometric: the site outline contains the node. A site can be
    mapped as several overlapping polygons, so the outline is matched back
    to the nearest substation we actually kept rather than assumed to be
    one-to-one.
    """
    from shapely.geometry import Point, Polygon
    from shapely.strtree import STRtree

    areas = extract.get("areas") or []
    equipment = extract.get("equipment") or []
    if not areas or not equipment or not substations:
        return
    polys = []
    for a in areas:
        poly = Polygon(a["ring"]) if len(a["ring"]) >= 4 else None
        if poly is not None and poly.is_valid and poly.area > 0:
            polys.append((poly, a))
    if not polys:
        return
    tree = STRtree([p for p, _ in polys])

    # Each outline belongs to whichever substation we kept is nearest its
    # centre; an outline with nothing within 3 km is a site we clipped away.
    owner = {}
    for i, (poly, _) in enumerate(polys):
        c = poly.centroid
        best, bestd = None, 3000.0
        for j, sub in enumerate(substations):
            d = _haversine((c.x, c.y), (sub["lon"], sub["lat"]))
            if d < bestd:
                best, bestd = j, d
        owner[i] = best

    for sub in substations:
        sub["equipment"] = {}
        sub["ratings"] = []
    for rec in equipment:
        key = _equipment_key(rec)
        if key is None:
            continue
        pt = Point(rec["lon"], rec["lat"])
        for i in tree.query(pt):
            if not polys[i][0].contains(pt):
                continue
            j = owner.get(int(i))
            if j is None:
                break
            sub = substations[j]
            sub["equipment"][key] = sub["equipment"].get(key, 0) + 1
            if key == "transformer" and rec.get("rating"):
                sub["ratings"].append(str(rec["rating"]))
            break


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
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(
        dlon
    )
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
        (south, west),
        (south, east),
        (north, east),
        (north, west),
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
    print("kind:", dict(Counter(x.get("kind", "tower") for x in t.towers)))
    print(
        "role from survey:", dict(Counter(x.get("structure_source") for x in t.towers))
    )
    for field in ("design", "material", "frame", "ref", "height_m"):
        have = sum(1 for x in t.towers if x.get(field) is not None)
        top = Counter(str(x[field]) for x in t.towers if x.get(field) is not None)
        print(f"  {field:9s} {have / len(t.towers):6.1%}  {top.most_common(4)}")
    lens = np.array([s["length_m"] for s in t.spans])
    print(
        f"span length m: median {np.median(lens):.0f}  p5 {np.percentile(lens, 5):.0f}"
        f"  p95 {np.percentile(lens, 95):.0f}  max {lens.max():.0f}"
    )
    for r in (5, 6, 7):
        print(f"  r{r} cells over Austria: {len(cover(t.polygon, r)):,}")
