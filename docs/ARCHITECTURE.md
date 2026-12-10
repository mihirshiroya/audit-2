# Audit Copilot architecture

This page describes the system as built through Phase 11. Diagrams use Mermaid, so GitHub renders them inline.

## 1. System context

```mermaid
flowchart LR
    subgraph Browser
        UI["React 19 + Vite SPA<br/>TanStack Query / Table, shadcn/ui, Recharts, React Flow"]
    end

    subgraph Django["Django 5.2 + DRF (port 5000)"]
        AUTH["accounts<br/>JWT cookies, CSRF, sessions,<br/>role capability map"]
        V1["/api/v1 router<br/>capability check + org scope on every view"]
        SVC["Domain services<br/>datasets, detection, ml, policies,<br/>ai, cases, controls, remediation, reports"]
        EVT["audits.events<br/>append-only AuditEvent"]
        AST["assistant<br/>LangGraph workflow + read-only tools"]
    end

    subgraph Data
        PG[("PostgreSQL 16/17<br/>+ pgvector")]
        FS[["Private file storage<br/>uploads, reports"]]
        MC[["Model cache<br/>XGBoost bundle, BGE-small,<br/>MiniLM cross-encoder"]]
    end

    subgraph Async["Optional worker profile"]
        RD[(Redis)]
        CW["Celery worker<br/>runs, reports"]
        CB["Celery Beat<br/>daily / weekly / monthly checks"]
    end

    GEM["Google Gemini API<br/>(optional, masked evidence only)"]
    MCP["FastMCP server<br/>(stdio, read-only tools)"]

    UI -- "REST, credentialed cookies,<br/>run-status polling" --> AUTH
    UI --> V1
    V1 --> SVC
    SVC --> EVT
    V1 --> AST
    SVC --> PG
    EVT --> PG
    AST --> PG
    SVC --> FS
    SVC --> MC
    SVC -. "REDIS_URL set" .-> RD
    RD --> CW
    CB --> RD
    CW --> SVC
    SVC -. "GEMINI_API_KEY set" .-> GEM
    AST -. "GEMINI_API_KEY set" .-> GEM
    MCP --> PG
```

Without `REDIS_URL`, Celery runs every task inline (`CELERY_TASK_ALWAYS_EAGER`), so the app needs only PostgreSQL. Without `GEMINI_API_KEY`, AI status is `disabled` and findings fall back to the rule's mapped policy clause. Neither changes the API contract.

## 2. Audit run pipeline

Deterministic work always runs before any model or LLM step, and AI output is a draft until a human decides.

```mermaid
flowchart TD
    A["CSV / XLSX upload<br/>type, size and safe-parse checks"] --> B["Validate + map columns<br/>types, nulls, duplicates, FKs, dates, currency"]
    B --> C["Load ledger<br/>DatasetVersion, vendors, POs, invoices,<br/>receipts, payments, transactions"]
    C --> D["Detection engine<br/>13 versioned YAML rules (R-001 … R-014)"]
    D --> E["Findings<br/>stable fingerprint, evidence, severity"]
    C --> F["Feature builder<br/>15 PRD §10 features"]
    F --> G["ML scoring<br/>XGBoost + Isolation Forest + rule score"]
    E --> G
    G --> H["Blended risk score<br/>rule floor, mandatory-review override,<br/>SHAP top-3, PSI + group flag rates"]
    H --> I["Policy retrieval<br/>rule mapping → pgvector top 8 → cross-encoder top 5"]
    I --> J{"Gemini enabled?"}
    J -- no --> K["Mapped clause citation<br/>status: disabled"]
    J -- yes --> L["Structured verdict<br/>schema + exact-quote check, ≤ 2 retries"]
    L --> M{"Checks pass?"}
    M -- no --> N["Route to human review"]
    M -- yes --> O["Draft assessment with verified quote"]
    K --> P["Auditor proposes conclusion"]
    N --> P
    O --> P
    P --> Q["Risk Manager approves or returns"]
    Q --> R["AuditEvent + evidence snapshot + policy version"]
    R --> S["Reports: PDF (WeasyPrint), DOCX, XLSX register<br/>versioned, SHA-256, model risk card"]
    Q --> T["Investigation cases / corrective actions<br/>Business Owner submits evidence"]
```

## 3. Assistant workflow

```mermaid
flowchart LR
    START((start)) --> plan["plan<br/>pick tools for the question"]
    plan --> gather["gather<br/>call read-only tools,<br/>org scope, row limits, timeouts"]
    gather --> retrieve["retrieve<br/>policy clauses"]
    retrieve --> compose["compose<br/>Gemini or deterministic summary"]
    compose --> verify{"verify<br/>every claim cited?"}
    verify -- yes --> finalize["finalize<br/>store AgentRun + trace"]
    verify -- no --> finalize
    finalize --> END((end))
```

Tools (shared by the assistant and the FastMCP server): `get_transaction`, `get_vendor_profile`, `get_related_payments`, `get_purchase_order`, `get_invoice_details`, `get_approval_history`, `get_vendor_bank_changes`, `get_department_risk`, `search_policy_clauses`, `get_control_test_results`, `get_audit_summary`, `get_finding_evidence`. None of them accept SQL.

## 4. Backend apps

| App | Responsibility |
|-|-|
| `accounts` | Custom user, JWT-in-cookie auth, sessions, Google OAuth, `ROLE_CAPABILITIES` and `HasCapability` |
| `organizations` | Organization, departments, membership, `scope.py` helpers for org filtering |
| `audits` | Engagements, lifecycle state machine, append-only `AuditEvent` |
| `datasets` | Upload, column mapping, validation profile, PII masking of rejected values |
| `ledger` | P2P domain tables, transaction explorer, vendor risk |
| `detection` | YAML rule registry, engine, runs, findings, review state machine, dashboard, rule settings |
| `ml` | Features, training, scoring, SHAP, PSI, fairness checks, model configuration |
| `policies` | Policy versions, clause parsing (TXT/PDF/DOCX), embeddings, retrieval |
| `ai` | Gemini adapter, structured verdicts, quote check, `LLMLog`, RAG gold-set evaluation |
| `assistant` | LangGraph graph, tools, `AgentRun` traces, FastMCP server |
| `cases` | Investigations: comments, activity, evidence attachments |
| `controls` | Risks, controls, RCM mapping, control tests |
| `remediation` | Corrective actions, evidence submissions, overdue view |
| `monitoring` | Scheduled checks, idempotency keys, in-app notifications |
| `reports` | PDF/DOCX/XLSX builders, versioned `GeneratedReport` |
| `common` | Pagination, OpenAPI helpers, PII masking, attachment safety, DB encoding checks |

## 5. Trust boundaries

| Boundary | Control |
|-|-|
| Browser → API | HttpOnly JWT cookies, CSRF on cookie writes, auth throttling, CORS allow-list |
| API → data | Capability check per view, organization filter per queryset, Business Owner scoping to own assignments |
| Upload → storage | Extension and content-type checks, size caps, safe CSV/XLSX parsing, private storage root |
| Data → LLM | PII masking of names, addresses and bank accounts; policy text treated as untrusted data; request cap per run |
| LLM → database | Schema validation, exact-quote check, explicit AI status, human approval before any conclusion |
| Assistant tools | Read-only ORM queries, organization scope, row limits, timeouts, no free-form SQL |
| Audit trail | `AuditEvent` refuses update and delete at queryset and model level |
