from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.classes.abstract_account_balance_reader import (
    AbstractAccountBalanceReader,
)
from wexample_remote_market_broker.classes.abstract_capability_reader import (
    AbstractCapabilityReader,
)
from wexample_remote_market_broker.classes.abstract_fee_reader import AbstractFeeReader
from wexample_remote_market_broker.classes.abstract_fill_reader import (
    AbstractFillReader,
)
from wexample_remote_market_broker.classes.abstract_market_list_reader import (
    AbstractMarketListReader,
)
from wexample_remote_market_broker.classes.abstract_position_reader import (
    AbstractPositionReader,
)
from wexample_remote_market_broker.classes.abstract_price_reader import (
    AbstractPriceReader,
)
from wexample_remote_market_broker.classes.broker_capabilities import BrokerCapabilities
from wexample_remote_market_broker.classes.broker_fees import BrokerFees
from wexample_remote_market_broker.exception.broker_exception import BrokerException

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.account_balance import AccountBalance
    from wexample_remote_market_broker.classes.account_fill import AccountFill
    from wexample_remote_market_broker.classes.account_position import AccountPosition
    from wexample_remote_market_broker.classes.listed_market import ListedMarket
    from wexample_remote_market_broker.enums.market_kind import MarketKind


@base_class
class FakeBroker(
    AbstractAccountBalanceReader,
    AbstractPositionReader,
    AbstractFillReader,
    AbstractPriceReader,
    AbstractMarketListReader,
    AbstractCapabilityReader,
    AbstractFeeReader,
    BaseClass,
):
    """Every reading a broker offers, in memory, for tests and demos: set its
    `prices`, `markets`, `fees`, `capabilities`, `balance`, `positions` and
    `fills`, or make it `unreachable`. What a paper account is simulated on
    where no broker is asked."""

    balance: AccountBalance | None = public_field(default=None, description="What the account is worth.")
    capabilities: BrokerCapabilities = public_field(
        factory=lambda: BrokerCapabilities(can_short=True, max_leverage=50),
        description="What its accounts may do.",
    )
    fees: BrokerFees = public_field(
        factory=lambda: BrokerFees(currency_code="USD", maker_rate=Decimal(0), taker_rate=Decimal(0)),
        description="What it charges an order, on every kind of market.",
    )
    fills: list[AccountFill] = public_field(factory=list, description="Its executions, oldest first.")
    markets: list[ListedMarket] = public_field(factory=list, description="The markets it lists.")
    name: str = public_field(default="fake", description="Its name among the app's brokers.")
    positions: list[AccountPosition] = public_field(factory=list, description="Its open positions.")
    prices: dict[str, Decimal] = public_field(factory=dict, description="Each market's price now, by symbol.")
    unreachable: bool = public_field(default=False, description="Whether every reading fails, as a broker out of reach.")

    def get_name(self) -> str:
        return self.name

    def read_balance(self) -> AccountBalance:
        self._reach()
        if self.balance is None:
            raise BrokerException(message=f"{self.name} has no balance set.")
        return self.balance

    def read_capabilities(self) -> BrokerCapabilities:
        return self.capabilities

    def read_fees(self, kind: MarketKind) -> BrokerFees:
        self._reach()
        return self.fees

    def read_fills(self, date_from: datetime, date_to: datetime | None = None) -> list[AccountFill]:
        self._reach()
        return [fill for fill in self.fills if fill.date_executed >= date_from and (date_to is None or fill.date_executed <= date_to)]

    def read_markets(self) -> list[ListedMarket]:
        self._reach()
        return list(self.markets)

    def read_positions(self) -> list[AccountPosition]:
        self._reach()
        return list(self.positions)

    def read_price(self, symbol: str) -> Decimal:
        self._reach()
        if symbol not in self.prices:
            raise BrokerException(message=f"{self.name} has no price for {symbol}.")
        return Decimal(self.prices[symbol])

    def _reach(self) -> None:
        if self.unreachable:
            raise BrokerException(message=f"{self.name} is out of reach.")
