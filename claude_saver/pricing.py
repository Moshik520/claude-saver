"""Model pricing and token→cost conversion.

Rates are USD per 1M tokens, sourced from the claude-api reference (cached 2026-06).
Cache economics: a cache *read* costs ~0.1x the base input rate; a cache *write*
costs 1.25x for the 5-minute TTL and 2x for the 1-hour TTL.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import TokenUsage

_PER_TOKEN = 1_000_000  # rates are quoted per 1M tokens


@dataclass(frozen=True)
class ModelRates:
    """USD per 1M tokens for one model family."""

    input: float
    output: float

    @property
    def cache_read(self) -> float:
        return self.input * 0.1

    @property
    def cache_write_5m(self) -> float:
        return self.input * 1.25

    @property
    def cache_write_1h(self) -> float:
        return self.input * 2.0


# Keyed by a substring matched against the model id (longest match wins).
_RATES: dict[str, ModelRates] = {
    "claude-fable-5": ModelRates(input=10.0, output=50.0),
    "claude-mythos-5": ModelRates(input=10.0, output=50.0),
    "claude-opus": ModelRates(input=5.0, output=25.0),
    "claude-sonnet": ModelRates(input=3.0, output=15.0),
    "claude-haiku": ModelRates(input=1.0, output=5.0),
}

# Fallback when a model id matches nothing known (use Sonnet-tier as a neutral guess).
_DEFAULT = ModelRates(input=3.0, output=15.0)


def rates_for(model: str | None) -> ModelRates:
    """Resolve a model id (e.g. 'claude-haiku-4-5-20251001') to its rates."""
    if not model:
        return _DEFAULT
    best: ModelRates | None = None
    best_len = -1
    for key, rate in _RATES.items():
        if key in model and len(key) > best_len:
            best, best_len = rate, len(key)
    return best or _DEFAULT


def cost_usd(usage: TokenUsage, model: str | None) -> float:
    """Total USD cost of a turn's usage under the given model's rates."""
    r = rates_for(model)
    # Split cache writes into 5m/1h buckets when the breakdown is available;
    # otherwise charge the whole creation total at the (cheaper) 5m rate.
    creation_5m = usage.ephemeral_5m_input_tokens
    creation_1h = usage.ephemeral_1h_input_tokens
    if creation_5m == 0 and creation_1h == 0:
        creation_5m = usage.cache_creation_input_tokens

    total = (
        usage.input_tokens * r.input
        + usage.output_tokens * r.output
        + usage.cache_read_input_tokens * r.cache_read
        + creation_5m * r.cache_write_5m
        + creation_1h * r.cache_write_1h
    )
    return total / _PER_TOKEN


def input_cost_per_token(model: str | None) -> float:
    """Base (uncached) input $/token — used to value tokens that could have been saved."""
    return rates_for(model).input / _PER_TOKEN
