// Exercise the evaluation panel the way a browser would, outside one.
//
//     KIT=$(mktemp) node tools/check_nodal_panel.js
//
// Two checks, and both exist because the failures they catch are invisible
// everywhere else. A page builds, deploys and serves perfectly while its
// compute throws on the fourth dropdown value or hands a figure a spec the
// renderer cannot read; the only report is a blank panel in a browser nobody
// opened during the build.
//
//   1. platCompute over the parameter space, failing on a throw, an empty
//      result, or a NaN that reached a printed row.
//   2. Every figure spec it emits, fed to the kit's own DRAW function with a
//      stub canvas. Step 1 passing says nothing about step 2: a spec with the
//      wrong field name returns cleanly from the compute and draws nothing.
//
// The kit is read from plat rather than vendored, so this checks the renderer
// that actually ships.

const fs = require('fs');
const path = require('path');

const HERE = __dirname;
const SITE = path.dirname(HERE);
const PLAT = process.env.PLAT_KIT
  || path.join(path.dirname(SITE), 'plat', 'src', 'plat', 'renderers', 'kit.py');

const engine = fs.readFileSync(path.join(HERE, 'filt_evt_model.js'), 'utf8');
const panel = fs.readFileSync(path.join(HERE, 'filt_evt_panel.js'), 'utf8');
const data = JSON.parse(fs.readFileSync(path.join(SITE, 'assets', 'caiso-dam.json'), 'utf8'));

const ctx = {data: {
  nodes: Object.fromEntries(
    Object.entries(data.nodes).map(([k, v]) => [k, {node: v.node, values: v.values}])),
  order: Object.keys(data.nodes),
}};

const compute = new Function(
  'ctx', 'params', `${engine}\n${panel}\nreturn platCompute(ctx, params);`);

// --- the kit, lifted out of the Python module that carries it ------------
function loadDraw() {
  const py = fs.readFileSync(PLAT, 'utf8');
  const start = py.indexOf('FIGURES_JS =');
  if (start < 0) throw new Error(`no FIGURES_JS in ${PLAT}`);
  const open = py.indexOf('"""', start) + 3;
  const end = py.indexOf('"""', open);
  if (open < 3 || end < 0) throw new Error(`FIGURES_JS in ${PLAT} is not a """ string`);
  // The literal opens with a backslash-newline continuation.
  let js = py.slice(open, end).replace(/^\\\n/, '');
  for (const token of js.match(/__[A-Z]+__/g) || []) js = js.split(token).join("'#888'");
  js += `
figColors = () => ({ink:'#111',ink2:'#333',muted:'#888',grid:'#ccc',cool:'#36c',
                    warm:'#d64',face:'#fff',accent:'#36c',s2:'#2a8'});
module.exports = {DRAW};`;
  const tmp = path.join(require('os').tmpdir(), `_plat_kit_${process.pid}.js`);
  fs.writeFileSync(tmp, js);
  try { return require(tmp).DRAW; } finally { fs.unlinkSync(tmp); }
}

const calls = [];
const stubCanvas = new Proxy({}, {
  get: (_t, k) => {
    if (k === 'canvas') return {width: 320, height: 160};
    if (['fillStyle', 'strokeStyle', 'lineWidth', 'globalAlpha', 'textAlign',
         'font', 'lineJoin'].includes(k)) return '';
    return (...a) => {
      calls.push(k);
      return k === 'measureText' ? {width: 10 * String(a[0] || '').length} : undefined;
    };
  },
  set: () => true,
});

const BASE = {node: 0, threshold: 98, level: 1};

const cases = [];
for (let node = 0; node <= 2; node++) cases.push([`node=${node}`, {...BASE, node}]);
// Every half-step of the slider, which is the whole point: a threshold that
// leaves too few exceedances must produce a readable refusal rather than a
// fit, and the only way to know is to try all of them.
for (let th = 90; th <= 99.5; th += 0.5) cases.push([`threshold=${th}`, {...BASE, threshold: th}]);
for (const level of [0, 1]) cases.push([`level=${level}`, {...BASE, level}]);
for (let node = 0; node <= 2; node++) {
  cases.push([`corner: node=${node} at 99.5`, {...BASE, node, threshold: 99.5}]);
  cases.push([`corner: node=${node} at 90`, {...BASE, node, threshold: 90}]);
}

const DRAW = loadDraw();
let ran = 0, drew = 0;
const problems = [];

for (const [label, params] of cases) {
  let out;
  try {
    out = compute(ctx, params);
  } catch (err) {
    problems.push(`${label}: compute threw - ${err.message}`);
    continue;
  }
  if (!out || !out.summary || !out.report || !out.report.length) {
    problems.push(`${label}: empty result`);
    continue;
  }
  // A threshold leaving too few exceedances returns one explanatory section
  // and no figures. That is the designed behavior, not a failure.
  const refused = out.report.length === 1 && /not enough/.test(out.report[0].title);
  ran++;

  const printed = [
    ...out.summary.map(([k, v]) => [`summary ${k}`, v]),
    ...out.report.flatMap((s) => s.rows.map((r) => [`${s.title}: ${r[0]}`, r[1]])),
  ];
  for (const [where, value] of printed) {
    if (/NaN|Infinity|undefined|null/.test(String(value))) {
      problems.push(`${label}: ${where} = ${value}`);
    }
  }

  for (const section of out.report) {
    for (const row of section.rows) {
      const spec = row[2];
      if (!spec || !spec.fig) continue;
      const fn = DRAW[spec.fig];
      if (!fn) { problems.push(`${label}: no DRAW.${spec.fig}`); continue; }
      calls.length = 0;
      try {
        fn(stubCanvas, 320, spec.height || 150, {spec});
      } catch (err) {
        problems.push(`${label}: DRAW.${spec.fig} (${spec.title}) threw - ${err.message}`);
        continue;
      }
      if (!calls.length) {
        problems.push(`${label}: DRAW.${spec.fig} (${spec.title}) drew nothing`);
        continue;
      }
      drew++;
    }
  }
}

for (const p of problems) console.log(`  ${p}`);
console.log(`\n${ran}/${cases.length} parameter sets computed, ${drew} figures drew, `
  + `${problems.length} problems`);
process.exit(problems.length ? 1 : 0);
