# NEXUS AI — Universal Provider & Model System

> **Historical design specification (2026-12-17).** Phases 0–8 and later
> upgrades are implemented; for current status see the root `README.md`
> and `CHANGELOG.md`. Where this document and the code disagree, the code wins.


**Status:** Draft (Mode B — awaiting Mode C consistency validation)  
**Last substantive update:** 2026-12-17  
**Source of truth:** `NEXUS_AI_MASTER_BRIEF.md` (master brief, not in public repo), [`PRODUCT_SPEC.md`](PRODUCT_SPEC.md), [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md).

---

## 1. Architectural Principles

1. **Provider Independence (PROV-001):** AI providers and models are modular adapter implementations and catalog entries, not hardcoded assumptions in the agent runtime or UI.
2. **Normalized Metadata:** Discovered models are normalized into a unified schema while retaining the exact provider-specific model identifier and connection identity (PROV-032).
3. **Honest Capability Reporting (PROV-040):** Capabilities (vision, tools, streaming, context window) are recorded with provenances (`verified`, `adapter_known`, `unknown`). Unsupported features are never implied available.
4. **Local Gateway Support:** OpenAI-compatible local gateways (such as FreeLLMAPI, vLLM, or Ollama) are treated as first-class connection types.

---

## 2. Provider Adapter Architecture

```mermaid
classDiagram
    class ProviderAdapter {
        <<interface>>
        +validate_connection(config) ConnectionStatus
        +discover_models(config) List[ModelMetadata]
        +create_client(config) ProviderClient
    }

    class OpenAICompatibleAdapter {
        +Base URL, Auth Header
    }
    class AnthropicNativeAdapter {
        +API Key / Auth Token
    }
    class FreeLLMAPIGatewayAdapter {
        +Local Gateway Endpoint
    }
    class OllamaLocalAdapter {
        +Localhost Endpoint
    }

    ProviderAdapter <|-- OpenAICompatibleAdapter
    ProviderAdapter <|-- AnthropicNativeAdapter
    ProviderAdapter <|-- FreeLLMAPIGatewayAdapter
    ProviderAdapter <|-- OllamaLocalAdapter
```

The Provider Layer exposes a uniform internal interface (`ProviderAdapter`) to the agent runtime. New adapters can be added without modifying agent execution logic.

---

## 3. Connection Lifecycle & Management

```mermaid
sequenceDiagram
    participant U as User
    participant API as API Service
    participant Prov as Provider Layer
    participant Ext as External/Local Endpoint
    participant DB as Database

    U->>API: Add connection (type, base URL, auth)
    API->>DB: Store connection record + secret ref (SEC-005)
    API->>Prov: Request connection validation
    Prov->>Ext: Safe ping / auth test
    Ext-->>Prov: OK / Auth status
    alt Supports Discovery
        Prov->>Ext: Fetch model list
        Ext-->>Prov: Raw model items
        Prov->>Prov: Normalize metadata
    else No Discovery Endpoint
        Note over Prov: Fallback to manual registration (PROV-035)
    end
    Prov->>DB: Save catalog entries (provenance tracked)
    DB-->>API: Connection ready
    API-->>U: Connection established & models cataloged
```

### 3.1 First-Class Example: FreeLLMAPI / OpenAI-Compatible Local Gateway
To support local development and cost-effective routing without real cloud API keys:
- **Adapter Type:** `openai_compatible` or `freellmapi_gateway`.
- **Configuration:** Base URL (e.g., `http://localhost:8000/v1`), optional bearer token (or dummy key for local gateways), and timeout parameters.
- **Secret Handling:** Even local gateways use the secure reference store (`secret_ref`), preventing raw tokens from leaking into application logs.

---

## 4. Model Discovery & Unified Catalog

When a connection is added or refreshed:
1. **Endpoint Validation:** Credentials and endpoints are validated safely.
2. **Model Listing:** If the adapter supports discovery, models are queried. If not, manual model registration is permitted as a fallback, flagged as `unverified_manual` (PROV-035).
3. **Collision Disambiguation:** Models with identical names across different providers are distinguished by combining `provider_connection_id` and `provider_model_id` (PROV-032).
4. **Capability Provenance:** Capabilities are tagged as `verified` (tested successfully), `adapter_known` (declared by adapter spec), or `unknown` (untested).

---

## 5. Per-Employee Model Assignment & Fallback Routing

Each employee is configured with:
- **Primary Model:** Selected from the unified catalog via search/filter UI (never manual text entry in normal use — PROV-060).
- **Optional Fallback Model:** Automatically invoked if the primary model encounters rate limits, timeouts, or unrecoverable provider outages (REL-002).
- **Task-Specific Routing Policy:** Optional rules routing specific task categories (e.g., code generation vs. summarization) to specialized models.
- **Provider Layer Agnosticism:** The routing engine dispatches requests through whichever adapter owns the selected model.
