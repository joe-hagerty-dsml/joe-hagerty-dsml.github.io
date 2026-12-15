"""Austria's transmission network and its boundary, from OpenStreetMap.

Overpass is the only open source that has the whole network with geometry.
The query is deliberately narrow - 220 kV and above, which is what the
Austrian transmission operator runs - and the result is cached to disk,
because a national extract is not something to re-fetch on every build.

Two details about how OSM models power lines matter here. A ``power=line``
way's **vertices are the towers**: the line is drawn through the structures
rather than as a smooth centreline, so ``out geom`` returns the spans and
the structure positions in one response. And a circuit is often split into
many ways where attributes change, so the same tower appears as the
endpoint of two ways and has to be deduplicated by position.
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent / "austria-cache.json"

# Mirrors, tried in order. The main instance returns 502 often enough that
# a single-endpoint fetcher is not worth writing.
ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)

BBOX = "46.30,9.40,49.10,17.25"  # Austria with a margin, clipped later
MIN_KV = 220  # APG runs 220 and 380; below that is distribution

# The structures themselves are mapped as nodes, separately from the way
# that runs through them. A ``power=line`` vertex and a ``power=tower``
# node at the same position are the same steel: one carries the geometry,
# the other carries what the steel is. Joining them is the only way to know
# a tower's design class, and it is also the only way to tell a tower from
# a dead-end portal at a substation entry.
# Towers and portals are the structures themselves. Transformers and
# switches are here because a line vertex sometimes lands on equipment
# inside a switchyard, and it is worth knowing that is what happened.
# ``terminal`` and ``insulator`` are deliberately absent: between them they
# are nearly half of every power node in the box and they matched 25 of
# 11,386 structures, which is not a trade worth making on a build input.
ASSET_KINDS = ("tower", "portal", "transformer", "switch")

# Tags worth carrying. Everything else on these nodes is survey provenance,
# addresses or roof colours, which say nothing about how a structure loads.
ASSET_TAGS = (
    "design",
    "material",
    "structure",
    "line_attachment",
    "line_management",
    "line_arrangement",
    "ref",
    "height",
    "operator",
    "rating",
    "transformer",
    "switch",
)


def _overpass(query: str, tries_per_endpoint: int = 3) -> dict:
    last = None
    for endpoint in ENDPOINTS:
        for attempt in range(tries_per_endpoint):
            try:
                req = urllib.request.Request(
                    endpoint,
                    data=urllib.parse.urlencode({"data": query}).encode(),
                    headers={"User-Agent": "hazard-platform austria extract"},
                )
                raw = urllib.request.urlopen(req, timeout=600).read()
                text = raw.decode("utf-8", "replace")
                if not text.lstrip().startswith("{"):
                    raise ValueError(f"not JSON: {text[:120]!r}")
                return json.loads(text)
            except Exception as exc:  # noqa: BLE001 - every failure is retryable
                last = exc
                # Exponential, and deliberately patient. The public mirrors
                # answer a national extract by queueing it, and a 502 here
                # usually means "busy" rather than "no" - retrying in
                # fifteen seconds just takes another slot from the queue.
                time.sleep(20 * 3**attempt)
    raise RuntimeError(f"every Overpass mirror failed: {last}")


def _boundary() -> list[list[tuple[float, float]]]:
    """Austria's outline, as rings, for clipping and for drawing."""
    # By id rather than by tag. The tag query is a planet-wide scan that
    # the public mirrors reject under load; the id is stable and cheap.
    data = _overpass("[out:json][timeout:300];rel(16239);out geom;")
    rings = []
    for el in data.get("elements", []):
        for member in el.get("members", []):
            geom = member.get("geometry")
            if member.get("type") == "way" and geom:
                rings.append([(p["lon"], p["lat"]) for p in geom])
    return rings


def _lines() -> list[dict]:
    data = _overpass(
        f"[out:json][timeout:600];"
        f'(way["power"="line"]["voltage"]({BBOX}););'
        f"out geom tags;"
    )
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        kv = _max_kv(tags.get("voltage", ""))
        if kv is None or kv < MIN_KV * 1000:
            continue
        geom = el.get("geometry") or []
        if len(geom) < 2:
            continue
        out.append(
            {
                "id": el["id"],
                "kv": kv / 1000.0,
                "route": [(p["lon"], p["lat"]) for p in geom],
                "cables": tags.get("cables"),
                "circuits": tags.get("circuits"),
                "wires": tags.get("wires"),
                "name": tags.get("name") or tags.get("ref") or "",
                "operator": tags.get("operator", ""),
                "line_type": tags.get("line", "line"),
                "ref": tags.get("ref", ""),
                "frequency": tags.get("frequency", ""),
                "location": tags.get("location", "overhead"),
            }
        )
    return out


def _assets() -> list[dict]:
    """Structure nodes, trimmed to the tags that describe the structure."""
    kinds = "|".join(ASSET_KINDS)
    data = _overpass(
        f"[out:json][timeout:600];"
        f'(node["power"~"^({kinds})$"]({BBOX}););'
        # ``center`` as well as ``tags``: a bare ``out tags`` returns the
        # tags without the coordinate, and the coordinate is the join key.
        f"out tags center;"
    )
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        kind = tags.get("power")
        if kind not in ASSET_KINDS or el.get("lon") is None:
            continue
        keep = {k: tags[k] for k in ASSET_TAGS if tags.get(k)}
        # A bare tower node tells us nothing the way's vertex did not
        # already tell us, and there are a hundred thousand of them.
        if not keep and kind == "tower":
            continue
        out.append({"lon": el["lon"], "lat": el["lat"], "power": kind, **keep})
    return out


EQUIPMENT_KINDS = {
    "transformer": "transformer",
    "switch": "switch",
    "compensator": "compensator",
    "switchgear": "gas_insulated",
    "insulator": "line_attachment",
    "converter": "converter",
    "generator": "generator",
    "portal": None,
    "terminal": None,
    "connection": None,
    "transition": None,
    "busbar": None,
}
"""Equipment classes worth carrying, and the tag that subdivides each.

OSM puts the class on ``power`` and the type underneath it on a tag of the
same name - ``power=switch`` with ``switch=circuit_breaker`` - except for
switchgear, where the question worth asking is whether the bay is
gas-insulated.
"""

EQUIPMENT_TAGS = (
    "rating",
    "voltage",
    "frequency",
    "name",
    "ref",
    "operator",
    "location",
)


def _substation_areas() -> list[dict]:
    """Transmission substation outlines, for attributing equipment.

    A substation is a *site*, and what is in it is a set of separate nodes
    that know nothing about their site. The outline is the only thing that
    joins them, so it has to be fetched as geometry rather than as a centre.
    """
    data = _overpass(
        f"[out:json][timeout:900];("
        f'way["power"="substation"]["voltage"]({BBOX});'
        f'relation["power"="substation"]["voltage"]({BBOX}););'
        f"out geom tags;"
    )
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        kv = _max_kv(tags.get("voltage", ""))
        if kv is None or kv < MIN_KV * 1000:
            continue
        ring = [(p["lon"], p["lat"]) for p in (el.get("geometry") or [])]
        if len(ring) < 4:
            continue
        out.append(
            {
                "id": el["id"],
                "kv": kv / 1000.0,
                "ring": ring,
                "name": tags.get("name", ""),
                "operator": tags.get("operator", ""),
            }
        )
    return out


def _ring_polygon(ring):
    """A closed ring as a polygon, or ``None`` if it does not describe one."""
    from shapely.geometry import Polygon

    try:
        poly = Polygon(ring)
    except (ValueError, TypeError):
        return None
    return poly if poly.is_valid and poly.area > 0 else None


def _equipment(areas: list[dict]) -> list[dict]:
    """Equipment inside a transmission substation.

    Filtered here rather than in the caller because the unfiltered answer is
    three quarters of a million power nodes for the four thousand that are
    actually in a switchyard at this voltage - and a build input should not
    carry two hundred times the data it uses.
    """
    from shapely.geometry import Point
    from shapely.strtree import STRtree

    polys = [p for p in (_ring_polygon(a["ring"]) for a in areas) if p is not None]
    if not polys:
        return []
    tree = STRtree(polys)

    kinds = "|".join(EQUIPMENT_KINDS)
    data = _overpass(
        f"[out:json][timeout:900];("
        f'node["power"~"^({kinds})$"]({BBOX});'
        f'way["power"~"^(transformer|switchgear|busbar|converter)$"]({BBOX}););'
        f"out tags center;"
    )
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        kind = tags.get("power")
        if kind not in EQUIPMENT_KINDS:
            continue
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        if lon is None or lat is None:
            continue
        pt = Point(lon, lat)
        if not any(polys[i].contains(pt) for i in tree.query(pt)):
            continue
        sub_tag = EQUIPMENT_KINDS[kind]
        rec = {"lon": lon, "lat": lat, "power": kind}
        if sub_tag and tags.get(sub_tag):
            rec["type"] = tags[sub_tag]
        for t in EQUIPMENT_TAGS:
            if tags.get(t):
                rec[t] = tags[t]
        out.append(rec)
    return out


def _substations() -> list[dict]:
    data = _overpass(
        f"[out:json][timeout:300];"
        f'(node["power"="substation"]["voltage"]({BBOX});'
        f' way["power"="substation"]["voltage"]({BBOX}););'
        f"out center tags;"
    )
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        kv = _max_kv(tags.get("voltage", ""))
        if kv is None or kv < MIN_KV * 1000:
            continue
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        if lon is None or lat is None:
            continue
        out.append(
            {
                "id": el["id"],
                "lon": float(lon),
                "lat": float(lat),
                "kv": kv / 1000.0,
                "name": tags.get("name", ""),
                "operator": tags.get("operator", ""),
            }
        )
    return out


def _max_kv(value: str):
    """OSM packs multiple voltages into one tag as ``380000;220000``."""
    best = None
    for part in str(value).replace(",", ";").split(";"):
        part = part.strip()
        if not part.isdigit():
            continue
        v = int(part)
        best = v if best is None else max(best, v)
    return best


def build(refresh: bool = False) -> dict:
    if CACHE.exists() and not refresh:
        payload = json.loads(CACHE.read_text())
        # Top up rather than re-fetch: a cache written before structures
        # were collected is still a good cache of lines and boundary, and
        # the national line query is ten minutes of somebody else's server.
        if not payload.get("assets"):
            payload["assets"] = _assets()
            CACHE.write_text(json.dumps(payload))
        if not payload.get("equipment"):
            payload["areas"] = _substation_areas()
            payload["equipment"] = _equipment(payload["areas"])
            CACHE.write_text(json.dumps(payload))
        return payload
    payload = {
        "source": {
            "network": "OpenStreetMap via Overpass",
            "licence": "ODbL",
            "min_kv": MIN_KV,
            "bbox": BBOX,
        },
        "boundary": _boundary(),
        "lines": _lines(),
        "assets": _assets(),
        "substations": _substations(),
    }
    payload["areas"] = _substation_areas()
    payload["equipment"] = _equipment(payload["areas"])
    CACHE.write_text(json.dumps(payload))
    return payload


if __name__ == "__main__":
    import sys

    d = build(refresh="--refresh" in sys.argv)
    km = 0.0
    for ln in d["lines"]:
        r = ln["route"]
        for i in range(len(r) - 1):
            dlon = (r[i + 1][0] - r[i][0]) * math.cos(math.radians(r[i][1]))
            dlat = r[i + 1][1] - r[i][1]
            km += math.hypot(dlon * 111.32, dlat * 110.54)
    verts = sum(len(ln["route"]) for ln in d["lines"])
    print(f"boundary rings   {len(d['boundary']):,}")
    print(f"lines            {len(d['lines']):,}  ({km:,.0f} km, {verts:,} vertices)")
    print(f"substations      {len(d['substations']):,}")
    kinds = {}
    for a in d.get("assets", []):
        kinds[a["power"]] = kinds.get(a["power"], 0) + 1
    print(
        f"structure nodes  {len(d.get('assets', [])):,}  {dict(sorted(kinds.items()))}"
    )
    eq = {}
    for e in d.get("equipment", []):
        eq[e["power"]] = eq.get(e["power"], 0) + 1
    print(f"substation areas {len(d.get('areas', [])):,}")
    print(
        f"equipment        {len(d.get('equipment', [])):,}  {dict(sorted(eq.items()))}"
    )
    kvs = {}
    for ln in d["lines"]:
        kvs[ln["kv"]] = kvs.get(ln["kv"], 0) + 1
    print("by voltage:", dict(sorted(kvs.items())))
