"""Fetch real terrain and real weather for the circuit maps, and cache it.

    ~/Documents/repos/rsk/.venv/bin/python tools/fetch_forcing.py

Two public, keyless sources:

* **Open-Meteo elevation** for every H3 cell in the cover. This is where the
  spatial texture in the maps comes from. The Upper Rhine runs from a valley
  floor around 145 m to Black Forest foothills above 440 m inside 14 km, and
  the wind model's terrain kernels turn that relief into a per-cell exposure.
* **Open-Meteo ERA5 archive** for the regional weather over a real storm.

ERA5 is roughly a 25 km grid, so a 14 km region sits inside about one cell
and the weather carries no useful spatial structure of its own. That is not
a workaround, it is how the platform is built: regional forcing arrives
coarse, and the terrain engine is what resolves it onto the hazard grid.

The result is cached as JSON next to this script so the figure build is
reproducible offline and does not hammer a free service.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

CACHE = Path(__file__).resolve().parent / "forcing-cache.json"

# A real event: the Upper Rhine turned cold and wet at the end of November
# 2023 and iced up on 1 December, which is the window these maps cover.
START, END = "2023-11-24", "2023-12-06"
DAILY = (
    "temperature_2m_mean,temperature_2m_min,temperature_2m_max,"
    "wind_speed_10m_max,wind_gusts_10m_max,precipitation_sum,"
    "relative_humidity_2m_mean,shortwave_radiation_sum"
)


def _get(url: str, tries: int = 5, pause: float = 4.0):
    last = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as fh:
                return json.load(fh)
        except Exception as exc:  # pragma: no cover - network
            last = exc
            time.sleep(pause * (attempt + 1))
    raise RuntimeError(f"giving up on {url[:80]}...: {last}")


def elevation_grid(lat0, lat1, lon0, lon1, n: int = 28, batch: int = 100):
    """A regular DEM patch over the region, fetched politely.

    Sampling a grid and interpolating beats asking for 3,103 individual cell
    centers: it is a tenth of the requests, and terrain at 500 m sampling is
    smooth enough over this region that the interpolation error is far below
    the model's sensitivity to it.
    """
    lats = np.linspace(lat0, lat1, n)
    lons = np.linspace(lon0, lon1, n)
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    fa, fo = LA.ravel(), LO.ravel()
    out = []
    for i in range(0, fa.size, batch):
        q = urllib.parse.urlencode({
            "latitude": ",".join(f"{v:.5f}" for v in fa[i : i + batch]),
            "longitude": ",".join(f"{v:.5f}" for v in fo[i : i + batch]),
        })
        out.extend(_get(f"https://api.open-meteo.com/v1/elevation?{q}")["elevation"])
        time.sleep(1.2)
    return lats, lons, np.asarray(out, dtype=float).reshape(n, n)


def interpolate(lats, lons, grid, want_lat, want_lon) -> np.ndarray:
    """Bilinear lookup of the DEM patch at the cell centers."""
    gi = np.clip(np.searchsorted(lats, want_lat) - 1, 0, lats.size - 2)
    gj = np.clip(np.searchsorted(lons, want_lon) - 1, 0, lons.size - 2)
    dy = (want_lat - lats[gi]) / (lats[gi + 1] - lats[gi])
    dx = (want_lon - lons[gj]) / (lons[gj + 1] - lons[gj])
    dy, dx = np.clip(dy, 0, 1), np.clip(dx, 0, 1)
    return (
        grid[gi, gj] * (1 - dy) * (1 - dx)
        + grid[gi + 1, gj] * dy * (1 - dx)
        + grid[gi, gj + 1] * (1 - dy) * dx
        + grid[gi + 1, gj + 1] * dy * dx
    )


def weather(lat: float, lon: float) -> dict:
    """Daily ERA5 reanalysis for the storm window."""
    q = urllib.parse.urlencode({
        "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}",
        "start_date": START, "end_date": END, "daily": DAILY, "timezone": "UTC",
    })
    return _get(f"https://archive-api.open-meteo.com/v1/archive?{q}")


def build(cells: list[str], refresh: bool = False) -> dict:
    """Terrain for every cell, weather for the region, cached on disk."""
    if CACHE.exists() and not refresh:
        cached = json.loads(CACHE.read_text())
        if cached.get("cells") == list(cells):
            return cached

    import h3

    ll = np.array([h3.cell_to_latlng(c) for c in cells])
    pad = 0.004
    glat, glon, grid = elevation_grid(
        ll[:, 0].min() - pad, ll[:, 0].max() + pad,
        ll[:, 1].min() - pad, ll[:, 1].max() + pad,
    )
    elev = interpolate(glat, glon, grid, ll[:, 0], ll[:, 1])
    wx = weather(float(ll[:, 0].mean()), float(ll[:, 1].mean()))

    payload = {
        "source": {
            "terrain": "Open-Meteo elevation API (Copernicus DEM)",
            "weather": "Open-Meteo ERA5 archive",
            "window": [START, END],
            "center": [float(ll[:, 0].mean()), float(ll[:, 1].mean())],
        },
        "cells": list(cells),
        "elevation_m": elev.tolist(),
        "dem_grid": {"lats": glat.tolist(), "lons": glon.tolist(),
                     "elevation_m": grid.tolist()},
        "daily": wx["daily"],
        "daily_units": wx["daily_units"],
    }
    CACHE.write_text(json.dumps(payload))
    return payload


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_circuit_maps import cover, load_oberrhein

    circuit = load_oberrhein()
    cells = cover(circuit)
    print(f"fetching terrain for {len(cells):,} cells and weather for the region...")
    data = build(cells, refresh="--refresh" in sys.argv)
    e = np.array(data["elevation_m"])
    d = data["daily"]
    print(f"  elevation {e.min():.0f}-{e.max():.0f} m, std {e.std():.1f}")
    print(f"  {len(d['time'])} days, {d['time'][0]} to {d['time'][-1]}")
    print(f"  temperature {min(d['temperature_2m_mean']):.1f} to "
          f"{max(d['temperature_2m_mean']):.1f} C")
    print(f"  wind max {max(d['wind_speed_10m_max']) / 3.6:.1f} m/s, "
          f"precip total {sum(d['precipitation_sum']):.0f} mm")
    print(f"  cached to {CACHE}")
