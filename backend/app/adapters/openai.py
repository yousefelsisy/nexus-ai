"""OpenAI-compatible adapter for provider connections.

Supports OpenAI-compatible APIs (OpenAI, Azure OpenAI, Ollama, vLLM, FreeLLMAPI, etc.)
"""

from dataclasses import dataclass
from enum import Enum

import httpx
from pydantic import BaseModel

from app.netenv import proxy_kwargs
from app.text_validation import redact_secret


class ProviderStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ERROR = "error"
    UNTESTED = "untested"
    DISABLED = "disabled"


@dataclass
class ModelInfo:
    id: str
    display_name: str
    provider_model_id: str
    capabilities: dict


@dataclass
class ChatCompletion:
    id: str
    object: str
    created: int
    model: str
    choices: list
    usage: dict | None = None


@dataclass
class CompletionUsage:
    """Usage information from a chat completion response."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    prompt_cost_usd: float = 0.0
    completion_cost_usd: float = 0.0
    total_cost_usd: float = 0.0


# Provider payloads are untrusted: a broken/hostile endpoint can
# return megabytes of "completion" that then get stored verbatim as
# a task result / chat message and re-served on every list call.
# max_tokens is 4000, so a legitimate reply is far below these caps.
MAX_PROVIDER_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_COMPLETION_TEXT_CHARS = 200_000
MAX_PROBE_MODELS = 1000


def _check_response_size(response: httpx.Response, action: str) -> None:
    if len(response.content) > MAX_PROVIDER_RESPONSE_BYTES:
        raise ProviderError(f"{action} failed: provider response too large")


class OpenAIConfig(BaseModel):
    base_url: str
    secret_ref: str | None = None
    timeout: float = 120.0


def _status_error(action: str, e: httpx.HTTPStatusError, secret: str | None = None) -> "ProviderError":
    detail = ""
    try:
        body = e.response.json()
        err = body.get("error") if isinstance(body, dict) else None
        msg = err.get("message") if isinstance(err, dict) else err
        if isinstance(msg, str) and msg.strip():
            detail = f": {redact_secret(msg.strip(), secret)[:200]}"
    except ValueError:
        pass
    return ProviderError(f"{action} failed: HTTP {e.response.status_code}{detail}")


def _raise_if_error_payload(data: dict, secret: str | None = None) -> None:
    """Some OpenAI-compatible gateways return HTTP 200 with an
    {"error": {...}} body (quota, model not found). That used to
    become choices=[] and the task failed with the misleading
    "Provider returned no choices", losing the real message
    (mega sweep 2026-12-31, cycle C)."""
    err = data.get("error")
    if not err:
        return
    if data.get("choices"):
        return  # a real completion that also carries a warning
    msg = err.get("message") if isinstance(err, dict) else err
    detail = ""
    if isinstance(msg, str) and msg.strip():
        detail = f": {redact_secret(msg.strip(), secret)[:200]}"
    raise ProviderError(f"Chat completion failed: provider error{detail}")


class OpenAIAdapter:
    def __init__(self, config: OpenAIConfig):
        self.config = config
        self._client: httpx.AsyncClient | None = None

    async def get_client(self, secret_value: str | None = None) -> httpx.AsyncClient:
        headers = {}
        if secret_value:
            headers["Authorization"] = f"Bearer {secret_value}"

        self._client = httpx.AsyncClient(
            base_url=(
                self.config.base_url.rstrip("/")
                if self.config.base_url.rstrip("/").endswith("/v1")
                else self.config.base_url.rstrip("/") + "/v1"
            ),
            timeout=self.config.timeout,
            headers=headers,
            **proxy_kwargs(self.config.base_url),
        )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def probe_models(self, secret_value: str | None = None) -> list[ModelInfo]:
        """Probe the provider for available models."""
        client = await self.get_client(secret_value)

        try:
            response = await client.get("/models")
            response.raise_for_status()
            _check_response_size(response, "Probe models")
            data = response.json()

            items = data.get("data", []) if isinstance(data, dict) else None
            if not isinstance(items, list):
                raise ProviderError("Provider returned an unexpected /models payload")
            models = []
            seen: set[str] = set()
            for item in items[:MAX_PROBE_MODELS]:
                if not isinstance(item, dict):
                    continue
                model_id = item.get("id", "")
                # Skip ids that can never be assigned to an employee
                # (provider_model_id is capped at 255 chars) and exact
                # duplicates a misbehaving provider repeats.
                if (
                    not isinstance(model_id, str)
                    or not model_id
                    or len(model_id) > 255
                    or model_id in seen
                ):
                    continue
                seen.add(model_id)
                models.append(
                    ModelInfo(
                        id=model_id,
                        display_name=model_id,
                        provider_model_id=model_id,
                        capabilities=self._infer_capabilities(model_id, item),
                    )
                )
            return models
        except httpx.HTTPStatusError as e:
            raise _status_error("Probe models", e, secret_value) from e
        except httpx.HTTPError as e:
            # Covers connect, timeout and TLS errors alike;
            # callers only handle ProviderError.
            raise ProviderError(f"Failed to probe models: {redact_secret(str(e), secret_value)}") from e
        except ValueError as e:
            raise ProviderError(f"Provider returned invalid JSON: {e}") from e
        finally:
            await self.close()

    def _infer_capabilities(self, model_id: str, model_data: dict) -> dict:
        """Infer capabilities from model metadata."""
        capabilities = {
            "text": True,
            "vision": False,
            "tools": False,
            "streaming": True,
        }

        id_lower = model_id.lower()

        if "gpt-4" in id_lower or "gpt-3.5-turbo" in id_lower:
            capabilities["vision"] = True
            capabilities["tools"] = True

        if "claude" in id_lower:
            capabilities["tools"] = True

        if "llama" in id_lower or "vicuna" in id_lower:
            capabilities["text"] = True
            capabilities["streaming"] = True

        return capabilities

    async def chat_completion(
        self,
        system_prompt: str,
        user_prompt: str,
        secret_value: str | None = None,
        model: str = "gpt-3.5-turbo",
    ) -> ChatCompletion:
        """Make a chat completion request."""
        client = await self.get_client(secret_value)

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        try:
            response = await client.post(
                "/chat/completions",
                json={
                    "model": model,
                    "messages": messages,
                    "temperature": 0.7,
                    "max_tokens": 4000,
                },
            )
            response.raise_for_status()
            _check_response_size(response, "Chat completion")

            data = response.json()
            if not isinstance(data, dict):
                raise ProviderError("Provider returned an unexpected chat payload")
            _raise_if_error_payload(data, secret_value)
            usage_data = data.get("usage", {})
            return ChatCompletion(
                id=data.get("id") if isinstance(data.get("id"), str) else "",
                object=data.get("object") if isinstance(data.get("object"), str) else "chat.completion",
                created=data.get("created") if isinstance(data.get("created"), int) else 0,
                model=data.get("model") if isinstance(data.get("model"), str) else "",
                choices=data.get("choices") if isinstance(data.get("choices"), list) else [],
                usage=usage_data if isinstance(usage_data, dict) else {},
            )
        except httpx.HTTPStatusError as e:
            raise _status_error("Chat completion", e, secret_value) from e
        except httpx.HTTPError as e:
            raise ProviderError(f"Chat completion failed: {redact_secret(str(e), secret_value)}") from e
        except ValueError as e:
            raise ProviderError(f"Provider returned invalid JSON: {e}") from e
        finally:
            await self.close()

    async def chat_completion_messages(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        secret_value: str | None = None,
        model: str = "gpt-3.5-turbo",
    ) -> ChatCompletion:
        """Make a chat completion request with message dicts and optional tools."""
        client = await self.get_client(secret_value)

        request_body = {
            "model": model,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 4000,
        }
        if tools:
            request_body["tools"] = tools

        try:
            response = await client.post(
                "/chat/completions",
                json=request_body,
            )
            response.raise_for_status()
            _check_response_size(response, "Chat completion")

            data = response.json()
            if not isinstance(data, dict):
                raise ProviderError("Provider returned an unexpected chat payload")
            _raise_if_error_payload(data, secret_value)
            usage_data = data.get("usage", {})
            return ChatCompletion(
                id=data.get("id") if isinstance(data.get("id"), str) else "",
                object=data.get("object") if isinstance(data.get("object"), str) else "chat.completion",
                created=data.get("created") if isinstance(data.get("created"), int) else 0,
                model=data.get("model") if isinstance(data.get("model"), str) else "",
                choices=data.get("choices") if isinstance(data.get("choices"), list) else [],
                usage=usage_data if isinstance(usage_data, dict) else {},
            )
        except httpx.HTTPStatusError as e:
            raise _status_error("Chat completion", e, secret_value) from e
        except httpx.HTTPError as e:
            raise ProviderError(f"Chat completion failed: {redact_secret(str(e), secret_value)}") from e
        except ValueError as e:
            raise ProviderError(f"Provider returned invalid JSON: {e}") from e
        finally:
            await self.close()

    def extract_text_from_completion(self, completion: ChatCompletion) -> str:
        """Extract the text content from a chat completion response."""
        if not completion.choices:
            return ""

        choice = completion.choices[0]
        if not isinstance(choice, dict):
            return ""
        content = None
        if isinstance(choice.get("message"), dict):
            content = choice["message"].get("content")
        elif "text" in choice:
            content = choice["text"]
        if isinstance(content, str):
            return content[:MAX_COMPLETION_TEXT_CHARS]
        if isinstance(content, list):  # content-parts shape
            return "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )[:MAX_COMPLETION_TEXT_CHARS]
        return ""


class ProviderError(Exception):
    """Raised when a provider operation fails."""

    pass
