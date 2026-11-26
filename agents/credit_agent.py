"""Credit-History Agent: bureau lookup and deterministic risk banding."""

from typing import List, Tuple

from config import build_kernel, kernel_function
from shared_state import ApplicantState
from tools.credit_tools import evaluate_credit_risk, query_credit_bureau


class CreditAgentPlugin:
    """Semantic Kernel plugin surface for credit tools."""

    @kernel_function(
        name="query_credit_bureau",
        description="Fetch the in-memory credit bureau record for an applicant.",
    )
    def query_credit_bureau(self, applicant_id: str) -> dict:
        return query_credit_bureau(applicant_id)

    @kernel_function(
        name="evaluate_credit_risk",
        description="Classify a bureau record into a risk band with reasons.",
    )
    def evaluate_credit_risk(self, bureau_record: dict) -> Tuple[str, List[str]]:
        return evaluate_credit_risk(bureau_record)


class CreditAgent:
    """Worker that enriches the application with credit-risk evidence."""

    NAME = "CreditHistoryAgent"

    def __init__(self) -> None:
        self.kernel = build_kernel("credit_tools", CreditAgentPlugin())

    def process(self, state: ApplicantState) -> ApplicantState:
        state.log(
            self.NAME,
            "ACTIVATED",
            f"Querying credit bureau for applicant_id={state.applicant_id}",
        )
        record = query_credit_bureau(state.applicant_id)
        state.credit_bureau_data = record
        state.log(
            self.NAME,
            "query_credit_bureau",
            (
                f"found={record.get('found')} score={record.get('credit_score')} "
                f"status={record.get('bureau_status')} "
                f"defaults_12m={record.get('defaults_last_12_months')} "
                f"active_npa={record.get('active_npa')}"
            ),
        )
        verdict, reasons = evaluate_credit_risk(record)
        state.credit_risk_verdict = verdict
        state.log(
            self.NAME,
            "evaluate_credit_risk",
            f"{verdict}: " + "; ".join(reasons),
        )
        return state
