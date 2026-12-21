// The panel's compute entry point. Reads the EVT engine above it in the
// bundle and turns one threshold choice into the four things that move with
// it: the shape parameter, both of its intervals, the return level somebody
// would quote, and the diagnostic that is supposed to justify the choice.

function platCompute(ctx, params) {
  const D = ctx.data;
  const node = D.order[Math.round(params.node)];
  const prices = Float64Array.from(D.nodes[node].values);
  const sorted = Float64Array.from(prices).sort();
  const n = prices.length;

  const q = params.threshold / 100;
  const u = quantileOf(sorted, q);
  const y = exceedances(prices, u);
  // The control is an index over its choices, not the level itself.
  const level = Math.round(params.level) === 1 ? 0.95 : 0.90;

  if (y.length < 20) {
    return {
      summary: [['exceedances', String(y.length)]],
      report: [{
        title: 'not enough exceedances',
        note: `The ${params.threshold}th percentile of this node is $${u.toFixed(1)}/MWh and `
          + `leaves ${y.length} observations above it. Maximum likelihood needs at least a `
          + 'few dozen before the shape parameter means anything, and filt refuses below '
          + 'five. Lower the threshold.',
        rows: [['threshold', '$' + u.toFixed(1)], ['exceedances', String(y.length)]],
      }],
    };
  }

  const fit = gpdMle(y);
  const wald = waldInterval(fit, y);
  const prof = profileInterval(fit, y, {level, span: 0.6});
  const zeta = y.length / n;

  const summary = [
    ['threshold', '$' + u.toFixed(1)],
    ['exceedances', String(y.length)],
    ['shape ξ', fit.xi.toFixed(3)],
    ['1-in-10-year level', '$' + returnLevel(fit, u, zeta, 10 * 8760).toFixed(0)],
  ];

  const report = [];

  // ---------------------------------------------------------------
  const asym = (prof.hi - fit.xi) / Math.max(fit.xi - prof.lo, 1e-9);
  const waldWidth = wald.hi - wald.lo;
  const profWidth = prof.hi - prof.lo;
  report.push({
    title: 'the shape parameter, and how sure you are of it',
    note: 'ξ is the whole question. Above 0.5 the variance does not exist; above 1 '
      + 'neither does the mean, and a model fitted there is telling you the sample '
      + 'average of a loss is not a number worth quoting. The two intervals disagree '
      + 'about how sure you are.',
    rows: [
      ['shape ξ', fit.xi.toFixed(4)],
      ['scale β', '$' + fit.beta.toFixed(2)],
      ['log-likelihood', fit.loglik.toFixed(2)],
      [`Wald ${(level * 100).toFixed(0)}%`,
       Number.isFinite(wald.lo)
         ? `[${wald.lo.toFixed(3)}, ${wald.hi.toFixed(3)}]`
         : 'undefined — the information matrix is not usable here'],
      [`profile ${(level * 100).toFixed(0)}%`,
       `[${prof.lo.toFixed(3)}, ${prof.hi.toFixed(3)}]`
       + (prof.truncated ? '  (truncated at the search grid)' : '')],
      ['profile upper arm over lower', asym.toFixed(2) + '×'],
      ['profile width over Wald',
       Number.isFinite(waldWidth) ? (profWidth / waldWidth).toFixed(2) + '×' : '—'],
      ['', '', {fig: 'curve', title: 'profile log-likelihood', height: 170,
                data: {
                  series: [
                    {name: 'profile', pts: prof.curve.xis.map((x, i) => [x, prof.curve.lls[i]])},
                    {name: `cut at χ²(1)/2`,
                     pts: [[prof.curve.xis[0], prof.cut],
                           [prof.curve.xis[prof.curve.xis.length - 1], prof.cut]],
                     color: 'rgb(214,69,38)'},
                  ],
                  xlab: 'shape ξ', ylab: 'log-likelihood',
                  marks: [{x: fit.xi, label: 'MLE'}],
                  foot: 'The interval is where the curve clears the cut, with β re-optimized '
                    + 'at every ξ. A Wald interval instead fits a parabola at the peak, which '
                    + 'is why the two agree when the curve is symmetric and not otherwise.',
                }}],
    ],
  });

  // ---------------------------------------------------------------
  // The number a reader actually wants, and the reason to distrust it.
  const periods = [1, 5, 10, 25];
  const levels = periods.map((p) => ({
    period: p, level: returnLevel(fit, u, zeta, p * 8760),
  }));
  // Memoized per node. The sweep refits at twenty thresholds and does not
  // depend on where the slider is, so recomputing it on every move was most
  // of a nine-second response - the first thing anyone would call a hang.
  if (!platCompute._sweeps) platCompute._sweeps = {};
  let sweep = platCompute._sweeps[node];
  if (!sweep) {
    sweep = [];
    for (let qq = 0.90; qq <= 0.9951; qq += 0.005) {
      const uu = quantileOf(sorted, qq);
      const yy = exceedances(prices, uu);
      if (yy.length < 20) continue;
      const ff = gpdMle(yy);
      sweep.push([qq * 100, returnLevel(ff, uu, yy.length / n, 10 * 8760)]);
    }
    platCompute._sweeps[node] = sweep;
  }
  const vals = sweep.map((s) => s[1]).filter((v) => Number.isFinite(v) && v > 0);
  const spread = vals.length ? Math.max(...vals) / Math.min(...vals) : NaN;
  report.push({
    title: 'the number someone will quote, and what it rests on',
    note: 'A return level is the point of fitting a tail at all, and it is the quantity '
      + 'most sensitive to a choice nobody writes down. The sweep re-fits at every '
      + 'threshold from the 90th to the 99.5th percentile and reports the same '
      + 'ten-year level from each.',
    rows: levels.map((l) => [
      `1-in-${l.period}-year level`, '$' + l.level.toFixed(0),
    ]).concat([
      ['across the threshold sweep',
       Number.isFinite(spread)
         ? `$${Math.min(...vals).toFixed(0)} to $${Math.max(...vals).toFixed(0)} — `
           + `a factor of ${spread.toFixed(0)}`
         : '—'],
      ['', '', {fig: 'curve', title: 'ten-year level against threshold', height: 160,
                data: {
                  series: [{name: '1-in-10-year', pts: sweep}],
                  xlab: 'threshold percentile', ylab: '$/MWh', logy: true,
                  marks: [{x: params.threshold, label: 'here'}],
                  foot: 'Log scale, because a linear one cannot hold the range. Every '
                    + 'point is a defensible answer from the same data.',
                }}],
    ]),
  });

  // ---------------------------------------------------------------
  const qs = [];
  for (let qq = 0.80; qq <= 0.995; qq += 0.005) qs.push(qq);
  const me = meanExcess(sorted, qs);
  report.push({
    title: 'the diagnostic that is meant to settle it',
    note: 'Mean excess over the threshold is linear in the threshold exactly when the '
      + 'generalized Pareto approximation has taken hold, so a straight stretch is the '
      + 'conventional justification for a choice. It is also the part of the method '
      + 'that is read by eye, and on real prices the straight stretch is rarely '
      + 'obvious.',
    rows: [
      ['', '', {fig: 'curve', title: 'mean excess', height: 170,
                data: {
                  series: [{name: 'mean excess', pts: me.map((m) => [m.u, m.mean_excess])}],
                  xlab: 'threshold $/MWh', ylab: 'mean excess $/MWh',
                  marks: [{x: u, label: 'here'}],
                  foot: 'A linear stretch supports a threshold at its left edge. A curve '
                    + 'that bends throughout supports none of them, which is the usual case.',
                }}],
      ['exceedance rate ζ', (100 * zeta).toFixed(2) + '% of hours'],
      ['largest exceedance', '$' + Math.max(...y).toFixed(1)],
      ['implied upper bound', fit.xi < 0
        ? '$' + (u - fit.beta / fit.xi).toFixed(0)
          + (u - fit.beta / fit.xi < u + Math.max(...y)
            ? '  — below the largest observation, which is a fit outside its own support'
            : '')
        : 'none — ξ ≥ 0 puts no ceiling on the loss'],
    ],
  });

  return {summary, report};
}
