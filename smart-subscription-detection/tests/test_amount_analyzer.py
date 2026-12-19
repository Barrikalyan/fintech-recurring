"""Tests for AmountAnalyzer."""

from services.amount_analyzer import AmountAnalyzer


def test_stable_subscription_amount():
    analyzer = AmountAnalyzer()
    res = analyzer.analyze([119.0, 119.0, 119.0])
    assert res.price_status == "stable"
    assert res.is_amount_consistent is True
    assert res.has_price_change is False
    assert res.percentage_change == 0.0
    assert res.average_amount == 119.0


def test_price_increase_netflix_example():
    analyzer = AmountAnalyzer()
    res = analyzer.analyze([199.0, 199.0, 299.0])
    assert res.price_status == "price_increased"
    assert res.has_price_change is True
    assert res.first_amount == 199.0
    assert res.previous_amount == 199.0
    assert res.latest_amount == 299.0
    assert res.absolute_difference == 100.0
    assert res.percentage_change == 50.25
    assert "increased" in res.explanation.lower()


def test_price_decrease_detected():
    analyzer = AmountAnalyzer()
    res = analyzer.analyze([1600.0, 1600.0, 1600.0, 1199.0])
    assert res.price_status == "price_decreased"
    assert res.has_price_change is True
    assert res.absolute_difference == -401.0
    assert res.percentage_change == -25.06
    assert "decreased" in res.explanation.lower()


def test_variable_utility_bill_not_flagged_as_price_increase():
    analyzer = AmountAnalyzer()
    res = analyzer.analyze(
        [1240.0, 1580.0, 1190.0, 1720.0, 1410.0, 1650.0],
        merchant_category="Utilities",
    )
    assert res.price_status == "variable"
    assert res.has_price_change is False
    assert res.is_amount_consistent is False
    assert res.min_amount == 1190.0
    assert res.max_amount == 1720.0
    assert "variable" in res.explanation.lower()


def test_single_payment():
    analyzer = AmountAnalyzer()
    res = analyzer.analyze([549.0])
    assert res.price_status == "single_payment"
    assert res.previous_amount is None
    assert res.has_price_change is False
