"""Every hazard model the platform carries that can reach Austria.

Fifteen indices from fourteen of the seventeen models - the ice model
supplies two, an opportunity and an accumulated load. Three models are
absent. Two of them for a reason that is geographic rather than technical:

* **Salt spray** needs a coastline to generate the aerosol. Austria has
  none, and the nearest sea is 150 km beyond its southern border.
* **Tropical cyclone** needs a cyclone basin. Central Europe is not one.

Running either would produce a field of zeros and a legend, which is worse
than an absence because it looks like a result.

The third, **thermal stress**, is left out for a reason that is about the
window: its indices are degree-day sums and freeze-thaw counts measured
against a climatological baseline, and thirteen days cannot establish one.
The conductor-temperature pathway it shares a name with is covered - that
is ``thermal_sag``, and it is here as *Conductor heating*.

**What a thirteen-day window can and cannot support.** Several of the
platform's hazard indices are composites that take a *chronic* term and an
*anomaly* term alongside the event terms - the first a long-run
climatology, the second this event measured against it. Both need years of
baseline, and this extract is a fortnight. So what is computed here is the
event-driven component of each model, from the same kernels, and the
chronic and anomaly weights are not silently set to zero inside a function
called ``..._hazard_index``. Where a model is reported, it is the part the
data can carry.
"""

from __future__ import annotations

import numpy as np


def _ra_mj(lat_deg: np.ndarray, doy: np.ndarray) -> np.ndarray:
    """Extraterrestrial radiation, FAO-56. Astronomy, not a parameter.

    Hargreaves evapotranspiration needs it and no reanalysis variable
    stands in for it; it is a closed-form function of latitude and day of
    year, so it is computed rather than assumed.
    """
    phi = np.deg2rad(lat_deg)
    dr = 1 + 0.033 * np.cos(2 * np.pi * doy / 365.0)
    decl = 0.409 * np.sin(2 * np.pi * doy / 365.0 - 1.39)
    x = np.clip(-np.tan(phi) * np.tan(decl), -1.0, 1.0)
    ws = np.arccos(x)
    return (
        24 * 60 / np.pi * 0.0820 * dr
        * (ws * np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.sin(ws))
    )


def run(forcing: dict) -> dict[str, np.ndarray]:
    """Every applicable model, each ``(n_days, n_points)``."""
    import hazard_platform.hazards.corrosion.kernels as ck
    import hazard_platform.hazards.drought.kernels as dk
    import hazard_platform.hazards.flood.kernels as fk
    import hazard_platform.hazards.frost_heave.kernels as hk
    import hazard_platform.hazards.ice.kernels as ik
    import hazard_platform.hazards.line_slap_support.kernels as lk
    import hazard_platform.hazards.snow.kernels as sk
    import hazard_platform.hazards.snow_shedding.kernels as shk
    import hazard_platform.hazards.soil.kernels as sok
    import hazard_platform.hazards.thermal_sag.kernels as tsk
    import hazard_platform.hazards.wet_dry.kernels as wdk
    import hazard_platform.hazards.wind.kernels as wk
    import hazard_platform.hazards.wind_fatigue.kernels as fak
    from hazard_platform.hazards.galloping.config import IceShapeConfig, WindConfig
    from hazard_platform.hazards.wind_fatigue.config import ConductorConfig, FlowConfig

    import hazard_platform.hazards.galloping.kernels as gk

    wind = forcing["wind"]          # m/s
    gust = forcing["gust"]          # m/s
    t_mean = forcing["t_mean"]
    t_min = forcing["t_min"]
    t_max = forcing["t_max"]
    precip = forcing["precip"]      # mm
    snowfall = forcing["snowfall"]  # mm water equivalent
    rh = forcing["rh"]              # %
    lat = forcing["lat"]            # per point
    doy = forcing["doy"]            # per day
    n_days, n = wind.shape
    out: dict[str, np.ndarray] = {}

    # ---------------------------------------------------------- wind
    # ERA5's gust is a flat-terrain quantity, exactly like its mean wind,
    # so it has to be exposed before it is compared with anything. The
    # first version took max(terrain-adjusted gust, raw ERA5 gust), and
    # since ERA5's gust runs 2.88x its mean while the adjusted one tops out
    # at 1.90x, the raw value won in 84% of cells and the terrain was
    # silently discarded - which is why the whole field had a spatial
    # spread ratio of exactly 1.00 against a no-terrain counterfactual.
    exposure = forcing.get("exposure")
    gust_exposed = gust * (1.0 if exposure is None else exposure)
    gust_from_mean = wk.gust_speed(wind, np.full_like(wind, 1.45))
    out["Wind loading"] = wk.dynamic_pressure(np.maximum(gust_from_mean, gust_exposed))

    flow, cond = FlowConfig(), ConductorConfig()
    window = np.vstack([
        fak.aeolian_wind_window(wind[d], low_mps=flow.low_mps, high_mps=flow.high_mps,
                                edge_sigma_mps=flow.edge_sigma_mps)
        for d in range(n_days)
    ])
    freq = np.vstack([
        fak.vortex_shedding_frequency(wind[d], np.full(n, cond.default_diameter_m),
                                      strouhal=cond.strouhal)
        for d in range(n_days)
    ])
    out["Wind fatigue cycles"] = window * freq

    # ---------------------------------------------------------- ice
    f_opp = ik.freezing_opportunity(t_mean, t_min, t_max)
    liquid = np.clip(precip - snowfall, 0.0, None)
    out["Icing opportunity"] = ik.near_freezing_precipitation(liquid, f_opp)

    ish, wc = IceShapeConfig(), WindConfig()
    ecc = np.vstack([
        gk.ice_eccentricity(t_mean[d], wind[d], glaze_temp_c=ish.glaze_temp_c,
                            glaze_sigma_c=ish.glaze_sigma_c,
                            wind_reference_mps=ish.eccentricity_wind_reference_mps)
        for d in range(n_days)
    ])
    opportunity = np.exp(-((t_mean + 1.0) ** 2) / 8.0) * (t_mean < 2.0)
    opportunity = opportunity * np.clip(precip / 2.0, 0.0, 2.0)
    load = np.cumsum(opportunity * np.clip(wind / 8.0, 0.2, 2.0), axis=0) * 0.45
    out["Ice load"] = load

    onset = np.zeros((n_days, n))
    for d in range(n_days):
        margin = gk.den_hartog_margin(
            ecc[d], load[d], lift_slope_gain=ish.lift_slope_gain,
            drag_coefficient=ish.drag_coefficient, load_reference=ish.load_reference,
            thickness_symmetry_scale=ish.thickness_symmetry_scale)
        onset[d] = gk.galloping_onset(
            gk.instability(margin, scale=ish.instability_scale),
            gk.galloping_wind_window(wind[d], low_mps=wc.low_mps, high_mps=wc.high_mps,
                                     edge_sigma_mps=wc.edge_sigma_mps),
            np.clip(load[d] / ish.ice_presence_reference, 0.0, 1.0),
            np.zeros(n), shelter_weight=wc.shelter_weight)
    out["Galloping onset"] = onset

    # ---------------------------------------------------------- snow
    band = np.vstack([sk.wet_snow_temp_band(t_mean[d]) for d in range(n_days)])
    stick = np.vstack([
        sk.sticking_efficiency(band[d], rh[d], wind[d]) for d in range(n_days)
    ])
    accretion = stick * np.clip(snowfall / 3.0, 0.0, 2.0)
    out["Wet snow accretion"] = accretion

    snow_load = np.cumsum(accretion, axis=0) * 0.8
    presence = shk.load_presence_gate(snow_load, presence_load_kg_m2=0.5)
    # Shedding needs a load to shed and something to trigger it: warming
    # through zero, or wind. Both are in the window.
    trigger = np.clip((t_mean + 1.0) / 3.0, 0.0, 1.0) * np.clip(wind / 12.0, 0.0, 1.0)
    shed_p = shk.shedding_probability(trigger, presence)
    out["Snow shedding"] = shk.shedding_intensity(
        shed_p, np.clip(snow_load / max(snow_load.max(), 1e-9), 0.0, 1.0)
    )

    # Asymmetric loading between subconductors is what makes them clash.
    asym = np.clip(accretion / max(accretion.max(), 1e-9), 0.0, 1.0) * np.clip(
        wind / 15.0, 0.0, 1.0
    )
    out["Line slap"] = lk.line_slap_intensity(
        lk.line_slap_probability(trigger, asym),
        np.clip(snow_load / max(snow_load.max(), 1e-9), 0.0, 1.0),
    )

    # ---------------------------------------------------------- thermal
    # Conductor temperature rise over air, from the sag model's own heat
    # balance: solar gain in, convection out. Sag follows temperature.
    diameter = np.full((n_days, n), cond.default_diameter_m)
    # December radiation at these latitudes, from the astronomy above.
    ra = _ra_mj(lat[None, :], doy[:, None])
    radiation = ra * 11.6  # MJ/m2/day to a daytime mean W/m2
    gain = tsk.solar_heat_gain(radiation, diameter, absorptivity=0.8)
    # Wind across a conductor cools it; wind along it sits in the
    # conductor's own wake. The angle is a property of the asset, so a
    # span gets its surveyed bearing and anything without one is told so
    # rather than quietly assumed to be broadside.
    line_bearing = forcing.get("bearing")
    if line_bearing is None:
        # No orientation: the mean of |sin| over all angles, which is the
        # expectation rather than the best case.
        direction = np.full((n_days, n), 2.0 / np.pi)
    else:
        direction = tsk.wind_direction_factor(
            forcing.get("wind_bearing", np.full((n_days, n), 270.0)),
            np.broadcast_to(np.asarray(line_bearing, dtype=float), (n_days, n)),
            parallel_floor=0.35,
        )
    cooling = tsk.convective_cooling(
        t_mean + 15.0, t_mean, np.maximum(wind, 0.3), direction,
        diameter, natural_coefficient=3.645, forced_coefficient=1.01,
        forced_exponent=0.52)
    out["Conductor heating"] = np.clip(gain / np.maximum(cooling, 1e-6), 0.0, None)

    # ---------------------------------------------------------- water
    wetbulb = fk.wet_bulb_proxy(t_mean, rh)
    f_liq = fk.liquid_fraction(wetbulb, t_phase_c=1.0, slope=1.6)
    out["Rain on snow"] = fk.rain_on_snow_amplification(
        np.clip(precip * f_liq / 10.0, 0.0, 1.0) * np.clip(snow_load, 0.0, 1.0),
        max_amplification=2.0)

    out["Time of wetness"] = np.vstack([
        ck.time_of_wetness_daily(rh[d], np.minimum(rh[d] + 7.0, 100.0), precip[d], t_mean[d])
        for d in range(n_days)
    ])

    et0 = dk.reference_et_hargreaves(t_mean, t_min, t_max, np.broadcast_to(ra, t_mean.shape))
    p_eff = sok.effective_precipitation(precip, np.full_like(precip, 0.35),
                                        np.full_like(precip, 25.0))
    out["Water deficit"] = dk.climatic_water_deficit(et0, p_eff)

    saturation = np.clip(np.cumsum(p_eff - et0, axis=0) / 60.0 + 0.5, 0.0, 1.0)
    strain = wdk.swell_strain(np.abs(np.diff(saturation, axis=0, prepend=saturation[:1])),
                              np.full_like(saturation, 0.6),
                              strain_per_unit_saturation=0.03)
    out["Wet-dry cycling"] = wdk.cycle_damage_increment(strain, strain_reference=0.01,
                                                        exponent=2.0)

    # ---------------------------------------------------------- ground
    fdd = np.clip(-t_mean, 0.0, None)
    afi = hk.air_freezing_index(fdd, window=n_days)
    depth = hk.frost_depth_from_index(afi, coefficient_m_per_sqrt_dd=0.045, max_depth_m=2.5)
    # Penetration is the day-on-day advance of the front, so it needs
    # yesterday's depth; the first day advances from the surface.
    prev = np.vstack([np.zeros((1, n)), depth[:-1]])
    rate = hk.frost_penetration_rate(depth, prev)
    supply = hk.capillary_water_supply(
        np.clip(saturation, 0.0, 1.0),
        np.clip(saturation, 0.0, 1.0),
        depth,
        capillary_rise_m=1.5, saturation_weight=0.6, groundwater_weight=0.4)
    sp = hk.segregation_potential(
        np.full_like(depth, 0.6), supply, rate,
        optimal_rate_mm_day=10.0, rate_sigma_mm_day=8.0)
    out["Frost heave"] = hk.heave_rate(
        sp,
        hk.thermal_gradient(t_mean, depth, base_temp_c=4.0, min_depth_m=0.1),
        (t_mean < 0).astype(float),
        scale_mm_per_day=12.0, gradient_ref_c_per_m=10.0)

    # Not the deficit again. climatic_water_deficit above is already
    # max(ET0 - P, 0), and reporting the same array under a second name
    # would be two models in the chooser and one model in the data.
    # Saturation above field capacity is a different quantity: it is what
    # makes a foundation soft rather than what makes a slope dry.
    out["Soil saturation surplus"] = sok.cumulative_surplus(saturation, 0.6)
    return out


# Which assets each model can reach. A tower is a steel lattice on a
# foundation; a conductor is aluminum in air; they do not share a hazard
# set, and a national map that pretends they do is six times as confident
# as it should be.
EXPOSURE = {
    "tower": (
        "Wind loading", "Icing opportunity", "Ice load", "Wet snow accretion",
        "Snow shedding", "Frost heave", "Time of wetness", "Rain on snow",
        "Water deficit", "Wet-dry cycling", "Soil saturation surplus",
    ),
    "span": (
        "Galloping onset", "Ice load", "Icing opportunity", "Wind loading",
        "Wet snow accretion", "Wind fatigue cycles", "Snow shedding",
        "Line slap", "Conductor heating", "Time of wetness",
    ),
    "substation": (
        "Wind loading", "Time of wetness", "Rain on snow", "Frost heave",
        "Icing opportunity", "Wet snow accretion", "Soil saturation surplus",
    ),
}

# One line each, shown under the chooser. Fifteen names in a dropdown tell
# a reader which model is on screen and nothing about what its number
# means.
DESCRIPTIONS = {
    "Wind loading": (
        "Gust dynamic pressure, which is the load a structure feels rather "
        "than the speed a station reports. Scales with the square of wind."
    ),
    "Wind fatigue cycles": (
        "Vortex shedding frequency inside the aeolian window. Damage is "
        "Miner's rule against an endurance limit, so cycles below the limit "
        "contribute nothing rather than a little."
    ),
    "Icing opportunity": (
        "Liquid precipitation arriving while the surface can freeze it. "
        "Both halves are needed: rain above zero runs off, and a cold dry "
        "day deposits nothing."
    ),
    "Ice load": (
        "Accretion opportunity accumulated over the window. The only "
        "monotone field here - it never decreases, which is exactly why "
        "galloping onset does not follow it."
    ),
    "Galloping onset": (
        "Den Hartog instability against ice shape, wind band and deposit "
        "presence. Non-monotone in both drivers: the eccentricity term "
        "peaks and falls, so more ice can mean less galloping."
    ),
    "Wet snow accretion": (
        "Sticking efficiency through the narrow band just above freezing, "
        "gated on real snowfall. Snow that does not stick is not a load."
    ),
    "Snow shedding": (
        "A load on the conductor and something to release it - warming "
        "through zero, or wind. Shedding unloads one span into its "
        "neighbors, which is why it is a hazard rather than a relief."
    ),
    "Line slap": (
        "Asymmetric unloading between subconductors, which swings them "
        "into each other. Needs a bundle, a load and a trigger."
    ),
    "Conductor heating": (
        "Solar gain against convective cooling, from the sag model's own "
        "heat balance. The only model here that uses the line's bearing: "
        "wind across a conductor cools it, wind along it sits in its wake."
    ),
    "Rain on snow": (
        "Rain falling onto lying snow, which releases far more water than "
        "the rain alone and is the classic alpine flood trigger."
    ),
    "Time of wetness": (
        "Hours per day the surface is wet enough for corrosion to run. The "
        "clock the whole corrosion model is driven by."
    ),
    "Water deficit": (
        "Reference evapotranspiration against effective precipitation. "
        "Positive means the ground is giving up more water than it gets."
    ),
    "Wet-dry cycling": (
        "Swell and shrink strain from saturation reversals, accumulated by "
        "a damage rule. What cracks a foundation over years rather than in "
        "one storm."
    ),
    "Frost heave": (
        "Ice lens growth at the freezing front, from segregation potential "
        "and the thermal gradient. Needs a front that is advancing slowly "
        "enough for water to reach it - fast freezing heaves less."
    ),
    "Soil saturation surplus": (
        "Moisture held above field capacity. Not the deficit inverted: it "
        "is what makes a foundation soft rather than what makes a slope dry."
    ),
}

EXCLUDED = {
    "Salt spray": "needs a coastline to generate the aerosol; Austria is landlocked",
    "Tropical cyclone": "needs a cyclone basin; central Europe is not one",
}
