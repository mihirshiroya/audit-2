# AI Audit Copilot — Product Requirements Document

**Version** 2.1 | **Delivery order** Local Django MVP, extended workflows, then cloud | **Target role** PwC Risk & Compliance, Senior Analyst

## 1\. Product vision

Build a full-stack enterprise audit and risk intelligence workspace that combines financial transaction analysis, explainable machine learning, policy-grounded AI, control testing, investigation management and audit reporting. The initial product focuses on Procure-to-Pay (P2P) auditing for a fictional Indian manufacturer, Apex Manufacturing Pvt. Ltd.

### Goals

* Analyze entire transaction populations and prioritize exceptions for human review.
* Detect known control violations and unusual transaction patterns using SQL and ML.
* Retrieve exact, versioned policy citations and map findings to controls.
* Support the complete audit lifecycle from planning to remediation.
* Measure detection performance, citation accuracy, review workload and system latency.

### Non-goals

* No real client data, autonomous fraud accusations, payment blocking or regulatory certification.
* No production multi-tenancy or native SAP/Oracle integration in the MVP.
* No claim that a suspicious transaction alone establishes a missing or ineffective control.

## 2\. Real-world use cases

|Use case|Example|Detection|Release|
|-|-|-|-|
|Accounts payable|Same ₹2.45 lakh invoice paid twice|SQL matching; reversal and installment checks|MVP|
|Procurement|₹4.8 lakh purchase split into smaller invoices|Grouped SQL rules and ML|MVP|
|Approval compliance|Requester approves own purchase|Segregation-of-duties rule|MVP|
|Three-way matching|Invoice exceeds PO or received quantity|PO, receipt and invoice reconciliation|MVP|
|Vendor risk|Employee and vendor share bank account|Masked entity matching|MVP|
|Payment diversion|Vendor bank details changed shortly before payment|Temporal rules and evidence review|MVP|
|Employee expenses|Duplicate receipts or excessive reimbursement|SQL and document similarity|Extended|
|IT access|Departed employee retains privileged access|HR and identity reconciliation|Future|
|Continuous monitoring|Repeated exceptions or overdue corrective actions|Scheduled jobs and notifications|Extended|

P2P lifecycle: purchase requisition → approval → purchase order → goods receipt → invoice → three-way match → payment. Audit controls apply throughout the lifecycle.

## 3\. Users and permissions

|Capability|Admin|Auditor|Risk manager|Business owner|
|-|-|-|-|-|
|Manage users/configuration|Yes|No|No|No|
|Upload data and run audits|Yes|Yes|Yes (run)|No|
|Investigate findings|Yes|Yes|Yes|No|
|Approve findings|No|No|Yes|No|
|Assign remediation|No|Yes|Yes|No|
|Submit remediation evidence|No|No|No|Yes|
|View reports|Yes|Yes|Yes|Scoped|

Use one fictional organization and four demo accounts. Django REST Framework enforces capability checks and object scope. Admin, Auditor, Risk Manager and Business Owner are application roles. Risk Managers approve findings, Auditors submit findings for approval, and Business Owners submit evidence for assignments they own and see scoped reports.

### Migrating existing accounts and authentication

Preserve the React sign-in, account management and admin workflows. Port the Express auth and user routes, middleware, session lifecycle and email functions to Django. Keep `/api/auth/*` and `/api/users/*` compatible through cutover, including credentialed requests, camelCase fields and refresh behavior.

For an existing account database, rehearse a read-only export and idempotent import into a separate Django database. Preserve stable user IDs, role and account flags, and verified provider identities. Use a tested legacy bcrypt verifier and upgrade the password hash after successful local login. Google-only accounts have unusable local passwords. Preserve confirmed Admin assignments. Legacy `USER` and `MODERATOR` accounts require an explicit admin assignment before using audit features. Require sign-in again at cutover and reissue pending email links. Django becomes the sole backend after parity and rollback rehearsals pass.

## 4. Technology stack

|Layer|Technology|
|---|---|
|Frontend|Existing React 19, TypeScript, Vite and Tailwind CSS. Use shadcn/ui where useful for new audit screens.|
|Frontend state|Existing Redux Toolkit, TanStack Query and React Router. Use TanStack Table for the transaction explorer.|
|Forms and validation|Existing Formik and Yup for frontend forms. DRF serializers for backend validation.|
|Visualization|Recharts or ECharts, React Flow, Lucide and Framer Motion|
|Upload and preview|DRF multipart parsers, React Dropzone and React PDF|
|Backend|Python 3.12, Django 5.2 LTS and Django REST Framework (DRF). Use drf-spectacular for OpenAPI and django-cors-headers if separate origins are required.|
|Database|PostgreSQL, psycopg 3, Django ORM and Django migrations. Add the pgvector extension and its Django integration for vector retrieval.|
|Auth|Django custom user model, DRF permissions, Simple JWT behind a cookie-compatible adapter, bcrypt for imported hashes, Authlib for verified Google OAuth/OIDC and Django email backends|
|Jobs|Django services and persisted runs first. Add Celery and Redis for asynchronous runs, then Celery Beat for scheduled monitoring.|
|Data and ML|pandas, NumPy, scikit-learn, XGBoost, SHAP, SciPy and Faker|
|AI|Google Gemini Developer API via the Python `google-genai` SDK. Use a provider adapter and introduce LangGraph for the multi-step workflow.|
|RAG|Sentence Transformers, pgvector, cross-encoder reranker, pypdf and python-docx|
|MCP|FastMCP with read-only parameterized tools|
|Storage|Django file storage locally, S3-compatible storage via django-storages when hosting requires it|
|Reports|Django templates, WeasyPrint, python-docx and openpyxl|
|Evaluation|Custom gold-set harness, optional RAGAS|
|Testing and ops|pytest, pytest-django, Ruff, Vitest, Playwright, Docker Compose and GitHub Actions|

Use a modular Django project. Pin dependencies after checking the chosen Python, Django and DRF versions together. [Django compatibility](https://docs.djangoproject.com/en/5.2/releases/5.2/#python-compatibility) · [DRF requirements](https://www.django-rest-framework.org/#requirements) · [Simple JWT package](https://pypi.org/project/djangorestframework-simplejwt/) · [Google GenAI SDK](https://aistudio.google.com/docs/libraries)

## 5. Architecture

```mermaid
flowchart TD
    UI[React and TypeScript] -->|REST and run-status polling| API[Django REST Framework]
    API -->|Django ORM| DB[(PostgreSQL)]
    API --> D[Python audit services]
    API --> S[Django file storage]
    D --> R[Versioned policy retrieval]
    R --> DB
    D --> L[Gemini Developer API]
    D --> H[Human review]
    H --> P[Report generation]
    P --> S
    API -.-> Q[Redis and Celery for longer runs]
    Q -.-> D
```

Deterministic validation, calculations and detection precede AI drafting. Persist run progress, evidence, approval history, and dataset, rule, policy and model versions. Use status polling first. Add Redis, Celery, vector retrieval, LangGraph and read-only MCP tools when their workflow stages are implemented.

The UI, Django API, PostgreSQL and file storage run locally in the first milestone. Django calls Google's hosted Gemini API with masked synthetic evidence and relevant fictional policy clauses. Keep `GEMINI_API_KEY` and `GEMINI_MODEL` in backend configuration. Start with `gemini-3.5-flash-lite` on the free tier and confirm the AI Studio project's model access and quota with one synthetic request. Cap requests and use explicit AI status when Gemini is disabled, unavailable or out of quota. Findings and review remain available. [Gemini model and pricing](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite#pricing) · [Project rate limits](https://aistudio.google.com/docs/rate-limits) · [Data-use terms](https://aistudio.google.com/docs/terms#data-use-unpaid)

## 6\. Frontend pages

|Page|Requirements|Priority|
|-|-|-|
|Overview|Audited volume, flagged volume, potential exposure, trends, risk by department|P0|
|Audit engagements|Create engagement, scope, period, objectives, run history|P0|
|Data sources|CSV/XLSX import, mapping, validation, profiling|P0|
|Transaction explorer|Server-side pagination, filters, related records|P0|
|Findings|Risk score, rules, SHAP, citations, review status|P0|
|Policies|Upload, version, index, preview clauses|P0|
|Reports|Preview and export PDF/DOCX/Excel|P0|
|Investigations|Assignment, comments, evidence, review decisions|P1|
|Controls|Risk and control matrix, test results|P1|
|Vendor risk|Vendor history, bank changes, risk indicators|P1|
|Remediation|Owners, deadlines, evidence, closure|P1|
|AI evaluation|Confusion matrix, PR curve, citation and refusal metrics|P1|
|AI assistant|Grounded questions with citations|P1|
|Audit logs|Actor, action, timestamp, entity, change history|P1|
|Agent workflows|React Flow execution trace|P2|
|Settings|Rule thresholds, model configuration|P2|

UX: enterprise sidebar, accessible tables, responsive layouts, loading/error/empty states, evidence beside conclusions, explicit human-review status and source citations. Dashboard numbers must come from the API; label seeded demo data.

## 7\. Functional requirements

### FR1 — Engagement management

Create engagements with name, department, process, period, objectives, auditors, applicable policy versions and status. Lifecycle: planning → data collection → analysis → investigation → management review → remediation → reporting.

### FR2 — Data ingestion

Accept CSV/XLSX, map columns, validate types, nulls, duplicates, date ranges, currency and foreign keys. Return a quality profile and rejected-row reasons. Version datasets and mask names, addresses and bank accounts before LLM access. Support simulated SAP, Oracle, Dynamics and Tally exports; do not claim native integration.

### FR3 — Detection rules

|ID|Rule|
|-|-|
|R-001|Duplicate invoice payment|
|R-002|Split purchase orders or invoices|
|R-003|Self-approval|
|R-004|Missing mandatory PO|
|R-005|Employee-vendor bank or address match|
|R-006|Weekend high-value payment|
|R-007|Unusual vendor payment|
|R-008|Benford deviation at suitable group level|
|R-009|Invoice/PO amount mismatch|
|R-010|Approval limit exceeded|
|R-011|Payment to inactive vendor|
|R-012|Duplicate expense reimbursement (extended)|
|R-013|Recent vendor bank change|
|R-014|Missing goods receipt|
|R-015|Inactive employee with active access (future)|

Rules are versioned and configurable. Store thresholds, policy mappings, evidence and execution history. Mandatory-review rules override ML prioritization. Benford tests require suitable populations and sufficient sample sizes; deviation is not proof of fraud.

```yaml
id: R-010
name: Approval Limit Violation
category: procurement
enabled: true
severity: high
conditions:
  - field: transaction.amount
    operator: greater\_than
    value\_from: approver.approval\_limit
policy\_clause: '3.4'
control\_id: CTRL-004
requires\_human\_review: true
```

### FR4 — Policy RAG

Parse PDF/DOCX/TXT, chunk by numbered clause (fallback 300–400 tokens with overlap), embed with BGE-small or equivalent, retrieve top 8 and rerank to top 3–5. Preserve document ID, version, page and clause ID. Return violated/not\_violated/insufficient\_evidence with verified quotation and supporting transaction evidence. Check policy applicability dates and exceptions. Never fabricate citations.

### FR5 — Investigation management

Findings can become cases with assignment, comments, evidence attachments, activity history and management review. Statuses: open, under review, evidence requested, confirmed exception, false positive, escalated, closed. Confirmed exception does not mean confirmed fraud. Example: two matching ₹2.45 lakh payments require checking reversals and authorized installments before confirmation.

### FR6 — Controls and remediation

Maintain a risk and control matrix (RCM) with risk, control objective, owner, frequency, framework mapping, test procedure and evidence. Separate design adequacy and operating effectiveness; allow not tested and insufficient evidence. Corrective actions include owner, due date, priority, evidence, reviewer and closure date.

### FR7 — Reporting

Generate PDF, DOCX and Excel finding register. Include executive summary, scope, methodology, statistics, risk-rated findings, evidence, policy citations, control tests, root-cause hypotheses, management responses, recommendations, remediation, limitations and model risk card. Distinguish potential exposure from confirmed loss and deduplicate exposure across related findings.

### FR8 — Continuous monitoring (extended)

Daily duplicate-payment, approval, bank-change and remediation checks; weekly vendor risk and drift checks; monthly risk summary. Use Celery Beat, idempotency keys and stable finding fingerprints to avoid duplicate cases.

## 8\. Database design

|Domain|Tables|
|-|-|
|Organization|organizations, departments, users, roles|
|Audit|audit\_engagements, audit\_runs, audit\_scope, datasets|
|Finance|transactions, invoices, payments|
|Procurement|purchase\_orders, purchase\_order\_items, goods\_receipts|
|Vendors|vendors, vendor\_bank\_history, vendor\_documents|
|Employees|employees, expense\_claims, approval\_matrix|
|Detection|detection\_rules, rule\_executions, model\_predictions|
|Policies|policies, policy\_versions, policy\_clauses, embeddings|
|Controls|risks, controls, risk\_control\_mappings, control\_tests|
|Findings|findings, finding\_evidence, finding\_controls|
|Cases|cases, case\_comments, case\_activities|
|Remediation|corrective\_actions, remediation\_evidence|
|AI|agent\_runs, agent\_steps, llm\_logs, evaluation\_results|
|System|notifications, audit\_logs, generated\_reports|

Use UUID keys for audit-domain records and preserve imported account IDs as opaque strings. Define foreign keys, indexed organization/run/vendor/invoice fields, decimal monetary amounts, timestamps and immutable audit events in Django models. Configure the custom user model before the first Django migration. Record dataset, policy, rule and model versions on each run.

```sql
CREATE TABLE transactions (
    id UUID PRIMARY KEY,
    organization_id UUID NOT NULL,
    vendor_id UUID,
    employee_id UUID,
    approver_id UUID,
    purchase_order_id UUID,
    invoice_id UUID,
    department_id UUID,
    transaction_date TIMESTAMPTZ,
    posting_date TIMESTAMPTZ,
    amount NUMERIC(15,2) NOT NULL,
    currency VARCHAR(3) DEFAULT 'INR',
    payment_method VARCHAR(50),
    gl_account VARCHAR(50),
    description TEXT,
    status VARCHAR(30),
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

The SQL illustrates the target schema. Django models and migrations own table creation, foreign keys and indexes.

## 9\. Synthetic enterprise data

|Dataset|Scale target|
|-|-:|
|Transactions|100,000|
|Vendors|500|
|Employees|1,000|
|Departments|12|
|Purchase orders|20,000|
|Invoices|30,000|
|Goods receipts|18,000|
|Payments|28,000|
|Expense claims|10,000|
|Vendor bank changes|1,500|
|User access logs|50,000|
|Policies|8|
|Controls|40|

Start with 10,000 transactions and 2–3% seeded anomalies. Generate relationally consistent data, seasonal spending, recurring payments, partial deliveries, installments, refunds, reversals, legitimate weekend postings and other hard negatives. Store ground-truth labels separately from inference features. Seed random generators for reproducibility.

Example fictional policy clauses: 3.1 purchases above ₹50,000 require PO; 3.4 approval limits; 4.2 requester and approver must differ; 4.5 no threshold-avoidance splitting; 5.1 vendor KYC and dual verification; 6.2 duplicate invoice payment prohibition; 7.1 weekend posting justification above ₹25,000.

Public supplementary datasets: [AMLSim](https://github.com/IBM/AMLSim), [PaySim](https://www.kaggle.com/datasets/ealaxi/paysim1), [Credit Card Fraud](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud), [IEEE-CIS](https://www.kaggle.com/c/ieee-fraud-detection), [SEC EDGAR](https://www.sec.gov/edgar/search/). These support separate experiments, not validation of real procurement fraud performance.

## 10\. ML specification

* Features: log amount, amount/approval limit, vendor age, historical payment frequency, duplicate count, self-approval, address match, PO missing, invoice/receipt mismatch, weekend/month-end, GL account z-score, vendor bank-change recency and group-level Benford deviation.
* Baselines: SQL rules, logistic regression, Isolation Forest; main supervised model XGBoost; optional LightGBM challenger.
* Use chronological train/validation/test splits and keep related anomaly groups together. Fit preprocessing only on training data. Historical features must not use future information.
* Handle imbalance using class weights; evaluate precision, recall, F1, PR-AUC and recall at fixed FPR. Tune threshold against review cost and missed-anomaly cost.
* Initial blend: `risk\_score = 100 \* (0.4\*xgb\_prob + 0.3\*isolation\_normalized + 0.3\*rule\_score)`. Inputs are 0–1. Tune weights and normalization on validation data; this is a prioritization score, not a calibrated fraud probability.
* Initial score bands: high ≥80, medium 50–79, low <50. Separate business severity from model score using impact and likelihood.
* SHAP TreeExplainer: store top three signed features, baseline and output scale. Explain XGBoost predictions, not causation or the whole ensemble.
* Compare flag rates by department and vendor group; monitor PSI and performance drift. Test unseen anomaly patterns and document synthetic-data limitations.

## 11\. Agentic AI and MCP

```mermaid
flowchart TD
    A[Load audit scope] --> B[Run deterministic rules and available ML]
    B --> C[Collect related evidence with scoped Django queries]
    C --> D[Retrieve applicable policy clauses]
    D --> E[Draft structured policy assessment with Gemini]
    E --> F{Schema and evidence checks pass?}
    F -->|No| G[Request human review]
    F -->|Yes| H[Record draft with verified citations]
    G --> I[Auditor review and submission]
    H --> I
    I --> J[Risk Manager approval]
    J --> K[Persist audit trail and generate report]
```

Start with ordinary Django service functions and the Gemini structured JSON response. DRF, or an equivalent typed validator in the service layer, validates the result before persistence. Allow at most two retries for invalid structured responses within the run budget. Route weak retrieval, conflicting evidence and missing or mismatched quotations to human review. Add LangGraph state and internal read-only MCP retrieval tools after the first local workflow passes.

```python
from rest_framework import serializers


class VerdictSerializer(serializers.Serializer):
    verdict = serializers.ChoiceField(
        choices=("violated", "not_violated", "insufficient_evidence")
    )
    clause_id = serializers.CharField(allow_null=True)
    quote = serializers.CharField(allow_null=True)
    confidence = serializers.FloatField(min_value=0, max_value=1)
    reasoning = serializers.CharField()
```

MCP tools: `get\_transaction`, `get\_vendor\_profile`, `get\_related\_payments`, `get\_purchase\_order`, `get\_invoice\_details`, `get\_approval\_history`, `get\_vendor\_bank\_changes`, `get\_department\_risk`, `search\_policy\_clauses`, `get\_control\_test\_results`, `get\_audit\_summary`. Use parameterized queries, restricted views, read-only credentials, organization scope, row limits and timeouts. Avoid arbitrary SQL; if added, parse and allow-list it in addition to database permissions.

AI assistant example questions: Why is procurement high risk? Which vendors have the highest risk? Which policies are violated most often? Which actions are overdue? What evidence supports this finding? All answers cite scoped data and policy sources.

## 12\. API specification

New audit endpoints use `/api/v1`. Preserve the existing `/api/auth` and `/api/users` contracts through the Django cutover. Generate OpenAPI with drf-spectacular and derive TypeScript API types from it.

|Method|Path|Purpose|
|-|-|-|
|GET|/dashboard|Executive analytics|
|POST|/audits|Create engagement|
|GET|/audits/{id}|Engagement details|
|POST|/datasets|Upload data|
|POST|/datasets/{id}/validate|Validate data|
|GET|/transactions|Paginated explorer|
|POST|/audits/{id}/runs|Start a persisted run. Use Celery when asynchronous execution is added.|
|GET|/runs/{id}|Run status|
|GET|/runs/{id}/events|Optional SSE upgrade after polling|
|GET|/findings|Filter findings|
|GET/PATCH|/findings/{id}|Evidence and review|
|POST|/cases|Create investigation|
|POST|/cases/{id}/comments|Add note|
|GET|/vendors/{id}/risk|Vendor profile|
|GET|/controls|Control library|
|POST|/controls/{id}/tests|Record test|
|POST|/policies|Upload policy|
|GET|/policies/{id}/clauses|Policy clauses|
|POST|/remediation|Create action|
|PATCH|/remediation/{id}|Update action|
|POST|/reports|Generate report|
|POST|/ai/chat|Grounded assistant|
|GET|/ai/runs/{id}/trace|Agent trace|
|GET|/evaluation|Evaluation metrics|
|GET|/audit-logs|Activity history|

## 13. Repository structure

```text
Audit_Copilot/
├── Frontend/                   # Existing Vite app and React auth screens
│   ├── src/
│   └── package.json
├── Backend/                    # Target Django backend after cutover
│   ├── manage.py
│   ├── config/                 # Settings, URL configuration and server entry points
│   ├── accounts/               # Custom user, auth, admin and migration commands
│   ├── audits/                 # Engagements, datasets, runs, transactions and findings
│   ├── policies/               # Policy versions, clauses and retrieval
│   ├── ai/                     # Gemini client, validation and evaluations
│   ├── reports/                # Templates and exports
│   ├── tests/
│   ├── pyproject.toml
│   ├── .env.example
│   └── Dockerfile
├── data/                       # Synthetic data, policies and evaluation fixtures
├── docs/
│   └── IMPLEMENTATION_PLAN.md
├── compose.yaml
└── README.md
```

Keep each Django app's models and migrations with that app. Add controls and remediation apps as those workflows are implemented. Stage Django separately during migration, then switch the existing `Backend/` entry point after testing the frontend and migrated accounts.

## 14\. Security and responsible AI

|Risk|Control|
|-|-|
|Data leakage|PII masking, scoped access, redacted logs|
|Unauthorized access|JWT verification and server-side RBAC|
|SQL injection|Parameterized queries and restricted DB roles|
|Prompt injection|Treat documents as untrusted data, isolate instructions, restrict tools|
|Hallucination|Exact quote validation plus semantic evidence checks|
|Incorrect fraud accusations|Mandatory human review|
|Model bias and drift|Group analysis, PSI, monitoring|
|Report tampering|Versioning and approval history|
|Malicious uploads|Type/size checks, safe parsing, restricted storage|

Align financial controls with COSO, information security with ISO 27001, and AI governance with NIST AI RMF. Framework alignment is not certification. Store redacted prompt and tool traces, model IDs and policy versions with retention limits.

## 15\. Evaluation and acceptance targets

|Metric|Target|
|-|-|
|Seeded anomaly recall|≥90%|
|False-positive rate|≤5%|
|Precision|≥70% aspirational|
|Review workload reduction|≥95% aspirational|
|Retrieval hit@5|≥95%|
|Citation accuracy|≥90%|
|Verdict accuracy|≥90%|
|Unsupported claim rate|≤5%|
|Correct refusal rate|≥90%|
|Schema validity|≥99%|
|Core test coverage|≥70%|
|Paginated API latency|<500 ms p95|
|Detection on 10k transactions|<60 seconds|
|End-to-end audit on 10k|<5 minutes aspirational|
|Report generation|<15 seconds aspirational|

Build 40–60 labeled RAG cases including 10–15 tricky negatives. Compare retrieval with/without reranking. Citation accuracy requires correct clause and exact quote; evaluate whether the quote actually supports the conclusion separately. Run deterministic tests in CI and separate live LLM evaluations with budget limits.

Business simulation: 10,000 transactions, 2.5% anomaly prevalence, 90% recall, 2% FPR gives 225 true positives, 195 false positives, 420 reviews, 25 missed anomalies and 95.8% review-volume reduction versus full manual review. Precision is 53.6%, illustrating why targets must be evaluated jointly. At three minutes per transaction the theoretical saving is 479 hours, excluding investigation and system overhead. These are simulated numbers, not measured results.

## 16\. Testing strategy

* Unit: every SQL rule, feature transformation, PII masking, citation validation, risk scoring and permissions.
* Integration covers a clean Django migration, a migration rehearsal from a legacy account snapshot, auth API parity, and upload → audit → findings → report on 500 rows. Verify dataset isolation, safe retries and a 10,000-row local replay.
* ML: held-out metrics, leakage checks, unseen anomaly types, baseline comparison.
* AI: mocked deterministic tests, live gold-set evaluation, malicious policy instructions and weak-evidence refusals.
* Frontend: Vitest component tests and Playwright end-to-end flows.
* Security: forbidden access, malicious uploads, unsafe SQL, cross-organization access and sensitive log checks.

## 17. Implementation sequence

Use the [implementation checklist](IMPLEMENTATION_PLAN.md) to record verified completion by stage.

1. Baseline the existing backend and frontend auth contract. Document the current database schema, migration mapping and rollback point.
2. Boot Django REST Framework and PostgreSQL locally. Configure the Vite API connection and complete a free-tier Gemini smoke test from Python.
3. Port the full Express backend and rehearse importing existing accounts. Test auth, users, roles, email, Google sign-in and session behavior before switching the React app to Django.
4. Build the first P2P workflow with a 500-row synthetic dataset, deterministic rules, evidence and the transaction and findings views.
5. Add versioned policy retrieval and validated Gemini drafts. Verify citations, record review decisions and export the first report.
6. Validate one-command local startup, all four roles, Gemini fallback and the full workflow at 10,000 rows.
7. Complete the remaining local PRD scope, including the full P2P rules, ML and SHAP, richer policy retrieval, control mapping, reports and evaluations. Add extended workflows in the order set out in the checklist.
8. Plan and configure cloud hosting once the local release criteria pass.

## 18. Deployment

For the initial local profile, Docker Compose brings up React, Django and PostgreSQL. Store uploads and reports on a local volume. Use Django's console email backend for local email flows and enable Google OAuth only when demo credentials are configured. Gemini requires an internet connection for live generation. Core audit work also runs with AI disabled.

Add a local Redis and Celery profile when background processing is ready. Evaluate hosted frontend, Django API and worker, managed PostgreSQL, Redis and object storage after local acceptance. Verify current costs before choosing services, then configure hosted secrets, HTTPS, cookie and OAuth settings, database backups, restore, and health checks.

## 19\. Future extensions

Process mining with PM4Py; graph-based employee/vendor relationships with NetworkX or Neo4j; invoice OCR; safe natural-language SQL; semantic expense duplicate detection; regulatory change tracking; MLflow model governance; Langfuse/OpenTelemetry traces; what-if risk analysis; IT general controls auditing.

## 20\. Risks and limitations

Scope creep: prioritize P2P and defer expense/IT modules. Synthetic data: add realistic hard negatives and report limitations. LLM cost: batch or cache only equivalent evidence contexts, including policy/model versions. Hallucination: verify quotes and semantic support. Demo reliability: cached runs and recorded walkthrough. Findings are review leads, not proof of fraud; model performance on synthetic data does not establish real-world effectiveness.

## 21. Definition of done

### First local milestone

* [ ] One-command local startup, documented environment variables and reproducible synthetic data.
* [ ] The React app uses Django for the complete auth and user API. Legacy account migration, session rotation, role checks and rollback have been rehearsed.
* [ ] A free-tier Gemini call succeeds on synthetic evidence. The key stays server-side, and the audit workflow still completes with AI disabled or unavailable.
* [ ] Run a 500-row smoke audit and a 10,000-row local audit through upload, deterministic findings, citation verification, Risk Manager approval and report export.

### Local PRD release

* [ ] Demonstrate the MVP P2P rules, explainable ML, policy citations and control mapping on the seeded benchmark.
* [ ] Record the human review and audit trail. Export PDF and DOCX reports with at least 10 evidence-backed synthetic findings and an Excel finding register.
* [ ] Pass core permission, security and guardrail tests. Publish evaluation results and limitations, including missed targets.
* [ ] Publish the README, architecture diagram, model risk card and demo video.

## 22\. Interview and portfolio positioning

Explain why deterministic detection precedes LLM reasoning, how class imbalance and leakage were handled, how thresholds reflect business costs, why SHAP is not proof, how policy citations are verified, how read-only MCP limits risk, and how controls are assessed from evidence. Demonstrate the complete audit lifecycle in two minutes: upload → run → investigate duplicate payment → verify policy → approve exception → export report.

### Resume description (use only after implementation)

**AI Audit Copilot — Enterprise Risk \& Compliance Intelligence Platform**

React, TypeScript, Python, Django REST Framework, PostgreSQL, Gemini, XGBoost, SHAP, LangGraph, RAG, MCP, Redis and Docker.

* Developed an AI-assisted internal audit platform for procurement compliance, financial anomaly detection and enterprise control monitoring.
* Implemented SQL rules and explainable ML models for suspicious transactions and approval exceptions.
* Designed a policy-grounded agent workflow with verified citations, secure evidence retrieval and audit report generation.
* Built a React dashboard with investigation, remediation, role-based access and AI evaluation workflows.

Add measured results only after evaluation. This is an independent portfolio project, not a PwC product or an assertion of PwC endorsement.
