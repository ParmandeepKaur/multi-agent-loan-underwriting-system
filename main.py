"""Interactive entry point: run one loan application through the agent pipeline."""

import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents.underwriting_manager import (
    UnderwritingManager,
    compile_underwriting_dossier,
)

SAMPLE_APPLICATION = (
    "Applicant ID: APP001 | Name: Rahul Sharma | Monthly Income: Rs. 1,50,000 | "
    "Existing EMIs: Rs. 10,000 | Requested Amount: Rs. 5,00,000 | Tenure: 36 months"
)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    manager = UnderwritingManager()
    state = manager.process_application(SAMPLE_APPLICATION)
    print(compile_underwriting_dossier(asdict(state)))
    print("\nAUDIT TRAIL")
    print("-" * 64)
    for entry in state.audit_trail:
        print(
            f"[{entry['timestamp']}] {entry['step']:>2}. "
            f"{entry['agent']} | {entry['action']} | {entry['detail']}"
        )


if __name__ == "__main__":
    main()
