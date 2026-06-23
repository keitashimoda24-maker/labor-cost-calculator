# labor-cost-calculator

[![CI](https://github.com/keitashimoda24-maker/labor-cost-calculator/actions/workflows/ci.yml/badge.svg)](https://github.com/keitashimoda24-maker/labor-cost-calculator/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) ![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)

A monthly **labour-cost calculator** (Japanese labour-law style) with a twist that's really
about testing discipline: **two fully independent implementations are cross-checked against each
other on 23 boundary cases**. When money is on the line, "it passes my tests" isn't enough — so a
second implementation, written from a different mental model, acts as an oracle.

This is a generalized extraction of a payroll-checking tool the author built after a real
overtime-calculation bug. All inputs here are synthetic.

## The idea: differential testing

| File | Role |
|---|---|
| `labor_cost/calc.py` | **Primary** implementation — float-hour shift segments (a faithful port of a production JS calculator) |
| `labor_cost/reference.py` | **Reference** implementation — expands each shift into an array of worked minutes; a deliberately different style |
| `tests/cases.py` | 23 boundary cases (break thresholds, night premium, overnight shifts, daily/weekly/monthly overtime tiers, fixed salary, special codes, mid-history wage changes) |
| `labor_cost/compare.py` | Runs both implementations on a case and diffs the result |

If two implementations built from different models agree on every boundary, the calculation is
very likely correct. That's the entire point.

## What it computes

- **Break deduction**: ≥ 6h → 45 min, > 8h → 60 min (the `≥` boundary is intentional and tested).
- **Night premium**: 22:00–05:00 at **+0.25×**.
- **Overtime**: > 8h/day **or** > 40h/week at **+0.25×** (first 60h/month), > 60h/month at **+0.5×**.
- **Stacking**: overtime + night premiums add (1.5× / 1.75× effective).
- **Fixed-salary** staff: monthly amount as-is. **Per-month wage history** supported.

```python
from labor_cost.calc import build_month_summary, calc_monthly_cost, StaffInfo
# build a month summary from shift cells like ["9-17", "", "22-8", ...], then cost it.
```

## A finding the differential test surfaced

The two implementations agree **exactly** on every whole-minute case. They diverge by **at most
¥4** on three *sub-minute* inputs (e.g. a 5.98h shift), purely because the minute-array method and
the float-segment method round differently. Real shift data lands on minute boundaries, where they
match exactly — but the test keeps these cases and documents the gap rather than hiding it. That is
exactly the kind of small, money-relevant discrepancy differential testing is meant to catch.

```bash
pip install pytest
pytest tests/ -q   # 24 tests: every boundary case, with exact-match required on whole-minute inputs
```

## Boundary cases covered

Normal shifts · break thresholds (5h59 / 6h00 / 6h01 / 8h00 / 8h01) · night premium (22–24, 0–5) ·
overnight shifts (22–8, 23–5) · daily overtime · weekly overtime · monthly 60h+ tier · overtime ×
night overlap · special cell codes · fixed salary (incl. zero-shift month) · short shifts ·
month-end overnight · per-month wage history.

## License

MIT — see [LICENSE](LICENSE).
