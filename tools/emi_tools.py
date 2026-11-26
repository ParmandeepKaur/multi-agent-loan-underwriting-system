"""Deterministic reducing-balance EMI mathematics."""

from typing import Any, Dict

from config import kernel_function


def _monthly_rate(annual_rate: float) -> float:
    if annual_rate < 0:
        raise ValueError("annual_rate must not be negative")
    return annual_rate / 12.0 / 100.0


@kernel_function(
    name="compute_reducing_balance_emi",
    description=(
        "Compute the exact reducing-balance EMI from principal, annual interest "
        "rate in percent, and tenure in months. Zero-rate loans are supported."
    ),
)
def compute_reducing_balance_emi(
    principal: float, annual_rate: float, tenure_months: int
) -> float:
    """Return EMI rounded to paise using E = P*r*(1+r)^n / ((1+r)^n - 1)."""
    principal = float(principal)
    tenure = int(tenure_months)
    if principal <= 0:
        raise ValueError("principal must be positive")
    if tenure <= 0:
        raise ValueError("tenure_months must be positive")
    rate = _monthly_rate(float(annual_rate))
    if rate == 0:
        emi = principal / tenure
    else:
        growth = (1.0 + rate) ** tenure
        emi = principal * rate * growth / (growth - 1.0)
    return round(emi, 2)


@kernel_function(
    name="generate_amortization_summary",
    description=(
        "Summarize total payable, total interest and interest-to-principal ratio "
        "for a reducing-balance loan."
    ),
)
def generate_amortization_summary(
    principal: float, annual_rate: float, tenure_months: int, emi: float
) -> Dict[str, Any]:
    """Return a deterministic amortization summary for the sanctioned terms."""
    principal = float(principal)
    tenure = int(tenure_months)
    if principal <= 0:
        raise ValueError("principal must be positive")
    if tenure <= 0:
        raise ValueError("tenure_months must be positive")
    if float(emi) <= 0:
        raise ValueError("emi must be positive")
    _monthly_rate(float(annual_rate))
    total_payable = round(float(emi) * tenure, 2)
    total_interest = round(total_payable - principal, 2)
    return {
        "principal": round(principal, 2),
        "annual_rate_percent": round(float(annual_rate), 4),
        "tenure_months": tenure,
        "emi": round(float(emi), 2),
        "total_payable": total_payable,
        "total_interest": total_interest,
        "interest_to_principal_ratio": round(total_interest / principal, 4),
    }
