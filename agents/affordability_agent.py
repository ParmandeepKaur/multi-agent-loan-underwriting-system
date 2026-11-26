"""Affordability Agent: DTI computation against the enterprise policy cap."""

from typing import Tuple

from config import MAX_DTI_RATIO, build_kernel, kernel_function
from shared_state import ApplicantState
from tools.affordability_tools import (
    calculate_dti_ratio,
    evaluate_affordability_threshold,
)


class AffordabilityAgentPlugin:
    """Semantic Kernel plugin surface for affordability tools."""

    @kernel_function(
        name="calculate_dti_ratio",
        description="Compute DTI from income, existing EMIs and proposed EMI.",
    )
    def calculate_dti_ratio(
        self, monthly_income: float, existing_emis: float, new_emi: float
    ) -> float:
        return calculate_dti_ratio(monthly_income, existing_emis, new_emi)

    @kernel_function(
        name="evaluate_affordability_threshold",
        description="Check DTI against the maximum permissible cap.",
    )
    def evaluate_affordability_threshold(
        self, dti_ratio: float, max_dti_threshold: float = MAX_DTI_RATIO
    ) -> Tuple[bool, str]:
        return evaluate_affordability_threshold(dti_ratio, max_dti_threshold)


class AffordabilityAgent:
    """Worker that decides whether the requested EMI fits the income profile."""

    NAME = "AffordabilityAgent"

    def __init__(self) -> None:
        self.kernel = build_kernel("affordability_tools", AffordabilityAgentPlugin())

    def process(
        self, state: ApplicantState, max_dti: float = MAX_DTI_RATIO
    ) -> ApplicantState:
        data = state.parsed_data
        income = float(data["monthly_income"])
        existing_emis = float(data.get("existing_emis") or 0.0)
        new_emi = float(state.computed_emi)
        state.log(
            self.NAME,
            "ACTIVATED",
            f"income={income} existing_emis={existing_emis} new_emi={new_emi}",
        )
        dti = calculate_dti_ratio(income, existing_emis, new_emi)
        state.dti_ratio = dti
        state.log(self.NAME, "calculate_dti_ratio", f"DTI = {dti}")
        passed, message = evaluate_affordability_threshold(dti, max_dti)
        state.affordability_passed = passed
        state.log(self.NAME, "evaluate_affordability_threshold", message)
        return state
