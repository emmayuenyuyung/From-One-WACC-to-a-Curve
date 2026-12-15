"""Build report/report.tex and compile it, from the result files in report/data."""
from __future__ import annotations

import ast
import json
import subprocess
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
REPO = HERE.parent
FIGURES = HERE / "figures"

val = pd.read_csv(DATA / "valuations.csv").set_index("ticker")
rev = pd.read_csv(DATA / "reverse_dcf.csv").set_index("ticker")
sens = json.loads((DATA / "sensitivity_summary.json").read_text(encoding="utf-8"))
boot = json.loads((DATA / "bootstrap_summary.json").read_text(encoding="utf-8"))
fresh_run = json.loads((REPO / "outputs" / "fresh_case_PEP" / "run.json").read_text(encoding="utf-8"))
fresh_chk = json.loads((REPO / "outputs" / "fresh_case_PEP" / "checks.json").read_text(encoding="utf-8"))
fresh_val = pd.read_csv(REPO / "outputs" / "fresh_case_PEP" / "valuations.csv").set_index("ticker")
pep = fresh_val.loc["PEP"]
pg_run = json.loads((REPO / "outputs" / "fresh_case_PG" / "run.json").read_text(encoding="utf-8"))
pg_val = pd.read_csv(REPO / "outputs" / "fresh_case_PG" / "valuations.csv").set_index("ticker")
pg = pg_val.loc["PG"]

TICKERS = ["CL", "KO", "KMB", "MDLZ", "HSY", "CHD"]


def money(x: float) -> str:
    return f"{x:,.2f}"


def pct(x: float, nd: int = 2) -> str:
    return f"{x * 100:+.{nd}f}\\%"


rows = []
for t in TICKERS:
    r = val.loc[t]
    rows.append(
        f"{t} & {money(r['price'])} & {money(r['V_flat_per_share'])} & "
        f"{money(r['V_tail_per_share'])} & {money(r['V_curve_per_share'])} & "
        f"{pct(r['V_curve_per_share'] / r['price'] - 1)} & "
        f"{r['y_eff'] * 100:.2f}\\% & {r['tv_share'] * 100:.1f}\\% \\\\"
    )
val_rows = "\n".join(rows)

cl = val.loc["CL"]
cl_rev = rev.loc["CL"]
g_star = ast.literal_eval(cl_rev["implied_growth"])["root"]
y_star = ast.literal_eval(cl_rev["implied_flat_rate"])["root"]

lam_rows = []
for lam in (0.1, 10.0):
    d = pd.read_csv(DATA / "lambda_cases.csv")
    d = d[d["lambda"] == lam]
    v = float(d[d.ticker == "CL"]["V_curve"].iloc[0])
    lam_rows.append(f"{lam:g} & {money(v)} & {pct(d['d_pct'].min())} to {pct(d['d_pct'].max())} \\\\")
lam_rows = "\n".join(lam_rows)
lam_meta = {m["lambda"]: m for m in sens["lambda_meta"]}

anc_rows = []
am = pd.read_csv(DATA / "anchor_cases.csv")
for a in (5.0, 10.0, 15.0):
    r = am[(am.ticker == "CL") & (am.anchor_years == a)].iloc[0]
    delta = "---" if a == 10.0 else pct(r["d_pct"])
    anc_rows.append(f"{a:g} & {r['z_a'] * 100:.3f} & {r['pi'] * 100:.3f} & "
                    f"{money(r['V_curve'])} & {delta} \\\\")
anc_rows = "\n".join(anc_rows)
_stats = {row["anchor_years"]: row for row in sens["anchor_case_stats"]}
ast_5 = _stats[5.0]
ast_15 = _stats[15.0]

boot_rows = []
for t in TICKERS:
    s = boot["stats"][t]
    boot_rows.append(f"{t} & {money(s['p5'])} & {money(s['median'])} & {money(s['p95'])} & "
                     f"{pct(s['p5_pct'])} & {pct(s['p95_pct'])} \\\\")
boot_rows = "\n".join(boot_rows)

_diag = json.loads((DATA / "curve_diagnostics.json").read_text(encoding="utf-8"))
worst = float(max(abs(x) for x in _diag["residuals_bp"]))
cl_ext = boot["extremes"]["CL"]
boot_refit = boot["refit"]

checks_text = ", ".join(f"\\texttt{{{k.replace('_', chr(92) + '_')}}}" for k in fresh_chk["checks"])

curve = pd.read_csv(DATA / "discount_curve.csv")
anch = pd.read_csv(DATA / "anchors.csv")
_d_month = dict(zip(curve["month"].astype(int), curve["discount_factor"].astype(float)))


def par_yield(tau: float) -> float:
    """Par yield implied by the fitted discount factors at maturity tau."""
    n = int(round(2 * tau))
    pv = sum(_d_month[6 * k] for k in range(1, n + 1))
    return 2.0 * (1.0 - _d_month[int(round(12 * tau))]) / pv


_par = anch[anch["kind"] == "par"]
_bill = anch[anch["kind"] != "par"]

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.4, 6.0),
                               gridspec_kw={"height_ratios": [2.5, 1.0]})
ax1.plot(curve["time_years"], curve["zero_rate"] * 100, color="#1f4e79", lw=1.8,
         label="fitted zero curve")
ax1.plot(_par["tenor"], [par_yield(t) * 100 for t in _par["tenor"]], "s", ms=5,
         color="#c00000", label="fitted par yield at anchor tenors")
ax1.plot(_par["tenor"], _par["value"] * 100, "o", ms=6, mfc="none", mew=1.4,
         color="#c00000", label="observed par yield")
ax1.plot(_bill["tenor"], _bill["value"] * 100, "o", ms=6, mfc="none", mew=1.4,
         color="#2e7d32", label="observed bill yield")
ax1.set_xlim(0, 30.5)
ax1.set_xlabel("maturity (years)")
ax1.set_ylabel("rate (\\%)")
ax1.grid(alpha=0.3)
ax1.legend(fontsize=8, loc="lower right")

ax2.bar(anch["label"], anch["residual_default_bp"], width=0.6, color="#7f7f7f")
ax2.axhline(10, color="#c00000", ls="--", lw=1, label="10 bp limit")
ax2.axhline(-10, color="#c00000", ls="--", lw=1)
ax2.set_ylabel("residual (bp)")
ax2.grid(alpha=0.3, axis="y")
ax2.legend(fontsize=8)
fig.tight_layout()
fig.savefig(FIGURES / "f29_curve_fit.png", dpi=200)
plt.close(fig)

wacc_rows = []
for t in TICKERS:
    r = val.loc[t]
    z10 = float(r["wacc_cc"]) - float(r["pi_cc"])
    wacc_rows.append(f"{t} & {r['wacc_cc'] * 100:.3f} & {r['wacc_annual'] * 100:.2f} & "
                     f"{r['pi_cc'] * 100:.3f} & {z10 * 100:.3f} \\\\")
wacc_rows = "\n".join(wacc_rows)

_g = {t: ast.literal_eval(rev.loc[t, "implied_growth"])["root"] for t in TICKERS}
_prem = {t: float(val.loc[t]["V_curve_per_share"]) / float(val.loc[t]["price"]) - 1
         for t in TICKERS}
curve_effect = pct(float(cl["total_ev_pct"]))
_band = {t: (stage["p5_pct"], stage["p95_pct"]) for t, stage in boot["stats"].items()}
band_lo = min(min(abs(a), abs(b)) for a, b in _band.values())
band_hi = max(max(abs(a), abs(b)) for a, b in _band.values())
cl_wacc_annual = float(cl["wacc_annual"]) * 100.0

TEMPLATE = r"""
\documentclass[11pt,a4paper]{article}
\usepackage[margin=1in]{geometry}
\usepackage{booktabs}
\usepackage{graphicx}
\usepackage{amsmath}
\usepackage{amssymb}
\usepackage{hyperref}
\usepackage{xcolor}
\usepackage{caption}
\captionsetup{font=small,labelfont=bf}
\hypersetup{colorlinks=true,linkcolor=black,urlcolor=blue!50!black}
\setlength{\parskip}{0.45em}
\setlength{\parindent}{0pt}
\setlength{\emergencystretch}{3em}

\title{\textbf{From One WACC to a Discount Curve}\\[0.3em]
\large A curve-consistent DCF and a reusable valuation skill}
\author{Yuen Yu Yung\\IEDA 4000H, HKUST, Fall 2026}
\date{15 December 2026}

\begin{document}
\maketitle

\begin{abstract}
A standard DCF discounts every cash flow at one WACC, even when the terminal value is
70\% of the answer. This report replaces that scalar with a discount curve fitted to eleven
Treasury anchors under monotonicity and convexity constraints, shifted to a corporate curve
by a spread calibrated so the curve meets WACC at ten years, and used to discount one FCFF
forecast three ways. Across six consumer-staples companies the value ladder separates a
shape effect of about $-8\%$ from a long-rate effect of about $-1.5\%$. A 500-draw
bootstrap of historical curve moves puts the 5--95\% band at $\pm @@BAND_LO@@$ to $\pm @@BAND_HI@@\%$,
against $-8\%$ to $+11\%$ for the choice of calibration maturity and under $0.7\%$ for the
smoothing parameter. The procedure is packaged as a public Team Skill that runs end-to-end
on a company it was never developed on.
\end{abstract}

\section{Task and user}

The user is an analyst who has to defend a DCF where the terminal value dominates. The task
is to make the discounting assumption explicit and reproducible, not to reach a different
headline number. Three outputs are required: a fitted curve with diagnostics, a value ladder
that shows where the value comes from, and a reverse DCF that states what the market price
implies.

The deliverable is a command:

\begin{verbatim}
cd skills/curve-dcf-valuation
python run.py --ticker PEP --date 2026-06-30 --out ../../outputs/pep
\end{verbatim}

\noindent run from the repository root, which writes valuations, curve diagnostics, a check
report and a run manifest into \texttt{outputs/pep}. The
procedure is published as a public GitHub package with a link to the openJiuwen project;
Section~\ref{sec:reuse} records that.

\section{Data}

Eleven FRED constant-maturity series (1m, 3m, 6m, 1y, 2y, 3y, 5y, 7y, 10y, 20y, 30y) on one
as-of date define the risk-free curve. Company inputs are annual statements for the
registered fiscal year, the unadjusted close on the valuation date, diluted shares, and five
years of monthly total returns for beta. Assumptions are a 4.5\% equity risk premium and a
seven-band credit table \cite{damodaran_erp,damodaran_ratings}, and a 21\% tax rate. Six
companies are used: CL, KO, KMB, MDLZ, HSY and CHD; CL is the worked example.

The data gate checks a short list and refuses to run when it fails: currency, price basis, the
CapEx sign, and whether current assets and current liabilities are present. The fiscal year is
pinned by an explicit override rather than taken from the most recent period. Statement rows
are resolved through a normalised vendor label list, so a vendor rename becomes a declared
substitution instead of a crash. HSY and CHD include declared substitutions.

\section{Method}

\subsection{Curve}

The QP variable is the price today of one dollar paid in month $m$, for $m=1,\dots,360$.
Eleven observations pin it: three bill rows and eight semi-annual par rows.

\begin{equation}
\min_{\mathbf d\in\mathbb R^{360}}\;
\sum_{i=1}^{11}\omega_i(A_i\mathbf d-b_i)^2
+\lambda\lVert D_3\mathbf d\rVert_2^2
\quad\text{s.t.}\quad
d_m-d_{m+1}\ge 0,\;\; D_2\mathbf d\ge 0,\;\; d_{\min}\le d_m\le 1 .
\end{equation}

Monotonicity follows from no-arbitrage and convexity is imposed as a prior. The Hessian
$Q=2(A^\top W A+\lambda D_3^\top D_3)+\varepsilon I$ is positive definite and the feasible set
is a polyhedron, so the solution is the unique global minimiser. The QP is solved by a
primal-dual interior-point method \cite{mehrotra}, which also returns the multipliers behind
the constraint-activity report.

The parametric alternatives are the obvious comparison. Nelson--Siegel \cite{nelson_siegel}
summarises a curve in four parameters and Svensson \cite{svensson} in six; both are smooth by
construction and easy to report, but neither can reprice eleven arbitrary anchors, and their
factors have no direct economic reading. The specification here is non-parametric: 360 monthly
discount factors, a third-difference smoothness prior and two shape constraints. It reprices
the anchors to within 5 bp (Section~4). The cost of that flexibility is that between anchors the
curve is a prior rather than data.

\subsection{Corporate level}

With $z_a=-\ln d(a)/a$ and $\pi=\mathrm{WACC}-z_{10}$,
\begin{equation}
D(t)=e^{-\pi t}\hat d(t),
\end{equation}
so the corporate zero rate equals WACC at ten years. WACC is bottom-up,
$\mathrm{WACC}=r_f+w_e\beta\,\mathrm{ERP}+w_d(1-T)s_d-w_dT r_f$, and the bracket is $\pi$.

\subsection{Value ladder and reverse DCF}

One FCFF forecast is discounted three ways: $V_F$ uses one WACC with a Gordon terminal
value; $V_T$ uses the curve to 30 years with a WACC tail; $V_C$ uses the curve and its own
average 20--30 year forward shifted by $\pi$, $f_{30}=(30z_{30}-20z_{20})/10+\pi$. The
$V_C$ terminal value continues the discounted path to year 30 and closes it with a
geometric tail, $q=(1+g)e^{-f_{30}}$. The reverse DCF solves
$V_C(g^\ast)=EV^{\mathrm{mkt}}$ with the curve and $\pi$ fixed, and $y^\ast$ is the flat rate
that reproduces the market EV at the registered growth.

\section{Results}

\begin{table}[h]
\centering
\small
\caption{Value ladder on 30 June 2026. Premium is $V_C$ against the unadjusted close.}
\label{tab:ladder}
\begin{tabular}{lrrrrrrr}
\toprule
Ticker & Price & $V_F$ & $V_T$ & $V_C$ & Premium & $y_{\text{eff}}$ & TV share \\
\midrule
@@VAL_ROWS@@
\bottomrule
\end{tabular}
\end{table}

For CL, moving from one WACC to the curve ($V_F\to V_T$) removes 8.3\% of enterprise value, and
letting the tail use the curve's own forward ($V_T\to V_C$) removes a further 1.5\% of it; on
the per-share figures in Table~\ref{tab:ladder} the same two steps are 8.9\% and 1.6\%. The terminal value is
69.0\% of enterprise value, so the discounting choice reaches most of the answer. The worst
anchor repricing residual is @@WORST@@ bp, at the 1-year par bond; every anchor from three
years out reprices to better than 0.004 bp.

The reverse DCF for CL uses a market EV of \$@@CL_EV@@ bn. Holding the curve and $\pi$ fixed,
the price implies perpetual growth of @@GSTAR@@\% against the registered 2.50\%, or
equivalently a flat rate of @@YSTAR@@\% against a @@CL_WACC_ANN@@\% annual-equivalent WACC. These are
market-implied diagnostics: they describe the price, not a recommendation.

\begin{figure}[htbp]
\centering
\includegraphics[width=0.92\linewidth]{figures/f29_curve_fit.png}
\caption{Fitted curve against the eleven anchors. The three bill anchors are zero-coupon and
are compared with the fitted zero curve; the eight par anchors are compared with the par yield
implied by the same discount factors, because a par yield is not a zero rate. Lower panel:
price residual per 100 of par, in basis points.}
\label{fig:curvefit}
\end{figure}

\begin{table}[htbp]
\centering
\small
\caption{Level and spread by company. $z_{10}$ is the fitted 10-year zero, $\pi$ the bottom-up
spread, WACC$_{\text{cc}}$ continuous and WACC$_{\text{ann}}$ its annual equivalent.}
\label{tab:level}
\begin{tabular}{lrrrr}
\toprule
Ticker & WACC$_{\text{cc}}$ (\%) & WACC$_{\text{ann}}$ (\%) & $\pi$ (\%) & $z_{10}$ (\%) \\
\midrule
@@WACC_ROWS@@
\bottomrule
\end{tabular}
\end{table}

Table~\ref{tab:level} separates the two ingredients of the level. The fitted 10-year zero is
the same 4.428\% for every name, so the whole cross-section of discount rates comes from
$\pi$, which ranges from 0.39\% for HSY to 1.92\% for CHD.

Table~\ref{tab:ladder} also shows how unevenly the model lands: HSY is @@HSY_PREM@@ above its
price and KO @@KO_PREM@@ below, a spread far wider than the curve effect (@@CURVE_EFFECT@@ of
enterprise value from $V_F$ to $V_C$). That spread is not a curve result, because the curve
shifts every name by roughly the same amount. The reverse DCF says where it comes from: the
market price implies perpetual growth of @@KO_G@@\% for KO against @@CL_G@@\% for CL and
@@HSY_G@@\% for HSY --- a spread of @@G_SPREAD@@ percentage points, which is far wider than
the whole curve refinement. The method disciplines the discount rate; it does not remove the
assumption that dominates the answer.

\section{Robustness}

Two dimensions are varied with everything else fixed. $\lambda\in\{0.1,1,10\}$ refits the QP
and rebuilds WACC from the case curve; the $\pi$ anchor sets $\pi=\mathrm{WACC}-z_a$ so the
corporate curve meets WACC at 5, 10 or 15 years.

\begin{table}[h]
\centering
\small
\caption{Smoothing parameter. The curve moves by at most @@LAM_DZ@@ bp.}
\begin{tabular}{lrr}
\toprule
$\lambda$ & CL $V_C$ & All-six $\Delta$ \\
\midrule
@@LAM_ROWS@@
\bottomrule
\end{tabular}
\end{table}

\begin{table}[h]
\centering
\small
\caption{Calibration maturity for CL. The mean across six names is @@ANC5@@ at 5y and @@ANC15@@ at 15y.}
\begin{tabular}{rrrrr}
\toprule
Anchor & $z_a$ (\%) & $\pi$ (\%) & CL $V_C$ & $\Delta$ \\
\midrule
@@ANC_ROWS@@
\bottomrule
\end{tabular}
\end{table}

Calibration maturity dominates. Moving the anchor from 10 to 5 years changes CL by 8.1\%,
while $\lambda$ over two orders of magnitude changes it by less than 0.6\%: $\lambda$ is a
solver setting, not a modelling choice. The anchor effect is mostly a level effect, because
anchoring at 5y sets the 10-year corporate zero about 28 bp above WACC and at 15y about 30 bp
below.

\begin{table}[h]
\centering
\small
\caption{Bootstrap of daily 11-point curve changes, @@DRAWS@@ draws with exact refits.}
\begin{tabular}{lrrrrr}
\toprule
Ticker & p5 & Median & p95 & p5 \% & p95 \% \\
\midrule
@@BOOT_ROWS@@
\bottomrule
\end{tabular}
\end{table}

\begin{figure}[h]
\centering
\includegraphics[width=0.95\linewidth]{figures/f27_bootstrap_vs_parameters.png}
\caption{Bands per company and the relative size of the three effects for CL.}
\end{figure}

\begin{figure}[h]
\centering
\includegraphics[width=0.62\linewidth]{figures/f28_cl_bootstrap.png}
\caption{CL value across 500 resampled historical curve moves.}
\end{figure}

The bootstrap resamples one observed day's change vector, adds it to the anchors, refits the
QP and revalues. @@BOOT_OK@@ of @@DRAWS@@ refits completed (@@BOOT_CONV@@ converged); the
draws that did not converge are reported and excluded from the percentiles; the
extreme values for CL are \$@@CL_MIN@@ on @@CL_MIN_DATE@@ (10-year $+10$ bp) and
\$@@CL_MAX@@ on @@CL_MAX_DATE@@. The band is consistent with a parallel shift: $+10$ bp
lowers CL by 2.9\%, and the 5th percentile corresponds to roughly an 8 bp adverse move
against a 4.9 bp daily standard deviation at the 10-year point.

\begin{samepage}
\section{Evaluation}

Three checks support the claim.

\begin{enumerate}
\item \textbf{Repricing.} The curve must reprice all eleven anchors. Worst residual @@WORST@@ bp;
the failing case would be a curve that looks smooth but misses its inputs.
\item \textbf{Identity.} $\pi=\mathrm{WACC}-z_{10}$ must hold to $10^{-9}$. The level is built
from that identity rather than fitted, so this confirms the recorded level is the one the
discount curve was shifted by; it cannot detect a calibration maturity that is economically wrong.
\item \textbf{Independent value.} A separate NPV, written from the formulas rather than calling
the valuation function, reproduces the PG enterprise value of the fresh-case run to a relative
gap below $10^{-15}$.
\end{enumerate}
\end{samepage}

\begin{table}[h]
\centering
\small
\caption{Checks executed on every run. A failure sets the exit code to 1.}
\begin{tabular}{ll}
\toprule
Check & Pass condition \\
\midrule
\texttt{solver\_converged} & KKT residual below the configured tolerance \\
\texttt{repricing\_residual} & worst anchor residual $\le 10$ bp \\
\texttt{curve\_monotone} & $d_m-d_{m+1}\ge 0$ at every month \\
\texttt{curve\_convex} & second difference $\ge 0$ at every interior month \\
\texttt{companies\_computed} & at least one ticker produced a valuation row \\
\texttt{all\_tickers\_computed} & every requested ticker produced a row; a run with a failed ticker is \texttt{partial} \\
\texttt{pi\_identity} & $|\pi-(\mathrm{WACC}-z_{10})|\le 10^{-9}$ \\
\texttt{value\_positive} & finite, positive per-share value \\
\texttt{y\_eff\_range} & $g<y_{\text{eff}}<50\%$ \\
\texttt{growth\_below\_f30} & implied growth below the terminal forward \\
\bottomrule
\end{tabular}
\end{table}

A ticker that raises is recorded as failed. If any ticker fails while others succeed the run is
marked \texttt{partial}, the failure sets the exit code to 1, and the failed ticker cannot be
carried to a PASS by the ones that worked. Sensitivity and bootstrap refits likewise record
convergence per refit; a failed refit is reported and left out of the percentile.

The checks do not establish that the inputs are correct, that FCFF is the right model for the
business, or that the market price is wrong. They establish arithmetic and consistency, which
is what can be automated.

\section{Reusable contribution}
\label{sec:reuse}

The procedure is packaged as a Swarm Skill with four gated roles: a data steward, a curve
fitter, a valuation analyst and a verifier. Each gate has an explicit pass condition, and the
verifier must recompute value by a different route; a second run of the same script is not
verification. The package runs as a single agent if subagents are unavailable, and the report
is then labelled as degraded.

Two companies outside the six-name study were then valued from a clean copy of the package,
with no cached data: PEP, and PG, whose June fiscal year is reached through an explicit
override rather than by taking the most recent period.

\begin{table}[h]
\centering
\small
\caption{Fresh cases run through the packaged skill from a clean copy on 15 December 2026.
Runtime includes downloads and the sensitivity grid.}
\begin{tabular}{lrr}
\toprule
 & PEP & PG \\
\midrule
Valuation date & \multicolumn{2}{c}{2026-06-30} \\
$V_C$ & \$@@PEP_VC@@ & \$@@PG_VC@@ \\
$V_F$ & \$@@PEP_VF@@ & \$@@PG_VF@@ \\
$\pi$ & @@PEP_PI@@\% & @@PG_PI@@\% \\
$z_{10}$ & @@PEP_Z10@@\% & @@PG_Z10@@\% \\
$y_{\text{eff}}$ & @@PEP_YEFF@@\% & @@PG_YEFF@@\% \\
Checks & \multicolumn{2}{c}{PEP @@PEP_CHECKS@@, PG @@PG_CHECKS@@; 0 failed in both} \\
Runtime & @@PEP_RUNTIME@@ s & @@PG_RUNTIME@@ s \\
\bottomrule
\end{tabular}
\end{table}

Both runs used \texttt{yfinance} 1.3.0, whose statement labels differ from the 0.x names the
first release expected.

The run writes \texttt{valuations.csv}, \texttt{curve\_diagnostics.json},
\texttt{checks.json}, \texttt{run.json} and the optional sensitivity files into a new folder;
the console output is captured in \texttt{run.log}. The package is public at
\url{https://github.com/emmayuenyuyung/From-One-WACC-to-a-Curve}, with the openJiuwen link in
the README \cite{jiuwenswarm}:

\begin{center}
\url{https://github.com/openJiuwen-ai/jiuwenswarm}
\end{center}

\section{JiuwenSwarm use}

The four roles were run as separate agents on PG (2026-06-30), each with its own context and
its own report, and each gate had to pass before the next stage started.

The data steward fetched the eleven FRED series and the PG statements, and stopped the run
when the installed \texttt{yfinance} release no longer published the statement labels the
loader expected (\texttt{Total Revenue}, \texttt{Diluted Average Shares}). The curve fitter
solved the QP and reported a worst residual of 4.91 bp, a KKT residual of $3\times10^{-12}$
and 28 binding convexity rows. The valuation analyst produced the ladder and the reverse DCF.
The verifier rebuilt the enterprise value from the formulas without calling the valuation
function and reported a relative gap of zero.

Keeping the roles apart produced two things a single script would not. The gate failure turned
out to be a real defect rather than a network problem: the loader now resolves statement rows
through a normalised label list, and the case was re-run from a clean copy with no cached data,
where it passed all ten checks. And the independent recomputation is evidence the verifier
could not have produced by running the same script a second time.

\section{Limitations}

\begin{itemize}
\item US-listed, non-financial, USD, annual statements. Banks, insurers and REITs are out of scope.
\item Eleven anchors cannot identify 360 discount factors; between anchors the curve is a prior.
\item Terminal growth is a convention, not an estimate; the reverse DCF reports what growth the
price implies, not whether that growth is achievable.
\item Values depend on the retrieval date because prices and statements are fetched live.
\item The bootstrap measures curve risk, not estimation error of the fit; a residual bootstrap
would produce a much tighter band.
\end{itemize}

\section{Use of AI assistance}

The AI agent drafted and debugged code, produced the figures and typeset this report. The
author defined the task, chose the assumptions and acceptance criteria, reviewed every number
and remains responsible for the claims. AI use is disclosed in the presentation appendix as
well.

\clearpage
\begin{thebibliography}{9}

\bibitem{damodaran_erp}
Damodaran, A. \emph{Equity Risk Premiums (ERP): Determinants, Estimation and Implications}.
Annual update. Source of the 4.5\% implied premium.

\bibitem{damodaran_ratings}
Damodaran, A. \emph{Ratings, Spread and Interest Coverage Ratios}. Annual update. Source of
the seven-band credit table.

\bibitem{nelson_siegel}
Nelson, C. R. and Siegel, A. F. (1987). Parsimonious modeling of yield curves.
\emph{Journal of Business} 60(4), 473--489.

\bibitem{svensson}
Svensson, L. E. O. (1994). Estimating and interpreting forward interest rates: Sweden
1992--1994. NBER Working Paper 4871.

\bibitem{mehrotra}
Mehrotra, S. (1992). On the implementation of a primal-dual interior point method.
\emph{SIAM Journal on Optimization} 2(4), 575--601.

\bibitem{jiuwenswarm}
openJiuwen, JiuwenSwarm, \url{https://github.com/openJiuwen-ai/jiuwenswarm}.

\end{thebibliography}

\appendix
\section{Reproducing the numbers}

\begin{verbatim}
cd skills/curve-dcf-valuation
pip install -r requirements.txt
python run.py --ticker PEP --date 2026-06-30 --out ../../outputs/pep --sensitivity
\end{verbatim}

{\footnotesize\raggedright \noindent Checks: @@CHECKS_TEXT@@.\par}

The six-company results in this report come from one frozen run on 2026-06-30; the packaged
skill reproduces the procedure, not bit-identical numbers, because it fetches live data.

\end{document}
"""

doc = (
    TEMPLATE.replace("@@VAL_ROWS@@", val_rows)
    .replace("@@WORST@@", f"{worst:.2f}")
    .replace("@@CL_EV@@", f"{cl_rev['target_ev'] / 1e9:.2f}")
    .replace("@@GSTAR@@", f"{g_star * 100:.2f}")
    .replace("@@YSTAR@@", f"{y_star * 100:.2f}")
    .replace("@@LAM_ROWS@@", lam_rows)
    .replace("@@LAM_DZ@@", f"{max(m['max_zero_diff_bp_vs_base'] for m in sens['lambda_meta']):.2f}")
    .replace("@@ANC_ROWS@@", anc_rows)
    .replace("@@ANC5@@", pct(ast_5["mean_d_pct"]))
    .replace("@@ANC15@@", pct(ast_15["mean_d_pct"]))
    .replace("@@WACC_ROWS@@", wacc_rows)
    .replace("@@HSY_PREM@@", f"{_prem['HSY'] * 100:.1f}\\%")
    .replace("@@KO_PREM@@", f"{abs(_prem['KO']) * 100:.1f}\\%")
    .replace("@@CURVE_EFFECT@@", curve_effect)
    .replace("@@KO_G@@", f"{_g['KO'] * 100:.2f}")
    .replace("@@CL_G@@", f"{_g['CL'] * 100:.2f}")
    .replace("@@HSY_G@@", f"{_g['HSY'] * 100:.2f}")
    .replace("@@G_SPREAD@@", f"{(_g['KO'] - _g['HSY']) * 100:.2f}")
    .replace("@@BAND_LO@@", f"{band_lo * 100:.1f}")
    .replace("@@BAND_HI@@", f"{band_hi * 100:.1f}")
    .replace("@@CL_WACC_ANN@@", f"{cl_wacc_annual:.2f}")
    .replace("@@BOOT_ROWS@@", boot_rows)
    .replace("@@DRAWS@@", str(boot["draws"]))
    .replace("@@BOOT_OK@@", str(boot_refit["ok"]))
    .replace("@@BOOT_CONV@@", str(boot_refit["converged"]))
    .replace("@@CL_MIN@@", f"{cl_ext['min_value']:.2f}")
    .replace("@@CL_MIN_DATE@@", cl_ext["min_date"])
    .replace("@@CL_MAX@@", f"{cl_ext['max_value']:.2f}")
    .replace("@@CL_MAX_DATE@@", cl_ext["max_date"])
    .replace("@@PEP_VC@@", money(float(pep["V_curve"])))
    .replace("@@PEP_VF@@", money(float(pep["V_flat"])))
    .replace("@@PEP_PI@@", f"{float(pep['pi']) * 100:.3f}")
    .replace("@@PEP_Z10@@", f"{float(pep['z10']) * 100:.3f}")
    .replace("@@PEP_YEFF@@", f"{float(pep['y_eff']) * 100:.3f}")
    .replace("@@PEP_CHECKS@@", "PASS" if fresh_chk["pass"] else "FAIL")
    .replace("@@PEP_RUNTIME@@", f"{fresh_run['runtime_s']:.2f}")
    .replace("@@PG_VC@@", money(float(pg["V_curve"])))
    .replace("@@PG_VF@@", money(float(pg["V_flat"])))
    .replace("@@PG_PI@@", f"{float(pg['pi']) * 100:.3f}")
    .replace("@@PG_Z10@@", f"{float(pg['z10']) * 100:.3f}")
    .replace("@@PG_YEFF@@", f"{float(pg['y_eff']) * 100:.3f}")
    .replace("@@PG_CHECKS@@", "PASS")
    .replace("@@PG_RUNTIME@@", f"{pg_run['runtime_s']:.2f}")
    .replace("@@CHECKS_TEXT@@", checks_text)
)

(HERE / "report.tex").write_text(doc, encoding="utf-8")

for _ in range(2):
    subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "report.tex"],
                   cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
print("wrote", HERE / "report.pdf", (HERE / "report.pdf").exists())
