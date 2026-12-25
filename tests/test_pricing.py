import pytest

from claudestat.pricing import RATES, context_window, cost_of, estimate_cost, is_known, model_key, price_for

M = 1_000_000


@pytest.mark.parametrize(
    ("model", "rates"),
    [
        # input, 5-minute write, 1-hour write, cache read, output, as published
        ("claude-opus-5-6", (4, 5, 8, 0.20, 20)),
        ("claude-opus-4-7", (5, 6.25, 10, 0.50, 25)),
        ("claude-opus-4-1", (15, 18.75, 30, 1.50, 75)),
        ("claude-sonnet-5-6", (2, 2.50, 4, 0.10, 10)),
        ("claude-sonnet-5", (2, 2.50, 4, 0.20, 10)),
        ("claude-sonnet-4-6", (3, 3.75, 6, 0.30, 15)),
        ("claude-haiku-5-5", (0.10, 0.125, 0.20, 0.01, 0.50)),
        ("claude-haiku-4-5", (1, 1.25, 2, 0.10, 5)),
        ("claude-fable-5-2", (8, 10, 16, 0.20, 40)),
        ("claude-fable-5-1", (10, 12.50, 20, 0.25, 50)),
    ],
)
def test_rates_match_public_pricing(model, rates):
    r = price_for(model)
    got = (
        r.input_per_mtok,
        r.cache_write_per_mtok,
        r.cache_write_1h_per_mtok,
        r.cache_read_per_mtok,
        r.output_per_mtok,
    )
    assert got == pytest.approx(rates)
    assert is_known(model)


@pytest.mark.parametrize(
    ("model", "key"),
    [
        ("claude-opus-4-20250514", "opus-4"),
        ("claude-haiku-4-5-20251001", "haiku-4.5"),
        ("claude-sonnet-4-5-20250929", "sonnet-4.5"),
        ("us.anthropic.claude-opus-4-5-20251101-v1:0", "opus-4.5"),
        ("claude-opus-4-5@20251101", "opus-4.5"),
        ("claude-sonnet-4-5[1m]", "sonnet-4.5"),
        ("claude-opus-5-6[1m]", "opus-5.6"),
    ],
)
def test_model_ids_are_recognised_in_every_form(model, key):
    assert model_key(model) == (key, True)


@pytest.mark.parametrize(
    ("model", "key"),
    [("claude-sonnet-9-1", "sonnet-5.6"), ("claude-mystery-xyz", "opus-5.6"), ("unknown", "opus-5.6"), ("", "opus-5.6")],
)
def test_unknown_model_is_priced_like_the_latest_of_its_family_and_flagged(model, key):
    assert model_key(model) == (key, False)


def test_first_entry_of_each_family_is_its_newest_version():
    newest: dict[str, float] = {}
    for key in RATES:
        family, version = key.split("-")
        assert float(version) <= newest.setdefault(family, float(version))


def test_estimate_cost_sums_all_token_categories():
    # 5 + 25 + 6.25 + 0.50
    assert estimate_cost("claude-opus-4-7", M, M, M, M) == pytest.approx(36.75)


def test_one_hour_cache_writes_cost_twice_the_input_price():
    c = cost_of("claude-opus-5-6", cache_creation_tokens=M, cache_creation_1h_tokens=M // 2)
    assert c.cache_write == pytest.approx(2.5 + 4)


def test_long_haiku_prompt_pays_the_higher_price_for_the_whole_request():
    short = cost_of("claude-haiku-5-5", input_tokens=1_000, cache_read_tokens=99_000, output_tokens=1_000)
    long = cost_of("claude-haiku-5-5", input_tokens=1_001, cache_read_tokens=99_000, output_tokens=1_000)
    assert short.output == pytest.approx(0.0005)
    assert long.output == pytest.approx(0.0025)
    assert long.cache_read == pytest.approx(short.cache_read * 5)


def test_fast_mode_and_us_only_inference_raise_every_price():
    base = cost_of("claude-opus-5-6", M, M, M, M)
    assert cost_of("claude-opus-5-6", M, M, M, M, fast=True).total == pytest.approx(base.total * 2)
    assert cost_of("claude-opus-5-6", M, M, M, M, us_only=True).total == pytest.approx(base.total * 1.1)
    assert cost_of("claude-sonnet-5-6", M, fast=True).total == pytest.approx(2)


def test_web_searches_are_billed_per_search():
    assert cost_of("claude-opus-5-6", web_searches=3).total == pytest.approx(0.03)


def test_context_window_depends_on_the_model():
    assert context_window("claude-opus-5-6") == M
    assert context_window("claude-haiku-4-5-20251001") == 200_000
    assert context_window("claude-sonnet-4-5[1m]") == M
    assert context_window("claude-sonnet-4-5", used=250_000) == M
