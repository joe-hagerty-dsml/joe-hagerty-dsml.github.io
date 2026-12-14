"""Terrain and weather for all of Austria, as fields rather than numbers.

The circuit study got away with one weather value per day: over 14 km,
ERA5's 25 km grid really is a constant, and everything spatial came from
the terrain. A country is 600 km across and that assumption dies - on the
first day of this window ERA5 has -3.2 C at 1,748 m in Tyrol and +2.9 C at
660 m in the east, and a model run on either number would be wrong
somewhere.

So both forcings are fetched as grids and interpolated: weather on a
quarter degree, which is about ERA5's own resolution and therefore the
finest grid that carries information rather than interpolation artifacts,
and terrain finely enough to resolve the hex grid it is sampled onto.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

CACHE = Path(__file__).resolve().parent / "austria-forcing-cache.json"
# Cached apart, because they come from different services with different
# limits: the archive API is generous and the elevation API has an hourly
# ceiling that a national grid walks straight into. Losing an hour of
# terrain fetching should not cost the weather as well.
WEATHER_CACHE = Path(__file__).resolve().parent / "austria-weather-cache.json"
TERRAIN_CACHE = Path(__file__).resolve().parent / "austria-terrain-cache.json"

START, END = "2023-11-24", "2023-12-06"
DAILY = ",".join(
    [
        "temperature_2m_mean",
        "temperature_2m_min",
        "temperature_2m_max",
        "wind_speed_10m_max",
        "wind_gusts_10m_max",
        "precipitation_sum",
        "snowfall_sum",
        "relative_humidity_2m_mean",
    ]
)

# Austria's bounding box with a margin, so interpolation near the border
# is interpolation rather than extrapolation.
WEST, SOUTH, EAST, NORTH = 9.3, 46.3, 17.3, 49.1

WEATHER_STEP_DEG = 0.25   # ERA5's own grid; finer would invent detail
TERRAIN_STEP_DEG = 0.05   # about 3.9 km, comparable to an H3 r6 cell


def _get(url: str, tries: int = 8, pause: float = 8.0):
    """One call, with a long back-off on 429.

    A national grid is thousands of points and the public API is free; the
    polite thing and the thing that actually finishes are the same thing.
    """
    last = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as exc:
            last = exc
            # 429 means slow down, not try again immediately.
            time.sleep((45.0 if exc.code == 429 else pause) * (attempt + 1))
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(pause * (attempt + 1))
    raise RuntimeError(f"gave up on {url[:90]}...: {last}")


def weather_grid(step: float = WEATHER_STEP_DEG, batch: int = 40) -> dict:
    lats = np.arange(SOUTH, NORTH + 1e-9, step)
    lons = np.arange(WEST, EAST + 1e-9, step)
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    fa, fo = LA.ravel(), LO.ravel()

    got_lat, got_lon, got_elev, daily = [], [], [], {}
    days = None
    for i in range(0, fa.size, batch):
        q = urllib.parse.urlencode(
            {
                "latitude": ",".join(f"{v:.4f}" for v in fa[i : i + batch]),
                "longitude": ",".join(f"{v:.4f}" for v in fo[i : i + batch]),
                "start_date": START,
                "end_date": END,
                "daily": DAILY,
                "timezone": "UTC",
            }
        )
        out = _get(f"https://archive-api.open-meteo.com/v1/archive?{q}")
        for entry in out if isinstance(out, list) else [out]:
            got_lat.append(entry["latitude"])
            got_lon.append(entry["longitude"])
            got_elev.append(entry.get("elevation"))
            d = entry["daily"]
            days = d["time"]
            for key, values in d.items():
                if key == "time":
                    continue
                daily.setdefault(key, []).append(values)
        time.sleep(2.5)

    return {
        "lat": got_lat,
        "lon": got_lon,
        "model_elevation_m": got_elev,
        "days": days,
        # (n_points, n_days) per variable.
        "daily": {k: v for k, v in daily.items()},
        "step_deg": step,
    }


# Partial terrain, so a rate limit costs the last request rather than the
# whole grid. A national DEM fetch is long enough that losing it twice is
# the difference between finishing and not.
PARTIAL = Path(__file__).resolve().parent / "austria-terrain-partial.json"


def terrain_grid(step: float = TERRAIN_STEP_DEG, batch: int = 100) -> dict:
    lats = np.arange(SOUTH, NORTH + 1e-9, step)
    lons = np.arange(WEST, EAST + 1e-9, step)
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    fa, fo = LA.ravel(), LO.ravel()
    elev: list[float] = []
    if PARTIAL.exists():
        saved = json.loads(PARTIAL.read_text())
        if saved.get("step") == step and saved.get("total") == int(fa.size):
            elev = saved["elevation"]
            print(f"  resuming terrain at {len(elev):,} of {fa.size:,}")
    for i in range(len(elev), fa.size, batch):
        q = urllib.parse.urlencode(
            {
                "latitude": ",".join(f"{v:.5f}" for v in fa[i : i + batch]),
                "longitude": ",".join(f"{v:.5f}" for v in fo[i : i + batch]),
            }
        )
        elev.extend(_get(f"https://api.open-meteo.com/v1/elevation?{q}")["elevation"])
        PARTIAL.write_text(json.dumps({"step": step, "total": int(fa.size),
                                       "elevation": elev}))
        time.sleep(2.5)
    PARTIAL.unlink(missing_ok=True)
    return {
        "lats": lats.tolist(),
        "lons": lons.tolist(),
        "elevation_m": np.asarray(elev, dtype=float).reshape(lats.size, lons.size).tolist(),
        "step_deg": step,
    }


def build(refresh: bool = False) -> dict:
    if CACHE.exists() and not refresh:
        return json.loads(CACHE.read_text())

    if WEATHER_CACHE.exists() and not refresh:
        weather = json.loads(WEATHER_CACHE.read_text())
    else:
        weather = weather_grid()
        WEATHER_CACHE.write_text(json.dumps(weather))

    if TERRAIN_CACHE.exists() and not refresh:
        terrain = json.loads(TERRAIN_CACHE.read_text())
    else:
        terrain = terrain_grid()
        TERRAIN_CACHE.write_text(json.dumps(terrain))

    payload = {
        "source": {
            "terrain": "Open-Meteo elevation API (Copernicus DEM)",
            "weather": "Open-Meteo ERA5 archive",
            "window": [START, END],
            "bbox": [WEST, SOUTH, EAST, NORTH],
        },
        "weather": weather,
        "terrain": terrain,
    }
    CACHE.write_text(json.dumps(payload))
    return payload


if __name__ == "__main__":
    import sys

    d = build(refresh="--refresh" in sys.argv)
    w, t = d["weather"], d["terrain"]
    tm = np.asarray(w["daily"]["temperature_2m_mean"], dtype=float)
    wind = np.asarray(w["daily"]["wind_speed_10m_max"], dtype=float)
    elev = np.asarray(t["elevation_m"], dtype=float)
    print(f"weather: {len(w['lat']):,} points x {len(w['days'])} days at {w['step_deg']} deg")
    print(f"  temperature {tm.min():6.1f} to {tm.max():5.1f} C   "
          f"spread across the country on day 0: {tm[:,0].max()-tm[:,0].min():.1f} C")
    print(f"  wind max    {wind.min():6.1f} to {wind.max():5.1f} km/h")
    print(f"terrain: {elev.shape[0]}x{elev.shape[1]} at {t['step_deg']} deg "
          f"({elev.min():.0f} to {elev.max():.0f} m)")
    print(f"cache {CACHE.stat().st_size/1048576:.1f} MB")
