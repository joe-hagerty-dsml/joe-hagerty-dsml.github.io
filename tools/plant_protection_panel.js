// The panel's compute entry point. Reads the protection engine above it in
// the bundle and turns one plant into the thing the interconnection screens
// never ask: what does it do to the protection that was already there.

function platCompute(ctx, params) {
  const voltageKv = 12.47;
  const faultMva = 150.0;
  const peakLoadMw = 8.0;

  const plantMw = params.plantMw;
  const poiPositionPu = params.position / 100;
  const feederOhm = params.feederOhm;
  const pickupA = params.pickupA;
  const timeDial = params.timeDial;
  const curveKeys = ["moderately_inverse", "very_inverse", "extremely_inverse"];
  const curve = curveKeys[Math.round(params.curve)];
  const lateralA = params.lateralA;
  const limitPu = 1.2;

  const r = infeed({
    voltageKv, faultMva, feederOhm, poiPositionPu, faultDistancePu: 1.0,
    plantMw, limitPu, curve, pickupA, timeDial,
  });

  const sc = screens({
    voltageKv, faultMva, plantMw, limitPu, peakLoadMw, faultFraction: 0.1,
  });
  const fs = fuseSaving(FUSE_100K, lateralA, r.plantKa, 0.05);
  const crossover = fuseSavingCrossoverA(FUSE_100K, 0.05);

  const summary = [
    ["relay sees", r.relayKa.toFixed(3) + " kA"],
    ["fault is", r.totalKa.toFixed(3) + " kA"],
    ["extra clearing time",
      r.picksUp ? (r.extraS * 1000).toFixed(0) + " ms" : "relay never operates"],
    ["conventional screens",
      (sc.penetration.passed ? 1 : 0) + (sc.faultContribution.passed ? 1 : 0) + " of 2 pass"],
  ];

  const report = [];

  // ---------------------------------------------------------------
  // The screens first, because the whole point is that they pass.
  report.push({
    title: "the screens the utility actually runs",
    note:
      "Both are a fraction of something the circuit already has, so they scale "
      + "with the plant and notice nothing else. A plant can sit far inside both "
      + "and still break the feeder, which is what the rest of this panel is about.",
    rows: [
      ["penetration vs peak load",
        plantMw.toFixed(1) + " MW against " + sc.penetration.limit.toFixed(1)
        + " MW  " + (sc.penetration.passed ? "pass" : "FAIL")],
      ["fault contribution",
        sc.faultContribution.value.toFixed(3) + " kA against "
        + sc.faultContribution.limit.toFixed(3) + " kA  "
        + (sc.faultContribution.passed ? "pass" : "FAIL")],
      ["and that is",
        (100 * sc.faultContribution.share).toFixed(0)
        + "% of the fault-contribution threshold"],
    ],
  });

  // ---------------------------------------------------------------
  // The time-current curves, which is where the effect is visible.
  const currents = logspace(pickupA * 1.02, 20000, 160);
  const relayPts = [];
  for (const i of currents) {
    const t = relayTime(curve, pickupA, timeDial, i);
    if (Number.isFinite(t) && t < 100) relayPts.push([i, t]);
  }
  const meltPts = [];
  const clearPts = [];
  for (const i of logspace(100, 20000, 160)) {
    const m = fuseMinMelt(FUSE_100K, i);
    const c = fuseTotalClear(FUSE_100K, i);
    if (m < 100) meltPts.push([i, m]);
    if (c < 100) clearPts.push([i, c]);
  }

  const marks = [
    { x: r.relayKa * 1000, label: "relay sees" },
    { x: r.totalKa * 1000, label: "fault" },
  ];

  report.push({
    title: "where the relay lands on its own curve",
    note:
      "The relay's curve has not moved. What moved is the current it measures, "
      + "and the two marks are how far apart the fault and the measurement now "
      + "are. The same fractional reduction costs far more time near pickup than "
      + "high on the curve, which is why this is reported in milliseconds rather "
      + "than as a current ratio.",
    rows: [
      ["curve", CURVES[curve].label + ", TD " + timeDial.toFixed(1)],
      ["without the plant",
        Number.isFinite(r.baselineS) ? r.baselineS.toFixed(3) + " s" : "no pickup"],
      ["with the plant",
        r.picksUp ? r.relayS.toFixed(3) + " s" : "below pickup — never operates"],
      ["desensitization", (100 * r.desensitization).toFixed(1) + "%"],
      ["", "", {
        fig: "curve", title: "time-current", height: 210, logx: true, logy: true,
        data: {
          series: [
            { name: "utility relay", pts: relayPts },
            { name: "fuse minimum melt", pts: meltPts, color: "rgb(214,69,38)" },
            { name: "fuse total clear", pts: clearPts, color: "rgb(155,142,196)" },
          ],
          xlab: "current (A)", ylab: "operating time (s)",
          marks,
          foot:
            "Both axes are logarithmic, which is how a coordination study is "
            + "plotted and the reason an inverse-time curve looks straight.",
        },
      }],
    ],
  });

  // ---------------------------------------------------------------
  // Position is the counter-intuitive one, so it gets its own sweep.
  const sweep = [];
  for (let p = 2; p <= 95; p += 1) {
    const s = infeed({
      voltageKv, faultMva, feederOhm, poiPositionPu: p / 100,
      faultDistancePu: 1.0, plantMw, limitPu, curve, pickupA, timeDial,
    });
    if (Number.isFinite(s.extraS)) sweep.push([p, s.extraS * 1000]);
  }

  report.push({
    title: "why moving the plant closer to the fault helps",
    note:
      "The reduction in relay current scales with the plant-to-fault impedance, "
      + "so a plant sitting at the fault feeds it locally and the relay never "
      + "notices. That is the standard reach-reduction result and it is the "
      + "opposite of what intuition suggests, which is why it is drawn rather "
      + "than asserted.",
    rows: [
      ["plant at", (100 * poiPositionPu).toFixed(0) + "% of the feeder"],
      ["", "", {
        fig: "curve", title: "extra clearing time by position", height: 180,
        data: {
          series: [{ name: "extra time", pts: sweep }],
          xlab: "plant position along the feeder (%)", ylab: "extra time (ms)",
          marks: [{ x: 100 * poiPositionPu, label: "this plant" }],
        },
      }],
    ],
  });

  // ---------------------------------------------------------------
  // Fuse saving: where a plant far below every screen still bites.
  const fuseRows = [
    ["lateral fault, no plant", lateralA.toFixed(0) + " A"],
    ["through the fuse, with it", fs.throughFuseA.toFixed(0) + " A"],
    ["fuse melts in",
      (fs.meltWith * 1000).toFixed(0) + " ms, against a "
      + (fs.clear * 1000).toFixed(0) + " ms recloser fast curve plus margin"],
    ["crossover current", crossover.toFixed(0) + " A"],
  ];
  let fuseNote;
  if (fs.alreadyBroken) {
    fuseNote =
      "This scheme is already broken at this current without the plant: the fuse "
      + "melts in " + (fs.meltWithout * 1000).toFixed(0) + " ms and no recloser "
      + "fast curve beats it. Every fuse-saving scheme has a crossover above "
      + "which the fuse wins, this study point is above it, and the plant is not "
      + "the cause. Lower the lateral current below " + crossover.toFixed(0)
      + " A to see the case where it is.";
  } else if (!fs.holdsWith) {
    fuseNote =
      "The scheme held without the plant and does not hold with it. A temporary "
      + "fault the recloser would have cleared now melts the fuse, so a momentary "
      + "outage becomes a truck roll — caused by a plant that passes every screen "
      + "above. The scheme turns on a few tens of amperes at a crossover rather "
      + "than on the circuit's fault duty, which is why it takes so little.";
  } else {
    fuseNote =
      "The scheme still holds. It is closest to failing just below the crossover "
      + "current, so raise the lateral fault toward " + crossover.toFixed(0)
      + " A, or raise the plant, to find the edge.";
  }

  report.push({
    title: fs.holdsWith
      ? "fuse saving still works"
      : (fs.alreadyBroken ? "fuse saving was already broken" : "fuse saving is gone"),
    note: fuseNote,
    rows: fuseRows,
  });

  return { summary, report };
}
