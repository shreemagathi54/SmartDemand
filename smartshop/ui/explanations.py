"""Plain-language guidance shown next to data-quality warnings (text only; the rules live in forecasting)."""

FLAG_TITLE = {
    "NO_DATA": "No sales history",
    "INSUFFICIENT_HISTORY": "Short history",
    "ASSUMED_ZERO_MONTHS": "Months treated as zero",
    "GAP_EXCLUDED": "Older months before a gap left out",
    "NEGATIVE_CLIPPED": "Negative quantities treated as zero",
    "CURRENT_MONTH_EXCLUDED": "Current month not used",
    "OLDER_HISTORY_IGNORED": "Only recent months used",
    "ALL_ZERO": "All months are zero",
    "INTERMITTENT": "Sells only now and then",
    "NO_RECENT_SALES": "No recent sales",
    "OUTLIERS": "Unusual months",
    "HIGH_VARIABILITY": "Sales vary a lot",
    "ITEM_PAUSED": "Item temporarily unavailable",
}

FLAG_ADVICE = {
    "NO_DATA": "Enter or import at least one complete month of sales for this item, then run the forecast again.",
    "INSUFFICIENT_HISTORY": "The forecast is a simple average and was not tested. Keep recording sales; testing "
                            "starts automatically once enough months exist.",
    "ASSUMED_ZERO_MONTHS": "If the item really sold nothing, no action is needed. If sales were not entered, "
                           "enter them on Sales Data and run the forecast again.",
    "GAP_EXCLUDED": "Information only. Fill the missing months on Sales Data if you have the figures.",
    "NEGATIVE_CLIPPED": "Check the sales entries for those months; a negative month usually means a typing error "
                        "or returns recorded as sales.",
    "CURRENT_MONTH_EXCLUDED": "Information only: a month is used once it is complete.",
    "OLDER_HISTORY_IGNORED": "Information only: forecasts use at most the latest 12 complete months.",
    "ALL_ZERO": "Check whether the item is still sold. Consider marking it Temporarily Unavailable or Discontinued.",
    "INTERMITTENT": "Treat month-by-month figures as rough. Safety stock matters more than the forecast here.",
    "NO_RECENT_SALES": "Demand may have stopped. Check before buying more; consider discontinuing the item.",
    "OUTLIERS": "Decide whether the unusual month will repeat (e.g. school reopening). The forecast keeps it.",
    "HIGH_VARIABILITY": "Expect large errors; look at the past-error range and keep a sensible safety stock.",
    "ITEM_PAUSED": "Forecast shown for planning only; the item is not bought while it is Temporarily Unavailable. "
                   "Change its availability on Shop Settings when it can be sold again.",
}


def flag_title(code: str) -> str:
    return FLAG_TITLE.get(code, code.replace("_", " ").title())


def flag_advice(code: str) -> str:
    return FLAG_ADVICE.get(code, "See the message for details.")
