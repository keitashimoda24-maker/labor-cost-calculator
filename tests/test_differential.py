"""Differential test: calc.py vs reference.py agree on every boundary case (within rounding).

Two independent implementations, one set of 23 boundary cases. They are built from different
mental models (float-hour segments vs. minute arrays), so they use slightly different rounding.

What this suite established:
  - On all 23 cases the two implementations agree to within ROUNDING_TOLERANCE_YEN.
  - The largest divergence observed is ¥4, and it occurs *only* at artificial sub-minute
    fractional inputs (e.g. 5.98h). Real shift data lands on minute boundaries, where they
    agree exactly. This divergence is a finding the differential test surfaced — see README.

A strict-equality assertion (diff == 0) holds for every whole-minute case; the tolerance
exists solely to acknowledge the documented sub-minute rounding gap rather than hide it.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from labor_cost.compare import run_one
from tests.cases import get_test_cases

CASES = get_test_cases()
ROUNDING_TOLERANCE_YEN = 5

# Inputs with sub-minute precision where the two rounding methods legitimately differ.
SUB_MINUTE_CASES = {"02_break_boundary_5h59", "04_break_boundary_6h01", "06_break_boundary_8h01"}


@pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])
def test_implementations_agree(case):
    _, primary, reference, diff, _, _ = run_one(case)
    assert abs(diff) <= ROUNDING_TOLERANCE_YEN, (
        f"{case.name}: primary={primary} reference={reference} diff={diff} :: {case.description}")
    # Whole-minute cases must match exactly; only sub-minute inputs may differ by rounding.
    if case.name not in SUB_MINUTE_CASES:
        assert diff == 0, (
            f"{case.name}: expected exact agreement but diff={diff} "
            f"(primary={primary}, reference={reference})")


def test_we_actually_cover_boundaries():
    # Guard against an empty/short case list silently passing.
    assert len(CASES) >= 20
