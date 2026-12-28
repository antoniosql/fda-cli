"""Boundary shared by the read-only Fabric reference adapters."""

from __future__ import annotations

import math
from decimal import Decimal


class ReferenceFailure(Exception):
    """Only fixed public diagnostics may cross the adapter boundary."""


def scalar(value: object) -> Decimal:
    """Keep the original decimal in evidence and check the evaluator's float range."""
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        raise ReferenceFailure("expected one numeric reference value")
    number = Decimal(str(value)) if isinstance(value, float) else Decimal(value)
    if not number.is_finite() or not math.isfinite(float(number)) or (number and not float(number)):
        raise ReferenceFailure("reference value outside the supported numeric range")
    return number
