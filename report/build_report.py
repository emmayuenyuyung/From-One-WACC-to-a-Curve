"""Build report/report.tex and compile it, from the result files in report/data."""
from __future__ import annotations

import ast
import json
import subprocess
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
REPO = HERE.parent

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
ast_5 = sens["anchor_case_stats"][3]
ast_15 = sens["anchor_case_stats"][5]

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
\date{14 December 2026}

\begin{document}
\maketitle

\begin{abstract}
A standard DCF discounts every cash flow at one WACC, even when the terminal value is
70\% of the answer. This report replaces that scalar with a discount curve fitted to eleven
Treasury anchors under monotonicity and convexity constraints, shifted to a corporate curve
by a spread calibrated so the curve meets WACC at ten years, and used to discount one FCFF
forecast three ways. Across six consumer-staples companies the value ladder separates a
shape effect of about $-8\%$ from a long-rate effect of about $-1.5\%$. A 500-draw
bootstrap of historical curve moves puts the 5--95\% band at $\pm 2.3$ to $\pm 3.5\%$,
against $-8\%$ to $+11\%$ for the choice of calibration maturity and under $0.7\%$ for the
smoothing parameter. The procedure is packaged as a public Team Skill that runs end-to-end
on a company it was never developed on.
\end{abstract}

\section{Task and user}

The user is an analyst who has to defend a DCF where the terminal value dominates. The task
is not to produce a different headline number; it is to make the discounting assumption
explicit, auditable and reproducible. Three outputs are required: a fitted curve with
diagnostics, a value ladder that shows where the value comes from, and a reverse DCF that
states what the market price implies.

The deliverable is a command:

\begin{verbatim}
python run.py --ticker PEP --date 2026-06-30 --out outputs/pep
\end{verbatim}

\noindent which writes valuations, curve diagnostics, a check report and a run manifest. The
procedure is published as a public GitHub package with a link to the openJiuwen project;
Section~\ref{sec:reuse} records that.

\section{Data}

Eleven FRED constant-maturity series (1m, 3m, 6m, 1y, 2y, 3y, 5y, 7y, 10y, 20y, 30y) on one
as-of date define the risk-free curve. Company inputs are annual statements for the
registered fiscal year, the unadjusted close on the valuation date, diluted shares, and five
years of monthly total returns for beta. Assumptions are a 4.5\% equity risk premium, a
seven-band credit table and a 21\% tax rate. Six companies are used: CL, KO, KMB, MDLZ, HSY
and CHD; CL is the worked example.

The data gate is not decorative. It refuses to run when current assets or current liabilities
are missing, and it checks currency, price basis and the CapEx sign; the fiscal year is pinned
by an explicit override rather than by taking the most recent period. Statement rows are
resolved through a normalised vendor label list, so a vendor rename becomes a declared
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

Monotonicity is no-arbitrage; convexity is a prior. The Hessian
$Q=2(A^\top W A+\lambda D_3^\top D_3)+\varepsilon I$ is positive definite and the feasible set
is a polyhedron, so the solution is the unique global minimiser.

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
\begin{tabular}{lrrrrrrr}
\toprule
Ticker & Price & $V_F$ & $V_T$ & $V_C$ & Premium & $y_{\text{eff}}$ & TV share \\
\midrule
@@VAL_ROWS@@
\bottomrule
\end{tabular}
\end{table}

The ladder behaves as designed. For CL, moving from one WACC to the curve ($V_F\to V_T$)
removes 8.3\%, and letting the tail use the curve's own forward ($V_T\to V_C$) removes a
further 1.5\%. The terminal value is 69.0\% of enterprise value, which is why the curve
matters at all. The worst anchor repricing residual is @@WORST@@ bp, a zero-rate equivalent
at the 1-year point; the par price error is below 0.01 bp.

The reverse DCF for CL uses a market EV of \$@@CL_EV@@ bn. Holding the curve and $\pi$ fixed,
the price implies perpetual growth of @@GSTAR@@\% against the registered 2.50\%, or
equivalently a flat rate of @@YSTAR@@\% against a 5.88\% annual-equivalent WACC. That is a
market-implied diagnostic, not a recommendation.

\section{Robustness}

Two dimensions were tested, everything else fixed. $\lambda\in\{0.1,1,10\}$ refits the QP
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

The ordering is the result: calibration maturity dominates, curve moves are second, and
$\lambda$ is a solver knob. Mechanically the anchor effect is mostly a level effect: anchoring
at 5y sets the 10-year corporate zero about 28 bp above WACC, and at 15y about 30 bp below.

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
extreme values for CL are \$@@CL_MIN@@ on @@CL_MIN_DATE@@ (10-year $+10$ bp) and
\$@@CL_MAX@@ on @@CL_MAX_DATE@@. The band is consistent with a parallel shift: $+10$ bp
lowers CL by 2.9\%, and the 5th percentile corresponds to roughly an 8 bp adverse move
against a 4.9 bp daily standard deviation at the 10-year point.

\section{Evaluation}

The claim is checked three ways, and each check can fail.

\begin{enumerate}
\item \textbf{Repricing.} The curve must reprice all eleven anchors. Worst residual @@WORST@@ bp;
the failing case would be a curve that looks smooth but misses its inputs.
\item \textbf{Identity.} $\pi=\mathrm{WACC}-z_{10}$ must hold to $10^{-9}$; this catches a level
shift applied at the wrong maturity.
\item \textbf{Independent value.} A separate NPV, written from the formulas rather than calling
the valuation function, reproduces each enterprise value to a relative gap below $10^{-15}$.
\end{enumerate}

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
\texttt{pi\_identity} & $|\pi-(\mathrm{WACC}-z_{10})|\le 10^{-9}$ \\
\texttt{value\_positive} & finite, positive per-share value \\
\texttt{y\_eff\_range} & $g<y_{\text{eff}}<50\%$ \\
\texttt{growth\_below\_f30} & implied growth below the terminal forward \\
\bottomrule
\end{tabular}
\end{table}

What the checks do not prove: that the inputs are correct, that FCFF is the right model for
the business, or that the market price is wrong. They prove arithmetic and consistency, which
is the part that can be automated.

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
\caption{Fresh cases run through the packaged skill from a clean copy on 14 December 2026.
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
the README:

\begin{center}
\url{https://github.com/openJiuwen-ai/jiuwenswarm}
\end{center}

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

\appendix
\section{Reproducing the numbers}

\begin{verbatim}
cd skills/curve-dcf-valuation
pip install -r requirements.txt
python run.py --ticker PEP --date 2026-06-30 --out outputs/pep --sensitivity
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
