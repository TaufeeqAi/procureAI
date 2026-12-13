import pytest

from app.calculations.supplier_score import (
    NO_HISTORY_SCORE,
    SupplierScoreInput,
    compute_supplier_score,
    score_commercial,
    score_delivery,
    score_from_relative_price,
    score_quality,
)


def test_relative_price_gives_cheapest_quote_full_score():
    assert score_from_relative_price(100, 100) == 100
    assert score_from_relative_price(120, 100) == pytest.approx(83.3333)


def test_supplier_score_uses_locked_weights():
    result = compute_supplier_score(SupplierScoreInput(100, 80, 60, 40))
    assert result.config_version == "supplier-score.v2"
    assert result.overall == pytest.approx(73.0)


def test_commercial_score_is_capped_at_target():
    assert score_commercial(45, 45) == 100
    assert score_commercial(60, 45) == 100


def test_invalid_price_is_rejected():
    with pytest.raises(ValueError):
        score_from_relative_price(0, 100)


def test_no_history_is_neutral_not_zero():
    assert score_quality(None) == NO_HISTORY_SCORE == 50.0
    assert score_delivery(None) == 50.0
    assert score_quality(0.0) == 0.0  # a real 0% is still 0
    assert score_delivery(0.97) == 97.0
