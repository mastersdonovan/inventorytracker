"""Request-body validation for the API.

Pure functions with no database or Flask dependency, so they can be tested
on their own. Each parser returns clean Python values or raises
ValidationError with a message that is safe to show the user.
"""

import math

MAX_NAME_LENGTH = 100
MAX_UNITS = 1_000_000  # per item, per week
MAX_UNIT_COST = 1_000_000  # dollars
MAX_ABS_MARGIN = 1_000_000_000  # dollars, either sign
MAX_ITEMS = 500  # cap on the length of a week's units list


class ValidationError(ValueError):
    """Raised when a request body is invalid. The message goes to the client."""


def _require_object(data):
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object.")
    return data


def _number(value, field, *, minimum=None, maximum=None):
    """Return value as a finite float, or raise ValidationError.

    Only real JSON numbers are accepted. Strings like "5", booleans (which
    Python treats as 0 and 1) and NaN/Infinity (which Python's json module
    accepts even though they aren't valid JSON) are all rejected.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a number.")
    value = float(value)
    if not math.isfinite(value):
        raise ValidationError(f"{field} must be a finite number.")
    if minimum is not None and value < minimum:
        raise ValidationError(f"{field} must be at least {minimum:,.0f}.")
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field} must be at most {maximum:,.0f}.")
    return value


def parse_variable(data):
    """Return (name, unit_cost) from a request body."""
    data = _require_object(data)
    name = data.get("name")
    if not isinstance(name, str):
        raise ValidationError("Item name must be text.")
    name = name.strip()
    if not name:
        raise ValidationError("Item name is required.")
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError(
            f"Item name must be {MAX_NAME_LENGTH} characters or fewer."
        )

    if "unit_cost" not in data:
        raise ValidationError("Unit cost is required.")
    unit_cost = _number(
        data["unit_cost"], "Unit cost", minimum=0, maximum=MAX_UNIT_COST
    )

    return name, unit_cost


def parse_week(data):
    """Return (units, margin) from a request body.

    units is a list of non-negative finite floats. Checking that its length
    matches the number of items is left to Optimization, which knows the
    current item count.
    """
    data = _require_object(data)

    if "units" not in data:
        raise ValidationError("Units are required.")
    units = data["units"]
    if not isinstance(units, list):
        raise ValidationError("Units must be a list of numbers.")
    if len(units) > MAX_ITEMS:
        raise ValidationError(f"Units can have at most {MAX_ITEMS} values.")
    units = [
        _number(u, f"Units for item {i + 1}", minimum=0, maximum=MAX_UNITS)
        for i, u in enumerate(units)
    ]

    if "margin" not in data:
        raise ValidationError("Margin is required.")
    margin = _number(
        data["margin"], "Margin", minimum=-MAX_ABS_MARGIN, maximum=MAX_ABS_MARGIN
    )

    return units, margin
