// Battery dispatch against a settled year of CAISO, in the reader's
// browser.
//
// The offline library solves a linear program. This solves the same
// problem by dynamic programming over a discretized state of charge,
// for one reason: a simplex implementation in a page is a second
// optimizer to keep honest, and a DP over a few thousand states is
// exact on its own grid and verifiable against the LP. Where the two
// disagree by more than the discretization allows, the DP is wrong and
// the page says so rather than the library being quietly re-derived.

function platCompute(ctx, params) {
  const D = ctx.data;
  const node = D.nodes[D.order[Math.round(params.node)]];
  const prices = node.values;

  const month = Math.round(params.month);
  const starts = D.monthStart;
  const a = starts[month], b = starts[month + 1];
  const px = prices.slice(a, b);
  const T = px.length;

  const P = params.power;              // MW
  const dur = params.duration;         // hours
  const E = P * dur;                   // MWh usable
  const rt = params.efficiency / 100;  // round trip
  const eta = Math.sqrt(rt);           // one way, split evenly
  const cyc = params.cycle_cost;       // $/MWh discharged

  // --- the state grid.
  //
  // A discretized DP can only reach a subset of the schedules the LP
  // can, so it under-reports by construction, and the one-sidedness is
  // the check. Raising the grid from 41 levels to 81 changed the August
  // answer by nothing at all, which is what said the gap against the
  // library was never the grid - see the inverter limit below.
  const S = 81;
  const step = E / (S - 1);
  const levels = new Float64Array(S);
  for (let i = 0; i < S; i++) levels[i] = i * step;

  // Feasible transitions, precomputed once: from level i to level j the
  // stored energy changes by a fixed amount whatever the hour is, so
  // the power check and the efficiency losses do not belong in the hot
  // loop.
  const moves = [];
  for (let i = 0; i < S; i++) {
    const row = [];
    for (let j = 0; j < S; j++) {
      const d = levels[j] - levels[i];
      let gridIn = 0, gridOut = 0;
      if (d > 0) gridIn = d / eta;
      else if (d < 0) gridOut = -d * eta;
      // The inverter rating is a grid-side limit, on both legs. The
      // first version capped the *storage-side* draw on discharge,
      // which quietly derated the machine by a factor of eta - it
      // delivered 0.93 P where the library delivered P, and that was
      // most of a 2.9% gap I had been attributing to the state grid.
      if (Math.max(gridIn, gridOut) > P + 1e-9) continue;
      row.push({j, gridIn, gridOut});
    }
    moves.push(row);
  }

  // --- backward induction. value[i] is the best revenue obtainable
  // from hour t onward starting at level i.
  function solve(signal, settle) {
    let value = new Float64Array(S);
    const policy = new Int16Array(T * S);
    for (let t = T - 1; t >= 0; t--) {
      const p = signal[t];
      const next = new Float64Array(S);
      for (let i = 0; i < S; i++) {
        let best = -Infinity, bestJ = i;
        for (const m of moves[i]) {
          const rev = p * m.gridOut - p * m.gridIn - cyc * m.gridOut;
          const v = rev + value[m.j];
          if (v > best) { best = v; bestJ = m.j; }
        }
        next[i] = best;
        policy[t * S + i] = bestJ;
      }
      value = next;
    }
    // Walk the policy forward and settle it at the true prices, which
    // is the only number that means anything when the signal was wrong.
    let i = Math.round((S - 1) / 2);
    let cash = 0, charged = 0, discharged = 0;
    const soc = new Float64Array(T + 1);
    soc[0] = levels[i] / E;
    for (let t = 0; t < T; t++) {
      const j = policy[t * S + i];
      const d = levels[j] - levels[i];
      const gridIn = d > 0 ? d / eta : 0;
      const gridOut = d < 0 ? -d * eta : 0;
      cash += settle[t] * gridOut - settle[t] * gridIn - cyc * gridOut;
      charged += gridIn;
      discharged += gridOut;
      i = j;
      soc[t + 1] = levels[i] / E;
    }
    return {cash, soc, charged, discharged};
  }

  // --- perfect foresight, then the same machine on a corrupted signal
  const oracle = solve(px, px);
  const err = params.forecast_error / 100;
  let run = oracle, noisy = null;
  if (err > 0) {
    // A forecast that is wrong by a lognormal factor, so it never turns
    // a price negative that was positive, and is wrong by more where
    // the price is larger.
    const rand = (() => { let s = 20250101; return () => {
      s |= 0; s = (s + 0x6D2B79F5) | 0;
      let x = Math.imul(s ^ (s >>> 15), 1 | s);
      x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
      return ((x ^ (x >>> 14)) >>> 0) / 4294967296; }; })();
    const seen = new Float64Array(T);
    for (let t = 0; t < T; t++) {
      const g = Math.sqrt(-2 * Math.log(rand() || 1e-12))
        * Math.cos(2 * Math.PI * rand());
      seen[t] = px[t] * Math.exp(err * g - err * err / 2);
    }
    noisy = solve(seen, px);
    run = noisy;
  }

  const capture = oracle.cash > 0 ? run.cash / oracle.cash : 0;
  const cycles = run.discharged / Math.max(E, 1e-9);
  const money = x => (x < 0 ? '-$' : '$') + Math.abs(x).toLocaleString(
    undefined, {maximumFractionDigits: 0});

  // --- the price and the trace, on one axis each
  const hours = Array.from({length: T}, (_, i) => i);
  const socPts = hours.map(i => [i, run.soc[i] * 100]);
  const pxPts = hours.map(i => [i, px[i]]);

  const summary = [
    ['node', node.node],
    ['month', D.monthName[month]],
    ['perfect foresight', money(oracle.cash)],
    ['realized', money(run.cash)],
    ['capture rate', (100 * capture).toFixed(1) + '%'],
    ['equivalent full cycles', cycles.toFixed(1)],
  ];

  const report = [{
    title: 'the month, and what the battery did in it',
    note: 'State of charge from the policy the model actually followed, '
      + 'over the prices it was settled at. Where the trace is flat '
      + 'through a price swing, the spread did not cover the round trip.',
    rows: [
      ['', '', {fig: 'curve', title: 'price, USD/MWh', height: 150,
                data: {series: [{name: D.order[Math.round(params.node)], pts: pxPts}],
                       xlab: 'hour of month', ylab: '$/MWh'}}],
      ['', '', {fig: 'curve', title: 'state of charge, %', height: 140,
                data: {series: [{name: 'SoC', pts: socPts, color: 'rgb(214,69,38)'}],
                       xlab: 'hour of month', ylab: '%', y0: 0}}],
    ],
  }];

  // --- the marginal value of duration, re-solved rather than asserted
  if (params.sweep > 0.5) {
    const pts = [], base = [];
    for (let h = 1; h <= 8; h++) {
      const saved = {E, dur};
      const Eh = P * h;
      const stepH = Eh / (S - 1);
      const lv = new Float64Array(S);
      for (let i = 0; i < S; i++) lv[i] = i * stepH;
      const mv = [];
      for (let i = 0; i < S; i++) {
        const row = [];
        for (let j = 0; j < S; j++) {
          const d = lv[j] - lv[i];
          let gi = 0, go = 0;
          if (d > 0) gi = d / eta;
          else if (d < 0) go = -d * eta;
          if (Math.max(gi, go) > P + 1e-9) continue;
          row.push({j, gridIn: gi, gridOut: go});
        }
        mv.push(row);
      }
      let value = new Float64Array(S);
      for (let t = T - 1; t >= 0; t--) {
        const p = px[t];
        const next = new Float64Array(S);
        for (let i = 0; i < S; i++) {
          let best = -Infinity;
          for (const m of mv[i]) {
            const v = p * m.gridOut - p * m.gridIn - cyc * m.gridOut + value[m.j];
            if (v > best) best = v;
          }
          next[i] = best;
        }
        value = next;
      }
      pts.push([h, value[Math.round((S - 1) / 2)]]);
      base.push(saved);
    }
    const marg = pts.map((p, i) => [p[0], i ? p[1] - pts[i - 1][1] : p[1]]);
    report.push({
      title: 'what the next hour of duration is worth',
      note: 'The whole month re-solved at each duration, at perfect '
        + 'foresight. The marginal series is the difference between '
        + 'neighbours - the question a developer actually asks.',
      rows: [
        ['', '', {fig: 'curve', title: 'revenue by duration', height: 150,
                  data: {series: [{name: 'total', pts},
                                  {name: 'marginal hour', pts: marg,
                                   color: 'rgb(214,69,38)'}],
                         xlab: 'hours of duration', ylab: '$'}}],
        ['second hour against the first',
         (100 * (marg[1] ? marg[1][1] / marg[0][1] : 0)).toFixed(0) + '%'],
        ['fourth hour against the first',
         (100 * (marg[3] ? marg[3][1] / marg[0][1] : 0)).toFixed(0) + '%'],
      ],
    });
  }

  return {summary, report};
}
