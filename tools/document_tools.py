"""Deterministic document-ingestion tools. No LLM is used for parsing."""

import json
import re
from typing import Any, Dict, Optional, Tuple

from config import kernel_function

APPLICATION_FIELDS = (
    "applicant_id",
    "applicant_name",
    "monthly_income",
    "existing_emis",
    "requested_amount",
    "requested_tenure_months",
)

_MONEY_RE = (
    r"(?:₹|rs\.?|inr)?\s*([\d]+(?:,\d{2,3})*(?:\.\d+)?)\s*"
    r"(lakh|lakhs|lac|crore|crores)?"
)

_INCOME_LABEL = r"monthly\s+income|net\s+take[\s-]?home|take[\s-]?home|income|salary"
_EMI_LABEL = r"existing\s+emis?|current\s+emis?|existing\s+obligations?|obligations?"
_AMOUNT_LABEL = r"requested\s+amount|loan\s+amount|amount\s+requested|requested\s+loan"
_TENURE_RE = re.compile(
    r"(?:tenure|duration|period)\s*(?:of|is|was|:|=|-)?\s*(\d+)\s*(?:months?|mo)?",
    re.IGNORECASE,
)
_ID_RE = re.compile(
    r"(?:applicant\s*id|app\s*id|app_id)\s*(?:of|is|:|=|-)?\s*([A-Za-z0-9_-]+)",
    re.IGNORECASE,
)
_NAME_RE = re.compile(
    r"(?:applicant\s*name|name)\s*(?:of|is|:|=|-)?\s*"
    r"([A-Za-z][A-Za-z .'\-]{0,60}?)(?=\s*[|,;\n]|\s*$)",
    re.IGNORECASE,
)

_JSON_ALIASES = {
    "applicant_id": ("applicant_id", "id", "app_id"),
    "applicant_name": ("applicant_name", "name"),
    "monthly_income": ("monthly_income", "income", "salary", "net_monthly_income"),
    "existing_emis": ("existing_emis", "existing_emi", "current_emis", "obligations"),
    "requested_amount": ("requested_amount", "loan_amount", "amount"),
    "requested_tenure_months": ("requested_tenure_months", "tenure_months", "tenure"),
}


def _parse_money(match: Optional[re.Match]) -> Optional[float]:
    if match is None:
        return None
    value = float(match.group(1).replace(",", ""))
    unit = (match.group(2) or "").lower()
    if unit in ("lakh", "lakhs", "lac"):
        value *= 100_000
    elif unit in ("crore", "crores"):
        value *= 10_000_000
    return round(value, 2)


def _find_amount(raw_text: str, label_pattern: str) -> Optional[float]:
    pattern = (
        rf"(?:{label_pattern})\s*(?:of|is|was|:|=|-)?\s*{_MONEY_RE}"
    )
    return _parse_money(re.search(pattern, raw_text, re.IGNORECASE))


def _normalize_json(payload: Dict[str, Any]) -> Dict[str, Any]:
    normalized: Dict[str, Any] = {}
    for field, aliases in _JSON_ALIASES.items():
        value = None
        for alias in aliases:
            if alias in payload and payload[alias] not in (None, ""):
                value = payload[alias]
                break
        if field in (
            "monthly_income",
            "existing_emis",
            "requested_amount",
            "requested_tenure_months",
        ):
            if isinstance(value, str):
                value = value.replace(",", "").strip()
            try:
                value = float(value) if value is not None else None
            except (TypeError, ValueError):
                value = None
            if field == "requested_tenure_months" and value is not None:
                value = int(value)
        elif value is not None:
            value = str(value).strip()
        normalized[field] = value
    return normalized


@kernel_function(
    name="parse_application_text",
    description=(
        "Extract applicant id, name, monthly income, existing EMIs, requested "
        "amount and tenure from raw plain-text or JSON loan applications."
    ),
)
def parse_application_text(raw_text: str) -> Dict[str, Any]:
    """Deterministically parse a raw loan application into a typed field map.

    Supports free text with INR/Rs./₹ markers and JSON payloads. Absent
    fields are returned as None, never as guessed or zero-filled values.
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        return {field: None for field in APPLICATION_FIELDS}

    stripped = raw_text.strip()
    if stripped.startswith("{"):
        try:
            return _normalize_json(json.loads(stripped))
        except (json.JSONDecodeError, TypeError):
            pass

    tenure_match = _TENURE_RE.search(stripped)
    id_match = _ID_RE.search(stripped)
    name_match = _NAME_RE.search(stripped)

    return {
        "applicant_id": id_match.group(1) if id_match else None,
        "applicant_name": name_match.group(1).strip() if name_match else None,
        "monthly_income": _find_amount(stripped, _INCOME_LABEL),
        "existing_emis": _find_amount(stripped, _EMI_LABEL),
        "requested_amount": _find_amount(stripped, _AMOUNT_LABEL),
        "requested_tenure_months": int(tenure_match.group(1)) if tenure_match else None,
    }


@kernel_function(
    name="validate_income_presence",
    description=(
        "Check whether a positive monthly income was stated. Sets "
        "missing_income_flag on the data map when income is absent or invalid."
    ),
)
def validate_income_presence(data: Dict[str, Any]) -> Tuple[bool, str]:
    """Validate income evidence and mutate the record with a missing flag."""
    income = data.get("monthly_income")
    if income is None:
        data["missing_income_flag"] = True
        return False, "Missing income documentation; cannot assume income."
    try:
        income_value = float(income)
    except (TypeError, ValueError):
        data["missing_income_flag"] = True
        return False, "Stated income is not a valid number; cannot assume income."
    if income_value <= 0:
        data["missing_income_flag"] = True
        return False, "Stated income must be positive; cannot assume income."
    data["missing_income_flag"] = False
    return True, f"Income evidence present: INR {income_value:,.2f} per month."
