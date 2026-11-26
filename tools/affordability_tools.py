"""Deterministic affordability policy checks against the 40% DTI cap."""

import math
from typing import Tuple

from config import kernel_function


@kernel_function(
    name="calculate_dti_ratio",
    description=(
        "Compute (existing EMIs + proposed EMI) / monthly income. Returns "
        "infinity when income is zero or non-finite so the caller must fail."
    ),
)
def calculate_dti_ratio(
    monthly_income: float, existing_emis: float, new_emi: float
) -> float:
    """Return the debt-to-income ratio, rounded to four decimal places."""
    income = float(monthly_income)
    existing = float(existing_emis)
    proposed = float(new_emi)
    if existing < 0 or proposed < 0:
        raise ValueError("EMI components must not be negative")
    if not math.isfinite(income) or income <= 0:
        return math.inf
    return round((existing + proposed) / income, 4)


@kernel_function(
    name="evaluate_affordability_threshold",
    description=(
        "Compare DTI against the maximum permissible cap and return a pass/fail "
        "verdict with an explicit headroom or excess amount."
    ),
)
def evaluate_affordability_threshold(
    dti_ratio: float, max_dti_threshold: float = 0.40
) -> Tuple[bool, str]:
    """Return (passed, explanation) using deterministic policy arithmetic."""
    threshold = float(max_dti_threshold)
    if threshold <= 0 or threshold >= 1:
        raise ValueError("max_dti_threshold must be between 0 and 1")
    ratio = float(dti_ratio)
    if not math.isfinite(ratio) or ratio < 0:
        return False, "DTI could not be computed: income is zero or missing."
    if ratio <= threshold:
        headroom = threshold - ratio
        return (
            True,
            f"DTI {ratio:.2%} is within the {threshold:.0%} cap "
            f"(headroom {headroom:.2%}).",
        )
    excess = ratio - threshold
    return (
        False,
        f"DTI {ratio:.2%} exceeds the {threshold:.0%} cap by {excess:.2%}.",
    )
