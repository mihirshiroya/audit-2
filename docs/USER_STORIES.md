# User stories and future features

This page lists what each role can do in Audit Copilot as built through Phase 11, followed by the features we could add next. Every story is enforced on the server by the capability map in `Backend/accounts/permissions.py` and an organization filter on each query. Hiding a menu item is only a convenience, not the control.

## Roles at a glance

| Capability | Admin | Auditor | Risk Manager | Business Owner |
|-|:-:|:-:|:-:|:-:|
| Manage users, rules and model settings | Yes | No | No | No |
| Upload and validate data | Yes | Yes | No | No |
| Create engagements and run audits | Yes | Yes | Yes | No |
| Investigate findings, vendors and transactions | Yes | Yes | Yes | No |
| Submit a finding conclusion for approval | No | Yes | No | No |
| Approve or return a finding | No | No | Yes | No |
| Assign corrective actions | No | Yes | Yes | No |
| Submit remediation evidence | No | No | No | Yes (own actions) |
| View and export reports | Yes | Yes | Yes | Scoped to own actions |
| View the audit log | Yes | No | No | No |

Every role can also sign in with email and password (or Google, if configured), manage their profile, change their password, and see and revoke their own sessions.

---

## Admin

The Admin runs the platform. They can see the audit work but cannot sign off on it, so configuration and judgement stay separate.

| ID | As an Admin, I want to… | So that… | Where |
|-|-|-|-|
| A-1 | invite, activate, deactivate and change the role of users | only the right people hold audit capabilities | `/admin/users` |
| A-2 | see user statistics and filter accounts by role, status and verification | I can spot dormant or unverified accounts | `/admin` |
| A-3 | change a detection rule's thresholds or turn it off | the rules match our policy, and each change creates a new rule version that later runs record | `/settings` |
| A-4 | switch ML scoring on or off and adjust the blend weights and score bands | I can tune prioritisation without retraining, and roll back if it misbehaves | `/settings` |
| A-5 | search the immutable audit log by action, record type and record ID, with a field-by-field diff | I can answer "who changed what, when, and why" | `/audit-logs` |
| A-6 | upload data and run audits myself | I can prepare a demo or reproduce a problem | `/data`, `/engagements` |
| A-7 | view findings, vendors, investigations and reports read-only | I can support users without being able to approve findings | `/findings`, `/reports` |
| A-8 | rely on scheduled daily, weekly and monthly checks with in-app notifications | issues surface without anyone having to remember to look | notifications bell |

Acceptance notes: an Admin who tries to approve a finding gets a 403. Every settings change writes an `AuditEvent`.

## Auditor

The Auditor does the hands-on audit work, from data to a proposed conclusion.

| ID | As an Auditor, I want to… | So that… | Where |
|-|-|-|-|
| U-1 | upload CSV or XLSX ledger exports (including SAP, Oracle, Dynamics and Tally layouts) and map their columns | I can audit data from whichever ERP the business uses | `/data` |
| U-2 | see a validation profile with rejected rows and reasons before anything loads | bad data never reaches detection silently | `/data` |
| U-3 | create an engagement with scope, period, objectives and policy versions, and move it through the lifecycle | the audit has a clear plan and status | `/engagements` |
| U-4 | start a detection run and watch its progress | I know when findings are ready, and the run records the dataset, rule and model versions it used | engagement detail |
| U-5 | filter findings by rule, severity, status and department, ranked by risk score | I review the highest-risk items first | `/findings` |
| U-6 | open a finding and see its evidence, rule threshold, related transactions, cited policy clause and SHAP explanation side by side | I can judge it without hunting across systems | `/findings/:id` |
| U-7 | ask Gemini to draft a policy assessment, with the quoted clause checked word for word | I get a head start without trusting unverified AI text | finding detail |
| U-8 | propose a conclusion (confirmed exception, false positive or escalate) with my reasoning and submit it for approval | a Risk Manager can make the final call | finding detail |
| U-9 | explore transactions with server-side filters and open the related PO, receipt, invoice, payment and vendor | I can trace any payment end to end | `/transactions` |
| U-10 | review a vendor's history, bank-change timeline and risk indicators | I can spot vendor fraud patterns | `/vendors` |
| U-11 | open an investigation case, link findings, attach evidence, comment and track its status | complex issues are worked in one place | `/investigations` |
| U-12 | record control tests, keeping design adequacy separate from operating effectiveness | the risk and control matrix shows what is actually tested | `/controls` |
| U-13 | assign corrective actions with an owner, due date and priority | issues get fixed by the people responsible | `/remediation` |
| U-14 | ask the assistant questions such as "Which vendors have the highest risk?" and see the sources and agent trace | I get quick answers I can verify | `/assistant` |
| U-15 | check the AI evaluation page for retrieval and citation quality | I know how far to trust the AI drafts | `/ai` |
| U-16 | generate the report as PDF, DOCX or an Excel finding register | I can share results in the format stakeholders need | `/reports` |

Acceptance notes: an Auditor cannot approve their own submission, cannot see the audit log, and cannot change rule settings.

## Risk Manager

The Risk Manager owns the decision. They review the Auditor's conclusions and drive remediation.

| ID | As a Risk Manager, I want to… | So that… | Where |
|-|-|-|-|
| R-1 | see findings awaiting my approval, with the Auditor's proposed conclusion and reasoning | I can review the queue quickly | `/findings` |
| R-2 | approve a conclusion, or return it with a comment | every exception has an accountable sign-off, recorded with the evidence snapshot and policy version | finding detail |
| R-3 | see the full review history for a finding | I understand how the conclusion was reached | finding detail |
| R-4 | read the dashboard: audited volume, flagged volume, deduplicated potential exposure, trends and risk by department | I can brief leadership with numbers that come from the system | `/dashboard` |
| R-5 | run an audit myself and investigate findings, vendors and transactions | I can check a concern without waiting for the audit team | `/engagements`, `/findings` |
| R-6 | assign corrective actions and accept or return submitted evidence | remediation closes only when the evidence is adequate | `/remediation` |
| R-7 | see overdue corrective actions | I can escalate slow remediation | `/remediation` (overdue view) |
| R-8 | review the model risk card in reports: training data, test metrics, drift and group flag rates | I understand the limits of the ML prioritisation | `/reports` |
| R-9 | get notifications for drift, overdue actions and the monthly risk summary | I hear about problems without polling | notifications bell |

Acceptance notes: a Risk Manager cannot upload data and cannot submit a conclusion on behalf of an Auditor.

## Business Owner

The Business Owner is the manager responsible for fixing issues in their area. They see only their own assignments.

| ID | As a Business Owner, I want to… | So that… | Where |
|-|-|-|-|
| B-1 | see the corrective actions assigned to me, with due dates and priority | I know what I must fix and by when | `/remediation` |
| B-2 | mark an action as started and submit evidence (files and notes) | the audit team can verify the fix | action detail |
| B-3 | see when evidence is returned and why | I can provide what is missing | action detail |
| B-4 | view reports only for engagements tied to my actions | I see the context of my issues without access to the rest of the audit | `/reports` |

Acceptance notes: a Business Owner gets "Access denied" on findings, transactions, data sources, the assistant and engagements, and the API returns 403 or an empty, scoped list.

---

## End-to-end story: the two-minute demo

1. The **Auditor** uploads the ledger, creates an engagement and runs detection.
2. The Auditor opens a duplicate-payment finding, reviews the evidence, cited clause and SHAP explanation, and submits "confirmed exception".
3. The **Risk Manager** approves it with a comment. The decision is written to the audit log.
4. The Auditor assigns a corrective action to the **Business Owner**, who submits evidence. The Risk Manager accepts it and closes the action.
5. The Auditor exports the PDF report with the approved exception, citation, limitations and model risk card.
6. The **Admin** finds every step in the audit log.

This flow is recorded in [`docs/demo/audit-copilot-demo.mp4`](demo/audit-copilot-demo.mp4) and covered by `Frontend/e2e/review-report.spec.ts`.

---

## Future features

Ordered roughly by value against effort. Items marked **(scale)** come straight out of the [100k benchmark limitations](benchmarks/RESULTS.md#limitations-and-missed-targets).

### Near term

| Feature | Why | Notes |
|-|-|-|
| **Streamed detection context (scale)** | The 100k run peaks at 3.1 GB of RAM and missed the 60 s target (74.9 s), mostly because each transaction loads its own copy of its vendor, PO, invoice and payment | Share related objects by ID, load per vendor or per month, or push the heavier rules into SQL |
| **Batched ML scoring and explanations (scale)** | SHAP explanations and `TransactionScore` rows are built for the whole population at once | Score in chunks of 10k and store full SHAP only for findings and high-band rows |
| **Cached citation lookups (scale)** | Checking citations for 2,740 findings took 581 s, because each one re-runs embedding, vector search and reranking | Cache by (rule, policy version) for the run, since findings of the same rule share a query |
| **Live Gemini evaluation run** | Citation, verdict and refusal accuracy against Gemini are still unmeasured | Run `benchmark_detection --ai-sample 20` and `evaluate_policy_rag` with a key, within the request cap |
| **Email and Slack notifications** | In-app notifications are easy to miss | Reuse the monitoring dedupe keys so nothing is sent twice |
| **Bulk review actions** | Reviewing hundreds of low-risk findings one at a time is slow | Allow bulk "false positive" with a shared reason, still recorded per finding |
| **Saved views and finding assignment** | Teams split findings by department or rule | Assign findings to auditors, with a "my queue" filter |

### Medium term

| Feature | Why |
|-|-|
| **Multi-organization tenancy and SSO (SAML/OIDC)** | Serve several companies or business units from one deployment |
| **Live ERP connectors** | Pull from SAP, Oracle, Dynamics or Tally on a schedule instead of uploading exports |
| **Invoice OCR** | Extract fields from PDF invoices and check them against the ledger |
| **Graph analytics on employees and vendors** | Find shared addresses, bank accounts and approval loops across many hops (NetworkX or Neo4j) |
| **Process mining** | Discover the real P2P flow and its deviations (PM4Py) |
| **Model governance** | Register, compare and promote models with MLflow, with champion-challenger runs and scheduled retraining on confirmed outcomes |
| **Feedback loop** | Use confirmed exceptions and false positives as new labels, so the model learns from real review decisions |
| **Observability for AI** | Langfuse or OpenTelemetry traces for every LLM call and tool call, with cost tracking |

### Longer term

| Feature | Why |
|-|-|
| **More audit domains** | Expenses and travel, payroll, revenue (order to cash) and IT general controls |
| **Safe natural-language queries** | Let users ask ad-hoc questions with parsed, allow-listed, read-only SQL |
| **Regulatory change tracking** | Flag when a policy or regulation changes and which rules and controls it affects |
| **What-if analysis** | Show how changing a threshold or approval limit would change findings and exposure |
| **Continuous controls monitoring** | Near-real-time checks on new postings instead of scheduled batches |
| **Mobile evidence capture** | Business Owners photograph and upload remediation evidence from a phone |
