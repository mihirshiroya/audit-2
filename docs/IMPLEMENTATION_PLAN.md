# Audit Copilot implementation checklist

This checklist turns the [PRD v2.1](AI_Audit_Copilot_PRD.md) into a step-by-step full-stack build. Each phase is a vertical slice: it ships the Django models and `/api/v1` endpoints **and** the React screens that use them, so every phase ends with something you can click through in the browser.

Mark an item `[x]` only after its **Check** passes, and record the test, command, or commit that proved it.

**Ground rules (apply to every phase)**

- Backend: one Django app per domain (`accounts`, `organizations`, `audits`, `policies`, `ai`, `reports`, then `controls`, `cases`, `remediation`). Models and migrations live with their app. Use UUID keys for audit records, `DecimalField` for money, and `timestamptz` for timestamps.
- Every new endpoint gets a capability check (see 2.4), an organization/engagement scope filter, and a deny-case test.
- Every state change in the audit domain writes an immutable `AuditEvent` (actor, action, entity, before/after, time).
- Frontend: regenerate TypeScript types from OpenAPI after any API change. Data comes from TanStack Query, and Redux stays for auth state only. Every page has loading, error and empty states. Label seeded demo data.
- Deterministic detection runs before any AI step. AI output is only a draft until a human reviews it.

---

## Phase 0. Baseline — done

- [x] Review the PRD's workflow, role matrix and acceptance targets.
- [x] Inspect the React frontend and the old Express/Prisma auth and user routes. Confirm credentialed requests and access/refresh cookies.
- [x] Confirm that Django 5.2 LTS supports Python 3.12, and that `gemini-3.5-flash-lite` has a free tier and structured output.
- [x] Update the PRD to v2.1.
- [x] Record the auth contract. Django serves every Express route path in `/api/auth/*` and `/api/users/*`, with the same camelCase payloads and `{success, message, data}` responses. *Check: route-by-route comparison and an HTTP smoke test (register, login, profile, refresh, sessions, logout, 403 deny cases).*
- [x] Rollback point: Git revision `7b293d8` still contains the Express backend.

## Phase 1. Backend foundation and tooling

Goal: a reproducible PostgreSQL-only Django project with an API schema, a test runner, linting, CI and a working Gemini call.

- [x] Django 5.2.20, DRF, Simple JWT, `django-cors-headers`, `psycopg` 3 and `dj-database-url`, pinned (now in `pyproject.toml` + `uv.lock`). *Check: `manage.py check` on Python 3.12.*
- [x] PostgreSQL is required: settings refuse to start without a PostgreSQL `DATABASE_URL`. *Check: startup fails without `DATABASE_URL` and with a SQLite URL.*
- [x] One-command local startup: `docker compose up --build` runs React on :3000, Django on :5000 and `pgvector/pgvector:pg17` on :5432. `/health` checks the database.
- [x] Dependencies are in `Backend/pyproject.toml` (runtime `dependencies` plus a `dev` dependency group) and locked in `Backend/uv.lock`. Added `drf-spectacular`, `pytest`, `pytest-django`, `pytest-cov`, `ruff`, `factory-boy` and `google-genai`. `requirements.txt` is removed, and the Dockerfile uses `uv sync --frozen --no-dev`. *Check: `uv sync --frozen` into an empty venv, then the full suite passes (87 tests).*
- [x] `pytest` is the runner (Django `TestCase` suites run unchanged). Ruff config is in `pyproject.toml` (lint `E,F,W,I,B,UP,DJ,S`; formatter, line length 120). *Check: `uv run pytest` → 87 passed; `ruff check .` and `ruff format --check .` are clean.*
- [x] OpenAPI is served at `/api/schema/` (public in development, authenticated otherwise), with Swagger UI at `/api/docs/` in development only. Every auth/users/Google view is documented via `common.schema.documented`. The `/api/v1/` router (`config/api_v1.py`) serves `GET /api/v1/me/capabilities`. `Backend/common` holds `StandardPagination` (keeps the `{success, data, pagination}` envelope) and the schema helpers. The error envelope stays in `config/api.py`, and base permissions are in `accounts/permissions.py`. *Check: `manage.py spectacular --validate --fail-on-warn` passes with 26 paths, and `common/tests.py` asserts that the auth, users, Google and v1 routes are present.*
- [ ] GitHub Actions CI (`.github/workflows/ci.yml`) with a pgvector PostgreSQL service: Ruff, `manage.py check`, `makemigrations --check`, schema validation (uploaded as an artifact), `pytest --cov`, and frontend `npm run build`. Frontend `npm run lint` runs but is non-blocking: the existing starter code has 62 `no-explicit-any`-style errors, to be cleared in Phase 3 (then remove `continue-on-error`). *Check: every step passes locally; still needs a green run on the first PR.*
- [ ] Gemini smoke command: `manage.py gemini_smoke` sends one fictional, pre-masked prompt with a JSON response schema to `GEMINI_MODEL` (default `gemini-3.5-flash-lite`), then prints the model, latency, validated output and an exact-quote check. It reports `quota_exceeded`/`unavailable` errors explicitly, and `GEMINI_API_KEY` stays backend-only. *Check: the "AI disabled" path is tested in `common/tests.py`; the live success run is pending — follow [SETUP.md §2](SETUP.md#2-gemini-test-call).*

## Phase 2. Auth, users and roles — mostly done

- [x] Custom user model with preserved string IDs and profile fields. *Check: migration `0001_initial`.*
- [x] Register, login, refresh rotation, logout, logout-all, session listing and revocation, profile, password change, email verification and password reset. HttpOnly cookies, CSRF for cookie clients, database-backed session revocation. *Check: `test_auth.py` (11 tests).*
- [x] Google popup sign-in, direct credential sign-in, link, unlink and status, verified server-side. *Check: `test_google.py` (7 tests, mocked).*
- [x] Admin user listing with filters, stats, activate/deactivate and role editing. Non-admins are scoped to their own account. *Check: `test_users.py` (7 tests).*
- [x] Legacy import command with bcrypt verify-and-rehash. *Check: `test_legacy_import.py` (2 tests).*
- [x] Express, Prisma and the backend Node dependencies are removed. Django is the only backend.
- [x] **2.4 Capability layer.** `accounts/permissions.py` has a single `ROLE_CAPABILITIES` map from the PRD §3 matrix (`manage_users`, `upload_data`, `run_audit`, `investigate`, `approve_finding`, `assign_remediation`, `submit_evidence`, `view_reports`), plus `has_capability()` and a DRF `HasCapability(Capability.X, ...)` permission factory. Business Owners hold `view_reports` but are listed in `SCOPED_REPORT_ROLES`, so report views must filter them to their own assignments. Legacy `USER`/`MODERATOR` and inactive accounts get no audit capabilities. `GET /api/v1/me/capabilities` returns the role, its capabilities and `reportsScoped` for nav gating in Phase 3. *Check: `test_permissions.py` (58 tests — all 48 role × capability pairs, denials included, through both the map and the DRF permission, plus the endpoint for every role and the 401 case).*
- [x] Seed one verified demo account per role with `seed_demo_users`. Show the role on the Profile page. *Check: all four can sign in through the React app — `e2e/demo-roles.spec.ts` signs in each role and asserts the Profile's "Account role" (4 passed, 2026-12-08).*
- [ ] Exercise Google sign-in and linking live with real OAuth credentials. Steps are in [SETUP.md §1](SETUP.md#1-google-sign-in). *Check: a manual run recorded here (date and steps passed). Deferred on 2026-12-08 pending an interactive Google test account.*
- N/A for this checkout. No legacy snapshot or `LEGACY_DATABASE_URL` was available on 2026-12-08. If a snapshot is supplied, rehearse `import_legacy_users`, compare counts, and test one local and one Google account.

## Phase 3. Frontend foundation — done

Goal: replace the starter auth screens' layout with the enterprise app shell that every later page plugs into.

- [x] Set up shadcn/ui in the Vite app (Tailwind v4 is already installed). Define design tokens: one brand color, neutrals, and semantic risk colors for high, medium and low. *Check: `components.json` (primitives in `src/components/primitives`), tokens in `src/index.css` (`--primary`, `risk-high/medium/low`); `npm run build` passes (2026-12-08).*
- [x] App shell: a collapsible sidebar with sections (Overview, Engagements, Data, Transactions, Findings, Investigations, Controls, Vendors, Remediation, Policies, Reports, AI, Audit logs, Settings, Admin), a top bar with the user menu, and breadcrumbs. Nav items are hidden by capability, and routes are guarded by capability (reuse `ProtectedRoute` and `AdminRoute`). *Check: `e2e/demo-roles.spec.ts` asserts the exact nav list and an access-denied route for each demo role — 4 passed (2026-12-08).*
- [x] API layer: `openapi-typescript` generates `src/api/schema.d.ts` from `/api/schema/`, behind an `npm run gen:api` script. A typed client wraps the existing axios instance (keep its CSRF and refresh interceptors). Add query-key conventions for TanStack Query. *Check: `npm run gen:api` against the running backend reproduced `schema.d.ts` with no diff, and the build passes (2026-12-08).*
- [x] Shared building blocks: a server-paginated `DataTable` (TanStack Table with URL-synced filters, sort and page), `StatusBadge`, `RiskScore`, `EmptyState`, `ErrorState`, page skeletons, a `DemoDataBanner`, and a confirm dialog. *Check: `src/components/workspace/*`, covered by `workspace.test.tsx`.*
- [x] Testing: Vitest with React Testing Library for components, and Playwright with a sign-in fixture for each role. *Check: `npm test` → 5 passed; `DEMO_PASSWORD=… npx playwright test` → 4 passed, one sign-in per role (2026-12-08).*
- [x] `npm run lint` is clean, so the CI lint step is now blocking (`continue-on-error` removed).

## Phase 4. Organization, engagements and the audit trail — done

Backend (`organizations`, `audits` apps):

- [x] Models: `Organization`, `Department`, and a user → organization `Membership` (one organization per user). `manage.py seed_organization` seeds Apex Manufacturing Pvt. Ltd. (INR) with 12 departments and adds the demo accounts. *Check: migrations applied, `makemigrations --check` clean (2026-12-08).*
- [x] Models: `AuditEngagement` (name, department, process, period, objectives, auditors, policy versions, status) with the lifecycle planning → data collection → analysis → investigation → management review → remediation → reporting. Allowed transitions are enforced in `audits/services.py::transition_engagement` (illegal moves return 409).
- [x] `AuditEvent`: append-only (`AuditEventQuerySet` and the model refuse update/delete with `ImmutableAuditEventError`), written only through `audits/events.py`, indexed on organization + entity + time and organization + time.
- [x] Endpoints: `POST/GET /api/v1/audits`, `GET/PATCH /api/v1/audits/{id}`, `POST /api/v1/audits/{id}/transition`, `GET /api/v1/audit-logs` (Admin-only, filters `search`, `action`, `entityType`, `entityId`, ordering by `createdAt`). *Check: `audits/tests/test_engagements.py` (24 tests — cross-organization scope, role deny cases, illegal transitions, event creation and immutability); full suite 117 passed, Ruff clean (2026-12-08).*

Frontend:

- [x] Engagements list and create form (Formik + Yup), and an engagement detail page with a lifecycle stepper, transition note and run history (empty for now).
- [x] Audit logs page: a URL-synced filterable table (search, action, record type) of time, actor, action, entity link and an expandable field-by-field change diff (`components/audit-log/ChangeDiff.tsx`). *Check: `e2e/engagements.spec.ts` — Admin creates an engagement, moves it to data collection and finds both events (with the diff and note) in the audit log; Auditor is denied the audit log. `npx playwright test` → 6 passed; `npm run lint`, `npm run build`, `npm test` pass (2026-12-08).*

## Phase 5. Synthetic data, ingestion and the transaction explorer — done

Backend (`ledger`, `datasets` apps):

- [x] Domain models: `Vendor`, `VendorBankHistory`, `Employee`, `ApprovalMatrix`, `PurchaseOrder` and items, `GoodsReceipt`, `Invoice`, `Payment`, `Transaction`, with indexes on organization, run, vendor and invoice. Use decimal amounts with INR as the default currency. *Check: `ledger/migrations/0001_initial.py`, `makemigrations --check` clean (2026-12-08).*
- [x] `data/generator/`: a seeded Faker + NumPy generator that writes relationally consistent CSVs. Presets: `--rows 500` (fixture) and `--rows 10000`, with 2–3% seeded anomalies plus hard negatives (reversals, installments, legitimate weekend postings, partial deliveries). Ground-truth labels go in a separate `labels.csv` that is never loaded as features. *Check: `datasets/tests/test_generator.py` — seed 42 reproduces the committed `data/fixtures/p2p-500` byte-for-byte, another seed differs, anomaly rate 2.2%, and no label columns in upload files (2026-12-08).*
- [x] `Dataset` + `DatasetVersion` models. `POST /api/v1/datasets` accepts multipart CSV uploads with size and type limits, safe parsing and private storage. `POST /api/v1/datasets/{id}/validate` checks the column mapping, types, nulls, duplicates, date ranges, currency and foreign keys, and returns a quality profile with rejected-row reasons. *Check: `datasets/tests/test_ingestion.py` — malformed CSV, non-CSV/binary/wrong content type, oversized file, wrong types, unknown references, labels refused, ERP header mapping, masked rejected values, role and organization scope.*
- [x] PII masking service for names, addresses and bank accounts, applied to every value that could reach an LLM. *Check: `common/test_pii.py`; rejected-row values and API bank accounts are masked.*
- [x] `GET /api/v1/transactions`: server-side pagination, filters (vendor, department, date, amount range, status) and related-record expansion. Plus `GET /transactions/filters` and `GET /transactions/{id}` (PO, items, receipts, invoice, payment, vendor with masked bank history). *Check: `ledger/tests/test_transactions.py::test_p95_under_500ms_on_10k_rows` passes on 10k rows; full suite 143 passed, Ruff clean (2026-12-08). Fixed: row dates are now ISO strings in IST.*

Frontend:

- [x] Data sources page (`pages/data/DataSources.tsx`): React Dropzone upload, a column-mapping step, a validation profile with rejected-row details, and the dataset version list.
- [x] Transaction explorer (`pages/transactions/TransactionExplorer.tsx`): `DataTable` with URL-synced filters and a side sheet showing the related PO, receipt, invoice, payment and vendor. *Check: `e2e/data-transactions.spec.ts` — Auditor uploads the 500-row fixture, sees the profile (500 transactions accepted), filters by amount and opens the side sheet; Business Owner is denied both pages. 2 passed; `npm run lint`, `npm run build`, `npm test` pass (2026-12-08).*

## Phase 6. Detection rules, audit runs and findings — done

Backend (`detection` app):

- [x] `DetectionRule` (versioned, YAML-defined as in PRD §FR3, with thresholds, policy clause, control ID and `requires_human_review`), `AuditRun` (status, progress, plus the dataset, rule and model versions it used), `RuleExecution`, `Finding` (stable fingerprint, risk score, severity, status) and `FindingEvidence`. *Check: `detection/migrations/0001_initial.py`, rule definitions in `detection/rules/*.yaml`, `makemigrations --check` clean (2026-12-09).*
- [x] Implement the MVP rules in order, each with positive, negative and hard-negative unit tests:
  - R-001 duplicate payment (with reversal and installment checks), R-003 self-approval, R-004 missing mandatory PO — these three first;
  - then R-002, R-005, R-006, R-009, R-010, R-011, R-013 and R-014.
  *Check: `detection/tests/test_rules.py` — positive, negative and hard-negative tests for all 11 rules, plus `test_every_yaml_rule_has_an_implementation` (2026-12-09).*
- [x] `POST /api/v1/audits/{id}/runs` starts a persisted run (synchronous service for now), `GET /api/v1/runs/{id}` returns status for polling, and `GET/PATCH /api/v1/findings[/{id}]` lists and reviews findings. Retrying a run must not duplicate findings (fingerprint uniqueness). *Check: `detection/tests/test_runs.py::test_retry_does_not_duplicate_findings` (second run adds 0 findings and keeps review state) and `::test_recall_on_500_row_labels` (11 labeled anomalies, recall 1.0, false-positive rate 0.0) (2026-12-09).*
- [x] `GET /api/v1/dashboard`: audited volume, flagged volume, potential exposure (deduplicated across related findings), trends, and risk by department. *Check: `test_runs.py::test_dashboard_deduplicates_exposure`; full suite 187 passed, Ruff clean, `spectacular --validate --fail-on-warn` passes (2026-12-09).*

Frontend:

- [x] Run panel on the engagement page (`components/engagements/RunPanel.tsx`): start a run, see a progress bar via polling, and view run history.
- [x] Findings list (`pages/findings/FindingsList.tsx`, filter by rule, severity, status and department) and finding detail (`pages/findings/FindingDetail.tsx`): the evidence table, rule and threshold, related transactions, and a review status badge, with evidence shown next to the conclusion.
- [x] Overview page with Recharts KPIs and charts, all from `/dashboard` (`components/overview/OverviewAnalytics.tsx`). *Check: `e2e/findings.spec.ts` — Auditor uploads the fixture, runs detection, filters to R-001, opens the finding, inspects evidence and the related transaction, saves a review, and sees the dashboard; Business Owner is denied findings. `npx playwright test` → 10 passed; `npm run lint`, `npm run build`, `npm test` pass (2026-12-09).*

## Phase 7. Policies and grounded Gemini drafts

Backend (`policies`, `ai` apps):

- [ ] `Policy`, `PolicyVersion` (effective dates) and `PolicyClause` (clause ID, page, text). Upload TXT first, then PDF (pypdf) and DOCX (python-docx). Split by numbered clause, falling back to 300–400 token chunks. Seed the fictional clauses 3.1, 3.4, 4.2, 4.5, 5.1, 6.2 and 7.1.
- [ ] Retrieval v1: map each rule's `policy_clause` to the applicable clause version, plus keyword search. (pgvector comes in Phase 10.)
- [ ] Gemini provider adapter: structured JSON output, `VerdictSerializer` validation, an exact-quote check against the stored clause text, at most two retries, a per-run request cap, timeouts, and explicit AI status values (`disabled`, `unavailable`, `quota_exceeded`, `ok`). Only masked evidence is sent. Store redacted prompts and responses in `LLMLog`. Ambiguous or mismatched results go to human review.
- [ ] `POST /api/v1/policies`, `GET /api/v1/policies/{id}/clauses`, and a "draft assessment" action on findings. *Check: mocked tests for each AI status and for a fabricated quote. Findings still work with AI disabled.*

Frontend:

- [ ] Policies page: upload, version list, and a clause browser with a preview.
- [ ] A citation card on finding detail showing the verdict, the clause with its quote highlighted, the policy version, confidence, an "AI draft — needs review" label, and the AI status when unavailable.

## Phase 8. Review workflow and the first report

Backend:

- [ ] Finding review state machine: Auditor submits → Risk Manager approves or returns with a comment. Each decision records the actor, decision, time, evidence snapshot and policy version as an `AuditEvent`. *Check: tests for all four roles, including forbidden approvals.*
- [ ] `reports` app: `POST /api/v1/reports` builds a PDF with WeasyPrint and Django templates. It includes the executive summary, scope, methodology, reviewed findings with evidence and citations, limitations, and potential exposure shown separately from confirmed loss. Reports are stored as versioned `GeneratedReport` files. *Check: under 15 s on the 500-row run.*

Frontend:

- [ ] Review actions on finding detail (submit, approve, return) shown only to roles that can perform them, plus a review history timeline.
- [ ] Reports page: generate, view the list, preview and download.

## Phase 9. First local milestone acceptance (PRD §21)

- [x] Run the 10,000-row dataset end to end with `manage.py benchmark_detection --rows 10000 --out ../docs/benchmarks/phase9-10k.json`. *Check (2026-12-09, seed 7, PostgreSQL 16): detection 3.37 s (target < 60 s), recall 0.974, precision 0.957, false-positive rate 0.1% (230 labeled anomalies, 236 findings), deterministic citation mapping 100% of findings, API p95 93.7 ms over 75 requests (transactions 116 ms, findings 14 ms, dashboard 33 ms), PDF report 0.72 s. All measured targets met; results in [`docs/benchmarks/phase9-10k.json`](benchmarks/phase9-10k.json). Gemini citation accuracy is not measured until a key is configured — run with `--ai-sample 20` (see [SETUP.md §2](SETUP.md#2-gemini-test-call)).*
- [x] Playwright "two-minute demo" E2E (`e2e/review-report.spec.ts`): upload → run → investigate a duplicate payment → verify the policy → approve the exception → export the report. Routine tests run with Gemini disabled, so the citation falls back to the rule's mapped clause. *Check: `DEMO_PASSWORD=… npx playwright test` → 15 passed in 37.5 s (2026-12-09). The small live Gemini check is the same `--ai-sample` benchmark run and stays pending a key.*
- [x] From a clean checkout: start PostgreSQL, migrate, `manage.py seed_demo` (demo users, Apex organization, P2P policy, the 500-row fixture and one detection run), then run the demo. Steps and results are in the README ("Run the demo"). *Check: on an empty database, `migrate` + `seed_demo` finished in 1.9 s and raised 14 findings; backend suite 255 passed (2026-12-09). Run natively against PostgreSQL 16 because this sandbox has no Docker daemon; the Compose path uses the same commands through `docker compose exec backend`.*

## Phase 10. Deterministic audit workflow (remaining local PRD scope, part 1)

These slices only use deterministic code and the existing Django/React patterns (CRUD, state machines, aggregation, file export), so they come first. Each is its own backend + frontend slice.

- [ ] **Vendor risk page:** vendor history, bank-change timeline and risk indicators (`GET /api/v1/vendors`, `GET /api/v1/vendors/{id}/risk`).
- [ ] **Investigations:** `Case`, `CaseComment`, `CaseActivity` and evidence attachments, with statuses open → under review → evidence requested → confirmed exception / false positive / escalated → closed. Investigations page with assignment, comments and an activity feed.
- [ ] **Remediation:** `CorrectiveAction` and `RemediationEvidence` with owner, due date, priority, reviewer and closure. Business Owners see only their assignments and submit evidence. Remediation page plus an overdue view.
- [ ] **Controls:** `Risk`, `Control`, `RiskControlMapping` and `ControlTest`, with design adequacy kept separate from operating effectiveness, including "not tested" and "insufficient evidence". Controls page with the RCM table and a test-recording form. Map findings to controls.
- [ ] **Settings page:** rule thresholds and enable/disable (creates a new rule version). Admin only. (Model configuration moves to Phase 11 with the ML slice.)
- [ ] **Remaining rules and ingestion:** XLSX import, R-007 unusual vendor payment, R-008 Benford (only for suitable populations and sample sizes), and full three-way matching. Simulated SAP/Oracle/Dynamics/Tally export mappings.
- [ ] **More report formats:** DOCX (python-docx) and an Excel finding register (openpyxl). (The model risk card section follows the ML slice in Phase 11.)

## Phase 11. ML, AI and background infrastructure (remaining local PRD scope, part 2)

These slices need new runtimes (scikit-learn/XGBoost, embeddings, Redis/Celery, LangGraph) and labeled evaluation sets, so they follow Phase 10.

- [ ] **ML:** a chronological split with grouped anomalies, features from PRD §10, logistic regression / Isolation Forest / XGBoost, the blended risk score, SHAP top-3 stored per prediction, and PSI and group flag-rate checks. Mandatory-review rules still override ML. SHAP appears on finding detail. Add model configuration to the Settings page and the model risk card section to reports.
- [ ] **AI evaluation page:** confusion matrix, PR curve, and citation and refusal metrics from a 40–60 case labeled RAG gold set.
- [ ] **RAG v2:** pgvector extension, BGE-small embeddings, retrieve the top 8 and rerank with a cross-encoder to the top 3–5. Compare retrieval with and without the reranker (target hit@5 ≥ 95%).
- [ ] **Background work:** Redis + Celery for runs and reports (the polling API stays the same), and a Compose profile. Celery Beat for the PRD §FR8 daily, weekly and monthly checks, with idempotency keys, plus in-app notifications.
- [ ] **Assistant and agents:** LangGraph workflow, read-only FastMCP tools (PRD §11 list) with org scope, row limits and timeouts, a grounded `POST /api/v1/ai/chat`, and `GET /api/v1/ai/runs/{id}/trace`. Assistant page with citations, and an agent workflow page with a React Flow trace.

## Phase 12. Local release acceptance (PRD §15, §21)

- [ ] Security tests: forbidden and cross-organization access, malicious uploads, prompt injection in policy text, sensitive log redaction.
- [ ] Core test coverage ≥ 70%. CI runs all deterministic tests.
- [ ] Produce PDF and DOCX reports with ≥ 10 evidence-backed findings, plus the Excel register.
- [ ] Measure against every PRD §15 target on 10k rows and run the extended 100k benchmark. Publish the results and limitations, including missed targets.
- [ ] README, architecture diagram, model risk card and demo video.

## Phase 13. Cloud deployment (after local acceptance)

- [ ] Check current hosting costs and quotas. Choose frontend hosting, the Django API and worker, managed PostgreSQL with pgvector, Redis and object storage (`django-storages`).
- [ ] Hosted secrets, HTTPS, secure cookie and CSRF settings, OAuth redirect URIs, migrations on deploy, backups and a restore test, and health checks.
- [ ] Rehearse deploy and rollback, then repeat the Phase 9 demo on the hosted site with the same synthetic inputs.
