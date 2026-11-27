"""Streamlit interface for the deterministic multi-agent loan underwriting demo."""

from dataclasses import asdict
from pathlib import Path
import sys

import streamlit as st

# Ensure imports work when Streamlit is launched from this project directory.
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.underwriting_manager import (  # noqa: E402
    UnderwritingManager,
    compile_underwriting_dossier,
)

st.set_page_config(
    page_title="LoanWise | Multi-Agent Underwriting",
    page_icon="🏦",
    layout="wide",
    initial_sidebar_state="expanded",
)

CREDIT_PROFILES = {
    "APP001": "Rahul Sharma",
    "APP002": "Priya Nair",
    "APP003": "Arjun Verma",
    "APP004": "Meera Iyer",
    "APP005": "Vikram Singh",
}
AGENT_LABELS = {
    "DocumentAgent": "Document Agent",
    "CreditHistoryAgent": "Credit-History Agent",
    "EMIComputationAgent": "EMI Computation Agent",
    "AffordabilityAgent": "Affordability Agent",
    "CounterOfferAgent": "Counter-Offer Agent",
    "UnderwritingManager": "Underwriting Manager",
}

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.7rem; padding-bottom: 2.5rem;}
      .hero {padding: 1.35rem 1.5rem; border-radius: 16px;
             background: linear-gradient(115deg, #14243a, #24496b);
             color: white; margin-bottom: 1rem;}
      .hero h1 {color: white; margin: 0 0 .25rem 0; font-size: 2rem;}
      .hero p {color: #d7e5f3; margin: 0;}
      .small-note {font-size: .86rem; color: #64748b;}
      div[data-testid="stMetric"] {border: 1px solid rgba(128,128,128,.22);
        padding: .75rem .9rem; border-radius: 12px;}
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <div class="hero">
      <h1>🏦 LoanWise</h1>
      <p>Multi-Agent Loan Underwriting System · Manager–Worker workflow</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.title("Navigation")
    st.markdown("**Loan underwriting demo**")
    st.caption("Python · Microsoft Semantic Kernel · Streamlit")
    st.divider()
    st.markdown("**Policy configuration**")
    st.metric("Annual interest rate", "12% p.a.")
    st.metric("Maximum DTI", "40%")
    st.caption("These are the policy defaults configured in the existing backend.")
    st.divider()
    st.info(
        "The credit bureau is an in-memory demonstration dataset containing "
        "APP001–APP005. It is not connected to a real credit bureau."
    )

st.subheader("1. New loan application")
st.write(
    "Enter a demonstration applicant's details. The form submits a text "
    "application to the existing UnderwritingManager; calculations and policy "
    "decisions remain in the Python backend."
)

with st.form("loan_application_form", clear_on_submit=False):
    left, right = st.columns(2)
    with left:
        selected_id = st.selectbox(
            "Applicant / credit-bureau profile",
            options=list(CREDIT_PROFILES),
            format_func=lambda value: f"{value} — {CREDIT_PROFILES[value]}",
            help="Select one of the five synthetic records already present in tools/credit_tools.py.",
        )
        income_evidence = st.checkbox("Monthly income evidence is available", value=True)
        monthly_income = st.number_input(
            "Monthly income (₹)", min_value=0.0, value=150000.0, step=5000.0,
            help="If the evidence checkbox is cleared, the income value is deliberately omitted from the application.",
        )
        existing_emis = st.number_input(
            "Existing monthly EMIs (₹)", min_value=0.0, value=10000.0, step=1000.0
        )
    with right:
        requested_amount = st.number_input(
            "Requested loan amount (₹)", min_value=1.0, value=500000.0, step=25000.0
        )
        tenure_months = st.number_input(
            "Requested tenure (months)", min_value=1, value=36, step=1
        )
        st.text_input("Applicant name", value=CREDIT_PROFILES[selected_id], disabled=True)
        st.caption("Interest rate is fixed at the backend's configured default of 12% p.a.")

    submitted = st.form_submit_button(
        "▶  Run underwriting assessment", type="primary", use_container_width=True
    )

if submitted:
    # Build the same labelled free-text format consumed by the existing parser.
    # When income evidence is absent, do not include an income field at all.
    parts = [
        f"Applicant ID: {selected_id}",
        f"Name: {CREDIT_PROFILES[selected_id]}",
    ]
    if income_evidence:
        parts.append(f"Monthly Income: Rs. {monthly_income:,.2f}")
    parts.extend(
        [
            f"Existing EMIs: Rs. {existing_emis:,.2f}",
            f"Requested Amount: Rs. {requested_amount:,.2f}",
            f"Tenure: {int(tenure_months)} months",
        ]
    )
    raw_application = " | ".join(parts)

    try:
        with st.spinner("Underwriting Manager is coordinating the agents..."):
            manager = UnderwritingManager()
            result = manager.process_application(raw_application)
        st.session_state["underwriting_result"] = result
        st.session_state["underwriting_dossier"] = compile_underwriting_dossier(asdict(result))
        st.session_state["raw_application"] = raw_application
        st.success("Assessment completed. The result below was returned by the existing backend.")
    except Exception as exc:  # show actionable error without hiding the exception
        st.error(f"The underwriting workflow could not complete: {exc}")
        st.exception(exc)

result = st.session_state.get("underwriting_result")
if result is not None:
    st.divider()
    st.subheader("2. Underwriting decision")

    decision = result.final_decision
    if decision == "SANCTION":
        st.success("SANCTION — Application passed the configured underwriting gates.")
    elif decision == "DECLINE":
        st.error("DECLINE — Requested terms did not meet the configured policy.")
    else:
        st.warning("REFER — Additional evidence or human review is required.")

    parsed = result.parsed_data or {}
    credit = result.credit_bureau_data or {}
    amort = result.amortization_details or {}

    metric_cols = st.columns(4)
    metric_cols[0].metric("Applicant ID", result.applicant_id)
    metric_cols[1].metric(
        "Credit risk", (result.credit_risk_verdict or "Not checked").replace("_", " ")
    )
    metric_cols[2].metric(
        "Monthly EMI",
        f"₹{result.computed_emi:,.2f}" if result.computed_emi is not None else "Not calculated",
    )
    metric_cols[3].metric(
        "DTI ratio",
        f"{result.dti_ratio:.2%}"
        if result.dti_ratio is not None and result.dti_ratio != float("inf")
        else ("∞" if result.dti_ratio == float("inf") else "Not calculated"),
    )

    details_tab, agents_tab, audit_tab, memo_tab = st.tabs(
        ["Financial details", "Agent execution", "Audit trail", "Underwriting memo"]
    )

    with details_tab:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Applicant and loan details**")
            st.write({
                "Applicant name": parsed.get("applicant_name"),
                "Monthly income": parsed.get("monthly_income"),
                "Existing EMIs": parsed.get("existing_emis"),
                "Requested amount": parsed.get("requested_amount"),
                "Tenure (months)": parsed.get("requested_tenure_months"),
            })
        with c2:
            st.markdown("**Credit and affordability**")
            st.write({
                "Bureau status": credit.get("bureau_status", "Not checked"),
                "Credit score": credit.get("credit_score", "Not checked"),
                "Defaults in last 12 months": credit.get("defaults_last_12_months", "Not checked"),
                "Active NPA": credit.get("active_npa", "Not checked"),
                "Affordability passed": result.affordability_passed,
                "Total payable": amort.get("total_payable"),
                "Total interest": amort.get("total_interest"),
            })

        if result.counter_offer_details:
            st.markdown("**Counter-offer generated by the Counter-Offer Agent**")
            st.write(result.counter_offer_details)

        st.markdown("**Decision rationale**")
        st.info(result.decision_rationale)

    with agents_tab:
        st.write("Agent activity below is derived from the actual backend audit entries.")
        executed = {entry.get("agent") for entry in result.audit_trail}
        for internal_name, display_name in AGENT_LABELS.items():
            was_executed = internal_name in executed
            with st.container(border=True):
                a, b = st.columns([4, 1])
                a.markdown(f"**{display_name}**")
                b.markdown("✅ Executed" if was_executed else "— Not invoked")
                agent_entries = [e for e in result.audit_trail if e.get("agent") == internal_name]
                if agent_entries:
                    st.caption(" · ".join(dict.fromkeys(e.get("action", "") for e in agent_entries)))

    with audit_tab:
        st.write("Timestamped, append-only events recorded by the shared ApplicantState.")
        st.dataframe(result.audit_trail, use_container_width=True, hide_index=True)
        if result.audit_trail:
            import csv
            import io

            csv_buffer = io.StringIO()
            writer = csv.DictWriter(csv_buffer, fieldnames=list(result.audit_trail[0].keys()))
            writer.writeheader()
            writer.writerows(result.audit_trail)
            st.download_button(
                "Download audit trail (CSV)",
                data=csv_buffer.getvalue().encode("utf-8"),
                file_name=f"{result.applicant_id}_audit_trail.csv",
                mime="text/csv",
            )

    with memo_tab:
        dossier = st.session_state.get("underwriting_dossier", "")
        st.text(dossier)
        st.download_button(
            "Download underwriting memo (TXT)",
            data=dossier.encode("utf-8"),
            file_name=f"{result.applicant_id}_underwriting_memo.txt",
            mime="text/plain",
            use_container_width=True,
        )

st.divider()
st.caption(
    "Academic demonstration only. Uses synthetic applicant profiles and an in-memory "
    "credit dataset; it is not a production lending or credit-decisioning service."
)
