"""Claude model pricing (USD per million tokens) and context windows.

Source: https://platform.claude.com/docs/en/about-claude/pricing, read on 2026-12-25.
Claude Code records token counts, not dollars: every amount here is an estimate at API list prices.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

# Multipliers of the base input price, the same for every model.
CACHE_WRITE_5M = 1.25
CACHE_WRITE_1H = 2.0
# Fast mode doubles every price on the models that offer it.
FAST_MODE = 2.0
FAST_MODELS = {"opus-5.6", "opus-5.5", "opus-5", "fable-5.2", "mythos-5.2"}
# US-only inference (`inference_geo: "us"`).
US_ONLY = 1.1
WEB_SEARCH_USD = 10 / 1000

M = 1_000_000


@dataclass(frozen=True)
class Rates:
    input_per_mtok: float
    output_per_mtok: float
    cache_read_per_mtok: float
    context_window: int = M

    @property
    def cache_write_per_mtok(self) -> float:
        """5-minute cache write, the API default."""
        return self.input_per_mtok * CACHE_WRITE_5M

    @property
    def cache_write_1h_per_mtok(self) -> float:
        return self.input_per_mtok * CACHE_WRITE_1H

    def times(self, factor: float) -> Rates:
        return replace(
            self,
            input_per_mtok=self.input_per_mtok * factor,
            output_per_mtok=self.output_per_mtok * factor,
            cache_read_per_mtok=self.cache_read_per_mtok * factor,
        )


# Newest first inside a family: an unknown version is priced like the first entry of its family.
RATES: dict[str, Rates] = {
    "opus-5.6": Rates(4, 20, 0.20),
    "opus-5.5": Rates(4, 20, 0.20),
    "opus-5": Rates(5, 25, 0.50),
    "opus-4.8": Rates(5, 25, 0.50),
    "opus-4.7": Rates(5, 25, 0.50),
    "opus-4.6": Rates(5, 25, 0.50),
    "opus-4.5": Rates(5, 25, 0.50, 200_000),
    "opus-4.1": Rates(15, 75, 1.50, 200_000),
    "opus-4": Rates(15, 75, 1.50, 200_000),
    "sonnet-5.6": Rates(2, 10, 0.10),
    "sonnet-5.5": Rates(2, 10, 0.10),
    "sonnet-5": Rates(2, 10, 0.20),
    "sonnet-4.6": Rates(3, 15, 0.30),
    "sonnet-4.5": Rates(3, 15, 0.30, 200_000),
    "sonnet-4": Rates(3, 15, 0.30, 200_000),
    "haiku-5.5": Rates(0.10, 0.50, 0.01),
    "haiku-4.5": Rates(1, 5, 0.10, 200_000),
    "fable-5.2": Rates(8, 40, 0.20),
    "fable-5.1": Rates(10, 50, 0.25),
    "fable-5": Rates(10, 50, 1.00),
    "mythos-5.2": Rates(8, 40, 0.20),
    "mythos-5.1": Rates(10, 50, 0.25),
    "mythos-5": Rates(10, 50, 1.00),
}
DEFAULT_MODEL = "opus-5.6"

# A Claude Haiku 5.5 request whose whole prompt is longer than this pays five times more.
LONG_PROMPT = {"haiku-5.5": (100_000, 5.0)}

_NAME = re.compile(r"(opus|sonnet|haiku|fable|mythos)(?:-(\d{1,2})(?:[-.](\d{1,2}))?)?(?![\d])")


def model_key(model: str) -> tuple[str, bool]:
    """Map a model id to a key of `RATES`; the flag is False when the price had to be guessed.

    Accepts API ids, dated snapshots, cloud prefixes (`us.anthropic.…`) and suffixes such as `[1m]`.
    """
    m = _NAME.search((model or "").lower())
    if not m:
        return DEFAULT_MODEL, False
    family, major, minor = m.groups()
    if major:
        for key in ([f"{family}-{major}.{minor}"] if minor else [f"{family}-{major}"]):
            if key in RATES:
                return key, True
    return next(k for k in RATES if k.startswith(family)), False


def price_for(model: str) -> Rates:
    return RATES[model_key(model)[0]]


def is_known(model: str) -> bool:
    return model_key(model)[1]


def context_window(model: str, used: int = 0) -> int:
    """Context window of a model. Some 200k models also exist with a 1M window: usage above 200k tells them apart."""
    window = price_for(model).context_window
    return M if "[1m]" in (model or "").lower() or used > window else window


@dataclass(frozen=True)
class Cost:
    """Dollars of one or more requests, by category."""

    input: float = 0.0
    output: float = 0.0
    cache_write: float = 0.0
    cache_read: float = 0.0
    web_search: float = 0.0

    @property
    def total(self) -> float:
        return self.input + self.output + self.cache_write + self.cache_read + self.web_search

    def __add__(self, other: Cost) -> Cost:
        return Cost(*(getattr(self, f) + getattr(other, f) for f in self.__dataclass_fields__))

    def as_dict(self) -> dict[str, float]:
        return {f: getattr(self, f) for f in self.__dataclass_fields__}


def cost_of(
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_creation_tokens: int = 0,
    cache_read_tokens: int = 0,
    cache_creation_1h_tokens: int = 0,
    web_searches: int = 0,
    fast: bool = False,
    us_only: bool = False,
) -> Cost:
    """Price one request. `cache_creation_1h_tokens` is the part of `cache_creation_tokens` kept for one hour."""
    key, _ = model_key(model)
    r = RATES[key]
    limit, factor = LONG_PROMPT.get(key, (0, 1.0))
    if limit and input_tokens + cache_creation_tokens + cache_read_tokens > limit:
        r = r.times(factor)
    if fast and key in FAST_MODELS:
        r = r.times(FAST_MODE)
    if us_only:
        r = r.times(US_ONLY)
    long_lived = min(cache_creation_1h_tokens, cache_creation_tokens)
    return Cost(
        input=input_tokens / M * r.input_per_mtok,
        output=output_tokens / M * r.output_per_mtok,
        cache_write=(cache_creation_tokens - long_lived) / M * r.cache_write_per_mtok
        + long_lived / M * r.cache_write_1h_per_mtok,
        cache_read=cache_read_tokens / M * r.cache_read_per_mtok,
        web_search=web_searches * WEB_SEARCH_USD,
    )


def estimate_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_creation_tokens: int,
    cache_read_tokens: int,
) -> float:
    return cost_of(model, input_tokens, output_tokens, cache_creation_tokens, cache_read_tokens).total
