from __future__ import annotations

from decimal import Decimal

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.helper.amount import decimal_amount


@base_class
class BrokerFees(BaseClass):
    """What a broker charges an order on one kind of market: a share of its
    value — `taker_rate` for an order taking what the book offers, `maker_rate`
    for one resting in it, 0.00045 for 0.045 % —, an amount a unit traded
    (`per_unit`), and never under `minimum` an order. Amounts are in
    `currency_code`. A negative `maker_rate` is a rebate."""

    currency_code: str = public_field(description="The currency the amounts are in.")
    maker_rate: Decimal = public_field(converter=decimal_amount, description="The share an order resting in the book pays.")
    minimum: Decimal = public_field(default=Decimal(0), converter=decimal_amount, description="The least an order pays.")
    per_unit: Decimal = public_field(default=Decimal(0), converter=decimal_amount, description="What a unit traded pays.")
    taker_rate: Decimal = public_field(converter=decimal_amount, description="The share an order taking the book pays.")

    def of(self, notional: Decimal, quantity: Decimal, taker: bool = True) -> Decimal:
        """What an order worth `notional`, trading `quantity`, costs; negative for a
        rebate, which a minimum does not apply to."""
        fee = abs(notional) * (self.taker_rate if taker else self.maker_rate) + abs(quantity) * self.per_unit
        return fee if fee < 0 else max(fee, self.minimum)
