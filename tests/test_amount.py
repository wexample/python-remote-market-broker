from __future__ import annotations

from decimal import Decimal

import pytest

from wexample_remote_market_broker.classes.order_request import OrderRequest
from wexample_remote_market_broker.enums.fill_side import FillSide
from wexample_remote_market_broker.enums.order_type import OrderType
from wexample_remote_market_broker.helper.amount import (
    decimal_amount,
    plain,
    positive_amount,
)


def test_a_decimal_is_written_plain() -> None:
    assert plain(Decimal("1.810000")) == "1.81"
    assert plain(Decimal("1E+2")) == "100"
    assert plain(Decimal("0.00")) == "0"


@pytest.mark.parametrize("value", [1.5, True])
def test_a_float_is_refused(value: object) -> None:
    with pytest.raises(TypeError):
        decimal_amount(value, "price")


def test_a_quantity_is_above_zero() -> None:
    with pytest.raises(ValueError):
        positive_amount("0", "quantity")
    with pytest.raises(ValueError):
        OrderRequest(symbol="BTC", side=FillSide.BUY, quantity="-1")


def test_an_amount_is_read_from_decimal_text_an_int_or_a_decimal() -> None:
    assert decimal_amount("1.810000") == Decimal("1.81")
    assert decimal_amount(3) == Decimal(3)
    assert decimal_amount(Decimal("0.1")) == Decimal("0.1")


def test_an_order_waiting_for_a_trigger_needs_its_price_and_no_other_takes_one() -> None:
    with pytest.raises(ValueError):
        OrderRequest(symbol="BTC", side=FillSide.SELL, quantity="1", type=OrderType.STOP_MARKET)
    with pytest.raises(ValueError):
        OrderRequest(symbol="BTC", side=FillSide.SELL, quantity="1", trigger_price="90")


@pytest.mark.parametrize("value", ["abc", "", "NaN", "Infinity", None])
def test_what_is_no_plain_number_is_refused(value: object) -> None:
    with pytest.raises(ValueError):
        decimal_amount(value, "price")
