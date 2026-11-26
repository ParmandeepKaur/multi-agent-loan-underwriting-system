"""End-to-end and tool-level tests for the multi-agent loan underwriting system."""

import math
import sys
import unittest
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents.underwriting_manager import (
    UnderwritingManager,
    audit_state_completeness,
)
from tools.affordability_tools import (
    calculate_dti_ratio,
    evaluate_affordability_threshold,
)
from tools.counter_offer_tools import (
    compute_extended_tenure_option,
    compute_max_sanctionable_amount,
)
from tools.credit_tools import evaluate_credit_risk, query_credit_bureau
from tools.document_tools import parse_application_text, validate_income_presence
from tools.emi_tools import (
    compute_reducing_balance_emi,
    generate_amortization_summary,
)

SCENARIO_SANCTION = (
    "Applicant ID: APP001 | Name: Rahul Sharma | Monthly Income: Rs. 1,50,000 | "
    "Existing EMIs: Rs. 10,000 | Requested Amount: Rs. 5,00,000 | Tenure: 36 months"
)

SCENARIO_DECLINE_COUNTER = (
    "Applicant ID: APP002 | Name: Priya Nair | Monthly Income: Rs. 40,000 | "
    "Existing EMIs: Rs. 8,000 | Requested Amount: Rs. 15,00,000 | Tenure: 24 months"
)

SCENARIO_REFER = (
    "Applicant ID: APP003 | Name: Arjun Verma | Existing EMIs: Rs. 12,000 | "
    "Requested Amount: Rs. 8,00,000 | Tenure: 24 months"
)


class UnderwritingScenarioTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = UnderwritingManager()

    def test_scenario_1_sanction(self) -> None:
        state = self.manager.process_application(SCENARIO_SANCTION)

        self.assertEqual(state.final_decision, "SANCTION")
        self.assertEqual(state.applicant_id, "APP001")
        self.assertEqual(state.credit_risk_verdict, "LOW_RISK")
        self.assertTrue(state.affordability_passed)
        self.assertFalse(state.is_income_missing)
        self.assertIsNotNone(state.computed_emi)
        self.assertGreater(state.computed_emi, 16000)
        self.assertLess(state.computed_emi, 17000)
        self.assertLess(state.dti_ratio, 0.40)
        self.assertEqual(state.counter_offer_details, {})
        self.assertGreater(
            state.amortization_details["total_payable"],
            state.parsed_data["requested_amount"],
        )
        self.assertTrue(
            audit_state_completeness(asdict(state)),
            "Sanctioned state must pass the manager's completeness audit",
        )
        agents = {entry["agent"] for entry in state.audit_trail}
        self.assertIn("DocumentAgent", agents)
        self.assertIn("CreditHistoryAgent", agents)
        self.assertIn("EMIComputationAgent", agents)
        self.assertIn("AffordabilityAgent", agents)
        self.assertNotIn("CounterOfferAgent", agents)
        self.assertTrue(
            any(
                entry["action"] == "compile_underwriting_dossier"
                for entry in state.audit_trail
            )
        )

    def test_scenario_2_decline_with_counter_offer(self) -> None:
        state = self.manager.process_application(SCENARIO_DECLINE_COUNTER)

        self.assertEqual(state.final_decision, "DECLINE")
        self.assertEqual(state.applicant_id, "APP002")
        self.assertEqual(state.credit_risk_verdict, "MEDIUM_RISK")
        self.assertIs(state.affordability_passed, False)
        self.assertGreater(state.dti_ratio, 0.40)
        self.assertTrue(state.counter_offer_details)
        max_amount = state.counter_offer_details["max_sanctionable_amount"]
        self.assertGreater(max_amount, 0)
        self.assertLess(max_amount, state.parsed_data["requested_amount"])
        self.assertAlmostEqual(
            state.counter_offer_details["eligible_monthly_emi"],
            8000.0,
            places=2,
        )
        self.assertIsNone(state.counter_offer_details["extended_tenure_months"])
        self.assertIn("Reduce principal", state.counter_offer_details["recommendation"])
        agents = {entry["agent"] for entry in state.audit_trail}
        self.assertIn("CounterOfferAgent", agents)

    def test_high_risk_credit_declines_without_counter_offer(self) -> None:
        raw = (
            "Applicant ID: APP003 | Name: Arjun Verma | Monthly Income: Rs. 90,000 | "
            "Existing EMIs: Rs. 5,000 | Requested Amount: Rs. 40,00,000 | Tenure: 24 months"
        )
        state = self.manager.process_application(raw)

        self.assertEqual(state.final_decision, "DECLINE")
        self.assertEqual(state.credit_risk_verdict, "HIGH_RISK")
        self.assertIsNone(state.affordability_passed)
        self.assertIsNone(state.computed_emi)
        self.assertEqual(state.counter_offer_details, {})
        agents = {entry["agent"] for entry in state.audit_trail}
        self.assertNotIn("CounterOfferAgent", agents)
        self.assertNotIn("EMIComputationAgent", agents)

    def test_scenario_3_refer_on_missing_income(self) -> None:
        state = self.manager.process_application(SCENARIO_REFER)

        self.assertEqual(state.final_decision, "REFER")
        self.assertTrue(state.is_income_missing)
        self.assertIn(
            "Missing income documentation; cannot assume income",
            state.decision_rationale,
        )
        self.assertIsNone(state.computed_emi)
        self.assertIsNone(state.dti_ratio)
        self.assertEqual(state.credit_bureau_data, {})
        self.assertEqual(state.counter_offer_details, {})
        agents = {entry["agent"] for entry in state.audit_trail}
        self.assertNotIn("CreditHistoryAgent", agents)
        self.assertNotIn("EMIComputationAgent", agents)
        self.assertNotIn("AffordabilityAgent", agents)


class ToolTests(unittest.TestCase):
    def test_reducing_balance_emi_matches_reference_value(self) -> None:
        emi = compute_reducing_balance_emi(100000, 12, 12)
        self.assertAlmostEqual(emi, 8884.88, places=2)

    def test_zero_rate_emi_has_no_interest(self) -> None:
        emi = compute_reducing_balance_emi(12000, 0, 12)
        self.assertAlmostEqual(emi, 1000.0, places=2)
        summary = generate_amortization_summary(12000, 0, 12, emi)
        self.assertAlmostEqual(summary["total_interest"], 0.0, places=2)

    def test_invalid_principal_and_tenure_rejected(self) -> None:
        with self.assertRaises(ValueError):
            compute_reducing_balance_emi(0, 12, 12)
        with self.assertRaises(ValueError):
            compute_reducing_balance_emi(100000, 12, 0)

    def test_zero_income_returns_infinite_dti_and_fails(self) -> None:
        dti = calculate_dti_ratio(0, 0, 5000)
        self.assertTrue(math.isinf(dti))
        passed, message = evaluate_affordability_threshold(dti)
        self.assertFalse(passed)
        self.assertIn("income is zero or missing", message)

    def test_parser_and_missing_income_flag(self) -> None:
        parsed = parse_application_text(SCENARIO_REFER)
        self.assertIsNone(parsed["monthly_income"])
        self.assertEqual(parsed["requested_amount"], 800000.0)
        self.assertEqual(parsed["requested_tenure_months"], 24)
        ok, message = validate_income_presence(parsed)
        self.assertFalse(ok)
        self.assertTrue(parsed["missing_income_flag"])
        self.assertIn("Missing income documentation", message)

    def test_parser_supports_json_payload(self) -> None:
        parsed = parse_application_text(
            '{"applicant_id": "APP009", "name": "Test User", "income": "1,25,000", '
            '"existing_emis": 5000, "loan_amount": 400000, "tenure_months": 24}'
        )
        self.assertEqual(parsed["applicant_id"], "APP009")
        self.assertEqual(parsed["monthly_income"], 125000.0)
        self.assertEqual(parsed["requested_tenure_months"], 24)

    def test_credit_risk_bands(self) -> None:
        high_verdict, high_reasons = evaluate_credit_risk(query_credit_bureau("APP003"))
        self.assertEqual(high_verdict, "HIGH_RISK")
        self.assertTrue(any("Default in last 12 months" in r for r in high_reasons))

        no_history_verdict, _ = evaluate_credit_risk(query_credit_bureau("APP004"))
        self.assertEqual(no_history_verdict, "MEDIUM_RISK")

        low_verdict, _ = evaluate_credit_risk(query_credit_bureau("APP001"))
        self.assertEqual(low_verdict, "LOW_RISK")

    def test_counter_offer_when_existing_emis_consume_cap(self) -> None:
        amount = compute_max_sanctionable_amount(30000, 12000, 12, 24, 0.40)
        self.assertEqual(amount, 0.0)
        tenure = compute_extended_tenure_option(500000, 12, 30000, 12000)
        self.assertIsNone(tenure)

    def test_counter_offer_numeric_consistency(self) -> None:
        max_amount = compute_max_sanctionable_amount(40000, 8000, 12, 24)
        emi_at_max = compute_reducing_balance_emi(max_amount, 12, 24)
        self.assertAlmostEqual(emi_at_max, 8000.0, places=1)
        extended = compute_extended_tenure_option(300000, 12, 40000, 8000)
        self.assertIsNotNone(extended)
        self.assertLessEqual(extended, 84)
        emi_at_extended = compute_reducing_balance_emi(300000, 12, extended)
        self.assertLessEqual(emi_at_extended, 8000.01)


if __name__ == "__main__":
    unittest.main(verbosity=2)
