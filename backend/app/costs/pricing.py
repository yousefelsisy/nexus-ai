"""Pricing data and lookup for AI models.

Provides USD per 1k tokens pricing for known models.
Unknown/free models default to 0.0.
"""

from dataclasses import dataclass


@dataclass
class ModelPricing:
    """Pricing information for a model."""

    model_id: str
    prompt_price_per_1k: float  # USD per 1000 prompt tokens
    completion_price_per_1k: float  # USD per 1000 completion tokens
    provider: str = "openai"  # Provider name for provenance


# Pricing data per 1K tokens in USD
# Source: OpenAI, Anthropic, and open-source model pricing as of Dec 2026
PRICING_DATA: list[ModelPricing] = [
    # OpenAI models
    ModelPricing("gpt-4", 0.03, 0.06, "openai"),
    ModelPricing("gpt-4-0613", 0.03, 0.06, "openai"),
    ModelPricing("gpt-4-turbo", 0.01, 0.03, "openai"),
    ModelPricing("gpt-4-turbo-2024-04-09", 0.01, 0.03, "openai"),
    ModelPricing("gpt-4o", 0.0025, 0.01, "openai"),
    ModelPricing("gpt-4o-mini", 0.000150, 0.0006, "openai"),
    ModelPricing("gpt-3.5-turbo", 0.0005, 0.0015, "openai"),
    ModelPricing("gpt-3.5-turbo-16k", 0.003, 0.004, "openai"),
    # Anthropic models
    ModelPricing("claude-3-opus-20240229", 0.015, 0.075, "anthropic"),
    ModelPricing("claude-3-sonnet-20240229", 0.003, 0.015, "anthropic"),
    ModelPricing("claude-3-haiku-20240307", 0.00025, 0.00125, "anthropic"),
    # Open-source (often free or low cost)
    ModelPricing("llama-3.1-70b", 0.0, 0.0, "ollama"),
    ModelPricing("llama-3.1-8b", 0.0, 0.0, "ollama"),
    ModelPricing("gemma-2-9b", 0.0, 0.0, "ollama"),
    ModelPricing("codeLlama-7b", 0.0, 0.0, "ollama"),
]


def find_pricing_for_model(model_id: str | None) -> ModelPricing | None:
    """Known pricing for a model, or None when pricing is unknown.

    A known free model returns 0.0 prices; an unknown model returns None
    so callers can say "unknown" instead of silently pricing it at $0.
    """
    if not model_id:
        return None
    # Normalize model ID for comparison
    model_lower = model_id.lower()

    # Longest known id that is the model id or a prefix of it at a
    # separator boundary. (Substring matching priced gpt-4o-mini as
    # gpt-4, and any short unknown id contained in a known id matched.)
    best = None
    for pricing in PRICING_DATA:
        pid = pricing.model_id.lower()
        matches = model_lower == pid or (
            model_lower.startswith(pid) and model_lower[len(pid)] in "-_:/"
        )
        if matches and (best is None or len(pid) > len(best.model_id)):
            best = pricing
    return best


def get_pricing_for_model(model_id: str) -> ModelPricing:
    """Get pricing for a model, returning default (0 pricing) for unknown models."""
    return find_pricing_for_model(model_id) or ModelPricing(
        model_id=model_id, prompt_price_per_1k=0.0, completion_price_per_1k=0.0
    )


def get_all_pricing() -> dict[str, ModelPricing]:
    """Get all pricing data as a dictionary keyed by model ID."""
    return {p.model_id: p for p in PRICING_DATA}


class CostCalculator:
    """Calculates costs based on token usage and pricing."""

    @staticmethod
    def calculate_cost(
        prompt_tokens: int,
        completion_tokens: int,
        model_id: str,
    ) -> tuple[int, int, float]:
        """
        Calculate cost for given tokens and model.

        Returns: (prompt_tokens, completion_tokens, total_cost_usd)
        """
        pricing = get_pricing_for_model(model_id)

        prompt_cost = (prompt_tokens / 1000) * pricing.prompt_price_per_1k
        completion_cost = (completion_tokens / 1000) * pricing.completion_price_per_1k
        total_cost = prompt_cost + completion_cost

        return prompt_tokens, completion_tokens, total_cost

    @staticmethod
    def calculate_estimated_cost(
        estimated_prompt_tokens: int,
        estimated_completion_tokens: int,
        model_id: str,
    ) -> tuple[int, int, float, bool]:
        """
        Calculate estimated cost. Returns (prompt, completion, cost, is_estimated).

        Flag indicates whether the cost is estimated (True) or actual (False).
        """
        _, _, cost = CostCalculator.calculate_cost(
            estimated_prompt_tokens,
            estimated_completion_tokens,
            model_id,
        )
        return estimated_prompt_tokens, estimated_completion_tokens, cost, True

    @staticmethod
    def is_model_priced(model_id: str) -> bool:
        """Check if a model has known non-zero pricing."""
        pricing = find_pricing_for_model(model_id)
        return pricing is not None and (
            pricing.prompt_price_per_1k > 0 or pricing.completion_price_per_1k > 0
        )

    @staticmethod
    def has_known_pricing(model_id: str | None) -> bool:
        """True when the pricing table knows this model (free counts)."""
        return find_pricing_for_model(model_id) is not None


class UsageTracker:
    """Track token usage from completion responses."""

    @staticmethod
    def extract_usage_from_completion(completion_data: dict | None) -> tuple[int, int]:
        """
        Extract prompt and completion tokens from OpenAI-style usage data.

        Returns: (prompt_tokens, completion_tokens)
        """
        if not completion_data:
            return 0, 0

        prompt_tokens = completion_data.get("prompt_tokens", 0) or 0
        completion_tokens = completion_data.get("completion_tokens", 0) or 0

        return prompt_tokens, completion_tokens
