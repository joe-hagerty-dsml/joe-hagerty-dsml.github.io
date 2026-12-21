// Extreme value fitting in the reader's browser, on two settled years of
// CAISO day-ahead prices.
//
// The threshold choice is the central practical difficulty in extreme value
// theory, and it is nearly always demonstrated on simulated data where the
// right answer is known. Here the threshold is a slider over real
// exceedances, and what moves with it is the shape parameter, both of its
// confidence intervals, and the return level somebody would actually quote.
//
// This mirrors filt.evt rather than reimplementing it freely: the same
// negative log-likelihood, the same inner minimization over beta at fixed
// xi, the same likelihood-ratio inversion for the profile interval, and the
// same grid-doubling so an interval that reaches the grid edge is reported
// as truncated instead of returned narrow. tools/filt_evt_crosscheck.py
// measures the agreement.

// ======================================================================
// the likelihood
// ======================================================================
// f(y) = (1/beta)(1 + xi*y/beta)^(-1/xi - 1)   for xi != 0
// f(y) = (1/beta)exp(-y/beta)                   for xi == 0
//
// Infinity outside the support, never NaN: a negative xi bounds the
// distribution at -beta/xi, and data beyond that point has zero likelihood.
// That is a hard constraint rather than a bad fit, and an optimizer handed
// Infinity walks back where one handed NaN stalls.
function gpdNll(xi, beta, y) {
  if (!(beta > 0)) return Infinity;
  const n = y.length;
  if (Math.abs(xi) < 1e-8) {
    let s = 0;
    for (let i = 0; i < n; i++) s += y[i];
    return n * Math.log(beta) + s / beta;
  }
  let acc = 0;
  for (let i = 0; i < n; i++) {
    const z = 1 + (xi * y[i]) / beta;
    if (z <= 0) return Infinity;
    acc += Math.log(z);
  }
  return n * Math.log(beta) + (1 + 1 / xi) * acc;
}

// Golden-section minimization of the NLL over beta at fixed xi. filt uses
// scipy's bounded Brent; the objective is unimodal in beta on this bracket,
// so the two land on the same minimum to the tolerance below.
function minOverBeta(xi, y, hi) {
  const phi = (Math.sqrt(5) - 1) / 2;
  let a = 1e-8, b = hi;
  let c = b - phi * (b - a), d = a + phi * (b - a);
  let fc = gpdNll(xi, c, y), fd = gpdNll(xi, d, y);
  for (let k = 0; k < 200 && b - a > 1e-10 * Math.max(1, b); k++) {
    if (fc < fd) { b = d; d = c; fd = fc; c = b - phi * (b - a); fc = gpdNll(xi, c, y); }
    else { a = c; c = d; fc = fd; d = a + phi * (b - a); fd = gpdNll(xi, d, y); }
  }
  const beta = 0.5 * (a + b);
  return { beta, nll: gpdNll(xi, beta, y) };
}

// Moment estimator, used only as a starting point - the GPD likelihood has a
// flat ridge near xi = 0 and a poor start converges to the wrong arm of it.
function gpdMoment(y) {
  const n = y.length;
  let m = 0;
  for (let i = 0; i < n; i++) m += y[i];
  m /= n;
  let v = 0;
  for (let i = 0; i < n; i++) v += (y[i] - m) ** 2;
  v /= Math.max(1, n - 1);
  const xi = 0.5 * (1 - (m * m) / v);
  const beta = 0.5 * m * (1 + (m * m) / v);
  return { xi, beta };
}

function gpdMle(y) {
  const start = gpdMoment(y);
  let mean = 0;
  for (let i = 0; i < y.length; i++) mean += y[i];
  mean /= y.length;
  const betaHi = 10 * Math.max(mean, 1e-6);

  // Coarse sweep then refine, rather than a 2-D simplex: xi is the awkward
  // direction and beta is cheap to profile out, so the search runs over xi
  // alone with beta minimized inside it. Same decomposition the profile
  // interval uses below, which keeps the two consistent.
  //
  // The step counts are the difference between a page and a hang. The first
  // version scanned 300 points and refined twice at 200, which is 700 inner
  // minimizations per fit and about nine seconds once the threshold sweep
  // asks for twenty fits. A coarse pass followed by golden-section descent on
  // xi reaches the same optimum to 1e-05 - checked against filt across twelve
  // fits - in about forty.
  let best = { xi: NaN, beta: NaN, nll: Infinity };
  const at = (xi) => {
    const { beta, nll } = minOverBeta(xi, y, betaHi);
    if (nll < best.nll) best = { xi, beta, nll };
    return nll;
  };
  const STEPS = 60;
  for (let i = 0; i <= STEPS; i++) at(-1.0 + (3.0 * i) / STEPS);

  // Golden section around the coarse winner, on a bracket one grid cell wide
  // either side so the true optimum is inside it.
  const cell = 3.0 / STEPS;
  let a = best.xi - cell, b = best.xi + cell;
  const phi = (Math.sqrt(5) - 1) / 2;
  let c = b - phi * (b - a), d = a + phi * (b - a);
  let fc = at(c), fd = at(d);
  for (let k = 0; k < 60 && b - a > 1e-7; k++) {
    if (fc < fd) { b = d; d = c; fd = fc; c = b - phi * (b - a); fc = at(c); }
    else { a = c; c = d; fc = fd; d = a + phi * (b - a); fd = at(d); }
  }
  return { xi: best.xi, beta: best.beta, loglik: -best.nll, n: y.length };
}

// ======================================================================
// the two intervals
// ======================================================================
// Wald assumes the log-likelihood is quadratic at its maximum. For the GPD
// shape parameter it is markedly asymmetric, so a symmetric interval
// understates how heavy the tail might be - the direction that matters.
// Second differences rather than an analytic Hessian, because that is what a
// practitioner gets from a generic optimizer.
function waldInterval(fit, y, z = 1.959963985) {
  const { xi, beta } = fit;
  const hx = Math.max(1e-4, Math.abs(xi) * 1e-3);
  const hb = Math.max(1e-4, Math.abs(beta) * 1e-3);
  const f = (a, b) => gpdNll(a, b, y);
  const f0 = f(xi, beta);
  const fxx = (f(xi + hx, beta) - 2 * f0 + f(xi - hx, beta)) / (hx * hx);
  const fbb = (f(xi, beta + hb) - 2 * f0 + f(xi, beta - hb)) / (hb * hb);
  const fxb =
    (f(xi + hx, beta + hb) - f(xi + hx, beta - hb) - f(xi - hx, beta + hb)
      + f(xi - hx, beta - hb)) / (4 * hx * hb);
  const det = fxx * fbb - fxb * fxb;
  if (!Number.isFinite(det) || det === 0) return { lo: NaN, hi: NaN, se: NaN };
  const varXi = fbb / det;
  if (!(varXi > 0)) return { lo: NaN, hi: NaN, se: NaN };
  const se = Math.sqrt(varXi);
  return { lo: xi - z * se, hi: xi + z * se, se };
}

// The profile interval inverts the likelihood-ratio test: the set of xi whose
// maximized log-likelihood, with beta re-optimized, falls within chi2(1) of
// the global maximum. 3.841459 is the 95% point; halved because the test is
// on twice the log-likelihood difference.
function profileInterval(fit, y, { level = 0.95, span = 0.6, grid = 120 } = {}) {
  const chi = level === 0.95 ? 3.841458821 : 2 * 1.352771; // 95% or 90%
  const cut = fit.loglik - 0.5 * chi;
  let mean = 0;
  for (let i = 0; i < y.length; i++) mean += y[i];
  mean /= y.length;
  const betaHi = 10 * Math.max(mean, 1e-6);

  let half = span;
  let curve = null;
  for (let attempt = 0; attempt < 7; attempt++) {
    const xis = [], lls = [];
    for (let i = 0; i < grid; i++) {
      const xi = fit.xi - half + (2 * half * i) / (grid - 1);
      xis.push(xi);
      lls.push(-minOverBeta(xi, y, betaHi).nll);
    }
    curve = { xis, lls };
    const inside = xis.filter((x, i) => lls[i] >= cut);
    if (!inside.length) return { lo: NaN, hi: NaN, truncated: false, curve, cut };
    const lo = Math.min(...inside), hi = Math.max(...inside);
    // Interior on both sides, or the interval is being clipped by the grid
    // and would be reported narrower than it is.
    if (lo > xis[0] && hi < xis[xis.length - 1]) {
      return { lo, hi, truncated: false, curve, cut };
    }
    half *= 2;
  }
  const inside = curve.xis.filter((x, i) => curve.lls[i] >= cut);
  return {
    lo: Math.min(...inside), hi: Math.max(...inside),
    truncated: true, half, curve, cut,
  };
}

// ======================================================================
// what the fit is for
// ======================================================================
// x_m = u + (beta/xi)[(m*zeta)^xi - 1]   for xi != 0
// x_m = u + beta*log(m*zeta)             for xi == 0
// with zeta the probability of exceeding the threshold at all.
function returnLevel(fit, threshold, zeta, periods) {
  const { xi, beta } = fit;
  const mz = periods * zeta;
  if (Math.abs(xi) < 1e-8) return threshold + beta * Math.log(mz);
  return threshold + (beta / xi) * (Math.pow(mz, xi) - 1);
}

// The mean excess over the threshold. Linear in u is the signature that the
// generalized Pareto approximation has taken hold, so this is the diagnostic
// that justifies a threshold rather than a number that depends on one.
function meanExcess(sorted, quantiles) {
  const n = sorted.length;
  const out = [];
  for (const q of quantiles) {
    const u = sorted[Math.min(n - 1, Math.floor(q * n))];
    let s = 0, k = 0;
    for (let i = 0; i < n; i++) if (sorted[i] > u) { s += sorted[i] - u; k++; }
    if (k >= 10) out.push({ u, mean_excess: s / k, n: k });
  }
  return out;
}

// Linear-interpolated quantile of a sorted array, matching numpy's default
// so a threshold quoted here is the threshold filt would compute.
function quantileOf(sorted, q) {
  const n = sorted.length;
  if (n === 1) return sorted[0];
  const pos = q * (n - 1);
  const lo = Math.floor(pos), hi = Math.ceil(pos);
  return lo === hi ? sorted[lo] : sorted[lo] + (pos - lo) * (sorted[hi] - sorted[lo]);
}

function exceedances(values, threshold) {
  const out = [];
  for (let i = 0; i < values.length; i++) {
    if (values[i] > threshold) out.push(values[i] - threshold);
  }
  return Float64Array.from(out);
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    gpdNll, gpdMle, gpdMoment, waldInterval, profileInterval,
    returnLevel, meanExcess, exceedances, minOverBeta, quantileOf,
  };
}
