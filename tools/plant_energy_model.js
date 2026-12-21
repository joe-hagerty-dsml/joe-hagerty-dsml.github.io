// The plant energy model, re-implemented for the browser.
//
// A port of the downstream half of plant.electrical.simulate: everything from
// the array's DC output to the point of interconnection. The DC series itself
// is shipped rather than re-derived, because it comes from the single-diode
// model over a weather year and no slider except the mount changes it.
//
// Checked against the library by tools/plant_energy_crosscheck.py over a grid
// of designs. A port that is not checked is a second model rather than a view
// of the first.

export const HOURS = 8760;

// --- the Sandia inverter -------------------------------------------------
//
// Pac = (Paco/(A-B) - C(A-B))(Pdc - B) + C(Pdc - B)^2, with A, B and C
// voltage-corrected about Vdco.
//
// The night-tare threshold is the UNCORRECTED Pso, not the corrected B. The
// correction can go negative inside the MPPT window - it does for 8 of the
// 2,343 CEC inverters - and thresholding on a negative B makes Pdc = 0 fail
// the test, so the polynomial runs and the model reports watts of AC from
// zero DC. That was a real bug in the library, found by its pvlib
// cross-check, and this port inherits the fix rather than the bug.
export function sandiaUnclipped(inv, pDc, vDc) {
  const vRef = vDc - inv.vdco_v;
  const a = inv.pdco_w * (1.0 + inv.c1 * vRef);
  const b = inv.pso_w * (1.0 + inv.c2 * vRef);
  const c = inv.c0 * (1.0 + inv.c3 * vRef);
  const d = pDc - b;
  return (inv.paco_w / (a - b) - c * (a - b)) * d + c * d * d;
}

export function inverterAc(inv, pDc, vDc) {
  if (pDc < inv.pso_w) return { ac: -inv.pnt_w, clipped: 0, belowStart: pDc > 0 };
  const unclipped = sandiaUnclipped(inv, pDc, vDc);
  const ac = Math.min(unclipped, inv.paco_w);
  return { ac, clipped: Math.max(unclipped - inv.paco_w, 0), belowStart: false };
}

// --- passive elements ----------------------------------------------------
//
// A transformer's no-load loss runs whether the plant generates or not; its
// load loss scales with the square of loading. Separating them is the whole
// reason this panel exists, because a single "transformer derate" hides a
// term that is paid at night.
export function transformerLoss(xfmr, apparentVa) {
  const loading = apparentVa / (xfmr.kva * 1000.0);
  return {
    noLoad: xfmr.no_load_loss_w,
    load: xfmr.load_loss_w * loading * loading,
  };
}

// I squared R, with the conductor's resistance at operating temperature and
// however many parallel sets are run.
export function conductorLoss(ohmPerKm, lengthM, currentA, sets) {
  const perSet = currentA / sets;
  const resistance = (ohmPerKm * lengthM) / 1000.0;
  return 3.0 * perSet * perSet * resistance * sets;
}

export function currentFromPower(watts, voltsLL, powerFactor) {
  if (voltsLL <= 0) return 0;
  return watts / (Math.sqrt(3.0) * voltsLL * powerFactor);
}

// --- the waterfall -------------------------------------------------------
//
// Every term is kept separately and the sum is checked against the
// difference between ideal DC and net POI. A waterfall that does not close
// is a waterfall with a term missing, and the one thing worse than a missing
// term is a missing term folded into "other".
export function runYear(data, design) {
  const mount = data.mounts[design.mountKey];
  const dcPerModule = mount.dc_w_per_module;
  const inv = data.inverter;
  const n = design.inverterCount;
  const vDc = design.vDc;

  const terms = {
    ideal_dc: 0, dc_wiring: 0, inverter_conversion: 0, inverter_clipping: 0,
    inverter_below_start: 0, inverter_tare: 0, lv_cable: 0,
    pad_no_load: 0, pad_load: 0, mv_feeder: 0,
    gsu_no_load: 0, gsu_load: 0, curtailment: 0, net_poi: 0,
  };

  let clippedHours = 0;
  let curtailedHours = 0;

  for (let h = 0; h < dcPerModule.length; h += 1) {
    const perInverterDc = dcPerModule[h] * design.modulesPerInverter;
    terms.ideal_dc += perInverterDc * n;

    // DC collection. dcOhmPerInverter is the block-terminal equivalent: the
    // parallel string home runs plus the combiner run that carries the whole
    // block. Using a single string's resistance against the whole block's
    // current - which this model did first - overstates the loss by the
    // square of the string count.
    const dcCurrent = perInverterDc / Math.max(vDc, 1.0);
    // Capped at what is actually there. In the first and last lit hour of a
    // day the computed I squared R can exceed the DC available, and crediting
    // the uncapped figure to the loss term while clamping the throughput at
    // zero loses 45 kWh a year - small, and the closure check finds it
    // anyway, which is the argument for having one.
    const dcLoss = Math.min(
      dcCurrent * dcCurrent * design.dcOhmPerInverter, perInverterDc,
    );
    const dcAtInverter = perInverterDc - dcLoss;
    terms.dc_wiring += dcLoss * n;

    // NOT MODELLED: the converter's DC input current limit.
    //
    // It is worth 1.1% of ideal DC on this plant and is the single reason
    // this model overstates delivered energy by 0.23%. It is left out
    // deliberately rather than approximated, because approximating it was
    // tried and was worse: clamping DC power at idc_max x Vdco overstates
    // the loss by 233%, since a current-limited array does not sit still -
    // it moves UP its IV curve to a higher voltage, so the power recovered
    // is Vhigher x Imax rather than Vmpp x Imax. Getting that right needs
    // the IV curve at every hour, which is exactly the expensive thing this
    // model ships a result for instead of re-deriving.
    //
    // So the gap is measured, bounded and reported rather than papered over
    // with a factor. See tools/plant_energy_crosscheck.py.

    // Conversion.
    let ac = 0.0;
    const out = inverterAc(inv, dcAtInverter, vDc);
    if (out.ac < 0) {
      // Night tare is both a loss and a draw: the inverter's own supply
      // comes from the grid. Counting it as a loss without also taking it
      // out at the point of interconnection left the waterfall 1.6 MWh
      // short, which is the kind of error a closure check exists to find
      // and nothing else would have.
      terms.inverter_tare += -out.ac * n;
      ac = out.ac * n;
      // Below the starting power the inverter draws its tare AND throws
      // away whatever DC was there. Both, not either: an earlier version
      // branched on the tare first and never reached the below-start term,
      // so the DC present in the first and last lit minutes of each day
      // vanished from the books entirely. 45 kWh a year, found by the
      // closure residual and by nothing else.
      terms.inverter_below_start += dcAtInverter * n;
    } else {
      terms.inverter_clipping += out.clipped * n;
      terms.inverter_conversion += (dcAtInverter - out.clipped - out.ac) * n;
      if (out.clipped > 0) clippedHours += 1;
      ac = out.ac * n;
    }

    // Everything below here runs at NIGHT TOO. An earlier version of this
    // loop skipped straight to the next hour once the inverters were off,
    // which silently halved the transformer no-load loss over a year - the
    // exact term this panel exists to show is paid whether the plant
    // generates or not.
    const lvCurrent = currentFromPower(
      ac / design.padCount, design.lvKv * 1000.0, design.powerFactor,
    );
    const lvLoss =
      3.0 * lvCurrent * lvCurrent * design.lvOhmPerPad * design.padCount;
    ac -= lvLoss;
    terms.lv_cable += lvLoss;

    const padLoss = transformerLoss(
      design.pad, ac / design.padCount / design.powerFactor,
    );
    terms.pad_no_load += padLoss.noLoad * design.padCount;
    terms.pad_load += padLoss.load * design.padCount;
    ac -= (padLoss.noLoad + padLoss.load) * design.padCount;

    // One equivalent resistance against the whole plant current, which
    // reproduces the per-segment answer exactly on a radial feeder.
    const mvCurrent = currentFromPower(
      Math.abs(ac), design.mvKv * 1000.0, design.powerFactor,
    );
    const mvLoss = 3.0 * mvCurrent * mvCurrent * design.mvOhmEquivalent;
    ac -= mvLoss;
    terms.mv_feeder += mvLoss;

    const gsuLoss = transformerLoss(
      design.gsu, Math.abs(ac) / design.powerFactor,
    );
    terms.gsu_no_load += gsuLoss.noLoad;
    terms.gsu_load += gsuLoss.load;
    ac -= gsuLoss.noLoad + gsuLoss.load;

    if (ac > design.poiLimitW) {
      terms.curtailment += ac - design.poiLimitW;
      ac = design.poiLimitW;
      curtailedHours += 1;
    }
    // Deliberately NOT clamped at zero. At night the plant draws its own
    // transformer losses from the grid, so net power at the point of
    // interconnection is negative, and clamping it would lose that energy -
    // which showed up immediately as a waterfall that did not close by
    // 111 MWh a year. A plant that pays for its no-load loss has to pay for
    // it from somewhere.
    terms.net_poi += ac;
  }

  const losses =
    terms.dc_wiring + terms.inverter_below_start + terms.inverter_conversion + terms.inverter_clipping
    + terms.inverter_tare + terms.lv_cable
    + terms.pad_no_load + terms.pad_load + terms.mv_feeder
    + terms.gsu_no_load + terms.gsu_load + terms.curtailment;

  return {
    terms,
    clippedHours,
    curtailedHours,
    residual: terms.ideal_dc - losses - terms.net_poi,
  };
}
