"""EMI Computation Agent: exact reducing-balance arithmetic and amortization."""

from config import DEFAULT_ANNUAL_INTEREST_RATE, build_kernel, kernel_function
from shared_state import ApplicantState
from tools.emi_tools import (
    compute_reducing_balance_emi,
    generate_amortization_summary,
)


class EmiAgentPlugin:
    """Semantic Kernel plugin surface for the EMI tools."""

    @kernel_function(
        name="compute_reducing_balance_emi",
        description="Compute exact reducing-balance EMI for principal and tenure.",
    )
    def compute_reducing_balance_emi(
        self, principal: float, annual_rate: float, tenure_months: int
    ) -> float:
        return compute_reducing_balance_emi(principal, annual_rate, tenure_months)

    @kernel_function(
        name="generate_amortization_summary",
        description="Summarize total payable, interest and interest ratio.",
    )
    def generate_amortization_summary(
        self,
        principal: float,
        annual_rate: float,
        tenure_months: int,
        emi: float,
    ) -> dict:
        return generate_amortization_summary(
            principal, annual_rate, tenure_months, emi
        )


class EmiAgent:
    """Worker that computes EMI and amortization deterministically."""

    NAME = "EMIComputationAgent"

    def __init__(self) -> None:
        self.kernel = build_kernel("emi_tools", EmiAgentPlugin())

    def process(
        self,
        state: ApplicantState,
        annual_rate: float = DEFAULT_ANNUAL_INTEREST_RATE,
    ) -> ApplicantState:
        data = state.parsed_data
        principal = float(data["requested_amount"])
        tenure = int(data["requested_tenure_months"])
        state.log(
            self.NAME,
            "ACTIVATED",
            f"Computing EMI for principal={principal} rate={annual_rate}% tenure={tenure}",
        )
        emi = compute_reducing_balance_emi(principal, annual_rate, tenure)
        state.computed_emi = emi
        state.log(self.NAME, "compute_reducing_balance_emi", f"EMI = INR {emi:,.2f}")
        summary = generate_amortization_summary(principal, annual_rate, tenure, emi)
        state.amortization_details = summary
        state.log(
            self.NAME,
            "generate_amortization_summary",
            (
                f"total_payable={summary['total_payable']} "
                f"total_interest={summary['total_interest']} "
                f"interest_ratio={summary['interest_to_principal_ratio']}"
            ),
        )
        return state
