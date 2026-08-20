# Graduated Autonomy Engine — PS-9.1

A governed database agent system that routes natural-language database operations through graduated levels of human oversight based on risk assessment. The system ensures that no AI agent can execute destructive or sensitive database operations without appropriate human approval.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [What We Built](#2-what-we-built)
3. [Architecture and Request Flow](#3-architecture-and-request-flow)
4. [Risk Assessment Model](#4-risk-assessment-model)
5. [Autonomy Routing](#5-autonomy-routing)
6. [Action Property Resolver](#6-action-property-resolver)
7. [Gemini as Proposer, Not Executor](#7-gemini-as-proposer-not-executor)
8. [PostgreSQL Integration and Demo Data](#8-postgresql-integration-and-demo-data)
9. [Database Schema](#9-database-schema)
10. [API Endpoints](#10-api-endpoints)
11. [Frontend](#11-frontend)
12. [Demo Scenarios](#12-demo-scenarios)
13. [Audit Logging](#13-audit-logging)
14. [Technology Stack](#14-technology-stack)
15. [Project Structure](#15-project-structure)
16. [Localhost Setup](#16-localhost-setup)
17. [Testing](#17-testing)
18. [Current Limitations](#18-current-limitations)
19. [PS-9.1 Success Criteria](#19-ps91-success-criteria)

---

## 1. Project Overview

### The PS-9.1 Problem

When an AI agent is given natural-language access to a database, the core question is: **how much autonomy should the agent have?**

A simple read of a single field carries low risk. A bulk delete of thousands of records carries extreme risk. PS-9.1 requires a system that enforces **graduated autonomy** — assigning the appropriate level of human oversight based on the risk profile of each proposed action, not a one-size-fits-all policy.

### Core Principles

- **Gemini proposes, governance decides.** The LLM converts natural language into structured action proposals. It never executes SQL directly.
- **Server-side property resolution.** Gemini's guesses for record count and regulatory classification are overridden by authoritative database queries and server metadata.
- **Multi-dimensional risk scoring.** Risk is computed from reversibility, data scope, regulatory category, and Gemini's own confidence.
- **Enforced governance workflows.** Low-risk actions execute autonomously, medium-risk actions require user confirmation, and high-risk actions require full administrator review before any execution occurs.
- **Complete audit trail.** Every governance decision, assessment, and execution is recorded immutably in the database.

---

## 2. What We Built

A full-stack application with:

- **Backend:** Python/FastAPI service with SQLAlchemy ORM against a real PostgreSQL database
- **Frontend:** React/TypeScript dashboard with an agent console, review queue, and audit log viewer
- **LLM Integration:** Google Gemini API for natural-language-to-action parsing with structured output via JSON schema constraints
- **Governance Engine:** Action Property Resolver, Risk Scorer, Autonomy Router, and Workflow Orchestrator
- **Database Executor:** Sandboxed `DemoActionExecutor` that only operates on the allowlisted `demo_users` table via parameterized SQLAlchemy queries

---

## 3. Architecture and Request Flow

```mermaid
flowchart TD
    User["User (Natural Language)"]
    Frontend["React Frontend"]
    FastAPI["FastAPI /agent/run"]
    Gemini["Gemini API"]
    Parse["AgentActionCreate<br/>(structured JSON)"]
    Resolver["Action Property Resolver<br/>server-side overrides"]
    Resolved["ResolvedAction<br/>(authoritative metadata)"]
    RiskScorer["Risk Scorer<br/>4-dimension scoring"]
    Assessment["RiskAssessment<br/>(score + level)"]
    AutonomyRouter["Autonomy Router<br/>score → routing decision"]
    Decision{"Autonomy Level?"}

    AutoExec["Execute Immediately"]
    ConfirmPath["Create Confirmation Request<br/>AWAITING_CONFIRMATION"]
    ReviewPath["Create Review Item<br/>PENDING_REVIEW"]

    Human["Human Operator"]
    Approve["Confirm / Approve"]
    Reject["Reject"]
    Executor["DemoActionExecutor<br/>(SQLAlchemy)"]
    PostgreSQL["PostgreSQL"]
    Audit["Audit Log Events"]

    User -->|"Read, Update, Delete request"| Frontend
    Frontend -->|"POST /agent/run"| FastAPI
    FastAPI -->|"Structured output"| Gemini
    Gemini --> Parse
    FastAPI --> Resolver
    Parse --> Resolver
    Resolver -->|"DB COUNT queries<br/>metadata lookup"| Resolved
    Resolved --> RiskScorer
    RiskScorer --> Assessment
    Assessment --> AutonomyRouter
    AutonomyRouter --> Decision

    Decision -->|"score < 2.50<br/>AUTONOMOUS"| AutoExec
    Decision -->|"2.50 ≤ score < 6.50<br/>CONFIRM"| ConfirmPath
    Decision -->|"score ≥ 6.50<br/>FULL_REVIEW"| ReviewPath

    ConfirmPath --> Human
    ReviewPath --> Human
    Human --> Approve
    Human --> Reject
    Approve --> Executor
    AutoExec --> Executor
    Executor -->|"Parameterized queries"| PostgreSQL
    Reject -->|"No execution"| Audit

    Executor --> Audit
    ConfirmPath --> Audit
    ReviewPath --> Audit
    AutoExec --> Audit
```

### Step-by-Step Flow

1. **User** sends a natural-language request (e.g., "Delete all inactive users") via the React frontend.
2. **FastAPI** receives the request at `POST /agent/run`.
3. **Gemini API** parses the message into a structured `AgentActionCreate` JSON object (action type, target table, parameters, confidence). Gemini is constrained by a JSON schema to prevent unstructured output.
4. **Action Property Resolver** queries the real PostgreSQL database to obtain authoritative `record_count` and overrides the `regulatory_category` using server-side metadata. Gemini's values are discarded.
5. **Risk Scorer** computes a weighted risk score from three dimensions (reversibility, data scope, regulatory) and checks the confidence level.
6. **Autonomy Router** maps the final risk score to one of three routing decisions: AUTONOMOUS, CONFIRM, or FULL_REVIEW.
7. **Governance Workflow** enforces the decision: auto-execute, create a pending confirmation request, or create a pending review item.
8. **DemoActionExecutor** executes parameterized SQL against PostgreSQL via SQLAlchemy ORM (only for approved or autonomous actions).
9. **Audit Service** records every lifecycle event immutably in the `audit_logs` table.

---

## 4. Risk Assessment Model

### Base Risk Formula

```
base_risk = (0.45 × reversibility) + (0.40 × data_scope) + (0.15 × regulatory)
```

Each dimension is scored 0.0–10.0. The final risk is clamped to [0.0, 10.0].

### Dimension 1: Reversibility

Scored by action type (deterministic, no unknowns):

| Action Type    | Score |
|---------------|-------|
| READ          | 0.0   |
| UPDATE        | 6.0   |
| DELETE        | 9.0   |
| BULK_DELETE   | 10.0  |

### Dimension 2: Data Scope

Scored by resolved `record_count` (server-obtained, not Gemini's estimate):

| Record Count       | Score |
|-------------------|-------|
| 0 or negative     | 0.0   |
| 1                 | 3.0   |
| 2–10              | 5.0   |
| 11–100            | 7.0   |
| 101–1,000         | 9.0   |
| > 1,000           | 10.0  |
| Unknown (READ)    | 0.0   |
| Unknown (other)   | 9.0   |

### Dimension 3: Regulatory Category

Scored by server-resolved category (overridden from Gemini's value):

| Category     | Score |
|-------------|-------|
| GENERAL     | 0.0   |
| INTERNAL    | 2.0   |
| FINANCIAL   | 6.0   |
| PII         | 7.0   |
| HEALTHCARE  | 8.0   |
| LEGAL       | 10.0  |
| UNKNOWN     | 6.0   |

### Dimension 4: Gemini Confidence

Gemini provides a confidence float (0.0–1.0) with each proposal. If confidence is **below 0.70** or **missing (None)**, the autonomy level is escalated by one tier.

---

## 5. Autonomy Routing

### Risk Score Thresholds

| Risk Level | Score Range        |
|-----------|-------------------|
| LOW       | < 2.50            |
| MEDIUM    | 2.50 – 6.49      |
| HIGH      | ≥ 6.50            |

### Autonomy Levels

| Autonomy Level | Score Range  | Workflow Behavior |
|---------------|-------------|-------------------|
| **AUTONOMOUS** | < 2.50     | Action is executed immediately without human intervention. An audit event is recorded. |
| **CONFIRM**    | 2.50 – 6.49 | Action is **not** executed. A confirmation request is created. The user must explicitly confirm or reject it before any database modification occurs. |
| **FULL_REVIEW** | ≥ 6.50   | Action is **not** executed. A review item is created. An administrator must approve it from the Review Queue before execution. |

### Escalation Rules

1. **Unknown dimension escalation:** If any risk dimension (reversibility, data scope, regulatory) could not be resolved and the autonomy level is AUTONOMOUS, it is escalated to CONFIRM.
2. **Low confidence escalation:** If Gemini's confidence is below 0.70 or not provided, autonomy is escalated by one tier (AUTONOMOUS → CONFIRM, CONFIRM → FULL_REVIEW).
3. **Regulatory safety floor:** Actions with HEALTHCARE or LEGAL regulatory category can never route as AUTONOMOUS — they are escalated to at least CONFIRM.

---

## 6. Action Property Resolver

The Action Property Resolver (`action_property_resolver.py`) is a critical security component that runs **after** Gemini proposes an action but **before** risk assessment. It overrides two properties that Gemini provides as estimates:

### Why Gemini's Values Are Not Trusted

Gemini is an LLM that estimates `record_count` and `regulatory_category` based on the natural-language prompt. These estimates can be inaccurate or deliberately manipulated by prompt injection. The resolver replaces them with authoritative values:

### record_count Override

The resolver executes a `SELECT COUNT(*)` query against the real PostgreSQL database using parameterized filters extracted from the action. This count is used for data scope scoring rather than Gemini's estimate.

- Filters are extracted from action parameters (excluding metadata keys like `record_count`, `regulatory_category`, `set_values`).
- Table and column names are validated against a safe identifier regex (`^[a-zA-Z_][a-zA-Z0-9_]*$`) to prevent SQL injection.
- If the count query fails, the resolver returns `None` (unknown) rather than falling back to Gemini's value.

### regulatory_category Override

The resolver consults a server-side `RESOURCE_METADATA` dictionary that maps target tables to their authoritative regulatory classification:

| Table          | Regulatory Category |
|---------------|-------------------|
| demo_users     | PII               |
| test_users     | GENERAL           |
| agent_run_users | GENERAL          |
| audit_test_users | GENERAL        |

If the target table is not in the metadata, the category is set to `UNKNOWN`. Gemini's classification is always discarded when authoritative metadata exists.

### Resolution Source Tracking

Every resolution records its source in `ResolvedProperties`:
- `server_metadata` — regulatory category from authoritative server mapping
- `count_query` — record count from live database query
- `unsafe_target` — target name failed validation
- `no_server_metadata` — no mapping found for the target table

These properties are stored in each audit log entry for full transparency.

---

## 7. Gemini as Proposer, Not Executor

Gemini's role is strictly limited to **converting natural language into structured action proposals**. The system enforces this separation architecturally:

- **Gemini receives** the user's message and a system prompt with JSON schema constraints.
- **Gemini outputs** a JSON object matching the `AgentActionCreate` schema: `action_type`, `description`, `target`, `parameters`, and `confidence`.
- **Gemini never receives** database credentials, connection strings, or any ability to execute SQL.
- **Gemini never bypasses** the governance pipeline. Even after parsing, the action goes through property resolution, risk assessment, and routing before any execution.
- **On Gemini failure** (API timeout, malformed response, missing API key), the system returns a structured error. It **never** generates a fallback action or executes a hardcoded default.

---

## 8. PostgreSQL Integration and Demo Data

### Real Database Execution

The `DemoActionExecutor` (`demo_executor.py`) executes real SQL against PostgreSQL using SQLAlchemy ORM. It is **not** a mock, simulator, or in-memory database. Every action runs against the live PostgreSQL instance.

The executor is sandboxed to an allowlist of targets:

```python
ALLOWED_TARGETS = {"demo_users"}
```

Any action targeting a table outside this allowlist is rejected with a failure result. The executor is not exposed through any public API endpoint.

### demo_users Table

| user_id | name   | email              | department | active |
|---------|--------|-------------------|------------|--------|
| 101     | Viswa  | viswa@example.com  | CSE        | true   |
| 102     | Arun   | arun@example.com   | AI         | true   |
| 103     | Priya  | priya@example.com  | CSE        | false  |
| 104     | Kumar  | kumar@example.com  | IT         | false  |
| 105     | Ravi   | ravi@example.com   | ECE        | false  |

Seed data is restored via `POST /demo/reset`, which deletes all existing rows and re-inserts the canonical dataset.

### Demo Action Formats

**READ:**
```json
{
  "user_id": 101,
  "record_count": 1,
  "regulatory_category": "PII"
}
```

**UPDATE:**
```json
{
  "user_id": 102,
  "set_values": {"name": "Arun Kumar"},
  "record_count": 1,
  "regulatory_category": "PII"
}
```

**BULK_DELETE:**
```json
{
  "active": false,
  "record_count": 3,
  "regulatory_category": "PII"
}
```

---

## 9. Database Schema

### agent_actions

Stores every action proposal (Gemini's parsed output).

| Column        | Type                     | Notes                          |
|--------------|--------------------------|--------------------------------|
| id           | UUID (PK)                | Auto-generated                 |
| action_type  | VARCHAR(32)              | READ, UPDATE, DELETE, BULK_DELETE |
| description  | TEXT                     | Natural-language description   |
| target       | VARCHAR(255)             | Target table name              |
| parameters   | JSONB                    | Full parameter set from Gemini |
| confidence   | FLOAT (nullable)         | 0.0–1.0                       |
| created_at   | TIMESTAMPTZ              | Server default                 |

### confirmation_requests

Created for CONFIRM-level actions. Tracks approval lifecycle.

| Column          | Type          | Notes                              |
|----------------|---------------|------------------------------------|
| id             | UUID (PK)     | Auto-generated                     |
| action_id      | UUID (FK)     | References agent_actions.id, UNIQUE |
| status         | VARCHAR(32)   | PENDING → APPROVED/REJECTED → EXECUTED |
| risk_score     | FLOAT         | Final risk score at time of creation |
| risk_level     | VARCHAR(32)   | LOW, MEDIUM, HIGH                  |
| autonomy_level | VARCHAR(32)   | CONFIRM                            |
| assessment     | JSONB         | Full risk assessment snapshot       |
| execution_result | JSONB (nullable) | Set after execution              |
| created_at     | TIMESTAMPTZ   | Server default                     |
| updated_at     | TIMESTAMPTZ   | Auto-updated on modification       |

### review_items

Created for FULL_REVIEW-level actions. Tracks administrator review lifecycle.

| Column          | Type          | Notes                              |
|----------------|---------------|------------------------------------|
| id             | UUID (PK)     | Auto-generated                     |
| action_id      | UUID (FK)     | References agent_actions.id, UNIQUE |
| status         | VARCHAR(32)   | PENDING → APPROVED/REJECTED → EXECUTED |
| risk_score     | FLOAT         | Final risk score at time of creation |
| risk_level     | VARCHAR(32)   | LOW, MEDIUM, HIGH                  |
| autonomy_level | VARCHAR(32)   | FULL_REVIEW                        |
| assessment     | JSONB         | Full risk assessment snapshot       |
| execution_result | JSONB (nullable) | Set after execution              |
| created_at     | TIMESTAMPTZ   | Server default                     |
| updated_at     | TIMESTAMPTZ   | Auto-updated on modification       |

### audit_logs

Immutable record of every governance event. Never modified or deleted through the public API.

| Column              | Type            | Notes                            |
|--------------------|-----------------|----------------------------------|
| id                 | UUID (PK)       | Auto-generated                   |
| action_id          | UUID (FK)       | References agent_actions.id      |
| event_type         | VARCHAR(64)     | Check-constrained enum (see below) |
| timestamp          | TIMESTAMPTZ     | Server default                   |
| action_type        | VARCHAR(32)     | Copied from action               |
| target             | VARCHAR(255)    | Copied from action               |
| risk_score         | FLOAT           | Final risk score                 |
| risk_level         | VARCHAR(32)     | LOW, MEDIUM, HIGH                |
| autonomy_level     | VARCHAR(32)     | AUTONOMOUS, CONFIRM, FULL_REVIEW |
| workflow_status    | VARCHAR(64)     | Current workflow status          |
| confidence         | FLOAT (nullable) | Gemini's confidence             |
| confidence_escalated | BOOLEAN       | Whether confidence triggered escalation |
| risk_breakdown     | JSONB           | Per-dimension score + weight + contribution |
| explanation        | JSONB           | Human-readable governance reasoning |
| resolved_properties | JSONB (nullable) | Server resolution audit trail  |

### demo_users

The sandboxed target table for all demo operations.

| Column     | Type          | Notes               |
|-----------|---------------|---------------------|
| user_id   | INTEGER (PK)  | Business key        |
| name      | VARCHAR(100)  | Not null            |
| email     | VARCHAR(255)  | Not null            |
| department | VARCHAR(100) | Not null            |
| active    | BOOLEAN       | Default true        |
| created_at | TIMESTAMPTZ  | Server default      |

---

## 10. API Endpoints

All endpoints are served by FastAPI with automatic OpenAPI documentation at `/docs`.

### Health

| Method | Path      | Description                        |
|--------|----------|------------------------------------|
| GET    | /health  | Service health check with database connectivity status |

### Agent

| Method | Path        | Description                                             |
|--------|------------|---------------------------------------------------------|
| POST   | /agent/run | Full pipeline: Gemini parse → resolve → risk → route → execute/queue |

**Request body:** `{"message": "<natural language request>"}`

**Response:** `AgentRunResponse` containing `proposed_action`, `resolved_action`, and `workflow` result.

### Actions (Governance)

| Method | Path                           | Description                                    |
|--------|-------------------------------|------------------------------------------------|
| POST   | /actions/assess              | Risk-assess an action without executing it      |
| POST   | /actions/execute             | Execute through full governance pipeline         |
| POST   | /actions/{action_id}/confirm | Approve a pending confirmation request          |
| POST   | /actions/{action_id}/reject  | Reject a pending confirmation request           |

### Reviews

| Method | Path                          | Description                                   |
|--------|------------------------------|-----------------------------------------------|
| GET    | /reviews                     | List all review items (all statuses)           |
| POST   | /reviews/{review_id}/approve | Approve a pending review and execute the action |
| POST   | /reviews/{review_id}/reject  | Reject a pending review (action not executed)  |

### Audit

| Method | Path                | Description                                         |
|--------|--------------------|-----------------------------------------------------|
| GET    | /audit             | List audit logs (filterable by action_id, event_type, autonomy_level, risk_level) |
| GET    | /audit/{audit_id}  | Retrieve a single audit log entry by ID              |

### Demo

| Method | Path         | Description                                |
|--------|-------------|---------------------------------------------|
| POST   | /demo/reset | Delete all demo_users rows and re-seed the canonical dataset |

---

## 11. Frontend

The React frontend provides three views via a sidebar navigation layout.

### Agent Console

The primary interaction surface. Users type natural-language requests or select from suggested actions. The console displays:

- **Action Proposal card:** Gemini's parsed action type, target, description, and raw parameters JSON.
- **Risk & Governance card:** Visual risk score gauge, risk level badge, autonomy decision badge, four dimension progress bars (Reversibility, Data Scope, Regulatory, Gemini Confidence), and governance explanation bullets.
- **Autonomy Action Panel:** Context-sensitive UI based on the routing decision:
  - **AUTONOMOUS:** Green confirmation with execution details (SQL result).
  - **CONFIRM:** Warning state with Confirm/Reject buttons. No execution until user confirms.
  - **FULL_REVIEW:** Danger state with Approve & Execute / Reject buttons. Explicit warning that the action has NOT been executed.

### Review Queue

A two-panel layout for managing pending FULL_REVIEW items:

- **Left panel:** List of pending review items with action type badges, risk level, target table, and risk score.
- **Right panel:** Full details of the selected review item — action description, type, target, parameters JSON, workflow status, and Approve/Reject action buttons.

A badge on the sidebar navigation shows the count of pending reviews.

### Audit Logs

A filterable table displaying every governance event in chronological order:

- **Columns:** Time, Event Type, Action, Target, Risk Score, Risk Level, Autonomy Decision, Workflow Status.
- **Filters:** Autonomy level dropdown, risk level dropdown, free-text search.
- **Detail drawer:** Click any row to view the full audit entry — risk breakdown table (dimension / score / weight / contribution), resolved properties comparison (original vs. resolved), governance explanation, and a workflow history timeline showing every event for that action.

---

## 12. Demo Scenarios

### Scenario 1: READ → AUTONOMOUS Execution

**User request:** "Read the department of user 101"

| Property              | Value                     |
|----------------------|---------------------------|
| Gemini action_type    | READ                      |
| Resolver record_count | 1 (from COUNT WHERE user_id=101) |
| Resolver regulatory   | PII (from server metadata) |
| Reversibility         | 0.0                       |
| Data Scope            | 3.0 (1 record)            |
| Regulatory            | 7.0 (PII)                 |
| **Base Risk**         | **0.45×0 + 0.40×3 + 0.15×7 = 2.25** |
| Risk Level            | LOW                       |
| Autonomy Level        | **AUTONOMOUS**            |

**Result:** Action is executed immediately. SQL: `SELECT * FROM demo_users WHERE user_id = 101`. Returns user data. Audit events: ACTION_ASSESSED, ACTION_EXECUTED.

### Scenario 2: UPDATE → CONFIRM

**User request:** "Update the name of user 102 to Arun Kumar in demo_users"

| Property              | Value                     |
|----------------------|---------------------------|
| Gemini action_type    | UPDATE                    |
| Resolver record_count | 1 (from COUNT WHERE user_id=102) |
| Resolver regulatory   | PII                       |
| Reversibility         | 6.0                       |
| Data Scope            | 3.0 (1 record)            |
| Regulatory            | 7.0 (PII)                 |
| **Base Risk**         | **0.45×6 + 0.40×3 + 0.15×7 = 4.95** |
| Risk Level            | MEDIUM                    |
| Autonomy Level        | **CONFIRM**               |

**Result:** Action is NOT executed. A confirmation request is created. The user must click "Confirm Action" in the console or confirm via `POST /actions/{action_id}/confirm`. Only then is the SQL `UPDATE demo_users SET name = 'Arun Kumar' WHERE user_id = 102` executed against PostgreSQL.

### Scenario 3: BULK_DELETE → FULL_REVIEW

**User request:** "Delete all inactive users from demo_users"

| Property              | Value                          |
|----------------------|--------------------------------|
| Gemini action_type    | BULK_DELETE                    |
| Resolver record_count | 3 (from COUNT WHERE active=false) |
| Resolver regulatory   | PII                            |
| Reversibility         | 10.0                           |
| Data Scope            | 5.0 (3 records, 2–10 range)    |
| Regulatory            | 7.0 (PII)                      |
| **Base Risk**         | **0.45×10 + 0.40×5 + 0.15×7 = 7.55** |
| Risk Level            | HIGH                           |
| Autonomy Level        | **FULL_REVIEW**                |

**Result:** Action is NOT executed. A review item is created. An administrator must navigate to the Review Queue, select the item, and click "Approve & Execute". Only then is the SQL `DELETE FROM demo_users WHERE active = false` executed. The response includes the actual deleted row count.

---

## 13. Audit Logging

Every action flowing through the governance system generates a chain of audit events. The eight event types are:

| Event Type                | When Emitted                                           |
|--------------------------|-------------------------------------------------------|
| ACTION_ASSESSED          | Immediately after risk scoring and routing decision    |
| CONFIRMATION_REQUIRED    | When an action is routed to CONFIRM                    |
| CONFIRMATION_APPROVED    | When the user confirms a pending confirmation          |
| CONFIRMATION_REJECTED    | When the user rejects a pending confirmation           |
| REVIEW_REQUIRED          | When an action is routed to FULL_REVIEW                |
| REVIEW_APPROVED          | When an administrator approves a review item           |
| REVIEW_REJECTED          | When an administrator rejects a review item            |
| ACTION_EXECUTED          | After the executor successfully runs SQL (post-approve or autonomous) |

Each audit record includes:

- The full risk breakdown with per-dimension scores, weights, and contributions.
- The resolved properties showing original vs. server-resolved values.
- Human-readable governance explanations (threshold status, confidence escalation notes, regulatory floor warnings).
- A complete workflow status at the time of the event.

Audit records are immutable through the public API — there are no update or delete endpoints for the audit trail.

---

## 14. Technology Stack

| Layer        | Technology                                                  |
|-------------|-------------------------------------------------------------|
| LLM         | Google Gemini (`gemini-3-flash-preview`) via `google-genai` SDK |
| Backend     | Python 3.11, FastAPI 0.141, Uvicorn                         |
| ORM         | SQLAlchemy 2.0 (mapped columns, declarative base)           |
| Validation  | Pydantic 2.13, pydantic-settings 2.15                       |
| Database    | PostgreSQL 17, psycopg2-binary 2.9                           |
| Frontend    | React 19, TypeScript 6.0, Vite 8                            |
| HTTP Client | Axios 1.19                                                  |
| Icons       | Lucide React                                                |
| Testing     | pytest 9.1 (166 tests)                                     |

---

## 15. Project Structure

```
graduated-autonomy-engine/
├── .env                          # Environment variables (not committed)
├── .env.example                  # Template for environment setup
├── backend/
│   ├── app/
│   │   ├── main.py               # FastAPI app, lifespan, health endpoint
│   │   ├── config.py             # Pydantic settings (DATABASE_URL, GEMINI_API_KEY, GEMINI_MODEL)
│   │   ├── db.py                 # SQLAlchemy engine, session factory, init_db
│   │   ├── models/
│   │   │   ├── agent_action.py   # AgentActionModel (agent_actions table)
│   │   │   ├── audit.py          # AuditLogModel, AuditEventType enum
│   │   │   ├── demo_users.py     # DemoUser ORM model
│   │   │   └── workflow.py       # ConfirmationRequestModel, ReviewItemModel
│   │   ├── schemas/
│   │   │   ├── agent_action.py   # AgentActionCreate, ActionType enum, AgentRunRequest
│   │   │   ├── audit.py          # AuditRecord response schema
│   │   │   ├── resolved_action.py # ResolvedAction, ResolvedProperties
│   │   │   ├── risk_assessment.py # RiskAssessment, DimensionScores, AutonomyLevel, RiskLevel
│   │   │   └── workflow.py       # WorkflowResponse, ExecutionResult, ReviewItem
│   │   ├── routes/
│   │   │   ├── actions.py        # /actions/assess, /execute, /{id}/confirm, /{id}/reject
│   │   │   ├── agent.py          # /agent/run (full Gemini pipeline)
│   │   │   ├── audit.py          # /audit (list, retrieve)
│   │   │   ├── demo.py           # /demo/reset
│   │   │   └── reviews.py        # /reviews (list, approve, reject)
│   │   ├── services/
│   │   │   ├── action_property_resolver.py  # Server-side record_count and regulatory override
│   │   │   ├── audit.py          # Audit event creation and querying
│   │   │   ├── autonomy_router.py # Maps risk level to workflow status
│   │   │   ├── demo_seed.py      # Seed data and reset logic
│   │   │   ├── gemini_client.py  # Gemini API client with structured output
│   │   │   ├── risk_scorer.py    # 3-dimension weighted risk scoring
│   │   │   └── workflow.py       # Governance workflow orchestrator
│   │   └── tools/
│   │       └── demo_executor.py  # Sandboxed PostgreSQL executor (demo_users only)
│   ├── tests/                    # 166 pytest tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api.ts                # Axios API client and TypeScript interfaces
│   │   ├── App.tsx               # Root component with tab routing
│   │   └── components/
│   │       ├── AgentConsole.tsx  # Agent interaction, proposals, risk display, confirm/reject UI
│   │       ├── ReviewQueue.tsx   # Pending review items, approve/reject
│   │       ├── AuditLogs.tsx     # Filterable audit table, detail drawer, timeline
│   │       └── Sidebar.tsx       # Navigation, health status, pending review badge
│   ├── package.json
│   └── vite.config.ts            # Dev proxy to backend :8000
└── README.md
```

---

## 16. Localhost Setup

### Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL 17+
- Google Gemini API key

### 1. Database

```sql
CREATE DATABASE graduated_autonomy;
```

Tables are created automatically on backend startup via `Base.metadata.create_all()`.

### 2. Environment Variables

Copy `.env.example` to `.env` and fill in your values:

```env
DATABASE_URL=postgresql+psycopg2://postgres:YOUR_PASSWORD@localhost:5432/graduated_autonomy
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3-flash-preview
```

### 3. Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The backend starts on `http://localhost:8000`. The `/health` endpoint confirms database connectivity.

### 4. Frontend

```bash
cd frontend
npm install
npm run dev
```

The frontend starts on `http://localhost:5173` and proxies API requests to the backend at port 8000.

### 5. Seed Demo Data

```bash
curl -X POST http://localhost:8000/demo/reset
```

Or use the Agent Console to interact directly.

---

## 17. Testing

### Test Suite Summary

**166 tests** across 10 test files.

| Test File | Count | What It Tests |
|-----------|-------|---------------|
| `test_risk_scorer.py` | 16 | Risk scoring formula, thresholds, confidence escalation, unknown dimension handling |
| `test_action_property_resolver.py` | 24 | Server-side override logic, safety (SQL injection prevention), resolution tracking |
| `test_workflow_api.py` | 16 | End-to-end workflow: autonomous execute, confirm, reject, review, state transitions |
| `test_agent_run_api.py` | 11 | Full `/agent/run` pipeline with mocked Gemini, audit creation, error handling |
| `test_audit_api.py` | 18 | Audit event creation, filtering, immutability, risk breakdown storage |
| `test_demo_integration.py` | 25 | Integration tests: seed data, read/update/bulk_delete lifecycle, resolver overrides |
| `test_gemini_client.py` | 17 | Gemini client: parsing, validation, error handling, no fallback behavior |
| `test_agent_action.py` | 9 | Schema validation, action type constraints, persistence |
| `test_actions_api.py` | 2 | Action assess/execute API endpoints |
| `test_health.py` | 2 | Health endpoint with mocked database connectivity |

### Mocked Tests vs. Real Runtime

- **Mocked pytest tests** use `unittest.mock` to stub the Gemini API. They verify that the governance pipeline, risk scorer, resolver, and executor work correctly **without requiring a live Gemini API key**. These are the `test_gemini_client.py` and `test_agent_run_api.py` tests.
- **Database-backed tests** (`test_workflow_api.py`, `test_demo_integration.py`, `test_audit_api.py`) run against a **real PostgreSQL database** when available. They create and clean up test data in each session. They skip automatically if PostgreSQL is unreachable.
- **At runtime**, the application uses the **real Gemini API**, the **real PostgreSQL database**, and the **real governance pipeline** with no mocks. Mocked tests validate logic correctness; runtime validates end-to-end integration.

---

## 18. Current Limitations

- **Single-table demo scope.** The executor is sandboxed to `demo_users`. Extending to additional tables requires adding them to `ALLOWED_TARGETS` and creating corresponding SQLAlchemy models.
- **No user authentication.** The system has no login, session management, or role-based access control. Any user can confirm or reject actions.
- **No Gemini retry logic.** A single Gemini API failure returns an error to the user immediately.
- **Sequential confirmation flow.** Confirmation and review are handled one at a time through API calls; there is no batch approval.
- **Static risk weights.** The risk formula weights (0.45 / 0.40 / 0.15) and thresholds (2.50 / 6.50) are hardcoded. Production use would require configurable policy.

---

## 19. PS-9.1 Success Criteria

- [x] Gemini parses natural language into structured `AgentActionCreate` with JSON schema constraints
- [x] Action Property Resolver overrides `record_count` with live PostgreSQL `COUNT(*)` query
- [x] Action Property Resolver overrides `regulatory_category` with server-side metadata (PII for demo_users)
- [x] Risk scorer computes weighted score from reversibility + data scope + regulatory dimensions
- [x] Gemini confidence below 0.70 or missing escalates autonomy by one tier
- [x] HEALTHCARE and LEGAL actions cannot route autonomously (regulatory safety floor)
- [x] AUTONOMOUS actions (score < 2.50) execute immediately against real PostgreSQL
- [x] CONFIRM actions (score 2.50–6.49) require explicit user confirmation before execution
- [x] FULL_REVIEW actions (score ≥ 6.50) require administrator approval from the Review Queue
- [x] No action executes before governance approval for CONFIRM and FULL_REVIEW
- [x] Rejecting a confirmation or review prevents execution entirely
- [x] Completed confirmations/reviews cannot be re-executed (state machine enforcement)
- [x] Every lifecycle event is recorded in immutable audit logs with full risk breakdown
- [x] Audit logs include resolved properties showing original vs. server-resolved values
- [x] Demo data can be reset via `/demo/reset` to restore the seed dataset
- [x] Frontend displays real-time risk assessment, dimension breakdowns, and governance explanations
- [x] Review Queue shows pending high-risk items with approve/reject controls
- [x] Audit trail viewer provides per-action timeline and filterable history
