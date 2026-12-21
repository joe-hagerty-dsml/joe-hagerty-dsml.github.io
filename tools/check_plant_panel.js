// Does the panel's compute actually run, and does it say the right thing at
// the case the page is built around?
//
//     node tools/check_plant_panel.js
//
// The cross-check next door proves the engine matches the library. This
// proves the panel on top of it runs at all and reaches the finding: a 1 MW
// plant passing both conventional screens while the fuse-saving scheme on the
// lateral goes away.

import { readFileSync } from "node:fs";

const here = new URL(".", import.meta.url).pathname;
const engine = readFileSync(here + "plant_protection_model.js", "utf8")
  .replace(/export function /g, "function ")
  .replace(/export const /g, "const ");
const panel = readFileSync(here + "plant_protection_panel.js", "utf8");
const platCompute = new Function(
  "ctx", "params",
  engine + "\n" + panel + "\nreturn platCompute(ctx, params);",
);

const defaults = {
  plantMw: 1.0, position: 25.0, feederOhm: 1.30, curve: 1,
  pickupA: 600.0, timeDial: 1.0, lateralA: 700.0,
};

let failures = 0;
function check(name, condition, detail) {
  if (condition) {
    console.log(`  ok    ${name}`);
  } else {
    console.log(`  FAIL  ${name}${detail ? "  — " + detail : ""}`);
    failures += 1;
  }
}

const out = platCompute({ data: {} }, defaults);
check("compute returns a summary", Array.isArray(out.summary) && out.summary.length === 4);
check("compute returns four report blocks", out.report.length === 4);
check(
  "every report block has a title and a note",
  out.report.every((b) => b.title && b.note && Array.isArray(b.rows)),
);

const screens = out.report[0].rows;
check("penetration passes at 1 MW", screens[0][1].includes("pass"), screens[0][1]);
check("fault contribution passes at 1 MW", screens[1][1].includes("pass"), screens[1][1]);
check(
  "and sits at 8% of the threshold",
  screens[2][1].startsWith("8%"),
  screens[2][1],
);

const fuse = out.report[3];
check(
  "fuse saving is gone at the default lateral",
  fuse.title === "fuse saving is gone",
  fuse.title,
);
check(
  "and it is not blamed on a pre-existing failure",
  !fuse.note.includes("already broken"),
);

// Below the crossover with no plant, the scheme must hold.
const tiny = platCompute({ data: {} }, { ...defaults, plantMw: 0.5, lateralA: 400 });
check("a small plant on a low lateral leaves it working",
  tiny.report[3].title === "fuse saving still works", tiny.report[3].title);

// Far above the crossover it is broken regardless, and says so.
const high = platCompute({ data: {} }, { ...defaults, lateralA: 1500 });
check("above the crossover it reports a pre-existing failure",
  high.report[3].title === "fuse saving was already broken", high.report[3].title);

// Position: the effect must fall as the plant moves toward the fault.
const near = platCompute({ data: {} }, { ...defaults, plantMw: 20, position: 10 });
const far = platCompute({ data: {} }, { ...defaults, plantMw: 20, position: 90 });
const ms = (o) => parseFloat(o.summary[2][1]);
check("desensitization falls as the plant moves to the fault",
  ms(near) > ms(far), `${ms(near)} vs ${ms(far)} ms`);

// A relay pushed below pickup must say so rather than render a number.
const swamped = platCompute({ data: {} }, { ...defaults, plantMw: 30, pickupA: 1200 });
check("a relay below pickup is reported, not drawn",
  typeof swamped.summary[2][1] === "string");

console.log(failures === 0
  ? `\nall checks passed`
  : `\n${failures} CHECK(S) FAILED`);
process.exit(failures === 0 ? 0 : 1);
