"""Render the display equations used on the library pages as SVG.

The site carries no external assets, so the mathematics is typeset here
rather than by a script loaded from a CDN at page view. Each equation is
written twice, once per color scheme, and embedded behind a ``<picture>``
element so the browser picks - the same pattern the library figures use.

    python3 tools/build_math.py

Output is deterministic: a fixed hash salt makes matplotlib's element ids
stable and the Date metadata field is suppressed, so an unchanged equation
is byte-identical on every run and shows up in a diff only when its source
here actually changed.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["svg.hashsalt"] = "jh-libraries"
matplotlib.rcParams["mathtext.fontset"] = "cm"

import matplotlib.pyplot as plt  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "assets" / "math"

# Ink colors matched to the two site surfaces. Equations sit on the page
# background, so they take the body ink rather than a figure's.
INK = {"light": "#1b1f24", "dark": "#e8edf3"}

EQUATIONS: dict[str, str] = {
    # ---- filt ---------------------------------------------------------
    "crps-definition": r"$\mathrm{CRPS}(F, y) \;=\; \int_{-\infty}^{\infty}"
    r"\left[\,F(x) - \mathbf{1}\{x \geq y\}\,\right]^{2}\,\mathrm{d}x$",
    "crps-ensemble": r"$\mathrm{CRPS} \;=\; \frac{1}{m}\sum_{i=1}^{m}\left|\,x_i - y\,\right|"
    r"\;-\; \frac{1}{2m^{2}}\sum_{i=1}^{m}\sum_{j=1}^{m}\left|\,x_i - x_j\,\right|$",
    "crps-sorted": r"$\frac{1}{2m^{2}}\sum_{i}\sum_{j}\left|\,x_i - x_j\,\right| \;=\;"
    r"\frac{1}{m^{2}}\sum_{k=1}^{m}\left(2k - m - 1\right)x_{(k)}$",
    "pinball": r"$\rho_\tau(y, q) \;=\; \left(\tau - \mathbf{1}\{y < q\}\right)\left(y - q\right)$",
    "gpd-tail": r"$\Pr\left(X - u > x \mid X > u\right) \;=\;"
    r"\left(1 + \xi\,\frac{x}{\sigma}\right)^{-1/\xi}$",
    "profile-interval": r"$\left\{\xi \;:\; 2\left[\ell(\hat{\xi},\hat{\sigma})"
    r" - \ell_{\mathrm{p}}(\xi)\right] \leq \chi^{2}_{1,\,1-\alpha}\right\}$",
    "kalman-gain": r"$K_t \;=\; P_t^{-} H^{\top}"
    r"\left(H P_t^{-} H^{\top} + R\right)^{-1}$",
    # ---- nodal --------------------------------------------------------
    "jump-diffusion": r"$\mathrm{d}X_t \;=\; \kappa\left(\theta - X_t\right)\mathrm{d}t"
    r"\;+\; \sigma\,\mathrm{d}W_t \;+\; \mathrm{d}J_t$",
    "spike-halflife": r"$t_{1/2} \;=\; \frac{\ln 2}{\kappa}$",
    "regime-switching": r"$y_t \;=\; \mu_{s_t} + \phi_{s_t}\,y_{t-1} + \varepsilon_t,"
    r"\qquad \varepsilon_t \sim \mathcal{N}\left(0, \sigma^{2}_{s_t}\right)$",
    # ---- firm ---------------------------------------------------------
    "coherence": r"$y \;=\; S\,b, \qquad S \in \{0,1\}^{n \times n_{\mathrm{leaf}}}$",
    "mint": r"$\tilde{y} \;=\; S\left(S^{\top}W^{-1}S\right)^{-1}S^{\top}W^{-1}\,\hat{y}$",
    "projection": r"$P^{2} = P, \qquad P\,S = S$",
    "shrinkage": r"$\hat{W}^{\star} \;=\; \lambda\,\mathrm{diag}\!\left(\hat{W}\right)"
    r"\;+\; \left(1-\lambda\right)\hat{W}$",
    "quantile-nonadditivity": r"$Q_{X+Y}(\tau) \;\leq\; Q_X(\tau) + Q_Y(\tau)$",
    "randomized-pit": r"$u_t \;=\; \frac{1}{m+1}\left(n_{\mathrm{below}} \;+\; v\,n_{\mathrm{tie}}\right),"
    r"\qquad v \sim \mathcal{U}(0,1)$",
    "hersbach": r"$\overline{\mathrm{CRPS}} \;=\; \mathrm{Reli}"
    r" \;-\; \mathrm{Resol} \;+\; \mathrm{Unc}$",
    # ---- arb ----------------------------------------------------------
    "dispatch-lp": r"$\max_{c,\,d}\;\sum_{t}\pi_t\left(d_t - c_t\right)"
    r" \;-\; \gamma\sum_{t} d_t$",
    "soc-recursion": r"$e_{t+1} \;=\; e_t + \eta_c\,c_t - \frac{d_t}{\eta_d}$",
    "one-inverter": r"$c_t + d_t \;\leq\; \bar{P}$",
    "cvar-ru": r"$\mathrm{CVaR}_\alpha(R) \;=\; \min_{\eta}\;\left\{\eta"
    r" \;+\; \frac{1}{1-\alpha}\,\mathbb{E}\left[\left(\eta - R\right)^{+}\right]\right\}$",
    "capture-rate": r"$\mathrm{capture} \;=\; \frac{R_{\mathrm{policy}}}"
    r"{R_{\mathrm{perfect\,foresight}}}$",
    # ---- plat ---------------------------------------------------------
    "h3-growth": r"$N(r) \;\approx\; N_0 \cdot 7^{\,r}$",
    "relative-luminance": r"$L \;=\; 0.2126\,R + 0.7152\,G + 0.0722\,B$",
    "page-weight": r"$\mathrm{bytes} \;=\; \beta\,N + \mathrm{const}$",
    # ---- pack ---------------------------------------------------------
    "soc-observability": r"$\sigma_z \;=\; \frac{\sigma_v}"
    r"{\left|\,\mathrm{d}U/\mathrm{d}z\,\right|}$",
    # mathtext has no \underbrace; the two terms are named in the prose beside
    # the equation instead.
    "bernardi": r"$\dot{q} \;=\; I\left(U - v\right)"
    r"\;-\; I\,T\,\frac{\partial U}{\partial T}$",
    "calendar-fade": r"$Q_{\mathrm{cal}} \;=\; k_{\mathrm{cal}}\,"
    r"\mathrm{e}^{-\frac{E_a}{R}\left(\frac{1}{T}-\frac{1}{T_{\mathrm{ref}}}\right)}"
    r"f(z)\,\sqrt{t}$",
    "cycle-fade": r"$Q_{\mathrm{cyc}} \;=\; k_{\mathrm{cyc}}\,g(\mathrm{DoD})\,h(C)\,"
    r"\mathrm{e}^{-\frac{E_{a,\mathrm{cyc}}}{R}"
    r"\left(\frac{1}{T}-\frac{1}{T_{\mathrm{ref}}}\right)}\sqrt{A_h}$",
    "quadrature": r"$Q_{\mathrm{total}} \;=\; \sqrt{Q_{\mathrm{cal}}^{2}"
    r" + Q_{\mathrm{cyc}}^{2}}$",
    "marginal-cost": r"$\frac{\partial Q_{\mathrm{total}}}{\partial A_h} \;=\;"
    r"\frac{Q_{\mathrm{cyc}}}{Q_{\mathrm{total}}}\,"
    r"\frac{\partial Q_{\mathrm{cyc}}}{\partial A_h}$",
    "sandia-pcs": r"$P_{ac} \;=\; \left[\frac{P_{aco}}{A-B} - C\left(A-B\right)\right]"
    r"\left(P_{dc}-B\right) \;+\; C\left(P_{dc}-B\right)^{2}$",
    "rte": r"$\eta_{\mathrm{AC\!-\!AC}} \;=\; \frac{E_{\mathrm{out}}}"
    r"{E_{\mathrm{in}} + E_{\mathrm{aux}} - \Delta E_{\mathrm{stored}}}$",
    # ---- hzrd ---------------------------------------------------------
    "conductor-temperature": r"$T_c \;=\; T_a \;+\; \frac{q_{\mathrm{in}}}"
    r"{d\left(3.6 + 2.1\,(U/d)^{0.6}\right)}$",
    "den-hartog": r"$M \;=\; 1 \;-\; 6\,e(T,U)\,W\,\mathrm{e}^{-W/2}$",
    "strouhal": r"$f_s \;=\; \mathrm{St}\,\frac{U}{D}$",
    "miner": r"$D(t) \;=\; D(t-1) \;+\; \Delta D,"
    r"\qquad \Delta D \;=\; \sum_i \frac{n_i}{N_i}$",
    "whitecap": r"$S_{\mathrm{aerosol}} \;\propto\; U^{3.4}$",
    # ---- rsk ----------------------------------------------------------
    "compound-poisson": r"$L \;=\; \sum_{i=1}^{N} X_i, \qquad"
    r"N \sim \mathrm{Poisson}(\lambda), \qquad X_i \sim F_X$",
    "collective-moments": r"$\mathbb{E}[L] = \lambda\,\mathbb{E}[X],"
    r"\qquad \mathrm{Var}(L) = \lambda\,\mathbb{E}[X^2]$",
    "fragility": r"$p(h) \;=\; \Pr\left(\mathrm{failure} \mid H = h\right)"
    r"\;=\; \Phi\!\left(\frac{\ln(h/\theta)}{\beta}\right)$",
    "spatial-correlation": r"$\rho(d) \;=\; \exp\!\left(-\frac{d}{\ell}\right)$",
    "tvar": r"$\mathrm{TVaR}_\alpha(L) \;=\;"
    r"\mathbb{E}\left[L \mid L > \mathrm{VaR}_\alpha(L)\right]$",
    "economic-capital": r"$EC_\alpha \;=\; \mathrm{TVaR}_\alpha(L)"
    r"\;-\; \mathbb{E}[L]$",
    "euler-allocation": r"$\mathrm{TVaR}_\alpha(L) \;=\; \sum_i \mathrm{AC}_i,"
    r"\qquad \mathrm{AC}_i \;=\;"
    r"\mathbb{E}\left[L_i \mid L > \mathrm{VaR}_\alpha(L)\right]$",
    "mc-standard-error": r"$\mathrm{SE} \;=\; \frac{\hat\sigma}{\sqrt{K}}$",
    "ep-curve": r"$\mathrm{EP}(\ell) \;=\; \Pr(L > \ell),"
    r"\qquad \ell_T \;:\; \Pr(L > \ell_T) = 1/T$",
}


def render(name: str, tex: str, mode: str) -> Path:
    """Typeset one equation, trimmed to its ink, on a transparent ground."""
    fig = plt.figure(figsize=(0.01, 0.01))
    fig.patch.set_alpha(0.0)
    fig.text(0, 0, tex, fontsize=15, color=INK[mode])
    path = OUT / f"{name}-{mode}.svg"
    fig.savefig(
        path,
        format="svg",
        bbox_inches="tight",
        pad_inches=0.06,
        transparent=True,
        metadata={"Date": None},
    )
    plt.close(fig)
    return path


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    known = set()
    for name, tex in EQUATIONS.items():
        for mode in INK:
            known.add(render(name, tex, mode).name)
    stale = [p for p in OUT.glob("*.svg") if p.name not in known]
    for p in stale:
        p.unlink()
    note = f", {len(stale)} stale removed" if stale else ""
    print(f"{len(EQUATIONS)} equations, {len(known)} files written to {OUT}{note}")


if __name__ == "__main__":
    main()
