"""Counter-Offer Worker: salvage affordable terms after DTI failure."""

from typing import Optional

from config import (
    DEFAULT_ANNUAL_INTEREST_RATE,
    MAX_DTI_RATIO,
    MAX_TENURE_MONTHS,
    build_kernel,
    kernel_function,
)
from shared_state import ApplicantState
from tools.counter_offer_tools import (
    compute_extended_tenure_option,
    compute_max_sanctionable_amount,
)


class CounterOfferAgentPlugin:
    """Semantic Kernel plugin surface for counter-offer tools."""

    @kernel_function(
        name="compute_max_sanctionable_amount",
        description="Find the largest affordable principal for the requested tenure.",
    )
    def compute_max_sanctionable_amount(
        self,
        monthly_income: float,
        existing_emis: float,
        annual_rate: float,
        tenure_months: int,
        max_dti: float = MAX_DTI_RATIO,
    ) -> float:
        return compute_max_sanctionable_amount(
            monthly_income, existing_emis, annual_rate, tenure_months, max_dti
        )

    @kernel_function(
        name="compute_extended_tenure_option",
        description="Find a tenure that fits the requested principal under the cap.",
    )
    def compute_extended_tenure_option(
        self,
        principal: float,
        annual_rate: float,
        monthly_income: float,
        existing_emis: float,
        max_allowed_tenure: int = MAX_TENURE_MONTHS,
        max_dti: float = MAX_DTI_RATIO,
    ) -> Optional[int]:
        return compute_extended_tenure_option(
            principal,
            annual_rate,
            monthly_income,
            existing_emis,
            max_allowed_tenure,
            max_dti,
        )


class CounterOfferAgent:
    """Worker invoked only when the requested EMI breaches the DTI cap."""

    NAME = "CounterOfferAgent"

    def __init__(self) -> None:
        self.kernel = build_kernel("counter_offer_tools", CounterOfferAgentPlugin())

    def process(
        self,
        state: ApplicantState,
        annual_rate: float = DEFAULT_ANNUAL_INTEREST_RATE,
        max_dti: float = MAX_DTI_RATIO,
    ) -> ApplicantState:
        data = state.parsed_data
        income = float(data["monthly_income"])
        existing_emis = float(data.get("existing_emis") or 0.0)
        requested = float(data["requested_amount"])
        tenure = int(data["requested_tenure_months"])
        state.log(
            self.NAME,
            "ACTIVATED",
            "Affordability failed; computing a salvage counter-offer.",
        )

        max_amount = compute_max_sanctionable_amount(
            income, existing_emis, annual_rate, tenure, max_dti
        )
        state.log(
            self.NAME,
            "compute_max_sanctionable_amount",
            f"Maximum sanctionable principal = INR {max_amount:,.2f} over {tenure} months",
        )
        extended_tenure = compute_extended_tenure_option(
            requested,
            annual_rate,
            income,
            existing_emis,
            MAX_TENURE_MONTHS,
            max_dti,
        )
        state.log(
            self.NAME,
            "compute_extended_tenure_option",
            f"Extended tenure option = {extended_tenure} months",
        )

        eligible_emi = round(max(0.0, income * max_dti - existing_emis), 2)
        if max_amount > 0:
            recommendation = (
                f"Reduce principal to INR {max_amount:,.2f} over {tenure} months "
                f"at {annual_rate:.2f}% p.a. (EMI within INR {eligible_emi:,.2f})."
            )
        else:
            recommendation = (
                "No counter-offer: existing obligations already consume the full "
                f"{max_dti:.0%} DTI cap."
            )
        if extended_tenure:
            recommendation += (
                f" Alternatively, retain the principal and extend tenure to "
                f"{extended_tenure} months."
            )

        state.counter_offer_details = {
            "eligible_monthly_emi": eligible_emi,
            "max_sanctionable_amount": max_amount,
            "extended_tenure_months": extended_tenure,
            "original_requested_amount": requested,
            "original_tenure_months": tenure,
            "annual_rate_percent": annual_rate,
            "recommendation": recommendation,
        }
        state.log(self.NAME, "COUNTER_OFFER_READY", recommendation)
        return state
