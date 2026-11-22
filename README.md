# From One WACC to a Discount Curve

A 17-slide project presentation for **IEDA 4000H**: replacing a single WACC with a
shape-constrained discount curve, fitting it to 11 FRED Treasury anchors, and
valuing cash flows on the resulting curve.

**Live deck:** https://emmayuenyuyung.github.io/From-One-WACC-to-a-Curve/

**PDF:** [From_One_WACC_to_a_Discount_Curve.pdf](From_One_WACC_to_a_Discount_Curve.pdf)

## What is here

| Path | Contents |
|---|---|
| `index.html` | The slide deck (single file; fixed 1920×1080 stage, keyboard/overview navigation) |
| `assets/katex/` | Vendored KaTeX for offline math rendering |
| `assets/figures/` | Result figures used on the QP, level-shift and results slides |
| `assets/cover_title_final.png` | Cover banner |
| `From_One_WACC_to_a_Discount_Curve.pdf` | Printable version, one page per slide |

## Viewing

Open `index.html`, or the live site. Keys: `←` / `→` to move, `O` for the slide
overview, `?slide=N` to jump to page N.

## Scope of the deck

- Baseline DCF, the QP curve fit, the corporate level shift, and the
  \(V_F \rightarrow V_T \rightarrow V_C\) value ladder are presented as completed.
- Sensitivity analysis and robustness are presented as a design stage, with
  candidate methods and no selected result.
- Portfolio allocation is out of scope.
- This is a project presentation, not an investment recommendation.

## Figures and numbers

All quoted values come from one authoritative run of the accompanying `Project (New)`
pipeline (11 FRED anchors, six companies: CL, KO, KMB, MDLZ, HSY, CHD). CL is the
worked example.

## Author

Yuen Yu Yung — IEDA 4000H, HKUST, Fall 2026.