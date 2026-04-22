from claudestat.pricing import estimate_cost, price_for


def test_opus_4_7_rates_match_public_pricing():
    rates = price_for("claude-opus-4-7")
    assert rates.input_per_mtok == 15.0
    assert rates.output_per_mtok == 75.0
    assert rates.cache_write_per_mtok == 18.75
    assert rates.cache_read_per_mtok == 1.50


def test_unknown_model_falls_back_to_opus():
    rates = price_for("claude-mystery-xyz")
    assert rates.input_per_mtok == 15.0


def test_estimate_cost_sums_all_token_categories():
    cost = estimate_cost(
        model="claude-opus-4-7",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cache_creation_tokens=1_000_000,
        cache_read_tokens=1_000_000,
    )
    # 15 + 75 + 18.75 + 1.50
    assert abs(cost - 110.25) < 1e-6


def test_estimate_cost_scales_correctly():
    cost = estimate_cost(
        model="claude-opus-4-7",
        input_tokens=1000,
        output_tokens=0,
        cache_creation_tokens=0,
        cache_read_tokens=0,
    )
    # 1000 / 1M * 15 = 0.015
    assert abs(cost - 0.015) < 1e-6
