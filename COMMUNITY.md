# Community record

Public package submitted for the IEDA 4000H reusable-contribution requirement.

| Field | Value |
|---|---|
| Repository | <https://github.com/emmayuenyuyung/From-One-WACC-to-a-Curve> |
| Release | tag `v1.2` |
| Exact commit | the commit tagged `v1.2` — a commit cannot contain its own hash, so the hash is read from the tag page |
| Source ZIP | <https://github.com/emmayuenyuyung/From-One-WACC-to-a-Curve/archive/refs/tags/v1.2.zip> |
| openJiuwen link | <https://github.com/openJiuwen-ai/jiuwenswarm> — in `README.md`, first screen |
| Reusable component | `skills/curve-dcf-valuation/` — Team Skill, four gated roles |
| Fresh cases | `outputs/fresh_case_PEP/` and `outputs/fresh_case_PG/` — PEP and PG, 2026-06-30, checks PASS |
| Licence | MIT (`LICENSE`) |
| Hub submission | not attempted |
| Publication date | 2026-12-14 |

## What was contributed

A curve-consistent DCF procedure, packaged so another user can run it on a different
company: eleven-anchor QP curve fit, corporate level shift, the `V_F/V_T/V_C` ladder, a
reverse DCF, and a check report that fails the run when a check fails. The package includes
the method and data contract, a licence, and two fresh-case runs as evidence.

## Verification performed

- Swarm Skill validator: 0 errors, 0 warnings.
- Fresh cases (PEP and PG): all checks pass (0 failed); worst anchor residual 4.91 bp each.
- Clean-room runs on `yfinance` 1.3.0, whose statement labels differ from 0.x.
- Presentation deck: 17 slides, structure check clean.

## Not claimed

- No Hub submission, no pull request, no upstream change to JiuwenSwarm.
- No claim that the method outperforms a standard WACC DCF; it is an alternative that makes
  the discounting assumption explicit.
