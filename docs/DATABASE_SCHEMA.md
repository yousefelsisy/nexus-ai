# NEXUS AI — Database Schema

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)  
**Last substantive update:** 2026-12-17  
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md (master brief, not in public repo), [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md), [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md).

Related documents: All subsystem specs.

---

## 1. Database Architecture & Principles

- **Engine:** SQLite initially (confirmed local-first foundation per brief §14).
- **Concurrency & Mode:** SQLite configured with WAL (Write-Ahead Logging) mode enabled, foreign key constraints strictly enforced (`PRAGMA foreign_keys = ON`), and transactional isolation.
- **Migration Approach:** SQLAlchemy ORM combined with Alembic for version-controlled, reproducible schema migrations. Every migration script must be tested for upgrade and downgrade paths.
- **Multi-Tenancy / Company Separation:** All core business entities (departments, employees, tasks, memory, tools grants, audit logs) belong to a `company_id`. Cross-company queries are disallowed at the database/repository query layer.
- **Secret Separation:** No plaintext secrets or API keys are stored in domain entity tables. Secrets are stored via secret references pointing to the OS keychain or encrypted secure store (SEC-005).

---

## 2. Entity Relationship Diagram

```mermaid
erDiagram
    Company ||--o{ Department : contains
    Company ||--o{ Employee : employs
    Company ||--o{ Project : undertakes
    Company ||--o{ ProviderConnection : configures
    Company ||--o{ ToolGrant : authorizes
    Company ||--o{ MemoryEntry : stores
    Company ||--o{ AuditEvent : logs
    
    Department ||--o{ Department : sub_departments
    Department ||--o{ Employee : staffs
    
    Employee ||--o{ Employee : manages
    Employee ||--o{ Task : owns_assigns
    Employee ||--o{ ToolGrant : has_grants
    
    ProviderConnection ||--o{ Model : discovers
    Model ||--o{ EmployeeModel : assigned
    
    Project ||--o{ Task : contains
    Task ||--o{ Task : subtasks
    
    User ||--o{ CompanyMembership : belongs_to
    Company ||--o{ CompanyMembership : has_members
```

---

## 3. Core Tables & Schemas

### 3.1 `companies`
Represents a virtual company instance.
- `id` (TEXT, PK): UUIDv4 primary key.
- `name` (TEXT, NOT NULL): Display name.
- `description` (TEXT): Optional description.
- `logo_url` (TEXT): Optional asset reference.
- `category` (TEXT): Optional business category.
- `created_at` (DATETIME, NOT NULL): Creation timestamp.
- `updated_at` (DATETIME, NOT NULL): Last modification timestamp.

### 3.2 `departments`
Data-driven organizational units (ORG-001).
- `id` (TEXT, PK): UUIDv4 primary key.
- `company_id` (TEXT, FK -> companies.id, NOT NULL): Owning company.
- `parent_department_id` (TEXT, FK -> departments.id): Optional hierarchical parent.
- `name` (TEXT, NOT NULL): Department name.
- `description` (TEXT): Role description.
- `created_at` (DATETIME, NOT NULL)
- `updated_at` (DATETIME, NOT NULL)

### 3.3 `employees`
Configurable AI employees / agents (brief §6.1).
- `id` (TEXT, PK): UUIDv4 primary key.
- `company_id` (TEXT, FK -> companies.id, NOT NULL)
- `department_id` (TEXT, FK -> departments.id): Assigned department.
- `reporting_manager_id` (TEXT, FK -> employees.id): Optional manager (cycle-checked).
- `display_name` (TEXT, NOT NULL): Agent name.
- `avatar` (TEXT): Optional avatar asset.
- `job_title` (TEXT, NOT NULL): Descriptive title (does not grant permissions — SEC-015).
- `role_description` (TEXT): Detailed purpose.
- `system_instructions` (TEXT): Core operating policy / system prompt.
- `autonomy_mode` (TEXT, NOT NULL): `manual`, `semi_autonomous`, or `autonomous`.
- `budget_limit` (REAL): Cost limit in USD or token credits.
- `current_status` (TEXT, NOT NULL): `idle`, `working`, `waiting_approval`, `waiting_input`, `blocked`, `paused`, `offline`.
- `created_at` (DATETIME, NOT NULL)
- `updated_at` (DATETIME, NOT NULL)

### 3.4 `reporting_edges`
Tracks reporting lines for graph validation and quick ancestry lookups.
- `id` (TEXT, PK)
- `company_id` (TEXT, FK -> companies.id, NOT NULL)
- `manager_id` (TEXT, FK -> employees.id, NOT NULL)
- `subordinate_id` (TEXT, FK -> employees.id, NOT NULL)

### 3.5 `users` & `company_memberships`
Human user accounts and RBAC relationships (COL-010).
- **`users`**:
  - `id` (TEXT, PK)
  - `username` (TEXT, UNIQUE, NOT NULL)
  - `email` (TEXT, UNIQUE, NOT NULL)
  - `password_hash` (TEXT, NOT NULL)
  - `created_at` (DATETIME, NOT NULL)
- **`company_memberships`**:
  - `id` (TEXT, PK)
  - `user_id` (TEXT, FK -> users.id, NOT NULL)
  - `company_id` (TEXT, FK -> companies.id, NOT NULL)
  - `role` (TEXT, NOT NULL): `owner`, `administrator`, `manager`, `member`, `viewer`.
  - `joined_at` (DATETIME, NOT NULL)

### 3.6 `provider_connections`
External or local AI provider connection configurations (PROV-020).
- `id` (TEXT, PK)
- `company_id` (TEXT, FK -> companies.id, NOT NULL)
- `adapter_type` (TEXT, NOT NULL): e.g., `openai_compatible`, `anthropic_native`, `ollama_local`, `freellmapi_gateway`.
- `display_name` (TEXT, NOT NULL)
- `base_url` (TEXT): Endpoint URL where applicable.
- `auth_method` (TEXT, NOT NULL): `api_key`, `oauth`, `none`.
- `secret_ref` (TEXT): Reference key to secure storage (never plaintext key).
- `status` (TEXT, NOT NULL): `active`, `error`, `untested`, `disabled`.
- `health_check_at` (DATETIME)
- `created_at` (DATETIME, NOT NULL)

### 3.7 `models`
Unified model catalog entries (PROV-030).
- `id` (TEXT, PK)
- `provider_connection_id` (TEXT, FK -> provider_connections.id, NOT NULL)
- `provider_model_id` (TEXT, NOT NULL): Exact model ID from provider (disamiguated per connection — PROV-032).
- `display_name` (TEXT, NOT NULL)
- `capabilities_json` (TEXT, NOT NULL): JSON object describing verified features (vision, tools, streaming, context window).
- `provenance` (TEXT, NOT NULL): `verified`, `adapter_known`, `unverified_manual`.
- `is_active` (BOOLEAN, NOT NULL DEFAULT 1)
- `discovered_at` (DATETIME, NOT NULL)

### 3.8 `employee_models`
Mapping of employees to primary and fallback models (PROV-050).
- `id` (TEXT, PK)
- `employee_id` (TEXT, FK -> employees.id, UNIQUE, NOT NULL)
- `primary_model_id` (TEXT, FK -> models.id, NOT NULL)
- `fallback_model_id` (TEXT, FK -> models.id)
- `routing_policy_json` (TEXT): Task-type specific routing rules.

### 3.9 `tools` & `tool_grants`
Tool registry and permissions (TOOL-010, TOOL-020).
- **`tools`**:
  - `id` (TEXT, PK)
  - `tool_id` (TEXT, UNIQUE, NOT NULL): Stable identifier (e.g. `filesystem_read`, `mcp_sql_query`).
  - `version` (TEXT, NOT NULL)
  - `name` (TEXT, NOT NULL)
  - `description` (TEXT, NOT NULL)
  - `input_schema_json` (TEXT, NOT NULL)
  - `output_schema_json` (TEXT)
  - `execution_adapter` (TEXT, NOT NULL)
  - `risk_class` (TEXT, NOT NULL): `low`, `medium`, `high`.
  - `timeout_sec` (INTEGER, NOT NULL DEFAULT 60)
- **`tool_grants`**:
  - `id` (TEXT, PK)
  - `employee_id` (TEXT, FK -> employees.id, NOT NULL)
  - `tool_id` (TEXT, FK -> tools.id, NOT NULL)
  - `permissions_json` (TEXT): Granular execution parameters/scopes.
  - `enabled` (BOOLEAN, NOT NULL DEFAULT 1)

### 3.10 `projects` & `tasks`
First-class task and project management subsystem (TASK-010).
- **`projects`**:
  - `id` (TEXT, PK)
  - `company_id` (TEXT, FK -> companies.id, NOT NULL)
  - `name` (TEXT, NOT NULL)
  - `description` (TEXT)
  - `status` (TEXT, NOT NULL): `active`, `completed`, `archived`.
- **`tasks`**:
  - `id` (TEXT, PK)
  - `company_id` (TEXT, FK -> companies.id, NOT NULL)
  - `project_id` (TEXT, FK -> projects.id)
  - `parent_task_id` (TEXT, FK -> tasks.id)
  - `title` (TEXT, NOT NULL)
  - `description` (TEXT)
  - `priority` (TEXT, NOT NULL): `low`, `medium`, `high`, `urgent`.
  - `owner_employee_id` (TEXT, FK -> employees.id)
  - `status` (TEXT, NOT NULL): `Draft`, `Queued`, `Running`, `Waiting for Approval`, `Waiting for Input`, `Blocked`, `Completed`, `Failed`, `Cancelled` (strict vocabulary).
  - `deadline` (DATETIME)
  - `result_json` (TEXT)
  - `created_at` (DATETIME, NOT NULL)
  - `updated_at` (DATETIME, NOT NULL)

### 3.11 `memory_entries`
Scoped and access-controlled memory subsystem (MEM-001).
- `id` (TEXT, PK)
- `company_id` (TEXT, FK -> companies.id, NOT NULL)
- `scope_type` (TEXT, NOT NULL): `employee`, `task`, `department`, `company`, `user`.
- `scope_id` (TEXT, NOT NULL): ID of the entity owning this memory.
- `content` (TEXT, NOT NULL)
- `access_policy_json` (TEXT, NOT NULL)
- `updated_at` (DATETIME, NOT NULL)

### 3.12 `office_layouts` & `workspace_assignments`
Canonical office layout data shared by 2D and 3D views (OFF-020).
- **`office_layouts`**:
  - `id` (TEXT, PK)
  - `company_id` (TEXT, FK -> companies.id, NOT NULL)
  - `layout_version` (INTEGER, NOT NULL)
  - `name` (TEXT, NOT NULL)
  - `data_json` (TEXT, NOT NULL): Rooms, walls, furniture layout definitions.
  - `is_active` (BOOLEAN, NOT NULL DEFAULT 1)
  - `updated_at` (DATETIME, NOT NULL)
- **`workspace_assignments`**:
  - `id` (TEXT, PK)
  - `company_id` (TEXT, FK -> companies.id, NOT NULL)
  - `employee_id` (TEXT, FK -> employees.id, UNIQUE, NOT NULL)
  - `desk_id` (TEXT, NOT NULL)
  - `room_id` (TEXT, NOT NULL)
  - `coordinates_json` (TEXT, NOT NULL)

### 3.13 `audit_events`
Immutable trace events for security and compliance (SEC-050).
- `id` (TEXT, PK)
- `company_id` (TEXT, FK -> companies.id, NOT NULL)
- `trace_id` (TEXT, NOT NULL)
- `actor_type` (TEXT, NOT NULL): `user`, `employee`, `system`.
- `actor_id` (TEXT, NOT NULL)
- `action` (TEXT, NOT NULL)
- `target_type` (TEXT, NOT NULL)
- `target_id` (TEXT)
- `details_json` (TEXT)
- `created_at` (DATETIME, NOT NULL)

---

## 4. Key Indexes & Performance Constraints

- `idx_employees_company` on `employees(company_id)`
- `idx_tasks_status` on `tasks(company_id, status)`
- `idx_tasks_owner` on `tasks(owner_employee_id)`
- `idx_audit_trace` on `audit_events(company_id, trace_id)`
- `idx_memory_scope` on `memory_entries(company_id, scope_type, scope_id)`
- `idx_models_connection` on `models(provider_connection_id)`
