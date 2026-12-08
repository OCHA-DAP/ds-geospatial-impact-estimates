"""How a column's value is written as text. One rule, used wherever a value is listed and
wherever a provider's marked values are matched against rows, so the two cannot disagree.

It has no dependencies, so the provider site can import it without the geospatial libraries.
"""

from __future__ import annotations


def value_text(value: object) -> str:
    """A whole number is written without a decimal point (1.0 is "1"); anything else as Python
    prints it."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)
