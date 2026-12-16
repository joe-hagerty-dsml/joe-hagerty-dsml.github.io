// The risk chain, running in the reader's browser on the page's own data.
//
// This is rsk's pipeline order - fragility, frequency, severity, capital,
// Euler allocation - reimplemented in the one place where a reader can
// turn the knobs and watch the answer move. It is not a second model:
// the parameter defaults, the curve, and the allocation identity are the
// ones the Python pipelines use, and the write-up quotes both.
//
// What it does NOT reproduce is the 20,000-year Monte Carlo of the
// offline run; a browser gets a smaller sample and says so, which is why
// the simulated-years control is on the panel rather than hidden.

function erf(x) {
  // Abramowitz & Stegun 7.1.26. Enough for a fragility curve, where the
  // input is an index with two significant figures at best.
  const s = x < 0 ? -1 : 1;
  x = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * x);
  const y = 1 - ((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t
    - 0.284496736) * t * t * Math.exp(-x * x) - 0.254829592 * t * Math.exp(-x * x);
  return s * y;
}
const normCdf = z => 0.5 * (1 + erf(z / Math.SQRT2));

// Mulberry32: the result has to be the same on every machine, or two
// readers comparing screenshots are comparing seeds.
function rng(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function poisson(lam, rand) {
  if (lam <= 0) return 0;
  if (lam > 30) {
    // Normal approximation; a Poisson with a mean this high is already
    // symmetric and the exact draw is not worth the loop.
    const g = Math.sqrt(-2 * Math.log(rand() || 1e-12)) * Math.cos(2 * Math.PI * rand());
    return Math.max(0, Math.round(lam + Math.sqrt(lam) * g));
  }
  const L = Math.exp(-lam);
  let k = 0, p = 1;
  do { k++; p *= rand(); } while (p > L);
  return k - 1;
}

let LAST = null;

function platCompute(ctx, params) {
  const MODELS = ctx.riskModels || window.RISK_MODELS;
  const net = ctx.network;
  if (!net) throw new Error('this page has no network to put a model on');

  const nSeg = net.nSegments;
  const T = ctx.times.length;
  const beta = params.beta;
  const km = window.SECTION_KM, kv = window.SECTION_KV, circuits = window.SECTION_CIRCUITS;
  const totalKm = km.reduce((a, b) => a + b, 0);
  const targetFaults = params.fault_rate * totalKm / 100;

  // --- the hazard panel: one array per model, days x sections
  const panels = MODELS.map(i => {
    const arr = ctx.codesFor(i, 'sp');
    const dom = ctx.domainOf(i);
    const out = new Float32Array(T * nSeg);
    for (let k = 0; k < T * nSeg; k++) {
      const c = arr[k];
      out[k] = c === 0 ? 0 : (dom[0] + (c - 1) / (ctx.QUANT - 2) * (dom[1] - dom[0]));
    }
    return out;
  });

  // --- calibrate one median against the union rate, by bisection
  const unionRate = (median) => {
    let total = 0;
    for (let a = 0; a < nSeg; a++) {
      let acc = 0;
      for (let t = 0; t < T; t++) {
        let survive = 1;
        for (const p of panels) {
          const x = p[t * nSeg + a];
          if (x > 0) survive *= (1 - normCdf(Math.log(x / median) / beta));
        }
        acc += 1 - survive;
      }
      total += (acc / T) * 365;
    }
    return total;
  };
  let lo = 1e-3, hi = 1e3;
  for (let i = 0; i < 60; i++) {
    const mid = Math.sqrt(lo * hi);
    if (unionRate(mid) > targetFaults) lo = mid; else hi = mid;
  }
  const median = Math.sqrt(lo * hi);

  // --- frequency and expected severity per section
  const lam = new Float64Array(nSeg);
  for (let a = 0; a < nSeg; a++) {
    let acc = 0;
    for (let t = 0; t < T; t++) {
      let survive = 1;
      for (const p of panels) {
        const x = p[t * nSeg + a];
        if (x > 0) survive *= (1 - normCdf(Math.log(x / median) / beta));
      }
      acc += 1 - survive;
    }
    lam[a] = Math.min((acc / T) * 365, 52);
  }
  const mw = new Float64Array(nSeg);
  for (let a = 0; a < nSeg; a++) {
    const rating = kv[a] >= 300 ? 1700 : 550;
    mw[a] = rating * Math.min(Math.max(circuits[a] || 1, 1), 4) * 0.9;
  }
  // Lognormal duration: mean = median * exp(beta^2/2).
  const durBeta = 0.6;
  const meanHours = params.restore_h * Math.exp(durBeta * durBeta / 2);
  const sevMean = new Float64Array(nSeg);
  for (let a = 0; a < nSeg; a++) {
    sevMean[a] = mw[a] * meanHours * params.price + 5000;
  }

  // --- compound-Poisson years
  const nSims = Math.round(params.sims);
  const rand = rng(11);
  const assetLoss = new Float64Array(nSeg);
  const port = new Float64Array(nSims);
  const perSim = new Float64Array(nSims * 0); // not stored; Euler needs a pass
  const simAsset = [];
  for (let s = 0; s < nSims; s++) {
    let tot = 0;
    const row = new Float64Array(nSeg);
    for (let a = 0; a < nSeg; a++) {
      const n = poisson(lam[a], rand);
      if (!n) continue;
      let loss = 0;
      for (let e = 0; e < n; e++) {
        // Lognormal duration and a gamma-ish severity multiplier, drawn
        // the cheap way: the shape matters, the exact variate does not.
        const g = Math.sqrt(-2 * Math.log(rand() || 1e-12)) * Math.cos(2 * Math.PI * rand());
        const hours = Math.min(params.restore_h * Math.exp(durBeta * g), 720);
        const mult = Math.max(0.05, 1 + 0.7 * (rand() + rand() + rand() - 1.5) * 1.1);
        loss += (mw[a] * hours * params.price + 5000) * mult;
      }
      row[a] = loss;
      tot += loss;
      assetLoss[a] += loss;
    }
    port[s] = tot;
    simAsset.push(row);
  }
  const aal = port.reduce((x, y) => x + y, 0) / nSims;
  const sorted = Array.from(port).sort((a, b) => a - b);
  const q = p => sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))];

  // --- Euler/TVaR allocation: each asset's mean loss over the worst years
  const alpha = params.alpha;
  const cut = q(alpha);
  const tailIdx = [];
  for (let s = 0; s < nSims; s++) if (port[s] >= cut) tailIdx.push(s);
  const capital = new Float64Array(nSeg);
  for (const s of tailIdx) {
    const row = simAsset[s];
    for (let a = 0; a < nSeg; a++) capital[a] += row[a];
  }
  const nTail = Math.max(tailIdx.length, 1);
  let capTotal = 0;
  for (let a = 0; a < nSeg; a++) { capital[a] /= nTail; capTotal += capital[a]; }

  // --- the corridors: the cells a flagged section actually runs through,
  // banded by capital. Not the cell containing its midpoint: a 25 km
  // section crosses eight or nine cells at this resolution, and reducing
  // it to one turns a corridor into a blob sitting next to the line.
  const bands = [];
  let flagged = [];
  if (window.h3 && net.segments) {
    const res = h3.getResolution(ctx.cells[0]);
    const cellsOf = (a) => {
      const route = net.segments[a] || [];
      const out = [];
      for (let i = 0; i < route.length; i++) {
        const [lon, lat] = route[i];
        out.push(h3.latLngToCell(lat, lon, res));
        // Walk between consecutive structures too, so a long span does
        // not leave a hole in the middle of its own corridor.
        if (i + 1 < route.length) {
          const [lon2, lat2] = route[i + 1];
          try {
            const path = h3.gridPathCells(
              h3.latLngToCell(lat, lon, res), h3.latLngToCell(lat2, lon2, res));
            for (const c of path) out.push(c);
          } catch (e) { /* non-adjacent cells across a pentagon: endpoints do */ }
        }
      }
      return out;
    };
    const order = Array.from(capital.keys()).sort((a, b) => capital[b] - capital[a]);
    const cum = [];
    let run = 0;
    for (const a of order) { run += capital[a]; cum.push(run / (capTotal || 1)); }
    const SHARES = [
      [params.band1 / 100, 'corridor carrying ' + params.band1 + '% of capital',
       [214, 69, 38], [214, 69, 38, 46]],
      [0.90, 'corridor carrying 90% of capital', [42, 120, 214], [42, 120, 214, 26]],
    ];
    for (const [share, label, line, fill] of SHARES) {
      let k = 0;
      while (k < cum.length && cum[k] < share) k++;
      const take = order.slice(0, Math.max(k + 1, 1));
      if (share === SHARES[0][0]) flagged = take.slice();
      const cellSet = new Set();
      for (const a of take) {
        for (const c of cellsOf(a)) {
          // One ring of padding, so a corridor is a band with width
          // rather than a single-cell thread.
          for (const n of h3.gridDisk(c, 1)) cellSet.add(n);
        }
      }
      bands.push({label, cells: [...cellSet], line, fill, count: take.length,
                  sections: take.slice()});
    }
    // Widest band first, so the tightest corridor draws on top of it.
    bands.reverse();
  }

  // Kept so a click on a corridor can be answered without re-running
  // anything: the selection asks about the model that is on screen, and
  // re-deriving it would risk answering about a different one.
  LAST = {panels, lam, capital, mw, km, kv, median, beta, nSeg, T,
          price: params.price, bands};

  const money = x => '$' + (x >= 1e9 ? (x / 1e9).toFixed(2) + 'bn'
    : (x / 1e6).toFixed(1) + 'M');
  return {
    bands,
    assets: {segments: flagged},
    summary: [
      ['calibrated median', median.toFixed(2)],
      ['implied faults / yr', targetFaults.toFixed(0)],
      ['average annual loss', money(aal)],
      ['1-in-100 year', money(q(0.99))],
      ['1-in-250 year', money(q(1 - 1 / 250))],
      ['allocated capital', money(capTotal)],
      ['sections in tight corridor', String(bands.length ? flagged.length : 0)],
    ],
  };
}


// ---------------------------------------------------------------------
// Selecting a corridor
// ---------------------------------------------------------------------
// A corridor is a set of sections, so the question "what is the risk of
// this polygon" has an exact answer rather than an interpolated one: add
// up the assets inside it.
//
// Per hazard the summary differs by what the hazard does. One that only
// accumulates - ice building on a conductor - is described by where it
// ended up, and its worst *day* is just its last day. One that resets is
// described by its worst day and by what it was doing at the step on the
// clock. Reporting a window total for the second kind is still useful but
// it is a dose rather than a load, and it is labelled as one.
function platComputeSelect(bandIndex, ctx) {
  if (!LAST) return null;
  const band = LAST.bands[bandIndex];
  if (!band) return null;
  const secs = band.sections || [];
  if (!secs.length) return null;

  const MODELS = window.RISK_MODELS;
  const CUM = window.MODEL_CUMULATIVE || {};
  const T = LAST.T, nSeg = LAST.nSeg, t = Math.min(ctx.t, T - 1);
  const money = x => '$' + (x >= 1e9 ? (x / 1e9).toFixed(2) + 'bn'
    : x >= 1e6 ? (x / 1e6).toFixed(1) + 'M' : (x / 1e3).toFixed(0) + 'k');

  let km = 0, mw = 0, cap = 0, lam = 0;
  for (const a of secs) {
    km += LAST.km[a]; mw += LAST.mw[a];
    cap += LAST.capital[a]; lam += LAST.lam[a];
  }
  let capAll = 0;
  for (let a = 0; a < nSeg; a++) capAll += LAST.capital[a];

  const groups = [{
    title: 'what is inside it',
    rows: [
      ['line sections', secs.length.toLocaleString()],
      ['circuit length', km.toFixed(0) + ' km'],
      ['capacity at risk', mw.toLocaleString(undefined, {maximumFractionDigits: 0}) + ' MW'],
    ],
  }, {
    title: 'aggregate risk',
    rows: [
      ['expected faults / yr', lam.toFixed(2)],
      ['allocated capital', money(cap)],
      ['share of network capital', (100 * cap / (capAll || 1)).toFixed(1) + '%'],
      ['capital per km', money(cap / Math.max(km, 1e-9))],
    ],
  }];

  // --- per hazard, on the sections in this corridor
  const rows = [];
  let marginalTotal = 0;
  const marg = [];
  for (let h = 0; h < LAST.panels.length; h++) {
    const p = LAST.panels[h];
    let acc = 0;
    for (const a of secs) {
      let s = 0;
      for (let d = 0; d < T; d++) {
        const x = p[d * nSeg + a];
        if (x > 0) s += normCdf(Math.log(x / LAST.median) / LAST.beta);
      }
      acc += (s / T) * 365;
    }
    marg.push(acc);
    marginalTotal += acc;
  }

  for (let h = 0; h < LAST.panels.length; h++) {
    const p = LAST.panels[h];
    const mi = MODELS[h];
    const name = ctx.models[mi];
    const isCum = !!CUM[mi];
    let spotMax = 0, spotSum = 0, peak = 0, endMax = 0, dose = 0;
    for (const a of secs) {
      const now = p[t * nSeg + a];
      spotMax = Math.max(spotMax, now);
      spotSum += now;
      endMax = Math.max(endMax, p[(T - 1) * nSeg + a]);
      for (let d = 0; d < T; d++) {
        const x = p[d * nSeg + a];
        peak = Math.max(peak, x);
        dose += x;
      }
    }
    const spotMean = spotSum / secs.length;
    rows.push({
      name, isCum, mi,
      spotMax, spotMean, peak, endMax,
      dose: dose / secs.length,
      marginal: marg[h],
      share: 100 * marg[h] / (marginalTotal || 1),
    });
  }
  rows.sort((a, b) => b.marginal - a.marginal);

  for (const r of rows) {
    const g = {title: r.name, rows: []};
    if (r.isCum) {
      g.rows.push(['accumulated to ' + ctx.times[T - 1], r.endMax.toFixed(3)]);
      g.rows.push(['on ' + ctx.times[t], r.spotMean.toFixed(3),
        'An accumulator, so this is the level reached by that day, not that '
        + 'day\'s increment.']);
    } else {
      g.rows.push(['worst day in the window', r.peak.toFixed(3)]);
      g.rows.push(['on ' + ctx.times[t] + ', mean / worst',
        r.spotMean.toFixed(3) + ' / ' + r.spotMax.toFixed(3)]);
      g.rows.push(['window dose, summed over ' + T + ' days', r.dose.toFixed(2),
        'Resets each day, so the sum is exposure over the window rather '
        + 'than a load standing on the conductor.']);
    }
    g.rows.push(['faults / yr from this hazard alone', r.marginal.toFixed(2)]);
    g.rows.push(['share of the corridor\'s hazard', r.share.toFixed(0) + '%']);
    groups.push(g);
  }

  groups.push({
    title: 'reading these together',
    rows: [['marginals sum to', marginalTotal.toFixed(2) + ' vs ' + lam.toFixed(2)
      + ' combined', 'More than the combined rate, because a day that brings '
      + 'one of these often brings another and the section only fails once.']],
  });

  return {
    title: band.label.replace(/^corridor/, 'Corridor'),
    sub: secs.length + ' sections · ' + km.toFixed(0) + ' km · '
      + 'hazard shown for the step on the clock and for the whole window',
    groups,
  };
}
