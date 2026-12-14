"""Terrain from Terrarium elevation tiles, which is the right source here.

The first attempt asked a point-query API for a national grid and walked
into its hourly ceiling twice. Tiles are the shape the data is actually
published in: Terrarium encodes elevation in the RGB channels of ordinary
PNGs on S3, so a country is eighty-odd requests with no key and no quota,
and arrives at roughly 300 m rather than the 4 km a polite point-query
budget would have allowed.

Decoding is ``(R * 256 + G + B / 256) - 32768`` meters, which is exact
rather than a lookup: the three channels are a base-256 fixed-point number.
"""

from __future__ import annotations

import io
import math
import time
import urllib.request
from pathlib import Path

import numpy as np

CACHE = Path(__file__).resolve().parent / "austria-dem.npz"
ZOOM = 9          # about 300 m per pixel at these latitudes
DECIMATE = 2      # to about 600 m, which is finer than the hazard grid
URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def _tile_xy(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    r = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(r)) / math.pi) / 2.0 * n)
    return x, y


def _tile_bounds(x: int, y: int, z: int) -> tuple[float, float, float, float]:
    n = 2 ** z

    def lat_of(yy):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))

    return (
        x / n * 360.0 - 180.0,        # west
        lat_of(y + 1),                # south
        (x + 1) / n * 360.0 - 180.0,  # east
        lat_of(y),                    # north
    )


def fetch(west: float, south: float, east: float, north: float,
          zoom: int = ZOOM, decimate: int = DECIMATE, refresh: bool = False) -> dict:
    if CACHE.exists() and not refresh:
        d = np.load(CACHE)
        return {"lats": d["lats"], "lons": d["lons"], "elevation_m": d["elev"],
                "zoom": int(d["zoom"][0])}

    from PIL import Image

    x0, y1 = _tile_xy(west, south, zoom)
    x1, y0 = _tile_xy(east, north, zoom)
    nx, ny = x1 - x0 + 1, y1 - y0 + 1
    mosaic = np.empty((ny * 256, nx * 256), dtype=np.float32)
    for j, ty in enumerate(range(y0, y1 + 1)):
        for i, tx in enumerate(range(x0, x1 + 1)):
            raw = None
            for attempt in range(5):
                try:
                    req = urllib.request.Request(
                        URL.format(z=zoom, x=tx, y=ty),
                        headers={"User-Agent": "hazard-platform terrain"},
                    )
                    raw = urllib.request.urlopen(req, timeout=120).read()
                    break
                except Exception:  # noqa: BLE001
                    time.sleep(3 * (attempt + 1))
            if raw is None:
                raise RuntimeError(f"tile {zoom}/{tx}/{ty} would not come down")
            im = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"), dtype=np.float32)
            mosaic[j * 256 : (j + 1) * 256, i * 256 : (i + 1) * 256] = (
                im[:, :, 0] * 256.0 + im[:, :, 1] + im[:, :, 2] / 256.0 - 32768.0
            )
            time.sleep(0.12)

    # Mosaic corners, then decimate. Row 0 is the northern edge, which is
    # the convention every raster consumer in this project uses.
    w0, _, _, n0 = _tile_bounds(x0, y0, zoom)
    _, s1, e1, _ = _tile_bounds(x1, y1, zoom)
    elev = mosaic[::decimate, ::decimate]
    rows, cols = elev.shape
    # Web Mercator is not linear in latitude; the rows are evenly spaced in
    # mercator y, so the latitudes they correspond to are not evenly spaced.
    n_tiles = 2 ** zoom
    ytop = y0 * 256 / 256 / n_tiles
    ybot = (y1 + 1) * 256 / 256 / n_tiles
    merc = np.linspace(ytop, ybot, rows, endpoint=False) + (ybot - ytop) / rows / 2
    lats = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * merc))))
    lons = np.linspace(w0, e1, cols, endpoint=False) + (e1 - w0) / cols / 2

    np.savez_compressed(
        CACHE, lats=lats.astype(np.float64), lons=lons.astype(np.float64),
        elev=elev.astype(np.float32), zoom=np.array([zoom]),
    )
    return {"lats": lats, "lons": lons, "elevation_m": elev, "zoom": zoom}


if __name__ == "__main__":
    import sys

    d = fetch(9.3, 46.3, 17.3, 49.1, refresh="--refresh" in sys.argv)
    e = np.asarray(d["elevation_m"])
    print(f"DEM {e.shape[0]} x {e.shape[1]} at zoom {d['zoom']}")
    print(f"  {e.min():.0f} to {e.max():.0f} m   mean {e.mean():.0f} m")
    print(f"  lat {d['lats'].min():.3f} to {d['lats'].max():.3f}, "
          f"lon {d['lons'].min():.3f} to {d['lons'].max():.3f}")
    import math as _m
    dy = abs(d["lats"][1] - d["lats"][0]) * 110_540
    dx = abs(d["lons"][1] - d["lons"][0]) * 111_320 * _m.cos(_m.radians(47.5))
    print(f"  pixel about {dx:.0f} x {dy:.0f} m")
    print(f"  cache {CACHE.stat().st_size/1048576:.1f} MB")
