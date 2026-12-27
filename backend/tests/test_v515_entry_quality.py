from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from app.services.entry_quality import quality_issues, validate_entry_quality
from app.services.rate_charts import RateChartError, RateChartService


def chart(policy="BILINEAR_INTERPOLATION"):
    return NS(chart_type="FAT_SNF_MATRIX", match_policy=policy,
              fat_increment=D(".1"), snf_increment=D(".1"),
              entries=[NS(fat_value=D(fat), snf_value=D(snf), rate=D(rate))
                       for fat, snf, rate in [("3","8","40"),("3","9","44"),
                                               ("4","8","42"),("4","9","46")]])


def test_quality_chart_prevents_invalid_readings_without_changing_rate():
    c=chart()
    assert quality_issues(c, D("3.5"), D("8.5")) == {}
    assert set(quality_issues(c, D("2"), D("5"))) == {"fat","snf"}
    with pytest.raises(RateChartError, match="Invalid milk quality:.*SNF"):
        validate_entry_quality(c,D("3.5"),D("5"))
    assert RateChartService._rate_for_chart(c,D("3.5"),D("8.5")) == D("43")
    # Quantity exceeds an old UI cap; validation does not touch it.
    assert RateChartService.calculate(RateChartService(None, 1, 1),c,D("250"),D("3.5"),D("8.5")) == (D("43"),D("10750"))


def test_exact_and_fallback_quality():
    assert quality_issues(chart("EXACT_MATCH"), D("3.5"),D("8.5"))
    assert not quality_issues(chart("EXACT_MATCH"), D("3"),D("8"))
    assert not quality_issues(None, D("3.5"), D("8.5"))
    assert set(quality_issues(None,D("NaN"),D("5"))) == {"fat","snf"}
    fixed=NS(chart_type="FIXED_RATE", match_policy="NEAREST", fixed_rate=D("40"),entries=[])
    assert not quality_issues(fixed, D("3.5"),D("8.5"))


def test_collector_capture_does_not_require_a_rate_cell():
    from app.services.entry_quality import validate_collector_capture
    # Both a between-cell reading and values outside a narrow configured chart
    # are real measurements. The owner still needs a valid price to confirm.
    validate_collector_capture(D("3.5"), D("8.5"))
    validate_collector_capture(D("5.2"), D("7.3"))
    with pytest.raises(RateChartError):
        validate_entry_quality(chart("EXACT_MATCH"), D("3.5"), D("8.5"))
    for fat, snf in [("1.9", "8"), ("3.5", "5.9"), ("10.1", "8"), ("3.5", "12.1")]:
        with pytest.raises(RateChartError):
            validate_collector_capture(D(fat), D(snf))


def test_collector_accepts_missing_quality_but_not_invalid_supplied_readings():
    from app.services.entry_quality import validate_collector_capture
    for fat, snf in [(None, None), (D("3.5"), None), (None, D("8.5"))]:
        validate_collector_capture(fat, snf)
        with pytest.raises(RateChartError):
            validate_entry_quality(None, fat, snf)
    for fat, snf in [(D("0"), None), (None, D("5")), (D("NaN"), None)]:
        with pytest.raises(RateChartError):
            validate_collector_capture(fat, snf)
