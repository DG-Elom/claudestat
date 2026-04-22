"""Claude model pricing (USD per million tokens)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rates:
    input_per_mtok: float
    output_per_mtok: float
    cache_write_per_mtok: float
    cache_read_per_mtok: float


# Public Anthropic pricing as of 2026-04.
# Opus 4.x family: input $15/MTok, output $75/MTok,
# cache write $18.75/MTok (1.25x input), cache read $1.50/MTok (0.1x input).
OPUS_RATES = Rates(
    input_per_mtok=15.0,
    output_per_mtok=75.0,
    cache_write_per_mtok=18.75,
    cache_read_per_mtok=1.50,
)

SONNET_RATES = Rates(
    input_per_mtok=3.0,
    output_per_mtok=15.0,
    cache_write_per_mtok=3.75,
    cache_read_per_mtok=0.30,
)

HAIKU_RATES = Rates(
    input_per_mtok=1.0,
    output_per_mtok=5.0,
    cache_write_per_mtok=1.25,
    cache_read_per_mtok=0.10,
)


def price_for(model: str) -> Rates:
    m = (model or "").lower()
    if "haiku" in m:
        return HAIKU_RATES
    if "sonnet" in m:
        return SONNET_RATES
    return OPUS_RATES


def estimate_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_creation_tokens: int,
    cache_read_tokens: int,
) -> float:
    r = price_for(model)
    return (
        input_tokens / 1_000_000 * r.input_per_mtok
        + output_tokens / 1_000_000 * r.output_per_mtok
        + cache_creation_tokens / 1_000_000 * r.cache_write_per_mtok
        + cache_read_tokens / 1_000_000 * r.cache_read_per_mtok
    )
