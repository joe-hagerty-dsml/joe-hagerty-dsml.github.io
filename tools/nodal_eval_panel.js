// The panel's compute entry point. Reads the engine above it in the
// bundle and turns one backtest into the figures and the arithmetic.

function platCompute(ctx, params) {
  const D = ctx.data;
  const nodeKey = D.order[Math.round(params.node)];
  const prices = Float64Array.from(D.nodes[nodeKey].values);
  const startHour = D.startHour;

  const modelKey = D.models[Math.round(params.model)];
  const horizon = Math.round(params.horizon);
  const initial = Math.round(params.train) * 24;
  const step = Math.round(params.step);
  const embargo = Math.round(params.embargo);
  const nScenarios = Math.round(params.scenarios);
  const refresh = Math.round(params.refresh);

  const opts = {
    model: modelKey, horizon, initial, step, embargo, nScenarios,
    seed: Math.round(params.seed), threshold: params.threshold,
    reversionWindow: 3, refresh,
  };

  const run = runBacktest(prices, startHour, opts);
  const rng = rngFrom(Math.round(params.seed) + 1);
  const s = scoreAll(run, rng);
  const perHour = crpsByHour(run.truth, run.ens);
  const hc = byHourClass(run.truth, perHour, [0.5, 0.9, 0.99, 1]);
  const conc = concentration(perHour, [0.001, 0.01, 0.05, 0.1]);
  const lz = lorenzPoints(perHour);

  const summary = [
    ['CRPS', '$' + s.crps.toFixed(2)],
    ['hours scored', s.nHours.toLocaleString()],
    ['folds', String(s.nFolds)],
    ['80% interval covers', (s.intervals[1].empirical * 100).toFixed(1) + '%'],
  ];

  const report = [];

  // ---------------------------------------------------------------
  report.push({
    title: 'the score',
    note: 'CRPS is in USD/MWh and reduces to mean absolute error for a '
      + 'single-member forecast, so it is readable as money: the average '
      + 'distance between the forecast distribution and the hour that '
      + 'happened. Pooled over hours rather than averaged over folds - '
      + 'both are printed, because they weight a hard fold differently.',
    rows: [
      ['CRPS, hours pooled', '$' + s.crps.toFixed(3)],
      ['CRPS, folds averaged', '$' + s.foldMeanCrps.toFixed(3)],
      ['', '', {fig: 'bars', title: 'pinball loss by quantile', height: 150,
                data: {
                  bars: s.pinball.map((p) => ({value: p.loss})),
                  xlab: 'quantile', ylab: '$/MWh',
                  tickLo: 'q05', tickHi: 'q95',
                  fmt: (v) => '$' + v.toFixed(1),
                  foot: 'Pinball at q is minimized by the true q-th quantile, so '
                    + 'the profile says which part of the distribution is wrong. '
                    + 'A hump on one side is a biased center; two raised ends are '
                    + 'a spread that is too narrow.',
                }}],
    ],
  });

  // ---------------------------------------------------------------
  const pitBars = s.pit.counts.map((c) => ({value: c}));
  const nominalShare = 1 / s.pit.counts.length;
  report.push({
    title: 'calibration',
    note: 'Where each observation landed inside its own forecast '
      + 'distribution. Flat means the distribution was the right shape; a '
      + 'U means it was too narrow and the outcome kept falling outside; a '
      + 'hump in the middle means it was too wide. Flatness is necessary '
      + 'and not sufficient - a forecast too wide half the time and too '
      + 'narrow the rest is flat too, which is why the coverage table sits '
      + 'beside it rather than under it.',
    rows: [
      ['', '', {fig: 'bars', title: 'PIT histogram', height: 150,
                data: {
                  bars: pitBars, reference: nominalShare,
                  referenceLabel: 'uniform',
                  xlab: 'PIT', ylab: 'share', tickLo: '0', tickHi: '1',
                  fmt: (v) => (v * 100).toFixed(1) + '%',
                  foot: 'chi-square ' + s.pit.chi.toFixed(1) + ' on ' + s.pit.dof
                    + ' degrees of freedom'
                    + (s.pit.chi > 2 * s.pit.dof
                      ? ' - well beyond what sampling explains'
                      : ' - within what sampling explains'),
                }}],
    ].concat(s.intervals.map((iv) => [
      (iv.nominal * 100).toFixed(0) + '% interval covers',
      (iv.empirical * 100).toFixed(1) + '%'
        + (Math.abs(iv.empirical - iv.nominal) > 0.03
          ? ' (' + (iv.empirical > iv.nominal ? 'too wide' : 'too narrow') + ')'
          : ''),
    ])),
  });

  // ---------------------------------------------------------------
  const h = s.hersbach;
  report.push({
    title: 'where the CRPS goes',
    note: 'Hersbach splits CRPS into a calibration part and a sharpness '
      + 'part, which is what says whether a bad score is a bias to correct '
      + 'or an irreducible spread. Reliability is what miscalibration costs '
      + 'and is removable by post-processing alone. Potential CRPS is what '
      + 'would remain if the forecast were perfectly calibrated at this '
      + 'sharpness, and it equals uncertainty minus resolution - the gap '
      + 'between knowing nothing but the climatology and knowing what this '
      + 'model knows.',
    rows: [
      ['', '', {fig: 'waterfall', title: 'CRPS decomposition', height: 130,
                data: {
                  bars: [
                    {name: 'reliability', value: h.reliability,
                     label: '$' + h.reliability.toFixed(2) + '  '
                       + (100 * h.reliability / h.crps).toFixed(0) + '% of CRPS'},
                    {name: 'potential', value: h.potential,
                     label: '$' + h.potential.toFixed(2)},
                    {name: 'CRPS', value: h.crps,
                     label: '$' + h.crps.toFixed(2)},
                  ],
                  foot: 'The two parts sum to CRPS exactly, which is the check '
                    + 'that the decomposition was computed and not asserted.',
                }}],
      ['uncertainty, the climatological CRPS', '$' + h.uncertainty.toFixed(2)],
      ['resolution, what the model added', '$' + h.resolution.toFixed(2)],
      ['skill against climatology',
       (100 * (1 - h.crps / h.uncertainty)).toFixed(1) + '%'],
    ],
  });

  // ---------------------------------------------------------------
  report.push({
    title: 'which hours paid for the score',
    note: 'Hour classes are cut on the observed price, not on the score, so '
      + 'every model is graded on the same hours. This is the table that '
      + 'decides whether a headline CRPS answers your question: a battery '
      + 'and a tail product live in the top rows, and a mean lives in the '
      + 'bottom one.',
    rows: [
      ['median hour', '$' + hc.slices[0].crps.toFixed(2)],
      ['hours above the 90th percentile ($'
        + hc.tops[0].above.toFixed(0) + ')', '$' + hc.tops[0].crps.toFixed(2)],
      ['hours above the 99th percentile ($'
        + hc.tops[1].above.toFixed(0) + ')', '$' + hc.tops[1].crps.toFixed(2)],
      ['the worst 1% of hours carry',
       (100 * conc[1].share).toFixed(1) + '% of total CRPS'],
      ['the worst 10% carry',
       (100 * conc[3].share).toFixed(1) + '% of total CRPS'],
      ['Gini of the score across hours', lz.gini.toFixed(3)],
      ['', '', {fig: 'lorenz', title: 'CRPS by hour, cumulative', height: 150,
                data: {
                  pts: lz.pts,
                  xlab: 'share of hours, cheapest first',
                  ylab: 'share of CRPS',
                  foot: 'Perfect equality is the diagonal: every hour costing '
                    + 'the same. The bow is how much of the score a minority of '
                    + 'hours is carrying, and the Gini above is its area.',
                }}],
    ],
  });

  // ---------------------------------------------------------------
  if (run.fitted && isFinite(run.fitted.alpha)) {
    const f = run.fitted;
    report.push({
      title: 'what the last fold fitted',
      note: 'The parameters from the final fold, which is the only one whose '
        + 'training window is the whole series. Half-life is the number to '
        + 'check against the market - these nodes read 5.6 to 9.1 hours, and '
        + 'read 42 to 63 before the estimator withheld only the jump rather '
        + 'than the jump and its reversion.',
      rows: [
        ['half-life', f.halfLife.toFixed(2) + ' h'],
        ['alpha', f.alpha.toFixed(4)],
        ['sigma', '$' + f.sigma.toFixed(2)],
        ['jumps per day', f.jumpsPerDay.toFixed(2)],
        ['jump scale', '$' + f.jumpScale.toFixed(1)],
        ['upward share', (50 * (1 + f.jumpSign)).toFixed(0) + '%'],
      ],
    });
  }

  // ---------------------------------------------------------------
  if (modelKey === 'leak') {
    const honest = runBacktest(prices, startHour, {...opts, refresh: horizon});
    const honestScore = crpsEnsemble(honest.truth, honest.ens);
    report.push({
      title: refresh >= horizon ? 'the leak, switched off' : 'the leak',
      note: 'A day-ahead forecast is made once, before the day, from '
        + 'information ending at the fold boundary. This model is re-anchored '
        + 'to the previous actual hour every ' + refresh + ' hours, which at '
        + 'anything below the horizon is information nobody had when the bid '
        + 'was submitted. It is the leak that actually happens in price work: '
        + 'a feature built from a lag shorter than the horizon.',
      rows: [
        ['re-anchored every', refresh + ' h'],
        ['honest run, same folds and seed', '$' + honestScore.toFixed(3)],
        ['this run', '$' + s.crps.toFixed(3)],
        ['apparent improvement',
         (100 * (1 - s.crps / honestScore)).toFixed(1) + '%'],
        ['verdict', refresh >= horizon
          ? 'no leak at this setting - the model never sees inside its own window'
          : 'nothing about the output looks wrong. It looks like a better model, '
            + 'which is why lagged() refuses a lag below the horizon at '
            + 'construction rather than leaving it to be noticed in a score.'],
      ],
    });
  }

  return {summary, report};
}
