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
  const spotPanels = MODELS.map(i => {
    const arr = ctx.codesFor(i, 'sp');
    const dom = ctx.domainOf(i);
    const out = new Float32Array(T * nSeg);
    for (let k = 0; k < T * nSeg; k++) {
      const c = arr[k];
      out[k] = c === 0 ? 0 : (dom[0] + (c - 1) / (ctx.QUANT - 2) * (dom[1] - dom[0]));
    }
    return out;
  });

  // --- the two composites.
  //
  // Every hazard has both forms. Its *spot* form is what the conductor is
  // carrying today - the field as shipped. Its *cumulative* form is what
  // the window has put on it by today, which for an accumulator like ice
  // load is the shipped field itself, and for everything else is the
  // running integral of the daily values.
  //
  // Integrating an accumulator again would be double counting, which is
  // why the monotone flag is measured at build time rather than assumed.
  const CUM = window.MODEL_CUMULATIVE || {};
  const cumPanels = MODELS.map((mi, h) => {
    const src = spotPanels[h];
    if (CUM[mi]) return src;
    const out = new Float32Array(src.length);
    let peak = 1e-9;
    for (let a = 0; a < nSeg; a++) {
      let run = 0;
      for (let t = 0; t < T; t++) {
        run += src[t * nSeg + a];
        out[t * nSeg + a] = run;
        if (run > peak) peak = run;
      }
    }
    // Rescaled onto the same 0-to-1 range the spot fields use, so one
    // fragility curve can be asked about either and the two answers are
    // on the same footing.
    for (let k = 0; k < out.length; k++) out[k] /= peak;
    return out;
  });

  // 0 spot, 1 cumulative, 2 both.
  const DRIVER = Math.round(params.driver);
  const families = DRIVER === 0 ? [['spot', spotPanels]]
    : DRIVER === 1 ? [['cumulative', cumPanels]]
    : [['spot', spotPanels], ['cumulative', cumPanels]];

  // Capacity, from voltage class and circuit count. The thing that turns
  // an outage into money, and the one input here that is a nameplate
  // assumption rather than a measurement.
  const mw = new Float64Array(nSeg);
  for (let a = 0; a < nSeg; a++) {
    const rating = kv[a] >= 300 ? 1700 : 550;
    mw[a] = rating * Math.min(Math.max(circuits[a] || 1, 1), 4) * 0.9;
  }
  const durBeta = 0.6;

  // --- one family: calibrate, simulate, allocate, draw a corridor
  const FAMILY_STYLE = {
    spot: {line: [214, 69, 38], fill: [214, 69, 38, 46],
           wide: [214, 69, 38, 20]},
    cumulative: {line: [42, 120, 214], fill: [42, 120, 214, 46],
                 wide: [42, 120, 214, 20]},
  };

  function runFamily(tag, panels) {
    // Calibrated per family, against the same observed fault rate, so the
    // two are answering the same question from different evidence rather
    // than being two different-sized answers.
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

    const nSims = Math.round(params.sims);
    const rand = rng(11);
    const port = new Float64Array(nSims);
    const simAsset = [];
    for (let sI = 0; sI < nSims; sI++) {
      let tot = 0;
      const row = new Float64Array(nSeg);
      for (let a = 0; a < nSeg; a++) {
        const n = poisson(lam[a], rand);
        if (!n) continue;
        let loss = 0;
        for (let e = 0; e < n; e++) {
          const g = Math.sqrt(-2 * Math.log(rand() || 1e-12)) * Math.cos(2 * Math.PI * rand());
          const hours = Math.min(params.restore_h * Math.exp(durBeta * g), 720);
          const mult = Math.max(0.05, 1 + 0.7 * (rand() + rand() + rand() - 1.5) * 1.1);
          loss += (mw[a] * hours * params.price + 5000) * mult;
        }
        row[a] = loss;
        tot += loss;
      }
      port[sI] = tot;
      simAsset.push(row);
    }
    const aal = port.reduce((x, y) => x + y, 0) / nSims;
    const sorted = Array.from(port).sort((a, b) => a - b);
    const q = pr => sorted[Math.min(sorted.length - 1, Math.floor(pr * sorted.length))];

    const cut = q(params.alpha);
    const tail = [];
    for (let sI = 0; sI < nSims; sI++) if (port[sI] >= cut) tail.push(sI);
    const capital = new Float64Array(nSeg);
    for (const sI of tail) {
      const row = simAsset[sI];
      for (let a = 0; a < nSeg; a++) capital[a] += row[a];
    }
    const nTail = Math.max(tail.length, 1);
    let capTotal = 0;
    for (let a = 0; a < nSeg; a++) { capital[a] /= nTail; capTotal += capital[a]; }

    // --- corridors, from the cells each flagged section runs through
    const style = FAMILY_STYLE[tag];
    const out = {tag, median, lam, capital, capTotal, aal, q, panels, bands: []};
    if (!window.h3 || !net.segments) return out;
    const res = h3.getResolution(ctx.cells[0]);
    const cellsOf = (a) => {
      const route = net.segments[a] || [];
      const cells = [];
      for (let i = 0; i < route.length; i++) {
        const [lon, lat] = route[i];
        cells.push(h3.latLngToCell(lat, lon, res));
        if (i + 1 < route.length) {
          const [lon2, lat2] = route[i + 1];
          try {
            for (const c of h3.gridPathCells(h3.latLngToCell(lat, lon, res),
                                             h3.latLngToCell(lat2, lon2, res))) cells.push(c);
          } catch (e) { /* across a pentagon the endpoints still land */ }
        }
      }
      return cells;
    };
    const order = Array.from(capital.keys()).sort((a, b) => capital[b] - capital[a]);
    const cum = [];
    let run = 0;
    for (const a of order) { run += capital[a]; cum.push(run / (capTotal || 1)); }
    const SHARES = [
      [params.band1 / 100, `${tag} · ${params.band1}% of capital`, style.line, style.fill],
      [0.90, `${tag} · 90% of capital`, style.line, style.wide],
    ];
    for (const [share, label, line, fill] of SHARES) {
      let k = 0;
      while (k < cum.length && cum[k] < share) k++;
      const take = order.slice(0, Math.max(k + 1, 1));
      const cellSet = new Set();
      for (const a of take) {
        for (const c of cellsOf(a)) for (const n of h3.gridDisk(c, 1)) cellSet.add(n);
      }
      out.bands.push({label, cells: [...cellSet], line, fill, count: take.length,
                      sections: take.slice(), family: tag});
    }
    out.bands.reverse();  // widest first, tightest on top
    return out;
  }

  const results = families.map(([tag, panels]) => runFamily(tag, panels));
  const bands = [];
  for (const r of results) bands.push(...r.bands);

  LAST = {results, nSeg, T, mw, km, kv, beta, price: params.price, bands,
          byBand: bands.map(b => results.find(r => r.tag === b.family))};

  const money = x => '$' + (x >= 1e9 ? (x / 1e9).toFixed(2) + 'bn'
    : (x / 1e6).toFixed(1) + 'M');
  const summary = [['implied faults / yr', targetFaults.toFixed(0)]];
  for (const r of results) {
    summary.push([`${r.tag} · calibrated median`, r.median.toFixed(2)]);
    summary.push([`${r.tag} · average annual loss`, money(r.aal)]);
    summary.push([`${r.tag} · 1-in-250 year`, money(r.q(1 - 1 / 250))]);
    summary.push([`${r.tag} · allocated capital`, money(r.capTotal)]);
  }
  if (results.length === 2) {
    // The comparison is the reason both are on screen.
    const a = new Set(results[0].bands[results[0].bands.length - 1].sections);
    const b = results[1].bands[results[1].bands.length - 1].sections;
    const shared = b.filter(x => a.has(x)).length;
    summary.push(['tight corridors agree on',
      `${shared} of ${Math.max(a.size, b.length)} sections`]);
  }

  return {
    bands,
    assets: {segments: results[0].bands[results[0].bands.length - 1].sections},
    summary,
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
  const fam = LAST.byBand[bandIndex];
  if (!band || !fam) return null;
  const secs = band.sections || [];
  if (!secs.length) return null;

  const MODELS = window.RISK_MODELS;
  const CUM = window.MODEL_CUMULATIVE || {};
  const T = LAST.T, nSeg = LAST.nSeg, t = Math.min(ctx.t, T - 1);
  const isCumFamily = fam.tag === 'cumulative';
  const money = x => '$' + (x >= 1e9 ? (x / 1e9).toFixed(2) + 'bn'
    : x >= 1e6 ? (x / 1e6).toFixed(1) + 'M' : (x / 1e3).toFixed(0) + 'k');

  let km = 0, mw = 0, cap = 0, lam = 0;
  for (const a of secs) {
    km += LAST.km[a]; mw += LAST.mw[a];
    cap += fam.capital[a]; lam += fam.lam[a];
  }

  const groups = [{
    title: 'what is inside it',
    rows: [
      ['line sections', secs.length.toLocaleString()],
      ['circuit length', km.toFixed(0) + ' km'],
      ['capacity at risk', mw.toLocaleString(undefined, {maximumFractionDigits: 0}) + ' MW'],
    ],
  }, {
    title: 'aggregate risk, ' + fam.tag + ' driver',
    rows: [
      ['expected faults / yr', lam.toFixed(2)],
      ['allocated capital', money(cap)],
      ['share of network capital', (100 * cap / (fam.capTotal || 1)).toFixed(1) + '%'],
      ['capital per km', money(cap / Math.max(km, 1e-9))],
      ['calibrated fragility median', fam.median.toFixed(2),
        isCumFamily
          ? 'Calibrated against the same observed fault rate as the spot '
            + 'composite, so the two are comparable.'
          : ''],
    ],
  }];

  // --- per hazard, on the sections in this corridor
  const marg = [];
  let marginalTotal = 0;
  for (let h = 0; h < fam.panels.length; h++) {
    const p = fam.panels[h];
    let acc = 0;
    for (const a of secs) {
      let sAcc = 0;
      for (let d = 0; d < T; d++) {
        const x = p[d * nSeg + a];
        if (x > 0) sAcc += normCdf(Math.log(x / fam.median) / LAST.beta);
      }
      acc += (sAcc / T) * 365;
    }
    marg.push(acc);
    marginalTotal += acc;
  }

  const rows = [];
  for (let h = 0; h < fam.panels.length; h++) {
    const p = fam.panels[h];
    const spot = LAST.results[0].tag === 'spot' ? LAST.results[0].panels[h] : null;
    const mi = MODELS[h];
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
    rows.push({
      name: ctx.models[mi], mi,
      native: !!CUM[mi],
      spotMax, spotMean: spotSum / secs.length, peak, endMax,
      dose: dose / secs.length,
      marginal: marg[h], share: 100 * marg[h] / (marginalTotal || 1),
    });
  }
  rows.sort((a, b) => b.marginal - a.marginal);

  for (const r of rows) {
    const g = {title: r.name, rows: []};
    if (isCumFamily) {
      g.rows.push(['accumulated to ' + ctx.times[T - 1], r.endMax.toFixed(3)]);
      g.rows.push(['accumulated to ' + ctx.times[t], r.spotMean.toFixed(3),
        r.native
          ? 'The shipped field is already a running total, so it is used as it '
            + 'stands rather than integrated twice.'
          : 'The running integral of this model\'s daily values, rescaled onto '
            + 'the same 0-to-1 range.']);
    } else {
      g.rows.push(['worst day in the window', r.peak.toFixed(3)]);
      g.rows.push(['on ' + ctx.times[t] + ', mean / worst',
        r.spotMean.toFixed(3) + ' / ' + r.spotMax.toFixed(3)]);
      if (r.native) {
        g.rows.push(['note', 'accumulator',
          'This one only ever adds, so its "worst day" is its last day.']);
      } else {
        g.rows.push(['window dose, summed over ' + T + ' days', r.dose.toFixed(2),
          'Resets each day, so the sum is exposure over the window rather than '
          + 'a load standing on the conductor.']);
      }
    }
    g.rows.push(['faults / yr from this hazard alone', r.marginal.toFixed(2)]);
    g.rows.push(['share of the corridor\'s hazard', r.share.toFixed(0) + '%']);
    groups.push(g);
  }

  groups.push({
    title: 'reading these together',
    rows: [['marginals sum to', marginalTotal.toFixed(2) + ' vs ' + lam.toFixed(2)
      + ' combined', 'More than the combined rate, because a day that brings one '
      + 'of these often brings another and the section only fails once.']],
  });

  return {
    title: band.label.charAt(0).toUpperCase() + band.label.slice(1),
    sub: secs.length + ' sections · ' + km.toFixed(0) + ' km · driven by the '
      + fam.tag + (isCumFamily ? ' history of the window' : ' value on each day'),
    groups,
  };
}
