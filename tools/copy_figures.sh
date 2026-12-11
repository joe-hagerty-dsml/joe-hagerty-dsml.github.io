#!/usr/bin/env bash
# Copy the curated figures out of each library's docs/figures into assets/fig.
# Source of truth is the library repo; this directory holds published copies.
set -euo pipefail
SRC="${1:-$HOME/Documents/repos/profile}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
missing=0
while read -r lib fig; do
  [[ "$lib" =~ ^#.*$ || -z "$lib" ]] && continue
  mkdir -p "$HERE/assets/fig/$lib"
  for mode in light dark; do
    # Most libraries sit under the profile directory; hzrd and rsk have their
    # own checkouts beside it. Look in both rather than hard-coding either.
    f="$SRC/$lib/docs/figures/$fig-$mode.svg"
    [[ -f "$f" ]] || f="$HOME/Documents/repos/$lib/docs/figures/$fig-$mode.svg"
    if [[ -f "$f" ]]; then
      cp "$f" "$HERE/assets/fig/$lib/$fig-$mode.svg"
    else
      echo "MISSING: $f" >&2; missing=1
    fi
  done
done < "$HERE/tools/figures.manifest"
n=$(find "$HERE/assets/fig" -name '*.svg' | wc -l)
echo "$n figure files in assets/fig"
exit $missing
