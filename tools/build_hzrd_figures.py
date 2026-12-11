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


FIGURES = {
    "galloping-nonmonotone": fig_galloping,
    "wind-fatigue-band": fig_wind_fatigue,
    "thermal-sag-cooling": fig_thermal_sag,
    "salt-spray-decay": fig_salt_spray,
    "ice-deposit-shape": fig_ice_shape,
    "hazard-validation": fig_validation,
    "flood-lag-decay": fig_flood_lag,
    "thermal-asymmetry": fig_thermal_asymmetry,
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
