from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar, TypeVar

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
from wexample_remote_market_broker.classes.abstract_paper_ledger import (
    AbstractPaperLedger,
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
from wexample_remote_market_broker.classes.account_balance import AccountBalance
from wexample_remote_market_broker.classes.account_fill import AccountFill
from wexample_remote_market_broker.classes.account_order import AccountOrder
from wexample_remote_market_broker.classes.account_position import AccountPosition
from wexample_remote_market_broker.classes.action_allowance import ActionAllowance
from wexample_remote_market_broker.classes.broker_capabilities import BrokerCapabilities
from wexample_remote_market_broker.classes.broker_fees import BrokerFees
from wexample_remote_market_broker.classes.in_memory_paper_ledger import (
    InMemoryPaperLedger,
)
from wexample_remote_market_broker.classes.listed_market import ListedMarket
from wexample_remote_market_broker.classes.order_request import OrderRequest
from wexample_remote_market_broker.classes.paper_account_state import PaperAccountState
from wexample_remote_market_broker.enums.fill_side import FillSide
from wexample_remote_market_broker.enums.market_kind import MarketKind
from wexample_remote_market_broker.enums.order_status import OrderStatus
from wexample_remote_market_broker.enums.order_type import OrderType
from wexample_remote_market_broker.enums.position_mode import PositionMode
from wexample_remote_market_broker.enums.position_side import PositionSide
from wexample_remote_market_broker.enums.refusal_kind import RefusalKind
from wexample_remote_market_broker.exception.broker_exception import BrokerException
from wexample_remote_market_broker.exception.broker_refusal_exception import (
    BrokerRefusalException,
)
from wexample_remote_market_broker.helper.amount import decimal_amount, plain

T = TypeVar("T")

# What the broker simulated says of an order it no longer holds, and of what it refuses: Hyperliquid's own words,
# so that what reads a refusal reads the same one on paper.
GONE = "Order was never placed, already canceled, or filled."
NOT_MODIFIABLE = "Cannot modify canceled or filled order."
RATE_LIMITED = "Too many cumulative requests sent for cumulative volume traded."
REDUCE_ONLY = "Reduce only order would increase position."
HALTED = "Trading is halted."
INVALID_TRIGGER = "Invalid TP/SL price."
EXPIRED = "Action expired."
REPLACED = "replaced"
CANCELLED = "cancelled"
NOT_FILLED_WHOLE = "not filled whole"
SETTLED = "market settled"


@base_class
class PaperBroker(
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
    """A simulated account at a broker: its orders are never sent, they are
    executed here, at the price the broker's market shows and charged the
    broker's own fees. Read as any account — its worth, its positions, its
    orders, its fills —, and kept by a ledger from one process to the next.

    The broker simulated is its `source`: where prices are read, and, as far as
    it offers them, its fees, its markets and what its accounts may do.

    An order at the market is executed at once, at the price read then; what the
    market does not take of it (`liquidity`) is dropped. An order waiting for a
    trigger rests until its market's price reaches it, looked at each time the
    account is read or acted on — nothing here runs by itself —, and is then
    executed at the price read, in as many pieces as the market takes it.

    One way of counting for every kind of market: the account holds its cash —
    what it started with, plus what its closed trades made, less the fees — and
    positions marked at the current price. A position may be sold short and is
    never refused for lack of margin: what the account risks is the operator's
    to read, not the simulation's to forbid. What a broker does refuse is
    refused here in its words: an order under its market's smallest — one
    closing a position whole excepted, as at Hyperliquid —, a trigger its
    price has already passed, an order that only reduces with nothing to
    reduce, a leverage past its most — and, with an `allowance` set, an action
    past what the account may send, one every `PACE_SECONDS` going through.

    A broker sometimes settles a market itself — a share that splits, a contract
    that ends: it closes every position there at one price, takes every order
    off, and keeps the market halted a while. Its source does not tell it:
    whoever knows of it has it done here (`settle_market`, `halted`)."""

    SUFFIX: ClassVar[str] = "_paper"
    # How many ended orders and fills are kept: what a sender that lost track of one reads back.
    KEPT: ClassVar[int] = 2000
    # Past its allowance, how long an account waits between two actions.
    PACE_SECONDS: ClassVar[float] = 10.0
    account: str = public_field(default="default", description="The name its state is kept under in the ledger.")
    allowance: int | None = public_field(
        default=None,
        description="How many actions the account may send before it is paced, one more by unit of currency traded; none, it counts none.",
    )
    clock: Callable[[], datetime] = public_field(
        factory=lambda: (lambda: datetime.now(UTC)), description="What time it is: a test's own clock."
    )
    currency_code: str = public_field(default="USD", description="The account's own currency.")
    halted: set[str] = public_field(factory=set, description="The markets halted now, by symbol: no order is taken there, none resting is executed.")
    kind: MarketKind = public_field(default=MarketKind.PERPETUAL, description="The kind of market its fees are read for.")
    ledger: AbstractPaperLedger = public_field(factory=InMemoryPaperLedger, description="Where its state is kept.")
    liquidity: dict[str, Decimal] = public_field(
        factory=dict,
        description="What one execution takes of a market at most, by symbol; a market left out takes any order whole.",
    )
    position_mode: PositionMode = public_field(
        default=PositionMode.NET, description="Whether it holds one position by market, or a long and a short side by side."
    )
    source: Any = public_field(description="The broker simulated: its prices, and its fees, markets and capabilities if it offers them.")
    starting_cash: Decimal = public_field(default=Decimal(1000), converter=decimal_amount, description="What the account opens with.")

    @staticmethod
    def _reached(order: dict[str, Any], price: Decimal) -> bool:
        """Whether its market's price has reached its trigger: a stop is set off as the price moves against
        what it closes — down for a sale —, a target as it moves its way."""
        trigger = Decimal(order["trigger_price"])
        sells = order["side"] == FillSide.SELL.value
        if order["type"] == OrderType.TAKE_PROFIT_MARKET.value:
            return price >= trigger if sells else price <= trigger
        return price <= trigger if sells else price >= trigger

    def can_spare_reading(self) -> bool:
        """As its source says: its prices are read there, on that account's share."""
        return self.source.can_spare_reading() if isinstance(self.source, AbstractReadingBudget) else True

    def cancel_order(self, symbol: str, client_order_id: str | None = None, external_id: str | None = None) -> None:
        def work(state: PaperAccountState) -> None:
            self._act(state)
            order = self._resting(state, client_order_id, external_id)
            if order is None:
                raise BrokerRefusalException(message=GONE, kind=RefusalKind.GONE)
            self._end(order, CANCELLED)

        self._acting(work)

    def get_name(self) -> str:
        """The broker simulated, then `_paper`: `hyperliquid_paper`."""
        return self.source.get_name() + self.SUFFIX

    def modify_order(self, symbol: str, client_order_id: str, request: OrderRequest) -> AccountOrder:
        def work(state: PaperAccountState) -> AccountOrder:
            self._act(state)
            old = self._resting(state, client_order_id, None)
            if old is None:
                raise BrokerRefusalException(message=NOT_MODIFIABLE, kind=RefusalKind.GONE)
            # Refused, the old one rests as it was: nothing is taken off before the new one is accepted.
            order = self._accepted(state, request, self._price(request.symbol))
            self._end(old, REPLACED)
            state.orders[order["external_id"]] = order
            return self._order_of(order)

        return self._acting(work)

    def place_order(self, request: OrderRequest) -> AccountOrder:
        def work(state: PaperAccountState) -> AccountOrder:
            self._act(state)
            # What the source is asked, asked before anything is written: out of reach, nothing is.
            price = self._price(request.symbol)
            fees = self.read_fees(self.kind)
            order = self._accepted(state, request, price)
            state.orders[order["external_id"]] = order
            if request.type is OrderType.MARKET:
                self._execute(state, order, price, fees)
                if order["status"] == OrderStatus.OPEN.value:
                    self._end(order, NOT_FILLED_WHOLE)
            return self._order_of(order)

        return self._acting(work)

    def read_allowance(self) -> ActionAllowance:
        state = self._read()
        return ActionAllowance(used=state.actions, allowed=self._allowed(state))

    # Account
    def read_balance(self) -> AccountBalance:
        state = self._read()
        open_gain = Decimal(0)
        for book, position in state.positions.items():
            open_gain += Decimal(position["quantity"]) * (self._price(book.split("|")[0]) - Decimal(position["entry_price"]))
        return AccountBalance(equity=state.cash + open_gain, currency_code=state.currency_code, available=state.cash, read_at=self.clock())

    def read_capabilities(self) -> BrokerCapabilities:
        if isinstance(self.source, AbstractCapabilityReader):
            return self.source.read_capabilities()
        return BrokerCapabilities(can_short=True, max_leverage=1)

    def read_fees(self, kind: MarketKind) -> BrokerFees:
        if isinstance(self.source, AbstractFeeReader):
            return self.source.read_fees(kind)
        return BrokerFees(currency_code=self.currency_code, maker_rate=Decimal(0), taker_rate=Decimal(0))

    def read_fills(self, date_from: datetime, date_to: datetime | None = None) -> list[AccountFill]:
        fills = [self._fill_of(fill) for fill in self._read().fills]
        return [fill for fill in fills if fill.date_executed >= date_from and (date_to is None or fill.date_executed <= date_to)]

    def read_leverage(self, symbol: str) -> int | None:
        return self._read().leverages.get(symbol)

    def read_markets(self) -> list[ListedMarket]:
        return self.source.read_markets() if isinstance(self.source, AbstractMarketListReader) else []

    def read_open_orders(self) -> list[AccountOrder]:
        return [self._order_of(order) for order in self._read().orders.values() if order["status"] == OrderStatus.OPEN.value]

    def read_order(self, symbol: str, client_order_id: str) -> AccountOrder | None:
        state = self._read()
        found = [order for order in state.orders.values() if order["client_order_id"] == client_order_id]
        # Two orders under one name — a sender that sent twice —: the one still there, else the latest.
        found.sort(key=lambda order: (order["status"] == OrderStatus.OPEN.value, int(order["external_id"])))
        return self._order_of(found[-1]) if found else None

    def read_positions(self) -> list[AccountPosition]:
        state = self._read()
        positions = []
        for book, position in state.positions.items():
            symbol = book.split("|")[0]
            quantity = Decimal(position["quantity"])
            entry = Decimal(position["entry_price"])
            try:
                price: Decimal | None = self._price(symbol)
            except BrokerException:
                # Held all the same: its price is what is unknown now, not the position.
                price = None
            positions.append(AccountPosition(
                symbol=symbol,
                side=PositionSide.LONG if quantity > 0 else PositionSide.SHORT,
                quantity=abs(quantity),
                currency_code=state.currency_code,
                entry_price=entry,
                mark_price=price,
                unrealized_pnl=None if price is None else quantity * (price - entry),
                leverage=state.leverages.get(symbol),
            ))
        return positions

    # The broker simulated
    def read_price(self, symbol: str) -> Decimal:
        return self._price(symbol)

    def read_prices(self, symbols: list[str]) -> dict[str, Decimal]:
        return self.source.read_prices(symbols)

    def seed(self, positions: list[AccountPosition]) -> bool:
        """An account never opened here made to hold what it held before it was
        simulated here — each position at its entry price —, its cash what it
        starts with. Whether it was: one already opened is left as it is."""
        if self.ledger.load(self.account) is not None:
            return False
        state = PaperAccountState(cash=self.starting_cash, currency_code=self.currency_code)
        for position in positions:
            book = self._book(position.symbol, position.side.value)
            held = Decimal(state.positions.get(book, {}).get("quantity", "0"))
            entry = Decimal(state.positions.get(book, {}).get("entry_price", "0"))
            total = held + position.signed_quantity()
            if total == 0:
                state.positions.pop(book, None)
                continue
            # Several of one market are one position there: their average, as a broker would hold it.
            price = position.entry_price or Decimal(0)
            state.positions[book] = {
                "quantity": plain(total),
                "entry_price": plain((abs(held) * entry + position.quantity * price) / (abs(held) + position.quantity) if (held >= 0) == (position.signed_quantity() >= 0) else price),
            }
        self.ledger.save(self.account, state)
        return True

    def set_leverage(self, symbol: str, leverage: int) -> None:
        def work(state: PaperAccountState) -> None:
            self._act(state)
            market = self._market(symbol)
            most = [self.read_capabilities().max_leverage] + ([market.max_leverage] if market is not None and market.max_leverage is not None else [])
            if leverage < 1 or leverage > min(most):
                raise BrokerRefusalException(message=f"Invalid leverage value: {leverage}.")
            state.leverages[symbol] = leverage

        self._acting(work)

    def settle_market(self, symbol: str, price: Decimal) -> list[AccountFill]:
        """What a broker does of a market it settles: every order resting there
        taken off, every position closed at that price, at no fee and by no
        order. What was closed; an account holding nothing there is left as it
        is. The orders resting are not looked at against the prices first, as
        any other call does: the price now may already be another one."""
        state = self.ledger.load(self.account)
        if state is None:
            return []
        for order in state.orders.values():
            if order["symbol"] == symbol and order["status"] == OrderStatus.OPEN.value:
                self._end(order, SETTLED)
        settled = []
        for book in [book for book in state.positions if book.split("|")[0] == symbol]:
            position = state.positions.pop(book)
            held = Decimal(position["quantity"])
            realized = held * (price - Decimal(position["entry_price"]))
            state.cash += realized
            settled.append(self._keep_fill(state, symbol, FillSide.SELL if held > 0 else FillSide.BUY, abs(held), price, Decimal(0), realized))
        self._save(state)
        return [self._fill_of(fill) for fill in settled]

    def _accepted(self, state: PaperAccountState, request: OrderRequest, price: Decimal) -> dict[str, Any]:
        """The order a request makes at that price, once nothing refuses it: a market halted, its market's
        smallest order, a trigger its price has not passed."""
        if request.expires_at is not None and self.clock() > request.expires_at:
            raise BrokerRefusalException(message=EXPIRED, kind=RefusalKind.EXPIRED)
        if request.symbol in self.halted:
            raise BrokerRefusalException(message=HALTED)
        position_side = None if request.position_side is None else request.position_side.value
        self._book(request.symbol, position_side)
        market = self._market(request.symbol)
        if market is not None and market.min_notional is not None and request.quantity * price < market.min_notional and not self._closes_whole(state, request, position_side):
            raise BrokerRefusalException(message=f"Order must have minimum value of ${plain(market.min_notional)}.")
        state.sequence += 1
        order = {
            "external_id": str(state.sequence),
            "client_order_id": request.client_order_id,
            "symbol": request.symbol,
            "side": request.side.value,
            "type": request.type.value,
            "quantity": plain(request.quantity),
            "trigger_price": None if request.trigger_price is None else plain(request.trigger_price),
            "reduce_only": request.reduce_only,
            "position_side": position_side,
            "status": OrderStatus.OPEN.value,
            "filled_quantity": "0",
            "average_price": None,
            "reason": None,
            "triggered": False,
            "date_updated": self.clock().isoformat(),
        }
        if request.type is not OrderType.MARKET and self._reached(order, price):
            state.sequence -= 1
            raise BrokerRefusalException(message=INVALID_TRIGGER)
        return order

    def _act(self, state: PaperAccountState) -> None:
        """One action counted. Past what the account may send, refused unless the last one is `PACE_SECONDS`
        old — a refusal counting for nothing."""
        now = self.clock().timestamp()
        allowed = self._allowed(state)
        if allowed is not None and state.actions >= allowed and state.last_action_at is not None and now - state.last_action_at < self.PACE_SECONDS:
            raise BrokerRefusalException(message=RATE_LIMITED, kind=RefusalKind.RATE_LIMITED)
        state.actions += 1
        state.last_action_at = now

    def _acting(self, work: Callable[[PaperAccountState], T]) -> T:
        """An action on the account. What it did is kept; so is a refusal — the action is counted, and the
        resting orders the prices set off on the way are executed. A source out of reach midway keeps
        nothing: an order is never left half made."""
        state = self._open()
        try:
            result = work(state)
        except BrokerRefusalException:
            self._save(state)
            raise
        self._save(state)
        return result

    def _allowed(self, state: PaperAccountState) -> int | None:
        return None if self.allowance is None else self.allowance + int(state.volume)

    def _book(self, symbol: str, position_side: str | None) -> str:
        """Where an order's position is kept: its market, or one side of it on an account holding both."""
        if self.position_mode is PositionMode.NET:
            return symbol
        if position_side is None:
            raise BrokerRefusalException(message="An account holding a long and a short side by side is told which side an order trades.")
        return f"{symbol}|{position_side}"

    def _closes_whole(self, state: PaperAccountState, request: OrderRequest, position_side: str | None) -> bool:
        """Whether an order only reduces the position it trades against, and all of it: the one order a market
        takes under its smallest — a position worth less than it is closed whole, never in part."""
        if not request.reduce_only:
            return False
        held = Decimal(state.positions.get(self._book(request.symbol, position_side), {}).get("quantity", "0"))
        return held != 0 and (held > 0) == (request.side is FillSide.SELL) and request.quantity >= abs(held)

    def _end(self, order: dict[str, Any], reason: str) -> None:
        """An order no longer at the broker, filled in part or not at all."""
        order["status"] = OrderStatus.CANCELLED.value
        order["reason"] = reason
        order["date_updated"] = self.clock().isoformat()

    def _execute(self, state: PaperAccountState, order: dict[str, Any], price: Decimal, fees: BrokerFees) -> None:
        """What the market takes of an order now, at that price: its position moved, its fee paid — at those
        fees, read before anything moved —, a fill written. An order that only reduces is cut to what it may reduce, and ends with nothing left to."""
        book = self._book(order["symbol"], order["position_side"])
        held = Decimal(state.positions.get(book, {}).get("quantity", "0"))
        buys = order["side"] == FillSide.BUY.value
        left = Decimal(order["quantity"]) - Decimal(order["filled_quantity"])
        # An account holding both sides never turns one over: an order against a side reduces it, no further.
        bounded = order["reduce_only"] or (self.position_mode is PositionMode.HEDGE and (held > 0) == (not buys) and held != 0)
        if order["reduce_only"] and (held == 0 or (held > 0) == buys):
            self._end(order, REDUCE_ONLY)
            return
        take = min(left, abs(held)) if bounded else left
        limit = self.liquidity.get(order["symbol"])
        if limit is not None:
            take = min(take, decimal_amount(limit, "liquidity"))
        if take <= 0:
            return
        signed = take if buys else -take
        entry = Decimal(state.positions.get(book, {}).get("entry_price", "0"))
        realized: Decimal | None = None
        if held == 0 or (held > 0) == (signed > 0):
            # Opened or added to: the entry is the average of what is held.
            total = held + signed
            entry = (held * entry + signed * price) / total
        else:
            # Reduced, closed, or turned over: what is closed is realized at this price.
            closed = min(abs(signed), abs(held))
            realized = closed * (price - entry) * (1 if held > 0 else -1)
            total = held + signed
            if abs(signed) > abs(held):
                entry = price
        if total == 0:
            state.positions.pop(book, None)
        else:
            state.positions[book] = {"quantity": plain(total), "entry_price": plain(entry)}
        fee = fees.of(price * take, take)
        state.cash += (realized or Decimal(0)) - fee
        state.volume += price * take
        self._keep_fill(state, order["symbol"], FillSide(order["side"]), take, price, fee, realized, order)
        filled = Decimal(order["filled_quantity"])
        average = Decimal(order["average_price"] or "0")
        order["average_price"] = plain((filled * average + take * price) / (filled + take))
        order["filled_quantity"] = plain(filled + take)
        order["date_updated"] = self.clock().isoformat()
        if filled + take >= Decimal(order["quantity"]):
            order["status"] = OrderStatus.FILLED.value
        elif bounded and total == 0:
            # Nothing left to reduce: what it asked beyond is dropped.
            self._end(order, REDUCE_ONLY)

    def _fill_of(self, fill: dict[str, Any]) -> AccountFill:
        return AccountFill(
            external_id=fill["external_id"],
            order_id=fill["order_id"],
            client_order_id=fill["client_order_id"],
            symbol=fill["symbol"],
            side=FillSide(fill["side"]),
            quantity=fill["quantity"],
            price=fill["price"],
            fee=fill["fee"],
            fee_currency_code=self.currency_code,
            realized_pnl=fill["realized_pnl"],
            # One kept by an older version says nothing of it.
            settlement=fill.get("settlement", False),
            date_executed=datetime.fromisoformat(fill["date_executed"]),
            data=dict(fill),
        )

    def _keep_fill(
        self, state: PaperAccountState, symbol: str, side: FillSide, quantity: Decimal, price: Decimal, fee: Decimal, realized: Decimal | None, order: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """One execution kept among the account's: that order's, or the market's settlement where none asked for it."""
        state.sequence += 1
        fill = {
            "external_id": f"{self.get_name()}-{state.sequence}",
            "order_id": None if order is None else order["external_id"],
            "client_order_id": None if order is None else order["client_order_id"],
            "symbol": symbol,
            "side": side.value,
            "quantity": plain(quantity),
            "price": plain(price),
            "fee": plain(fee),
            "realized_pnl": None if realized is None else plain(realized),
            "settlement": order is None,
            "date_executed": self.clock().isoformat(),
        }
        state.fills.append(fill)
        return fill

    def _market(self, symbol: str) -> ListedMarket | None:
        return next((market for market in self.read_markets() if market.symbol == symbol), None)

    # What follows is the simulation itself.
    def _open(self) -> PaperAccountState:
        """The account as the ledger holds it — opened with its starting cash the first time —, its resting
        orders looked at against the prices now."""
        state = self.ledger.load(self.account) or PaperAccountState(cash=self.starting_cash, currency_code=self.currency_code)
        self._set_off(state)
        return state

    def _order_of(self, order: dict[str, Any]) -> AccountOrder:
        return AccountOrder(
            external_id=order["external_id"],
            client_order_id=order["client_order_id"],
            symbol=order["symbol"],
            side=FillSide(order["side"]),
            type=OrderType(order["type"]),
            quantity=order["quantity"],
            trigger_price=order["trigger_price"],
            reduce_only=order["reduce_only"],
            position_side=None if order["position_side"] is None else PositionSide(order["position_side"]),
            status=OrderStatus(order["status"]),
            filled_quantity=order["filled_quantity"],
            average_price=order["average_price"],
            reason=order["reason"],
            date_updated=datetime.fromisoformat(order["date_updated"]),
            data=dict(order),
        )

    def _price(self, symbol: str) -> Decimal:
        return decimal_amount(self.source.read_price(symbol), "price")

    def _read(self) -> PaperAccountState:
        """The account read: what its resting orders became at the prices now is kept."""
        state = self._open()
        self._save(state)
        return state

    def _resting(self, state: PaperAccountState, client_order_id: str | None, external_id: str | None) -> dict[str, Any] | None:
        for order in state.orders.values():
            if order["status"] != OrderStatus.OPEN.value:
                continue
            if (external_id is not None and order["external_id"] == external_id) or (client_order_id is not None and order["client_order_id"] == client_order_id):
                return order
        return None

    def _save(self, state: PaperAccountState) -> None:
        ended = sorted((order for order in state.orders.values() if order["status"] != OrderStatus.OPEN.value), key=lambda order: int(order["external_id"]))
        for order in ended[: max(0, len(ended) - self.KEPT)]:
            del state.orders[order["external_id"]]
        state.fills = state.fills[-self.KEPT:]
        self.ledger.save(self.account, state)

    def _set_off(self, state: PaperAccountState) -> None:
        """Its resting orders looked at against the prices now, the oldest first: one whose trigger is reached
        is executed, and goes on being until it is filled — on a market halted, none is. Prices out of reach,
        nothing moves this time."""
        resting = sorted(
            (order for order in state.orders.values() if order["status"] == OrderStatus.OPEN.value and order["symbol"] not in self.halted),
            key=lambda order: int(order["external_id"]),
        )
        if not resting:
            return
        try:
            prices = self.source.read_prices(sorted({order["symbol"] for order in resting}))
        except BrokerException:
            return
        fees: BrokerFees | None = None
        for order in resting:
            if order["trigger_price"] is None:
                # An order at the market resting: one an older version left half made, its source out of reach
                # midway. Ended as it would have been — what the market did not take of it, dropped.
                self._end(order, NOT_FILLED_WHOLE)
                continue
            price = prices.get(order["symbol"])
            if price is None:
                continue
            price = decimal_amount(price, "price")
            if order["triggered"] or self._reached(order, price):
                if fees is None:
                    try:
                        fees = self.read_fees(self.kind)
                    except BrokerException:
                        return
                order["triggered"] = True
                self._execute(state, order, price, fees)
