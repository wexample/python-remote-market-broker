from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar

import requests
from wexample_api.common.abstract_gateway import AbstractGateway
from wexample_helpers.classes.field import public_field
from wexample_helpers.classes.private_field import private_field
from wexample_helpers.decorator.base_class import base_class
from wexample_remote.common.abstract_remote import AbstractRemote
from wexample_remote.common.remote_status import RemoteStatus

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
from wexample_remote_market_broker.classes.account_balance import AccountBalance
from wexample_remote_market_broker.classes.account_fill import AccountFill
from wexample_remote_market_broker.classes.account_order import AccountOrder
from wexample_remote_market_broker.classes.account_position import AccountPosition
from wexample_remote_market_broker.classes.broker_capabilities import BrokerCapabilities
from wexample_remote_market_broker.classes.broker_fees import BrokerFees
from wexample_remote_market_broker.classes.listed_market import ListedMarket
from wexample_remote_market_broker.classes.order_request import OrderRequest
from wexample_remote_market_broker.const.okx import (
    OKX_ACCOUNT_TYPES,
    OKX_ALGO_CANCELED,
    OKX_ALGO_FAILED,
    OKX_ALGO_TYPES,
    OKX_ALGO_WAITING,
    OKX_AT_MARKET,
    OKX_CONDITIONAL,
    OKX_CURRENCY,
    OKX_FILLS_PAGE,
    OKX_FUTURES,
    OKX_INSTRUMENT_LIVE,
    OKX_KEY,
    OKX_LISTED_TYPES,
    OKX_LONG,
    OKX_MARKET_IOC,
    OKX_MARKET_TYPES,
    OKX_NAME,
    OKX_NAME_PATTERN,
    OKX_NET,
    OKX_NOT_FOUND,
    OKX_OK,
    OKX_ORDERS_PAGE,
    OKX_READ_ONLY,
    OKX_SHORT,
    OKX_SPOT,
    OKX_STATE_FILLED,
    OKX_STATE_LIVE,
    OKX_STATE_PARTIAL,
    OKX_SWAP,
    OKX_URL,
)
from wexample_remote_market_broker.enums.fill_side import FillSide
from wexample_remote_market_broker.enums.margin_mode import MarginMode
from wexample_remote_market_broker.enums.market_kind import MarketKind
from wexample_remote_market_broker.enums.order_status import OrderStatus
from wexample_remote_market_broker.enums.order_type import OrderType
from wexample_remote_market_broker.enums.position_mode import PositionMode
from wexample_remote_market_broker.enums.position_side import PositionSide
from wexample_remote_market_broker.enums.refusal_kind import RefusalKind
from wexample_remote_market_broker.exception.broker_exception import BrokerException
from wexample_remote_market_broker.exception.broker_not_configured_exception import (
    BrokerNotConfiguredException,
)
from wexample_remote_market_broker.exception.broker_refusal_exception import (
    BrokerRefusalException,
)
from wexample_remote_market_broker.helper.amount import decimal_amount, plain
from wexample_remote_market_broker.helper.okx import (
    okx_closes,
    okx_contract,
    okx_contracts,
    okx_decimal,
    okx_instrument_type,
    okx_is_unknown,
    okx_milliseconds,
    okx_moment,
    okx_named_already,
    okx_pair,
    okx_position_mode,
    okx_position_side,
    okx_query,
    okx_refusal_kind,
    okx_signature,
    okx_tick,
    okx_timestamp,
    okx_trigger_of,
)

# What an order at the market that ended with less than it asked is said to have ended for, as every broker here says it.
NOT_FILLED_WHOLE = "not filled whole"

# What is shown in place of a credential an answer would quote.
REDACTED = "[redacted]"


@base_class
class OkxBroker(
    AbstractRemote,
    AbstractAccountBalanceReader,
    AbstractPositionReader,
    AbstractFillReader,
    AbstractPriceReader,
    AbstractMarketListReader,
    AbstractFeeReader,
    AbstractCapabilityReader,
    AbstractOrderGateway,
    AbstractOrderReader,
    AbstractLeverageGateway,
    AbstractGateway,
):
    """An account at OKX: its perpetual swaps, read and acted on with an API key,
    its secret and its passphrase — each request signed with the secret.

    Without them it reads what is public — prices, markets — and nothing else:
    every other reading and every action is refused as not configured, and
    nothing is sent. Every request goes through the gateway's transport.

    What it lists is OKX's live spot pairs and swaps, under OKX's own names
    (`BTC-USDT`, `BTC-USDT-SWAP`). What it reads of the account — positions,
    fills, orders — and what it places are its swaps', and among them those
    whose contract is worth so much of their asset (`ctVal`, a linear swap):
    every quantity here is in that asset, OKX's sizes in contracts brought to
    it both ways, exactly. A swap worth so many dollars a contract (an inverse
    one) is listed without a step, never traded from here, and left out of
    what is read: its size in its asset moves with its price.

    How it keeps the contract of an order sent:

    - an order is named after its sender's `client_order_id` — OKX's `clOrdId`,
      or `algoClOrdId` for one waiting for a trigger — and read back by it,
      whichever of the two it is;
    - an order at the market is taken at once within OKX's price limits, what
      is left dropped (`optimal_limit_ioc`); what it traded is then read back
      from OKX — its own filled size and average price;
    - one waiting for a trigger is an algo order (`conditional`), a market
      order once set off; what it traded is what the order it made traded;
    - the request's expiry is OKX's `expTime`, and nothing is sent past it —
      OKX says it holds to it for plain orders alone;
    - an answer saying no is a refusal, nothing done; an answer that did not
      come, cannot be read, or says OKX timed out, says nothing — the order
      may be there.

    OKX renames no resting order: one is replaced by taking it off, then
    placing the new one — refused then, the old one is gone, and said so."""

    NAME: ClassVar[str] = OKX_NAME
    KEY: ClassVar[str] = OKX_KEY
    # How long the markets listed and the account's rates are kept; how soon a market not found is looked for again.
    MARKETS_SECONDS: ClassVar[float] = 3600.0
    MARKETS_RETRY_SECONDS: ClassVar[float] = 60.0
    FEES_SECONDS: ClassVar[float] = 3600.0
    # How many times an order at the market just placed is read while OKX has not ended it.
    PLACED_READINGS: ClassVar[int] = 2
    # How many orders' names are remembered for the fills they are found by.
    NAMES_KEPT: ClassVar[int] = 10_000
    algo_types: tuple[str, ...] = public_field(
        default=OKX_ALGO_TYPES,
        description="The kinds of order waiting for a price listed among its resting orders, each asked for by itself: a stop or a target, both in one, a trigger, a trailing stop.",
    )
    api_key: str | None = public_field(default=None, repr=False, description="The account's API key.")
    api_secret: str | None = public_field(default=None, repr=False, description="What its requests are signed with: never logged.")
    clock: Callable[[], datetime] = public_field(factory=lambda: (lambda: datetime.now(UTC)), description="What time it is.")
    demo: bool = public_field(default=False, description="Whether the account is one of OKX's demo trading: each request then says so.")
    margin_mode: MarginMode = public_field(default=MarginMode.CROSS, description="What backs its positions (`tdMode`): the whole account, or the margin set aside for each.")
    passphrase: str | None = public_field(default=None, repr=False, description="The passphrase the key was made with: never logged.")
    position_mode: PositionMode = public_field(
        default=PositionMode.NET, description="How the account holds positions at OKX: their sum, or a long and a short side by side (`posSide`)."
    )
    prices_seconds: float = public_field(default=1.0, description="How long a market's price is kept before it is read again.")
    trigger_on: str = public_field(default="last", description="The price an order waiting for a trigger is set off by: OKX's `last`, `mark` or `index`.")
    triggered_grace: float = public_field(
        default=10.0, description="How long, in seconds, an order set off is waited for what it traded to show before what OKX says is taken as all of it."
    )
    url: str = public_field(default=OKX_URL, description="OKX's API as the account's region serves it: `https://eea.okx.com` for one opened in Europe.")
    _fees: dict[str, tuple[float, BrokerFees]] = private_field(factory=dict, description="The account's rates by kind of instrument, as last read, and when.")
    _markets: dict[str, dict[str, Any]] = private_field(factory=dict, description="OKX's instruments, by name: what a contract is worth, the steps, and the market listed.")
    _markets_at: float | None = private_field(default=None, description="When they were listed.")
    _names: dict[str, str | None] = private_field(factory=dict, description="The name of what set each order off, by OKX's id of the order.")
    _prices: dict[str, tuple[float, Decimal]] = private_field(factory=dict, description="Each market's price as last read, and when.")

    @staticmethod
    def _market_of(kind: str, instrument: dict[str, Any]) -> dict[str, Any]:
        """An instrument as it is kept: how much of its asset a contract is worth, the
        steps its sizes and prices move by, and the market listed while it is
        live. A spot pair is sized in its asset; a swap in contracts, its
        smallest order and its step brought to the asset."""
        live = instrument.get("state") == OKX_INSTRUMENT_LIVE
        tick = okx_decimal(instrument.get("tickSz"))
        least, lot = okx_decimal(instrument.get("minSz")), okx_decimal(instrument.get("lotSz"))
        kept: dict[str, Any] = {"type": kind, "contract": None, "lot": None, "tick": None if tick is None else decimal_amount(tick, "tickSz"), "listed": None}
        if kind == OKX_SPOT:
            if live:
                kept["listed"] = ListedMarket(
                    symbol=instrument["instId"],
                    base_asset=instrument.get("baseCcy") or "",
                    quote_asset=instrument.get("quoteCcy") or "",
                    kind=MarketKind.SPOT,
                    min_quantity=least,
                    quantity_step=lot,
                    price_step=tick,
                    data=instrument,
                )
            return kept
        contract = okx_contract(instrument)
        step = None if lot is None else decimal_amount(lot, "lotSz")
        kept["contract"] = contract
        kept["lot"] = step
        if live:
            base, quote = okx_pair(instrument)
            kept["listed"] = ListedMarket(
                symbol=instrument["instId"],
                base_asset=base,
                quote_asset=quote,
                kind=MarketKind.PERPETUAL,
                min_quantity=None if contract is None or least is None else decimal_amount(least, "minSz") * contract,
                quantity_step=None if contract is None or step is None or step <= 0 else step * contract,
                price_step=tick,
                max_leverage=okx_decimal(instrument.get("lever")),
                data=instrument,
            )
        return kept

    @staticmethod
    def _said(response: requests.Response) -> dict[str, Any] | None:
        """What an answer says, when it can be read."""
        try:
            said = response.json()
        except ValueError:
            return None
        return said if isinstance(said, dict) else None

    @staticmethod
    def _turned(rate: str, name: str) -> Decimal:
        """A rate as it is counted here: what OKX writes negative is charged."""
        turned = -decimal_amount(rate, name)
        return Decimal(0) if turned == 0 else turned

    def cancel_order(self, symbol: str, client_order_id: str | None = None, external_id: str | None = None) -> None:
        """By its name where it has one — a name is one order's, whichever kind it is —,
        by OKX's id else. OKX keeps the orders waiting for a trigger apart from
        the others: it is asked for one first, and for a plain order when it
        holds no such one."""
        self._keys()
        if client_order_id is None and external_id is None:
            raise BrokerRefusalException(message="An order is taken off by its sender's name for it, or by OKX's id.")
        if client_order_id is not None and re.fullmatch(OKX_NAME_PATTERN, client_order_id) is None:
            raise BrokerRefusalException(message=f"OKX holds no order under the name {client_order_id}: it takes no such name.", kind=RefusalKind.GONE)
        waiting = {"algoId": external_id} if client_order_id is None else {"algoClOrdId": client_order_id}
        try:
            self._act("/api/v5/trade/cancel-algos", [{"instId": symbol, **waiting}], names_an_order=True)
            return
        except BrokerRefusalException as refusal:
            if refusal.kind is not RefusalKind.GONE:
                raise
        resting = {"ordId": external_id} if client_order_id is None else {"clOrdId": client_order_id}
        self._act("/api/v5/trade/cancel-order", {"instId": symbol, **resting}, names_an_order=True)

    def check_status(self) -> RemoteStatus:
        """Whether OKX knows the key, and what would keep the account from being run:
        a key that may do more than read is said, as is an account holding
        positions otherwise than this broker is set for."""
        if not self._configured():
            return RemoteStatus.unconfigured("No OKX API key, secret or passphrase.")
        account = (self._get("/api/v5/account/config", timeout=min(self.timeout or self.CHECK_TIMEOUT, self.CHECK_TIMEOUT)) or [{}])[0]
        said = []
        if account.get("perm") != OKX_READ_ONLY:
            said.append(f"The key may do more than read: {account.get('perm') or 'unknown'}.")
        held = okx_position_mode(account)
        if held is not self.position_mode:
            said.append(f"The account holds positions in {held.value} mode at OKX, this broker is set for {self.position_mode.value}: its orders would be refused.")
        return RemoteStatus.up(" ".join(said) or None)

    def get_base_url(self) -> str | None:
        return self.url

    def get_key(self) -> str:
        return self.KEY

    def get_label(self) -> str:
        return "OKX account"

    def get_name(self) -> str:
        return self.NAME

    def modify_order(self, symbol: str, client_order_id: str, request: OrderRequest) -> AccountOrder:
        """OKX changes a resting order under the name it has, never under another: the
        old one is taken off, then the new one placed. What could not be sent is
        refused before the old one is touched, and a refusal to take it off
        leaves it as it was. Once it is off, a refusal of the new one is told as
        the old one `gone` — it rests no more —, in OKX's words for refusing the
        new."""
        self._keys()
        wire = self._wire(request, self._swap(request.symbol))
        self._in_time(request.expires_at)
        self.cancel_order(symbol, client_order_id=client_order_id)
        try:
            return self._place(request, wire)
        except BrokerRefusalException as refusal:
            raise BrokerRefusalException(message=str(refusal), kind=RefusalKind.GONE, data=dict(refusal.data)) from refusal

    # Actions
    def place_order(self, request: OrderRequest) -> AccountOrder:
        self._keys()
        return self._place(request, self._wire(request, self._swap(request.symbol)))

    def read_balance(self) -> AccountBalance:
        """OKX's own `totalEq`, in US dollars: every currency the account holds, at OKX's prices."""
        rows = self._get("/api/v5/account/balance")
        if not rows:
            raise BrokerException(message="OKX answered no account.")
        account = rows[0]
        stamp = okx_decimal(account.get("uTime"))
        return AccountBalance(
            equity=okx_decimal(account.get("totalEq")) or "0",
            currency_code=OKX_CURRENCY,
            read_at=self.clock() if stamp is None else okx_moment(stamp),
            data=account,
        )

    def read_capabilities(self) -> BrokerCapabilities:
        """Its swaps sold short as bought, up to 100×; an account in long/short mode
        holds both sides of a market at once (net mode its default)."""
        return BrokerCapabilities(
            can_short=True,
            position_modes=[PositionMode.NET, PositionMode.HEDGE],
            max_leverage=100,
            margin_modes=[MarginMode.CROSS, MarginMode.ISOLATED, MarginMode.CASH],
            order_types=[OrderType.MARKET, OrderType.LIMIT, OrderType.STOP_MARKET, OrderType.STOP_LIMIT, OrderType.TAKE_PROFIT_MARKET],
        )

    def read_fees(self, kind: MarketKind) -> BrokerFees:
        """The account's own tier, kept an hour: a simulated account on this one asks
        them at each fill. A contract margined in USDT says its own rates; OKX
        writes a charge negative."""
        instrument_type = {MarketKind.SPOT: OKX_SPOT, MarketKind.PERPETUAL: OKX_SWAP, MarketKind.FUTURE: OKX_FUTURES}.get(kind)
        if instrument_type is None:
            raise BrokerException(message=f"OKX trades spot, perpetuals and futures, not {kind.value} markets.")
        stamp = self.clock().timestamp()
        known = self._fees.get(instrument_type)
        if known is None or not 0 <= stamp - known[0] < self.FEES_SECONDS:
            rows = self._get("/api/v5/account/trade-fee", {"instType": instrument_type})
            if not rows:
                raise BrokerException(message="OKX answered no fee.")
            maker = okx_decimal(rows[0].get("makerU")) or okx_decimal(rows[0].get("maker"))
            taker = okx_decimal(rows[0].get("takerU")) or okx_decimal(rows[0].get("taker"))
            if maker is None or taker is None:
                raise BrokerException(message="OKX answered no fee.")
            known = (stamp, BrokerFees(maker_rate=self._turned(maker, "maker"), taker_rate=self._turned(taker, "taker"), currency_code=OKX_CURRENCY))
            self._fees[instrument_type] = known
        return known[1]

    def read_fills(self, date_from: datetime, date_to: datetime | None = None) -> list[AccountFill]:
        """Its swaps' fills, three months back at most — OKX's own limit —, newest
        first there and a page after another: `after` asks for the older ones."""
        fills: list[tuple[tuple[datetime, int, str], AccountFill]] = []
        for instrument_type in OKX_ACCOUNT_TYPES:
            query: dict[str, Any] = {"instType": instrument_type, "begin": okx_milliseconds(date_from), "limit": OKX_FILLS_PAGE}
            if date_to is not None:
                query["end"] = okx_milliseconds(date_to)
            for row in self._pages("/api/v5/trade/fills-history", query, "billId", OKX_FILLS_PAGE):
                fill = self._fill_of(instrument_type, row)
                if fill is not None:
                    bill = str(row.get("billId", ""))
                    fills.append(((fill.date_executed, int(bill) if bill.isdigit() else 0, fill.external_id), fill))
        return [fill for _, fill in sorted(fills, key=lambda dated: dated[0])]

    def read_leverage(self, symbol: str) -> int | None:
        """What the market is set at on the margin this account is held on; none where
        its two sides are set apart, or at what is no whole number."""
        rows = self._get("/api/v5/account/leverage-info", {"instId": symbol, "mgnMode": self._trade_mode(acting=False)})
        levers = {okx_decimal(row.get("lever")) for row in rows if row.get("instId", symbol) == symbol} - {None}
        if len(levers) != 1:
            return None
        lever = decimal_amount(levers.pop(), "lever")
        return int(lever) if lever == lever.to_integral_value() else None

    # Readings
    def read_markets(self) -> list[ListedMarket]:
        """Its spot pairs and its swaps live now."""
        self._list_markets()
        return [market["listed"] for market in self._markets.values() if market["listed"] is not None]

    def read_open_orders(self) -> list[AccountOrder]:
        """Every order resting on its swaps: the plain ones, and those waiting for a
        price — a stop or a target, both in one, a trigger, a trailing stop —,
        each kind asked for in turn."""
        orders = []
        held = self._holdings()
        for row in self._pages("/api/v5/trade/orders-pending", {"instType": OKX_SWAP, "limit": OKX_ORDERS_PAGE}, "ordId", OKX_ORDERS_PAGE):
            contract = self._contract(row["instId"])
            if contract is not None:
                orders.append(self._plain_order_of(row, contract))
        for kind in self.algo_types:
            for row in self._pages("/api/v5/trade/orders-algo-pending", {"ordType": kind, "instType": OKX_SWAP, "limit": OKX_ORDERS_PAGE}, "algoId", OKX_ORDERS_PAGE):
                contract = self._contract(row["instId"])
                asked = None if contract is None else self._asked(row, contract, held)
                if asked is not None:
                    orders.append(self._algo_order_of(row, contract, asked))
        return orders

    def read_order(self, symbol: str, client_order_id: str) -> AccountOrder | None:
        """The order named so, a plain one or one waiting for a trigger — a name is
        looked for among the first, then among the others; None when OKX knows
        it among neither."""
        if re.fullmatch(OKX_NAME_PATTERN, client_order_id) is None:
            return None
        plain_order = self._plain(symbol, name=client_order_id)
        if plain_order is not None:
            return plain_order
        rows = self._get("/api/v5/trade/order-algo", {"algoClOrdId": client_order_id}, missing=OKX_NOT_FOUND) or []
        if not rows:
            return None
        contract = self._sized(rows[0]["instId"])
        asked = self._asked(rows[0], contract, self._holdings())
        if asked is None:
            raise BrokerException(message=f"OKX does not say how much the order {client_order_id} asks.")
        return self._algo_order_of(rows[0], contract, asked)

    def read_position_mode(self) -> PositionMode:
        """As the account is set at OKX (`posMode`): long/short mode, a long and a short side by side; else net."""
        rows = self._get("/api/v5/account/config")
        if not rows:
            raise BrokerException(message="OKX answered no account.")
        return okx_position_mode(rows[0])

    def read_positions(self) -> list[AccountPosition]:
        """What it holds on its swaps, in their asset. In net mode a short is a
        negative size; in long/short mode the side says it."""
        positions = []
        for row in self._get("/api/v5/account/positions", {"instType": OKX_SWAP}):
            size = okx_decimal(row.get("pos"))
            held = Decimal(0) if size is None else decimal_amount(size, "pos")
            if held == 0:
                continue
            contract = self._contract(row["instId"])
            if contract is None:
                continue
            short = row.get("posSide") == OKX_SHORT or held < 0
            positions.append(AccountPosition(
                symbol=row["instId"],
                side=PositionSide.SHORT if short else PositionSide.LONG,
                quantity=abs(held) * contract,
                currency_code=row.get("ccy") or OKX_CURRENCY,
                entry_price=okx_decimal(row.get("avgPx")),
                mark_price=okx_decimal(row.get("markPx")),
                unrealized_pnl=okx_decimal(row.get("upl")),
                leverage=okx_decimal(row.get("lever")),
                data=row,
            ))
        return positions

    def read_price(self, symbol: str) -> Decimal:
        """The market's last trade, public; kept a moment — an account simulated on
        these prices looks at its resting orders each time it is asked something."""
        stamp = self.clock().timestamp()
        known = self._prices.get(symbol)
        if known is None or not 0 <= stamp - known[0] < self.prices_seconds:
            rows = self._get("/api/v5/market/ticker", {"instId": symbol}, signed=False)
            last = okx_decimal(rows[0].get("last")) if rows else None
            if last is None:
                raise BrokerException(message=f"OKX has no price for {symbol}.")
            known = (stamp, decimal_amount(last, "last"))
            self._prices[symbol] = known
        return known[1]

    def read_prices(self, symbols: list[str]) -> dict[str, Decimal]:
        """Several pairs, or several swaps, are one answer — every one's last trade —;
        a market alone of its kind is asked by itself."""
        stamp = self.clock().timestamp()
        prices: dict[str, Decimal] = {}
        asked: dict[str, list[str]] = {}
        for symbol in dict.fromkeys(symbols):
            known = self._prices.get(symbol)
            if known is not None and 0 <= stamp - known[0] < self.prices_seconds:
                prices[symbol] = known[1]
            else:
                asked.setdefault(okx_instrument_type(symbol), []).append(symbol)
        for instrument_type, markets in asked.items():
            if instrument_type in OKX_LISTED_TYPES and len(markets) > 1:
                for ticker in self._get("/api/v5/market/tickers", {"instType": instrument_type}, signed=False):
                    last = okx_decimal(ticker.get("last"))
                    if last is not None and "instId" in ticker:
                        self._prices[ticker["instId"]] = (stamp, decimal_amount(last, "last"))
                prices.update({symbol: self._prices[symbol][1] for symbol in markets if symbol in self._prices and self._prices[symbol][0] == stamp})
                continue
            for symbol in markets:
                try:
                    prices[symbol] = self.read_price(symbol)
                except BrokerException:
                    continue
        return {symbol: prices[symbol] for symbol in symbols if symbol in prices}

    def set_leverage(self, symbol: str, leverage: int) -> None:
        """One setting by market on the margin this account is held on. On its own
        margin, an account holding both sides sets each: OKX keeps them apart
        there."""
        self._keys()
        mode = self._trade_mode(acting=True)
        sides: tuple[str | None, ...] = (None,)
        if self.margin_mode is MarginMode.ISOLATED and self.position_mode is PositionMode.HEDGE:
            sides = (OKX_LONG, OKX_SHORT)
        for side in sides:
            self._act("/api/v5/account/set-leverage", {"instId": symbol, "lever": str(int(leverage)), "mgnMode": mode, **({} if side is None else {"posSide": side})})

    def _act(self, path: str, body: Any, names_an_order: bool = False, expires_at: datetime | None = None) -> dict[str, Any]:
        """An action, signed and sent: what OKX says of it, when it took it. A refusal
        is raised only where OKX said no — by a code of its own, the order's
        (`sCode`) before the answer's. No answer, one that cannot be read, a
        server error, a code saying OKX timed out: nothing is known of whether
        it was done. Only an action naming an order may say that order is
        gone: an order being placed is not there to be."""
        response = self._ask("POST", path, body=body, expires_at=expires_at)
        status = response.status_code
        if status >= 500:
            raise BrokerException(message=f"OKX answered {status} to {path}: {self._safe(response.text[:200])}")
        said = self._said(response) or {}
        rows = said.get("data") if isinstance(said.get("data"), list) else []
        row = rows[0] if rows and isinstance(rows[0], dict) else {}
        code, words = str(said.get("code", "")), str(said.get("msg") or "")
        own = str(row.get("sCode") or "")
        if own not in ("", OKX_OK):
            code, words = own, str(row.get("sMsg") or words)
        if code == OKX_OK and status < 400:
            return row
        if code in ("", OKX_OK):
            if status == 429:
                raise BrokerRefusalException(message="Rate limited by OKX.", kind=RefusalKind.RATE_LIMITED)
            if 400 <= status < 500:
                # Not taken: what it could not read, it did not do.
                raise BrokerRefusalException(message=self._safe(response.text[:500]) or f"HTTP {status}")
            raise BrokerException(message=f"OKX's answer to {path} cannot be read.")
        words = self._safe(words)
        if okx_is_unknown(code, words):
            raise BrokerException(message=f"OKX does not say whether {path} was done: {code} {words}")
        if okx_named_already(code):
            # Nothing new was placed, but one is there under that name: no refusal, which would say none is.
            raise BrokerException(message=f"OKX already holds an order under that name: {code} {words}")
        kind = okx_refusal_kind(code, status)
        if kind is RefusalKind.GONE and not names_an_order:
            kind = RefusalKind.OTHER
        raise BrokerRefusalException(message=words or f"OKX refused {path}: {code}", kind=kind, data={"code": code})

    def _algo_order_of(self, order: dict[str, Any], contract: Decimal, asked: Decimal) -> AccountOrder:
        """An order waiting for a price as OKX tells it, in the contract's words. Waiting
        still, nothing is filled of it. Set off, what it traded is what the
        orders it made traded, read from them."""
        state = str(order.get("state", ""))
        kind, trigger = okx_trigger_of(order)
        filled, average, reason = Decimal(0), None, None
        if state in OKX_ALGO_WAITING:
            status = OrderStatus.OPEN
        else:
            status, filled, average, reason = self._set_off(order, contract, asked)
        position_side = okx_position_side(order.get("posSide"))
        return AccountOrder(
            external_id=okx_decimal(order.get("algoId")),
            client_order_id=okx_decimal(order.get("algoClOrdId")),
            symbol=order["instId"],
            side=FillSide.SELL if order.get("side") == "sell" else FillSide.BUY,
            type=kind,
            quantity=asked,
            filled_quantity=filled,
            average_price=average,
            trigger_price=trigger,
            reduce_only=str(order.get("reduceOnly")).lower() == "true" or okx_closes(str(order.get("side")), position_side),
            position_side=position_side,
            status=status,
            reason=reason,
            date_updated=self._moment(order, "uTime", "cTime"),
            data=order,
        )

    def _ask(
        self,
        method: str,
        path: str,
        query: dict[str, Any] | None = None,
        body: Any = None,
        signed: bool = True,
        expires_at: datetime | None = None,
        timeout: float | None = None,
    ) -> requests.Response:
        """A request sent, signed unless it reads what is public: its moment, its
        method, its path — query included — and its body under the secret, the
        body sent as it was signed. One with a deadline says it to OKX
        (`expTime`) and is not waited for much past it."""
        if signed:
            self._keys()
        request_path = path if not query else f"{path}?{okx_query(query)}"
        text = "" if body is None else json.dumps(body, separators=(",", ":"))
        headers: dict[str, str] = {} if body is None else {"Content-Type": "application/json"}
        if signed:
            timestamp = okx_timestamp(self.clock())
            headers.update({
                "OK-ACCESS-KEY": str(self.api_key),
                "OK-ACCESS-SIGN": okx_signature(str(self.api_secret), timestamp, method, request_path, text),
                "OK-ACCESS-TIMESTAMP": timestamp,
                "OK-ACCESS-PASSPHRASE": str(self.passphrase),
            })
        if self.demo:
            headers["x-simulated-trading"] = "1"
        wait = self.timeout if timeout is None else timeout
        if expires_at is not None:
            headers["expTime"] = str(okx_milliseconds(expires_at))
            left = max(1.0, (okx_milliseconds(expires_at) - okx_milliseconds(self.clock())) / 1000)
            wait = left if not wait else min(wait, left)
        try:
            return self.send(method, f"{self.url.rstrip('/')}{request_path}", headers=headers, timeout=wait, **({} if body is None else {"data": text}))
        except requests.RequestException as error:
            raise BrokerException(message=f"OKX is out of reach: {self._safe(str(error))}") from error

    def _asked(self, order: dict[str, Any], contract: Decimal, held: Callable[[str, PositionSide], Decimal | None]) -> Decimal | None:
        """How much an order waiting for a price asks, in its market's asset. One made to
        close a position whole (`closeFraction`) states no size: it asks what
        that position holds now; none where it holds nothing."""
        size = okx_decimal(order.get("sz"))
        if size is not None and decimal_amount(size, "sz") > 0:
            return decimal_amount(size, "sz") * contract
        fraction = okx_decimal(order.get("closeFraction"))
        if fraction is None:
            return None
        closed = held(order["instId"], PositionSide.LONG if order.get("side") == "sell" else PositionSide.SHORT)
        asked = None if closed is None else closed * decimal_amount(fraction, "closeFraction")
        return asked if asked is not None and asked > 0 else None

    def _configured(self) -> bool:
        return bool(self.api_key) and bool(self.api_secret) and bool(self.passphrase)

    def _contract(self, symbol: str) -> Decimal | None:
        """How much of its asset one contract of a swap is worth; none for what is no swap sized in its asset."""
        market = self._instrument(symbol)
        return None if market is None else market["contract"]

    def _fill_of(self, instrument_type: str, fill: dict[str, Any]) -> AccountFill | None:
        """A fill in the contract's words, its size brought to its market's asset; none
        on a market not sized in it. It is named after its order's sender — or,
        for an order OKX made when one waiting for a trigger was set off, after
        that one's. OKX says a fee charged negative and a rebate positive: the
        other way round from here."""
        contract = self._contract(fill["instId"])
        if contract is None:
            return None
        fee = decimal_amount(okx_decimal(fill.get("fee")) or "0", "fee")
        stamp = okx_decimal(fill.get("ts"))
        order_id = okx_decimal(fill.get("ordId"))
        name = okx_decimal(fill.get("clOrdId"))
        if name is None and order_id is not None:
            name = self._name_of(fill["instId"], order_id)
        return AccountFill(
            external_id=f"{instrument_type}:{fill['instId']}:{fill['tradeId']}",
            order_id=order_id,
            client_order_id=name,
            symbol=fill["instId"],
            side=FillSide.SELL if fill["side"] == "sell" else FillSide.BUY,
            quantity=decimal_amount(fill["fillSz"], "fillSz") * contract,
            price=fill["fillPx"],
            fee=Decimal(0) if fee == 0 else -fee,
            fee_currency_code=fill.get("feeCcy") or "",
            realized_pnl=okx_decimal(fill.get("fillPnl")),
            date_executed=self.clock() if stamp is None else okx_moment(stamp),
            data=fill,
        )

    # The wire
    def _get(self, path: str, query: dict[str, Any] | None = None, signed: bool = True, missing: tuple[str, ...] = (), timeout: float | None = None) -> list[dict[str, Any]] | None:
        """The `data` of a reading, signed unless it reads what is public. An error from
        OKX fails it, but for the codes given as `missing`: none is answered
        then — what was asked for is not there."""
        response = self._ask("GET", path, query=query, signed=signed, timeout=timeout)
        said = self._said(response)
        if said is None:
            raise BrokerException(message=f"OKX answered {response.status_code} to {path}: {self._safe(response.text[:200])}")
        code = str(said.get("code", ""))
        if code in missing:
            return None
        if code != OKX_OK:
            raise BrokerException(message=f"OKX refused {path}: {code or '?'} {self._safe(str(said.get('msg') or ''))}")
        return said["data"] if isinstance(said.get("data"), list) else []

    def _holdings(self) -> Callable[[str, PositionSide], Decimal | None]:
        """What the account holds of a market, one side of it: read once, and only when asked."""
        known: list[dict[tuple[str, PositionSide], Decimal]] = []

        def held(symbol: str, side: PositionSide) -> Decimal | None:
            if not known:
                known.append({(position.symbol, position.side): position.quantity for position in self.read_positions()})
            return known[0].get((symbol, side))

        return held

    def _in_time(self, expires_at: datetime | None) -> None:
        """What may no longer be taken is not sent: OKX holds a plain order to its
        deadline, and says nothing of doing so for one waiting for a trigger."""
        if expires_at is not None and okx_milliseconds(self.clock()) >= okx_milliseconds(expires_at):
            raise BrokerRefusalException(message="Order expired: its deadline was past before it was sent.", kind=RefusalKind.EXPIRED)

    # Its markets
    def _instrument(self, symbol: str) -> dict[str, Any] | None:
        """An instrument as listed; one not found is looked for again a minute after the
        list was made, not an hour: it may have been listed since."""
        self._list_markets()
        if symbol not in self._markets and self.clock().timestamp() - (self._markets_at or 0.0) >= self.MARKETS_RETRY_SECONDS:
            self._list_markets(again=True)
        return self._markets.get(symbol)

    def _keys(self) -> None:
        if not self._configured():
            raise BrokerNotConfiguredException(message="OKX is not configured: an API key, its secret and passphrase are needed.")

    def _list_markets(self, again: bool = False) -> None:
        """Its spot pairs and its swaps, public, kept an hour: whatever their state —
        what an account holds on one no longer live still has a size."""
        stamp = self.clock().timestamp()
        if not again and self._markets_at is not None and 0 <= stamp - self._markets_at < self.MARKETS_SECONDS:
            return
        markets: dict[str, dict[str, Any]] = {}
        for instrument_type in OKX_LISTED_TYPES:
            for instrument in self._get("/api/v5/public/instruments", {"instType": instrument_type}, signed=False):
                markets[instrument["instId"]] = self._market_of(instrument_type, instrument)
        self._markets = markets
        self._markets_at = stamp

    def _moment(self, said: dict[str, Any], *names: str) -> datetime:
        """The first of those moments OKX gives; now, where it gives none."""
        for name in names:
            stamp = okx_decimal(said.get(name))
            if stamp is not None:
                return okx_moment(stamp)
        return self.clock()

    def _name_of(self, symbol: str, order_id: str) -> str | None:
        """The name of what set an order off — one waiting for a trigger, named by its
        sender —, which OKX says on the order and not on its fills. Asked once
        by order: it never changes."""
        if order_id not in self._names:
            rows = self._get("/api/v5/trade/order", {"instId": symbol, "ordId": order_id}, missing=OKX_NOT_FOUND) or []
            if not rows:
                return None
            if len(self._names) >= self.NAMES_KEPT:
                self._names.clear()
            self._names[order_id] = okx_decimal(rows[0].get("algoClOrdId"))
        return self._names[order_id]

    def _pages(self, path: str, query: dict[str, Any], key: str, size: int) -> Iterator[dict[str, Any]]:
        """A list read page after page, newest first: `after` asks for what is older than
        the last one given. A full page asks for the next."""
        after: str | None = None
        while True:
            page = self._get(path, query if after is None else {**query, "after": after}) or []
            yield from page
            last = okx_decimal(page[-1].get(key)) if page else None
            if len(page) < size or last is None or last == after:
                return
            after = last

    def _place(self, request: OrderRequest, wire: dict[str, Any]) -> AccountOrder:
        """An order sent as it was written. At the market, how OKX holds it is read back:
        placing says only that it was taken. Waiting for a trigger, it rests."""
        self._in_time(request.expires_at)
        if request.type is OrderType.MARKET:
            return self._placed(request, self._act("/api/v5/trade/order", wire, expires_at=request.expires_at))
        said = self._act("/api/v5/trade/order-algo", wire, expires_at=request.expires_at)
        return AccountOrder(
            external_id=okx_decimal(said.get("algoId")),
            client_order_id=request.client_order_id,
            symbol=request.symbol,
            side=request.side,
            type=request.type,
            quantity=request.quantity,
            trigger_price=wire.get("slTriggerPx") or wire.get("tpTriggerPx"),
            reduce_only=request.reduce_only,
            position_side=request.position_side if self.position_mode is PositionMode.HEDGE else None,
            status=OrderStatus.OPEN,
            date_updated=self.clock(),
            data=said,
        )

    def _placed(self, request: OrderRequest, said: dict[str, Any]) -> AccountOrder:
        """How OKX holds an order at the market just taken: filled, ended with what the
        book took of it, or — not ended yet, or not shown yet — still there, to
        be read back."""
        order_id = okx_decimal(said.get("ordId"))
        held = None
        for _ in range(self.PLACED_READINGS):
            held = self._plain(request.symbol, order_id=order_id, name=request.client_order_id)
            if held is not None and held.status is not OrderStatus.OPEN:
                break
        if held is None:
            return AccountOrder(
                external_id=order_id,
                client_order_id=request.client_order_id,
                symbol=request.symbol,
                side=request.side,
                type=request.type,
                quantity=request.quantity,
                reduce_only=request.reduce_only,
                position_side=request.position_side if self.position_mode is PositionMode.HEDGE else None,
                status=OrderStatus.OPEN,
                date_updated=self.clock(),
                data=said,
            )
        if held.status is OrderStatus.CANCELLED:
            held.reason = NOT_FILLED_WHOLE
        return held

    def _plain(self, symbol: str, order_id: str | None = None, name: str | None = None) -> AccountOrder | None:
        """A plain order read by OKX's id, by its sender's name else; none when OKX knows no such order."""
        if order_id is None and name is None:
            return None
        rows = self._get("/api/v5/trade/order", {"instId": symbol, **({"clOrdId": name} if order_id is None else {"ordId": order_id})}, missing=OKX_NOT_FOUND) or []
        return self._plain_order_of(rows[0], self._sized(rows[0]["instId"])) if rows else None

    def _plain_order_of(self, order: dict[str, Any], contract: Decimal) -> AccountOrder:
        """A plain order as OKX tells it, in the contract's words: what was filled of it
        is OKX's own running total (`accFillSz`), at its own average price —
        and it is filled only when that total says so."""
        asked = decimal_amount(order["sz"], "sz") * contract
        filled = decimal_amount(okx_decimal(order.get("accFillSz")) or "0", "accFillSz") * contract
        state = str(order.get("state", ""))
        reason = None
        if state in (OKX_STATE_LIVE, OKX_STATE_PARTIAL):
            status = OrderStatus.OPEN
        elif state == OKX_STATE_FILLED and filled >= asked:
            status = OrderStatus.FILLED
        elif state == OKX_STATE_FILLED:
            status, reason = OrderStatus.CANCELLED, f"{state}, {NOT_FILLED_WHOLE}"
        else:
            status, reason = OrderStatus.CANCELLED, okx_decimal(order.get("cancelSourceReason")) or state
        position_side = okx_position_side(order.get("posSide"))
        return AccountOrder(
            external_id=okx_decimal(order.get("ordId")),
            # One OKX made when an order waiting for a trigger was set off goes by that one's name.
            client_order_id=okx_decimal(order.get("clOrdId")) or okx_decimal(order.get("algoClOrdId")),
            symbol=order["instId"],
            side=FillSide.SELL if order.get("side") == "sell" else FillSide.BUY,
            type=OrderType.MARKET if order.get("ordType") in OKX_MARKET_TYPES else OrderType.LIMIT,
            quantity=asked,
            filled_quantity=filled,
            average_price=okx_decimal(order.get("avgPx")) if filled > 0 else None,
            reduce_only=str(order.get("reduceOnly")).lower() == "true" or okx_closes(str(order.get("side")), position_side),
            position_side=position_side,
            status=status,
            reason=reason,
            date_updated=self._moment(order, "uTime", "cTime"),
            data=order,
        )

    def _safe(self, text: str) -> str:
        """What OKX said, without a credential it would quote."""
        for secret in (self.api_secret, self.passphrase, self.api_key):
            if secret and len(secret) >= 6:
                text = text.replace(secret, REDACTED)
        return text

    def _set_off(self, order: dict[str, Any], contract: Decimal, asked: Decimal) -> tuple[OrderStatus, Decimal, Decimal | None, str | None]:
        """What became of an order no longer waiting: how it stands, what it traded and
        at what price on average, and why it ended with less. Each order it made
        is read — OKX's own filled size and average price —, by its fills where
        OKX no longer holds the order. One of them still in the book, it is
        open. What cannot be read yet a moment after it was set off may still
        be on its way (`triggered_grace`)."""
        state = str(order.get("state", ""))
        made = [str(order_id) for order_id in dict.fromkeys([*(order.get("ordIdList") or []), order.get("ordId")]) if okx_decimal(order_id) is not None]
        traded, worth, working, unread = Decimal(0), Decimal(0), False, not made
        for order_id in made:
            child = self._plain(order["instId"], order_id=order_id)
            if child is None:
                filled, average = self._traded(order["instId"], order_id, contract)
                unread = unread or filled == 0
            else:
                filled, average = child.filled_quantity, child.average_price
                working = working or child.status is OrderStatus.OPEN
            if filled > 0 and average is None:
                raise BrokerException(message=f"OKX says no price for what the order {order_id} traded.")
            if filled > 0:
                traded += filled
                worth += filled * average
        average = None if traded == 0 else worth / traded
        if working:
            return OrderStatus.OPEN, traded, average, None
        if traded >= asked:
            return OrderStatus.FILLED, traded, average, None
        if state != OKX_ALGO_CANCELED and unread:
            since = okx_milliseconds(self._moment(order, "triggerTime", "uTime", "cTime"))
            if (okx_milliseconds(self.clock()) - since) / 1000 < self.triggered_grace:
                return OrderStatus.OPEN, traded, average, None
        if state == OKX_ALGO_CANCELED:
            return OrderStatus.CANCELLED, traded, average, state
        if state == OKX_ALGO_FAILED and traded == 0:
            code = okx_decimal(order.get("failCode"))
            return OrderStatus.REFUSED, traded, None, state if code is None else f"{state} {code}"
        return OrderStatus.CANCELLED, traded, average, f"{state}, {NOT_FILLED_WHOLE}"

    def _sized(self, symbol: str) -> Decimal:
        """How much of its asset one contract of a swap is worth, for an order that was asked for by itself."""
        contract = self._contract(symbol)
        if contract is None:
            raise BrokerException(message=f"{symbol} is no swap OKX sizes in its asset: what its orders ask cannot be said in it.")
        return contract

    def _swap(self, symbol: str) -> dict[str, Any]:
        """A swap orders are placed on: refused before anything is sent for what OKX does
        not list, for a spot pair, and for a swap not sized in its asset."""
        market = self._instrument(symbol)
        if market is None:
            raise BrokerRefusalException(message=f"OKX has no market {symbol}.")
        if market["type"] != OKX_SWAP:
            raise BrokerRefusalException(message=f"Spot orders are not placed from here yet: {symbol} is no swap.")
        if market["contract"] is None:
            raise BrokerRefusalException(message=f"{symbol} is not sized in its asset — a contract of it is worth so many dollars —: no order is placed on it from here.")
        return market

    def _trade_mode(self, acting: bool) -> str:
        """The margin its swaps are held on, as OKX names it (`tdMode`, `mgnMode`)."""
        if self.margin_mode is MarginMode.CASH:
            message = "OKX holds a swap on cross or isolated margin, not on cash."
            raise BrokerRefusalException(message=message) if acting else BrokerException(message=message)
        return self.margin_mode.value

    def _traded(self, symbol: str, order_id: str, contract: Decimal) -> tuple[Decimal, Decimal | None]:
        """What an order traded by the account's fills of it, where OKX no longer holds
        the order itself: how much, at what price on average."""
        traded, worth = Decimal(0), Decimal(0)
        for fill in self._pages("/api/v5/trade/fills-history", {"instType": OKX_SWAP, "instId": symbol, "ordId": order_id, "limit": OKX_FILLS_PAGE}, "billId", OKX_FILLS_PAGE):
            size = decimal_amount(fill["fillSz"], "fillSz") * contract
            traded += size
            worth += size * decimal_amount(fill["fillPx"], "fillPx")
        return traded, None if traded == 0 else worth / traded

    # What an order is, there and here
    def _wire(self, request: OrderRequest, market: dict[str, Any]) -> dict[str, Any]:
        """An order as OKX reads it, its size in contracts. Refused before anything is
        sent: a size the swap does not count, a name OKX would not take, a side
        left unsaid on an account holding both, an order said to only reduce
        that would open one."""
        contracts = okx_contracts(request.quantity, market["contract"], market["lot"])
        if contracts is None:
            step = market["contract"] * (market["lot"] or Decimal(1))
            raise BrokerRefusalException(message=f"{plain(request.quantity)} is no size of {request.symbol}: it counts by {plain(step)}.")
        name = request.client_order_id
        if name is not None and re.fullmatch(OKX_NAME_PATTERN, name) is None:
            raise BrokerRefusalException(message=f"{name} is no name OKX takes for an order: letters and figures, thirty-two at most.")
        side = "buy" if request.side is FillSide.BUY else "sell"
        wire: dict[str, Any] = {"instId": request.symbol, "tdMode": self._trade_mode(acting=True), "side": side}
        if self.position_mode is PositionMode.HEDGE:
            if request.position_side is None:
                raise BrokerRefusalException(message="An account holding a long and a short side by side is told which side an order trades.")
            if request.reduce_only and not okx_closes(side, request.position_side):
                raise BrokerRefusalException(message=f"An order only reducing closes its side: a {side} order does not reduce the {request.position_side.value} one.")
            # OKX lets no order closing a side open or grow a position there, whatever it is told.
            wire["posSide"] = OKX_LONG if request.position_side is PositionSide.LONG else OKX_SHORT
        else:
            wire["posSide"] = OKX_NET
            if request.reduce_only:
                wire["reduceOnly"] = True
        wire["sz"] = plain(contracts)
        if request.type is OrderType.MARKET:
            wire["ordType"] = OKX_MARKET_IOC
            if name is not None:
                wire["clOrdId"] = name
            return wire
        if request.type not in (OrderType.STOP_MARKET, OrderType.TAKE_PROFIT_MARKET):
            raise BrokerRefusalException(message=f"Orders of type {request.type.value} are not sent to OKX from here.")
        leg = "sl" if request.type is OrderType.STOP_MARKET else "tp"
        wire["ordType"] = OKX_CONDITIONAL
        wire[f"{leg}TriggerPx"] = plain(okx_tick(request.trigger_price, market["tick"]))
        wire[f"{leg}TriggerPxType"] = self.trigger_on
        wire[f"{leg}OrdPx"] = OKX_AT_MARKET
        if name is not None:
            wire["algoClOrdId"] = name
        return wire
