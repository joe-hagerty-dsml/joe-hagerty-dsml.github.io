"""The circuit as a physical asset inventory, not a one-line diagram.

A power-flow model has buses and branches. An asset owner has poles,
conductors, cable sections, transformers, switchgear and substations, and
the hazard that threatens each one depends on how it is built. The
distinction is not cosmetic here: ``mv_oberrhein`` is 90% underground
cable, and galloping, ice loading and aeolian fatigue are things that
happen to conductors in air. Running them over a buried circuit and
reporting the result would be a category error.

So this module takes the published network and resolves it into what is
actually in the ground and on the poles.

**What is real, from the published network**

* Two 110/20 kV substations, 25 MVA each.
* 181 line sections with their surveyed routes - two to nine vertices
  apiece, following roads and field boundaries rather than running
  bus-to-bus.
* Construction type per section, which is what decides exposure: 10
  overhead spans totalling 10.8 km on ``243-AL1/39-ST1A`` (243 mm**2
  aluminum over a 39 mm**2 steel core, 645 A), and 171 buried sections
  totalling 98 km on ``NA2XS2Y`` 185 and 240 mm**2 XLPE.
* 147 distribution transformers, sized from the load at each bus.
* 322 switches: four circuit breakers and 318 load-break switches, six of
  them normally open - the points that make a meshed ring run radial.
* 153 embedded photovoltaic generators.

**What is engineered here, and is not survey data**

* Pole positions. Structures are placed along the real route at a standard
  span, because the published model has no structure list. The count
  follows from the route length and the span, and both are stated.
* Pole class. Tangent, angle or dead-end is derived from the bearing
  change at each structure, which is the rule a designer would apply - not
  a record of what is standing there.
* Burial depth, assumed at the German MV standard, which frost depth is
  compared against.

Nothing in the second list is presented as measured, and nothing in the
first is invented.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import numpy as np

# Standard ruling span for 20 kV ACSR on concrete or wood poles. Real
# spans vary with terrain and crossing clearances; this is the design
# value the structure count follows from, and it is reported with it.
SPAN_M = 80.0

# Bearing change above which a structure carries transverse load from the
# conductor tension and is built as an angle rather than a tangent.
ANGLE_DEG = 5.0

# German MV cable is laid at 0.8 m. Frost depth is compared against this,
# so it is the one assumed number that changes a hazard result.
BURIAL_DEPTH_M = 0.8

EARTH_R = 6_371_000.0


def _coords(value):
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    geo = json.loads(value) if isinstance(value, str) else value
    return geo["coordinates"] if isinstance(geo, dict) else geo


def _haversine(a, b) -> float:
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlon, dlat = lon2 - lon1, lat2 - lat1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(h)))


def _route_length_m(route) -> float:
    return sum(_haversine(route[i], route[i + 1]) for i in range(len(route) - 1))


def _walk(route, spacing_m: float) -> list[tuple[float, float]]:
    """Points every ``spacing_m`` along a polyline, ends included.

    Structures sit on the route rather than on the straight line between
    its endpoints, which is the whole reason the surveyed geometry is
    worth keeping: a span that follows a field boundary is exposed where
    the boundary is, not where the chord is.
    """
    total = _route_length_m(route)
    if total <= 0:
        return [tuple(route[0])]
    n = max(1, int(round(total / spacing_m)))
    want = np.linspace(0.0, total, n + 1)
    out, acc, j = [], 0.0, 0
    for target in want:
        while j < len(route) - 2 and acc + _haversine(route[j], route[j + 1]) < target:
            acc += _haversine(route[j], route[j + 1])
            j += 1
        seg = _haversine(route[j], route[j + 1])
        f = 0.0 if seg <= 0 else min(1.0, max(0.0, (target - acc) / seg))
        out.append(
            (
                route[j][0] + f * (route[j + 1][0] - route[j][0]),
                route[j][1] + f * (route[j + 1][1] - route[j][1]),
            )
        )
    return out


def _bearing(a, b) -> float:
    lon1, lat1 = math.radians(a[0]), math.radians(a[1])
    lon2, lat2 = math.radians(b[0]), math.radians(b[1])
    dlon = lon2 - lon1
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return math.degrees(math.atan2(y, x)) % 360.0


def _turn(prev, here, nxt) -> float:
    delta = abs(_bearing(here, nxt) - _bearing(prev, here))
    return min(delta, 360.0 - delta)


@dataclass
class Inventory:
    """Everything physical, keyed by class."""

    substations: list[dict] = field(default_factory=list)
    poles: list[dict] = field(default_factory=list)
    spans: list[dict] = field(default_factory=list)
    cables: list[dict] = field(default_factory=list)
    transformers: list[dict] = field(default_factory=list)
    switches: list[dict] = field(default_factory=list)
    generators: list[dict] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {
            "substations": len(self.substations),
            "poles": len(self.poles),
            "overhead spans": len(self.spans),
            "cable sections": len(self.cables),
            "distribution transformers": len(self.transformers),
            "switches": len(self.switches),
            "PV generators": len(self.generators),
        }

    def overhead_km(self) -> float:
        return sum(s["length_m"] for s in self.spans) / 1000.0

    def cable_km(self) -> float:
        return sum(c["length_m"] for c in self.cables) / 1000.0


# Which hazards reach which asset class. The point of the inventory.
#
# A conductor in air gallops, ices, fatigues in the wind and catches wet
# snow. A cable at 0.8 m does none of those; it is threatened by the
# ground moving around it and by what the soil does to its sheath. Putting
# an overhead hazard on a buried asset is not conservative, it is wrong,
# and it was what the earlier version of this map did to 90% of the
# circuit.
EXPOSURE = {
    "pole": ("Wind loading", "Ice load", "Wet snow accretion"),
    "span": (
        "Galloping onset",
        "Ice load",
        "Wind loading",
        "Wet snow accretion",
        "Wind fatigue cycles",
    ),
    "cable": ("Time of wetness",),
    "substation": ("Wind loading", "Time of wetness"),
    "transformer": ("Wind loading", "Time of wetness"),
    "switch": ("Wind loading", "Time of wetness", "Ice load"),
    "generator": ("Wind loading", "Wet snow accretion"),
}


def build(net, *, span_m: float = SPAN_M) -> Inventory:
    """Resolve a pandapower network into physical assets."""
    import pandapower as pp

    inv = Inventory()
    bus_pt = {}
    for bus, raw in net.bus.geo.items():
        c = _coords(raw)
        if c:
            bus_pt[bus] = (float(c[0]), float(c[1]))

    # --- substations: where the transmission system hands over ---
    for i, row in net.trafo.iterrows():
        pt = bus_pt.get(row.lv_bus) or bus_pt.get(row.hv_bus)
        if pt is None:
            continue
        inv.substations.append(
            {
                "id": f"SUB-{len(inv.substations) + 1:02d}",
                "name": row["name"],
                "lon": pt[0],
                "lat": pt[1],
                "rating_mva": float(row.sn_mva),
                "hv_kv": float(row.vn_hv_kv),
                "lv_kv": float(row.vn_lv_kv),
                "std_type": row.std_type,
            }
        )

    # --- lines: overhead or buried decides everything downstream ---
    for idx, row in net.line.iterrows():
        route = _coords(row.geo)
        if not route or len(route) < 2:
            a, b = bus_pt.get(row.from_bus), bus_pt.get(row.to_bus)
            if not a or not b:
                continue
            route = [list(a), list(b)]
        route = [(float(x), float(y)) for x, y in route]
        spec = pp.load_std_type(net, row.std_type, "line")
        overhead = spec.get("type") == "ol"
        length_m = _route_length_m(route)

        if not overhead:
            inv.cables.append(
                {
                    "id": f"CBL-{len(inv.cables) + 1:04d}",
                    "line": int(idx),
                    "route": route,
                    "length_m": length_m,
                    "cable_type": row.std_type,
                    "csa_mm2": spec.get("q_mm2"),
                    "ampacity_a": spec.get("max_i_ka", 0) * 1000.0,
                    "burial_depth_m": BURIAL_DEPTH_M,
                    "construction": "buried",
                }
            )
            continue

        # Structures along the surveyed route, then spans between them.
        pts = _walk(route, span_m)
        first = len(inv.poles)
        for k, pt in enumerate(pts):
            if k == 0 or k == len(pts) - 1:
                cls = "dead-end"
            elif _turn(pts[k - 1], pt, pts[k + 1]) >= ANGLE_DEG:
                cls = "angle"
            else:
                cls = "tangent"
            inv.poles.append(
                {
                    "id": f"STR-{len(inv.poles) + 1:04d}",
                    "line": int(idx),
                    "lon": pt[0],
                    "lat": pt[1],
                    "pole_class": cls,
                    # Standard 20 kV construction, not a survey.
                    "height_m": 12.0 if cls == "tangent" else 14.0,
                    "material": "concrete",
                    "construction": "overhead",
                }
            )
        for k in range(len(pts) - 1):
            inv.spans.append(
                {
                    "id": f"SPN-{len(inv.spans) + 1:04d}",
                    "line": int(idx),
                    "route": [pts[k], pts[k + 1]],
                    "length_m": _haversine(pts[k], pts[k + 1]),
                    "conductor": row.std_type,
                    "csa_mm2": spec.get("q_mm2"),
                    "ampacity_a": spec.get("max_i_ka", 0) * 1000.0,
                    "from_pole": inv.poles[first + k]["id"],
                    "to_pole": inv.poles[first + k + 1]["id"],
                    "construction": "overhead",
                }
            )

    # --- distribution transformers, sized from the load they carry ---
    by_bus = net.load.groupby("bus").agg(p_mw=("p_mw", "sum"), q=("q_mvar", "sum"))
    for bus, row in by_bus.iterrows():
        pt = bus_pt.get(bus)
        if pt is None:
            continue
        demand = float(np.hypot(row.p_mw, row.q)) * 1000.0
        # Next standard rating above the connected load.
        ratings = [100, 160, 250, 400, 630, 1000]
        kva = next((r for r in ratings if r >= demand), ratings[-1])
        inv.transformers.append(
            {
                "id": f"TX-{len(inv.transformers) + 1:04d}",
                "bus": int(bus),
                "lon": pt[0],
                "lat": pt[1],
                "rating_kva": kva,
                "connected_kva": round(demand, 1),
                "construction": "ground",
            }
        )

    # --- switchgear, including the open points that make the ring radial ---
    for idx, row in net.switch.iterrows():
        pt = bus_pt.get(row.bus)
        if pt is None:
            continue
        inv.switches.append(
            {
                "id": f"SW-{len(inv.switches) + 1:04d}",
                "bus": int(row.bus),
                "lon": pt[0],
                "lat": pt[1],
                "device": "circuit breaker" if row.type == "CB" else "load-break switch",
                "normally_open": not bool(row.closed),
                "construction": "ground",
            }
        )

    # --- embedded generation ---
    for idx, row in net.sgen.iterrows():
        pt = bus_pt.get(row.bus)
        if pt is None:
            continue
        inv.generators.append(
            {
                "id": f"PV-{len(inv.generators) + 1:04d}",
                "bus": int(row.bus),
                "lon": pt[0],
                "lat": pt[1],
                "rating_mw": float(row.p_mw),
                "technology": row.type,
                "construction": "ground",
            }
        )
    return inv
