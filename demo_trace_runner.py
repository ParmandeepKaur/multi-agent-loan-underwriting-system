"""Runnable demonstration of the three required underwriting scenarios.

Prints every routing step and memory mutation, and appends the same trace to
run_log.txt (append-only) with UTC timestamps.
"""

import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents.underwriting_manager import (
    UnderwritingManager,
    compile_underwriting_dossier,
)
from shared_state import ApplicantState

LOG_PATH = "run_log.txt"

SCENARIOS = [
    (
        "1. SANCTION - clean high-income applicant",
        "Applicant ID: APP001 | Name: Rahul Sharma | Monthly Income: Rs. 1,50,000 | "
        "Existing EMIs: Rs. 10,000 | Requested Amount: Rs. 5,00,000 | Tenure: 36 months",
    ),
    (
        "2. DECLINE + COUNTER-OFFER - requested EMI breaches 40% DTI",
        "Applicant ID: APP002 | Name: Priya Nair | Monthly Income: Rs. 40,000 | "
        "Existing EMIs: Rs. 8,000 | Requested Amount: Rs. 15,00,000 | Tenure: 24 months",
    ),
    (
        "3. REFER - mandatory income field omitted from application",
        "Applicant ID: APP003 | Name: Arjun Verma | Existing EMIs: Rs. 12,000 | "
        "Requested Amount: Rs. 8,00,000 | Tenure: 24 months",
    ),
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _render_block(
    index: int, title: str, raw_text: str, state: ApplicantState
) -> str:
    lines = [
        "#" * 78,
        f"RUN {index}/{len(SCENARIOS)} | {_utc_now()}",
        f"SCENARIO: {title}",
        f"RAW INPUT: {raw_text}",
        "-" * 78,
        "EXECUTION TRACE (manager-worker routing + shared memory mutations)",
    ]
    for entry in state.audit_trail:
        lines.append(
            f"[{entry['timestamp']}] STEP {entry['step']:>2} | {entry['agent']} | "
            f"{entry['action']} | {entry['detail']}"
        )
    lines.extend(
        [
            "-" * 78,
            f"FINAL VERDICT: {state.final_decision}",
            f"APPLICANT: {state.applicant_id}",
            f"EMI: {state.computed_emi}",
            f"DTI: {state.dti_ratio}",
            f"CREDIT VERDICT: {state.credit_risk_verdict}",
            f"AFFORDABILITY PASSED: {state.affordability_passed}",
            f"COUNTER-OFFER: {state.counter_offer_details or 'none'}",
            f"RATIONALE: {state.decision_rationale}",
            "-" * 78,
            "AUDIT DOSSIER:",
            compile_underwriting_dossier(asdict(state)),
            "=" * 78,
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    manager = UnderwritingManager()
    blocks = []
    for index, (title, raw_text) in enumerate(SCENARIOS, start=1):
        state = manager.process_application(raw_text)
        block = _render_block(index, title, raw_text, state)
        blocks.append(block)
        print(block)

    with open(LOG_PATH, "a", encoding="utf-8") as log_file:
        for block in blocks:
            log_file.write(block + "\n")
    print(f"Trace appended to {LOG_PATH}")


if __name__ == "__main__":
    main()
