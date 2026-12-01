# Bind

## Resource Constraints

| Constraint | Value | Rationale |
|---|---|---|
| `max_parallel_teammates` | 2 | the pipeline is sequential; parallelism only for fetching two tickers |
| `total_wall_clock_budget` | 600 s | base run is ~20 s cold, 4 s warm; bootstrap is opt-in and excluded |
| `total_token_budget` | 60,000 | four short stage reports; no long reasoning chains |
| per-role retry | 1 | a failed fetch is retried once, then reported |

Optional extras are outside the base budget: `--sensitivity` +3 s, `--bootstrap N` at
0.55 s per draw. The user is asked before either is enabled.

## Behavioral Constraints

- The Leader does not compute, fit or value. It dispatches, enforces gates and assembles
  the report.
- Each stage sees only the previous stage's report plus the shared config. Roles do not
  re-derive each other's numbers.
- The verifier must use a different computation path from `valuation-analyst`; calling the
  same valuation function is not verification.
- Tolerance is never relaxed to make a check pass. A failed check is reported with its
  measured value.
- No stage may present the output as an investment recommendation.

## Failure Handling

**Stage failure**

- A `BLOCK` at G1 stops the run; the report names the missing field and the company.
- A fit failure at G2 is retried once with the same tolerance; a second failure is reported
  as FAIL with the KKT residual. The curve is not silently replaced.
- A valuation failure at G3 is reported per ticker; other tickers continue.
- A verification gap above 1e-6 is reported as NOT-VERIFIED with both numbers; the Leader
  does not choose which one is right.

**Degraded mode**

- If only one role can run (for example, no subagent support), the pipeline degrades to a
  single agent executing the same four stages in order and writing the same reports. The
  final report must state `mode: single-agent (degraded)`.
- If the network is unavailable and no cache exists, the run stops at G1 with the missing
  file path; it does not fabricate inputs.
