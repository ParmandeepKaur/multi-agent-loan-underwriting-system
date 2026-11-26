"""Underwriting Manager: gatekeeper and manager-worker orchestrator."""

from dataclasses import asdict
from typing import Any, Dict

from config import (
    DEFAULT_ANNUAL_INTEREST_RATE,
    MAX_DTI_RATIO,
    build_kernel,
    kernel_function,
)
from agents.affordability_agent import AffordabilityAgent
from agents.counter_offer_agent import CounterOfferAgent
from agents.credit_agent import CreditAgent
from agents.document_agent import DocumentAgent
from agents.emi_agent import EmiAgent
from shared_state import ApplicantState


def _money(value: Any) -> str:
    if value is None:
        return "n/a"
    try:
        return f"INR {float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


@kernel_function(
    name="audit_state_completeness",
    description=(
        "Verify that every field required for a defensible final decision is "
        "present and internally consistent."
    ),
)
def audit_state_completeness(state: Dict[str, Any]) -> bool:
    """Return True only when the shared record is complete and consistent."""
    if not isinstance(state, dict):
        return False
    parsed = state.get("parsed_data") or {}
    required_numbers = ("monthly_income", "requested_amount")
    for field in required_numbers:
        value = parsed.get(field)
        if value is None or float(value) <= 0:
            return False
    tenure = parsed.get("requested_tenure_months")
    if tenure is None or int(tenure) <= 0:
        return False
    if state.get("is_income_missing"):
        return False
    if not state.get("credit_bureau_data"):
        return False
    if state.get("computed_emi") is None or float(state["computed_emi"]) <= 0:
        return False
    if state.get("dti_ratio") is None:
        return False
    if state.get("affordability_passed") is None:
        return False
    return True


@kernel_function(
    name="compile_underwriting_dossier",
    description=(
        "Format the shared state into an enterprise underwriting memo suitable "
        "for credit committee review."
    ),
)
def compile_underwriting_dossier(state: Dict[str, Any]) -> str:
    """Render the final audited memo from the shared blackboard record."""
    if not isinstance(state, dict):
        return "INVALID STATE: dossier cannot be compiled."
    parsed = state.get("parsed_data") or {}
    credit = state.get("credit_bureau_data") or {}
    amort = state.get("amortization_details") or {}
    counter = state.get("counter_offer_details") or {}

    lines = [
        "=" * 64,
        "LOAN UNDERWRITING DOSSIER",
        "=" * 64,
        f"Applicant        : {parsed.get('applicant_name') or 'Unknown'} "
        f"({state.get('applicant_id') or parsed.get('applicant_id') or 'UNKNOWN'})",
        f"Requested        : {_money(parsed.get('requested_amount'))} over "
        f"{parsed.get('requested_tenure_months') or 'n/a'} months",
        f"Stated income    : {_money(parsed.get('monthly_income'))} / month",
        f"Existing EMIs    : {_money(parsed.get('existing_emis') or 0.0)} / month",
        f"Credit verdict   : {state.get('credit_risk_verdict') or 'n/a'} "
        f"(score {credit.get('credit_score', 'n/a')}, status "
        f"{credit.get('bureau_status', 'n/a')})",
        f"Computed EMI     : {_money(state.get('computed_emi'))}",
        f"Total payable    : {_money(amort.get('total_payable'))}",
        f"Total interest   : {_money(amort.get('total_interest'))}",
        f"DTI ratio        : "
        + (
            f"{float(state['dti_ratio']):.2%}"
            if state.get("dti_ratio") is not None
            else "n/a"
        ),
        f"Affordability    : "
        + (
            "PASS"
            if state.get("affordability_passed") is True
            else "FAIL" if state.get("affordability_passed") is False else "n/a"
        ),
    ]
    if counter:
        lines.extend(
            [
                f"Counter-offer    : {_money(counter.get('max_sanctionable_amount'))} "
                f"over {counter.get('original_tenure_months')} months",
                f"Counter tenure   : {counter.get('extended_tenure_months') or 'not viable'}",
                f"Recommendation   : {counter.get('recommendation')}",
            ]
        )
    lines.extend(
        [
            f"FINAL DECISION   : {state.get('final_decision', 'PENDING')}",
            "Rationale        :",
            str(state.get("decision_rationale") or "No rationale recorded."),
            "=" * 64,
        ]
    )
    return "\n".join(lines)


class ManagerPlugin:
    """Semantic Kernel plugin surface for the manager's audit functions."""

    @kernel_function(
        name="audit_state_completeness",
        description="Verify that the shared state is complete before decisioning.",
    )
    def audit_state_completeness(self, state: dict) -> bool:
        return audit_state_completeness(state)

    @kernel_function(
        name="compile_underwriting_dossier",
        description="Compile the final underwriting memo from shared state.",
    )
    def compile_underwriting_dossier(self, state: dict) -> str:
        return compile_underwriting_dossier(state)


class UnderwritingManager:
    """Manager-Worker coordinator owning the shared in-memory blackboard."""

    NAME = "UnderwritingManager"

    def __init__(
        self,
        annual_rate: float = DEFAULT_ANNUAL_INTEREST_RATE,
        max_dti: float = MAX_DTI_RATIO,
    ) -> None:
        self.annual_rate = float(annual_rate)
        self.max_dti = float(max_dti)
        self.kernel = build_kernel("underwriting_manager", ManagerPlugin())
        self.document_agent = DocumentAgent()
        self.credit_agent = CreditAgent()
        self.emi_agent = EmiAgent()
        self.affordability_agent = AffordabilityAgent()
        self.counter_offer_agent = CounterOfferAgent()

    def process_application(self, raw_text: str) -> ApplicantState:
        state = ApplicantState(raw_text=raw_text)
        state.log(
            self.NAME,
            "WORKFLOW_START",
            "Application received; opening in-memory underwriting file.",
        )

        self.document_agent.process(state)

        if state.is_income_missing:
            state.final_decision = "REFER"
            state.decision_rationale = (
                "Missing income documentation; cannot assume income. The workflow "
                "was halted immediately after document extraction, before credit, "
                "EMI, or affordability analysis, so no invented income figure could "
                "influence the decision. A human underwriter must obtain a salary "
                "slip, bank statement, or ITR before the file can be re-underwritten."
            )
            state.log(
                self.NAME,
                "GATE_HALT",
                "Mandatory income missing; verdict set to REFER without delegation.",
            )
            return self._finalize(state)

        requested = state.parsed_data.get("requested_amount")
        tenure = state.parsed_data.get("requested_tenure_months")
        if requested is None or float(requested) <= 0 or not tenure or int(tenure) <= 0:
            state.final_decision = "REFER"
            state.decision_rationale = (
                "Incomplete application data: requested amount and tenure must be "
                "positive and explicitly stated. The workflow was halted before any "
                "financial computation because the loan terms cannot be reconstructed "
                "without guessing. A human underwriter must confirm the requested "
                "amount and repayment tenure."
            )
            state.log(
                self.NAME,
                "GATE_HALT",
                "Requested amount or tenure missing/invalid; verdict set to REFER.",
            )
            return self._finalize(state)

        self.credit_agent.process(state)
        if state.credit_risk_verdict == "HIGH_RISK":
            state.final_decision = "DECLINE"
            state.decision_rationale = (
                "Declined on credit-history grounds. The credit bureau record shows "
                "high-risk evidence "
                f"({state.credit_risk_verdict}) that breaches the enterprise credit "
                "policy. A counter-offer is not appropriate because the rejection is "
                "driven by repayment behaviour rather than loan affordability; the "
                "applicant may reapply after clearing the reported default/NPA."
            )
            state.log(
                self.NAME,
                "DECISION_DECLINE",
                "High-risk credit profile; no counter-offer generated.",
            )
            return self._finalize(state)

        self.emi_agent.process(state, annual_rate=self.annual_rate)
        self.affordability_agent.process(state, max_dti=self.max_dti)

        if state.affordability_passed is False:
            if state.credit_risk_verdict != "HIGH_RISK":
                self.counter_offer_agent.process(
                    state, annual_rate=self.annual_rate, max_dti=self.max_dti
                )
            state.final_decision = "DECLINE"
            counter_note = (
                "The application is salvageable: the Counter-Offer Worker has "
                "computed the maximum sanctionable principal and the extended-tenure "
                "alternative shown in the dossier. The applicant can accept the "
                "counter-offer or reduce existing obligations and reapply."
                if state.counter_offer_details
                else "A counter-offer is not appropriate for a high-risk credit "
                "profile; the applicant may reapply after clearing the reported "
                "default/NPA."
            )
            state.decision_rationale = (
                "Declined at the requested terms because the proposed EMI breaches "
                f"the {self.max_dti:.0%} debt-to-income cap. {counter_note}"
            )
            state.log(
                self.NAME,
                "DECISION_DECLINE",
                "DTI failure; counter-offer attached for applicant negotiation.",
            )
            return self._finalize(state)

        if not audit_state_completeness(asdict(state)):
            state.final_decision = "REFER"
            state.decision_rationale = (
                "The shared underwriting record failed the manager's completeness "
                "audit, so no automated sanction can be issued. The file is referred "
                "to a human underwriter to resolve the missing or inconsistent fields."
            )
            state.log(
                self.NAME,
                "audit_state_completeness",
                "State failed final consistency audit; verdict set to REFER.",
            )
            return self._finalize(state)

        state.final_decision = "SANCTION"
        condition = (
            " Credit is medium risk and must be priced or monitored accordingly."
            if state.credit_risk_verdict == "MEDIUM_RISK"
            else ""
        )
        state.decision_rationale = (
            "Sanctioned because income evidence is complete, the credit bureau "
            f"verdict is {state.credit_risk_verdict}, and the proposed EMI of "
            f"INR {state.computed_emi:,.2f} keeps the debt-to-income ratio at "
            f"{state.dti_ratio:.2%}, inside the {self.max_dti:.0%} policy cap. "
            "All figures were produced by deterministic tools, so the decision is "
            f"reproducible and auditable.{condition}"
        )
        state.log(
            self.NAME,
            "audit_state_completeness",
            "State is complete and internally consistent.",
        )
        state.log(
            self.NAME,
            "DECISION_SANCTION",
            f"EMI INR {state.computed_emi:,.2f}; DTI {state.dti_ratio:.2%}.",
        )
        return self._finalize(state)

    def _finalize(self, state: ApplicantState) -> ApplicantState:
        if state.final_decision == "PENDING":
            state.final_decision = "REFER"
            state.decision_rationale = (
                "Workflow terminated without a definitive decision; referred for "
                "manual review."
            )
        dossier = compile_underwriting_dossier(asdict(state))
        state.log(
            self.NAME,
            "compile_underwriting_dossier",
            f"Final verdict {state.final_decision}; memo compiled ({len(dossier)} chars).",
        )
        state.log(self.NAME, "WORKFLOW_END", f"Final decision = {state.final_decision}")
        return state
