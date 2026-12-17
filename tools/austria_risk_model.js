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

// ---------------------------------------------------------------------
// Distributional statistics
// ---------------------------------------------------------------------
// An annual-loss distribution is compound Poisson: a random number of
// events, each of random size. It is skewed, it has an atom at zero, and
// its mean is not its typical year. Reporting a single expected value for
// it is the commonest way a risk number misleads, so everything that
// describes its shape is computed and shown.
function describe(samples) {
  const n = samples.length;
  const sorted = Float64Array.from(samples).sort();
  const q = p => sorted[Math.min(n - 1, Math.max(0, Math.floor(p * n)))];
  let mean = 0;
  for (let i = 0; i < n; i++) mean += samples[i];
  mean /= n;
  let m2 = 0, m3 = 0, zeros = 0;
  for (let i = 0; i < n; i++) {
    const d = samples[i] - mean;
    m2 += d * d; m3 += d * d * d;
    if (samples[i] <= 0) zeros++;
  }
  const varr = m2 / Math.max(n - 1, 1);
  const sd = Math.sqrt(varr);
  // Fisher-Pearson skewness. Positive and large is the signature of a
  // loss distribution whose mean is driven by its tail.
  const skew = n > 2 ? (m3 / n) / Math.pow(m2 / n, 1.5) : 0;
  // Tail value at risk: the mean of the losses beyond the quantile, not
  // the quantile itself. Coherent where VaR is not, which is what lets
  // the Euler allocation downstream sum exactly.
  const tvar = p => {
    const k = Math.min(n - 1, Math.floor(p * n));
    let s = 0, c = 0;
    for (let i = k; i < n; i++) { s += sorted[i]; c++; }
    return c ? s / c : sorted[n - 1];
  };
  return {
    n, mean, sd, cv: mean > 0 ? sd / mean : 0, skew,
    median: q(0.5), zeroShare: zeros / n,
    var90: q(0.90), var99: q(0.99), var995: q(0.995),
    tvar99: tvar(0.99),
    rp: {10: q(0.9), 50: q(0.98), 100: q(0.99), 250: q(1 - 1 / 250)},
    // The standard error of the mean is the easy one. The tail estimate
    // is the one worth quoting, because it is read off the handful of
    // simulated years that landed beyond the quantile.
    seMean: sd / Math.sqrt(n),
    nTail99: n - Math.floor(0.99 * n),
  };
}

// Bootstrap a confidence interval on any statistic of the sample. The
// simulation is an estimate, and an estimate without an interval invites
// a reader to believe its last two digits.
function bootstrapCI(samples, stat, draws, seed) {
  const n = samples.length;
  const rand = rng(seed);
  const out = new Float64Array(draws);
  const buf = new Float64Array(n);
  for (let d = 0; d < draws; d++) {
    for (let i = 0; i < n; i++) buf[i] = samples[(rand() * n) | 0];
    out[d] = stat(buf);
  }
  const sorted = Float64Array.from(out).sort();
  return [sorted[Math.floor(0.025 * draws)], sorted[Math.floor(0.975 * draws)]];
}

function capTotalOf(r) {
  let t = 0;
  for (let i = 0; i < r.capital.length; i++) t += r.capital[i];
  return t;
}

function platCompute(ctx, params) {
  const ALL = ctx.riskModels || window.RISK_MODELS;
  // The perils the reader has selected. A bitmask rather than a list,
  // because every other parameter is a number and the view hash is a row
  // of them.
  const mask = params.perils === undefined ? (1 << ALL.length) - 1
    : Math.round(params.perils);
  const PICK = ALL.map((mi, i) => [mi, i]).filter(([, i]) => mask >> i & 1);
  const MODELS = PICK.map(([mi]) => mi);
  if (!MODELS.length) throw new Error('select at least one peril');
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

  // --- a simulated year is a draw of weather, not a draw of noise
  //
  // The first version fixed every section's annual rate from the thirteen
  // observed days and then drew Poisson events against it, with a
  // separate random stream per peril. Year 7 for ice and year 7 for wind
  // therefore shared nothing but an index, and the copulas came out
  // uniform because the simulation had manufactured the independence it
  // was being asked to measure - the tail dependence measured 0.10,
  // which is exactly what independence gives at a decile.
  //
  // A year now draws its own weather, shared by every peril: blocks of
  // consecutive days resampled from the window. Blocks rather than
  // single days because storms last days, so the thirteen are not
  // thirteen independent draws. A day that is bad for wet snow and bad
  // for galloping now lands in the same years for both, which is where
  // dependence between perils actually comes from.
  // Two sources of year-to-year variation, because they answer
  // different questions and only one of them is measurable here.
  //
  // The day blocks say *which days co-occur*. That is read straight off
  // the window and it is what gives the dependence between perils its
  // signs - wind on 25 November competes for days with the wet spell on
  // 1 December. On its own it is almost no variation at all: 365 days
  // drawn from thirteen gives an annual rate with a cv of 0.048, because
  // the draw averages the fortnight's spread away. That is the sampling
  // error of one window, not inter-annual weather.
  //
  // The gamma factor supplies the magnitude. Some winters bring three
  // icing events and some bring none, and thirteen days cannot measure
  // that, so it is a parameter on the panel rather than a constant in
  // the code. Mean one, so it moves the spread and the dependence and
  // never the expected loss.
  const BLOCK = 3, DAYS = 365;
  const nSims = Math.round(params.sims);
  const wRand = rng(4242);
  const mixCv = params.mix_cv === undefined ? 0.45 : params.mix_cv;
  const shape = mixCv > 0 ? 1 / (mixCv * mixCv) : 0;
  const dayW = new Float32Array(nSims * T);
  for (let sI = 0; sI < nSims; sI++) {
    let placed = 0;
    while (placed < DAYS) {
      const start = Math.min(T - 1, (wRand() * T) | 0);
      for (let b = 0; b < BLOCK && placed < DAYS; b++, placed++) {
        dayW[sI * T + (start + b) % T] += 1;
      }
    }
    if (shape > 0) {
      // Gamma(k, 1/k) by the sum of k exponentials when k is an integer,
      // and by a Wilson-Hilferty normal otherwise. Close enough for a
      // mean-one mixer whose cv is itself a judgement.
      const z = Math.sqrt(-2 * Math.log(wRand() || 1e-12))
        * Math.cos(2 * Math.PI * wRand());
      const g = Math.max(0.02, Math.pow(1 + z / Math.sqrt(9 * shape)
        - 1 / (9 * shape), 3));
      for (let t = 0; t < T; t++) dayW[sI * T + t] *= g;
    }
  }

  // The daily probability that a section fails from any peril in the set.
  function dailyUnion(ps, median) {
    const pd = new Float32Array(T * nSeg);
    for (let t = 0; t < T; t++) {
      const off = t * nSeg;
      for (let a = 0; a < nSeg; a++) {
        let survive = 1;
        for (const p of ps) {
          const x = p[off + a];
          if (x > 0) survive *= (1 - normCdf(Math.log(x / median) / beta));
        }
        pd[off + a] = 1 - survive;
      }
    }
    return pd;
  }

  // Compound Poisson, conditional on the year's weather. The Poisson
  // noise stays independent across perils, which is right: given the
  // weather, whether a particular section happens to fail is its own
  // business. All the dependence enters through the shared rate.
  function simulateYears(pd, seed, keepRows) {
    const rand = rng(seed);
    const port = new Float64Array(nSims);
    const rows = keepRows ? [] : null;
    const lam = new Float64Array(nSeg);
    const lamMean = new Float64Array(nSeg);
    for (let t = 0; t < T; t++) {
      const off = t * nSeg;
      for (let a = 0; a < nSeg; a++) lamMean[a] += pd[off + a] * (DAYS / T);
    }
    for (let a = 0; a < nSeg; a++) lamMean[a] = Math.min(lamMean[a], 52);
    for (let sI = 0; sI < nSims; sI++) {
      lam.fill(0);
      for (let t = 0; t < T; t++) {
        const c = dayW[sI * T + t];
        if (!c) continue;
        const off = t * nSeg;
        for (let a = 0; a < nSeg; a++) lam[a] += c * pd[off + a];
      }
      let tot = 0;
      const row = keepRows ? new Float64Array(nSeg) : null;
      for (let a = 0; a < nSeg; a++) {
        const k = poisson(Math.min(lam[a], 52), rand);
        if (!k) continue;
        let loss = 0;
        for (let e = 0; e < k; e++) {
          const g = Math.sqrt(-2 * Math.log(rand() || 1e-12))
            * Math.cos(2 * Math.PI * rand());
          const hours = Math.min(params.restore_h * Math.exp(durBeta * g), 720);
          const mult = Math.max(0.05, 1 + 0.7 * (rand() + rand() + rand() - 1.5) * 1.1);
          loss += (mw[a] * hours * params.price + 5000) * mult;
        }
        if (row) row[a] = loss;
        tot += loss;
      }
      port[sI] = tot;
      if (rows) rows.push(row);
    }
    let lamTotal = 0;
    for (let a = 0; a < nSeg; a++) lamTotal += lamMean[a];
    return {port, lam: lamMean, lamTotal, rows};
  }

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

    const sim = simulateYears(dailyUnion(panels, median), 11, true);
    const lam = sim.lam;
    const port = sim.port;
    const simAsset = sim.rows;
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
    const out = {tag, median, lam, capital, capTotal, aal, q, panels, port,
                 bands: []};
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

  // --- the per-model regime
  //
  // The composite answers "what is the risk". It cannot answer "from
  // what", because a union probability has no additive decomposition.
  // So each hazard is also run through the whole chain on its own, at
  // the composite's calibration, and the four single-peril distributions
  // are reported beside it. They do not sum to the composite - a day
  // that brings two perils only breaks the section once - and that gap
  // is itself reported rather than hidden.
  function simulateOne(panels, median, seed) {
    return simulateYears(dailyUnion(panels, median), seed, false);
  }

  const LASTKM = km;
  const results = families.map(([tag, panels]) => runFamily(tag, panels));
  const bands = [];
  for (const r of results) bands.push(...r.bands);

  LAST = {results, nSeg, T, mw, km, kv, beta, price: params.price, bands,
          byBand: bands.map(b => results.find(r => r.tag === b.family))};

  // Per-peril runs, at the first family's calibration so the four are
  // on one footing and comparable with the composite above them.
  const base = results[0];
  const perModel = MODELS.map((mi, h) => {
    const one = simulateOne([base.panels[h]], base.median, 101 + h);
    const st = describe(one.port);
    st.lamTotal = one.lamTotal;
    return {name: ctx.models[mi], mi, stats: st, port: one.port};
  });
  const compositeStats = describe(base.port);
  compositeStats.lamTotal = base.lam.reduce((a, b) => a + b, 0);
  const tvarCI = bootstrapCI(base.port,
    sm => { const s2 = Float64Array.from(sm).sort(); let a = 0, c = 0;
            for (let i = Math.floor(0.99 * s2.length); i < s2.length; i++) { a += s2[i]; c++; }
            return c ? a / c : 0; }, 160, 7);

  const money = x => '$' + (x >= 1e9 ? (x / 1e9).toFixed(2) + 'bn'
    : x >= 1e6 ? (x / 1e6).toFixed(1) + 'M' : (x / 1e3).toFixed(0) + 'k');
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

  // --- dependence between the perils
  //
  // The composite is not the sum of its perils, and the reason is that
  // their losses are dependent: the same mild wet spell drives wet snow
  // and galloping together. Ranking each peril's simulated annual losses
  // and plotting one rank against the other is the empirical copula -
  // the joint distribution with the marginals divided out, so what is
  // left is the dependence and nothing else.
  // Ranks, with ties broken at random rather than by array index. A
  // peril that leaves most years clean produces thousands of exactly-zero
  // losses, and ranking those in index order draws a hard diagonal
  // through the copula that looks like perfect dependence and is pure
  // artifact of the sort.
  function ranks(v, seed) {
    const jitter = rng(seed || 3);
    const key = Array.from(v, (x, i) => [x, jitter(), i]);
    key.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]));
    const r = new Float64Array(v.length);
    for (let i = 0; i < key.length; i++) r[key[i][2]] = (i + 0.5) / v.length;
    return r;
  }
  function dependence(a, b) {
    const n = a.length;
    const ra = ranks(a, 11), rb = ranks(b, 29);
    // Kendall's tau by the simple estimator on a capped subsample: the
    // exact pairwise count is quadratic and this runs in a browser.
    const m = Math.min(n, 600), step = Math.max(1, Math.floor(n / m));
    let conc = 0, disc = 0;
    for (let i = 0; i < n; i += step) {
      for (let j = i + step; j < n; j += step) {
        const s = Math.sign(a[i] - a[j]) * Math.sign(b[i] - b[j]);
        if (s > 0) conc++; else if (s < 0) disc++;
      }
    }
    const tau = (conc + disc) ? (conc - disc) / (conc + disc) : 0;
    // Upper tail dependence: P(both in their top q) / q. The quantity
    // that decides whether a bad year for one is a bad year for both,
    // and the one a correlation coefficient cannot see.
    const q = 0.10;
    let both = 0;
    for (let i = 0; i < n; i++) if (ra[i] > 1 - q && rb[i] > 1 - q) both++;
    const lambdaU = (both / n) / q;
    // Joint exceedance over the 90th percentile of each: the "area under
    // the overlaying surface" in the corner that costs money.
    let zz = 0;
    for (let i = 0; i < n; i++) if (a[i] <= 0 && b[i] <= 0) zz++;
    return {tau, lambdaU, jointExceed: both / n, bothClean: zz / n, ra, rb};
  }

  const pairs = [];
  const K = perModel.length;
  const tauM = Array.from({length: K}, () => new Float64Array(K));
  const lamM = Array.from({length: K}, () => new Float64Array(K));
  for (let i = 0; i < K; i++) {
    tauM[i][i] = 1; lamM[i][i] = 1;
    for (let j = i + 1; j < K; j++) {
      const d = dependence(perModel[i].port, perModel[j].port);
      tauM[i][j] = tauM[j][i] = d.tau;
      lamM[i][j] = lamM[j][i] = d.lambdaU;
      pairs.push({a: perModel[i].name, b: perModel[j].name, i, j,
                  tau: d.tau, lambdaU: d.lambdaU, joint: d.jointExceed,
                  bothClean: d.bothClean, ra: d.ra, rb: d.rb});
    }
  }
  pairs.sort((x, y) => Math.abs(y.tau) - Math.abs(x.tau));

  // --- sensitivity of the composite to its own parameters
  //
  // Central differences on the whole chain. An elasticity here answers
  // the only question a reader of a risk number really has: if I am
  // wrong about this input by ten per cent, how wrong is the answer?
  function meanLossAt(scale, which) {
    const scaled = base.panels.map((p, h) => {
      if (which !== undefined && h !== which) return p;
      const out = new Float32Array(p.length);
      for (let k = 0; k < p.length; k++) out[k] = p[k] * scale;
      return out;
    });
    const r = simulateOne(scaled, base.median, 777);
    let m = 0;
    for (let i = 0; i < r.port.length; i++) m += r.port[i];
    return m / r.port.length;
  }
  const eps = 0.05;
  const baseMean = compositeStats.mean;
  const drivers = MODELS.map((mi, h) => {
    const up = meanLossAt(1 + eps, h);
    const dn = meanLossAt(1 - eps, h);
    // Elasticity of the mean loss with respect to a uniform scaling of
    // that peril's hazard index.
    return {name: ctx.models[mi],
            elast: (up - dn) / (2 * eps) / Math.max(baseMean, 1e-9)};
  });
  drivers.sort((a, b) => b.elast - a.elast);

  // --- the report: the distribution behind the headline
  const pct = x => (100 * x).toFixed(1) + '%';
  const report = [{
    title: 'composite · ' + base.tag + ' driver',
    note: 'Compound Poisson: a random number of events a year, each of '
      + 'random size. Its mean is not its typical year, and these say by '
      + 'how much.',
    rows: [
      ['mean annual loss', money(compositeStats.mean),
       'The actuarial premium: what this network costs per year on average.'],
      ['median year', money(compositeStats.median),
       'Half of simulated years cost less than this. It sits below the mean '
       + 'because the distribution is right-skewed - most years are quiet and '
       + 'a few are not.'],
      ['years with no loss at all', pct(compositeStats.zeroShare),
       'The atom at zero. ' + (compositeStats.zeroShare > 0.2
         ? 'A clean year is a common outcome here, so a run of them says very '
           + 'little about whether the model is right.'
         : 'At this frequency a clean year is essentially impossible: the '
           + 'network is large enough that something fails somewhere every '
           + 'year, even though any individual section almost never does.')],
      ['coefficient of variation', compositeStats.cv.toFixed(2),
       'Standard deviation over mean. ' + (compositeStats.cv > 1
         ? 'Above 1: the spread exceeds the average, the signature of '
           + 'low-frequency high-severity risk where the mean year is not a '
           + 'typical year.'
         : 'Below 1, so the portfolio is in its diversified regime - enough '
           + 'independent sections that the total is stable even though each '
           + 'one is not. The single-peril figures below are where the '
           + 'volatile profiles show up.')],
      ['skewness', compositeStats.skew.toFixed(2),
       'Third standardized moment; a symmetric distribution scores zero. '
       + (compositeStats.skew > 2
         ? 'This large means the mean is carried by the tail rather than the '
           + 'body.'
         : 'Mildly right-skewed: pooling 574 sections has pulled the total '
           + 'most of the way back toward normal, which is the central limit '
           + 'theorem doing its work on the aggregate and not on the parts.')],
      ['VaR 99%', money(compositeStats.var99),
       'The loss exceeded in one year in a hundred. A quantile, and not '
       + 'coherent: splitting a portfolio can lower the sum of its VaRs.'],
      ['TVaR 99%', money(compositeStats.tvar99),
       'The mean of the losses beyond VaR 99 - "when it goes wrong, how '
       + 'wrong". Subadditive, which is what lets the Euler allocation sum '
       + 'exactly.'],
      ['TVaR 99% · 95% interval', money(tvarCI[0]) + ' – ' + money(tvarCI[1]),
       'Bootstrap over ' + compositeStats.n.toLocaleString() + ' simulated '
       + 'years. The width is the price of the sample size, not of the risk.'],
      ['standard error of the mean', money(compositeStats.seMean),
       'sd/sqrt(n). The mean is pinned down far better than the tail: TVaR 99 '
       + 'rests on just ' + compositeStats.nTail99.toLocaleString() + ' years.'],
      ['return periods · 10 / 50 / 250 yr',
       money(compositeStats.rp[10]) + ' / ' + money(compositeStats.rp[50])
       + ' / ' + money(compositeStats.rp[250])],
    ],
  }];

  let sumOfPerils = 0;
  for (const m of perModel) sumOfPerils += m.stats.mean;
  report.push({
    title: 'each peril on its own',
    note: 'Every hazard run through the whole chain alone, at the composite\'s '
      + 'calibration, so the four are comparable with it and with each other.',
    rows: perModel
      .slice()
      .sort((a, b) => b.stats.mean - a.stats.mean)
      .map(m => [m.name,
        money(m.stats.mean) + '  cv ' + m.stats.cv.toFixed(1),
        'faults/yr ' + m.stats.lamTotal.toFixed(2)
        + ' · TVaR99 ' + money(m.stats.tvar99)
        + ' · ' + pct(m.stats.zeroShare) + ' of years clean'])
      .concat([[
        'single perils sum to',
        money(sumOfPerils) + ' vs ' + money(compositeStats.mean),
        'The sum exceeds the composite by '
        + pct(sumOfPerils / Math.max(compositeStats.mean, 1e-9) - 1)
        + '. A union is not a sum: a day that brings two perils still only '
        + 'breaks the section once, so adding single-peril results double '
        + 'counts the overlap.',
      ]]),
  });

  // --- dependence, as figures the reader can turn and pull out
  const sub = (v, k) => {
    const stride = Math.max(1, Math.floor(v.length / (k || 1400)));
    const out = [];
    for (let i = 0; i < v.length; i += stride) out.push(v[i]);
    return out;
  };
  const rankOf = perModel.map((m, i) => ranks(m.port, 17 + i * 7));
  const names = perModel.map(m => m.name);

  const depRows = [];
  // The strongest pair, as a density surface. Height is the copula
  // density, so one is independence and the volume under any patch is
  // the probability of a year landing in it - which is what makes the
  // shaded corner a number rather than a decoration.
  const strongest = pairs[0];
  depRows.push(['', '', {
    fig: 'surface', height: 230,
    title: strongest.a.split(' ')[0] + ' · ' + strongest.b.split(' ')[0]
      + ' — copula density',
    data: {
      pts: sub(Array.from(strongest.ra, (u, k) => [u, strongest.rb[k]]), 20000),
      labels: [strongest.a.split(' ')[0], strongest.b.split(' ')[0]],
      tau: strongest.tau, q: 0.1, nb: 14,
    },
  }]);
  if (K >= 3) {
    const three = perModel.map((m, i) => [i, m.stats.mean])
      .sort((a, b) => b[1] - a[1]).slice(0, 3).map(x => x[0]);
    const n = rankOf[0].length;
    let inCorner = 0;
    for (let i = 0; i < n; i++) {
      if (three.every(t => rankOf[t][i] > 0.9)) inCorner++;
    }
    depRows.push(['all three in their worst decile together',
      pct(inCorner / n),
      'Independence would put ' + pct(0.001) + ' of years in that corner. '
      + 'Two perils can be read off the surface above; the third is a '
      + 'number, because a trivariate density has no picture that is not '
      + 'a fog.']);
  }

  const pairData = {};
  for (const pr of pairs) {
    pairData[pr.i + ',' + pr.j] = {
      tau: pr.tau,
      pts: sub(Array.from(pr.ra, (u, k) => [u, pr.rb[k]]), 1100),
    };
  }
  depRows.push(['', '', {
    fig: 'matrix', title: "Kendall's τ — click a cell", height: 200,
    data: {m: tauM.map(r => Array.from(r)), labels: names, pairs: pairData,
           scale: Math.max(0.03, ...pairs.map(pr => Math.abs(pr.tau)))},
  }]);
  depRows.push(['', '', {
    fig: 'matrix', title: 'upper tail dependence λᵤ', height: 200,
    data: {m: lamM.map(r => Array.from(r)), labels: names,
           scale: Math.max(0.05, ...pairs.map(pr => Math.abs(pr.lambdaU)))},
  }]);
  // The diagnostic that actually reads weak dependence. lambda(q) is
  // P(both perils beyond their 1-q quantile) / q. Independence puts it
  // on the line y = q; a pair that fails together sits above it, and a
  // pair that fails on different days sits below. A density plot cannot
  // show a few per cent, and this can.
  const qs = [];
  for (let k = 2; k <= 50; k += 2) qs.push(k / 100);
  const lamSeries = pairs.slice(0, 6).map((pr, k) => {
    const n = pr.ra.length;
    const pts = qs.map(q => {
      let both = 0;
      for (let i = 0; i < n; i++) {
        if (pr.ra[i] > 1 - q && pr.rb[i] > 1 - q) both++;
      }
      return [q, (both / n) / q];
    });
    return {
      name: pr.a.split(' ')[0] + '·' + pr.b.split(' ')[0],
      pts,
      color: ['rgb(42,120,214)', 'rgb(214,69,38)', 'rgb(27,175,122)',
              'rgb(155,142,196)', 'rgb(214,150,38)', 'rgb(120,120,120)'][k],
    };
  });
  lamSeries.push({
    name: 'independence', color: 'rgba(130,130,130,.75)',
    pts: qs.map(q => [q, q]),
  });
  depRows.push(['', '', {
    fig: 'curve', title: 'tail dependence λ(q), every pair', height: 185,
    data: {
      series: lamSeries, xlab: 'q · how far into the tail',
      ylab: 'λ(q)', y0: 0,
      foot: 'Above the grey line, the pair fails together more often than '
        + 'chance; below it, they fail on different days.',
    },
  }]);

  depRows.push(['reading them', '',
    'τ asks whether two perils move together across all years; λᵤ asks only '
    + 'about the corner, where both are at their worst. A pair can score near '
    + 'zero on the first and still matter on the second, which is why both '
    + 'are here. Colour carries sign, so a negative cell is visible before '
    + 'its number is read.']);

  report.push({
    title: 'dependence between perils',
    note: 'Simulated annual losses, rank-transformed: the empirical copula, '
      + 'which is the joint distribution with the marginals divided out. '
      + 'Uniform scatter is independence; mass in the far corner means they '
      + 'go wrong together.',
    rows: depRows,
  });

  // --- the loss curve, the tail diagnostic, and the concentration
  const srt = Float64Array.from(base.port).sort();
  const nS = srt.length;
  const epPts = [];
  for (let k = 1; k < 200; k++) {
    const p = k / 200;
    const rp = 1 / (1 - p);
    if (rp < 1.2) continue;
    epPts.push([rp, srt[Math.min(nS - 1, Math.floor(p * nS))]]);
  }
  // Mean excess: e(u) = E[L - u | L > u]. Rising with u is the signature
  // of a heavy tail; flat is exponential; falling is thin.
  const mePts = [];
  for (let k = 5; k < 92; k += 3) {
    const u = srt[Math.floor((k / 100) * nS)];
    let acc = 0, cnt = 0;
    for (let i = Math.floor((k / 100) * nS); i < nS; i++) { acc += srt[i] - u; cnt++; }
    if (cnt > 25) mePts.push([u, acc / cnt]);
  }
  const meSlope = mePts.length > 4
    ? (mePts[mePts.length - 1][1] - mePts[0][1])
      / Math.max(mePts[mePts.length - 1][0] - mePts[0][0], 1e-9)
    : 0;

  const capSorted = Array.from(base.capital).sort((a, b) => b - a);
  let run = 0;
  const lor = [[0, 0]];
  for (let i = 0; i < capSorted.length; i++) {
    run += capSorted[i];
    lor.push([(i + 1) / capSorted.length, run / Math.max(capTotalOf(base), 1e-9)]);
  }
  let gini = 0;
  for (let i = 1; i < lor.length; i++) {
    gini += (lor[i][0] - lor[i - 1][0]) * (lor[i][1] + lor[i - 1][1]) / 2;
  }
  gini = 2 * gini - 1;

  report.push({
    title: 'the loss distribution, drawn',
    rows: [
      ['', '', {
        fig: 'curve', title: 'exceedance probability curve', height: 175,
        data: {
          series: [{name: 'annual loss', pts: epPts}],
          logx: true, logy: true, xlab: 'return period, years',
          ylab: 'loss',
          marks: [{x: 100, label: '1-in-100'}, {x: 250, label: '1-in-250'}],
          foot: 'Log-log. A straight line here is a power-law tail.',
        },
      }],
      ['', '', {
        fig: 'curve', title: 'mean excess over a threshold', height: 165,
        data: {
          series: [{name: 'e(u)', pts: mePts}],
          xlab: 'threshold u', ylab: 'E[L−u | L>u]',
          foot: 'Rising means a heavy tail, flat means exponential.',
        },
      }],
      ['mean excess slope', meSlope.toFixed(2),
       meSlope > 0.05
         ? 'Rising: losses beyond a high threshold are getting larger, not '
           + 'just rarer. Capital set from a quantile will be too low.'
         : 'Flat to falling over the simulated range, which is what a '
           + 'compound Poisson with lognormal severity gives once the '
           + 'frequency is high enough for the total to concentrate.'],
      ['', '', {
        fig: 'lorenz', title: 'concentration of allocated capital', height: 170,
        data: {pts: lor, xlab: 'share of sections, worst first',
               ylab: 'share of capital',
               foot: 'The diagonal is an evenly exposed network.'},
      }],
      ['Gini of the allocation', gini.toFixed(3),
       'Zero would mean every section carries the same capital; one would '
       + 'mean a single section carries all of it. This is the number behind '
       + 'the corridor: a work plan exists because the allocation is '
       + 'concentrated.'],
      ['', '', {
        fig: 'waterfall', title: 'contribution to TVaR 99 by peril', height: 120,
        data: {
          bars: perModel.slice().sort((a, b) => b.stats.tvar99 - a.stats.tvar99)
            .map(m => ({name: m.name, value: m.stats.tvar99,
                        label: money(m.stats.tvar99)})),
          total: compositeStats.tvar99,
          foot: 'Each peril alone. They exceed the composite, because a '
            + 'section that fails from two still only fails once.',
        },
      }],
    ],
  });

  report.push({
    title: 'what drives the composite',
    note: 'Central difference on the whole chain: each peril\'s index scaled '
      + 'by ±5% and the mean annual loss re-simulated. The number is an '
      + 'elasticity - the percentage change in expected loss per percentage '
      + 'change in that hazard.',
    rows: drivers.map(d => [
      '∂E[L]/∂' + d.name.toLowerCase().replace(/ .*/, ''),
      d.elast.toFixed(2),
      null,
    ]).concat([[
      'reading it',
      '',
      'An elasticity of 1 means a 10% error in that hazard is a 10% error in '
      + 'the premium. These do not sum to 1: the chain is non-linear through '
      + 'the fragility curve, and the union makes perils partial substitutes '
      + 'for one another.',
    ]]),
  });

  // --- assets at risk, and what is standing on them
  const flagged = base.bands[base.bands.length - 1].sections;
  const flaggedSet = new Set(flagged);
  const net2 = ctx.network;
  const pointsAtRisk = [];
  const perPointCapital = new Float64Array(net2.nPoints);
  const containing = window.SECTION_OF_POINT;
  if (containing) {
    for (let i = 0; i < net2.nPoints; i++) {
      const sec = containing[i];
      if (sec === undefined || sec < 0) continue;
      // A structure inherits its section's capital, shared along it: the
      // section is what the allocation was computed for, and a tower
      // carries its share of the line it holds up.
      const km = LASTKM[sec] || 1;
      perPointCapital[i] = base.capital[sec] / Math.max(km, 0.1);
      if (flaggedSet.has(sec)) pointsAtRisk.push(i);
    }
  }

  // Equipment: how much capital is riding on the sites holding each class.
  const badgeRows = {};
  if (net2.pointBadges && containing) {
    const byBadge = {};
    for (let i = 0; i < net2.pointBadges.length; i++) {
      const keys = net2.pointBadges[i] || [];
      if (!keys.length) continue;
      const sec = containing[i];
      if (sec === undefined || sec < 0) continue;
      for (const k of keys) {
        byBadge[k] = (byBadge[k] || 0) + base.capital[sec] / Math.max(LASTKM[sec] || 1, 0.1);
      }
    }
    for (const k of Object.keys(byBadge)) badgeRows[k] = money(byBadge[k]);
  }

  return {
    bands,
    assets: {segments: flagged, points: pointsAtRisk, badgeRows},
    summary,
    report,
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
