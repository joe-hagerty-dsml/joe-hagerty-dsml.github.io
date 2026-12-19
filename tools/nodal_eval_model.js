// Rolling-origin backtesting and probabilistic scoring, in the reader's
// browser, against two settled years of CAISO day-ahead prices.
//
// The library does this offline in Python. This re-implements the models
// and the scores here so the reader can change a node, a horizon or an
// embargo and watch every number move - which is the only way to see
// that the headline skill figure is a choice and not a property of the
// market.
//
// The reimplementation is a liability and is treated as one. Two things
// cannot match Python bit for bit: numpy's PCG64 stream, and the
// median-of-ties in a profile bucket. So the agreement is measured
// rather than assumed - build_nodal_panel.py scores the same folds both
// ways and the page prints the gap. Where they disagree beyond Monte
// Carlo error, this file is wrong.

// ======================================================================
// deterministic randomness
// ======================================================================
// mulberry32. Not numpy's generator and not trying to be: what matters
// is that a reader who re-runs a configuration gets the same answer,
// and that two models at the same seed see independent streams.
function rngFrom(seed) {
  let a = (seed >>> 0) || 1;
  const next = () => {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  let spare = null;
  return {
    uniform: next,
    // Box-Muller, cached in pairs. The polar method would reject draws
    // and make the stream depend on the values, which breaks the
    // promise that the same seed gives the same paths.
    normal(mu, sd) {
      if (spare !== null) { const v = spare; spare = null; return mu + sd * v; }
      let u1 = next(); const u2 = next();
      if (u1 < 1e-12) u1 = 1e-12;
      const r = Math.sqrt(-2 * Math.log(u1)), th = 2 * Math.PI * u2;
      spare = r * Math.sin(th);
      return mu + sd * (r * Math.cos(th));
    },
    exponential(scale) {
      let u = next();
      if (u < 1e-12) u = 1e-12;
      return -scale * Math.log(u);
    },
  };
}

// ======================================================================
// helpers
// ======================================================================
const HOURS_PER_WEEK = 168;

// Mirror of nodal.models.seasonal.hour_of_week. The +72 is because
// 1970-01-01 was a Thursday, so the epoch hour sits 72 hours into its
// week; that shift is what puts Monday 00:00 at bucket zero.
function hourOfWeek(epochHour) {
  return ((epochHour + 72) % HOURS_PER_WEEK + HOURS_PER_WEEK) % HOURS_PER_WEEK;
}

function median(values) {
  const n = values.length;
  if (!n) return NaN;
  const s = Float64Array.from(values).sort();
  const h = n >> 1;
  return n % 2 ? s[h] : 0.5 * (s[h - 1] + s[h]);
}

function mean(values) {
  let t = 0;
  for (let i = 0; i < values.length; i++) t += values[i];
  return t / values.length;
}

// Scale estimate the jumps cannot inflate. The sample standard
// deviation of a series containing jumps is mostly a measurement of the
// jumps, so using it to detect them is circular.
function robustSigma(x) {
  const m = median(x);
  const dev = new Float64Array(x.length);
  for (let i = 0; i < x.length; i++) dev[i] = Math.abs(x[i] - m);
  const mad = median(dev);
  if (mad > 0) return mad / 0.6745;
  let s = 0; const mu = mean(x);
  for (let i = 0; i < x.length; i++) s += (x[i] - mu) ** 2;
  return Math.sqrt(s / x.length) || 1.0;
}

// Least squares slope and intercept, closed form. np.polyfit(x, y, 1).
function fitLine(x, y) {
  const n = x.length;
  let sx = 0, sy = 0, sxx = 0, sxy = 0;
  for (let i = 0; i < n; i++) { sx += x[i]; sy += y[i]; sxx += x[i] * x[i]; sxy += x[i] * y[i]; }
  const den = n * sxx - sx * sx;
  const b = den === 0 ? 0 : (n * sxy - sx * sy) / den;
  return { slope: b, intercept: (sy - b * sx) / n };
}

// ======================================================================
// the seasonal profile
// ======================================================================
// Median rather than mean per bucket: a handful of scarcity hours in a
// training window would drag that bucket's mean up by tens of dollars,
// and the model would then treat every later occurrence of that hour as
// expensive - permanently encoding one storm into the seasonal shape.
function fitProfile(y, hours) {
  const level = median(y);
  const buckets = Array.from({ length: HOURS_PER_WEEK }, () => []);
  for (let i = 0; i < y.length; i++) buckets[hourOfWeek(hours[i])].push(y[i]);
  const profile = new Float64Array(HOURS_PER_WEEK);
  for (let h = 0; h < HOURS_PER_WEEK; h++) {
    // An unobserved hour-of-week keeps the overall level rather than a
    // zero, which would punch a hole in the profile.
    profile[h] = buckets[h].length ? median(buckets[h]) - level : 0;
  }
  return {
    level,
    profile,
    expected(hour) { return level + profile[hourOfWeek(hour)]; },
    transform(vals, hrs) {
      const out = new Float64Array(vals.length);
      for (let i = 0; i < vals.length; i++) out[i] = vals[i] - level - profile[hourOfWeek(hrs[i])];
      return out;
    },
  };
}

// ======================================================================
// the models
// ======================================================================
// Each returns {fit(y, hours), predict(testHours, nScenarios)} where
// predict gives an array of scenario paths.

function seasonalNaive(season) {
  let history = null;
  return {
    name: 'seasonal naive',
    fit(y) { history = y; },
    predict(testHours, nScenarios, rng) {
      const H = testHours.length;
      const base = history.slice(history.length - season);
      const path = new Float64Array(H);
      for (let h = 0; h < H; h++) path[h] = base[h % season];
      if (nScenarios <= 1) return [path];
      // Residual bootstrap over one-step changes. A point forecast
      // scored as a one-member ensemble is just MAE, which is a proper
      // score for the median and says nothing about the spread, so the
      // baseline is given a spread to be wrong about too.
      const from = Math.max(0, history.length - 2 * season);
      const resid = [];
      for (let i = from + 1; i < history.length; i++) resid.push(history[i] - history[i - 1]);
      if (!resid.length) resid.push(0);
      const out = [];
      for (let s = 0; s < nScenarios; s++) {
        const p = new Float64Array(H);
        for (let h = 0; h < H; h++) {
          p[h] = path[h] + resid[Math.floor(rng.uniform() * resid.length)];
        }
        out.push(p);
      }
      return out;
    },
  };
}

function hourOfWeekProfileModel() {
  let prof = null, spread = 0;
  return {
    name: 'hour-of-week profile',
    fit(y, hours) {
      prof = fitProfile(y, hours);
      const resid = prof.transform(y, hours);
      spread = robustSigma(resid);
    },
    predict(testHours, nScenarios, rng) {
      const H = testHours.length;
      const center = new Float64Array(H);
      for (let h = 0; h < H; h++) center[h] = prof.expected(testHours[h]);
      if (nScenarios <= 1) return [center];
      const out = [];
      for (let s = 0; s < nScenarios; s++) {
        const p = new Float64Array(H);
        for (let h = 0; h < H; h++) p[h] = center[h] + rng.normal(0, spread);
        out.push(p);
      }
      return out;
    },
  };
}

// Mirror of nodal.models.jump_diffusion. dx = alpha(mu - x)dt + sigma dW
// + J dN, fitted on the deseasonalized residual.
function jumpDiffusion(threshold, reversionWindow, seasonal) {
  let prof = null, last = 0;
  const p = { alpha: NaN, mu: NaN, sigma: NaN, lam: NaN, jumpScale: NaN, jumpSign: 1 };
  return {
    name: 'mean-reverting jump diffusion',
    params: p,
    fit(y, hours) {
      let x;
      if (seasonal) { prof = fitProfile(y, hours); x = prof.transform(y, hours); }
      else { prof = null; x = Float64Array.from(y); }

      const dx = new Float64Array(x.length - 1);
      for (let i = 1; i < x.length; i++) dx[i - 1] = x[i] - x[i - 1];
      const scale = robustSigma(dx);

      // A spike produces two large differences: the jump up and the
      // reversion down. Counting both doubles the intensity and cancels
      // the sign, so a market whose spikes are overwhelmingly upward
      // reads as symmetric - and the paths then put mass on negative
      // spikes that do not occur.
      const isJump = new Uint8Array(dx.length);
      const isRev = new Uint8Array(dx.length);
      let refractory = 0;
      for (let i = 0; i < dx.length; i++) {
        const candidate = Math.abs(dx[i]) > threshold * scale;
        if (refractory > 0) { refractory--; if (candidate) isRev[i] = 1; continue; }
        if (candidate) { isJump[i] = 1; refractory = reversionWindow; }
      }

      let nJump = 0, absSum = 0, signSum = 0;
      for (let i = 0; i < dx.length; i++) {
        if (isJump[i]) { nJump++; absSum += Math.abs(dx[i]); signSum += Math.sign(dx[i]); }
      }
      p.lam = nJump / dx.length;
      p.jumpScale = nJump ? absSum / nJump : 0;
      p.jumpSign = nJump ? signSum / nJump : 1;

      const x0 = [], x1 = [];
      for (let i = 0; i < dx.length; i++) {
        if (!isJump[i] && !isRev[i]) { x0.push(x[i]); x1.push(x[i + 1]); }
      }
      if (x0.length < 10) throw new Error('too few non-jump transitions to estimate mean reversion');
      const { slope, intercept } = fitLine(x0, x1);
      const b = Math.min(Math.max(slope, 1e-6), 0.999999);
      p.alpha = -Math.log(b);
      p.mu = intercept / (1 - b);
      let ss = 0;
      for (let i = 0; i < x0.length; i++) ss += (x1[i] - (intercept + b * x0[i])) ** 2;
      p.sigma = Math.sqrt(ss / Math.max(1, x0.length - 2));
      p.halfLife = p.alpha > 0 ? Math.log(2) / p.alpha : Infinity;
      p.jumpsPerDay = p.lam * 24;
      last = x[x.length - 1];
    },
    lastResidual() { return last; },
    predict(testHours, nScenarios, rng) {
      const H = testHours.length;
      const b = Math.exp(-p.alpha);
      const upward = 0.5 * (1 + p.jumpSign);
      const out = [];
      for (let s = 0; s < nScenarios; s++) {
        const path = new Float64Array(H);
        let x = last;
        for (let h = 0; h < H; h++) {
          x = p.mu + b * (x - p.mu) + rng.normal(0, p.sigma);
          if (p.lam > 0 && p.jumpScale > 0 && rng.uniform() < p.lam) {
            x += rng.exponential(p.jumpScale) * (rng.uniform() < upward ? 1 : -1);
          }
          path[h] = prof ? x + prof.expected(testHours[h]) : x;
        }
        out.push(path);
      }
      return out;
    },
  };
}

const MODELS = {
  naive: () => seasonalNaive(168),
  profile: () => hourOfWeekProfileModel(),
  jump: (o) => jumpDiffusion(o.threshold, o.reversionWindow, true),
  jump_raw: (o) => jumpDiffusion(o.threshold, o.reversionWindow, false),
};

// ======================================================================
// the leak
// ======================================================================
// A deliberate leak, so the page can show one rather than claim the
// harness prevents them.
//
// This is the leak that actually happens in price work: a feature built
// from a lag shorter than the forecast horizon. A day-ahead forecast is
// made once, before the day, from information ending at the fold
// boundary - but a model fed a lag-1 price feature is re-anchored to the
// previous actual hour all the way through the test window, which is
// information nobody had when the bid was submitted.
//
// `refresh` is how many hours the model waits before being allowed to see
// the truth again. At 24 it never peeks inside a 24-hour window and the
// forecast is honest; at 1 it re-anchors every hour. Nothing about the
// output looks wrong - that is the point. It looks like a better model.
function leakyJumpDiffusion(threshold, reversionWindow, refresh) {
  const inner = jumpDiffusion(threshold, reversionWindow, true);
  let truth = null, profile = null;
  return {
    name: `jump diffusion, re-anchored every ${refresh} h`,
    get params() { return inner.params; },
    fit(y, hours) {
      inner.fit(y, hours);
      profile = fitProfile(y, hours);
    },
    // The driver hands the test truth in before predicting. An honest
    // model never receives it; this one is the demonstration.
    peek(t) { truth = t; },
    predict(testHours, nScenarios, rng) {
      const H = testHours.length;
      const p = inner.params;
      const b = Math.exp(-p.alpha);
      const upward = 0.5 * (1 + p.jumpSign);
      const actual = profile.transform(truth, testHours);
      const out = [];
      for (let s = 0; s < nScenarios; s++) {
        const path = new Float64Array(H);
        let x = inner.lastResidual();
        for (let h = 0; h < H; h++) {
          if (h > 0 && h % refresh === 0) x = actual[h - 1];
          x = p.mu + b * (x - p.mu) + rng.normal(0, p.sigma);
          if (p.lam > 0 && p.jumpScale > 0 && rng.uniform() < p.lam) {
            x += rng.exponential(p.jumpScale) * (rng.uniform() < upward ? 1 : -1);
          }
          path[h] = x + profile.expected(testHours[h]);
        }
        out.push(path);
      }
      return out;
    },
  };
}

MODELS.leak = (o) => leakyJumpDiffusion(o.threshold, o.reversionWindow, o.refresh || 24);

// ======================================================================
// scoring
// ======================================================================
// CRPS for an equally weighted ensemble, by the order-statistic
// identity sum_ij |x_i - x_j| = 2 sum_i (2i - m - 1) x_(i), which is
// O(m log m) per period instead of O(m^2). Same identity filt uses, so
// the two implementations are comparable by construction.
function crpsEnsemble(truth, ensemble) {
  const m = ensemble.length, T = truth.length;
  let total = 0;
  const col = new Float64Array(m);
  for (let t = 0; t < T; t++) {
    let absDev = 0;
    for (let s = 0; s < m; s++) { col[s] = ensemble[s][t]; absDev += Math.abs(col[s] - truth[t]); }
    col.sort();
    let pair = 0;
    for (let i = 0; i < m; i++) pair += (2 * (i + 1) - m - 1) * col[i];
    total += absDev / m - (2 * pair) / (2 * m * m);
  }
  return total / T;
}

function pinballLoss(truth, pred, q) {
  let total = 0;
  for (let t = 0; t < truth.length; t++) {
    const d = truth[t] - pred[t];
    total += Math.max(q * d, (q - 1) * d);
  }
  return total / truth.length;
}

// Linear-interpolated quantile of a sorted array, numpy's default.
function quantileOf(sorted, q) {
  const n = sorted.length;
  if (n === 1) return sorted[0];
  const pos = q * (n - 1);
  const lo = Math.floor(pos), hi = Math.ceil(pos);
  return lo === hi ? sorted[lo] : sorted[lo] + (pos - lo) * (sorted[hi] - sorted[lo]);
}

// ======================================================================
// the Hersbach decomposition
// ======================================================================
// CRPS splits into a part that measures calibration and a part that
// measures sharpness, and the split is what says whether a bad score is
// a bias to correct or an irreducible spread.
//
// For each of the m+1 intervals between sorted ensemble members,
// accumulate alpha (the width of the interval below the observation)
// and beta (the width above). With p_i = i/m,
//
//   CRPS = sum_i [ abar_i p_i^2 + bbar_i (1 - p_i)^2 ]
//        = Reli + CRPS_pot
//   Reli = sum_i g_i (o_i - p_i)^2,  CRPS_pot = sum_i g_i o_i (1 - o_i)
//
// with g_i = abar_i + bbar_i and o_i = bbar_i / g_i the observed
// frequency of falling below interval i. CRPS_pot is the score a
// perfectly calibrated forecast with this sharpness would get, and
// equals Uncertainty - Resolution.
function hersbach(truth, ensemble) {
  const m = ensemble.length, T = truth.length;
  const alpha = new Float64Array(m + 1), beta = new Float64Array(m + 1);
  const col = new Float64Array(m);
  for (let t = 0; t < T; t++) {
    for (let s = 0; s < m; s++) col[s] = ensemble[s][t];
    col.sort();
    const y = truth[t];
    for (let i = 1; i < m; i++) {
      const lo = col[i - 1], hi = col[i];
      if (y > hi) alpha[i] += hi - lo;
      else if (y < lo) beta[i] += hi - lo;
      else { alpha[i] += y - lo; beta[i] += hi - y; }
    }
    // The outlier intervals. They have no width of their own, so they
    // only accumulate when the observation falls outside the ensemble -
    // which is exactly what makes them the record of under-spread.
    if (y < col[0]) beta[0] += col[0] - y;
    if (y > col[m - 1]) alpha[m] += y - col[m - 1];
  }

  let crps = 0, reli = 0, pot = 0;
  const bins = [];
  for (let i = 0; i <= m; i++) {
    const a = alpha[i] / T, b = beta[i] / T;
    const pi = i / m;
    crps += a * pi * pi + b * (1 - pi) * (1 - pi);
    const g = a + b;
    if (g > 0) {
      const o = b / g;
      reli += g * (o - pi) * (o - pi);
      pot += g * o * (1 - o);
      bins.push({ i, p: pi, o, g });
    }
  }

  // Uncertainty is the CRPS of the climatological forecast - the best a
  // forecast with no information at all could do - so resolution is what
  // the model actually added over knowing the price distribution.
  //
  // The climatological ensemble *is* the observed series, so both CRPS
  // terms collapse onto the same pairwise sum P = sum_ij |x_i - x_j|:
  // the spread term is P/(2T^2) and the deviation term is P/T^2,
  // leaving P/(2T^2). Evaluating that through the order-statistic
  // identity is O(T log T); the double sum it replaces is 77 million
  // operations at two years of hourly data, which is long enough in a
  // browser to read as a hang.
  const sortedTruth = Float64Array.from(truth).sort();
  let pairT = 0;
  for (let i = 0; i < T; i++) pairT += (2 * (i + 1) - T - 1) * sortedTruth[i];
  const uncertainty = (2 * pairT) / (2 * T * T);

  return { crps, reliability: reli, potential: pot, uncertainty, resolution: uncertainty - pot, bins };
}

// PIT: where in its own forecast distribution each observation landed.
// Flat is necessary for calibration and nowhere near sufficient - a
// forecast that is too wide half the time and too narrow the other half
// produces a flat histogram - which is why the page shows it beside the
// reliability diagram rather than instead of it.
function pitValues(truth, ensemble, rng) {
  const m = ensemble.length, T = truth.length;
  const out = new Float64Array(T);
  const col = new Float64Array(m);
  for (let t = 0; t < T; t++) {
    for (let s = 0; s < m; s++) col[s] = ensemble[s][t];
    col.sort();
    let below = 0, ties = 0;
    for (let s = 0; s < m; s++) {
      if (col[s] < truth[t]) below++;
      else if (col[s] === truth[t]) ties++;
    }
    // Randomized PIT across ties. With a discrete ensemble the integral
    // transform is not uniform without it, and the histogram shows
    // spurious structure at the edges. The draw comes from the passed
    // generator, not Math.random: this file promises that a reader who
    // re-runs a configuration sees the same answer, and a histogram that
    // shifted on every redraw would break that for the one panel whose
    // whole job is judging flatness.
    out[t] = (below + (ties ? rng.uniform() * ties : 0)) / m;
  }
  return out;
}

function histogram(values, nBins) {
  const counts = new Float64Array(nBins);
  for (let i = 0; i < values.length; i++) {
    let b = Math.floor(values[i] * nBins);
    if (b < 0) b = 0; if (b >= nBins) b = nBins - 1;
    counts[b]++;
  }
  const expected = values.length / nBins;
  // Chi-square against uniform, as a single number for the flatness the
  // eye is being asked to judge.
  let chi = 0;
  for (let b = 0; b < nBins; b++) chi += (counts[b] - expected) ** 2 / expected;
  return { counts: Array.from(counts, (c) => c / values.length), chi, dof: nBins - 1 };
}

// ======================================================================
// rolling origin
// ======================================================================
// Mirror of nodal.backtest.RollingOrigin. Expanding window, optional
// embargo between train and test.
//
// The embargo is the parameter worth playing with. It discards periods
// between the end of training and the start of the test window, and it
// exists because a feature built from a trailing average still carries
// the first test hours in it even when the split itself is clean.
function* splits(n, horizon, initial, step, embargo) {
  if (horizon <= 0 || initial <= 0) throw new Error('horizon and initial must be positive');
  const advance = step || horizon;
  for (let start = initial; start + embargo + horizon <= n; start += advance) {
    const testStart = start + embargo;
    yield { trainEnd: start, testStart, testEnd: testStart + horizon };
  }
}

function countFolds(n, horizon, initial, step, embargo) {
  let k = 0;
  for (const _ of splits(n, horizon, initial, step, embargo)) k++;
  return k;
}

// ======================================================================
// the driver
// ======================================================================
// Fits and scores one model over every fold, pooling the test hours
// before scoring rather than averaging per-fold scores.
//
// Pooling and averaging differ, and the difference is not cosmetic. The
// library averages per fold, which weights every fold equally; pooling
// weights every hour equally. They diverge exactly when folds differ in
// how hard they are - which for electricity is always, because the
// scarcity hours cluster. The panel pools because the tail questions it
// is built to ask are about hours, and it reports the fold average
// beside it so the two are never confused.
function runBacktest(prices, startHour, opts) {
  const n = prices.length;
  const horizon = opts.horizon, initial = opts.initial;
  const step = opts.step || horizon, embargo = opts.embargo || 0;
  const nScenarios = opts.nScenarios;

  const pooledTruth = [];
  const pooledEns = Array.from({ length: nScenarios }, () => []);
  const foldCrps = [];
  let fitted = null, failures = 0;

  for (const fold of splits(n, horizon, initial, step, embargo)) {
    const y = prices.subarray(0, fold.trainEnd);
    const trainHours = new Float64Array(y.length);
    for (let i = 0; i < y.length; i++) trainHours[i] = startHour + i;
    const testHours = new Float64Array(horizon);
    for (let h = 0; h < horizon; h++) testHours[h] = startHour + fold.testStart + h;
    const truth = prices.subarray(fold.testStart, fold.testEnd);

    // One stream per fold, seeded from the fold's own origin. A single
    // stream across folds would make every fold's answer depend on how
    // many folds preceded it, so changing `initial` would silently
    // change the scores of folds it does not touch.
    const rng = rngFrom(opts.seed + fold.testStart * 7919);
    const model = MODELS[opts.model](opts);
    let ens;
    try {
      model.fit(y, trainHours);
      // Only a model that asks for the truth is given it, and the only
      // one that asks is the leak.
      if (model.peek) model.peek(truth);
      ens = model.predict(testHours, nScenarios, rng);
    } catch (err) {
      failures++;
      continue;
    }
    fitted = model.params || fitted;

    for (let h = 0; h < horizon; h++) pooledTruth.push(truth[h]);
    for (let s = 0; s < nScenarios; s++) {
      for (let h = 0; h < horizon; h++) pooledEns[s].push(ens[s][h]);
    }
    foldCrps.push(crpsEnsemble(truth, ens));
  }

  if (!pooledTruth.length) {
    throw new Error('no folds produced - check the training length against the horizon');
  }

  const truth = Float64Array.from(pooledTruth);
  const ens = pooledEns.map((row) => Float64Array.from(row));
  return { truth, ens, foldCrps, failures, fitted, nFolds: foldCrps.length };
}

// Everything the panel draws, from one backtest.
function scoreAll(run, rng) {
  const { truth, ens } = run;
  const T = truth.length, m = ens.length;

  const quantileLevels = [0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95];
  const qs = {};
  for (const q of quantileLevels) qs[q] = new Float64Array(T);
  const col = new Float64Array(m);
  for (let t = 0; t < T; t++) {
    for (let s = 0; s < m; s++) col[s] = ens[s][t];
    col.sort();
    for (const q of quantileLevels) qs[q][t] = quantileOf(col, q);
  }

  const pinball = quantileLevels.map((q) => ({ q, loss: pinballLoss(truth, qs[q], q) }));
  const h = hersbach(truth, ens);
  const pit = pitValues(truth, ens, rng);

  // Interval coverage at the nominal levels a trader would quote.
  const intervals = [[0.05, 0.95], [0.1, 0.9], [0.25, 0.75]].map(([lo, hi]) => {
    let inside = 0;
    for (let t = 0; t < T; t++) if (truth[t] >= qs[lo][t] && truth[t] <= qs[hi][t]) inside++;
    return { nominal: hi - lo, empirical: inside / T };
  });

  return {
    crps: crpsEnsemble(truth, ens),
    foldMeanCrps: mean(run.foldCrps),
    pinball,
    hersbach: h,
    pit: histogram(pit, 20),
    intervals,
    quantiles: qs,
    nHours: T,
    nFolds: run.nFolds,
  };
}

// ======================================================================
// where the score comes from
// ======================================================================
// The question the page is built to ask: what share of total CRPS is
// contributed by the most expensive hours. A headline skill number is an
// average, and if a small minority of hours carries most of it then the
// number is a statement about ordinary hours and nobody should price a
// tail product off it.
function crpsByHour(truth, ens) {
  const m = ens.length, T = truth.length;
  const out = new Float64Array(T);
  const col = new Float64Array(m);
  for (let t = 0; t < T; t++) {
    let absDev = 0;
    for (let s = 0; s < m; s++) { col[s] = ens[s][t]; absDev += Math.abs(col[s] - truth[t]); }
    col.sort();
    let pair = 0;
    for (let i = 0; i < m; i++) pair += (2 * (i + 1) - m - 1) * col[i];
    out[t] = absDev / m - (2 * pair) / (2 * m * m);
  }
  return out;
}

// The score split by how expensive the hour was, with the classes defined
// by the OBSERVED price rather than by the score - otherwise each model is
// graded on its own worst hours and the comparison is between different
// hours, which is not a comparison.
function byHourClass(truth, perHour, cuts) {
  const sorted = Float64Array.from(truth).sort();
  const at = (q) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
  const out = [];
  let lo = -Infinity;
  for (const q of cuts) {
    const hi = q >= 1 ? Infinity : at(q);
    let total = 0, n = 0;
    for (let t = 0; t < truth.length; t++) {
      if (truth[t] >= lo && truth[t] < hi) { total += perHour[t]; n++; }
    }
    out.push({ from: lo, to: hi, quantile: q, hours: n, crps: n ? total / n : NaN });
    lo = hi;
  }
  // The top slices are cumulative from a threshold rather than disjoint,
  // because "the worst 1% of hours" is the question people ask.
  const tops = [0.9, 0.99].map((q) => {
    const cut = at(q);
    let total = 0, n = 0;
    for (let t = 0; t < truth.length; t++) {
      if (truth[t] >= cut) { total += perHour[t]; n++; }
    }
    return { above: cut, share: 1 - q, hours: n, crps: n ? total / n : NaN };
  });
  return { slices: out, tops };
}

// Cumulative share of the score against cumulative share of hours,
// ordered cheapest first, plus the Gini that summarizes the bow.
function lorenzPoints(values, maxPts = 400) {
  const sorted = Float64Array.from(values).sort();
  const n = sorted.length;
  let total = 0;
  for (let i = 0; i < n; i++) total += sorted[i];
  // Decimated for drawing - fifteen thousand points in a 150-pixel figure
  // is fifteen thousand draw calls for a curve the eye reads at four
  // hundred. The Gini below is accumulated over every point regardless,
  // so the number is exact even though the curve is sampled.
  const every = Math.max(1, Math.floor(n / maxPts));
  const pts = [[0, 0]];
  let acc = 0, gini = 0;
  for (let i = 0; i < n; i++) {
    acc += sorted[i];
    if (i % every === 0 || i === n - 1) pts.push([(i + 1) / n, acc / total]);
    gini += (2 * (i + 1) - n - 1) * sorted[i];
  }
  return { pts, gini: gini / (n * total) };
}

function concentration(perHour, shares) {
  const total = perHour.reduce((a, b) => a + b, 0);
  const sorted = Float64Array.from(perHour).sort().reverse();
  return shares.map((frac) => {
    const k = Math.max(1, Math.round(frac * sorted.length));
    let top = 0;
    for (let i = 0; i < k; i++) top += sorted[i];
    return { frac, hours: k, share: top / total };
  });
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    rngFrom, hourOfWeek, fitProfile, MODELS, crpsEnsemble, pinballLoss,
    hersbach, pitValues, histogram, splits, countFolds, runBacktest,
    scoreAll, crpsByHour, concentration, byHourClass, lorenzPoints, quantileOf, robustSigma,
  };
}
