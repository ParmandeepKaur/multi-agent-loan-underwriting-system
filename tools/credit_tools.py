"""In-memory credit bureau repository and deterministic risk banding."""

from typing import Any, Dict, List, Tuple

from config import kernel_function

_CREDIT_BUREAU: Dict[str, Dict[str, Any]] = {
    "APP001": {
        "applicant_id": "APP001",
        "applicant_name": "Rahul Sharma",
        "credit_score": 780,
        "defaults_last_12_months": 0,
        "active_npa": False,
        "active_loans": 1,
        "missed_payments_last_24_months": 0,
        "bureau_status": "ACTIVE",
    },
    "APP002": {
        "applicant_id": "APP002",
        "applicant_name": "Priya Nair",
        "credit_score": 640,
        "defaults_last_12_months": 0,
        "active_npa": False,
        "active_loans": 2,
        "missed_payments_last_24_months": 1,
        "bureau_status": "ACTIVE",
    },
    "APP003": {
        "applicant_id": "APP003",
        "applicant_name": "Arjun Verma",
        "credit_score": 450,
        "defaults_last_12_months": 1,
        "active_npa": True,
        "active_loans": 3,
        "missed_payments_last_24_months": 5,
        "bureau_status": "ACTIVE",
    },
    "APP004": {
        "applicant_id": "APP004",
        "applicant_name": "Meera Iyer",
        "credit_score": None,
        "defaults_last_12_months": 0,
        "active_npa": False,
        "active_loans": 0,
        "missed_payments_last_24_months": 0,
        "bureau_status": "NO_HISTORY",
    },
    "APP005": {
        "applicant_id": "APP005",
        "applicant_name": "Vikram Singh",
        "credit_score": 720,
        "defaults_last_12_months": 0,
        "active_npa": False,
        "active_loans": 4,
        "missed_payments_last_24_months": 0,
        "bureau_status": "ACTIVE",
    },
}


@kernel_function(
    name="query_credit_bureau",
    description=(
        "Look up the in-memory credit bureau record for an applicant id, "
        "including score, defaults, NPAs and active loan count."
    ),
)
def query_credit_bureau(applicant_id: str) -> Dict[str, Any]:
    """Return a copy of the bureau record, or a not-on-file placeholder."""
    record = _CREDIT_BUREAU.get(str(applicant_id).strip().upper())
    if record is None:
        return {
            "found": False,
            "applicant_id": applicant_id,
            "credit_score": None,
            "defaults_last_12_months": 0,
            "active_npa": False,
            "active_loans": 0,
            "missed_payments_last_24_months": 0,
            "bureau_status": "NOT_ON_FILE",
        }
    result = dict(record)
    result["found"] = True
    return result


@kernel_function(
    name="evaluate_credit_risk",
    description=(
        "Classify a bureau record as LOW_RISK, MEDIUM_RISK or HIGH_RISK with "
        "explicit reason strings for the audit trail."
    ),
)
def evaluate_credit_risk(bureau_record: Dict[str, Any]) -> Tuple[str, List[str]]:
    """Apply deterministic risk rules to a bureau record."""
    if not bureau_record or not bureau_record.get("found", False):
        if bureau_record.get("bureau_status") == "NO_HISTORY":
            return "MEDIUM_RISK", ["Bureau file exists but has no credit score history"]
        return "MEDIUM_RISK", ["No credit bureau record on file"]

    reasons: List[str] = []
    score = bureau_record.get("credit_score")

    if bureau_record.get("active_npa"):
        reasons.append("Active non-performing asset (NPA) reported")
    defaults = int(bureau_record.get("defaults_last_12_months", 0) or 0)
    if defaults > 0:
        reasons.append(f"Default in last 12 months ({defaults} instance(s))")
    if score is not None and float(score) < 550:
        reasons.append(f"Credit score {score} is below the 550 high-risk floor")
    if reasons:
        return "HIGH_RISK", reasons

    if score is None:
        reasons.append("No credit score available")
    else:
        if float(score) < 700:
            reasons.append(f"Credit score {score} is below the 700 low-risk band")
        missed = int(bureau_record.get("missed_payments_last_24_months", 0) or 0)
        if missed >= 2:
            reasons.append(f"{missed} missed payments in the last 24 months")
        active_loans = int(bureau_record.get("active_loans", 0) or 0)
        if active_loans >= 3:
            reasons.append(f"{active_loans} active loans indicate elevated leverage")
    if reasons:
        return "MEDIUM_RISK", reasons
    return "LOW_RISK", [
        f"Credit score {score} with no defaults or NPAs in the last 12 months"
    ]
