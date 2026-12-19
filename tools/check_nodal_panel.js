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

const engine = fs.readFileSync(path.join(HERE, 'nodal_eval_model.js'), 'utf8');
const panel = fs.readFileSync(path.join(HERE, 'nodal_eval_panel.js'), 'utf8');
const data = JSON.parse(fs.readFileSync(path.join(SITE, 'assets', 'caiso-year.json'), 'utf8'));

const ctx = {data: {
  nodes: Object.fromEntries(
    Object.entries(data.nodes).map(([k, v]) => [k, {node: v.node, values: v.values}])),
  order: Object.keys(data.nodes),
  models: ['naive', 'profile', 'jump', 'jump_raw', 'leak'],
  startHour: Math.round(Date.parse(data.start) / 3600000),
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

const BASE = {node: 0, model: 2, horizon: 24, train: 90, step: 168, embargo: 0,
              scenarios: 60, threshold: 3, refresh: 24, seed: 3};

// Weekly folds here rather than the page's daily default: this is checking
// that every branch runs, not what it reports, and 92 folds exercises the
// same code as 641 in a seventh of the time.
const cases = [];
for (let node = 0; node <= 2; node++) cases.push([`node=${node}`, {...BASE, node}]);
for (let model = 0; model <= 4; model++) cases.push([`model=${model}`, {...BASE, model}]);
for (const horizon of [1, 6, 48]) cases.push([`horizon=${horizon}`, {...BASE, horizon}]);
for (const train of [14, 365]) cases.push([`train=${train}`, {...BASE, train}]);
for (const embargo of [6, 48]) cases.push([`embargo=${embargo}`, {...BASE, embargo}]);
for (const scenarios of [20, 400]) cases.push([`scenarios=${scenarios}`, {...BASE, scenarios}]);
for (const threshold of [2, 6]) cases.push([`threshold=${threshold}`, {...BASE, threshold}]);
for (const refresh of [1, 6]) cases.push([`leak refresh=${refresh}`, {...BASE, model: 4, refresh}]);
// Corners: the shortest training window against the longest horizon, and a
// single-member view of a stochastic model.
cases.push(['corner: 14 d train, 48 h horizon', {...BASE, train: 14, horizon: 48}]);
cases.push(['corner: 365 d train, 1 h horizon', {...BASE, train: 365, horizon: 1}]);
cases.push(['corner: 20 scenarios, leaking', {...BASE, model: 4, scenarios: 20, refresh: 1}]);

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
