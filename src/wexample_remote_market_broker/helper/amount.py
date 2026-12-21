from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any


def decimal_amount(value: Any, name: str = "amount") -> Decimal:
    """An amount, a price or a quantity as a Decimal: from a Decimal, an int, or
    the decimal text a broker sends. A float is refused — it has already rounded
    a crypto account at its eighth decimal —, and so is what is no plain number."""
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError(f"{name} is given as {type(value).__name__}: a Decimal, an int or decimal text is expected.")
    if isinstance(value, Decimal):
        number = value
    else:
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, ValueError) as error:
            raise ValueError(f"{name} is not a plain decimal: {value!r}.") from error
    if not number.is_finite():
        raise ValueError(f"{name} is not a plain decimal: {value!r}.")
    return number


def positive_amount(value: Any, name: str = "amount") -> Decimal:
    """An amount above zero."""
    number = decimal_amount(value, name)
    if number <= 0:
        raise ValueError(f"{name} is not above zero: {value!r}.")
    return number


def optional_amount(value: Any, name: str = "amount") -> Decimal | None:
    """An amount, or none where none is given."""
    return None if value is None else decimal_amount(value, name)


def plain(value: Decimal) -> str:
    """A Decimal as the decimal text a broker writes: no exponent, its trailing
    zeros dropped — `1.810000` and `1.81` are one quantity."""
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text
