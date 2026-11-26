"""Deterministic counter-offer mathematics for affordability failures."""

import math
from typing import Optional

from config import kernel_function


def _max_permissible_emi(
    monthly_income: float, existing_emis: float, max_dti: float
) -> float:
    income = float(monthly_income)
    existing = float(existing_emis)
    if not math.isfinite(income) or income <= 0:
        raise ValueError("monthly_income must be positive")
    if existing < 0:
        raise ValueError("existing_emis must not be negative")
    if max_dti <= 0 or max_dti >= 1:
        raise ValueError("max_dti must be between 0 and 1")
    return max(0.0, income * float(max_dti) - existing)


def _monthly_rate(annual_rate: float) -> float:
    rate = float(annual_rate)
    if rate < 0:
        raise ValueError("annual_rate must not be negative")
    return rate / 12.0 / 100.0


@kernel_function(
    name="compute_max_sanctionable_amount",
    description=(
        "Reverse the reducing-balance EMI formula to find the largest principal "
        "that fits within the DTI cap for the requested tenure."
    ),
)
def compute_max_sanctionable_amount(
    monthly_income: float,
    existing_emis: float,
    annual_rate: float,
    tenure_months: int,
    max_dti: float = 0.40,
) -> float:
    """Return the maximum affordable principal, or 0.0 if none exists."""
    tenure = int(tenure_months)
    if tenure <= 0:
        raise ValueError("tenure_months must be positive")
    max_emi = _max_permissible_emi(monthly_income, existing_emis, max_dti)
    if max_emi <= 0:
        return 0.0
    rate = _monthly_rate(annual_rate)
    if rate == 0:
        principal = max_emi * tenure
    else:
        growth = (1.0 + rate) ** tenure
        principal = max_emi * (growth - 1.0) / (rate * growth)
    return round(principal, 2)


@kernel_function(
    name="compute_extended_tenure_option",
    description=(
        "Find the shortest tenure (up to the policy maximum) that fits the "
        "requested principal under the DTI cap, or None when impossible."
    ),
)
def compute_extended_tenure_option(
    principal: float,
    annual_rate: float,
    monthly_income: float,
    existing_emis: float,
    max_allowed_tenure: int = 84,
    max_dti: float = 0.40,
) -> Optional[int]:
    """Return an extended tenure in months, or None when no viable term exists."""
    principal = float(principal)
    if principal <= 0:
        raise ValueError("principal must be positive")
    if int(max_allowed_tenure) <= 0:
        raise ValueError("max_allowed_tenure must be positive")
    max_emi = _max_permissible_emi(monthly_income, existing_emis, max_dti)
    if max_emi <= 0:
        return None
    rate = _monthly_rate(annual_rate)
    if rate == 0:
        required = math.ceil(principal / max_emi)
    else:
        interest_only = principal * rate
        if interest_only >= max_emi:
            return None
        required = math.ceil(
            math.log(max_emi / (max_emi - interest_only)) / math.log(1.0 + rate)
        )
    return required if required <= int(max_allowed_tenure) else None
