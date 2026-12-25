"""OpenAI-compatible adapter for provider connections.

Supports OpenAI-compatible APIs (OpenAI, Azure OpenAI, Ollama, vLLM, FreeLLMAPI, etc.)
"""

from dataclasses import dataclass
from enum import Enum

import httpx
from pydantic import BaseModel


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


class OpenAIConfig(BaseModel):
    base_url: str
    secret_ref: str | None = None
    timeout: float = 120.0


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
            trust_env=False,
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
            data = response.json()

            models = []
            for item in data.get("data", []):
                model_id = item.get("id", "")
                models.append(
                    ModelInfo(
                        id=model_id,
                        display_name=model_id,
                        provider_model_id=model_id,
                        capabilities=self._infer_capabilities(model_id, item),
                    )
                )
            return models
        except httpx.HTTPError as e:
            # Covers HTTP status, connect, timeout and TLS errors alike;
            # callers only handle ProviderError.
            raise ProviderError(f"Failed to probe models: {e}") from e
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

            data = response.json()
            usage_data = data.get("usage", {})
            return ChatCompletion(
                id=data.get("id", ""),
                object=data.get("object", "chat.completion"),
                created=data.get("created", 0),
                model=data.get("model", ""),
                choices=data.get("choices", []),
                usage=usage_data,
            )
        except httpx.HTTPError as e:
            raise ProviderError(f"Chat completion failed: {e}") from e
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

            data = response.json()
            usage_data = data.get("usage", {})
            return ChatCompletion(
                id=data.get("id", ""),
                object=data.get("object", "chat.completion"),
                created=data.get("created", 0),
                model=data.get("model", ""),
                choices=data.get("choices", []),
                usage=usage_data,
            )
        except httpx.HTTPError as e:
            raise ProviderError(f"Chat completion failed: {e}") from e
        except ValueError as e:
            raise ProviderError(f"Provider returned invalid JSON: {e}") from e
        finally:
            await self.close()

    def extract_text_from_completion(self, completion: ChatCompletion) -> str:
        """Extract the text content from a chat completion response."""
        if not completion.choices:
            return ""

        choice = completion.choices[0]
        if "message" in choice:
            return choice["message"].get("content", "")
        elif "text" in choice:
            return choice["text"]

        return ""


class ProviderError(Exception):
    """Raised when a provider operation fails."""

    pass
