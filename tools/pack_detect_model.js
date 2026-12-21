// pack's detector, re-implemented so the page can run without a server.
//
// The statistic is a two-sided CUSUM over a cross-sectionally standardized
// residual. filt computes it in a plain sequential loop because no vectorized
// form exists, which makes it one of the few things that ports to JavaScript
// exactly rather than approximately - the arithmetic below is the same
// arithmetic, in the same order, on the same float64.
//
// tools/pack_explorer_crosscheck.py measures the agreement against pack
// across all forty-four runs.

// First index at or after `burnIn` where the statistic crosses `threshold`.
// Trips inside the burn-in are the baseline being established rather than a
// fault, and pack discards them the same way.
function cusumFirstTrip(z, threshold, drift, burnIn) {
  let pos = 0, neg = 0;
  for (let i = 0; i < z.length; i++) {
    pos = Math.max(0, pos + z[i] - drift);
    neg = Math.min(0, neg + z[i] + drift);
    if (pos > threshold || neg < -threshold) {
      if (i >= burnIn) return i;
      pos = 0; neg = 0;
    }
  }
  return -1;
}

// The statistic itself, for drawing. Signed: positive excursions above,
// negative below, so a fault that pulls a cell down is visibly different
// from one that pushes it up rather than both appearing as a rise.
function cusumTrace(z, threshold, drift) {
  let pos = 0, neg = 0;
  const out = new Float64Array(z.length);
  for (let i = 0; i < z.length; i++) {
    pos = Math.max(0, pos + z[i] - drift);
    neg = Math.min(0, neg + z[i] + drift);
    out[i] = pos > -neg ? pos : neg;
    if (pos > threshold || neg < -threshold) { pos = 0; neg = 0; }
  }
  return out;
}

// Largest excursion before any reset. This is what decides whether a given
// trip level is ever crossed, which is why the healthy channels ship as peaks
// rather than as series.
function cusumPeak(z, drift) {
  let pos = 0, neg = 0, peak = 0;
  for (let i = 0; i < z.length; i++) {
    pos = Math.max(0, pos + z[i] - drift);
    neg = Math.min(0, neg + z[i] + drift);
    if (pos > peak) peak = pos;
    if (-neg > peak) peak = -neg;
  }
  return peak;
}

// Nearest slack on the shipped grid, and its index. The grid is fine enough
// that the control feels continuous; snapping is reported rather than hidden
// so a reader can tell the figure is not interpolating a simulation.
function snapDrift(grid, want) {
  let best = 0;
  for (let i = 1; i < grid.length; i++) {
    if (Math.abs(grid[i] - want) < Math.abs(grid[best] - want)) best = i;
  }
  return best;
}

// How many of the ninety channels this tuning trips when nothing is wrong.
function falseAlarms(peaks, driftIdx, threshold) {
  const row = peaks[driftIdx];
  let n = 0;
  for (let i = 0; i < row.length; i++) if (row[i] > threshold) n++;
  return n;
}
