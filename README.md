# joe-hagerty-dsml.github.io

Personal site for Joseph Hagerty — data science and machine learning leader working
across electric and gas utilities, power markets, grid analytics, and DER integration.

## Layout

- `index.html` — the profile page. Self-contained: styles inline, no external assets.
- `libraries/` — a walkthrough of eight open-source Python libraries, one page each
  plus an overview, sharing a side panel and a stylesheet.
- `assets/site.css` — the stylesheet for the library pages. Design tokens match the
  profile page so the two read as one site.
- `assets/fig/` — published copies of each library's own figures, light and dark.
- `assets/math/` — the display equations, typeset to SVG, light and dark.
- `joseph-hagerty-cv.pdf` — CV offered for download (phone number omitted for the
  public web).

Served by GitHub Pages from the `main` branch. `.nojekyll` keeps Pages from running
the content through Jekyll.

## No external assets

Nothing on this site is fetched from a third party at page view: no CDN, no web font,
no analytics, no mathematics renderer. Every stylesheet, image and equation is served
from this repository. The pages work offline and are not affected by someone else's
outage or someone else's change of terms.

The mathematics is the part that usually forces a CDN dependency. Here each display
equation is typeset once, to SVG, in both color schemes, and embedded behind a
`<picture>` element — the same way the figures are. Costs a build step, buys a page
with no runtime dependencies.

## Rebuilding

The library pages and the equations are generated. Both outputs are committed, so a
clone serves correctly without running anything.

```bash
python3 tools/build_math.py      # equations  -> assets/math/
python3 tools/build_pages.py     # pages      -> libraries/
./tools/copy_figures.sh          # figures    -> assets/fig/

# hzrd has no committed figures of its own, so its panels are generated here
# by calling the shipped kernels. Needs that checkout's interpreter:
~/Documents/repos/hzrd/.venv/bin/python tools/build_hzrd_figures.py

# The circuit maps need pandapower, pyproj, h3, plat and the hazard kernels
# in one place, which is the rsk checkout:
~/Documents/repos/rsk/.venv/bin/python tools/build_circuit_maps.py
```

## The circuit maps, and the one place this site fetches something

`build_circuit_maps.py` runs the platform over a real distribution network —
pandapower's `mv_oberrhein`, 179 buses and 108.7 km of line across 14 km of the Upper
Rhine, covered by 3,103 H3 resolution-9 cells.

Everything in it is real. The terrain is the Copernicus DEM through Open-Meteo, 143 m
on the valley floor to 539 m in the Black Forest foothills. The weather is ERA5 for
24 November to 6 December 2023, when the Upper Rhine turned cold and wet and iced up on
the first. The physics is the shipped kernels, and the risk numbers come from the real
`rsk` pipelines.

ERA5 is a ~25 km grid, so over a region this size it carries no spatial structure of its
own and everything you can see comes from the terrain — which is how the platform is
built, not a workaround. `fetch_forcing.py` caches both sources to
`tools/forcing-cache.json` so the build is reproducible offline and does not hammer a
free service.

`build_circuit_maps.py` also emits a six-model space-time cube through plat's `CubeLayer`:
galloping onset, wind loading, wet snow accretion, ice load, wind fatigue cycles and time
of wetness, over the same cells and the same thirteen days. It is rolled up one H3
resolution, because a volume costs cells times steps times models and at r9 the six come
to 154,000 polygons.

It emits two kinds of output. The static SVG panels under `assets/fig/circuits/` use
plat's own `ColorScale`, so they agree with plat about what a value looks like, and they
are embedded directly in the pages — self-contained, theme-aware, and printable like
everything else here.

It also writes plat's own WebGL maps to `maps/`. Those are the real article, with pan,
zoom and hover over all 3,103 cells. They are **linked rather than embedded**, because
plat's HTML loads deck.gl and maplibre from unpkg and a basemap style from Carto. The
pages themselves still fetch nothing at view time; only that one map, if a reader chooses
to open it.

`tools/content.py` holds the page copy. `tools/figures.manifest` lists which figures
are published and `tools/figure-alt.json` carries their alt text, taken from the
repository each figure belongs to so that a description and its figure cannot drift
apart. Most source repositories sit under `../`; `hzrd` and `rsk` have their own
checkouts beside the profile directory, and `copy_figures.sh` looks in both.

Both generators are deterministic: a fixed matplotlib hash salt and a suppressed date
field mean an unchanged equation is byte-identical between runs, so a diff shows only
what actually changed.

## Source of truth

Every figure, table and quoted number on the library pages is reproduced from the
library it describes, where it is generated by that repository's own scripts and
pinned by its test suite. The exception is `hzrd`, which ships no figures: its panels
are generated by `build_hzrd_figures.py`, which imports the hazard kernels and calls
them with each hazard's own config defaults, so a curve cannot drift from the physics
without the physics changing. The few panels there that plot measured outcomes rather
than computed physics carry the measurement in the source beside them and say so in
the caption. When a library changes, re-run `copy_figures.sh` and update
the affected copy in `tools/content.py`.
