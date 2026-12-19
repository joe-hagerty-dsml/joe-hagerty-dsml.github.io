"""Generate the library pages.

Seven pages share one side panel, one set of cross-links and one set of
prev/next relationships. Writing them by hand guarantees the navigation
drifts, so the content lives here as structured data and the HTML is
emitted from it.

    python3 tools/build_math.py      # equations, first
    python3 tools/build_pages.py     # then the pages

Output is committed. Nothing is assembled at page view: the generated HTML
references only local CSS and local SVG, so the site has no runtime
dependency on anything it does not ship.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "libraries"
ALT = json.loads((ROOT / "tools" / "figure-alt.json").read_text())

GH = "https://github.com/joe-hagerty-dsml"


# ----------------------------------------------------------------------
# content helpers
# ----------------------------------------------------------------------
def cube(
    model: int,
    *,
    level: int = 2,
    geometry: str = "hex",
    t: int = 0,
    stack: str = "build",
    floor: int = 250,
    view: str = "cube",
    snap: int = 0,
) -> str:
    """A deep link into the Austrian time cube, at one exact state.

    The viewer encodes its whole state in the fragment, so a sentence about
    a model on a day can hand the reader that model on that day rather than
    the front page of a map and an instruction. The argument order is the
    fragment's own order, and ``model`` is the index in the chooser.
    """
    parts = [model, level, geometry, "blue", t, stack, floor, view, snap]
    return "../maps/austria-hazard-cube-light.html#" + ",".join(str(p) for p in parts)


def fig(ref: str, caption: str) -> str:
    """A library figure, light/dark, with its alt text taken from the repo.

    The alt text is the one written alongside the figure in its own
    repository rather than a fresh description, so the two cannot diverge.
    """
    lib, name = ref.split("/")
    alt = ALT[ref]
    return (
        "<figure>\n  <picture>\n"
        f'    <source media="(prefers-color-scheme: dark)" '
        f'srcset="../assets/fig/{lib}/{name}-dark.svg">\n'
        f'    <img alt="{html.escape(alt, quote=True)}" '
        f'src="../assets/fig/{lib}/{name}-light.svg" loading="lazy" decoding="async">\n'
        "  </picture>\n"
        f"  <figcaption>{caption}</figcaption>\n</figure>"
    )


def eq(name: str, alt: str, size: str = "md", note: str = "") -> str:
    """A display equation, typeset to SVG by build_math.py."""
    tail = f'\n  <span class="eqnote">{note}</span>' if note else ""
    return (
        f'<div class="eq {size}">\n  <picture>\n'
        f'    <source media="(prefers-color-scheme: dark)" '
        f'srcset="../assets/math/{name}-dark.svg">\n'
        f'    <img alt="{html.escape(alt, quote=True)}" '
        f'src="../assets/math/{name}-light.svg" loading="lazy" decoding="async">\n'
        f"  </picture>{tail}\n</div>"
    )


def table(head: list[str], rows: list[list[str]], win: int | None = None) -> str:
    """A results table. ``win`` shades one row as the headline result."""
    th = "".join(f"<th>{h}</th>" for h in head)
    body = []
    for i, r in enumerate(rows):
        cls = ' class="win"' if i == win else ""
        tds = "".join(
            f"<td>{c}</td>" if j == 0 else f'<td class="num">{c}</td>'
            for j, c in enumerate(r)
        )
        body.append(f"<tr{cls}>{tds}</tr>")
    return (
        '<div class="tw"><table>\n<thead><tr>'
        + th
        + "</tr></thead>\n<tbody>\n"
        + "\n".join(body)
        + "\n</tbody>\n</table></div>"
    )


def note(label: str, body: str) -> str:
    return f'<div class="note"><span class="lbl">{label}</span>{body}</div>'


# ----------------------------------------------------------------------
# page model
# ----------------------------------------------------------------------
@dataclass
class Section:
    nav: str
    title: str
    body: str
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = re.sub(r"[^a-z0-9]+", "-", self.nav.lower()).strip("-")


@dataclass
class Library:
    slug: str
    role: str
    standfirst: str
    blurb: str
    sections: list[Section] = field(default_factory=list)
    chips: list[str] = field(default_factory=list)
    docs: list[tuple[str, str]] = field(default_factory=list)


# Repositories that are part of the suite but do not have a page here.
# Empty now that hzrd and rsk have pages of their own; the panel drops the
# section rather than rendering an empty heading.
ADJACENT: list[tuple[str, str]] = []


# ----------------------------------------------------------------------
# rendering
# ----------------------------------------------------------------------
HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta name="author" content="Joseph Hagerty">
<link rel="canonical" href="https://joe-hagerty-dsml.github.io/libraries/{canon}">
<meta property="og:type" content="article">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="https://joe-hagerty-dsml.github.io/libraries/{canon}">
<meta name="twitter:card" content="summary">
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><rect width='100' height='100' rx='18' fill='%231f3864'/><text x='50' y='70' font-size='56' font-family='Helvetica,Arial' font-weight='bold' fill='white' text-anchor='middle'>JH</text></svg>">
<link rel="stylesheet" href="../assets/site.css">
</head>
<body>
<div class="shell">
"""

FOOT = """
<script>
/* Highlight the section currently in view in the side panel. Progressive
   enhancement only: every link works with scripting disabled. */
(function () {
  var links = {}, panel = document.querySelector('.sub.current');
  if (!panel || !('IntersectionObserver' in window)) return;
  panel.querySelectorAll('a[href^="#"]').forEach(function (a) {
    links[a.getAttribute('href').slice(1)] = a;
  });
  var seen = new Set();
  var obs = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (e.isIntersecting) { seen.add(e.target.id); } else { seen.delete(e.target.id); }
    });
    var first = null;
    Object.keys(links).forEach(function (id) {
      if (!first && seen.has(id)) { first = id; }
    });
    Object.keys(links).forEach(function (id) {
      links[id].classList.toggle('here', id === first);
    });
  }, { rootMargin: '-72px 0px -62% 0px' });
  document.querySelectorAll('main section[id]').forEach(function (s) { obs.observe(s); });
})();
</script>
</body>
</html>
"""


def panel_html(libs: list[Library], current: str | None) -> str:
    """The side panel. Identical on every page but for which entry is open."""
    rows = []
    for lib in libs:
        on = " on" if lib.slug == current else ""
        rows.append(
            f'      <li><a class="lib{on}" href="{lib.slug}.html">'
            f"<b>{lib.slug}</b><i>{lib.role}</i></a>"
        )
        if lib.slug == current:
            subs = "".join(
                f'\n          <a href="#{s.id}">{s.nav}</a>' for s in lib.sections
            )
            rows.append(f'        <div class="sub current">{subs}\n        </div>')
        rows.append("      </li>")
    adjacent = (
        "\n\n    <h2>Adjacent</h2>\n    <ul>"
        + "".join(
            f'\n      <li><a class="ext" href="{GH}/{slug}"><b>{slug}</b> — {role}</a></li>'
            for slug, role in ADJACENT
        )
        + "\n    </ul>"
        if ADJACENT
        else ""
    )
    overview = " on" if current is None else ""
    # A plain nav rather than a <details> disclosure: on desktop the panel is
    # always open, and a closed <details> whose box is removed with
    # display:contents is not reliably rendered across browsers. Narrow
    # screens turn the same markup into a scrolling strip, in CSS alone.
    return f"""<a class="skip" href="#content">Skip to content</a>
<nav class="panel" aria-label="Libraries"><div class="panel-in">
  <a class="brand" href="../index.html">Joseph Hagerty<span>Data science &amp; machine learning</span></a>
  <a class="back" href="../index.html">&larr; Back to profile</a>

  <h2>Overview</h2>
  <ul class="strip">
    <li><a class="lib{overview}" href="index.html"><b>The suite</b><i>how the libraries compose</i></a></li>
  </ul>

  <h2>Libraries</h2>
  <ul class="strip">
{chr(10).join(rows)}
  </ul>

{adjacent}
</div></nav>"""


def render(
    libs: list[Library],
    lib: Library | None,
    title: str,
    desc: str,
    canon: str,
    eyebrow: str,
    heading: str,
    standfirst: str,
    links: str,
    sections: list[Section],
    pagenav: str,
) -> str:
    secs = []
    for s in sections:
        secs.append(
            f'<section id="{s.id}">\n<h2 class="sec">{s.title}</h2>\n{s.body}\n</section>'
        )
    return (
        HEAD.format(title=html.escape(title), desc=html.escape(desc), canon=canon)
        + panel_html(libs, lib.slug if lib else None)
        + '\n<main id="content"><div class="inner">\n\n<header>\n'
        + f'  <p class="eyebrow">{eyebrow}</p>\n  <h1>{heading}</h1>\n'
        + f'  <p class="standfirst">{standfirst}</p>\n{links}\n</header>\n\n'
        + "\n\n".join(secs)
        + f"\n\n{pagenav}\n</div></main>\n</div>\n"
        + FOOT
    )


def pagenav(libs: list[Library], i: int) -> str:
    """Previous / next across the overview and the six library pages."""
    stops = [("index.html", "The suite", "overview")] + [
        (f"{lb.slug}.html", lb.slug, lb.role) for lb in libs
    ]
    out = ['<nav class="pagenav">']
    if i > 0:
        href, name, role = stops[i - 1]
        out.append(f'  <a href="{href}"><small>Previous</small><b>{name}</b></a>')
    else:
        out.append("  <span></span>")
    if i < len(stops) - 1:
        href, name, role = stops[i + 1]
        out.append(f'  <a href="{href}"><small>Next</small><b>{name}</b></a>')
    out.append("</nav>")
    return "\n".join(out)


def links_for(lib: Library) -> str:
    rows = [f'  <a class="btn primary" href="{GH}/{lib.slug}">Repository</a>']
    for label, rel in lib.docs:
        rows.append(
            f'  <a class="btn" href="{GH}/{lib.slug}/blob/main/{rel}">{label}</a>'
        )
    chips = (
        '\n  <div class="chips">'
        + "".join(f'<span class="chip">{c}</span>' for c in lib.chips)
        + "</div>"
        if lib.chips
        else ""
    )
    return '<div class="repolinks">\n' + "\n".join(rows) + "\n</div>" + chips


def main() -> None:
    from content import LIBRARIES, OVERVIEW  # deferred: content imports this module

    OUT.mkdir(parents=True, exist_ok=True)
    written = []

    OUT.joinpath("index.html").write_text(
        render(
            LIBRARIES,
            None,
            "The suite — Joseph Hagerty",
            "Nine composable Python libraries for power-system forecasting, "
            "optimization, risk and asset monitoring.",
            "",
            "Open-source work",
            "The suite",
            OVERVIEW["standfirst"],
            OVERVIEW["links"],
            OVERVIEW["sections"],
            pagenav(LIBRARIES, 0),
        )
    )
    written.append("index.html")

    for i, lib in enumerate(LIBRARIES):
        OUT.joinpath(f"{lib.slug}.html").write_text(
            render(
                LIBRARIES,
                lib,
                f"{lib.slug} — {lib.role}",
                lib.blurb,
                f"{lib.slug}.html",
                "Open-source work",
                lib.slug,
                lib.standfirst,
                links_for(lib),
                lib.sections,
                pagenav(LIBRARIES, i + 1),
            )
        )
        written.append(f"{lib.slug}.html")

    for name in written:
        kb = OUT.joinpath(name).stat().st_size / 1024
        print(f"  {name:<16} {kb:6.1f} kB")
    print(f"{len(written)} pages written to {OUT}")


if __name__ == "__main__":
    main()
