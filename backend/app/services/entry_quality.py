"""v515 interactive quality admission; historical pricing is unchanged."""
from decimal import Decimal

from .rate_charts import RateChartService, RateChartError

REJECTION = "Invalid milk quality: "


def quality_issues(chart, fat, snf):
    fat = Decimal(str(fat)) if fat is not None else None
    snf = Decimal(str(snf)) if snf is not None else None
    issues = {}
    for key, value, fallback, maximum in (
        ("fat", fat, (Decimal("2"), Decimal("10")), Decimal("15")),
        ("snf", snf, (Decimal("6"), Decimal("12")), Decimal("20")),
    ):
        use_axis = chart and (key == "fat" and chart.chart_type != "FIXED_RATE" or
                              key == "snf" and chart.chart_type == "FAT_SNF_MATRIX")
        axis = sorted({getattr(e, key + "_value") for e in chart.entries
                       if getattr(e, key + "_value") is not None}) if use_axis else []
        if len(axis) > 1 or len(axis) == 1 and chart.match_policy in (
                "EXACT_MATCH", "INTERPOLATE", "BILINEAR_INTERPOLATION"):
            low, high = axis[0], axis[-1]
        elif axis:
            low, high = min(fallback[0], axis[0]), max(fallback[1], axis[0])
        else:
            low, high = fallback
        if value is None or not value.is_finite() or value <= 0 or value > maximum or not low <= value <= high:
            issues[key] = f"{low:.1f}–{high:.1f}"
    if chart and not issues:
        try:
            RateChartService._rate_for_chart(chart, fat, snf)
        except RateChartError:
            issues["fat" if chart.chart_type == "FAT_ONLY" else "snf"] = "not in chart"
    return issues


def validate_entry_quality(chart, fat, snf):
    issues = quality_issues(chart, fat, snf)
    if issues:
        raise RateChartError(REJECTION + ", ".join(f"{k.upper()} {v}" for k, v in issues.items()))


def validate_for_day(db, dairy_id, user_id, milk_type, day, fat, snf, purpose="PURCHASE"):
    # No active chart is an operational/configuration problem; do not label
    # such a request definitively invalid just because pricing is unavailable.
    try:
        chart = RateChartService(db, dairy_id, user_id).get_active_chart(milk_type, day, purpose)
    except RateChartError as error:
        if not str(error).startswith("No active "):
            raise
        chart = None
    validate_entry_quality(chart, fat, snf)


def validate_collector_capture(fat, snf):
    """Raw collection readings use expected milk quality ranges; an exact
    pricing cell is required only when the owner prices/confirms the entry."""
    issues = quality_issues(None, fat, snf)
    # A collection may be measured before its quality is available. Null is
    # retained as null; zero and other supplied invalid readings remain errors.
    issues = {key: value for key, value in issues.items()
              if (fat if key == "fat" else snf) is not None}
    if issues:
        raise RateChartError(REJECTION + ", ".join(f"{k.upper()} {v}" for k, v in issues.items()))
