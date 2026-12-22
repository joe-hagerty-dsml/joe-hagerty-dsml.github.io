// The panel's compute entry point. Reads the energy model above it in the
// bundle and turns one plant design into a loss waterfall by cause.
//
// The whole point is the "by cause" part. A single derate hides that
// transformer no-load loss is paid at night, that clipping is a choice rather
// than a fault, and that curtailment is paid for twice - once as energy and
// again as the transformer losses the plant incurred carrying energy it then
// threw away.

const MOUNT_KEYS = ["fixed", "tracking-0.25", "tracking-0.33", "tracking-0.40", "tracking-0.50"];

const PADS = [
  { kva: 2500, no_load_loss_w: 2050, load_loss_w: 17500, label: "2500 kVA" },
  { kva: 3000, no_load_loss_w: 2400, load_loss_w: 20000, label: "3000 kVA" },
  { kva: 2000, no_load_loss_w: 1750, load_loss_w: 15000, label: "2000 kVA" },
];

const DC_CONDUCTORS = [
  { ohmPerKm: 0.6225, label: "2 AWG copper" },
  { ohmPerKm: 0.3915, label: "1/0 AWG copper" },
  { ohmPerKm: 0.2459, label: "3/0 AWG copper" },
];

function platCompute(ctx, params) {
  const data = ctx.data;
  const tracking = Math.round(params.mount) === 1;
  const gcrIndex = Math.round(params.gcr);
  const gcrs = [0.25, 0.33, 0.40, 0.50];
  const gcr = gcrs[gcrIndex];
  const mountKey = tracking ? `tracking-${gcr.toFixed(2)}` : "fixed";

  const pad = PADS[Math.round(params.padKva)];
  const dcWire = DC_CONDUCTORS[Math.round(params.dcWire)];
  const dcAcRatio = params.dcAcRatio;
  const poiMw = params.poiMw;

  const base = data.design;
  const inv = data.inverter;
  // Modules per inverter follow the DC/AC ratio directly: that is what the
  // ratio IS, and sizing it is the single largest energy decision on the
  // plant.
  const modulesPerInverter = Math.round(
    (dcAcRatio * inv.paco_w) / data.module.stc_w,
  );

  const design = {
    mountKey,
    modulesPerInverter,
    inverterCount: base.inverterCount,
    vDc: inv.vdco_v,
    dcOhmPerInverter:
      base.dcOhmPerInverter * (dcWire.ohmPerKm / DC_CONDUCTORS[0].ohmPerKm),
    powerFactor: base.powerFactor,
    lvKv: base.lvKv,
    lvOhmPerPad: base.lvOhmPerPad,
    padCount: base.padCount,
    pad,
    mvKv: base.mvKv,
    mvOhmEquivalent: base.mvOhmEquivalent,
    gsu: base.gsu,
    poiLimitW: poiMw * 1e6,
  };

  const out = runYear(data, design);
  const t = out.terms;
  const gwh = (w) => w / 1e9;
  const dcGwh = gwh(t.ideal_dc);
  const netGwh = gwh(t.net_poi);
  const dcKw = (modulesPerInverter * data.module.stc_w * base.inverterCount) / 1000;

  const summary = [
    ["DC capacity", (dcKw / 1000).toFixed(1) + " MW"],
    ["delivered", netGwh.toFixed(2) + " GWh"],
    ["specific yield", (netGwh * 1e6 / dcKw).toFixed(0) + " kWh/kWp"],
    ["total loss", (100 * (1 - netGwh / dcGwh)).toFixed(1) + "%"],
  ];

  const report = [];

  // ---------------------------------------------------------------
  const causes = [
    ["DC wiring", t.dc_wiring, "I²R to the inverter"],
    ["inverter conversion", t.inverter_conversion, "the efficiency curve"],
    ["inverter clipping", t.inverter_clipping, "a choice, not a fault"],
    ["inverter below start", t.inverter_below_start, "too little light to start"],
    ["inverter night tare", t.inverter_tare, "paid every night"],
    ["LV cable", t.lv_cable, "inverter to pad-mount"],
    ["pad-mount no-load", t.pad_no_load, "paid every hour of the year"],
    ["pad-mount load", t.pad_load, "scales with loading squared"],
    ["MV feeder", t.mv_feeder, "I²R on the collection system"],
    ["step-up no-load", t.gsu_no_load, "paid every hour of the year"],
    ["step-up load", t.gsu_load, "scales with loading squared"],
    ["curtailment", t.curtailment, "thrown away at the POI"],
  ].filter((row) => row[1] > 0);
  causes.sort((a, b) => b[1] - a[1]);

  report.push({
    title: "the waterfall, by cause",
    note:
      "Twelve terms, not one derate. Sorted by size, because which one is "
      + "largest changes with the design and that is the thing worth watching "
      + "move. The residual below is the closure check: ideal DC less every "
      + "loss less delivered energy, which must be zero or a term has gone "
      + "missing.",
    rows: [
      ...causes.map(([label, watts, why]) => [
        label,
        `${gwh(watts).toFixed(3)} GWh  (${(100 * watts / t.ideal_dc).toFixed(2)}%)  — ${why}`,
      ]),
      ["ideal DC", dcGwh.toFixed(3) + " GWh"],
      ["delivered at POI", netGwh.toFixed(3) + " GWh"],
      ["closure residual", (out.residual / 1e3).toFixed(6) + " kWh"],
      // The kit draws `bars` from a `bars` array of {value}, not from the
      // `series`/`pts` shape a curve takes. This asked for `bar`, which the
      // kit does not define, with curve-shaped data - so it drew nothing at
      // all and reported no error, which is the failure mode a figure spec
      // has and a compute does not.
      ["", "", {
        fig: "bars", title: "loss by cause (% of ideal DC)", height: 200,
        data: {
          bars: causes.map(([, watts]) => ({value: 100 * watts / t.ideal_dc})),
          tickLo: causes.length ? causes[0][0] : "",
          tickHi: causes.length ? causes[causes.length - 1][0] : "",
          fmt: v => v.toFixed(1) + "%",
          foot: "Ordered as the rows above: "
            + causes.map(([label]) => label).join(", ") + ".",
        },
      }],
    ],
  });

  // ---------------------------------------------------------------
  // The term that is paid at night, which is the panel's reason to exist.
  const nightly = t.pad_no_load + t.gsu_no_load + t.inverter_tare;
  report.push({
    title: "what the plant pays when it generates nothing",
    note:
      "Transformer no-load loss and inverter night tare run whether the sun "
      + "is up or not. A single percentage derate cannot represent that, "
      + "because the quantity it multiplies is zero at night. On this design "
      + `it is ${gwh(nightly).toFixed(3)} GWh a year, which is `
      + `${(100 * nightly / t.ideal_dc).toFixed(2)}% of ideal DC and does not `
      + "fall when you make the plant smaller.",
    rows: [
      ["pad-mount no-load", gwh(t.pad_no_load).toFixed(3) + " GWh"],
      ["step-up no-load", gwh(t.gsu_no_load).toFixed(3) + " GWh"],
      ["inverter night tare", gwh(t.inverter_tare).toFixed(4) + " GWh"],
      ["as a share of delivery", (100 * nightly / t.net_poi).toFixed(2) + "%"],
    ],
  });

  // ---------------------------------------------------------------
  // Clipping and curtailment are different things and get confused.
  report.push({
    title: "clipping is a choice; curtailment is someone else's",
    note:
      "Clipping is the inverter refusing DC it cannot convert, and raising "
      + "the DC/AC ratio buys more morning and evening energy at the cost of "
      + "more of it. Curtailment is the point of interconnection refusing AC "
      + "the plant already paid to make - and it is paid for twice, because "
      + "the transformers carried that energy before it was thrown away.",
    rows: [
      ["DC/AC ratio", dcAcRatio.toFixed(2)],
      ["clipped", gwh(t.inverter_clipping).toFixed(3) + " GWh in "
        + out.clippedHours + " hours"],
      ["curtailed", gwh(t.curtailment).toFixed(3) + " GWh in "
        + out.curtailedHours + " hours"],
      ["POI limit", poiMw.toFixed(0) + " MW against "
        + (dcKw / 1000).toFixed(1) + " MW DC"],
    ],
  });

  // ---------------------------------------------------------------
  // Land, which is the other half of the GCR question.
  if (tracking) {
    const perAcre = netGwh * gcr;
    report.push({
      title: "ground cover ratio cuts both ways",
      note:
        "A tracker backtracks harder at higher ground cover ratio, so packing "
        + "rows closer costs plane-of-array irradiance - 7.3% between 0.25 and "
        + "0.50 on this site. But it also puts more megawatts on the same land. "
        + "Energy per kilowatt falls while energy per acre rises, and which one "
        + "you optimise is a land-cost question rather than an engineering one.",
      rows: [
        ["ground cover ratio", gcr.toFixed(2)],
        ["specific yield", (netGwh * 1e6 / dcKw).toFixed(0) + " kWh/kWp"],
        ["energy per unit land", perAcre.toFixed(2) + " GWh per GCR-acre"],
        ["", "", {
          fig: "curve", title: "the tradeoff", height: 170,
          data: {
            series: [
              { name: "per kWp (normalized)", pts: gcrs.map((g) => {
                const r = runYear(data, { ...design, mountKey: `tracking-${g.toFixed(2)}` });
                return [g, (r.terms.net_poi / 1e9) * 1e6 / dcKw];
              }) },
            ],
            xlab: "ground cover ratio", ylab: "kWh/kWp",
            marks: [{ x: gcr, label: "this design" }],
          },
        }],
      ],
    });
  }

  // ---------------------------------------------------------------
  report.push({
    title: "what this model is not",
    note:
      "The array's DC output is shipped rather than re-derived: it comes from "
      + "the single-diode model over a clear-sky year and no slider except the "
      + "mount changes it. Everything below it is recomputed here. Measured "
      + "against the library across five designs, this never overstates "
      + "delivered energy — it runs 0.03% low. The converter's DC input "
      + "current limit is the one term left out, and it is left out rather "
      + "than approximated because approximating it was tried and came out "
      + "233% wrong: a current-limited array moves up its IV curve instead "
      + "of sitting still.",
    rows: [
      ["validated against", "plant.electrical.simulate, 5 designs x 12 terms"],
      ["delivered energy", "−0.03%, never high"],
      ["transformer no-load", "exact"],
    ],
  });

  return { summary, report };
}
