from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, TypeVar

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.classes.abstract_account_balance_reader import (
    AbstractAccountBalanceReader,
)
from wexample_remote_market_broker.classes.abstract_allowance_reader import (
    AbstractAllowanceReader,
)
from wexample_remote_market_broker.classes.abstract_capability_reader import (
    AbstractCapabilityReader,
)
from wexample_remote_market_broker.classes.abstract_fee_reader import AbstractFeeReader
from wexample_remote_market_broker.classes.abstract_fill_reader import (
    AbstractFillReader,
)
from wexample_remote_market_broker.classes.abstract_leverage_gateway import (
    AbstractLeverageGateway,
)
from wexample_remote_market_broker.classes.abstract_market_list_reader import (
    AbstractMarketListReader,
)
from wexample_remote_market_broker.classes.abstract_order_gateway import (
    AbstractOrderGateway,
)
from wexample_remote_market_broker.classes.abstract_order_reader import (
    AbstractOrderReader,
)
from wexample_remote_market_broker.classes.abstract_position_reader import (
    AbstractPositionReader,
)
from wexample_remote_market_broker.classes.abstract_price_reader import (
    AbstractPriceReader,
)
from wexample_remote_market_broker.classes.abstract_reading_budget import (
    AbstractReadingBudget,
)
from wexample_remote_market_broker.enums.refusal_kind import RefusalKind
from wexample_remote_market_broker.exception.broker_exception import BrokerException
from wexample_remote_market_broker.exception.broker_refusal_exception import (
    BrokerRefusalException,
)
from wexample_remote_market_broker.exception.broker_throttled_exception import (
    BrokerThrottledException,
)

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.account_balance import AccountBalance
    from wexample_remote_market_broker.classes.account_fill import AccountFill
    from wexample_remote_market_broker.classes.account_order import AccountOrder
    from wexample_remote_market_broker.classes.account_position import AccountPosition
    from wexample_remote_market_broker.classes.action_allowance import ActionAllowance
    from wexample_remote_market_broker.classes.broker_capabilities import (
        BrokerCapabilities,
    )
    from wexample_remote_market_broker.classes.broker_fees import BrokerFees
    from wexample_remote_market_broker.classes.listed_market import ListedMarket
    from wexample_remote_market_broker.classes.order_request import OrderRequest
    from wexample_remote_market_broker.enums.market_kind import MarketKind

T = TypeVar("T")


@base_class
class FaultyBroker(
    AbstractAccountBalanceReader,
    AbstractPositionReader,
    AbstractFillReader,
    AbstractOrderGateway,
    AbstractOrderReader,
    AbstractPriceReader,
    AbstractMarketListReader,
    AbstractCapabilityReader,
    AbstractFeeReader,
    AbstractLeverageGateway,
    AbstractAllowanceReader,
    AbstractReadingBudget,
    BaseClass,
):
    """A broker that fails when told to: every call goes through to the broker
    it wraps, but for the ones a test scripted. What an engine is proved against
    — the ways a call to a broker goes wrong:

    - `refuse()`: the broker says no, nothing is done;
    - `fail()`: the request never reaches the broker, nothing is done, and
      nothing says so;
    - `fail(after=True)`: the broker does what was asked and the answer is
      lost — an order placed that its sender knows nothing of;
    - `throttle()`: the account has read its share, the broker is not asked;
      and `spare`, whether a reading that can wait may go.

    Each fault is used up by the calls it was scripted for, in the order they
    were scripted; `skip` lets as many calls through first — the third order
    refused, not the first."""

    broker: Any = public_field(description="The broker every call goes through to.")
    calls: list[str] = public_field(factory=list, description="The methods called, in order: what a test counts.")
    faults: list[dict[str, Any]] = public_field(factory=list, description="The faults scripted and not yet used up.")
    spare: bool = public_field(default=True, description="Whether a reading that can wait may be asked now: what a test says.")

    def can_spare_reading(self) -> bool:
        return self.spare

    def cancel_order(self, symbol: str, client_order_id: str | None = None, external_id: str | None = None) -> None:
        return self._through("cancel_order", lambda: self.broker.cancel_order(symbol, client_order_id, external_id))

    def fail(self, method: str, after: bool = False, times: int = 1, message: str = "The broker is out of reach.", skip: int = 0) -> FaultyBroker:
        """The next `times` calls of `method` — past the first `skip` — fail without an answer: before reaching
        the broker, or — `after` — once the broker has done what was asked."""
        self.faults.append({"method": method, "after": after, "times": times, "skip": skip, "exception": lambda: BrokerException(message=message)})
        return self

    def get_name(self) -> str:
        return self.broker.get_name()

    def modify_order(self, symbol: str, client_order_id: str, request: OrderRequest) -> AccountOrder:
        return self._through("modify_order", lambda: self.broker.modify_order(symbol, client_order_id, request))

    def place_order(self, request: OrderRequest) -> AccountOrder:
        return self._through("place_order", lambda: self.broker.place_order(request))

    def read_allowance(self) -> ActionAllowance:
        return self._through("read_allowance", self.broker.read_allowance)

    def read_balance(self) -> AccountBalance:
        return self._through("read_balance", self.broker.read_balance)

    def read_capabilities(self) -> BrokerCapabilities:
        return self._through("read_capabilities", self.broker.read_capabilities)

    def read_fees(self, kind: MarketKind) -> BrokerFees:
        return self._through("read_fees", lambda: self.broker.read_fees(kind))

    def read_fills(self, date_from: datetime, date_to: datetime | None = None) -> list[AccountFill]:
        return self._through("read_fills", lambda: self.broker.read_fills(date_from, date_to))

    def read_leverage(self, symbol: str) -> int | None:
        return self._through("read_leverage", lambda: self.broker.read_leverage(symbol))

    def read_markets(self) -> list[ListedMarket]:
        return self._through("read_markets", self.broker.read_markets)

    def read_open_orders(self) -> list[AccountOrder]:
        return self._through("read_open_orders", self.broker.read_open_orders)

    def read_order(self, symbol: str, client_order_id: str) -> AccountOrder | None:
        return self._through("read_order", lambda: self.broker.read_order(symbol, client_order_id))

    def read_positions(self) -> list[AccountPosition]:
        return self._through("read_positions", self.broker.read_positions)

    def read_price(self, symbol: str) -> Decimal:
        return self._through("read_price", lambda: self.broker.read_price(symbol))

    def read_prices(self, symbols: list[str]) -> dict[str, Decimal]:
        return self._through("read_prices", lambda: self.broker.read_prices(symbols))

    def refuse(self, method: str, message: str, kind: RefusalKind = RefusalKind.OTHER, times: int = 1, skip: int = 0) -> FaultyBroker:
        """The next `times` calls of `method` — past the first `skip` — are refused by the broker, in those words."""
        self.faults.append({"method": method, "after": False, "times": times, "skip": skip, "exception": lambda: BrokerRefusalException(message=message, kind=kind)})
        return self

    def set_leverage(self, symbol: str, leverage: int) -> None:
        return self._through("set_leverage", lambda: self.broker.set_leverage(symbol, leverage))

    def throttle(self, method: str, times: int = 1, skip: int = 0) -> FaultyBroker:
        """The next `times` calls of `method` — past the first `skip` — are not sent: the account has read its share."""
        self.faults.append({"method": method, "after": False, "times": times, "skip": skip, "exception": lambda: BrokerThrottledException(message="The account's share of readings is spent.")})
        return self

    def _through(self, method: str, call: Callable[[], T]) -> T:
        self.calls.append(method)
        fault = next((fault for fault in self.faults if fault["method"] == method), None)
        if fault is None:
            return call()
        if fault["skip"] > 0:
            fault["skip"] -= 1
            return call()
        fault["times"] -= 1
        if fault["times"] <= 0:
            self.faults.remove(fault)
        if fault["after"]:
            call()
        raise fault["exception"]()
