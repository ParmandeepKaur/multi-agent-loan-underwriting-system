# Blueprint - Multi-Agent Loan Underwriting System

This document is the implementation map for the project: which modules exist, what each
file owns, how the agents collaborate, and how to run or extend the system.

---

## 1. What The System Does

A loan application enters as free text or JSON. Six Semantic Kernel agents process it
through a fixed underwriting chain:

1. Extract structured applicant data.
2. Validate that income evidence exists.
3. Pull the credit bureau record and band the risk.
4. Compute the exact reducing-balance EMI.
5. Test affordability against a 40% DTI cap.
6. If affordability fails, compute a counter-offer.
7. Issue `SANCTION`, `DECLINE`, or `REFER` with an auditable memo.

Every number is produced by plain Python functions exposed as Semantic Kernel tools.
No LLM is asked to parse text, do arithmetic, or invent missing data.

---

## 2. Quick Start

```bash
cd loan_underwriting_system
pip install -r requirements.txt

python demo_trace_runner.py       # runs all 3 scenarios, appends to run_log.txt
python test_loan_underwriting.py  # 13 tests
python main.py                    # one sample application, dossier + audit trail
jupyter notebook demo_notebook.ipynb  # pre-executed trace notebook
```

Run from the project root. All internal imports are absolute (`config`, `shared_state`,
`tools.*`, `agents.*`); never execute an agent module directly, e.g.
`python agents/emi_agent.py` is not an entry point.

Python 3.10+. `semantic-kernel` is used to create a `Kernel` per agent and register its
plugin. If the SDK is unavailable, `config.py` provides a compatibility decorator so the
deterministic pipeline still runs; install the requirements to enable native plugin
registration.

---

## 3. Directory Map

```
loan_underwriting_system/
├── config.py                     Shared constants + Semantic Kernel bootstrap
├── shared_state.py               ApplicantState dataclass (the blackboard)
├── requirements.txt              semantic-kernel, pytest
├── main.py                       One-application entry point
├── demo_trace_runner.py          Three required scenarios + run_log.txt writer
├── demo_notebook.ipynb           Executed notebook mirror with saved trace outputs
├── test_loan_underwriting.py     13 unittest tests (also runnable via pytest)
├── run_log.txt                   Generated append-only execution trace
├── architecture_diagram.txt      ASCII + Mermaid architecture views
├── README.md                     Assignment-facing summary (2 pages)
├── blueprint.md                  This implementation guide
├── tools/
│   ├── __init__.py
│   ├── document_tools.py         Parsing + income validation
│   ├── emi_tools.py              EMI + amortization math
│   ├── affordability_tools.py    DTI math + threshold policy
│   ├── credit_tools.py           In-memory bureau + risk bands
│   └── counter_offer_tools.py    Reverse EMI + tenure solver
└── agents/
    ├── __init__.py
    ├── document_agent.py         DocumentAgent
    ├── credit_agent.py           CreditAgent
    ├── emi_agent.py              EmiAgent
    ├── affordability_agent.py    AffordabilityAgent
    ├── counter_offer_agent.py    CounterOfferAgent
    └── underwriting_manager.py   UnderwritingManager + manager tools
```

---

## 4. File-By-File Responsibilities

### `config.py`

| Symbol | Meaning |
|---|---|
| `DEFAULT_ANNUAL_INTEREST_RATE = 12.0` | Annual rate in percent used by the pipeline |
| `MAX_DTI_RATIO = 0.40` | Maximum permissible debt-to-income ratio |
| `MAX_TENURE_MONTHS = 84` | Policy ceiling for counter-offer tenure extensions |
| `SEMANTIC_KERNEL_AVAILABLE` | True when the SK SDK imported successfully |
| `kernel_function(...)` | Re-exported SK decorator, with a no-op fallback |
| `build_kernel(plugin_name, plugin)` | Builds a `Kernel` and registers one plugin class |

`build_kernel` is deliberately best-effort. If registration fails for any SDK-version
reason, it returns `None`; the deterministic workflow does not depend on the kernel
object being present.

### `shared_state.py`

Defines `ApplicantState`, the single mutable object passed to every agent. Key parts:

| Field | Filled by | Meaning |
|---|---|---|
| `applicant_id`, `raw_text` | Manager / DocumentAgent | Identity and original input |
| `parsed_data` | DocumentAgent | Extracted fields; absent values stay `None` |
| `is_income_missing` | DocumentAgent | True when income evidence is absent/invalid |
| `credit_bureau_data` | CreditAgent | Bureau record copy |
| `credit_risk_verdict` | CreditAgent | `LOW_RISK`, `MEDIUM_RISK`, or `HIGH_RISK` |
| `computed_emi` | EmiAgent | Exact monthly EMI |
| `amortization_details` | EmiAgent | Total payable, interest, interest ratio |
| `dti_ratio` | AffordabilityAgent | `(existing EMIs + new EMI) / income` |
| `affordability_passed` | AffordabilityAgent | Boolean policy result |
| `counter_offer_details` | CounterOfferAgent | Salvage terms after affordability failure |
| `final_decision` | Manager | `SANCTION`, `DECLINE`, `REFER`, or `PENDING` |
| `decision_rationale` | Manager | One-paragraph audit justification |
| `audit_trail` | All agents via `state.log()` | Timestamped, ordered step records |

`state.log(agent, action, detail)` appends:
`{step, timestamp, agent, action, detail}`. Nothing ever deletes entries, so the final
dossier and every intermediate routing decision remain reconstructable.

### `tools/document_tools.py`

| Tool | Signature | Behavior |
|---|---|---|
| `parse_application_text` | `(raw_text: str) -> dict` | Detects JSON or plain text; regex-extracts applicant id, name, monthly income, existing EMIs, requested amount, tenure. Handles `Rs.`, `INR`, `₹`, comma grouping, and lakh/crore suffixes. Missing fields become `None`. |
| `validate_income_presence` | `(data: dict) -> (bool, str)` | Rejects `None`, non-numeric, zero, and negative income. Sets `data["missing_income_flag"]` and returns the exact missing-income message used by the REFER rationale. |

### `tools/credit_tools.py`

| Tool | Signature | Behavior |
|---|---|---|
| `query_credit_bureau` | `(applicant_id: str) -> dict` | Case-insensitive in-memory lookup. Returns a copy plus `found`; unknown ids return `NOT_ON_FILE`. |
| `evaluate_credit_risk` | `(record: dict) -> (str, list[str])` | HIGH if active NPA, any default in 12 months, or score < 550. MEDIUM if score < 700, 2+ missed payments, 3+ active loans, or no history. Otherwise LOW. Reasons are attached for the audit trail. |

Fixture applicants:

| ID | Profile | Verdict |
|---|---|---|
| APP001 | 780, clean | LOW_RISK |
| APP002 | 640, one missed payment | MEDIUM_RISK |
| APP003 | 450, default + active NPA | HIGH_RISK |
| APP004 | Bureau file, no score | MEDIUM_RISK |
| APP005 | 720, four active loans | MEDIUM_RISK |

### `tools/emi_tools.py`

| Tool | Signature | Behavior |
|---|---|---|
| `compute_reducing_balance_emi` | `(principal, annual_rate, tenure_months) -> float` | `E = P * r * (1+r)^n / ((1+r)^n - 1)` with `r = annual_rate / 12 / 100`. Zero-rate loans use `P/n`. Rejects non-positive principal/tenure and negative rates. |
| `generate_amortization_summary` | `(principal, annual_rate, tenure_months, emi) -> dict` | Returns total payable, total interest, and interest-to-principal ratio. |

### `tools/affordability_tools.py`

| Tool | Signature | Behavior |
|---|---|---|
| `calculate_dti_ratio` | `(monthly_income, existing_emis, new_emi) -> float` | `(existing + new) / income`, rounded to 4 decimals. Returns `inf` for zero/non-finite income; rejects negative EMIs. |
| `evaluate_affordability_threshold` | `(dti_ratio, max_dti_threshold=0.40) -> (bool, str)` | Passes when DTI ≤ cap. Message includes headroom or excess. Non-finite DTI fails explicitly. |

### `tools/counter_offer_tools.py`

| Tool | Signature | Behavior |
|---|---|---|
| `compute_max_sanctionable_amount` | `(monthly_income, existing_emis, annual_rate, tenure_months, max_dti=0.40) -> float` | Computes eligible EMI (`income * cap - existing`), then reverses the EMI formula to get the largest principal. Returns `0.0` when existing obligations consume the cap. |
| `compute_extended_tenure_option` | `(principal, annual_rate, monthly_income, existing_emis, max_allowed_tenure=84, max_dti=0.40) -> int \| None` | Solves `n = ceil(log(E/(E - P*r)) / log(1+r))`. Returns `None` if even interest-only exceeds the eligible EMI, or if the term exceeds 84 months. |

### `agents/document_agent.py` — DocumentAgent

- Builds its own kernel and registers `DocumentAgentPlugin`.
- `process(state)`: calls `parse_application_text`, writes `parsed_data` and
  `applicant_id`, calls `validate_income_presence`, sets `is_income_missing`, logs both
  tool outputs.

### `agents/credit_agent.py` — CreditAgent

- `process(state)`: queries the bureau for `state.applicant_id`, stores the record,
  evaluates the risk band, logs score/default/NPA facts and explicit reasons.

### `agents/emi_agent.py` — EmiAgent

- `process(state, annual_rate=12.0)`: reads requested amount and tenure, computes EMI,
  stores it, generates and stores the amortization summary, logs both.

### `agents/affordability_agent.py` — AffordabilityAgent

- `process(state, max_dti=0.40)`: reads income, existing EMIs, and `computed_emi`,
  calculates DTI, evaluates the cap, stores both results, logs the policy message.

### `agents/counter_offer_agent.py` — CounterOfferAgent

- Invoked by the manager only after an affordability failure.
- `process(state, annual_rate=12.0, max_dti=0.40)`:
  - Computes the maximum sanctionable principal for the requested tenure.
  - Computes whether the original principal fits at an extended tenure.
  - Stores eligible EMI, both options, original terms, and a human-readable
    recommendation in `counter_offer_details`.

### `agents/underwriting_manager.py` — UnderwritingManager

Owns the workflow, the verdict, and the two manager tools:

| Tool | Signature | Behavior |
|---|---|---|
| `audit_state_completeness` | `(state: dict) -> bool` | Requires positive income/amount, positive tenure, no missing-income flag, bureau data, EMI, DTI, and a non-null affordability result. |
| `compile_underwriting_dossier` | `(state: dict) -> str` | Renders the enterprise memo: applicant, terms, credit verdict, EMI, totals, DTI, affordability, counter-offer, final decision, rationale. |

`process_application(raw_text)` controls the sequence and gates. It returns the completed
`ApplicantState`; it does not print or write files.

### `main.py` / `demo_trace_runner.py` / `demo_notebook.ipynb`

- `main.py`: runs one sample application and prints the dossier plus the full audit trail.
- `demo_trace_runner.py`: runs the three required scenarios, prints the routing trace and
  dossier for each, and appends the same blocks (with UTC timestamps) to `run_log.txt`.
- `demo_notebook.ipynb`: the executed notebook mirror. Shows setup/offline status, the
  three scenarios, full routing traces, a verdict summary, a shared-state snapshot, and
  the no-API-key assertion. Outputs are saved, so it is readable without re-running.

### `test_loan_underwriting.py`

Four end-to-end scenarios plus nine tool checks:

| Test | Expectation |
|---|---|
| Scenario 1 | APP001 sanctioned; LOW_RISK; DTI < 40%; no counter-offer |
| Scenario 2 | APP002 declined; DTI > 40%; positive counter-offer below requested principal |
| Scenario 3 | Missing income → REFER; no credit/EMI/affordability calls; exact missing-income message |
| High-risk guard | APP003 with income still declines at the credit gate; no EMI, no counter-offer |
| Tool tests | EMI reference value, zero-rate EMI, invalid inputs, infinite DTI, regex/JSON parsing, credit bands, degenerate counter-offer math, numeric consistency |

---

## 5. How The Workflow Runs

```
UnderwritingManager.process_application(raw_text)
│
├─ 1. DocumentAgent.process(state)
│     parse_application_text -> validate_income_presence
│     ├─ income missing/invalid ──────────────► REFER (halt, finalize)
│     └─ requested amount/tenure invalid ─────► REFER (halt, finalize)
│
├─ 2. CreditAgent.process(state)
│     query_credit_bureau -> evaluate_credit_risk
│     └─ HIGH_RISK ───────────────────────────► DECLINE (no counter-offer)
│
├─ 3. EmiAgent.process(state)
│     compute_reducing_balance_emi -> generate_amortization_summary
│
├─ 4. AffordabilityAgent.process(state)
│     calculate_dti_ratio -> evaluate_affordability_threshold
│     └─ DTI > cap ──► CounterOfferAgent.process(state) ──► DECLINE
│
├─ 5. audit_state_completeness(state)
│     └─ incomplete ──────────────────────────► REFER
│
├─ 6. SANCTION
└─ 7. compile_underwriting_dossier(state), log WORKFLOW_END
```

### Verdict Rules

| Condition | Verdict | Counter-offer? |
|---|---|---|
| Income absent, zero, negative, or non-numeric | REFER | No |
| Requested amount or tenure absent/invalid | REFER | No |
| Credit verdict HIGH_RISK | DECLINE | No (behavioural rejection) |
| DTI above 40% | DECLINE | Yes |
| All checks pass, state audit passes | SANCTION | No |
| State audit fails | REFER | No |

MEDIUM_RISK credit can still be sanctioned; the rationale explicitly flags the pricing or
monitoring condition.

---

## 6. Using The System

### Run a single custom application

```python
from agents.underwriting_manager import UnderwritingManager

manager = UnderwritingManager()  # defaults: 12% p.a., 40% DTI cap
state = manager.process_application(
    "Applicant ID: APP001 | Name: Rahul Sharma | Monthly Income: Rs. 1,50,000 | "
    "Existing EMIs: Rs. 10,000 | Requested Amount: Rs. 5,00,000 | Tenure: 36 months"
)
print(state.final_decision)
print(state.decision_rationale)
print(state.counter_offer_details)
```

### JSON application input

`parse_application_text` also accepts JSON with aliases such as `income`, `loan_amount`,
`tenure_months`, `existing_emis`, and `id`:

```python
import json
raw = json.dumps({
    "applicant_id": "APP002",
    "name": "Priya Nair",
    "monthly_income": 40000,
    "existing_emis": 8000,
    "requested_amount": 1500000,
    "requested_tenure_months": 24,
})
state = manager.process_application(raw)
```

### Change pricing policy

```python
manager = UnderwritingManager(annual_rate=10.5, max_dti=0.35)
```

The same rate and cap flow into the EMI, affordability, and counter-offer agents, so all
values remain internally consistent.

### Add a credit-bureau fixture

Edit `_CREDIT_BUREAU` in `tools/credit_tools.py`:

```python
"APP006": {
    "applicant_id": "APP006",
    "applicant_name": "New Applicant",
    "credit_score": 690,
    "defaults_last_12_months": 0,
    "active_npa": False,
    "active_loans": 1,
    "missed_payments_last_24_months": 0,
    "bureau_status": "ACTIVE",
},
```

### Generate traces

```bash
python demo_trace_runner.py
```

This prints all routing steps and appends the blocks to `run_log.txt`. Delete the file
first if you want a fresh three-run trace (the runner itself only appends).

---

## 7. How Semantic Kernel Is Used

Each agent module defines:

1. A plugin class (`DocumentAgentPlugin`, `CreditAgentPlugin`, etc.) whose methods are
   decorated with `@kernel_function` and expose the underlying deterministic functions.
2. An agent class that calls `build_kernel(plugin_name, plugin_instance)` in `__init__`.

`build_kernel` creates `semantic_kernel.Kernel()` and calls `kernel.add_plugin(...)`.
The pipeline invokes the Python tool functions directly so decisions never depend on a
model call, latency, or network access. No chat/completion service is attached by default,
which is why expired quota or a missing API key cannot break the demo. To add a live model
lane, register an OpenAI/Azure service on the returned kernel and use it only for optional
free-text explanation; the underwriting verdicts stay tool-driven.

Current verification: Semantic Kernel 1.47.0 registers all six kernels and plugins, and
the same three scenarios also pass with the SDK forced unavailable.

---

## 8. Invariants And Failure Handling

These rules are intentionally enforced in code, not prompts:

- **No invented income.** Missing income halts before credit/EMI/affordability, and the
  test asserts those agents were never invoked.
- **No silent zero-fill.** Missing parsed fields stay `None`; defaults are applied only
  where policy defines them (existing EMIs absent → `0.0` for DTI).
- **No division-by-zero.** Zero income yields infinite DTI and an explicit failure; zero
  interest uses simple `P/n` EMI.
- **No impossible counter-offer.** If existing EMIs consume the cap, the maximum principal
  is `0.0` and extended tenure is `None`.
- **No contradictory final state.** The manager's completeness audit runs before
  `SANCTION`; a failed audit downgrades the verdict to `REFER`.
- **Full auditability.** Every agent logs activation, tool inputs/results, and the
  manager logs gates, decision, dossier compilation, and workflow end.

---

## 9. Common Tasks Cheat Sheet

| Task | Command / location |
|---|---|
| Run all required scenarios | `python demo_trace_runner.py` |
| Open the executed demo notebook | `jupyter notebook demo_notebook.ipynb` |
| Run tests | `python test_loan_underwriting.py` or `python -m pytest` |
| Run one sample | `python main.py` |
| Change interest rate / DTI | `UnderwritingManager(annual_rate=..., max_dti=...)` |
| Add bureau applicant | `tools/credit_tools.py` → `_CREDIT_BUREAU` |
| Change policy ceiling for tenure | `config.py` → `MAX_TENURE_MONTHS` |
| Inspect a decision | `state.decision_rationale`, `state.audit_trail` |
| See counter-offer numbers | `state.counter_offer_details` |
| Read the generated trace | `run_log.txt` |

---

## 10. Known Boundaries

- The bureau is an in-memory dictionary by assignment design; replace
  `query_credit_bureau` with a real API call without changing any agent.
- Applications are processed one at a time; state is not persisted between runs.
- Entry points (`main.py`, `demo_trace_runner.py`, the test file, and the notebook) add the
  project root to `sys.path`. Agent and tool modules are libraries, not standalone scripts.
- The parser targets the documented free-text/JSON shapes. New document layouts require
  new regex labels, not an LLM fallback.
- `demo_trace_runner.py` appends to `run_log.txt` by design; remove the file before a
  clean regeneration.
