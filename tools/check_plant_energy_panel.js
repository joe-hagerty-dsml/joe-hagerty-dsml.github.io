// Does the energy panel run, and does it reach its findings?
//
//     node tools/check_plant_energy_panel.js
//
// The cross-check next door proves the engine matches the library. This
// proves the panel on top of it runs, closes its own waterfall, responds to
// each slider in the direction the physics requires, and draws every figure
// it claims to.
//
// That last one was added after the loss-by-cause chart was found asking for
// a figure kind the kit does not define, with data shaped for a different
// kind. It drew nothing and reported nothing, because a figure spec is read
// by a renderer that skips what it does not recognize - unlike a compute,
// which throws.

import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { createRequire } from "node:module";

const here = new URL(".", import.meta.url).pathname;
const engine = readFileSync(here + "plant_energy_model.js", "utf8")
  .replace(/export function /g, "function ").replace(/export const /g, "const ");
const panel = readFileSync(here + "plant_energy_panel.js", "utf8");
const data = JSON.parse(readFileSync(here + "../assets/plant-energy.json", "utf8"));
const compute = new Function(
  "ctx", "params", engine + "\n" + panel + "\nreturn platCompute(ctx, params);",
);

const base = {
  mount: 1, gcr: 1, dcAcRatio: 1.30, poiMw: 15,
  padKva: 0, dcWire: 0,
};
const run = (over = {}) => compute({ data }, { ...base, ...over });

let failures = 0;
const check = (name, ok, detail) => {
  console.log(ok ? `  ok    ${name}` : `  FAIL  ${name}${detail ? "  — " + detail : ""}`);
  if (!ok) failures += 1;
};

const out = run();
check("compute returns a summary", out.summary.length === 4);
check("five report blocks on tracking", out.report.length === 5, String(out.report.length));
check("every block has a title and note",
  out.report.every((b) => b.title && b.note && b.rows));

// The waterfall must close. A residual means a term went missing.
const residualRow = out.report[0].rows.find((r) => r[0] === "closure residual");
const residual = Math.abs(parseFloat(residualRow[1]));
check("the waterfall closes", residual < 1e-3, residualRow[1]);

// Raising the DC/AC ratio must raise clipping and raise delivered energy.
const low = run({ dcAcRatio: 1.05 });
const high = run({ dcAcRatio: 1.75 });
const clip = (o) => parseFloat(
  o.report[2].rows.find((r) => r[0] === "clipped")[1]);
const delivered = (o) => parseFloat(o.summary[1][1]);
check("more DC means more clipping", clip(high) > clip(low),
  `${clip(low)} -> ${clip(high)}`);
check("and more delivered energy", delivered(high) > delivered(low),
  `${delivered(low)} -> ${delivered(high)}`);

// A lower POI limit must curtail and must not raise delivery.
const tight = run({ poiMw: 8 });
const curtailed = parseFloat(
  tight.report[2].rows.find((r) => r[0] === "curtailed")[1]);
check("a tight POI limit curtails", curtailed > 0, String(curtailed));
check("and does not raise delivery", delivered(tight) < delivered(out));

// No-load loss must not fall when the plant is curtailed: it is paid anyway.
const noLoad = (o) => parseFloat(
  o.report[1].rows.find((r) => r[0] === "pad-mount no-load")[1]);
check("no-load loss survives curtailment",
  Math.abs(noLoad(tight) - noLoad(out)) < 1e-9,
  `${noLoad(out)} vs ${noLoad(tight)}`);

// A bigger pad-mount must raise no-load loss and lower load loss.
const bigPad = run({ padKva: 1 });
check("a bigger pad-mount costs more no-load", noLoad(bigPad) > noLoad(out));

// Fatter DC wire must lower the DC wiring loss.
const wiring = (o) => parseFloat(
  o.report[0].rows.find((r) => r[0] === "DC wiring")[1]);
const fat = run({ dcWire: 2 });
check("fatter DC wire loses less", wiring(fat) < wiring(out),
  `${wiring(out)} -> ${wiring(fat)}`);

// Higher GCR must lower specific yield.
const yieldOf = (o) => parseFloat(o.summary[2][1]);
check("higher ground cover ratio lowers specific yield",
  yieldOf(run({ gcr: 3 })) < yieldOf(run({ gcr: 0 })),
  `${yieldOf(run({ gcr: 0 }))} -> ${yieldOf(run({ gcr: 3 }))}`);

// Fixed tilt drops the GCR block, since it does not apply.
const fixed = run({ mount: 0 });
check("fixed tilt has no ground-cover block", fixed.report.length === 4,
  String(fixed.report.length));
check("and delivers less than tracking", delivered(fixed) < delivered(out));

// --- every figure spec, against the kit that actually ships -------------
// The kit is lifted out of plat rather than vendored, so this checks the
// renderer the page will be drawn by and not a copy of it.
function loadDraw() {
  const kitPath = here + "../../plat/src/plat/renderers/kit.py";
  const py = readFileSync(kitPath, "utf8");
  const start = py.indexOf("FIGURES_JS =");
  if (start < 0) throw new Error(`no FIGURES_JS in ${kitPath}`);
  const open = py.indexOf('"""', start) + 3;
  let js = py.slice(open, py.indexOf('"""', open)).replace(/^\\\n/, "");
  for (const token of js.match(/__[A-Z]+__/g) || []) js = js.split(token).join("'#888'");
  js += `
figColors = () => ({ink:'#111',ink2:'#333',muted:'#888',grid:'#ccc',cool:'#36c',
                    warm:'#d64',face:'#fff',accent:'#36c',s2:'#2a8'});
module.exports = {DRAW};`;
  const tmp = `${tmpdir()}/_plat_kit_${process.pid}.js`;
  writeFileSync(tmp, js);
  try { return createRequire(import.meta.url)(tmp).DRAW; } finally { unlinkSync(tmp); }
}

const calls = [];
const stubCanvas = new Proxy({}, {
  get: (_t, k) => {
    if (k === "canvas") return { width: 320, height: 160 };
    if (["fillStyle", "strokeStyle", "lineWidth", "globalAlpha", "textAlign",
         "font", "lineJoin"].includes(k)) return "";
    return (...a) => {
      calls.push(k);
      return k === "measureText" ? { width: 10 * String(a[0] || "").length } : undefined;
    };
  },
  set: () => true,
});

const DRAW = loadDraw();
let specs = 0;
for (const over of [{}, { mount: 0 }, { gcr: 0 }, { gcr: 3 }, { dcAcRatio: 1.1 },
                    { dcAcRatio: 1.6 }, { poiMw: 5 }, { padKva: 2 }, { dcWire: 2 }]) {
  const res = run(over);
  for (const block of res.report) {
    for (const row of block.rows) {
      const spec = row && row[2];
      if (!spec || !spec.fig) continue;
      specs += 1;
      const fn = DRAW[spec.fig];
      if (!fn) {
        check(`DRAW.${spec.fig} exists (${spec.title})`, false,
          `kit defines ${Object.keys(DRAW).sort().join(", ")}`);
        continue;
      }
      calls.length = 0;
      try {
        fn(stubCanvas, 320, spec.height || 150, { spec });
      } catch (err) {
        check(`${spec.fig} (${spec.title}) draws`, false, err.message);
        continue;
      }
      check(`${spec.fig} (${spec.title}) draws`, calls.length > 0, "drew nothing");
    }
  }
}
console.log(`  ${specs} figure specs checked`);

console.log(failures === 0 ? "\nall checks passed" : `\n${failures} CHECK(S) FAILED`);
process.exit(failures === 0 ? 0 : 1);
