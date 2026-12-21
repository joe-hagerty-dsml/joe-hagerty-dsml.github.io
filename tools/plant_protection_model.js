// The protection engine, re-implemented for the browser.
//
// Every expression here is a port of plant.sku.protection and
// plant.interconnect.coordination. The port is checked against the library by
// tools/plant_protection_crosscheck.py, which runs both over the same grid and
// reports the worst relative difference; a port that is not checked is a
// second implementation of the physics rather than a view of the first.
//
// Nothing here is fitted or tuned. The curve constants are the published IEEE
// C37.112 and IEC 60255-151 values and the fuse coefficients come off the
// shipped SKU record.

export const CURVES = {
  moderately_inverse: { a: 0.0515, b: 0.114, p: 0.02, label: "moderately inverse" },
  very_inverse: { a: 19.61, b: 0.491, p: 2.0, label: "very inverse" },
  extremely_inverse: { a: 28.2, b: 0.1217, p: 2.0, label: "extremely inverse" },
};

export const CTI_RELAY_FUSE = 0.2;
export const CTI_RELAY_RELAY = 0.3;

// 100 K tin link, 15 kV class, as shipped in plant.sku.switching.
export const FUSE_100K = {
  label: "100 K lateral fuse",
  ratedA: 100.0,
  minMeltCoefficient: 38304237.15413342,
  minMeltExponent: 2.861,
  totalClearCoefficient: 61286779.44661347,
  totalClearExponent: 2.861,
};

// t = TD * (A / (M^p - 1) + B), M = I / pickup. Below pickup the relay does
// not operate at all, which is Infinity rather than a large number: a caller
// that plots a large number draws a curve where there is none.
export function relayTime(curve, pickupA, timeDial, currentA, minimumTimeS = 0.0) {
  const k = CURVES[curve];
  const m = currentA / pickupA;
  if (!(m > 1.0)) return Infinity;
  const t = timeDial * (k.a / (Math.pow(m, k.p) - 1.0) + k.b);
  return Math.max(t, minimumTimeS);
}

// t = C * I^-E, the two-curve fuse model. Minimum melt is when it starts to
// damage; total clear is when the arc is out. Coordinating against the wrong
// one is the classic fuse error.
export function fuseMinMelt(fuse, currentA) {
  return fuse.minMeltCoefficient * Math.pow(currentA, -fuse.minMeltExponent);
}
export function fuseTotalClear(fuse, currentA) {
  return fuse.totalClearCoefficient * Math.pow(currentA, -fuse.totalClearExponent);
}

// Source impedance behind the substation bus, from the utility's fault duty.
export function sourceOhm(voltageKv, faultMva) {
  return (voltageKv * voltageKv) / faultMva;
}

// An inverter is current-limited, so its contribution is its rated current
// times the converter limit and then it stops. This is the whole reason the
// technology and not the megawatts decides an interconnection screen.
export function inverterContributionKa(plantMw, voltageKv, limitPu) {
  const ratedKa = (plantMw * 1e6) / (Math.sqrt(3.0) * voltageKv * 1e3) / 1e3;
  return ratedKa * limitPu;
}

// The infeed divider, derived by nodal analysis at the plant bus:
//
//   I_relay = I_u0 - Ip * Z2 / (Zs + Z1 + Z2)
//   I_fault = I_u0 + Ip * (Zs + Z1) / (Zs + Z1 + Z2)
//
// The two satisfy Kirchhoff at the plant bus by construction. The reduction
// grows with the plant-to-fault impedance, which is the standard
// reach-reduction result and the opposite of what intuition suggests.
export function infeed(params) {
  const {
    voltageKv, faultMva, feederOhm, poiPositionPu, faultDistancePu,
    plantMw, limitPu, curve, pickupA, timeDial,
  } = params;

  const zSource = sourceOhm(voltageKv, faultMva);
  const zToPoi = feederOhm * poiPositionPu;
  const zPoiToFault = feederOhm * (faultDistancePu - poiPositionPu);
  const zTotal = zSource + zToPoi + zPoiToFault;

  const withoutPlantKa = voltageKv / (Math.sqrt(3.0) * zTotal);
  const plantKa = inverterContributionKa(plantMw, voltageKv, limitPu);
  const downstreamShare = zPoiToFault / zTotal;

  const relayKa = Math.max(0.0, withoutPlantKa - plantKa * downstreamShare);
  const totalKa = withoutPlantKa + plantKa * (1.0 - downstreamShare);

  const baselineS = relayTime(curve, pickupA, timeDial, withoutPlantKa * 1000.0);
  const relayS = relayTime(curve, pickupA, timeDial, relayKa * 1000.0);

  return {
    zSource, zTotal, withoutPlantKa, plantKa, relayKa, totalKa,
    downstreamShare, baselineS, relayS,
    extraS: relayS - baselineS,
    desensitization: withoutPlantKa > 0 ? 1.0 - relayKa / withoutPlantKa : 0.0,
    picksUp: Number.isFinite(relayS),
  };
}

// Fuse saving: the recloser must clear before the fuse starts to melt. Plant
// infeed raises the current through the fuse without raising what the recloser
// sees, which is exactly the direction that defeats the scheme.
//
// The baseline is evaluated too, because a scheme that was already broken
// before the plant arrived is not the plant's doing - and an early version of
// this calculation could not tell the two apart.
export function fuseSaving(fuse, lateralA, plantKa, recloserDelayS) {
  const throughFuseA = lateralA + plantKa * 1000.0;
  const meltWith = fuseMinMelt(fuse, throughFuseA);
  const meltWithout = fuseMinMelt(fuse, lateralA);
  const clear = recloserDelayS + CTI_RELAY_FUSE;
  return {
    throughFuseA, meltWith, meltWithout, clear,
    holdsWith: clear <= meltWith,
    holdsWithout: clear <= meltWithout,
    alreadyBroken: clear > meltWithout,
  };
}

// Where the fuse becomes faster than any recloser fast curve. Above this
// current the scheme cannot work, plant or no plant.
export function fuseSavingCrossoverA(fuse, recloserDelayS) {
  const t = recloserDelayS + CTI_RELAY_FUSE;
  return Math.pow(fuse.minMeltCoefficient / t, 1.0 / fuse.minMeltExponent);
}

// The two conventional screens a reader will want to check the plant against,
// so the page can show it passing them while the protection fails.
export function screens(params) {
  const { voltageKv, faultMva, plantMw, limitPu, peakLoadMw, faultFraction } = params;
  const utilityKa = faultMva / (Math.sqrt(3.0) * voltageKv);
  const plantKa = inverterContributionKa(plantMw, voltageKv, limitPu);
  return {
    penetration: {
      value: plantMw, limit: 0.15 * peakLoadMw,
      passed: plantMw <= 0.15 * peakLoadMw, units: "MW",
    },
    faultContribution: {
      value: plantKa, limit: faultFraction * utilityKa,
      passed: plantKa <= faultFraction * utilityKa, units: "kA",
      share: plantKa / (faultFraction * utilityKa),
    },
  };
}

export function logspace(lo, hi, n) {
  const a = Math.log10(lo), b = Math.log10(hi);
  return Array.from({ length: n }, (_, i) => Math.pow(10, a + ((b - a) * i) / (n - 1)));
}
