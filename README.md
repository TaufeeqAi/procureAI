# ProcurenixAI

**Procurement intelligence and orchestration platform for enterprise purchasing teams.**

ProcurenixAI is a decision workspace for purchase officers. It sits on top of an existing
purchase-requisition / ERP landscape rather than replacing it, and carries each requisition from
intake through sourcing, quote evaluation, supplier selection, approval, purchase order and
delivery — with a multi-agent AI layer that explains every recommendation against auditable,
deterministic facts.

> **Status:** active development (milestones 0–6 complete, milestone 7 hardening pending). Not
> yet production-ready — see [Known limitations](#known-limitations) before deploying.

---

## Table of contents

- [Key capabilities](#key-capabilities)
- [Design principles](#design-principles)
- [Architecture](#architecture)
- [Technology stack](#technology-stack)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Domain model](#domain-model)
- [Deterministic intelligence engine](#deterministic-intelligence-engine)
- [AI orchestration](#ai-orchestration)
- [API reference](#api-reference)
- [Frontend application](#frontend-application)
- [Testing and quality](#testing-and-quality)
- [Security considerations](#security-considerations)
- [Deployment](#deployment)
- [Observability](#observability)
- [Roadmap](#roadmap)
- [Known limitations](#known-limitations)
- [Contributing](#contributing)
- [Documentation](#documentation)
- [License](#license)

---

## Key capabilities

| Area | What the platform provides |
|---|---|
| **Requisition workspace** | One workspace per purchase requisition (PR) with eight tabs: overview, requirement validation, sourcing, supplier communication, quotes, decision, approval and timeline. |
| **Supplier intelligence** | Weighted, versioned supplier scoring (price, quality, delivery, commercial terms), rule-based risk assessment, historical price benchmarking and scorecards. |
| **Sourcing records** | Buyers create requisitions and suppliers (one at a time or imported from CSV or Excel), with who at each supplier receives RFQs. |
| **RFQ dispatch** | Send an RFQ to up to 20 suppliers. Each gets a private link, emailed or shared on WhatsApp, to a mobile quote page that needs no account. Links expire at the deadline and can be replaced; reminders go out automatically. |
| **Quote evaluation** | Landed-cost comparison (unit price × quantity + freight + GST, split into CGST + SGST or IGST) with benchmark variance and delivery-slack analysis. Quotes are checked against the usual GST rate for their HSN heading. |
| **Comparison sheet** | A comparative statement of every quote, printable as PDF and exported to Excel. |
| **Files** | Drawings on requisitions for suppliers to download, and suppliers' quotation documents, in S3-compatible storage (Cloudflare R2). |
| **Decision support** | A deterministic recommendation with a statistically gated confidence band, plus interactive what-if re-scoring by weights, quantity and required date. |
| **Multi-agent AI analysis** | Six specialised agents (requirement, supplier, quote, risk, negotiation, analyst) orchestrated with LangGraph and streamed live to the UI. |
| **Grounded Q&A** | Ask questions about a requisition; answers cite evidence IDs from an application-controlled evidence catalog. |
| **Global assistant** | A tool-calling assistant for portfolio-level questions (pending approvals, supplier risk, savings opportunities, dashboard KPIs). |
| **Negotiation drafting** | AI-drafted supplier negotiation messages anchored to the benchmark and the deterministic winner. |
| **Auditable approvals** | Idempotent, state-checked approval of a supplier, recorded immutably with the recommended supplier, any override, the landed value and the buyer's note. |
| **AI run audit trail** | Every AI run is persisted — outcome, model that answered, graph and prompt versions, and each agent step. |
| **Fulfilment tracking** | Purchase orders with frozen cost breakdowns, delivery timelines and exceptions, notifications and global search. |

---

## Design principles

1. **Deterministic facts are authoritative; AI explains them.** Every number that drives a
   decision — supplier score, landed cost, benchmark variance, risk level, confidence — is
   produced by pure, unit-tested Python functions. Language models interpret those facts; they
   never compute or override them.
2. **AI output is validated, not trusted.** A validation gate rejects any agent output that
   selects a supplier other than the deterministic winner, references an unknown supplier or
   quote, or cites evidence that is not in the catalog.
3. **The application owns the evidence.** The evidence catalog is generated server-side for each
   run. Models may cite evidence IDs but cannot create them.
4. **AI is read-only.** Recommendations explain and prioritise; they never mutate procurement
   state. No SQLAlchemy session or ORM object crosses into the agent graph — only serialisable
   facts.
5. **Confidence is earned by evidence.** Confidence is a deterministic function of historical
   sample size and score separation, not a model's self-assessment. Thin history yields
   `INSUFFICIENT_DATA` rather than a confident-looking number.
6. **One contract across the stack.** Backend schemas serialise to camelCase via a shared
   `CamelModel` base so the TypeScript domain types in `frontend/types/` match the wire format
   exactly. Calculations ported from TypeScript preserve JavaScript arithmetic semantics
   (including `Math.round` half-up rounding for tax).

---

## Architecture

### System overview

```mermaid
flowchart LR
    subgraph Browser
        SC["Next.js server components<br/>(pages, data fetching)"]
        CC["AI workspace<br/>(client components)"]
    end

    subgraph Backend["FastAPI · /api/v1"]
        R["Routers"] --> S["Services"]
        S --> E["Deterministic engine<br/>app/calculations"]
        R --> AIS["AI service"]
        AIS --> E
        AIS --> G["LangGraph pipeline<br/>6 agents"]
        G --> V["Output validator"]
    end

    DB[("PostgreSQL<br/>domain data + graph checkpoints")]
    GEM["Google Gemini<br/>(primary)"]
    GRQ["Groq<br/>(fallback)"]

    SC -- "REST / JSON" --> R
    CC -- "SSE stream / REST" --> R
    S --> DB
    G -- "checkpoints" --> DB
    G --> GEM
    GEM -. "on error" .-> GRQ
```

### Layering

| Layer | Location | Responsibility |
|---|---|---|
| Presentation | `frontend/app`, `frontend/components` | Server-rendered pages; client components for interactive AI surfaces. |
| API client | `frontend/lib/api` | Typed fetch wrappers, timeout and error mapping, SSE parsing. |
| HTTP API | `backend/app/api` | FastAPI routers, request validation, consistent `{code, message}` errors. |
| Services | `backend/app/services` | Query composition and business logic per resource. |
| Truth engine | `backend/app/calculations` | Pure scoring, pricing, risk, benchmark and what-if functions. |
| AI orchestration | `backend/app/ai` | Agents, prompts, LangGraph graph, validators, streaming, Q&A. |
| Persistence | `backend/app/models`, `backend/alembic` | SQLAlchemy 2.0 async ORM and Alembic migrations. |

---

## Technology stack

| Concern | Technology |
|---|---|
| Frontend framework | Next.js 16 (App Router), React 19, TypeScript 5 |
| Styling | Tailwind CSS v4, Geist fonts, `lucide-react` icons |
| Markdown rendering | `react-markdown` + `remark-gfm` |
| Backend framework | FastAPI, Pydantic v2, `pydantic-settings`, Uvicorn |
| Persistence | PostgreSQL 17 (16+ supported), SQLAlchemy 2.0 async, `asyncpg`, Alembic (`psycopg` 3 for migrations) |
| AI orchestration | LangGraph, LangChain, `langgraph-checkpoint-postgres` |
| Language models | Google Gemini (primary) via `langchain-google-genai`; Groq (fallback) via `langchain-groq` |
| Testing | pytest, pytest-asyncio, httpx, against PostgreSQL 17 |
| CI | GitHub Actions (`.github/workflows/ci.yml`) |
| Monitoring | Sentry (optional, both apps), JSON logs with request IDs |
| Code quality | Ruff (backend); ESLint, Prettier, `tsc` (frontend) |
| Packaging | Hatchling + `uv.lock` (backend); npm (frontend) |
| Containers | Docker, Docker Compose |

---

## Repository structure

```
procurement-ai/
├── backend/
│   ├── app/
│   │   ├── main.py              Application factory, CORS, exception handlers, lifespan
│   │   ├── api/                 HTTP routers (one module per resource, plus ai.py and chat.py)
│   │   ├── ai/                  Agent orchestration
│   │   │   ├── agents/          Requirement, supplier, quote, risk, negotiation, analyst, question
│   │   │   ├── graphs/          LangGraph pipeline definition
│   │   │   ├── evaluation/      Golden-set evaluation helpers
│   │   │   ├── prompts.py       Versioned prompts and shared guardrails
│   │   │   ├── schemas.py       Strict structured-output contracts
│   │   │   ├── service.py       Run, stream and ask entry points
│   │   │   └── validators.py    Deterministic output validation gate
│   │   ├── calculations/        Pure truth engine: pricing, supplier score, risk, benchmark, what-if
│   │   ├── core/                Settings, database engine/session, exceptions, logging
│   │   ├── models/              SQLAlchemy ORM models (18 tables)
│   │   ├── schemas/             Pydantic response schemas (CamelModel)
│   │   ├── services/            Business logic per resource
│   │   └── integrations/        Reserved for e-mail / ERP connectors
│   ├── alembic/                 Async migration environment and versions
│   ├── scripts/                 Operational scripts (LangGraph checkpointer setup)
│   ├── seed/                    Demonstration dataset
│   ├── tests/                   ai/, api/, calculations/, services/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   └── pyproject.toml
├── frontend/
│   ├── app/                     Routes: login, (app) route group, per-PR workspace tabs
│   ├── components/              ai/, procurement/, suppliers/, rfq/, quotes/, orders/, delivery/, layout/, ui/
│   ├── lib/                     api/ clients, hooks/, constants/, utils/
│   ├── types/                   Domain types mirroring backend camelCase schemas
│   └── package.json
├── docs/architecture/           Design system, IA, state machines, AI UX, decision records
└── notes/                       Milestone delivery summaries
```

---

## Getting started

### Prerequisites

| Tool | Version |
|---|---|
| Node.js | 20.9 or later |
| Python | 3.12 or later |
| PostgreSQL | 16 or later (or Docker) |
| Docker + Compose | Optional, recommended for the backend |
| API keys | Google Gemini (required for AI features); Groq (optional fallback) |

### 1. Clone

```bash
git clone <repository-url> procurement-ai
cd procurement-ai
```

### 2. Backend — Docker (recommended)

```bash
cd backend
cp .env.example .env            # add GEMINI_API_KEY (and optionally GROQ_API_KEY)
docker compose up --build
```

Compose starts PostgreSQL, applies migrations, loads the demonstration dataset and serves the API
on `http://localhost:8000`. Interactive API docs are available at `http://localhost:8000/docs`.

Create the LangGraph checkpoint tables once per database (required while
`LANGGRAPH_CHECKPOINT_ENABLED=true`):

```bash
docker compose exec api python -m scripts.setup_langgraph_checkpointer
```

### 2b. Backend — local Python environment

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"          # or: uv sync --extra dev

cp .env.example .env             # set DATABASE_URL and API keys
alembic upgrade head
python -m seed.seed
python -m scripts.setup_langgraph_checkpointer
uvicorn app.main:app --reload
```

### 3. Frontend

```bash
cd frontend
cp .env.example .env.local       # NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
npm install
npm run dev
```

Open `http://localhost:3000` and choose **Try the demo**. To sign in with real accounts, set
`NEON_AUTH_BASE_URL` and `NEON_AUTH_COOKIE_SECRET` in `frontend/.env.local` and the matching
`AUTH_JWKS_URL` and `AUTH_ISSUER` in `backend/.env` (see [Configuration](#configuration)).

### 4. Verify

```bash
curl http://localhost:8000/health
curl http://localhost:8000/api/v1/requisitions/PR-2026-00983/decision
```

The demonstration dataset centres on requisition **PR-2026-00983** (200 × bearing housing
BH-2045) with three competing supplier quotes. Open
`http://localhost:3000/requisitions/PR-2026-00983/decision` and select **Run AI analysis** to see
the full streamed agent pipeline.

---

## Configuration

Configuration is read from environment variables, with `backend/.env` loaded automatically.
Process environment variables take precedence over the `.env` file.

### Backend

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `ProcurenixAI` | Title shown in the OpenAPI documentation. |
| `API_V1_PREFIX` | `/api/v1` | Mount point for all versioned routes. |
| `ENVIRONMENT` | `development` | Deployment environment label. With `production`, the API refuses to start if `DEBUG` is on, no AI key is set, `DATABASE_URL` points at localhost, `CORS_ORIGINS_RAW` lists only localhost, sign-in isn't configured, the demo is on without a `DEMO_SESSION_SECRET`, `STORAGE_BACKEND=local` or `EMAIL_PROVIDER=console` is set, `CRON_SECRET` is shorter than 32 characters, or no public frontend address is known for supplier links. |
| `DEBUG` | `true` | Enables SQL statement echo. Must be `false` in production. |
| `DEMO_MODE` | `true` | Offers "Try the demo": visitors get a session in the shared Demo Company without an account. |
| `DATABASE_URL` | `postgresql+asyncpg://procurement:procurement@localhost:5432/procurement_ai` | Async database URL. The sync URL used by Alembic and the checkpointer is derived from it. |
| `CORS_ORIGINS_RAW` | `http://localhost:3000` | Comma-separated list of allowed browser origins. |
| `LOG_LEVEL` | `INFO` | Root log level. |
| `LOG_FORMAT` | `text` | `json` writes one JSON object per line, with the request ID; use it on hosted environments. |
| `SENTRY_DSN` | — | Optional. Sends unhandled errors to Sentry. |
| `SENTRY_TRACES_SAMPLE_RATE` | `0.0` | Share of requests traced for performance in Sentry. |
| `AI_RATE_LIMIT_ENABLED` | `true` | Limits the four endpoints that call a model. |
| `AI_RATE_LIMIT_PER_IP` | `5/minute;40/day` | Allowance per signed-in person, or per IP for demo visitors. Units: `second`, `minute`, `hour`, `day`. |
| `AI_RATE_LIMIT_GLOBAL` | `300/day` | Allowance across all clients, so the model quota holds even if IPs are faked. |
| `AUTH_JWKS_URL` | — | **Required in production.** Neon Auth's public keys: `<Auth URL>/.well-known/jwks.json`. Empty means demo sessions only. |
| `AUTH_ISSUER` | — | **Required in production.** The token issuer: the Auth URL's origin, e.g. `https://ep-xxx.neonauth.<region>.aws.neon.tech`. |
| `AUTH_AUDIENCE` | issuer | The token audience; Neon Auth uses the issuer. |
| `AUTH_REQUIRE_VERIFIED_EMAIL` | `true` | Accepting an invitation needs the invited address, verified. |
| `DEMO_SESSION_SECRET` | random per start | **Required in production with the demo on.** Signs demo sessions; at least 32 random characters. |
| `DEMO_SESSION_HOURS` | `8` | How long a demo session lasts. |
| `DEMO_SESSION_RATE_LIMIT` | `10/hour;30/day` | Demo sessions one IP may start. |
| `DEMO_WRITE_RATE_LIMIT` | `30/hour;100/day` | Changes demo visitors may make to the shared Demo Company, per IP. |
| `FRONTEND_URL` | first non-local CORS origin | The web app's address, used in the links sent to suppliers. |
| `SUPPLIER_LINK_RATE_LIMIT` | `60/minute;1000/day` | Requests to the supplier quote page per IP. |
| `EMAIL_PROVIDER` | `console` locally, `none` in production | `resend` sends through Resend; `console` writes emails to the log (development only); `none` sends nothing, and buyers share links themselves. |
| `RESEND_API_KEY`, `EMAIL_FROM` | — | **Required with `EMAIL_PROVIDER=resend`.** `EMAIL_FROM` must be on a domain verified in Resend, e.g. `ProcurenixAI <rfq@mail.example.com>`. |
| `EMAIL_DAILY_LIMIT_PER_COMPANY` | `50` | Emails (RFQs and reminders) one company may send per day. The Demo Company never sends email. |
| `CRON_SECRET` | — | Turns on `POST /internal/reminders/run`, which must send it in `X-Cron-Secret`. At least 32 random characters. |
| `STORAGE_BACKEND` | `local` locally, `none` in production | `s3` for any S3-compatible store (Cloudflare R2); `local` keeps files in `STORAGE_LOCAL_DIR` (development only); `none` turns uploads off. |
| `STORAGE_LOCAL_DIR` | `var/uploads` | Folder for `STORAGE_BACKEND=local`. |
| `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | — | **Required with `STORAGE_BACKEND=s3`.** For R2 the endpoint is `https://<account id>.r2.cloudflarestorage.com`. |
| `S3_REGION` | `auto` | Region name; R2 uses `auto`. |
| `MAX_UPLOAD_MB` | `10` | Largest file accepted. |
| `GEMINI_API_KEY` | — | **Required for AI features.** Primary model credentials. |
| `GEMINI_MODEL` | `gemini-flash-latest` | Primary model name. |
| `GROQ_API_KEY` | — | Optional. Enables automatic fallback to Groq when Gemini fails. |
| `GROQ_MODEL` | `qwen/qwen3-32b` | Fallback model name. |
| `GROQ_TEMPERATURE` | `0.0` | Sampling temperature (applied to primary and fallback models). |
| `GROQ_MAX_TOKENS` | `4096` | Output token limit (applied to both models). |
| `GROQ_TIMEOUT_SECONDS` | `60` | Per-call timeout (applied to both models and each agent attempt). |
| `GROQ_MAX_RETRIES` | `2` | Client-level retries per model call. |
| `LANGGRAPH_CHECKPOINT_ENABLED` | `true` | Persist graph state to PostgreSQL per thread. |
| `AI_GRAPH_VERSION` | `procurement-graph.v1` | Version label stamped on every AI run. |
| `AI_PROMPT_VERSION` | `procurement-prompts.v3` | Version label stamped on every AI run. |
| `AI_UX_STREAM_HEARTBEAT_SECONDS` | `15` | Interval between SSE heartbeat events while agents work. |
| `LANGSMITH_API_KEY`, `LANGSMITH_TRACING` | — / `false` | Reserved for tracing; not yet wired into the runtime. |

### Frontend

| Variable | Default | Description |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | Backend base URL **including** the `/api/v1` prefix. |
| `NEXT_PUBLIC_DEMO_MODE` | — | Reserved for the planned demo-mode indicator. |
| `NEON_AUTH_BASE_URL` | — | The Neon branch's Auth URL. Empty means "Try the demo" only. Server-side. |
| `NEON_AUTH_COOKIE_SECRET` | — | Signs the session cookie; at least 32 random characters. Server-side. |

---

## Domain model

### Requisition lifecycle

```mermaid
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> VALIDATING
    VALIDATING --> READY_FOR_SOURCING
    READY_FOR_SOURCING --> RFQ_IN_PROGRESS
    RFQ_IN_PROGRESS --> RESPONSES_RECEIVED
    RESPONSES_RECEIVED --> ANALYSIS_READY
    ANALYSIS_READY --> AWAITING_APPROVAL
    AWAITING_APPROVAL --> APPROVED
    APPROVED --> PO_CREATED
    PO_CREATED --> FULFILLMENT
    FULFILLMENT --> COMPLETED
    COMPLETED --> [*]
```

Requisitions may additionally carry exception flags: `VALIDATION_FAILED`, `NO_SUPPLIER_RESPONSE`,
`QUOTE_INVALID`, `DELIVERY_RISK`, `APPROVAL_REJECTED`, `EXTERNAL_SYSTEM_FAILURE`.

### Core entities

| Entity | Tables | Notes |
|---|---|---|
| Requisition | `requisitions`, `sourcing_events` | Material, part code, quantity, required date, delivery state, status, exceptions. One sourcing event per requisition groups its RFQs, quotes, award and PO. |
| Supplier | `suppliers`, `supplier_contacts`, `supplier_price_history`, `supplier_transactions` | GSTIN and state, contacts who receive RFQs (and how their details were obtained), performance rates, risk level, approval status, history used for benchmarks. |
| RFQ | `rfqs`, `rfq_recipients`, `rfq_links`, `communication_messages` | Who was asked, how it reached them, whether they opened, quoted or declined; each supplier's private link (only a hash of its token); buyer / supplier / AI-draft message threads. |
| Quote | `quotes` | Commercial terms, HSN code, GSTIN and states, checks, review and validation status. Landed cost is always computed, never stored. |
| Files and consent | `attachments`, `consents` | Uploaded files (the file itself is in object storage) and each privacy notice a supplier accepted, with its exact text. |
| Purchase order | `purchase_orders`, `po_line_items` | Cost breakdown is frozen at issue time. |
| Delivery | `deliveries`, `delivery_timeline_steps`, `delivery_exceptions` | Fulfilment tracking. |
| Approval | `procurement_approvals` | One immutable approval per requisition, keyed by a client idempotency key. |
| AI | `ai_runs`, `agent_runs`, `ai_recommendations` | Run header (outcome, model, versions), per-agent steps, and the latest live recommendation. Seed rows carry no `run_id`. |
| Platform | `users`, `notifications` | |

---

## Deterministic intelligence engine

All functions in `backend/app/calculations/` are pure: no database access, no model calls, no
wall-clock dependency. They are versioned and covered by unit tests.

| Calculation | Module | Definition |
|---|---|---|
| Landed cost | `pricing.py` | `subtotal = qty × unit price`; `tax = round_half_up((subtotal + freight) × GST%)`; `total = subtotal + freight + tax`. |
| GST split | `gst.py` | Supplier and delivery in the same state: CGST and SGST, half each. Different states: IGST. Shown only when both states are known. |
| Quote checks | `gst.py` | A GST rate that isn't current, or differs from the usual rate for the HSN heading, or a quantity other than the one asked for, sends the quote for review; it can't be approved until a buyer marks it reviewed. |
| Supplier score (`supplier-score.v2`) | `supplier_score.py` | `0.30 × price + 0.25 × quality + 0.25 × delivery + 0.20 × commercial`, each on 0–100. |
| Price score | `supplier_score.py` | `lowest quoted price ÷ this price × 100`. |
| Quality / delivery score | `supplier_score.py` | Acceptance rate × 100 / on-time rate × 100. A supplier with no past orders scores a neutral 50 (v2; v1 scored 0). |
| Commercial score | `supplier_score.py` | `payment-terms days ÷ 45 × 100`, capped at 100; missing terms score a neutral 50. |
| Risk | `risk.py` | Rule-based findings (invalid quote, late or tight delivery, supplier risk tier, performance) → `LOW` / `MEDIUM` / `HIGH`. |
| Benchmark | `benchmarking.py` | Median of historical unit prices for the normalised material name; variance in %. |
| What-if | `what_if.py` | Re-scores candidates under caller-supplied weights (incl. risk), quantity and required date. |

**Confidence policy** (`services/intelligence_service.py`):

```
confidence = 0.6 × min(historical_samples / 20, 1) + 0.4 × min(score_margin / 10, 1)
```

| Condition | Band | Recommendation state |
|---|---|---|
| fewer than 3 historical transactions | `INSUFFICIENT_DATA` | `INSUFFICIENT_DATA` |
| confidence ≥ 0.80 | `HIGH` | `READY` |
| confidence ≥ 0.55 | `MEDIUM` | `REVIEW_REQUIRED` |
| otherwise | `LOW` | `REVIEW_REQUIRED` |

---

## AI orchestration

### Agent pipeline

```mermaid
flowchart LR
    START((start)) --> REQ[Requirement agent]
    REQ --> SUP[Supplier agent]
    REQ --> QUO[Quote agent]
    REQ --> RSK[Risk agent]
    SUP --> NEG[Negotiation agent]
    RSK --> NEG
    SUP --> ANL[Procurement analyst]
    QUO --> ANL
    RSK --> ANL
    NEG --> ANL
    ANL --> VAL{{Validation gate}}
    VAL --> END((end))
```

Supplier, quote and risk analysis run in parallel; explicit join barriers ensure downstream agents
never observe partial sibling state.

| Agent | Output contract | Role |
|---|---|---|
| Requirement | `RequirementAnalysis` | Normalises the requirement, constraints and genuinely missing information. |
| Supplier | `SupplierAnalysis` | Explains the deterministic ranking and trade-offs. |
| Quote | `QuoteAnalysis` | Summarises validation status, pricing and benchmark position. |
| Risk | `RiskAnalysis` | Turns deterministic findings into an executive risk view and mitigations. |
| Negotiation | `NegotiationDraft` | Drafts a target price and message for the recommended supplier. |
| Procurement analyst | `FinalAIAnalysis` | Inspects the authoritative facts via a read-only tool, then writes the decision narrative. |
| Question (on demand) | `AIQuestionAnswer` | Answers buyer questions with cited evidence and stated uncertainty. |

### Guardrails

- **Shared system guardrails** in every prompt: never invent prices, metrics, dates or risks;
  never recompute provided arithmetic; cite only catalogued evidence; treat validation status
  literally; never mutate state.
- **Strict schemas**: every agent returns a Pydantic model with `extra="forbid"` and bounded field
  lengths; each agent gets two attempts under a timeout.
- **Validation gate** (`app/ai/validators.py`) rejects the run if:
  - the supplier, negotiation or analyst agent targets anyone other than the deterministic winner;
  - any agent references an unknown supplier or quote;
  - any agent cites an evidence ID outside the catalog.
- **Model resilience and attribution**: each agent tries Gemini, then Groq, and records the model
  that actually produced its output. A run's `model` lists every model that answered a step (for
  example `gemini-flash-latest, qwen/qwen3-32b` when some steps fell back).
- **Version stamping**: every run records `graph_version`, `prompt_version` and model.
- **Persistence**: the streamed and blocking endpoints share one code path. Each run is written to
  `ai_runs` when it starts and closed as completed or failed (including client disconnects), with
  one `agent_runs` row per agent. A successful run stores its recommendation; `GET …/decision`
  serves it for as long as it still matches the deterministic winner and score, and falls back to
  the deterministic recommendation otherwise.

### Streaming protocol

`POST /api/v1/ai/procurement/{pr_number}/stream` returns `text/event-stream`. Each event carries
`type`, `run_id`, `pr_number`, `thread_id`, a monotonically increasing `sequence`, a
`timestamp` and a `data` payload.

| Event | Emitted when |
|---|---|
| `run.started` | Facts are loaded and the graph begins. |
| `activity` | An agent starts, completes or fails. |
| `heartbeat` | No activity for `AI_UX_STREAM_HEARTBEAT_SECONDS` (keeps proxies from closing the stream). |
| `run.completed` | The validated recommendation and negotiation draft are ready. |
| `run.failed` | Execution or validation failed; `data` carries `code` and `message`. |

```mermaid
sequenceDiagram
    participant UI as Decision workspace
    participant API as FastAPI
    participant TE as Truth engine
    participant G as LangGraph
    participant LLM as Gemini / Groq
    UI->>API: POST /ai/procurement/{pr}/stream
    API->>TE: build deterministic facts + evidence catalog
    API-->>UI: run.started
    API->>G: astream(initial state)
    loop each agent
        G->>LLM: structured prompt
        LLM-->>G: schema-validated output
        G-->>API: activity
        API-->>UI: activity
    end
    API->>API: validate outputs against facts
    API-->>UI: run.completed (recommendation, negotiation)
```

### Global assistant

`POST /api/v1/ai/chat` runs a bounded tool-calling loop (up to three rounds) over read-only tools:
dashboard summary, pending approvals, supplier risks and cost-saving opportunities. On a
requisition page, the header assistant switches to grounded per-PR Q&A instead.

---

## API reference

All routes are prefixed with `/api/v1`. Responses are camelCase JSON. Errors share one shape:
`{"code": "<machine_code>", "message": "<human message>"}`. Full schemas are published at `/docs`.

Every route except `/auth/demo`, `GET /invitations/{token}`, the supplier quote page
(`/supplier-quote`), `/files/{token}`, `/internal/*` and the health checks needs
`Authorization: Bearer <token>`: a Neon Auth token, or a demo session from `POST /auth/demo`.
Business routes act in one company: the one named by the `X-Organization-ID` header, or the
caller's first company. A missing or invalid token answers `401`; a company the caller doesn't
belong to, or a role that doesn't allow the action, answers `403`.

| Method | Path | Description |
|---|---|---|
| `POST` | `/auth/demo` | Start a demo session (rate-limited per IP). |
| `GET` | `/me` | The signed-in user and their companies. |
| `POST` | `/organizations` | Create a company; the caller becomes its owner. Not for demo sessions. |
| `GET`, `PATCH` | `/organization` | The current company, with the caller's role and permissions; change its name, GSTIN or state (admins). |
| `GET` | `/organization/members` | Members, roles and approval limits. |
| `PATCH`, `DELETE` | `/organization/members/{id}` | Change a member's role or approval limit, or remove them (admins; only owners touch owners; the last owner stays). |
| `GET`, `POST` | `/organization/invitations` | Pending invitations; invite by email (returns the link's token once). |
| `DELETE` | `/organization/invitations/{id}` | Withdraw an invitation. |
| `GET` | `/invitations/{token}` | What an invitation offers. No sign-in needed. |
| `POST` | `/invitations/{token}/accept` | Join the company; the signed-in, verified email must match. |
| `GET` | `/organization/audit-events` | The company's audit log (admins). |

| Method | Path | Description |
|---|---|---|
| `GET` | `/dashboard` | Command-centre KPIs, decision queue and opportunities. |
| `GET` | `/nav-counts` | Badge counts for navigation. |
| `GET` | `/search?q=` | Cross-entity search. |
| `GET` | `/requisitions` | Requisition list. |
| `GET` | `/requisitions/{pr_number}` | Requisition detail. |
| `GET` | `/requisitions/{pr_number}/requirement` | Requirement validation. |
| `GET` | `/requisitions/{pr_number}/timeline` | Procurement timeline. |
| `GET` | `/requisitions/{pr_number}/communication` | Supplier response threads. |
| `GET` | `/requisitions/{pr_number}/quotes` | Quote comparison with landed cost. |
| `GET` | `/requisitions/{pr_number}/decision` | Current recommendation: the latest live AI result while it matches the engine, otherwise deterministic. |
| `GET` | `/requisitions/{pr_number}/agent-runs` | Agent-run history. |
| `GET` | `/requisitions/{pr_number}/intelligence` | Deterministic truth: scores, risk, benchmark, recommendation. |
| `GET` | `/requisitions/{pr_number}/what-if` | What-if re-scoring. |
| `GET` | `/requisitions/{pr_number}/approval` | The recorded approval (404 `approval_not_found` until approved). |
| `POST` | `/requisitions/{pr_number}/approval` | Approve a supplier, as the signed-in approver. Requires an `Idempotency-Key` header; 201 on create, 200 on replay, 409 if already approved or not approvable, 422 if the supplier has no quote, 403 if its quote needs review, the caller's role can't approve, or the total is above their approval limit. |
| `POST` | `/requisitions` | Create a requisition (buyers). |
| `PATCH` | `/requisitions/{pr_number}` | Edit it until an RFQ goes out (409 `requisition_locked` after). |
| `POST` | `/requisitions/{pr_number}/rfqs` | Send an RFQ: makes each supplier a private link and emails those with an address. Links are returned once. Optional `Idempotency-Key`: 201 on create, 200 on replay. |
| `GET` | `/requisitions/{pr_number}/comparison-sheet` | Every quote side by side, with GST split and landed cost per unit, ranked. |
| `GET` | `/requisitions/{pr_number}/comparison-sheet.xlsx` | The same as an Excel file. |
| `GET`, `POST` | `/requisitions/{pr_number}/attachments` | Files on a requisition; upload one (multipart `file`). |
| `GET` | `/rfqs`, `/rfqs/{rfq_number}` | RFQs, with each supplier's delivery, opened, quoted or declined state. |
| `POST` | `/rfqs/{rfq_number}/recipients/{supplier_id}/link` | A new link for one supplier; the old one stops working. |
| `POST` | `/rfqs/{rfq_number}/recipients/{supplier_id}/remind` | Email a reminder with a new link. |
| `GET` | `/quotes`, `/quotes/{quote_reference}` | Quotes. |
| `POST` | `/quotes/{quote_reference}/review` | Mark a quote that needs review as reviewed, so it can be approved. |
| `GET` | `/quotes/{quote_reference}/attachments` | Files the supplier sent with the quote. |
| `GET` | `/attachments/{id}/download` | A download link that works for five minutes. |
| `DELETE` | `/attachments/{id}` | Remove a buyer's file (a supplier's files are kept). |
| `GET` | `/suppliers`, `/suppliers/{code}` | Suppliers, scorecards, price history, transactions. |
| `POST`, `PATCH` | `/suppliers`, `/suppliers/{code}` | Add or edit a supplier, with GSTIN and state. |
| `POST` | `/suppliers/import?dryRun=` | Import suppliers from CSV or Excel; previews by default, creates nothing if any row has an error. |
| `POST`, `PATCH`, `DELETE` | `/suppliers/{code}/contacts[/{id}]` | Who at a supplier receives RFQs. |
| `GET` | `/purchase-orders`, `/purchase-orders/{po_number}` | Purchase orders. |
| `GET` | `/deliveries`, `/deliveries/{po_number}` | Deliveries. |
| `GET` | `/notifications` | Notification feed. |
| `POST` | `/ai/procurement/{pr_number}` | Run the agent pipeline (blocking JSON response). |
| `POST` | `/ai/procurement/{pr_number}/stream` | Run the agent pipeline with SSE progress. |
| `POST` | `/ai/procurement/{pr_number}/ask` | Grounded question answering for one requisition. |
| `POST` | `/ai/chat` | Global procurement assistant. |
| `GET` | `/ai/activity` | Agent steps from live AI runs (with run ID and model), newest first. |
| `GET` | `/negotiation-opportunities` | Quotes priced more than 3% above the supplier's average, largest gap first. |
| `GET` | `/health` | Liveness probe (unversioned). Doesn't touch the database. |
| `GET` | `/health/ready` | Readiness probe (unversioned): 503 if the database can't be reached. |

The supplier quote page uses its own routes. The token from the supplier's link, sent in the
`X-RFQ-Token` header, is the only credential, and requests are limited per IP. An unknown or
altered token answers `404 link_invalid`; a replaced or expired link, or a closed RFQ, `410`.

| Method | Path | Description |
|---|---|---|
| `GET` | `/supplier-quote` | The RFQ as the supplier sees it. The first visit marks it opened (not with `X-RFQ-Preview: true`, the buyer's preview). |
| `POST` | `/supplier-quote` | Send a quote, once, after accepting the privacy notice. |
| `POST` | `/supplier-quote/decline` | Decline, with an optional reason. |
| `POST`, `DELETE` | `/supplier-quote/attachments[/{id}]` | Attach or remove a file before sending the quote. |
| `GET` | `/supplier-quote/attachments/{id}/download` | Download the buyer's drawings or one's own files. |
| `POST` | `/internal/reminders/run` | The scheduled reminder job. Needs `X-Cron-Secret`; answers 404 when `CRON_SECRET` isn't set. |

Requests to the four endpoints that call a model return `429` with a `Retry-After` header once
a client's allowance is used up (see `AI_RATE_LIMIT_*`). Viewers can't call them. Every response carries an
`X-Request-ID` header, which also appears on the matching log lines.

---

## Frontend application

| Route | Purpose |
|---|---|
| `/login`, `/signup` | Sign in or create an account (email and password with an emailed code, or Google), or "Try the demo". |
| `/onboarding` | Create your company. |
| `/invite/[token]` | Accept an invitation. |
| `/dashboard` | Command centre: KPIs, decision queue, AI opportunities, pipeline, standing brief. |
| `/requisitions` | PR queue with status filters. |
| `/requisitions/new`, `/requisitions/[prNumber]/edit` | Create a requisition, or edit it before its RFQ goes out. |
| `/requisitions/[prNumber]` | Workspace: overview (with drawings), `requirement`, `sourcing` (send the RFQ), `communication`, `quotes`, `decision`, `approval`, `timeline`. |
| `/requisitions/[prNumber]/comparison` | The comparison sheet: print or save as PDF, or download Excel. |
| `/rfqs`, `/rfqs/[slug]` | RFQ list, supplier inbox, negotiations; per supplier: delivery, opened, quoted or declined, reminders and new links. |
| `/q#<token>` | The supplier's quote page: no account, works on a phone. The token stays in the URL fragment, which browsers never send to a server. |
| `/quotes`, `/quotes/[slug]` | Quote inbox, comparisons, extracted fields. |
| `/suppliers`, `/suppliers/[slug]` | Supplier directory, scorecard, performance and price history. |
| `/purchase-orders`, `/deliveries` | Fulfilment tracking with detail pages. |
| `/ai` | AI activity audit trail. |
| `/notifications`, `/search`, `/settings` | Platform utilities. |

**Data access.** Pages are async server components that call typed query functions in
`lib/api/queries.ts` (no caching, 10-second timeout, errors mapped to `notFound()` or the route
error boundary). AI surfaces are client components that call the backend directly through
`lib/api/ai.ts`, so the frontend origin must be listed in `CORS_ORIGINS_RAW`.

**AI experience.** The decision tab (`components/ai/AIEndToEndWorkspace.tsx`) shows the
deterministic recommendation first, then streams a live per-agent timeline through the
`useProcurementAI` hook. Side drawers provide evidence, live what-if, the negotiation draft and
grounded Q&A.

---

## Testing and quality

```bash
# Backend (needs Postgres: `docker compose up -d postgres`)
cd backend
pytest                 # ai/, api/, calculations/, core/, services/
ruff check .

# Frontend
cd frontend
npm run lint
npm run typecheck
npm run build
```

Backend tests run against PostgreSQL, the database production uses. The database comes from
`TEST_DATABASE_URL` (default: database `procurement_ai_test` on the Docker Compose Postgres) and
is created if missing; its name must end in `_test`, because the suite drops and recreates the
schema. Once per session the Alembic migrations run up, down and up again, and a test checks
that the models and migrations match. Tests that need no database (the calculations, for
example) run without one. See `backend/tests/conftest.py`.

CI (`.github/workflows/ci.yml`) runs on every pull request and push to `main`: the backend
checks and tests against a Postgres 17 service container followed by a migrate-and-seed run, the
frontend lint, typecheck and build, and a Docker image build.

Engineering conventions enforced in review:

- Every calculation ported from the frontend lives in `app/calculations/`, names the file it
  ports, and has a regression test that fails if the implementations diverge.
- Every response schema inherits from `CamelModel`; tests assert that snake_case keys never
  appear on the wire.
- Async SQLAlchemy has no implicit lazy loading — eager-load every relationship a response reads.

---

## Security considerations

| Topic | Current state | Required before production |
|---|---|---|
| Authentication / authorisation | Neon Auth issues short-lived EdDSA tokens; the API verifies them against the JWKS (`app/core/auth.py`). Roles and approval limits live in our own tables (`app/core/permissions.py`). Demo sessions are signed by the API and reach only the Demo Company. | Replace Neon's shared Google credentials with your own OAuth app; add your own email sender. |
| Company isolation | Two layers: every ORM query on a company table is filtered by the current company, and Postgres row-level security hides other companies' rows from the `procurenix_app` role each request switches to (`app/core/tenancy.py`). `tests/api/test_isolation.py` checks both. | Keep every new business table on `OrgScoped`; the migration that adds it must enable RLS with the same policy. |
| Data sent to model providers | Requisition, quote and supplier facts are sent to Google Gemini and, on fallback, Groq. | Review data-processing agreements, residency and retention with each provider; restrict fields if required. |
| Secrets | Read from environment variables, or `backend/.env` locally. `backend/.dockerignore` keeps `.env` out of the image. | Inject secrets through the host's secret store. |
| Model quota abuse | The four endpoints that call a model are rate-limited per person (per IP for demo visitors) and globally, in memory; so is starting a demo session. | Move the counters to a shared store (Redis) before running more than one instance. |
| AI write access | None. Agents use read-only, closure-bound tools and cannot address arbitrary records. | Keep AI read-only; route any future mutations through human-approved endpoints with idempotency keys. |
| Transport / CORS | CORS restricted to configured origins; credentials allowed. | Terminate TLS at the ingress; set production origins explicitly. |
| Supplier links | 256-bit random tokens; only their SHA-256 is stored. A link opens one RFQ for one supplier, expires at the deadline, is revoked when replaced, and travels in the URL fragment and a header, never a query string. The page is rate-limited per IP, never cached, and sends no referrer. | Move the per-IP counters to a shared store before running more than one instance. |
| Uploads | Extension allow-list checked against each file's first bytes; the stored type comes from that check. Keys are random and carry no file names; downloads are short-lived links, always sent as attachments. | Add malware scanning if suppliers will send executable-capable formats (none are accepted today). |
| Supplier text | Remarks and names are shown as text, never HTML; Excel exports store them as text, so `=…` can't become a formula. Supplier remarks are never sent to the AI. | Keep supplier text out of prompts, or mark it as untrusted data if it's ever added. |
| Email | Off unless `EMAIL_PROVIDER=resend`; limited per company per day; the Demo Company never emails. Reply-to is the buyer. | Verify a sending domain in Resend with SPF and DKIM. |
| Demo data reset | `seed/seed.py` empties and refills the Demo Company only. | Other companies' data is never touched. |

---

## Deployment

- **Backend image** — `backend/Dockerfile` builds a Python 3.12 slim image from `uv.lock`
  without dev tools, runs as a non-root user and listens on `$PORT` (default 8000). Disable
  response buffering on the SSE route at any proxy (the API already sends
  `X-Accel-Buffering: no`).
- **Migrations** — run `alembic upgrade head` as a release step, then
  `python -m scripts.setup_langgraph_checkpointer` once per database. Run them as the same
  database role the API connects with: the migration creates the `procurenix_app` role and
  lets the role that ran it switch to it, which every request does.
- **Docker Compose** — `backend/docker-compose.yml` is a development stack: it re-seeds the
  database on every start and must not be used as-is in production.
- **Frontend** — `npm run build && npm run start`, or any Next.js-compatible host. Set
  `NEXT_PUBLIC_API_BASE_URL` at build time.
- **Health checks** — `GET /health` for uptime pings and the host's health check (it doesn't wake
  the database); `GET /health/ready` to confirm the database is reachable.
- **Supplier links** — work with no new setting when `CORS_ORIGINS_RAW` lists the deployed
  frontend; set `FRONTEND_URL` if it doesn't.
- **Email (optional)** — verify a domain in Resend, then set `EMAIL_PROVIDER=resend`,
  `RESEND_API_KEY` and `EMAIL_FROM`. Without it, buyers copy links or share them on WhatsApp.
- **File storage (optional)** — create a Cloudflare R2 bucket and an API token limited to it,
  then set `STORAGE_BACKEND=s3` and the four `S3_*` settings. Without it, uploads are off.
- **Reminders (optional)** — set `CRON_SECRET` on the API, then in the GitHub repository add the
  same value as the `CRON_SECRET` secret and the API's base URL (with `/api/v1`) as the
  `API_BASE_URL` variable. `.github/workflows/reminders.yml` then runs at 09:00 and 15:00 IST.

---

## Observability

- Standard-library logging; level set by `LOG_LEVEL`. `LOG_FORMAT=json` writes one JSON object per
  line. Every request gets an ID (the caller's `X-Request-ID` if it is safe, otherwise a new one),
  returned in the `X-Request-ID` header and added to every log line written for that request.
- Sentry on the backend (`SENTRY_DSN`) and the frontend (`NEXT_PUBLIC_SENTRY_DSN`) when set.
- Every AI run is persisted to `ai_runs` / `agent_runs` and carries a `run_id`, a `thread_id`,
  the answering model(s), graph and prompt versions, and an ordered
  activity log; streamed events include sequence numbers for client-side ordering.
- LangGraph state is checkpointed to PostgreSQL per thread, enabling inspection and follow-up
  questions on a completed run.
- LangSmith tracing settings are reserved in configuration but not yet wired.

---

## Roadmap

| Milestone | Scope | Status |
|---|---|---|
| 0 | Route skeleton and typed domain contracts | ✅ Complete |
| 1 | Full UI on realistic fixture data | ✅ Complete |
| 2 | Agent-pipeline interaction choreography | ✅ Complete |
| 3 | FastAPI + PostgreSQL backend, migrations, seed data | ✅ Complete |
| 4 | Deterministic truth engine (scoring, risk, benchmark, what-if) | ✅ Complete |
| 5 | LangGraph multi-agent orchestration with validation | ✅ Complete |
| 6 | Real AI wired into the UI: streaming, Q&A, global assistant | ✅ Complete |
| 7 | Hardening: demo reset, demo-mode indicator, quality gates | ⏳ Planned |
| 8 | Foundations and live demo: hosting, CI, error tracking, rate limits, real data on every screen | ✅ Complete |
| 9 | Companies, sign-in and roles: Neon Auth, per-company data with row-level security, invitations, approval limits | ✅ Complete |
| 10 | Sourcing loop: requisitions and suppliers, RFQs by email or WhatsApp to a no-login quote page, GST checks, comparison sheet with PDF and Excel, reminders, file uploads | ✅ Complete |

Next: purchase orders from an approved quote, invitation emails, the WhatsApp Cloud API, a
document-extraction service for quotes, ERP integrations, and tracing.

---

## Known limitations

- Invitations are shared as links; they aren't emailed yet.
- RFQ email needs a domain verified in Resend; until then buyers copy each link or share it on
  WhatsApp (a wa.me link, not the WhatsApp Business API).
- PO creation is not implemented: approval records the award, and the PO comes later.
- A quote can't be changed once sent; the supplier contacts the buyer.
- The built-in GST table covers common engineering headings (bearings, fasteners, valves, motors,
  cables and similar). Other headings are only checked against the current rates.
- Rate-limit counters are kept in memory, so they reset on restart and aren't shared between
  instances.
- Quote fields cannot be re-extracted: there is no document-extraction service, so the quote
  screen's **Reload fields** action re-reads the stored extraction.

---

## Contributing

1. Branch from `main`; keep changes focused and reviewable.
2. Backend: `ruff check .` and `pytest` must pass. Frontend: `npm run lint`, `npm run typecheck`
   and `npm run build` must pass.
3. Schema changes require an Alembic migration (`alembic revision --autogenerate -m "..."`),
   reviewed by hand before merge.
4. New business rules belong in `app/calculations/` as pure, tested functions — never in prompts.
5. New AI outputs require a strict schema and a corresponding rule in the validation gate.

---

## Documentation

| Document | Contents |
|---|---|
| `backend/README.md` | Backend setup and layout. |
| `frontend/MILESTONE-3-SUMMARY.md` | Backend delivery report: toolchain, verification, defects found. |
| `docs/architecture/` | Design system, information architecture, state machines, AI UX, AI interaction layer, contract parity, roadmap, user journey, decision records. |
| `notes/` | Milestone 0–2 delivery summaries. |

> `docs/` and `notes/` are currently listed in `.gitignore`. Remove those entries to publish them
> with the repository.

---

## License

Proprietary. No open-source license is granted; all rights reserved by the repository owner.
