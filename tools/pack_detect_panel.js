// The panel's compute entry point. Turns one fault, one severity and one
// tuning into what an operator would actually be handed: whether it fires,
// how long it took, and how many healthy channels it named on the way.

function platCompute(ctx, params) {
  const D = ctx.data;
  const kind = D.order[Math.round(params.kind)];
  const block = D.faults[kind];
  const sevs = block.severities;

  // Severity is an index because the useful values are decades apart per
  // fault kind and a linear control over them would spend most of its travel
  // in a range where nothing changes. Clamped, since kinds have different
  // counts - a stuck sensor has exactly one.
  const si = Math.min(Math.max(Math.round(params.severity), 0), sevs.length - 1);
  const sev = sevs[si];
  const z = block.z[si];

  const threshold = params.threshold;
  const di = snapDrift(D.drift_grid, params.drift);
  const drift = D.drift_grid[di];

  const trip = cusumFirstTrip(z, threshold, drift, D.burn_in);
  const onsetStep = Math.round(D.onset_h / (D.time_h[1] - D.time_h[0]));
  const latency = trip < 0 ? null : D.time_h[trip] - D.onset_h;
  const peaks = D.healthy_peaks[block.signal];
  const alarms = falseAlarms(peaks, di, threshold);
  const trace = cusumTrace(z, threshold, drift);
  const peak = cusumPeak(z.slice(D.burn_in), drift);

  const unit = block.unit ? ' ' + block.unit : '';
  const label = kind.replace(/_/g, ' ');

  // A trip before the onset is a false alarm that happened to land on the
  // cell of interest, not a detection. Reporting it as one is what produced
  // a latency of minus eight hours during development.
  const early = trip >= 0 && trip < onsetStep;

  const summary = [
    ['fault', label],
    ['severity', (block.unit ? sev + unit : 'frozen')],
    ['detected', early ? 'no (early trip)' : (trip < 0 ? 'no' : 'yes')],
    ['latency', latency === null || early ? '—' : latency.toFixed(2) + ' h'],
    ['false alarms', alarms + ' of ' + peaks[di].length],
  ];

  const report = [];

  // ---------------------------------------------------------------
  const zMax = Math.max(...z.slice(onsetStep).map(Math.abs));
  report.push({
    title: 'the residual the detector sees',
    note: 'Each sampled cell against the median of its ninety siblings, scaled by '
      + 'the cross-sectional spread. Scaled that way rather than against each '
      + "channel's own history, because the duty cycle moves every cell together "
      + 'and dividing by a per-channel spread makes the statistic a function of '
      + 'load - healthy cells reached thirty times the faulted one before this '
      + 'was fixed.',
    rows: [
      ['channel', block.signal.replace(/_/g, ' ')],
      ['peak |z| after onset', zMax.toFixed(2)],
      ['burn-in', (D.time_h[D.burn_in]).toFixed(1) + ' h'],
      ['', '', {fig: 'curve', title: 'standardized residual, faulted channel', height: 170,
        data: {
          series: [{pts: z.map((v, i) => [D.time_h[i], v]), name: 'z'}],
          marks: [{x: D.onset_h, label: 'onset'}],
          fmt: v => v.toFixed(1),
          foot: 'The fault ramps in over thirty minutes from the marked onset. '
            + 'Before it, this is what a healthy channel looks like.',
        }}]
    ],
  });

  // ---------------------------------------------------------------
  const marks = [{x: D.onset_h, label: 'onset'}];
  if (trip >= 0) marks.push({x: D.time_h[trip], label: early ? 'early trip' : 'fires'});
  report.push({
    title: early ? 'it fired, but before the fault existed'
      : (trip < 0 ? 'it never fires at this tuning' : 'when it fires'),
    note: early
      ? 'The statistic crossed the trip level before the onset, so this is the '
        + 'drive profile tripping a channel that happens to be the one carrying '
        + 'the fault. It is a false alarm, and counting it as a detection is how '
        + 'a negative latency gets published.'
      : (trip < 0
        ? 'The statistic accumulates while the residual exceeds the slack and '
          + 'decays back to zero while it does not. At this slack the residual '
          + 'never sustains enough excess to reach the trip level. Lower either '
          + 'control and watch the false alarm count beside it.'
        : 'The statistic accumulates while the residual exceeds the slack, so the '
          + 'trip level is not a per-sample sigma and the numbers are larger than '
          + 'that intuition suggests. Latency is measured from the onset, not from '
          + 'the start of the record.'),
    rows: [
      ['trip level', threshold.toFixed(0)],
      ['slack', drift.toFixed(2)],
      ['peak statistic', peak.toFixed(1)],
      ['latency', latency === null || early ? 'never' : latency.toFixed(2) + ' h'],
      ['', '', {fig: 'curve', title: 'CUSUM statistic against the trip level', height: 180,
        data: {
          series: [
            {pts: Array.from(trace).map((v, i) => [D.time_h[i], v])},
            {pts: [[D.time_h[0], threshold], [D.time_h[D.time_h.length - 1], threshold]],
             name: 'trip level'},
          ],
          marks: marks,
          fmt: v => v.toFixed(0),
          foot: 'Resets to zero on each crossing, which is why the trace drops '
            + 'rather than saturating.',
        }}]
    ],
  });

  // ---------------------------------------------------------------
  // The curve the plan asked for: latency against severity, at this tuning,
  // recomputed for every severity of the selected kind.
  const pts = [];
  let floor = null;
  for (let i = 0; i < sevs.length; i++) {
    const t = cusumFirstTrip(block.z[i], threshold, drift, D.burn_in);
    if (t >= onsetStep) {
      pts.push([sevs[i], D.time_h[t] - D.onset_h]);
      if (floor === null) floor = sevs[i];
    }
  }
  const curve = pts.length > 1
    ? [['', '', {fig: 'curve', title: 'detection latency against severity', height: 170,
        data: {
          series: [{pts: pts}],
          logx: sevs[sevs.length - 1] / sevs[0] > 20,
          y0: 0,
          fmt: v => v.toFixed(1) + ' h',
          foot: 'Only severities that are caught appear. The leftmost point is the '
            + 'floor at this tuning; anything below it is invisible.',
        }}]]
    : [];
  report.push({
    title: 'the floor, and what it costs to move it',
    note: floor === null
      ? 'Nothing in this severity range is caught at this tuning. That is a result '
        + 'rather than a failure when the fault moves every cell together - a '
        + 'contactor is shared across the 468 cells in series behind it, and a '
        + 'residual comparing a cell against its siblings is blind to it by design.'
      : 'The smallest severity caught, and how the latency above it behaves. A floor '
        + 'with a day of latency above it is a different claim from one with an hour, '
        + 'which is why the curve is here and not just its endpoint.',
    rows: [
      ['severities tried', String(sevs.length)],
      ['smallest caught', floor === null ? 'never'
        : (block.unit ? floor + unit : 'frozen')],
      ['caught', pts.length + ' of ' + sevs.length],
      ['false alarms here', alarms + ' of ' + peaks[di].length],
      ...curve,
    ],
  });

  // ---------------------------------------------------------------
  // What the tuning costs, independent of which fault is selected.
  const cost = D.drift_grid.map((g, i) => [g, falseAlarms(peaks, i, threshold)]);
  report.push({
    title: 'what this trip level costs when nothing is wrong',
    note: 'The same site with no fault injected at all, so this is a false alarm '
      + 'rate rather than cross-talk from the fault. The published default sits at '
      + 'a trip level of 20 with slack 2: everything from 100 down to 12 names the '
      + 'faulted channel and nothing else, so most of that range is free, and the '
      + 'cliff is below it rather than beside it.',
    rows: [
      ['channels', String(peaks[di].length)],
      ['tripped when healthy', alarms + ' of ' + peaks[di].length],
      ['worst healthy channel', Math.max(...peaks[di]).toFixed(1)],
      ['', '', {fig: 'curve', title: 'healthy channels tripped, against slack', height: 160,
        data: {
          series: [{pts: cost}],
          y0: 0,
          fmt: v => v.toFixed(0),
          foot: 'At this trip level, swept over the slack. Where this leaves zero is '
            + 'the only part of the range worth operating in.',
        }}]
    ],
  });

  return {summary, report};
}
