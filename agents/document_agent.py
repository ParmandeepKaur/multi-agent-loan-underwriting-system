"""Document Agent: deterministic ingestion and income-evidence validation."""

from typing import Tuple

from config import build_kernel, kernel_function
from shared_state import ApplicantState
from tools.document_tools import parse_application_text, validate_income_presence


class DocumentAgentPlugin:
    """Semantic Kernel plugin surface for the document tools."""

    @kernel_function(
        name="parse_application_text",
        description="Extract structured fields from a raw loan application.",
    )
    def parse_application_text(self, raw_text: str) -> dict:
        return parse_application_text(raw_text)

    @kernel_function(
        name="validate_income_presence",
        description="Validate income evidence and flag missing income.",
    )
    def validate_income_presence(self, data: dict) -> Tuple[bool, str]:
        return validate_income_presence(data)


class DocumentAgent:
    """Worker that converts raw applicant text into the shared state record."""

    NAME = "DocumentAgent"

    def __init__(self) -> None:
        self.kernel = build_kernel("document_tools", DocumentAgentPlugin())

    def process(self, state: ApplicantState) -> ApplicantState:
        state.log(
            self.NAME,
            "ACTIVATED",
            "Parsing raw application text and checking income evidence.",
        )
        parsed = parse_application_text(state.raw_text)
        state.parsed_data = parsed
        state.applicant_id = parsed.get("applicant_id") or state.applicant_id
        state.log(
            self.NAME,
            "parse_application_text",
            (
                f"id={parsed.get('applicant_id')} name={parsed.get('applicant_name')} "
                f"income={parsed.get('monthly_income')} emis={parsed.get('existing_emis')} "
                f"amount={parsed.get('requested_amount')} "
                f"tenure={parsed.get('requested_tenure_months')}"
            ),
        )
        income_ok, message = validate_income_presence(parsed)
        state.is_income_missing = not income_ok
        state.log(self.NAME, "validate_income_presence", message)
        return state
