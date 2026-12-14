# Workflow

## Overview

```mermaid
graph LR
    L[Leader] --> D[data-steward]
    D --> G1{data gate}
    G1 -->|PASS| C[curve-fitter]
    G1 -->|BLOCK| X[stop and report]
    C --> G2{fit gate}
    G2 -->|PASS| V[valuation-analyst]
    G2 -->|FAIL| X
    V --> G3{level gate}
    G3 -->|PASS| R[verifier]
    G3 -->|FAIL| X
    R --> G4{independent check}
    G4 -->|VERIFIED| O[final report]
    G4 -->|NOT-VERIFIED| O
```

Pattern C, specialisation pipeline: each stage consumes the previous stage's output and
must pass its gate before the next one starts. The Leader dispatches, never computes.

## Detailed Steps

1. **Pre-flight** — Leader reads `dependencies.yaml`, checks `python` and the packages in
   `requirements.txt`. Missing required dependency: stop and report; the user decides.
2. **Inputs** — `data-steward` loads the config, fetches FRED and company data (or uses the
   cache), and applies the data contract.
   - Input: ticker(s), valuation date, config.
   - Output: input table, substitutions list, verdict.
   - Gate G1: every required field present; fiscal year matches; currency USD; price basis
     unadjusted close. Any hard miss blocks the run.
3. **Curve** — `curve-fitter` builds the 11-anchor observation system and solves the QP.
   - Input: anchor yields, config.
   - Output: residuals, slacks, solver status, binding counts.
   - Gate G2: converged; worst residual ≤ 10 bp; monotone and convex slacks ≥ -1e-9.
4. **Valuation** — `valuation-analyst` builds WACC, π, the ladder and the reverse DCF.
   - Input: curve report, company inputs, config.
   - Output: level identity, V_F/V_T/V_C, y_eff, f30, TV share, implied growth and rate.
   - Gate G3: π identity ≤ 1e-9; values finite and positive; `g < y_eff < 50%`; implied
     growth below f30.
5. **Verification** — `verifier` recomputes one EV from the formulas in its own code and
   reads `checks.json`.
   - Input: run folder, curve and company inputs.
   - Output: independent EV, relative gap, failed checks, verdict.
   - Gate G4: relative gap ≤ 1e-6 and no failed checks. A larger gap or a failed check is
     reported, not repaired.
6. **Final report** — Leader assembles the four stage reports verbatim, states the verdict
   and the output folder. Contradictions between stages are surfaced, not mediated.

## Acceptance Criteria

A single run is accepted when:

- all four stage reports exist and each gate has an explicit PASS or FAIL;
- `checks.json` reports `pass: true`;
- the verifier's independent EV is within 1e-6 of the pipeline EV;
- the final report names the output folder, the tickers, the valuation date and the worst
  anchor residual.

The four stage reports are written by the roles in a Team-Skill run; the Leader assembles
them. `python run.py` on its own writes only the artifacts listed in `SKILL.md` and does not
produce role reports, so the first criterion is met by the agent layer, not by the CLI.
