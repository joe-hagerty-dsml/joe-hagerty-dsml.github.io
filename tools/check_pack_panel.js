// Exercise the evaluation panel the way a browser would, outside one.
//
//     node tools/check_pack_panel.js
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

const engine = fs.readFileSync(path.join(HERE, 'pack_detect_model.js'), 'utf8');
const panel = fs.readFileSync(path.join(HERE, 'pack_detect_panel.js'), 'utf8');
const data = JSON.parse(fs.readFileSync(path.join(SITE, 'assets', 'pack-explorer.json'), 'utf8'));

const ctx = {data: data};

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

const BASE = {kind: 0, severity: 0, threshold: 20, drift: 2};

const cases = [];
// The severity control runs to the longest kind's list, so most kinds are
// asked for an index they do not have. Clamping is the designed behavior and
// every (kind, severity) pair has to survive it - a stuck sensor has one
// severity and the slider has seven positions.
for (let kind = 0; kind < data.order.length; kind++) {
  for (let severity = 0; severity <= 6; severity++) {
    cases.push([`kind=${data.order[kind]} severity=${severity}`,
                {...BASE, kind, severity}]);
  }
}
// Every step of the trip level, because the interesting behavior is at both
// ends: nothing detected at the top, every channel tripping at the bottom,
// and the section titles differ between them.
for (let th = 4; th <= 120; th += 1) cases.push([`threshold=${th}`, {...BASE, threshold: th}]);
for (let dr = 0.5; dr <= 6; dr += 0.25) cases.push([`drift=${dr}`, {...BASE, drift: dr}]);
// Corners: the loosest tuning is where a trip precedes the onset, which must
// report as an early trip rather than as a negative latency.
for (let kind = 0; kind < data.order.length; kind++) {
  cases.push([`corner: ${data.order[kind]} loosest`,
              {kind, severity: 6, threshold: 4, drift: 0.5}]);
  cases.push([`corner: ${data.order[kind]} strictest`,
              {kind, severity: 0, threshold: 120, drift: 6}]);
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
  ran++;

  const printed = [
    ...out.summary.map(([k, v]) => [`summary ${k}`, v]),
    ...out.report.flatMap((s) => s.rows.map((r) => [`${s.title}: ${r[0]}`, r[1]])),
  ];
  for (const [where, value] of printed) {
    if (/NaN|Infinity|undefined|null/.test(String(value))) {
      problems.push(`${label}: ${where} = ${value}`);
    }
    // The bug this panel was built after: a trip before the onset reported as
    // a catch, with a latency of minus eight hours.
    if (/^-[\d.]+ h$/.test(String(value))) {
      problems.push(`${label}: ${where} = ${value} (negative latency)`);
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
