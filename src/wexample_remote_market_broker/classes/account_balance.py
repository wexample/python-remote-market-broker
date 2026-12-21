from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.helper.amount import decimal_amount, optional_amount


@base_class
class AccountBalance(BaseClass):
    """What an account is worth at a moment, as its broker says.

    `equity` is the whole account, its open positions marked at their current
    price — what it would hold, all closed now. `available` is what can be
    engaged or withdrawn now, when the broker says it. Both in `currency_code`:
    the account's own currency, converted by none of this."""

    available: Decimal | None = public_field(
        default=None, converter=optional_amount, description="What can be engaged now, when the broker says it."
    )
    currency_code: str = public_field(description="The account's own currency: USDC at Hyperliquid.")
    data: dict[str, Any] = public_field(factory=dict, description="The broker's own answer.")
    equity: Decimal = public_field(converter=decimal_amount, description="The whole account, its positions marked.")
    read_at: datetime = public_field(factory=lambda: datetime.now(UTC), description="When it was read.")
