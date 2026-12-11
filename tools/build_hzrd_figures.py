"""Generate the hzrd figures by calling the shipped physics.

Run with the hzrd checkout's interpreter, which has the package installed:

    ~/Documents/repos/hzrd/.venv/bin/python tools/build_hzrd_figures.py

Nothing here reimplements a hazard model. Every curve comes from the kernel
the pipeline calls, with the parameters from that hazard's own config
defaults, so a figure cannot drift from the behavior it illustrates without
the physics changing underneath it. The few panels that plot measured
results rather than computed ones carry the measurement in the code beside
them and say so in the caption.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["svg.hashsalt"] = "jh-hzrd"

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "assets" / "fig" / "hzrd"

THEME = {
    "light": {"surface": "#fcfcfb", "ink": "#0b0b0b", "ink2": "#52514e", "grid": "#e1e0d9",
              "s1": "#2a78d6", "s2": "#eb6834", "s3": "#1baf7a", "s4": "#9b8ec4"},
    "dark": {"surface": "#1a1a19", "ink": "#ffffff", "ink2": "#c3c2b7", "grid": "#2c2c2a",
             "s1": "#3987e5", "s2": "#d95926", "s3": "#199e70", "s4": "#9085e9"},
}


def styled(mode, figsize=(7.4, 4.0), nrows=1, ncols=1, **kw):
    t = THEME[mode]
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, facecolor=t["surface"], **kw)
    for ax in np.atleast_1d(axes).ravel():
        ax.set_facecolor(t["surface"])
        ax.grid(True, color=t["grid"], linewidth=0.8, alpha=0.9)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(t["grid"])
        ax.tick_params(colors=t["ink2"], labelsize=9, length=3)
        ax.xaxis.label.set_color(t["ink2"])
        ax.yaxis.label.set_color(t["ink2"])
    return fig, axes, t


def save(fig, name, mode):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(OUT / f"{name}-{mode}.svg", format="svg", metadata={"Date": None})
    plt.close(fig)


def title(ax, text, t, size=11):
    ax.set_title(text, color=t["ink"], fontsize=size, loc="left", pad=9)


def legend(ax, t, **kw):
    leg = ax.legend(frameon=False, fontsize=9, **kw)
    for txt in leg.get_texts():
        txt.set_color(t["ink2"])


A = np.asarray


# ---------------------------------------------------------------------------
# 1. Galloping: the hazard is not monotone in ice load
# ---------------------------------------------------------------------------
def fig_galloping(mode):
    import hazard_platform.hazards.galloping.kernels as k
    from hazard_platform.hazards.galloping.config import IceShapeConfig

    c = IceShapeConfig()
    load = np.linspace(0.0, 8.0, 500)
    # Glaze at -1 C against rime at -12 C, both at the eccentricity wind
    # reference, so only deposit shape differs between the two curves.
    fig, axes, t = styled(mode, figsize=(7.8, 4.2), ncols=2)
    left, right = axes

    for temp, shade, label in ((-1.0, t["s2"], "glaze, −1 °C"), (-12.0, t["s1"], "rime, −12 °C")):
        ecc = k.ice_eccentricity(
            A([temp] * load.size), A([c.eccentricity_wind_reference_mps] * load.size),
            glaze_temp_c=c.glaze_temp_c, glaze_sigma_c=c.glaze_sigma_c,
            wind_reference_mps=c.eccentricity_wind_reference_mps,
        )
        margin = k.den_hartog_margin(
            ecc, load, lift_slope_gain=c.lift_slope_gain, drag_coefficient=c.drag_coefficient,
            load_reference=c.load_reference, thickness_symmetry_scale=c.thickness_symmetry_scale,
        )
        unstable = k.instability(margin, scale=c.instability_scale)
        left.plot(load, margin, color=shade, linewidth=2.2, label=label)
        right.plot(load, unstable, color=shade, linewidth=2.2, label=label)

    left.axhline(0.0, color=t["ink"], linewidth=1.0, linestyle="--")
    left.annotate("unstable below here", xy=(5.6, 0.0), xytext=(0, -16),
                  textcoords="offset points", color=t["ink2"], fontsize=8.5)
    peak = c.thickness_symmetry_scale
    for ax in (left, right):
        ax.axvline(peak, color=t["ink2"], linewidth=1.1, linestyle=":")
        ax.set_xlabel("ice load (index)")
    left.set_ylabel("Den Hartog margin")
    right.set_ylabel("aerodynamic instability")
    title(left, "Margin turns back up past W = 2", t)
    title(right, "so a heavier load is safer", t)
    legend(left, t, loc="lower right")
    save(fig, "galloping-nonmonotone", mode)


# ---------------------------------------------------------------------------
# 2. Wind fatigue: damage lives in a narrow band and gales do nothing
# ---------------------------------------------------------------------------
def fig_wind_fatigue(mode):
    import hazard_platform.hazards.wind_fatigue.kernels as k
    from hazard_platform.hazards.wind_fatigue.config import ConductorConfig, FlowConfig

    flow, cond = FlowConfig(), ConductorConfig()
    wind = np.linspace(0.0, 25.0, 600)
    window = k.aeolian_wind_window(
        wind, low_mps=flow.low_mps, high_mps=flow.high_mps,
        edge_sigma_mps=flow.edge_sigma_mps,
    )
    fig, axes, t = styled(mode, figsize=(7.8, 4.2), ncols=2)
    left, right = axes

    left.plot(wind, window, color=t["s1"], linewidth=2.4, label="aeolian window")
    for ti, shade, label in ((0.08, t["s3"], "smooth, TI 0.08"), (0.22, t["s2"], "rough, TI 0.22")):
        supp = k.turbulence_suppression(
            A([ti] * wind.size), reference_ti=flow.reference_ti, exponent=flow.ti_exponent,
        )
        left.plot(wind, window * supp, color=shade, linewidth=2.0, linestyle="--",
                  label=f"× suppression, {label}")
    left.set_xlabel("wind speed (m/s)")
    left.set_ylabel("excitation (0–1)")
    title(left, "Damage band, and what terrain does to it", t)
    legend(left, t, loc="upper right")

    # Cycles actually delivered: shedding frequency times the excitation that
    # survives the window. Raw frequency rises forever and means nothing on
    # its own; this is the quantity Miner accumulates against.
    freq = k.vortex_shedding_frequency(
        wind, A([cond.default_diameter_m] * wind.size), strouhal=cond.strouhal
    )
    right.plot(wind, freq, color=t["ink2"], linewidth=1.4, linestyle=":",
               label="shedding frequency")
    for ti, shade, label in ((0.08, t["s3"], "smooth"), (0.22, t["s2"], "rough")):
        supp = k.turbulence_suppression(
            A([ti] * wind.size), reference_ti=flow.reference_ti, exponent=flow.ti_exponent,
        )
        right.plot(wind, freq * window * supp, color=shade, linewidth=2.2,
                   label=f"damaging cycles, {label}")
    right.set_xlabel("wind speed (m/s)")
    right.set_ylabel("cycles per second")
    title(right, f"Only this slice does damage ({cond.default_diameter_m * 1000:.0f} mm)", t)
    legend(right, t, loc="upper right")
    save(fig, "wind-fatigue-band", mode)


# ---------------------------------------------------------------------------
# 3. Thermal sag: wind is protective, and the exponent is why
# ---------------------------------------------------------------------------
def fig_thermal_sag(mode):
    import hazard_platform.hazards.thermal_sag.kernels as k
    from hazard_platform.hazards.thermal_sag.config import (
        ConductorConfig,
        GeometryConfig,
        HeatBalanceConfig,
    )

    hb, cond, geom = HeatBalanceConfig(), ConductorConfig(), GeometryConfig()
    wind = np.linspace(0.05, 12.0, 400)
    n = wind.size
    fig, axes, t = styled(mode, figsize=(7.8, 4.2), ncols=2)
    left, right = axes

    for amps, shade, label in ((400.0, t["s1"], "400 A"), (800.0, t["s2"], "800 A")):
        out = k.conductor_temperature(
            A([35.0] * n), wind, A([1.0] * n), A([1000.0] * n), A([amps] * n),
            A([cond.default_diameter_m] * n),
            natural_coefficient=hb.natural_coefficient, forced_coefficient=hb.forced_coefficient,
            forced_exponent=hb.forced_exponent, emissivity=hb.emissivity,
            absorptivity=hb.absorptivity,
            resistance_ohm_per_m_at_20c=cond.resistance_ohm_per_m_at_20c,
            temperature_coefficient=cond.resistance_temperature_coefficient,
            iterations=hb.solve_iterations, relaxation=hb.solve_relaxation,
            max_rise_c=hb.max_rise_c,
        )
        tc = out["temperature_c"] if isinstance(out, dict) else out
        left.plot(wind, tc, color=shade, linewidth=2.2, label=f"{label}, 35 °C air, 1000 W/m²")
        elong = k.thermal_elongation(
            tc, reference_temp_c=cond.reference_temp_c,
            expansion_coefficient_per_c=cond.expansion_coefficient_per_c,
        )
        sag = k.sag_from_temperature(
            A([geom.default_span_m] * n), elong,
            reference_sag_fraction=geom.reference_sag_fraction,
        )
        right.plot(wind, sag, color=shade, linewidth=2.2, label=label)

    left.set_xlabel("wind speed (m/s)")
    left.set_ylabel("conductor temperature (°C)")
    title(left, "Cooling is steepest near calm", t)
    legend(left, t, loc="upper right")
    right.set_xlabel("wind speed (m/s)")
    right.set_ylabel("sag (m)")
    title(right, f"and sag follows, {geom.default_span_m:.0f} m span", t)
    legend(right, t, loc="upper right")
    save(fig, "thermal-sag-cooling", mode)


# ---------------------------------------------------------------------------
# 4. Salt spray: the shipped decay length against the observed one
# ---------------------------------------------------------------------------
def fig_salt_spray(mode):
    import hazard_platform.hazards.salt_spray.kernels as k
    from hazard_platform.hazards.salt_spray.config import GenerationConfig, TransportConfig

    gen, tr = GenerationConfig(), TransportConfig()
    dist = np.linspace(0.0, 250.0, 600)
    n = dist.size
    wind = A([8.0] * n)
    source = k.whitecap_fraction(
        wind, coefficient=gen.whitecap_coefficient, exponent=gen.whitecap_exponent,
        threshold_mps=gen.whitecap_threshold_mps,
    )

    fig, ax, t = styled(mode, figsize=(7.4, 4.3))
    # The two settings that matter: what shipped, and what the NADP wet
    # chloride comparison calibrated it to.
    for base, shade, label, style in (
        (2.0, t["s2"], "shipped, base 2.0 km", "-"),
        (45.0, t["s1"], "calibrated, base 45.0 km", "-"),
    ):
        decay = k.transport_decay_length_km(
            wind, base_length_km=base, wind_reference_mps=tr.wind_reference_mps
        )
        conc = k.airborne_concentration(
            source, dist, decay, A([0.0] * n), shelter_weight=tr.shelter_weight
        )
        ax.semilogy(dist, np.maximum(conc / conc[0], 1e-14), color=shade,
                    linewidth=2.3, linestyle=style, label=f"{label}  (e-fold {decay[0]:.1f} km)")
    # Observed: NADP wet chloride over 180 New England cells, log-fit r = 0.84.
    observed = np.exp(-dist / 84.4)
    ax.semilogy(dist, observed, color=t["ink2"], linewidth=2.0, linestyle="--",
                label="observed, 84.4 km (NADP, r = 0.84)")
    ax.set_ylim(1e-14, 2)
    ax.set_xlabel("distance inland (km)")
    ax.set_ylabel("chloride, relative to the coast")
    title(ax, "A gradient wrong by ten orders of magnitude (at 8 m/s)", t)
    legend(ax, t, loc="lower left")
    save(fig, "salt-spray-decay", mode)


# ---------------------------------------------------------------------------
# 5. Ice: the model is about deposit shape, not accumulated mass
# ---------------------------------------------------------------------------
def fig_ice_shape(mode):
    import hazard_platform.hazards.galloping.kernels as k
    from hazard_platform.hazards.galloping.config import IceShapeConfig

    c = IceShapeConfig()
    temp = np.linspace(-25.0, 5.0, 500)
    fig, ax, t = styled(mode, figsize=(7.4, 4.1))
    for wind, shade in ((2.0, t["s3"]), (5.0, t["s1"]), (12.0, t["s2"])):
        ecc = k.ice_eccentricity(
            temp, A([wind] * temp.size),
            glaze_temp_c=c.glaze_temp_c, glaze_sigma_c=c.glaze_sigma_c,
            wind_reference_mps=c.eccentricity_wind_reference_mps,
        )
        ax.plot(temp, ecc, color=shade, linewidth=2.2, label=f"{wind:.0f} m/s")
    ax.axvline(c.glaze_temp_c, color=t["ink2"], linewidth=1.1, linestyle=":")
    ax.annotate(f"glaze regime, {c.glaze_temp_c:.0f} °C", xy=(c.glaze_temp_c, 0.1),
                xytext=(-108, 0), textcoords="offset points", color=t["ink2"], fontsize=9)
    ax.set_xlabel("air temperature (°C)")
    ax.set_ylabel("deposit eccentricity")
    title(ax, "Eccentric ice forms in a narrow window just below freezing", t)
    legend(ax, t, loc="upper left")
    save(fig, "ice-deposit-shape", mode)


# ---------------------------------------------------------------------------
# 6-8. Measured results. These three plot outcomes rather than physics; the
# numbers are transcribed from the validation runs recorded in the repository
# and are reproduced in the captions so they can be checked against it.
# ---------------------------------------------------------------------------

# AUC against NOAA Storm Events county-days, USGS NWIS gauge exceedance and
# NADP wet chloride. Blank best-input means no single-input rival was run.
VALIDATION = [
    ("flood", 0.834, 0.630, "precipitation"),
    ("thermal, heat", 0.912, None, ""),
    ("thermal, cold", 0.796, None, ""),
    ("wind", 0.822, 0.931, "wind_speed_max"),
    ("soil", 0.719, 0.895, "precipitation"),
    ("snow", 0.707, 0.916, "cold_and_wet"),
    ("frost heave", 0.362, None, ""),
]


def fig_validation(mode):
    fig, ax, t = styled(mode, figsize=(7.6, 4.4))
    y = np.arange(len(VALIDATION))
    idx = [v[1] for v in VALIDATION]
    colors = [t["s3"] if v > 0.8 else t["s2"] if v >= 0.5 else t["s4"] for v in idx]
    ax.barh(y, idx, height=0.52, color=colors, linewidth=0)
    for i, (name, auc, rival, rlabel) in enumerate(VALIDATION):
        ax.annotate(f"{auc:.3f}", xy=(auc, i), xytext=(5, 0), textcoords="offset points",
                    va="center", color=t["ink2"], fontsize=8.5)
        if rival is not None:
            ax.plot([rival], [i], marker="D", markersize=6, color=t["ink"],
                    markeredgecolor=t["surface"], markeredgewidth=1.1, zorder=5)
            # Label past whichever of bar or diamond sits further right, so it
            # never lands on top of the bar it is being compared with.
            ax.annotate(rlabel, xy=(max(auc, rival), i), xytext=(42, 0),
                        textcoords="offset points", va="center",
                        color=t["ink2"], fontsize=8)
    ax.axvline(0.5, color=t["ink"], linewidth=1.2, linestyle="--")
    ax.text(0.5, 1.004, "chance", transform=ax.get_xaxis_transform(),
            ha="center", va="bottom", color=t["ink2"], fontsize=8.5)
    ax.set_yticks(y)
    ax.set_yticklabels([v[0] for v in VALIDATION], fontsize=9)
    ax.invert_yaxis()
    ax.grid(False, axis="y")
    ax.set_xlim(0, 1.34)
    ax.set_xlabel("AUC against observed outcomes")
    title(ax, "Nine of sixteen scored. Diamonds are the best single input.", t)
    save(fig, "hazard-validation", mode)


def fig_flood_lag(mode):
    # Skill decays with lag exactly as routing should, over 346 USGS gauges.
    lag = np.array([0, 1, 2, 3])
    auc = np.array([0.834, 0.829, 0.734, 0.680])
    fig, ax, t = styled(mode, figsize=(7.2, 3.9))
    ax.plot(lag, auc, color=t["s1"], linewidth=2.4, marker="o", markersize=7,
            label="flood index")
    ax.axhline(0.630, color=t["s2"], linewidth=1.6, linestyle="--",
               label="precipitation at lag 0 (0.630)")
    ax.axhline(0.812, color=t["ink2"], linewidth=1.4, linestyle=":",
               label="7-day antecedent baseline (0.812)")
    for x, v in zip(lag, auc, strict=True):
        ax.annotate(f"{v:.3f}", xy=(x, v), xytext=(0, 9), textcoords="offset points",
                    ha="center", color=t["ink2"], fontsize=8.5)
    ax.set_xticks(lag)
    ax.set_ylim(0.58, 0.90)
    ax.set_xlabel("lag (days)")
    ax.set_ylabel("AUC, 346 gauges")
    title(ax, "Flood skill decays with lag, which is what routing should do", t)
    legend(ax, t, loc="lower left")
    save(fig, "flood-lag-decay", mode)


def fig_thermal_asymmetry(mode):
    # Controlled -25 to +40 C sweep of the composite, before and after the
    # two-sided correction. AUC from NOAA Storm Events over 95 counties.
    temp = np.array([-25.0, 7.5, 40.0])
    shipped = np.array([0.237, 0.349, 0.749])
    fig, axes, t = styled(mode, figsize=(7.8, 4.0), ncols=2)
    left, right = axes

    left.plot(temp, shipped, color=t["s2"], linewidth=2.4, marker="o", markersize=7,
              label="as shipped")
    for x, v in zip(temp, shipped, strict=True):
        left.annotate(f"{v:.3f}", xy=(x, v), xytext=(0, 9), textcoords="offset points",
                      ha="center", color=t["ink2"], fontsize=8.5)
    left.set_xlabel("air temperature (°C)")
    left.set_ylabel("thermal hazard index")
    title(left, "Extreme cold scored as the safest weather", t)
    legend(left, t, loc="upper left")

    labels = ["Excessive\nHeat", "Extreme Cold /\nWind Chill"]
    x = np.arange(2)
    before = [0.925, 0.118]
    after = [0.912, 0.796]
    right.bar(x - 0.19, before, width=0.36, color=t["s2"], linewidth=0, label="as shipped")
    right.bar(x + 0.19, after, width=0.36, color=t["s3"], linewidth=0, label="two-sided")
    for xi, v in list(zip(x - 0.19, before, strict=True)) + list(zip(x + 0.19, after, strict=True)):
        right.annotate(f"{v:.3f}", xy=(xi, v), xytext=(0, 4), textcoords="offset points",
                       ha="center", color=t["ink2"], fontsize=8.5)
    right.axhline(0.5, color=t["ink"], linewidth=1.1, linestyle="--")
    right.set_xticks(x)
    right.set_xticklabels(labels, fontsize=8.5)
    right.grid(False, axis="x")
    right.set_ylim(0, 1.05)
    right.set_ylabel("AUC, 95 counties")
    title(right, "Cold recovers, heat costs 0.013", t)
    legend(right, t, loc="upper center")
    save(fig, "thermal-asymmetry", mode)


# ---------------------------------------------------------------------------
# 9. Wind: terrain differences get squared on the way to a load
# ---------------------------------------------------------------------------
def fig_wind_loading(mode):
    import hazard_platform.hazards.wind.kernels as k

    wind = np.linspace(0.0, 35.0, 500)
    # Roughness lengths for open water, grassland and suburban terrain.
    classes = [(0.0002, t_key := "s1", "open water, z0 0.0002"),
               (0.03, "s3", "open grass, z0 0.03"),
               (0.5, "s2", "suburban, z0 0.5")]
    del t_key
    fig, axes, t = styled(mode, figsize=(7.8, 4.2), ncols=2)
    left, right = axes

    for z0, shade, label in classes:
        fe = k.roughness_factor(A([z0]))
        v = k.terrain_adjusted_speed(wind, np.full(wind.size, float(fe[0])))
        gust = k.gust_speed(v, np.full(wind.size, 1.4))
        q = k.dynamic_pressure(gust)
        left.plot(wind, v, color=t[shade], linewidth=2.2, label=f"{label} (×{float(fe[0]):.2f})")
        right.plot(wind, q / 1000.0, color=t[shade], linewidth=2.2, label=label)

    left.plot(wind, wind, color=t["ink2"], linewidth=1.2, linestyle=":", label="as measured")
    left.set_xlabel("measured wind at 10 m (m/s)")
    left.set_ylabel("terrain-adjusted speed (m/s)")
    title(left, "Roughness moves the speed by tens of percent", t)
    legend(left, t, loc="upper left")
    right.set_xlabel("measured wind at 10 m (m/s)")
    right.set_ylabel("gust dynamic pressure (kPa)")
    title(right, "and the load, which goes as the square", t)
    legend(right, t, loc="upper left")
    save(fig, "wind-loading", mode)


# ---------------------------------------------------------------------------
# 10. Wet snow: adhesion lives in a band and so does the hazard
# ---------------------------------------------------------------------------
def fig_wet_snow(mode):
    import hazard_platform.hazards.snow.kernels as k

    temp = np.linspace(-8.0, 8.0, 500)
    fig, axes, t = styled(mode, figsize=(7.8, 4.2), ncols=2)
    left, right = axes

    band = k.wet_snow_temp_band(temp)
    left.plot(temp, band, color=t["ink2"], linewidth=1.6, linestyle=":",
              label="band alone, before humidity")
    for rh, shade, label in ((95.0, t["s1"], "RH 95%"), (75.0, t["s3"], "RH 75%"),
                             (55.0, t["s2"], "RH 55%")):
        eff = k.sticking_efficiency(band, np.full(temp.size, rh), np.full(temp.size, 4.0))
        left.plot(temp, eff, color=shade, linewidth=2.2, label=label)
    left.axvline(0.0, color=t["ink"], linewidth=1.0, linestyle="--")
    left.set_xlabel("air temperature (°C)")
    left.set_ylabel("sticking efficiency")
    title(left, "Snow adheres just above freezing, not below", t)
    legend(left, t, loc="upper left")

    wind = np.linspace(0.0, 24.0, 400)
    peak_band = k.wet_snow_temp_band(A([1.0] * wind.size))
    for rh, shade, label in ((95.0, t["s1"], "RH 95%"), (75.0, t["s3"], "RH 75%")):
        eff = k.sticking_efficiency(peak_band, np.full(wind.size, rh), wind)
        right.plot(wind, eff, color=shade, linewidth=2.2, label=label)
    right.axvline(4.0, color=t["ink2"], linewidth=1.1, linestyle=":")
    right.annotate("optimal 4 m/s", xy=(4.0, 0.05), xytext=(8, 0),
                   textcoords="offset points", color=t["ink2"], fontsize=9)
    right.set_xlabel("wind speed (m/s)")
    right.set_ylabel("sticking efficiency")
    title(right, "Wind helps, then strips the load off", t)
    legend(right, t, loc="upper right")
    save(fig, "wet-snow-band", mode)


# ---------------------------------------------------------------------------
# 11. Tropical cyclone: category is a bin, damage is a fourth power
# ---------------------------------------------------------------------------
def fig_cyclone_damage(mode):
    import hazard_platform.hazards.tropical_cyclone.kernels as k
    from hazard_platform.hazards.tropical_cyclone.config import (
        TropicalCycloneHazardModelConfig,
    )

    cfg = TropicalCycloneHazardModelConfig().wind
    wind = np.linspace(15.0, 80.0, 600)
    dmg = k.damage_potential(wind, reference_mps=cfg.damage_reference_mps,
                             exponent=cfg.damage_exponent)
    cat = k.saffir_simpson_category(wind)

    fig, axes, t = styled(mode, figsize=(7.9, 4.2), ncols=2)
    left, right = axes
    left.plot(wind, cat, color=t["s1"], linewidth=2.4, drawstyle="steps-post",
              label="Saffir-Simpson category")
    left.set_xlabel("1-minute sustained wind (m/s)")
    left.set_ylabel("category")
    title(left, "What the public number does", t)
    legend(left, t, loc="upper left")

    right.plot(wind, dmg, color=t["s2"], linewidth=2.4,
               label=f"damage potential, exponent {cfg.damage_exponent:.0f}")
    for c in (1, 2, 3, 4, 5):
        edge = wind[np.argmax(cat >= c)] if (cat >= c).any() else None
        if edge:
            right.axvline(edge, color=t["grid"], linewidth=1.0)
            right.annotate(f"cat {c}", xy=(edge, 0), xytext=(3, 4),
                           textcoords="offset points", color=t["ink2"], fontsize=8)
    right.set_xlabel("1-minute sustained wind (m/s)")
    right.set_ylabel(f"damage potential (1 at {cfg.damage_reference_mps:.0f} m/s)")
    title(right, "What the structure actually sees", t)
    legend(right, t, loc="upper left")
    save(fig, "cyclone-damage", mode)


# ---------------------------------------------------------------------------
# 12. Corrosion: the clock is time of wetness, not rainfall
# ---------------------------------------------------------------------------
def fig_corrosion_wetness(mode):
    import hazard_platform.hazards.corrosion.kernels as k

    rh = np.linspace(40.0, 100.0, 500)
    zeros = np.zeros(rh.size)
    fig, axes, t = styled(mode, figsize=(7.9, 4.2), ncols=2)
    left, right = axes

    for temp, shade, label in ((15.0, t["s1"], "15 °C"), (-3.0, t["s3"], "−3 °C, frozen")):
        tow = k.time_of_wetness_daily(rh, np.minimum(rh + 8.0, 100.0), zeros,
                                      np.full(rh.size, temp))
        left.plot(rh, tow, color=shade, linewidth=2.2, label=label)
    left.axvline(80.0, color=t["ink2"], linewidth=1.1, linestyle=":")
    left.annotate("RH 80%, the wet threshold", xy=(80.0, 0.08), xytext=(-150, 0),
                  textcoords="offset points", color=t["ink2"], fontsize=9)
    left.set_xlabel("mean relative humidity (%)")
    left.set_ylabel("time of wetness (fraction of day)")
    title(left, "Wetness switches on at a threshold", t)
    legend(left, t, loc="upper left")

    temp = np.linspace(-15.0, 45.0, 500)
    f = k.temperature_factor(temp)
    right.plot(temp, f, color=t["s2"], linewidth=2.4)
    right.axvline(25.0, color=t["ink2"], linewidth=1.1, linestyle=":")
    right.annotate("reference 25 °C", xy=(25.0, float(f.min())), xytext=(6, 10),
                   textcoords="offset points", color=t["ink2"], fontsize=9)
    right.set_xlabel("air temperature (°C)")
    right.set_ylabel("rate multiplier")
    title(right, "and the rate is Arrhenius in temperature", t)
    save(fig, "corrosion-wetness", mode)

# ---------------------------------------------------------------------------
# 13. Frost heave: lensing needs a freezing rate, not just cold
# ---------------------------------------------------------------------------
def fig_frost_heave(mode):
    import hazard_platform.hazards.frost_heave.kernels as k
    from hazard_platform.hazards.frost_heave.config import FrostDepthConfig, SegregationConfig

    seg, fd = SegregationConfig(), FrostDepthConfig()
    fig, axes, t = styled(mode, figsize=(7.9, 4.2), ncols=2)
    left, right = axes

    rate = np.linspace(0.0, 40.0, 500)
    for sus, shade, label in ((1.0, t["s1"], "silt, highly susceptible"),
                              (0.35, t["s3"], "mixed soil")):
        sp = k.segregation_potential(
            A([sus] * rate.size), A([0.9] * rate.size), rate,
            optimal_rate_mm_day=seg.optimal_rate_mm_day,
            rate_sigma_mm_day=seg.rate_sigma_mm_day,
        )
        left.plot(rate, sp, color=shade, linewidth=2.2, label=label)
    left.axvline(seg.optimal_rate_mm_day, color=t["ink2"], linewidth=1.1, linestyle=":")
    left.annotate(f"optimal {seg.optimal_rate_mm_day:.0f} mm/day", xy=(seg.optimal_rate_mm_day, 0.03),
                  xytext=(8, 0), textcoords="offset points", color=t["ink2"], fontsize=9)
    left.set_xlabel("frost penetration rate (mm/day)")
    left.set_ylabel("segregation potential")
    title(left, "Freeze too fast and no ice lens forms", t)
    legend(left, t, loc="upper right")

    afi = np.linspace(0.0, 1200.0, 500)
    depth = k.frost_depth_from_index(
        afi, coefficient_m_per_sqrt_dd=fd.coefficient_m_per_sqrt_dd,
        max_depth_m=fd.max_depth_m,
    )
    right.plot(afi, depth, color=t["s2"], linewidth=2.4, label="bare ground")
    # Snow damps the index that reaches the soil; the pipeline applies this
    # damping before the depth law, so the same winter buries less frost.
    for damp, shade, label in ((0.45, t["s1"], "≈100 mm snow"),
                               (0.85, t["s3"], "deep snow, max damping")):
        right.plot(afi, k.frost_depth_from_index(
            afi * (1.0 - damp), coefficient_m_per_sqrt_dd=fd.coefficient_m_per_sqrt_dd,
            max_depth_m=fd.max_depth_m), color=shade, linewidth=2.0, linestyle="--",
            label=label)
    right.set_xlabel("air freezing index (degree-days)")
    right.set_ylabel("equilibrium frost depth (m)")
    title(right, "and snow insulates the ground", t)
    legend(right, t, loc="upper left")
    save(fig, "frost-heave-optimum", mode)


# ---------------------------------------------------------------------------
# 14. Wet-dry cycling: amplitude, not average wetness
# ---------------------------------------------------------------------------
def fig_wet_dry(mode):
    import hazard_platform.hazards.wet_dry.kernels as k
    from hazard_platform.hazards.wet_dry.config import DamageConfig, SusceptibilityConfig

    dmg, sus_cfg = DamageConfig(), SusceptibilityConfig()
    sus = k.shrink_swell_susceptibility(
        A([0.35]), clay_threshold=sus_cfg.clay_threshold, clay_scale=sus_cfg.clay_scale
    )
    rng = np.random.default_rng(3)
    n = 220
    day = np.arange(n)
    # One season with a few deep dry-downs, one with constant damp weather.
    deep = 0.55 + 0.38 * np.sin(2 * np.pi * day / 70) + rng.normal(0, 0.02, n)
    damp = 0.62 + 0.06 * np.sin(2 * np.pi * day / 9) + rng.normal(0, 0.02, n)

    fig, axes, t = styled(mode, figsize=(8.2, 4.3), ncols=2)
    left, right = axes
    for series, shade, label in ((np.clip(deep, 0, 1), t["s2"], "few deep cycles"),
                                 (np.clip(damp, 0, 1), t["s1"], "many shallow cycles")):
        left.plot(day, series, color=shade, linewidth=1.8, label=label)
        # Deadband turning points, then damage per half-cycle range.
        state = {"last_turning_point": A([series[0]]), "running_extreme": A([series[0]]),
                 "direction": A([0.0])}
        total, curve = 0.0, []
        for v in series:
            out = k.turning_point_step(A([v]), deadband=0.05, **state)
            state = {kk: out[kk] for kk in ("last_turning_point", "running_extreme", "direction")}
            rng_half = float(out.get("half_cycle_range", A([0.0]))[0])
            if rng_half > 0:
                strain = k.swell_strain(
                    A([rng_half]), sus,
                    strain_per_unit_saturation=dmg.strain_per_unit_saturation)
                total += float(k.cycle_damage_increment(
                    strain, strain_reference=dmg.strain_reference, exponent=dmg.exponent)[0])
            curve.append(total)
        right.plot(day, curve, color=shade, linewidth=2.2, label=f"{label}  ({total:.1f})")

    left.set_xlabel("day"); left.set_ylabel("soil saturation")
    title(left, "Two seasons with almost the same mean", t)
    legend(left, t, loc="lower right")
    right.set_xlabel("day"); right.set_ylabel("cumulative damage")
    title(right, f"Damage goes as amplitude to the {dmg.exponent:.1f}", t)
    legend(right, t, loc="upper left")
    save(fig, "wet-dry-damage", mode)


# ---------------------------------------------------------------------------
# 15. Shedding and slap: gated products, and why slap needs a neighbour
# ---------------------------------------------------------------------------
def fig_shedding_slap(mode):
    import hazard_platform.hazards.line_slap_support.kernels as lk
    import hazard_platform.hazards.snow_shedding.kernels as sk
    from hazard_platform.hazards.snow_shedding.config import SheddingProbabilityConfig

    cfg = SheddingProbabilityConfig()
    load = np.linspace(0.0, 6.0, 500)
    fig, axes, t = styled(mode, figsize=(7.9, 4.2), ncols=2)
    left, right = axes

    gate = sk.load_presence_gate(load, presence_load_kg_m2=cfg.presence_load_kg_m2)
    left.plot(load, gate, color=t["ink2"], linewidth=1.6, linestyle=":", label="load present")
    for trigger, shade, label in ((0.9, t["s2"], "strong release trigger"),
                                  (0.35, t["s1"], "weak trigger")):
        left.plot(load, sk.shedding_probability(A([trigger] * load.size), gate),
                  color=shade, linewidth=2.2, label=label)
    left.set_xlabel("antecedent load (kg/m²)")
    left.set_ylabel("shedding probability")
    title(left, "No load, no shedding, however warm it gets", t)
    legend(left, t, loc="lower right")

    asym = np.linspace(0.0, 1.0, 400)
    for base, shade, label in ((0.9, t["s2"], "both spans loaded"),
                               (0.45, t["s1"], "moderate loading")):
        right.plot(asym, lk.line_slap_probability(A([base] * asym.size), asym),
                   color=shade, linewidth=2.2, label=label)
    right.set_xlabel("asymmetry between adjacent spans")
    right.set_ylabel("line slap probability")
    title(right, "and slap needs the neighbor to disagree", t)
    legend(right, t, loc="upper left")
    save(fig, "shedding-slap", mode)

# ---------------------------------------------------------------------------
# 16. Soil saturation: the same storm on different antecedent conditions
# ---------------------------------------------------------------------------
def fig_soil_memory(mode):
    import hazard_platform.hazards.soil.kernels as k
    from hazard_platform.hazards.soil.config import ThresholdConfig, WaterBalanceConfig

    wb, th = WaterBalanceConfig(), ThresholdConfig()
    n = 90
    day = np.arange(n)
    rain = np.zeros(n)
    rain[np.array([10, 11, 34, 35, 36, 62, 63])] = np.array([18.0, 12.0, 9.0, 14.0, 11.0, 30.0, 26.0])
    capacity = A([150.0])

    fig, axes, t = styled(mode, figsize=(8.2, 4.3), ncols=2,
                          gridspec_kw={"width_ratios": [1.0, 1.25]})
    left, right = axes
    left.bar(day, rain, color=t["s1"], width=0.9, linewidth=0)
    left.set_xlabel("day"); left.set_ylabel("rainfall (mm)")
    title(left, "One rainfall series", t)

    for start, shade, label in ((0.25, t["s3"], "dry start, 25%"),
                                (0.70, t["s2"], "wet start, 70%")):
        store = A([start * 150.0])
        sat = []
        for d in range(n):
            p_eff = k.effective_precipitation(A([rain[d]]), A([0.25]), A([35.0]))
            et = k.hargreaves_et(A([9.0]), A([20.0]), A([14.0]), A([18.0]))
            ratio = k.saturation_ratio(store, capacity)
            drain = k.soil_drainage(ratio, A([wb.k_drain]), capacity,
                                    exponent=wb.drainage_exponent,
                                    max_rate_frac=wb.max_drainage_rate_fraction)
            store = k.water_balance_step(store, p_eff, et, drain, capacity)
            sat.append(float(k.saturation_ratio(store, capacity)[0]))
        right.plot(day, sat, color=shade, linewidth=2.2, label=label)
    right.axhline(th.saturation_fraction, color=t["ink"], linewidth=1.1, linestyle="--")
    right.annotate(f"saturation {100 * th.saturation_fraction:.0f}%",
                   xy=(2, th.saturation_fraction), xytext=(0, 5),
                   textcoords="offset points", color=t["ink2"], fontsize=8.5)
    right.axhline(th.field_capacity_fraction, color=t["ink2"], linewidth=1.0, linestyle=":")
    right.annotate(f"field capacity {100 * th.field_capacity_fraction:.0f}%",
                   xy=(2, th.field_capacity_fraction), xytext=(0, 5),
                   textcoords="offset points", color=t["ink2"], fontsize=8.5)
    right.set_xlabel("day"); right.set_ylabel("saturation ratio")
    title(right, "Sixty days to forget where it started", t)
    legend(right, t, loc="lower right")
    save(fig, "soil-memory", mode)


# ---------------------------------------------------------------------------
# 17. Drought: deficit becomes a z-score, then a foundation problem
# ---------------------------------------------------------------------------
def fig_drought_shrink_swell(mode):
    import hazard_platform.hazards.drought.kernels as k
    from hazard_platform.hazards.drought.config import ShrinkSwellConfig

    ss = ShrinkSwellConfig()
    fig, axes, t = styled(mode, figsize=(7.9, 4.2), ncols=2)
    left, right = axes

    clay = np.linspace(0.0, 0.7, 400)
    sus = k.shrink_swell_susceptibility(clay, clay_threshold=ss.clay_threshold,
                                        clay_scale=ss.clay_scale)
    left.plot(100 * clay, sus, color=t["s1"], linewidth=2.4)
    left.axvline(100 * ss.clay_threshold, color=t["ink2"], linewidth=1.1, linestyle=":")
    left.annotate(f"threshold {100 * ss.clay_threshold:.0f}% clay",
                  xy=(100 * ss.clay_threshold, 0.05), xytext=(8, 0),
                  textcoords="offset points", color=t["ink2"], fontsize=9)
    left.set_xlabel("clay fraction (%)")
    left.set_ylabel("shrink-swell susceptibility")
    title(left, "Sandy ground does not move when it dries", t)

    dryness = np.linspace(0.0, 1.0, 400)
    for cf, shade, label in ((0.45, t["s2"], "45% clay"), (0.25, t["s3"], "25% clay"),
                             (0.10, t["s1"], "10% clay")):
        s_i = k.shrink_swell_susceptibility(A([cf]), clay_threshold=ss.clay_threshold,
                                            clay_scale=ss.clay_scale)
        right.plot(dryness, k.shrink_swell_exposure(
            np.full(dryness.size, float(s_i[0])), dryness),
            color=shade, linewidth=2.2, label=label)
    right.set_xlabel("soil dryness persistence")
    right.set_ylabel("shrink-swell exposure")
    title(right, "so the same drought is a different problem", t)
    legend(right, t, loc="upper left")
    save(fig, "drought-shrink-swell", mode)

FIGURES = {
    "galloping-nonmonotone": fig_galloping,
    "wind-fatigue-band": fig_wind_fatigue,
    "thermal-sag-cooling": fig_thermal_sag,
    "salt-spray-decay": fig_salt_spray,
    "ice-deposit-shape": fig_ice_shape,
    "hazard-validation": fig_validation,
    "flood-lag-decay": fig_flood_lag,
    "thermal-asymmetry": fig_thermal_asymmetry,
    "wind-loading": fig_wind_loading,
    "wet-snow-band": fig_wet_snow,
    "cyclone-damage": fig_cyclone_damage,
    "corrosion-wetness": fig_corrosion_wetness,
    "frost-heave-optimum": fig_frost_heave,
    "wet-dry-damage": fig_wet_dry,
    "shedding-slap": fig_shedding_slap,
    "soil-memory": fig_soil_memory,
    "drought-shrink-swell": fig_drought_shrink_swell,
}


def main() -> None:
    made = []
    for name, fn in FIGURES.items():
        try:
            for mode in ("light", "dark"):
                fn(mode)
            made.append(name)
            print(f"  {name}")
        except Exception as exc:  # pragma: no cover - surfaced while authoring
            print(f"  {name}: FAILED {type(exc).__name__}: {exc}")
    print(f"{len(made)}/{len(FIGURES)} figures written to {OUT}")


if __name__ == "__main__":
    main()
