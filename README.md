<div align="center">

# OFC360 (`ofc360.com`)

**Multi-tenant, AI-powered enterprise HRMS and workplace operations platform with zero external LLM API dependency.**

Built under **[EquinoxSphere](https://equinoxsphere.com)** · Led by **Vinit Sharma** (Founder, Director, CTO & AI Engineer)

[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)](https://redis.io/)
[![Celery](https://img.shields.io/badge/Celery-5.5+-37814A?logo=celery&logoColor=white)](https://docs.celeryq.dev/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![Ollama](https://img.shields.io/badge/AI-Ollama_Self--Hosted-000000)](https://ollama.com/)
[![Architecture](https://img.shields.io/badge/Multi--Tenant-Wildcard_Subdomains-111827)](#2-multi-tenant-request--rbac-isolation)

</div>

> **Repository Scope (`ofc360ai-back`):** This repository contains the production FastAPI backend, SQLAlchemy/Alembic database layer, Celery workers, self-hosted Ollama + RAG AI engine, attendance/biometrics runtime, and deployment configs. The companion minimalist dark-mode React/Vite SPA frontend is deployed separately behind Nginx (`/var/www/ofc360/dist`), as configured in [`nginx-cors.conf.example`](nginx-cors.conf.example).

---

## Table of Contents

- [1. High-Level System Architecture](#1-high-level-system-architecture)
- [2. Multi-Tenant Request & RBAC Isolation](#2-multi-tenant-request--rbac-isolation)
- [3. Offline Zero-API AI & Voice Assistant Pipeline](#3-offline-zero-api-ai--voice-assistant-pipeline)
- [4. Module Ecosystem Map](#4-module-ecosystem-map)
  - [Diagram A: Core HR, Attendance, Payroll & Compliance](#diagram-a-core-hr-attendance-payroll--compliance)
  - [Diagram B: Workplace Admin, Governance, AI Hub & White-Labeling](#diagram-b-workplace-admin-governance-ai-hub--white-labeling)
- [5. Core Business Workflows](#5-core-business-workflows)
  - [5.1 Face-Recognition + GPS Attendance Check-In](#51-face-recognition--gps-attendance-check-in)
  - [5.2 Leave & Approval Workflow](#52-leave--approval-workflow)
  - [5.3 Automated Payroll Engine](#53-automated-payroll-engine)
  - [5.4 Employee Exit & Full and Final Settlement](#54-employee-exit--full-and-final-settlement)
- [6. Core Database Entity Relationship Diagram](#6-core-database-entity-relationship-diagram)
- [7. Docker & AWS EC2 Production Deployment Architecture](#7-docker--aws-ec2-production-deployment-architecture)
- [8. Module & Integration Matrix](#8-module--integration-matrix)
- [9. Repository Structure, Quickstart & Local Setup](#9-repository-structure-quickstart--local-setup)
  - [9.1 Directory Tree](#91-directory-tree)
  - [9.2 Docker Compose Quickstart](#92-docker-compose-quickstart)
  - [9.3 Local Development & Database Checks](#93-local-development--database-checks)
  - [9.4 Environment Variable Reference](#94-environment-variable-reference)
  - [9.5 Health Checks & Verification Commands](#95-health-checks--verification-commands)
- [10. Security, Governance & Privacy Architecture](#10-security-governance--privacy-architecture)
- [11. Product Roadmap](#11-product-roadmap)
- [12. Ownership & Contact](#12-ownership--contact)

---

## 1. High-Level System Architecture

OFC360 runs as a containerized multi-tenant SaaS platform behind an Nginx reverse proxy. All LLM inference, embeddings, speech-to-text, and facial verification execute inside the private infrastructure boundary—zero employee PII or prompts are sent to external cloud LLM APIs (`AI_EXTERNAL_PROVIDER_TRANSFER_ENABLED=false`).

```mermaid
flowchart TB
    subgraph ClientLayer["Client Layer"]
        WEB["Web Command UI (React/Vite SPA, Separate Repo)"]
        MOB["Mobile Companion Apps (React Native Expo - Roadmap)"]
    end

    subgraph EdgeLayer["Edge Layer (TLS 1.2/1.3)"]
        NGX["Nginx Reverse Proxy (Wildcard *.ofc360.com, api.ofc360.com)"]
        SPA["Static SPA Bundle (/var/www/ofc360/dist)"]
    end

    subgraph HostBoundary["AWS EC2 Docker Host"]
        subgraph AppLayer["Application Layer"]
            API["FastAPI Core (uvicorn + uvloop, /api/v1 and /api/v2)"]
            CW["Celery Worker (default, payroll, resume_parsing, notifications, billing)"]
            JW["Celery JD Worker (jd_generation queue)"]
            CB["Celery Beat (Scheduled Jobs and Recovery)"]
        end

        subgraph AILayer["Offline Self-Hosted AI Layer"]
            OLL["Ollama Server (llama3.2:3b, nomic-embed-text)"]
            RAG["RAG Engine (app/rag: FAISS default, Qdrant/Chroma pluggable)"]
            WH["Speech-to-Text (faster-whisper local CPU model)"]
            CV["Biometrics and PAD (face_recognition, dlib, OpenCV, ONNX Runtime)"]
        end

        subgraph DataLayer["Data and Persistence Layer"]
            PG["PostgreSQL 16 (Alembic-managed multi-tenant schema)"]
            RD["Redis 7 (Cache + Celery Broker/Result Backend)"]
            VOL["Persistent Volumes (uploads_data, interview_media, ollama_data)"]
        end
    end

    WEB -->|"HTTPS, SSE, WebSocket"| NGX
    MOB -.->|"Planned REST/WS"| NGX
    NGX --> SPA
    NGX -->|"Proxy HTTP/SSE/WS"| API
    API --> PG
    API --> RD
    API --> VOL
    API --> OLL
    API --> RAG
    API --> WH
    API --> CV
    API -->|"Enqueue Async Tasks"| RD
    RD --> CW
    RD --> JW
    CB -->|"Beat Schedule"| RD
    CW --> PG
    CW --> VOL
    JW --> OLL
    RAG --> OLL
```

*High-level layered architecture of OFC360 showing client interfaces, Nginx edge routing, FastAPI and Celery services, the self-hosted offline AI/biometrics layer, and persistent data stores inside the Docker host.*

---

## 2. Multi-Tenant Request & RBAC Isolation

Every authenticated request is bound to a single tenant context via `TenantContextMiddleware` (`app/middleware/tenant_context.py`) using Python `contextvars` (`tenant_id_ctx`), ensuring clean reset even on exceptional exits. RBAC dependencies in `app/core/rbac.py` and canonical role definitions in `app/models/user/role.py` enforce least-privilege access across all tenant-scoped tables, while `super_admin` is explicitly blocked from operational tenant data via `reject_super_admin_operational_access`.

```mermaid
sequenceDiagram
    autonumber
    actor User as Tenant User
    participant NGX as Nginx (*.ofc360.com)
    participant MW as ASGI Middleware (TenantContext + Auth)
    participant API as FastAPI Router (/api/v1, /api/v2)
    participant RBAC as RBAC Guard (app/core/rbac.py)
    participant DB as PostgreSQL 16 (company_id scoped)

    User->>NGX: HTTPS Request (Host: tenant.ofc360.com, Bearer JWT)
    NGX->>MW: Forward Host, Origin, X-Forwarded-Host, X-Real-IP
    MW->>MW: Reset and bind tenant_id_ctx per request
    MW->>API: Decode and verify RS256 JWT claims (role, user_id, company_id)
    API->>RBAC: Evaluate role and tenant permission dependencies
    alt Unauthorized or Cross-Tenant
        RBAC-->>User: 403 Forbidden / 401 Unauthorized
    else Authorized
        RBAC->>DB: Parameterized query filtered by company_id
        DB-->>API: Tenant-scoped records only
        API-->>User: JSON Response (or SSE / WebSocket stream)
    end
    MW->>MW: Finally reset tenant_id_ctx
```

*End-to-end sequence illustrating how a request from a tenant subdomain passes through Nginx, binds an isolated ASGI tenant context, verifies RS256 JWT claims and RBAC roles, and queries PostgreSQL strictly within the tenant scope.*

```mermaid
flowchart LR
    REQ["Incoming Request (JWT Claims)"] --> NORM["normalize_operational_role()"]
    NORM --> TIER{"Role Tier Evaluation (28-role enterprise matrix)"}
    TIER --> SA["Platform Tier: super_admin (Platform Billing and Tenant Admin Only)"]
    TIER --> EXEC["Executive / Owner Tier: org_owner, ceo, cto, cfo, coo, cmo, clo, ciso, cio, executive"]
    TIER --> ADM["Admin Tier: hr_admin, hr_manager, payroll_admin, finance_admin, it_admin, company_admin, admin"]
    TIER --> OPS["Operational Tier: manager, recruiter, employee, intern"]
    SA --> ENF["Tenant Enforcement and Permission Check"]
    EXEC --> ENF
    ADM --> ENF
    OPS --> ENF
    ENF --> OUT["Scoped DB Session (tenant_id_ctx)"]
```

*Compact RBAC tiering flow mapping canonical roles from `app/models/user/role.py` and `app/core/rbac.py` into tenant-enforced permission checks.*

> **Note on Role Granularity:** The production platform RBAC model covers up to 28 enterprise role/permission mappings across `RoleEnum`, `ADMIN_ROLES`, `ADMIN_MANAGER_ROLES`, `EXECUTIVE_ROLES`, `IT_ADMIN_ROLES`, and granular module permission tables (such as seeded payroll RBAC permissions in Alembic revision `20261228151500`).

---

## 3. Offline Zero-API AI & Voice Assistant Pipeline

OFC360 enforces an **Ollama-exclusive LLM architecture** (`LLM_PRIMARY_PROVIDER=ollama`, `AI_EXTERNAL_PROVIDER_TRANSFER_ENABLED=false`). Conversational AI, document intelligence, RAG retrieval, HR tool execution, and interview transcription all run locally with rate limits, token tracking, and circuit breakers (`app/llm/`).

```mermaid
flowchart LR
    UI["Command UI (Text / Voice Mode)"] --> STREAM["FastAPI SSE/WS (/api/v1/ai-hub/chat-assistant/stream)"]
    VOICE["Audio Stream (AI Interview / Voice)"] --> WH["faster-whisper (Local CPU STT)"]
    WH --> STREAM
    STREAM --> GUARD["Guardrails and Rate Limit (Prompt/Response caps, Circuit Breaker)"]
    GUARD --> ROUTER["LLM Router and Agents (app/llm, app/agents)"]
    ROUTER --> EMB["Ollama Embeddings (nomic-embed-text:latest)"]
    EMB --> VS["Vector Store (app/rag/vector_store.py: FAISS default)"]
    VS --> CTX["Grounded Context + Conversation Memory"]
    ROUTER --> TOOLS["Read-Only HR Tool Engine (AI_HR_TOOLS_ENABLED)"]
    TOOLS --> CTX
    CTX --> LLM["Ollama Inference (llama3.2:3b)"]
    LLM --> PARSE["Response Parser and Validation (app/llm/response_parser)"]
    PARSE --> OUT["Streaming Answer / Action Card"]
```

*Data flow of the private AI and voice pipeline from user text or audio input through guardrails, local embeddings, FAISS vector retrieval, optional read-only HR tools, and self-hosted Ollama inference with zero external API egress.*

> **Vector Store & Orchestration Implementation:** In `ofc360ai-back`, the default RAG layer in [`app/rag/vector_store.py`](app/rag/vector_store.py) uses an in-process **FAISS** backend (with pluggable factory support for Qdrant and ChromaDB) paired with Ollama embeddings (`app/rag/embeddings.py`) and custom multi-agent orchestration (`app/agents/`).

---

## 4. Module Ecosystem Map

The OFC360 backend consolidates modular routers under `/api/v1` ([`app/api/v1/router.py`](app/api/v1/router.py)) and `/api/v2` ([`app/api/v2/router.py`](app/api/v2/router.py)). To keep the architecture readable, modules are split into two focused diagrams.

### Diagram A: Core HR, Attendance, Payroll & Compliance

```mermaid
flowchart TD
    CORE["OFC360 Core Workforce Platform"]

    subgraph HR["Core HR and Organization"]
        ONB["Onboarding and Invites (/onboarding, onboarding_checklist)"]
        EMP["Employee Directory and Bulk Ops (/employees, employee_bulk_api)"]
        ORG["Org Hierarchy, Branches and Legal Entities (/departments, /branches, /hierarchy)"]
        DOC["Document OCR, Templates and eSign (/documents, /templates, document_esign_api)"]
    end

    subgraph OPS["Workforce Operations"]
        ATT["Face + GPS Attendance (app/attendance/routers)"]
        LVE["Leave Management and Comp-Off (/leaves, manager/leaves)"]
        SHF["Shifts, Rosters and Timesheets (/timesheets, shift_plans)"]
        COM["Announcements, Events, News and Polls (/announcements, /events, /polls)"]
    end

    subgraph PAY["Payroll and Offboarding"]
        PR["Payroll Engine v1 and v2 (19 v2 sub-routers + 25 v1 routes)"]
        LET["Offer, Experience Letters and Payslips (offers, payslips, reportlab)"]
        EXT["Exit and F and F Settlement (/exits, /offboarding, fnf_workflow_api)"]
        ANA["Workforce and Payroll Analytics (hr_analytics_api, reports_api)"]
    end

    CORE --> HR
    CORE --> OPS
    CORE --> PAY
```

*Module map covering Core HR, organization hierarchy, workforce operations (attendance, leave, shifts, communications), automated payroll, letter generation, offboarding, and analytics.*

### Diagram B: Workplace Admin, Governance, AI Hub & White-Labeling

```mermaid
flowchart TD
    ENT["OFC360 Enterprise and AI Platform"]

    subgraph ADM["Workplace Administration"]
        AST["Asset Management (/assets, maintenance, damage reports)"]
        VIS["Visitor Management and Idempotency (/visitors)"]
        HLP["Helpdesk and SLA Ticketing (/helpdesk)"]
        TRV["Travel and Expenses (/travel, /expenses)"]
        LMS["LMS, Skill Matrix and Performance (lms_api, performance_api)"]
    end

    subgraph GOV["Governance, Security and Billing"]
        POSH["Grievance and POSH Policy Framework (grievance_posh_api)"]
        DPDP["DPDP Compliance, PII and Field Encryption (dpdp_api)"]
        SSO["Enterprise Auth, SCIM, MFA and Audit (scim_api, user_mfa)"]
        BIL["Razorpay Billing, GST Invoices and Entitlements (/billing, /payments)"]
    end

    subgraph AI["AI Hub, Talent and White-Label"]
        HUB["AI Hub Gateway (14 routers under app/api/v1/ai_hub)"]
        REC["ATS, AI Recruiter, Resume Parser and Live Interviews"]
        WL["White-Labeling and Developer APIs (whitelabel_api, developer_api)"]
        PWA["Mobile PWA APIs and WhatsApp Bot (mobile_pwa_api, whatsapp_api)"]
    end

    ENT --> ADM
    ENT --> GOV
    ENT --> AI
```

*Module map covering workplace administration, POSH and DPDP governance, enterprise identity and billing, the AI Hub gateway, recruitment intelligence, white-labeling, and mobile/messaging APIs.*

---

## 5. Core Business Workflows

### 5.1 Face-Recognition + GPS Attendance Check-In

Built under `app/attendance/` (`routers/checkin.py`, `checkout.py`, `enrollment.py`, `geofence.py`, `breaks.py`, `rosters.py`, `shifts.py`) with `face_recognition`/`dlib`, OpenCV, and ONNX Runtime presentation attack detection (PAD).

```mermaid
sequenceDiagram
    autonumber
    actor Emp as Employee (Browser / Camera)
    participant API as FastAPI (app/attendance/routers/checkin.py)
    participant GEO as Geofence Validator (office_locations)
    participant CV as Biometric and PAD Engine (dlib + ONNX Runtime)
    participant DB as PostgreSQL (attendances, attendance_sessions)
    participant UI as Live HR/Manager Dashboard

    Emp->>API: POST Check-In (Live Frame, GPS Lat/Lng, Idempotency Key)
    API->>DB: Verify idempotency key (attendance_idempotency_records)
    API->>GEO: Validate GPS coordinates against tenant office_locations
    GEO-->>API: Within geofence radius (or flag remote policy)
    API->>CV: Run liveness/PAD check and face embedding match
    CV-->>API: Verified confidence score
    alt Verification Failed
        API-->>Emp: 400/403 Check-In Rejected (Audit Snapshot Logged)
    else Verification Passed
        API->>DB: Persist attendances + attendance_sessions record
        API-->>Emp: 200 OK (Check-In Confirmed, Timestamp, Shift)
        DB-->>UI: Live attendance summary and analytics updated
    end
```

*End-to-end check-in sequence combining idempotency protection, GPS geofencing against tenant office locations, biometric face matching with liveness detection, and real-time persistence.*

### 5.2 Leave & Approval Workflow

Backed by `leave_requests`, `leave_balance_transactions`, `leave_review_events`, `leave_approver_reassignments`, `comp_off_ledgers`, and `leave_attachments`.

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Submitted: Employee submits request (with optional attachments)
    Submitted --> ManagerReview: Route to assigned approver
    ManagerReview --> HRReview: Manager approves / Escalation rule
    ManagerReview --> Rejected: Manager rejects (reason logged)
    HRReview --> Approved: HR Admin approves
    HRReview --> Rejected: HR Admin rejects
    HRReview --> Escalated: Policy override / Executive review
    Escalated --> Approved: Executive approves
    Escalated --> Rejected: Executive rejects
    Approved --> LedgerUpdated: Transaction recorded in leave_balance_transactions
    LedgerUpdated --> [*]
    Rejected --> [*]
```

*State lifecycle for employee leave requests from submission through manager, HR, or escalated executive review, culminating in atomic leave balance ledger updates.*

### 5.3 Automated Payroll Engine

Orchestrated across `app/api/payroll/` and `app/api/v2/payroll/` (cycles, salary processing, pay components, statutory compliance, variable inputs, overtime, bonuses, advances, reimbursements, cheque/cash payments, bank advice files, and payslips) with durable Celery execution on the `payroll` queue.

```mermaid
flowchart LR
    IN1["Attendance and Overtime (attendances, overtime_entries)"] --> AGG["Payroll Inputs Aggregator (payroll_attendance_inputs)"]
    IN2["Approved Leaves and Shifts (leave_requests, employee_shift_assignments)"] --> AGG
    IN3["Salary Structure and Variable Inputs (salary_structures, bonus_awards, advance_loans)"] --> AGG
    AGG --> MOD["Payroll Processing Modules (14+ core calculation and statutory modules)"]
    MOD --> COMP["Statutory and Tax Compliance (PF, ESI, PT, TDS, Labour Codes)"]
    COMP --> RUN["Payroll Run and Audit (payroll_runs, payroll_audit_logs)"]
    RUN --> BANK["Bank Advice and Disbursement (bank_advice_files, cheque/cash)"]
    RUN --> PDF["Password-Protected Payslips (reportlab PDF)"]
    PDF --> CEL["Celery Queue: payroll (Async Generation and Email Dispatch)"]
```

*Horizontal pipeline showing how attendance, leave, shift, and compensation data flow through statutory compliance calculations into audited payroll runs, bank disbursements, and asynchronous payslip distribution.*

### 5.4 Employee Exit & Full and Final Settlement

Directly mirrors the canonical `ExitStatus` state machine implemented in [`app/core/exit_state_machine.py`](app/core/exit_state_machine.py).

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SUBMITTED
    SUBMITTED --> PENDING_MANAGER_APPROVAL
    SUBMITTED --> PENDING_HR_APPROVAL
    PENDING_MANAGER_APPROVAL --> MANAGER_APPROVED
    PENDING_MANAGER_APPROVAL --> MANAGER_REJECTED
    MANAGER_APPROVED --> PENDING_HR_APPROVAL
    MANAGER_REJECTED --> SUBMITTED: Re-application
    PENDING_HR_APPROVAL --> HR_APPROVED
    PENDING_HR_APPROVAL --> HR_REJECTED
    HR_REJECTED --> SUBMITTED: Re-application
    HR_APPROVED --> NOTICE_PERIOD
    NOTICE_PERIOD --> KNOWLEDGE_TRANSFER_PENDING
    KNOWLEDGE_TRANSFER_PENDING --> ASSET_RETURN_PENDING
    ASSET_RETURN_PENDING --> NO_DUES_PENDING
    NO_DUES_PENDING --> EXIT_INTERVIEW_PENDING
    EXIT_INTERVIEW_PENDING --> FNF_PENDING
    FNF_PENDING --> FNF_FINALIZED
    FNF_FINALIZED --> SETTLED
    SETTLED --> COMPLETED
    DRAFT --> CANCELLED
    SUBMITTED --> CANCELLED
    NOTICE_PERIOD --> CANCELLED
    COMPLETED --> [*]
    CANCELLED --> [*]
```

*Canonical exit and Full and Final settlement state machine reflecting `app/core/exit_state_machine.py`, covering approvals, notice period, knowledge transfer, asset return, no-dues clearance, exit interview, and F and F settlement.*

---

## 6. Core Database Entity Relationship Diagram

Representative subset of the real SQLAlchemy/Alembic schema (over 110 model files under `app/models/` and `app/attendance/models/`). All tenant-owned operational tables carry a `company_id` foreign key pointing to `companies.id`.

```mermaid
erDiagram
    COMPANIES ||--o{ USERS : "scopes"
    COMPANIES ||--o{ EMPLOYEES : "employs"
    COMPANIES ||--o{ DEPARTMENTS : "organizes"
    COMPANIES ||--o{ OFFICE_LOCATIONS : "defines"
    COMPANIES ||--o{ SHIFTS : "configures"
    COMPANIES ||--o{ PAYROLL_RUNS : "executes"
    COMPANIES ||--o{ ASSETS : "owns"
    COMPANIES ||--o{ VISITORS : "logs"
    COMPANIES ||--o{ HELPDESK_TICKETS : "tracks"

    USERS ||--o| EMPLOYEES : "links"
    DEPARTMENTS ||--o{ EMPLOYEES : "groups"
    EMPLOYEES ||--o{ ATTENDANCES : "checks_in"
    OFFICE_LOCATIONS ||--o{ ATTENDANCES : "geofences"
    EMPLOYEES ||--o{ LEAVE_REQUESTS : "submits"
    EMPLOYEES ||--o{ EMPLOYEE_SHIFT_ASSIGNMENTS : "assigned"
    SHIFTS ||--o{ EMPLOYEE_SHIFT_ASSIGNMENTS : "schedules"
    PAYROLL_RUNS ||--o{ PAYSLIPS : "generates"
    EMPLOYEES ||--o{ PAYSLIPS : "receives"
    EMPLOYEES ||--o{ ASSETS : "holds"
    EMPLOYEES ||--o{ HELPDESK_TICKETS : "raises"
    EMPLOYEES ||--o{ EMPLOYEE_EXITS : "initiates"
    EMPLOYEE_EXITS ||--o| FNF_SETTLEMENTS : "settles"

    COMPANIES {
        uuid id PK
        string name
        bool onboarding_completed
        json hr_settings
    }
    USERS {
        uuid id PK
        uuid company_id FK
        string role
        string email
    }
    EMPLOYEES {
        uuid id PK
        uuid company_id FK
        uuid department_id FK
        string employee_id
        string status
    }
    DEPARTMENTS {
        uuid id PK
        uuid company_id FK
        string name
    }
    OFFICE_LOCATIONS {
        uuid id PK
        uuid company_id FK
        float latitude
        float longitude
    }
    ATTENDANCES {
        uuid id PK
        uuid company_id FK
        uuid employee_id FK
        datetime check_in_time
        string status
    }
    LEAVE_REQUESTS {
        uuid id PK
        uuid company_id FK
        uuid employee_id FK
        string status
    }
    SHIFTS {
        uuid id PK
        uuid company_id FK
        string name
    }
    EMPLOYEE_SHIFT_ASSIGNMENTS {
        uuid id PK
        uuid employee_id FK
        uuid shift_id FK
    }
    PAYROLL_RUNS {
        uuid id PK
        uuid company_id FK
        string status
    }
    PAYSLIPS {
        uuid id PK
        uuid payroll_run_id FK
        uuid employee_id FK
    }
    ASSETS {
        uuid id PK
        uuid company_id FK
        uuid employee_id FK
        string status
    }
    VISITORS {
        uuid id PK
        uuid company_id FK
        string status
    }
    HELPDESK_TICKETS {
        uuid id PK
        uuid company_id FK
        uuid employee_id FK
        string status
    }
    EMPLOYEE_EXITS {
        uuid id PK
        uuid company_id FK
        uuid employee_id FK
        string status
    }
    FNF_SETTLEMENTS {
        uuid id PK
        uuid exit_id FK
        string status
    }
```

*Core entity relationship diagram grounded in OFC360's real PostgreSQL table names, illustrating tenant scoping from `companies` across workforce, attendance, leave, shift, payroll, asset, visitor, helpdesk, and exit settlement records.*

---

## 7. Docker & AWS EC2 Production Deployment Architecture

Directly derived from [`docker-compose.yml`](docker-compose.yml) and [`nginx-cors.conf.example`](nginx-cors.conf.example). All container ports bind to `127.0.0.1` so only Nginx accepts public TLS traffic on ports `80` and `443`.

```mermaid
flowchart TB
    PUB["Public Internet (HTTPS 443 / HTTP 80)"] --> NGX["Host Nginx (TLS Termination, SPA Dist, Reverse Proxy)"]

    subgraph EC2["AWS EC2 Host (Docker Compose Network)"]
        API["ofc360_api (127.0.0.1:8000, mem 2048M)"]
        CW["ofc360_celery_worker (mem 512M)"]
        JW["ofc360_jd_worker (mem 512M)"]
        CB["ofc360_celery_beat (mem 256M)"]
        DB["ofc360_db (postgres:16-alpine, 127.0.0.1:5432, mem 512M)"]
        RD["ofc360_redis (redis:7-alpine, 127.0.0.1:6379, mem 192M)"]
        OLL["ofc360_ollama (profile: ai, 127.0.0.1:11434, mem 3500M)"]

        V_PG["Volume: postgres_data"]
        V_RD["Volume: redis_data (AOF enabled)"]
        V_OL["Volume: ollama_data"]
        V_UP["Volume: uploads_data (/app/uploads)"]
        V_IM["Volume: interview_media (/var/lib/ofc360/interview-media)"]
        V_WH["Bind RO: ./models/whisper-small -> /opt/models/whisper"]
    end

    NGX -->|"Proxy /api, /uploads, /ws, SSE"| API
    API --> DB
    API --> RD
    API --> OLL
    API --> V_UP
    API --> V_IM
    API --> V_WH
    CW --> DB
    CW --> RD
    CW --> V_UP
    CW --> V_IM
    JW --> RD
    JW --> OLL
    CB --> DB
    CB --> RD
    DB --- V_PG
    RD --- V_RD
    OLL --- V_OL
```

*Production deployment topology matching `docker-compose.yml`, showing loopback-only container ports, memory caps, the optional Ollama `--profile ai` container, Celery worker queues, and persistent Docker volumes.*

> **Redis Policy:** `ofc360_redis` runs with `--appendonly yes --appendfsync everysec --maxmemory 128mb --maxmemory-policy noeviction` so queued Celery tasks are never evicted by cache pressure.

---

## 8. Module & Integration Matrix

| Module Category | Key Capabilities | Primary Roles | Async / AI Integration |
| :--- | :--- | :--- | :--- |
| **Core HR & Org** | Onboarding, directory, bulk imports, branches, legal entities, departments, document OCR & eSign | `hr_admin`, `hr_manager`, `org_owner`, `manager` | Celery `default` queue, document OCR (`pytesseract`, `pypdf`, `python-docx`) |
| **Attendance & Shifts** | Face-recognition + GPS geofenced check-in/out, breaks, rosters, shift plans, timesheets | `employee`, `manager`, `hr_admin` | `face_recognition`/`dlib`, OpenCV, ONNX Runtime PAD, `roster_tasks` |
| **Leave Management** | Requests, attachments, multi-step approvals, comp-off ledger, policy versioning | `employee`, `manager`, `hr_admin`, `executive` | AI Leave Assistant (`app/api/v1/ai_leave.py`), notification tasks |
| **Payroll & Compliance** | Pay cycles, salary structures, statutory PF/ESI/PT/TDS, bank advice, cheque/cash, payslips | `payroll_admin`, `finance_admin`, `hr_admin`, `cfo` | Celery `payroll` queue, `reportlab` password-protected PDFs, payroll recovery beat |
| **Offboarding & F&F** | Exit state machine, KT, asset return, departmental clearances, exit interview, F&F settlement | `employee`, `manager`, `hr_admin`, `finance_admin` | `exit_state_machine.py`, linked payroll settlements, exit letters |
| **Workplace Admin** | Assets & maintenance, visitor passes with idempotency, helpdesk & SLAs, travel & expenses | `it_admin`, `hr_admin`, `employee`, `manager` | AI agents (`asset_agent`, `ticket_agent`, `it_helpdesk_agent`) |
| **Talent & Interviews** | ATS, requisitions, job postings, resume parsing, screening, live AI video interviews | `recruiter`, `hr_admin`, `manager` | Celery `resume_parsing` & `jd_generation` queues, local `faster-whisper` STT |
| **Governance & Billing** | Grievance/POSH, DPDP PII & field encryption, SCIM/MFA, Razorpay billing & GST invoices | `super_admin`, `org_owner`, `ciso`, `clo` | Celery `billing` queue, HMAC blind indexes, RS256 JWT rotation |
| **AI Hub & Analytics** | Chat assistant (SSE), compliance/attendance/payroll insights, org twin, skill gaps | All authorized roles (tool-scoped) | Ollama (`llama3.2:3b`), `nomic-embed-text`, FAISS vector store |

---

## 9. Repository Structure, Quickstart & Local Setup

### 9.1 Directory Tree

```text
ofc360ai-back/
├── app/
│   ├── agents/                 # Specialized HR/IT/Recruitment agents (13 agent modules)
│   ├── analytics/              # Core analytics service
│   ├── api/
│   │   ├── payroll/            # Modular payroll APIs (routes, services, repositories)
│   │   ├── v1/                 # Unified v1 router + ai_hub/ (14 routers) + manager/
│   │   ├── v2/                 # Unified v2 router + v2/payroll/ (19 sub-routers)
│   │   └── *.py                # Flat domain routers (auth, employees, leaves, exits, etc.)
│   ├── attendance/             # Face + GPS attendance subsystem (models, routers, services)
│   ├── core/                   # Config, RBAC, field encryption, exit state machine, readiness
│   ├── db/                     # Async SQLAlchemy engine, session, tenant_enforcement.py
│   ├── llm/                    # Ollama provider, memory, router, rate limiter, response parser
│   ├── middleware/             # TenantContextMiddleware, Auth, Security Headers, Request ID
│   ├── models/                 # 110+ SQLAlchemy ORM models (company, employee, payroll, exit, etc.)
│   ├── rag/                    # Embeddings cache, FAISS/Qdrant/Chroma vector store, retrievers
│   ├── routers/                # Core HRMS module routers
│   ├── services/               # Business logic layer (payroll, F&F, POSH, Razorpay, face, etc.)
│   ├── templates/              # HTML email templates (onboarding, OTP, billing, recruitment)
│   └── workers/                # Celery app & task modules (payroll, billing, resume, jd, etc.)
├── alembic/                    # Alembic config & migration revisions (versions/)
├── deploy/                     # Deployment scripts & assets
├── docs/                       # Additional technical documentation
├── scripts/                    # Utility & migration check scripts (check_migrations.py)
├── tests/                      # Automated pytest suite & migration integrity tests
├── docker-compose.yml          # Full multi-container stack (db, redis, ollama, api, workers)
├── Dockerfile                  # Production API & worker container image
├── Makefile                    # db-check shortcut (single head, drift, metadata check)
├── nginx-cors.conf.example     # Production Nginx config (HTTPS, SSE, WebSockets, SPA fallback)
├── requirements.txt            # Production Python dependencies
└── .env.example                # Annotated environment variable template (no real secrets)
```

### 9.2 Docker Compose Quickstart

1. **Clone the repository & prepare environment variables:**
   ```bash
   git clone https://github.com/sharmavinit54538/ofc360ai-back.git
   cd ofc360ai-back
   cp .env.example .env
   ```
   Generate strong secrets for `SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, and `JWT_PRIVATE_KEY`/`JWT_PUBLIC_KEY` (RS256):
   ```bash
   openssl rand -hex 32
   openssl genrsa -out private.pem 2048 && openssl rsa -in private.pem -pubout -out public.pem
   ```

2. **Start core services (PostgreSQL, Redis, FastAPI, Celery workers & Beat):**
   ```bash
   docker compose up -d --build
   ```

3. **Start with the self-hosted Ollama container (optional `--profile ai`):**
   ```bash
   docker compose --profile ai up -d --build
   docker compose exec ollama ollama pull llama3.2:3b
   docker compose exec ollama ollama pull nomic-embed-text:latest
   ```

4. **Apply Alembic migrations:**
   ```bash
   docker compose exec api alembic upgrade head
   ```

### 9.3 Local Development & Database Checks

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt

# Validate Alembic single head, schema drift, and model metadata alignment
make db-check

# Run API locally
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 9.4 Environment Variable Reference

All variables below are verified directly against [`.env.example`](.env.example).

| Group | Key Variables | Purpose |
| :--- | :--- | :--- |
| **App & Docs** | `APP_NAME`, `APP_VERSION`, `API_V1_PREFIX`, `ENVIRONMENT`, `DEBUG`, `ENABLE_DOCS`, `LOG_LEVEL`, `DEBUG_OTP` | Controls runtime mode, API prefix (`/api/v1`), and `/docs`/`/redoc`/`/openapi.json` visibility |
| **PostgreSQL** | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT`, `DATABASE_URL`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | Async SQLAlchemy (`postgresql+asyncpg://`) database connection and pool tuning |
| **Redis & Celery** | `REDIS_PASSWORD`, `REDIS_URL`, `USE_CELERY`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_TASK_SOFT_TIME_LIMIT`, `CELERY_TASK_TIME_LIMIT` | Cache (`db 0`), Celery broker (`db 1`), result backend (`db 2`), and task timeouts |
| **Auth & Security** | `SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `JWT_ALGORITHM` (`RS256`), `JWT_PRIVATE_KEY`, `JWT_PUBLIC_KEY`, `BCRYPT_ROUNDS`, `BACKEND_CORS_ORIGINS`, `ALLOWED_ORIGINS`, `TRUSTED_PROXY_CIDRS` | RS256 JWT signing, encrypted employee PII with key rotation, CORS, and rate limiting |
| **AI / Ollama** | `OLLAMA_ENABLED`, `OLLAMA_BASE_URL`, `OLLAMA_DEFAULT_MODEL`, `OLLAMA_EMBEDDING_MODEL`, `AI_SQL_MODEL`, `AI_ANSWER_MODEL`, `AI_HR_TOOLS_ENABLED`, `AI_EXTERNAL_PROVIDER_TRANSFER_ENABLED`, `LLM_PRIMARY_PROVIDER` | Self-hosted LLM inference, embeddings, guardrails, and zero-external-transfer enforcement |
| **AI Interview STT** | `INTERVIEW_SPEECH_PROVIDER`, `INTERVIEW_LANGUAGE`, `INTERVIEW_WHISPER_DIR`, `INTERVIEW_RETENTION_DAYS` | Local `faster-whisper` model directory mounted read-only into the API container |
| **Storage & Payslips** | `PAYSLIP_STORAGE_DIR`, `PAYSLIP_PASSWORD_RULE`, `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Password-protected payslip storage (`FIRST4_NAME_UPPER_DDMM_DOB`) and optional media storage |
| **Email & Tenant** | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `COMPANY_EMAIL_DOMAIN`, `FRONTEND_BASE_URL` | Outbound OTP, activation, billing, and recruitment emails |
| **Billing & OAuth** | `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `BILLING_ENABLED`, `BILLING_ENFORCE_ENTITLEMENTS`, `GOOGLE_CLIENT_ID`, `GITHUB_CLIENT_ID`, `DIGILOCKER_CLIENT_ID` | SaaS subscriptions, GST invoicing, OAuth logins, and DigiLocker document verification |

### 9.5 Health Checks & Verification Commands

```bash
# Lightweight liveness probe
curl -sS http://127.0.0.1:8000/health

# Readiness probe (checks database connectivity & schema migration state)
curl -sS http://127.0.0.1:8000/health/ready

# Verify CORS preflight through FastAPI (must return HTTP 200 with Allow-Origin)
curl -v -X OPTIONS http://127.0.0.1:8000/api/v1/auth/me \
  -H "Origin: https://www.ofc360.com" \
  -H "Access-Control-Request-Method: GET" \
  -H "Access-Control-Request-Headers: authorization,content-type"

# Inspect Celery worker health
docker compose exec celery_worker celery -A app.workers.celery_app inspect ping
```

---

## 10. Security, Governance & Privacy Architecture

- **Strict Tenant Isolation:** `TenantContextMiddleware` binds and resets `tenant_id_ctx` per ASGI request, backed by `app/db/tenant_enforcement.py` and `company_id` scoping across tenant-owned models.
- **28-Role RBAC & Platform Separation:** Canonical roles and permission guards in `app/core/rbac.py` and `app/models/user/role.py` separate platform owner actions (`super_admin`) from tenant operational HR/payroll records.
- **Field-Level PII Encryption & Blind Indexes:** Sensitive employee identifiers (`aadhaar_number`, `pan_number`, `uan_number`, `passport_number`, `voter_id`) and bank account fields use `EncryptedString` envelopes with key rotation support (`FIELD_ENCRYPTION_KEY`) and HMAC-SHA256 blind indexes (`app/core/field_encryption.py`).
- **Offline Zero-API AI Boundary:** Ollama is the exclusive LLM provider (`LLM_PRIMARY_PROVIDER=ollama`, `AI_EXTERNAL_PROVIDER_TRANSFER_ENABLED=false`). Read-only AI HR tools enforce prompt caps, result caps, query timeouts, tenant rate limits, and provider circuit breakers.
- **Compliance & Governance:** Built-in Grievance & POSH workflow APIs (`grievance_posh_api.py`), DPDP privacy endpoints (`dpdp_api.py`), RS256 JWT authentication, rate limiting, security headers middleware, and comprehensive audit logs (`audit_logs`, `payroll_audit_logs`, `hierarchy_audit`).

---

## 11. Product Roadmap

```mermaid
gantt
    title OFC360 Platform Delivery Roadmap
    dateFormat  YYYY-MM-DD
    axisFormat  %b %Y

    section Backend and Core Platform (Delivered)
    Multi-Tenant FastAPI + PostgreSQL + Alembic     :done, p1, 2025-10-01, 2026-06-30
    Payroll v2, Statutory Compliance and F and F    :done, p2, 2026-03-01, 2026-12-28
    Face + GPS Attendance and Exit State Machine    :done, p3, 2026-04-01, 2026-12-15
    Razorpay Billing, Entitlements and RBAC Seeding :done, p4, 2026-10-01, 2026-12-31

    section Offline AI and Voice (Active / Hardening)
    Ollama + RAG + Multi-Agent AI Hub               :active, a1, 2026-06-01, 2027-02-28
    Local faster-whisper AI Interview Pipeline      :active, a2, 2026-09-01, 2027-03-31

    section Companion Mobile and Expansion (Planned)
    React Native (Expo) Mobile Apps (iOS/Android)   :m1, 2027-01-15, 2027-06-30
    Advanced Voice Command and Field Ops Mobile UX  :m2, 2027-04-01, 2027-09-30
```

*High-level product roadmap distinguishing delivered multi-tenant backend, payroll, attendance, and billing milestones from active offline AI hardening and upcoming React Native (Expo) mobile companion apps.*

---

## 12. Ownership & Contact

- **Product:** **OFC360** — [ofc360.com](https://ofc360.com)
- **Organization:** **EquinoxSphere** — [equinoxsphere.com](https://equinoxsphere.com)
- **Founder, Director, CTO & AI Engineer:** **Vinit Sharma**
- **Repository:** [`sharmavinit54538/ofc360ai-back`](https://github.com/sharmavinit54538/ofc360ai-back)
