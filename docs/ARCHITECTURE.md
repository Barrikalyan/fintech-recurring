# Smart Fintech Agent — System Architecture & Flows

This document captures the end-to-end architecture and key runtime flows of the Smart Fintech Agent using Mermaid diagrams (renders natively on GitHub and in VS Code Markdown previews).

---

## 1. High-Level System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend (React + Vite)"]
        UI["Dashboard UI Pages"]
        AX["Axios Client (withCredentials, in-memory JWT)"]
        UI --> AX
    end

    subgraph API["FastAPI Backend (backend/app/api/routes)"]
        AUTH["/auth (Auth + Cookies + Rate Limit)"]
        TXN["/transactions (Upload, List, Summary)"]
        SUB["/subscriptions (Recurring Detection)"]
        PRED["/predictions (Forecasts + AI)"]
        NOTIF["/notifications (In-App + SMTP Email)"]
        ANOM["/anomalies (ML + Reports + AI)"]
        OPT["/optimization (Budget + AI)"]
    end

    subgraph Core["Services & ML Layer"]
        SEC["auth_service + audit_service"]
        PARSE["statement_parser + normalize_merchant"]
        M3SUB["subscription_service"]
        M3ANOM["anomaly_service (IsolationForest)"]
        PRED_SVC["prediction_service"]
        OPT_ENG["optimization_engine"]
        NOTIF_SVC["notification_service"]
    end

    subgraph Agents["LangGraph AI Agents (On-Demand)"]
        A_OPT["optimization_agent.py"]
        A_PRED["prediction_agent.py"]
        A_ANOM["anomaly_agent.py"]
    end

    subgraph Data["Storage & External APIs"]
        DB[("Neon PostgreSQL")]
        FILES["Private Upload Storage (UUID paths)"]
        GEMINI["Google Gemini (gemini-3.5-flash-lite)"]
        TAVILY["Tavily Web Search (Allowlisted Providers)"]
        SMTP["SMTP Server (Email Reminders)"]
    end

    AX --> AUTH & TXN & SUB & PRED & NOTIF & ANOM & OPT
    AUTH --> SEC --> DB
    TXN --> PARSE --> DB
    TXN --> FILES
    SUB --> M3SUB --> DB
    PRED --> PRED_SVC --> DB
    PRED --> A_PRED
    NOTIF --> NOTIF_SVC --> DB
    NOTIF_SVC --> SMTP
    ANOM --> M3ANOM --> DB
    ANOM --> A_ANOM
    OPT --> OPT_ENG --> DB
    OPT --> A_OPT

    A_OPT & A_PRED & A_ANOM --> GEMINI
    A_ANOM --> TAVILY
```

---

## 2. Authentication, Refresh Rotation & Audit Logging Flow

```mermaid
sequenceDiagram
    actor User
    participant FE as React Frontend
    participant API as FastAPI /auth
    participant DB as Neon PostgreSQL

    User->>FE: Submit email + password
    FE->>API: POST /auth/login
    API->>DB: Lookup user (dummy Argon2 verify if missing)
    API->>DB: Store SHA-256 hash in refresh_tokens
    API->>DB: Insert LOGIN_SUCCESS into audit_logs
    API-->>FE: 200 JSON (access_token) + Set-Cookie (httpOnly refresh_token)
    Note over FE: Access token kept in memory only (never localStorage)

    FE->>API: GET /transactions (Authorization: Bearer JWT)
    API-->>FE: 401 (when 15m access token expires)

    FE->>API: POST /auth/refresh (sends httpOnly cookie)
    API->>DB: SELECT ... FOR UPDATE on refresh_tokens
    alt Token already revoked (reuse detected)
        API->>DB: Revoke ALL active tokens for user
        API->>DB: Insert TOKEN_REUSE_DETECTED in audit_logs
        API-->>FE: 401 Unauthorized
    else Token valid
        API->>DB: Mark old revoked, insert new token (replaced_by)
        API->>DB: Insert TOKEN_REFRESH in audit_logs
        API-->>FE: 200 new access_token + rotated cookie
        FE->>API: Retry original request once
    end
```

---

## 3. Statement Upload, Parsing & Multi-Slip Deduplication Flow

```mermaid
flowchart LR
    U["User uploads CSV/XLSX + consent=true"] --> C{"Valid consent, ext, size & content?"}
    C -- No --> ERR["400 / 413 / 422 (No PII echoed)"]
    C -- Yes --> LOGC["audit_logs: STATEMENT_CONSENT"]
    LOGC --> SHA["Compute file SHA-256 & store as UUID file"]
    SHA --> DUPF{"Duplicate file SHA-256 for user?"}
    DUPF -- Yes --> RET["200 duplicate_file: true (skip import)"]
    DUPF -- No --> PARSE["statement_parser.py (header scan, Decimal, day-first dates)"]
    PARSE --> NORM["normalize_merchant() + alias & fuzzy match"]
    NORM --> FP["Fingerprint (reference_id + date or occurrence idx)"]
    FP --> INS["INSERT ... ON CONFLICT (user_id, fingerprint) DO NOTHING"]
    INS --> DONE["Update upload counts + audit_logs: STATEMENT_UPLOAD"]
    DONE --> SCOPE["Available in Single-Slip or Combined Chronological Scope"]
```

---

## 4. LangGraph AI Agents Pattern (All 3 Active Agents)

All three AI agents are **on-demand** (no cron scheduler) and use the same single-round `ToolNode` pattern to stay compatible with Gemini 3.x structured outputs:

```mermaid
flowchart LR
    REQ["User clicks AI button (POST endpoint)"] --> INIT["Build user-scoped @tool functions"]
    INIT --> START["LangGraph START"]
    START --> AGENT["agent node (llm.bind_tools)"]
    AGENT -- "rounds < 1 & tool_calls" --> TOOLS["ToolNode (executes DB / Tavily tools)"]
    TOOLS --> END1["LangGraph END (collect ToolMessage JSON)"]
    AGENT -- "no tool_calls" --> END1
    END1 --> SYNTH["llm.with_structured_output() (20s timeout, 1 retry)"]
    SYNTH -- Success --> OK["Structured JSON + tools_used + source badge"]
    SYNTH -- "Error / No API key" --> FB["Deterministic Fallback (never breaks UI)"]
```

| Agent | Trigger Endpoint | Tools Executed | External APIs |
| :--- | :--- | :--- | :--- |
| **Cost Optimization Agent** | `POST /optimization/analyze` | `get_budget_and_savings_summary`, `get_subscription_overlaps`, `get_unused_candidates` | Gemini (`20s`) |
| **Upcoming Predictions Agent** | `POST /predictions/generate` | `get_forecast_summary`, `get_upcoming_renewals`, `check_delayed_payments` | Gemini (`20s`) |
| **Anomaly Investigation Agent** | `POST /anomalies/investigate` | `check_historical_merchant_charges`, `search_official_pricing` | Gemini (`20s`) + Tavily (`12s`) |

---

## 5. Anomaly Detection, Report Exports & Notifications Flow

```mermaid
flowchart TB
    TXNS[("User Debits (Single Slip or Combined)")] --> ANOM_SVC["anomaly_service.py"]
    ANOM_SVC --> PI["Price Increase Detector"]
    ANOM_SVC --> IF["Isolation Forest Outlier Detector"]
    ANOM_SVC --> DP["Duplicate Payment Detector"]

    PI & IF & DP --> UI["Anomaly Detection Page (/anomalies)"]
    UI --> CSV["GET /anomalies/reports/export?format=csv (formula-safe)"]
    UI --> PDF["GET /anomalies/reports/export?format=pdf (fpdf2)"]
    UI --> INV["POST /anomalies/investigate (Investigation Drawer)"]

    INV --> HIST["Neon Historical Min/Median/Max"]
    INV --> TAV["Tavily Public Pricing Search (Allowlisted)"]
    INV --> GEM["Gemini Evidence Synthesis"]
```

---

## 6. Planned Module 9: Multi-Agent Investigation & Orchestration

```mermaid
flowchart TB
    Q["User Query: Why was INR 999 deducted?"] --> ORCH["Orchestrator (LangGraph StateGraph)"]
    ORCH --> A1["1. Transaction Analysis Agent (transaction_service)"]
    ORCH --> A2["2. Subscription Detection Agent (subscription_service)"]
    ORCH --> A3["3. Anomaly Investigation Agent (anomaly_service + Tavily)"]
    ORCH --> A4["4. Mandate Monitoring Agent (rail signals / future mandates table)"]
    ORCH --> A5["5. Financial Reporting Agent (forecast + final Gemini synthesis)"]
    A1 & A2 & A3 & A4 & A5 --> OUT["Single Grounded Response + Agent Trace + Evidence"]
```

---

## 7. UML Entity-Relationship Diagram (Database Schema)

```mermaid
erDiagram
    USERS ||--o{ TRANSACTION_UPLOADS : uploads
    USERS ||--o{ TRANSACTIONS : owns
    USERS ||--o{ REFRESH_TOKENS : holds
    USERS ||--o{ AUDIT_LOGS : triggers
    USERS ||--o| OPTIMIZATION_SETTINGS : configures
    USERS ||--o{ SUBSCRIPTION_PREFERENCES : customizes
    USERS ||--o| NOTIFICATION_PREFERENCES : configures
    USERS ||--o{ NOTIFICATION_LOGS : receives
    TRANSACTION_UPLOADS ||--o{ TRANSACTIONS : contains
    REFRESH_TOKENS ||--o| REFRESH_TOKENS : replaced_by

    USERS {
        uuid id PK
        varchar name
        varchar email UK
        text password_hash
        boolean is_active
        timestamptz created_at
    }

    TRANSACTION_UPLOADS {
        uuid id PK
        uuid user_id FK
        varchar original_filename
        varchar storage_key
        varchar file_type
        varchar file_sha256 UK
        varchar status
        int total_rows
        int imported_rows
        int duplicate_rows
        int rejected_rows
        text error_message
        timestamptz uploaded_at
    }

    TRANSACTIONS {
        uuid id PK
        uuid user_id FK
        uuid upload_id FK
        date transaction_date
        text description
        varchar merchant_name
        numeric amount
        varchar transaction_type
        varchar reference_id
        varchar fingerprint UK
        timestamptz created_at
    }

    REFRESH_TOKENS {
        uuid id PK
        uuid user_id FK
        varchar token_hash UK
        timestamptz created_at
        timestamptz expires_at
        timestamptz revoked_at
        uuid replaced_by FK
    }

    AUDIT_LOGS {
        uuid id PK
        uuid user_id FK
        varchar action
        varchar entity_type
        varchar entity_id
        varchar ip_address
        jsonb details
        timestamptz created_at
    }

    OPTIMIZATION_SETTINGS {
        uuid id PK
        uuid user_id FK
        numeric target_monthly_budget
        varchar goal
        timestamptz updated_at
    }

    SUBSCRIPTION_PREFERENCES {
        uuid id PK
        uuid user_id FK
        varchar merchant
        varchar usage_level
        varchar priority
        boolean keep
        timestamptz updated_at
    }

    NOTIFICATION_PREFERENCES {
        uuid id PK
        uuid user_id FK
        boolean enabled
        varchar email
        boolean in_app_enabled
        boolean email_enabled
        boolean remind_3_days_before
        boolean remind_1_day_before
        boolean remind_on_due_date
        varchar timezone
        timestamptz updated_at
    }

    NOTIFICATION_LOGS {
        uuid id PK
        uuid user_id FK
        varchar merchant
        varchar channel
        varchar recipient
        date expected_due_date
        date reminder_date
        numeric expected_amount
        varchar frequency
        text message_body
        varchar status
        boolean is_read
        text error_message
        timestamptz created_at
    }
```

---

## 8. UML Class Diagram (Core Models & AI Agent Services)

```mermaid
classDiagram
    class User {
        +UUID id
        +str name
        +str email
        +str password_hash
        +bool is_active
        +datetime created_at
        +_normalize_email(value) str
    }

    class TransactionUpload {
        +UUID id
        +UUID user_id
        +str original_filename
        +str storage_key
        +str file_sha256
        +str status
        +int total_rows
        +int imported_rows
        +int duplicate_rows
        +int rejected_rows
    }

    class Transaction {
        +UUID id
        +UUID user_id
        +UUID upload_id
        +date transaction_date
        +str description
        +str merchant_name
        +Decimal amount
        +str transaction_type
        +str reference_id
        +str fingerprint
    }

    class RefreshToken {
        +UUID id
        +UUID user_id
        +str token_hash
        +datetime expires_at
        +datetime revoked_at
        +UUID replaced_by
    }

    class AuditLog {
        +UUID id
        +UUID user_id
        +str action
        +str entity_type
        +str entity_id
        +str ip_address
        +dict details
        +datetime created_at
    }

    class OptimizationSettings {
        +UUID id
        +UUID user_id
        +Decimal target_monthly_budget
        +str goal
    }

    class SubscriptionPreference {
        +UUID id
        +UUID user_id
        +str merchant
        +str usage_level
        +str priority
        +bool keep
    }

    class OptimizationAgent {
        +run_optimization_agent(db, user_id, upload_id) dict
        -_build_deterministic_recommendations(metrics) tuple
    }

    class PredictionAgent {
        +run_prediction_agent(db, user_id, upload_id) dict
    }

    class AnomalyAgent {
        +generate_anomalies_csv(data) bytes
        +generate_anomalies_pdf(data) bytes
        +run_anomaly_investigation(db, user_id, alert) dict
        -_tavily_search_public_pricing(merchant) dict
    }

    User "1" --> "*" TransactionUpload : uploads
    User "1" --> "*" Transaction : owns
    User "1" --> "*" RefreshToken : holds
    User "1" --> "*" AuditLog : triggers
    User "1" --> "0..1" OptimizationSettings : configures
    User "1" --> "*" SubscriptionPreference : customizes
    TransactionUpload "1" --> "*" Transaction : contains
    OptimizationAgent ..> OptimizationSettings : reads
    OptimizationAgent ..> SubscriptionPreference : reads
    PredictionAgent ..> Transaction : analyzes
    AnomalyAgent ..> Transaction : inspects history
```

---

## 9. UML State Diagrams (Upload & Refresh Token Lifecycles)

### 9a. `TransactionUpload` Status Lifecycle

```mermaid
stateDiagram-v2
    [*] --> PENDING : Upload row created
    PENDING --> PROCESSING : File validated & saved (UUID)
    PROCESSING --> COMPLETED : Parsed & atomic insert committed
    PROCESSING --> FAILED : Corrupt file or missing headers
    COMPLETED --> [*]
    FAILED --> [*]
```

### 9b. `RefreshToken` Security Lifecycle

```mermaid
stateDiagram-v2
    [*] --> ACTIVE : Login / Refresh issued
    ACTIVE --> ROTATED : POST /auth/refresh (FOR UPDATE)
    ACTIVE --> REVOKED : POST /auth/logout
    ROTATED --> REUSE_DETECTED : Replay of old token
    REUSE_DETECTED --> ALL_USER_TOKENS_REVOKED : Revoke all active tokens + AuditLog
    ALL_USER_TOKENS_REVOKED --> [*]
    REVOKED --> [*]
```

---

## 10. UML Sequence Diagram (AI Anomaly Investigation with Tavily)

```mermaid
sequenceDiagram
    actor User
    participant FE as AnomalyDetection.jsx
    participant API as POST /anomalies/investigate
    participant AG as LangGraph Agent
    participant DB as Neon PostgreSQL
    participant TV as Tavily Search API
    participant GM as Gemini 3.5 Flash Lite

    User->>FE: Click Investigate with AI (Tavily)
    FE->>API: Alert JSON + Bearer JWT
    API->>DB: Query user debits for merchant (user_id scoped)
    DB-->>API: Historical charges (min, median, max)
    API->>AG: Invoke StateGraph (START -> agent -> ToolNode -> END)
    AG->>GM: Bind tools & request tool calls
    GM-->>AG: Calls check_historical_merchant_charges + search_official_pricing
    AG->>DB: Tool 1 returns historical stats JSON
    AG->>TV: Tool 2 queries allowlisted public provider only (no PII)
    TV-->>AG: Up to 3 public pricing sources
    AG->>GM: with_structured_output(LLMInvestigationReport)
    GM-->>AG: summary, pricing_context, evidence_points, recommended_action
    AG-->>API: Combined JSON + tools_used + sources
    API-->>FE: 200 OK
    FE-->>User: Render slide-over Investigation Drawer
```
