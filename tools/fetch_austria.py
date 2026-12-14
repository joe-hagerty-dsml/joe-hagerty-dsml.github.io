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


def _overpass(query: str, tries_per_endpoint: int = 2) -> dict:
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
                time.sleep(15 * (attempt + 1))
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
                "location": tags.get("location", "overhead"),
            }
        )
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
        return json.loads(CACHE.read_text())
    payload = {
        "source": {
            "network": "OpenStreetMap via Overpass",
            "licence": "ODbL",
            "min_kv": MIN_KV,
            "bbox": BBOX,
        },
        "boundary": _boundary(),
        "lines": _lines(),
        "substations": _substations(),
    }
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
    kvs = {}
    for ln in d["lines"]:
        kvs[ln["kv"]] = kvs.get(ln["kv"], 0) + 1
    print("by voltage:", dict(sorted(kvs.items())))
