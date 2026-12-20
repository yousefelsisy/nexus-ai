# Testing Strategy & Quality Gates (`docs/TESTING.md`)

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


- **Status:** Reviewed
- **Date of Last Update:** 2026-12-17
- **Authoritative Subsystem:** Quality Assurance & Testing (`TEST-`)

---

## 1. Overview & Objectives

This document defines the test strategy, quality gates, automated test suites, manual verification protocols, and low-resource development constraints for **NEXUS AI**. 

Because NEXUS AI is a local-first platform operating on modest hardware (e.g., Intel i3-3220, 8GB RAM), the test architecture must be lightweight, fast, and capable of executing without heavy container orchestration or local LLM downloads.

---

## 2. Test Strategy & Levels

Testing is structured into five distinct levels:

```
┌─────────────────────────────────────────────────────────────┐
│ E2E / Acceptance Tests (Playwright / Cypress)               │
├─────────────────────────────────────────────────────────────┤
│ Integration Tests (API + DB + Provider Mocks)               │
├─────────────────────────────────────────────────────────────┤
│ Component & State Tests (Frontend UI & Store)               │
├─────────────────────────────────────────────────────────────┤
│ Unit Tests (Domain Logic, Adapters, State Machines)         │
├─────────────────────────────────────────────────────────────┤
│ Static Analysis & Type Checking (TypeScript, Python Pyright)│
└─────────────────────────────────────────────────────────────┘
```

1. **Static Analysis & Type Checking (`TEST-001`):**
   - Python backend: `pyright` or `mypy`, `ruff` for linting and formatting.
   - TypeScript frontend: `tsc --noEmit`, `eslint`, `prettier`.
2. **Unit Testing (`TEST-002`):**
   - Python backend: `pytest` for core domain logic, database repository tests, provider adapter parsing, and agent lifecycle state transitions.
   - Frontend: `vitest` / `jest` for utility functions, hooks, and state reducers.
3. **Integration Testing (`TEST-003`):**
   - API integration tests using FastAPI `TestClient` against an in-memory or temporary file SQLite database.
   - Provider adapter integration tests using recorded HTTP cassettes (`pytest-vcr` or similar) to ensure zero live API spend or network dependency during routine test runs.
4. **End-to-End & Acceptance Testing (`TEST-004`):**
   - Headless browser testing (Playwright) covering core user journeys: company creation, employee spawning, model assignment, task dispatch, and office view rendering.
5. **Security & Sandbox Testing (`TEST-005`):**
   - Validation of tool permission enforcement, path traversal defenses in file operations, and code execution sandbox container isolation.

---

## 3. Quality Gates

Before any code can be merged or tagged for release, it must pass the following automated quality gates:

| Gate ID | Gate Name | Tool / Metric | Threshold |
|---|---|---|---|
| `GATE-01` | Static Type Check | `pyright` / `tsc` | 0 errors or warnings |
| `GATE-02` | Lint & Formatting | `ruff` / `eslint` | 0 lint violations |
| `GATE-03` | Unit Test Pass Rate | `pytest` / `vitest` | 100% passing |
| `GATE-04` | Test Coverage | `pytest-cov` / Vitest coverage | Minimum 80% line coverage on core backend logic |
| `GATE-05` | Low-Resource Benchmark | CI runner time check | Full unit + integration test suite completes in under 3 minutes on 2-core runner |

---

## 4. Test Cases Mapped to Subsystem Requirement IDs

Every major requirement ID prefix is mapped to test verification criteria:

| Subsystem / Requirement ID | Test Focus | Verification Method |
|---|---|---|
| `PROD-001` to `PROD-010` (Product Core) | Multi-company isolation, local-first startup | Integration test verifying tenant data separation in SQLite |
| `ORG-001` to `ORG-015` (Organization & Depts) | Department hierarchy, prevention of cycles | Unit test on org-chart graph validation logic |
| `AGENT-001` to `AGENT-020` (Agent Engine) | Task lifecycle state machine, retries, recovery | Unit & integration tests on agent execution state transitions |
| `PROV-001` to `PROV-015` (Provider Registry) | Adapter abstraction, model discovery, fallbacks | Integration tests with mocked and recorded provider responses |
| `TOOL-001` to `PROV-015` (Capabilities & Tools) | Tool permission enforcement, strict schemas | Unit tests on permission checks and strict Zod/Pydantic validation |
| `TASK-001` to `TASK-020` (Tasks & Workflows) | Task queues, concurrency limits, approval gates | Integration test simulating human-in-the-loop approval pause |
| `MEM-001` to `MEM-015` (Memory & Knowledge) | Scoped memory access, cross-company isolation | Unit test verifying company A cannot read company B memory |
| `OFF-001` to `OFF-015` (Virtual Office) | 2D/3D state synchronization from shared layout data | Component test verifying office store updates reflect in 2D grid |
| `COL-001` to `COL-015` (Collaboration) | RBAC permissions, invitation lifecycle, local host | API integration test verifying Viewer cannot modify agent config |
| `SEC-001` to `SEC-020` (Security & Sandbox) | Secret masking, sandboxed execution limits | Security test verifying API keys never appear in error logs |
| `API-001` to `API-015` (API Contracts) | FastAPI endpoint contracts, WebSocket event streams | Contract tests verifying OpenAPI schema stability and WebSocket events |
| `UI-001` to `TEST-015` (UI/UX & Testing) | Accessibility, responsive layouts, empty states | Playwright E2E tests for golden path user journeys |

---

## 5. Low-Resource CI Considerations

To accommodate development on resource-constrained hardware (e.g., i3-3220, 8GB RAM):

1. **No Heavy Docker Services in Unit CI (`TEST-010`):**
   - SQLite is file-based or in-memory (`:memory:`); no PostgreSQL container is required for standard unit/integration tests.
2. **Recorded Provider HTTP Cassettes (`TEST-011`):**
   - All tests interacting with LLM providers use VCR cassettes (`pytest-vcr` / Nock) to prevent accidental API credit burn, network latency, or rate-limit failures during CI.
3. **Optimized Concurrency (`TEST-012`):**
   - Test runners (`pytest -n auto`) default to core count minus one to prevent starving the developer's desktop during local test runs.
4. **Selective E2E Execution (`TEST-013`):**
   - Playwright E2E tests run headless and are separated from unit tests so developers can run fast unit feedback loops without launching browser instances.

---

## 6. Acceptance Criteria Framework

Every implemented feature must satisfy:
- **Functional correctness:** Matches specification in corresponding `docs/` subsystem file.
- **Error resilience:** Graceful handling of network loss, invalid input, and provider timeouts.
- **Security compliance:** Backend permission checks verified by test assertions.
- **Documentation update:** Relevant `docs/` and `memory/IMPLEMENTATION_STATUS.md` updated in the same commit.
