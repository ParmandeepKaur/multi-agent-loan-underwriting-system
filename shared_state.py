"""In-memory shared blackboard passed between all underwriting agents."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ApplicantState:
    """Single mutable record shared by the manager and every worker agent."""

    applicant_id: str = "UNKNOWN"
    raw_text: str = ""
    parsed_data: Dict[str, Any] = field(default_factory=dict)
    is_income_missing: bool = False
    credit_bureau_data: Dict[str, Any] = field(default_factory=dict)
    credit_risk_verdict: Optional[str] = None
    computed_emi: Optional[float] = None
    amortization_details: Dict[str, Any] = field(default_factory=dict)
    dti_ratio: Optional[float] = None
    affordability_passed: Optional[bool] = None
    counter_offer_details: Dict[str, Any] = field(default_factory=dict)
    final_decision: str = "PENDING"
    decision_rationale: str = ""
    audit_trail: List[Dict[str, Any]] = field(default_factory=list)

    def log(self, agent: str, action: str, detail: str = "") -> None:
        """Append an immutable step record to the shared audit trail."""
        self.audit_trail.append(
            {
                "step": len(self.audit_trail) + 1,
                "timestamp": _utc_now(),
                "agent": agent,
                "action": action,
                "detail": detail,
            }
        )
