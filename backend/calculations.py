"""Purchase-recommendation math.

Pure functions: no database, no Flask, no global state. Anything that needs
the numbers (the API, tests, training scripts, a future browser port) calls
these directly.
"""

import numpy as np

DAYS_PER_WEEK = 7
WEEKS_PER_MONTH = 52 / 12
MIN_WEEKS = 2


class NotEnoughData(ValueError):
    """The data is valid but there isn't enough of it for a recommendation.

    This is a product rule (shown to the user as a 400), as opposed to a
    plain ValueError for malformed input, which signals a bug.
    """


def weighted_average(A, b):
    """Margin-weighted average units per item across all weeks.

    A: weeks x items table of units used. b: one margin per week.
    Each week's weight is its margin, with negatives counted as 0, divided
    by the sum of weights. If no week has a positive margin, every week is
    weighted equally. Works for any number of weeks >= 1.

    Returns a NumPy array with one unrounded value per item.
    """
    A = np.asarray(A, dtype=float)
    b = np.asarray(b, dtype=float)
    if A.ndim != 2:
        raise ValueError(f"A must be 2-dimensional, got {A.ndim} dimension(s).")
    if b.ndim != 1:
        raise ValueError(f"b must be 1-dimensional, got {b.ndim} dimension(s).")
    if len(b) != A.shape[0]:
        raise ValueError(f"A has {A.shape[0]} week(s) but b has {len(b)} margin(s).")
    if len(b) == 0:
        raise ValueError("Need at least one week to average.")

    weights = np.maximum(b, 0)
    if weights.sum() == 0:
        weights = np.ones(len(b))
    weights = weights / weights.sum()
    return A.T @ weights


def check_enough_weeks(n_weeks, min_weeks=MIN_WEEKS):
    """Raise NotEnoughData if there are fewer than min_weeks weeks."""
    if n_weeks < min_weeks:
        raise NotEnoughData(f"Need at least {min_weeks} weeks of data to calculate")


def round_for_display(x, decimals=1):
    """Round x for display and return it as a plain Python float.

    Uses np.round (scale, round half to even, unscale), which matches what
    the API has always returned. Python's round() on a float can differ on
    values like 13.35, which is stored as 13.3499999... and would show as
    13.3 instead of 13.4. Any port of this logic (e.g. to JavaScript) must
    follow the same rule. Pass decimals=None to skip rounding.
    """
    if decimals is None:
        return float(x)
    return float(np.round(x, decimals))


def purchase_plan(A, b, variables, *, min_weeks=MIN_WEEKS, decimals=1):
    """Recommended daily, weekly and monthly quantities for each item.

    variables: list of {"name", "unit_cost"} dicts, in the same order as A's
    columns. decimals: rounding for display; pass None for raw values (for
    training or analysis).

    weekly_cost is computed from the unrounded weekly quantity.

    Raises NotEnoughData if there are no items or too few weeks.
    """
    if len(variables) == 0:
        raise NotEnoughData("No variables defined")
    check_enough_weeks(len(b), min_weeks)

    weekly = weighted_average(A, b)
    if len(weekly) != len(variables):
        raise ValueError(
            f"A has {len(weekly)} item column(s) but there are "
            f"{len(variables)} item(s)."
        )

    return [
        {
            "name": v["name"],
            "unit_cost": v["unit_cost"],
            "daily": round_for_display(w / DAYS_PER_WEEK, decimals),
            "weekly": round_for_display(w, decimals),
            "monthly": round_for_display(w * WEEKS_PER_MONTH, decimals),
            "weekly_cost": float(w * v["unit_cost"]),
        }
        for v, w in zip(variables, weekly)
    ]
