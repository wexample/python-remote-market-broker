from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar, TypeVar
from urllib.parse import quote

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
from wexample_remote_market_broker.const.alpaca import (
    ALPACA_ACTIVITIES_PAGE,
    ALPACA_CRYPTO_CLASS,
    ALPACA_CRYPTO_MAKER_RATE,
    ALPACA_CRYPTO_TAKER_RATE,
    ALPACA_CURRENCY,
    ALPACA_DATA_URL,
    ALPACA_ENDED,
    ALPACA_FRACTIONAL_NOTIONAL,
    ALPACA_HTTP_NOT_FOUND,
    ALPACA_HTTP_RATE_LIMITED,
    ALPACA_HTTP_UNPROCESSABLE,
    ALPACA_KEY,
    ALPACA_KEY_HEADER,
    ALPACA_LIMIT,
    ALPACA_MARGINABLE_LEVERAGE,
    ALPACA_NAME,
    ALPACA_OPEN,
    ALPACA_ORDERS_PAGE,
    ALPACA_PAIR_SEPARATOR,
    ALPACA_QUANTITY_DECIMALS,
    ALPACA_SECRET_HEADER,
    ALPACA_STATUS_FILLED,
    ALPACA_STATUS_REJECTED,
    ALPACA_STOCK_FEED,
    ALPACA_STOCK_MAKER_RATE,
    ALPACA_STOCK_TAKER_RATE,
    ALPACA_STOP,
    ALPACA_URL,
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
from wexample_remote_market_broker.helper.alpaca import (
    alpaca_instant,
    alpaca_moment,
    alpaca_order_type,
    alpaca_price,
    alpaca_time_in_force,
    alpaca_wire_type,
    alpaca_words,
    counts_quantity,
    is_crypto,
    names_unknown_order,
    same_market,
)
from wexample_remote_market_broker.helper.amount import decimal_amount, plain

T = TypeVar("T")

# What an order ended with less than it asked is said to be, where the answer to its sending already says so.
NOT_FILLED_WHOLE = "not filled whole"

# What is hidden of an answer quoted in a message: the key it was asked with.
REDACTED = "[redacted]"


@base_class
class AlpacaBroker(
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
    AbstractGateway,
):
    """An account at Alpaca — shares, and the cryptos it lists —, read and acted
    on with the account's key on its trading API (`base_url`: the live
    account's address unless said, a paper one's for a paper key), its prices
    read on Alpaca's market data API with the same key.

    Without a key and its secret nothing is asked: every call is refused as
    not configured.

    Every request goes through the gateway's transport: what observes it
    (wexample-remote's ReportingTransport) sees each reading and each action.

    How it keeps the contract of an order sent:

    - an order is named after its sender's `client_order_id` (Alpaca's own
      `client_order_id`), and read back by it, whatever became of the answer;
    - an answer saying no (HTTP 4xx) is a refusal, in Alpaca's words, nothing
      done; an answer that did not come, a 5xx, or one that cannot be read,
      says nothing — the order may be there;
    - what an order traded is what Alpaca says it did (`filled_qty`, at
      `filled_avg_price`), never what its status lets suppose.

    An order at the market is a `market` order, for the day on a share. A stop
    is a `stop` order. Alpaca takes no order going to the market once a price
    is touched: a target is a `limit` order at its trigger price, and a limit
    order reads back as a target. One waiting for its price stays until taken
    off (`gtc`) — but for a fraction of a share, which Alpaca takes for the
    day only.

    Alpaca fills after it answers: an order at the market comes back `open`,
    and is read back for what it traded. It keeps no deadline for a request
    (`expires_at` is not sent; one already past when it is to be sent is
    refused here) and no order that only reduces (`reduce_only` is not sent,
    and every order comes back without it).

    Numbers are read as the text Alpaca wrote, the prices of its market data —
    JSON numbers — included: none goes through a float."""

    NAME: ClassVar[str] = ALPACA_NAME
    KEY: ClassVar[str] = ALPACA_KEY
    # How long what the account may do and the markets listed are kept.
    CAPABILITIES_SECONDS: ClassVar[float] = 3600.0
    MARKETS_SECONDS: ClassVar[float] = 3600.0
    api_key: str | None = public_field(default=None, repr=False, description="The key's id; none, nothing is asked.")
    api_secret: str | None = public_field(default=None, repr=False, description="Its secret: never logged.")
    base_url: str | None = public_field(default=ALPACA_URL, description="Alpaca's trading API: the live account's unless said, https://paper-api.alpaca.markets for a paper key.")
    clock: Callable[[], datetime] = public_field(factory=lambda: (lambda: datetime.now(UTC)), description="What time it is.")
    prices_seconds: float = public_field(default=1.0, description="How long a market's price is kept before it is read again.")
    _capabilities: tuple[float, BrokerCapabilities] | None = private_field(default=None, description="What the account may do as last read, and when.")
    _markets: list[ListedMarket] = private_field(factory=list, description="Its markets, as listed.")
    _markets_at: float | None = private_field(default=None, description="When they were listed.")
    _prices: dict[str, tuple[float, Decimal]] = private_field(factory=dict, description="Each market's price as last read, and when.")

    @staticmethod
    def _fill_of(fill: dict[str, Any]) -> AccountFill:
        """A `FILL` activity. Alpaca charges no commission on it — the regulators'
        fees come as activities of their own — and says nothing of the name its
        order was sent under."""
        return AccountFill(
            external_id=str(fill["id"]),
            order_id=None if fill.get("order_id") is None else str(fill["order_id"]),
            client_order_id=None,
            symbol=fill["symbol"],
            # A short sale is a sale: `sell_short`.
            side=FillSide.BUY if fill["side"] == "buy" else FillSide.SELL,
            quantity=fill["qty"],
            price=fill["price"],
            fee="0",
            fee_currency_code=ALPACA_CURRENCY,
            date_executed=alpaca_moment(fill["transaction_time"]),
            data=fill,
        )

    @staticmethod
    def _market_of(asset: dict[str, Any]) -> ListedMarket:
        """An asset as a market: a crypto at its own smallest order and steps; a share
        from a dollar where Alpaca sells it in fractions — counted to the last
        decimal Alpaca keeps of a quantity —, a whole one otherwise."""
        symbol = asset["symbol"]
        if asset.get("class") == ALPACA_CRYPTO_CLASS:
            base, _, quote_asset = symbol.partition(ALPACA_PAIR_SEPARATOR)
            return ListedMarket(
                symbol=symbol,
                base_asset=base,
                quote_asset=quote_asset or ALPACA_CURRENCY,
                kind=MarketKind.SPOT,
                min_quantity=asset.get("min_order_size"),
                quantity_step=asset.get("min_trade_increment"),
                price_step=asset.get("price_increment"),
                data=asset,
            )
        fractionable = bool(asset.get("fractionable"))
        return ListedMarket(
            symbol=symbol,
            base_asset=symbol,
            quote_asset=ALPACA_CURRENCY,
            kind=MarketKind.STOCK,
            min_notional=ALPACA_FRACTIONAL_NOTIONAL if fractionable else None,
            min_quantity=None if fractionable else "1",
            # A step is what lets an order be sized there at all: a fraction is counted to Alpaca's last decimal.
            quantity_step=Decimal(1).scaleb(-ALPACA_QUANTITY_DECIMALS) if fractionable else "1",
            max_leverage=ALPACA_MARGINABLE_LEVERAGE if asset.get("marginable") else None,
            data=asset,
        )

    @staticmethod
    def _position_of(position: dict[str, Any]) -> AccountPosition:
        return AccountPosition(
            symbol=position["symbol"],
            side=PositionSide.SHORT if position.get("side") == "short" else PositionSide.LONG,
            # A short one is told under zero.
            quantity=abs(decimal_amount(position["qty"], "qty")),
            currency_code=ALPACA_CURRENCY,
            entry_price=position.get("avg_entry_price"),
            mark_price=position.get("current_price"),
            unrealized_pnl=position.get("unrealized_pl"),
            data=position,
        )

    def cancel_order(self, symbol: str, client_order_id: str | None = None, external_id: str | None = None) -> None:
        """Taken off by Alpaca's id, read by its sender's name where that id is not
        known. Alpaca answers that it took the request: the order may be read
        `open` a moment more, until it is off."""
        order_id = external_id
        if order_id is None:
            if client_order_id is None:
                raise BrokerRefusalException(message="An order is taken off by its sender's name for it, or by Alpaca's id.")
            order_id = str(self._known(client_order_id)["id"])
        self._act("DELETE", self._order_path(order_id), "the taking off of an order", gone=(ALPACA_HTTP_NOT_FOUND, ALPACA_HTTP_UNPROCESSABLE))

    def check_status(self) -> RemoteStatus:
        if not self._is_configured():
            return RemoteStatus.unconfigured("No Alpaca key id or secret.")
        account = self._get("/v2/account", timeout=min(self.timeout or self.CHECK_TIMEOUT, self.CHECK_TIMEOUT))
        if account.get("account_blocked") is True:
            return RemoteStatus.down("Alpaca blocked the account.")
        if account.get("status") != "ACTIVE":
            return RemoteStatus.down(f"The account is {account.get('status') or 'unknown'}.")
        return RemoteStatus.up("A paper account." if "paper" in str(self.base_url) else None)

    def get_key(self) -> str:
        return self.KEY

    def get_label(self) -> str:
        return "Alpaca account"

    def get_name(self) -> str:
        return self.NAME

    def modify_order(self, symbol: str, client_order_id: str, request: OrderRequest) -> AccountOrder:
        """Alpaca's own replacing of an order (`PATCH`), under the new name: one
        action, after the order was read by its old name for Alpaca's id of it.
        Alpaca answers that it took the request — the old order is `replaced`
        a moment later, or filled first, the new one then rejected.

        A replacing keeps the order's kind, side and market, and says only what
        changes: its price, and its quantity where it differs — Alpaca lets
        none of a fraction of a share be changed."""
        self._check_deadline(request)
        kind, price_field = self._kind_of(request)
        if price_field is None:
            raise BrokerRefusalException(message="An order at the market waits for nothing: it is not replaced at Alpaca.")
        old = self._known(client_order_id)
        status = str(old.get("status"))
        if status in ALPACA_ENDED:
            raise BrokerRefusalException(message=f"Order {client_order_id} is {status} at Alpaca: no longer there to replace.", kind=RefusalKind.GONE)
        if old.get("type") != kind or old.get("side") != request.side.value or not same_market(str(old.get("symbol")), request.symbol):
            raise BrokerRefusalException(
                message=f"Alpaca replaces an order by one of its kind, side and market: {client_order_id} is a {old.get('type')} {old.get('side')} of {old.get('symbol')}."
            )
        payload: dict[str, Any] = {price_field: plain(alpaca_price(request.trigger_price, is_crypto(request.symbol)))}
        if self._read("an order", lambda: None if old.get("qty") is None else decimal_amount(old["qty"], "qty")) != request.quantity:
            payload["qty"] = self._quantity(request)
        if request.client_order_id is not None:
            payload["client_order_id"] = request.client_order_id
        try:
            said = self._act("PATCH", self._order_path(str(old["id"])), "the replacing of an order", payload, gone=(ALPACA_HTTP_NOT_FOUND,))
        except BrokerRefusalException as refusal:
            # Alpaca does not say why in a way to rely on: whether the order ended meanwhile is read.
            if refusal.kind is RefusalKind.OTHER and refusal.data.get("status") == ALPACA_HTTP_UNPROCESSABLE and self._has_ended(client_order_id):
                raise BrokerRefusalException(message=refusal.render_message(), kind=RefusalKind.GONE) from refusal
            raise
        return self._placed(said, "the replacing of an order")

    # Actions
    def place_order(self, request: OrderRequest) -> AccountOrder:
        self._check_deadline(request)
        kind, price_field = self._kind_of(request)
        payload: dict[str, Any] = {
            "symbol": request.symbol,
            "qty": self._quantity(request),
            "side": request.side.value,
            "type": kind,
            "time_in_force": alpaca_time_in_force(request.symbol, request.type, request.quantity),
        }
        if price_field is not None:
            payload[price_field] = plain(alpaca_price(request.trigger_price, is_crypto(request.symbol)))
        if request.client_order_id is not None:
            payload["client_order_id"] = request.client_order_id
        return self._placed(self._act("POST", "/v2/orders", "an order", payload), "an order")

    # Readings
    def read_balance(self) -> AccountBalance:
        """Alpaca's `equity` — cash and positions at their last price —, its `cash` as what is available."""
        account = self._get("/v2/account")
        return self._read("/v2/account", lambda: AccountBalance(
            equity=account["equity"],
            currency_code=account.get("currency") or ALPACA_CURRENCY,
            available=account.get("cash"),
            read_at=self.clock(),
            data=account,
        ))

    def read_capabilities(self) -> BrokerCapabilities:
        """What the account itself may do, as Alpaca says it: whether it sells short
        (`shorting_enabled`), how far it is lent (`multiplier`). Kept an hour.
        One net position a market; the orders sent from here."""
        stamp = self.clock().timestamp()
        if self._capabilities is None or not 0 <= stamp - self._capabilities[0] < self.CAPABILITIES_SECONDS:
            account = self._get("/v2/account")

            def build() -> BrokerCapabilities:
                leverage = int(decimal_amount(account.get("multiplier") or "1", "multiplier"))
                return BrokerCapabilities(
                    can_short=account.get("shorting_enabled") is True,
                    position_modes=[PositionMode.NET],
                    max_leverage=leverage,
                    margin_modes=[MarginMode.CROSS] if leverage > 1 else [MarginMode.CASH],
                    order_types=[OrderType.MARKET, OrderType.STOP_MARKET, OrderType.TAKE_PROFIT_MARKET],
                )

            self._capabilities = (stamp, self._read("/v2/account", build))
        return self._capabilities[1]

    def read_fees(self, kind: MarketKind) -> BrokerFees:
        """Alpaca's published fees, its API not saying them: no commission on shares,
        a first-tier 0.15 % maker and 0.25 % taker on cryptos."""
        if kind is MarketKind.STOCK:
            return BrokerFees(maker_rate=ALPACA_STOCK_MAKER_RATE, taker_rate=ALPACA_STOCK_TAKER_RATE, currency_code=ALPACA_CURRENCY)
        if kind is MarketKind.SPOT:
            return BrokerFees(maker_rate=ALPACA_CRYPTO_MAKER_RATE, taker_rate=ALPACA_CRYPTO_TAKER_RATE, currency_code=ALPACA_CURRENCY)
        raise BrokerException(message=f"Alpaca trades shares and cryptos, not {kind.value} markets.")

    def read_fills(self, date_from: datetime, date_to: datetime | None = None) -> list[AccountFill]:
        """Its `FILL` activities, oldest first, `ALPACA_ACTIVITIES_PAGE` an answer: a
        full one asks for the next, after its last activity."""
        query: dict[str, Any] = {"direction": "asc", "page_size": ALPACA_ACTIVITIES_PAGE, "after": alpaca_instant(date_from)}
        if date_to is not None:
            query["until"] = alpaca_instant(date_to)
        fills: dict[str, AccountFill] = {}
        while True:
            page = self._get("/v2/account/activities/FILL", query)
            known = len(fills)
            for fill in self._read("/v2/account/activities/FILL", lambda page=page: [self._fill_of(activity) for activity in page]):
                fills.setdefault(fill.external_id, fill)
            # A full page giving nothing new would be asked for again and again.
            if len(page) < ALPACA_ACTIVITIES_PAGE or len(fills) == known:
                break
            query["page_token"] = page[-1]["id"]
        return list(fills.values())

    def read_markets(self) -> list[ListedMarket]:
        """Its assets active and tradable, kept an hour: the list is long."""
        stamp = self.clock().timestamp()
        if self._markets_at is None or not 0 <= stamp - self._markets_at < self.MARKETS_SECONDS:
            assets = self._get("/v2/assets", {"status": "active"})
            self._markets = self._read("/v2/assets", lambda: [self._market_of(asset) for asset in assets if asset.get("tradable")])
            self._markets_at = stamp
        return list(self._markets)

    def read_open_orders(self) -> list[AccountOrder]:
        """Every order still at Alpaca, the oldest first, `ALPACA_ORDERS_PAGE` an
        answer. One asked for an amount in dollars has no quantity to tell: it
        is left out — none is sent so from here."""
        query: dict[str, Any] = {"status": "open", "limit": ALPACA_ORDERS_PAGE, "direction": "asc"}
        orders: dict[str, dict[str, Any]] = {}
        while True:
            page = self._get("/v2/orders", query)
            known = len(orders)
            for order in page:
                orders.setdefault(str(self._read("/v2/orders", lambda order=order: order["id"])), order)
            if len(page) < ALPACA_ORDERS_PAGE or len(orders) == known:
                break
            query["after_order_id"] = page[-1]["id"]
        return [self._order_of(order, "/v2/orders", resting=True) for order in orders.values() if order.get("qty") is not None]

    def read_order(self, symbol: str, client_order_id: str) -> AccountOrder | None:
        order = self._find(client_order_id)
        return None if order is None else self._order_of(order, "an order")

    def read_positions(self) -> list[AccountPosition]:
        positions = self._get("/v2/positions")
        return self._read("/v2/positions", lambda: [self._position_of(position) for position in positions if decimal_amount(position["qty"], "qty") != 0])

    def read_price(self, symbol: str) -> Decimal:
        """The last trade, on the market data API: a share's on the IEX feed, a crypto's on Alpaca's own."""
        known = self._kept_price(symbol)
        if known is not None:
            return known
        if is_crypto(symbol):
            said = self._get("/v1beta3/crypto/us/latest/trades", {"symbols": symbol}, ALPACA_DATA_URL)
            trade = self._read(f"the price of {symbol}", lambda: (said.get("trades") or {}).get(symbol))
        else:
            said = self._get(f"/v2/stocks/{quote(symbol, safe='')}/trades/latest", {"feed": ALPACA_STOCK_FEED}, ALPACA_DATA_URL)
            trade = self._read(f"the price of {symbol}", lambda: said.get("trade"))
        if not isinstance(trade, dict) or trade.get("p") is None:
            raise BrokerException(message=f"Alpaca has no price for {symbol}.")
        return self._keep_price(symbol, trade["p"])

    def read_prices(self, symbols: list[str]) -> dict[str, Decimal]:
        """One answer for the shares asked, one for the cryptos. A market without a
        price is left out; where Alpaca refuses them all for one of them, each
        is asked on its own."""
        prices: dict[str, Decimal] = {}
        asked = []
        for symbol in dict.fromkeys(symbols):
            known = self._kept_price(symbol)
            if known is None:
                asked.append(symbol)
            else:
                prices[symbol] = known
        for group, path, query in (
            ([symbol for symbol in asked if not is_crypto(symbol)], "/v2/stocks/trades/latest", {"feed": ALPACA_STOCK_FEED}),
            ([symbol for symbol in asked if is_crypto(symbol)], "/v1beta3/crypto/us/latest/trades", {}),
        ):
            if not group:
                continue
            try:
                said = self._get(path, {"symbols": ",".join(group), **query}, ALPACA_DATA_URL)
                trades = self._read(path, lambda said=said: dict(said.get("trades") or {}))
            except BrokerException as failure:
                if failure.data.get("status") not in (400, ALPACA_HTTP_NOT_FOUND, ALPACA_HTTP_UNPROCESSABLE):
                    raise
                for symbol in group:
                    try:
                        prices[symbol] = self.read_price(symbol)
                    except BrokerException:
                        continue
                continue
            for symbol in group:
                trade = trades.get(symbol)
                if isinstance(trade, dict) and trade.get("p") is not None:
                    prices[symbol] = self._keep_price(symbol, trade["p"])
        return prices

    # The wire
    def _act(self, method: str, path: str, subject: str, payload: dict[str, Any] | None = None, gone: tuple[int, ...] = ()) -> Any:
        """An action sent. A refusal is raised only where Alpaca said no — a 4xx, in its
        own words; `gone`, the statuses that say the order named is no longer
        there. No answer, a 5xx, or one that cannot be read, says nothing of
        whether it was done."""
        response = self._send(method, self._url(path), **({} if payload is None else {"json": payload}))
        status = response.status_code
        if 400 <= status < 500:
            try:
                words = alpaca_words(response.json(parse_float=Decimal))
            except ValueError:
                words = None
            if status == ALPACA_HTTP_RATE_LIMITED:
                raise BrokerRefusalException(message=self._safe(words or "Rate limited by Alpaca."), kind=RefusalKind.RATE_LIMITED, data={"status": status})
            raise BrokerRefusalException(
                message=self._safe(words or response.text[:500] or f"HTTP {status}"),
                kind=RefusalKind.GONE if status in gone else RefusalKind.OTHER,
                data={"status": status},
            )
        if not 200 <= status < 300:
            raise BrokerException(message=self._safe(f"Alpaca answered {status} to {subject}: {response.text[:200]}"), data={"status": status})
        return self._json(response, subject) if response.content else None

    def _check_deadline(self, request: OrderRequest) -> None:
        """Alpaca keeps no deadline for a request: one past its own when it is to be sent is not sent."""
        if request.expires_at is not None and self.clock() > request.expires_at:
            raise BrokerRefusalException(message="The request is past the moment it could still be taken: not sent to Alpaca.", kind=RefusalKind.EXPIRED)

    def _find(self, client_order_id: str) -> dict[str, Any] | None:
        """The order its sender named so, as Alpaca tells it; none only where Alpaca
        says it never heard of that name. Any other answer that is not the
        order says nothing: read as none, an order there would be sent twice."""
        path = "/v2/orders:by_client_order_id"
        response = self._send("GET", self._url(path), params={"client_order_id": client_order_id})
        if response.status_code == ALPACA_HTTP_NOT_FOUND:
            try:
                words = alpaca_words(response.json(parse_float=Decimal))
            except ValueError:
                words = None
            if names_unknown_order(words):
                return None
        if response.status_code != 200:
            raise BrokerException(message=self._safe(f"Alpaca refused {path}: HTTP {response.status_code} {response.text[:200]}"), data={"status": response.status_code})
        order = self._json(response, path)
        if not isinstance(order, dict):
            raise BrokerException(message=f"Alpaca's answer to {path} cannot be read.")
        return order

    def _get(self, path: str, query: dict[str, Any] | None = None, base: str | None = None, timeout: float | None = None) -> Any:
        """A reading: anything but its answer, given with HTTP 200, fails it."""
        # Its own copy: a reading of several pages changes its query from one to the next.
        response = self._send("GET", self._url(path, base), timeout, params=dict(query or {}))
        if response.status_code != 200:
            raise BrokerException(message=self._safe(f"Alpaca refused {path}: HTTP {response.status_code} {response.text[:200]}"), data={"status": response.status_code})
        return self._json(response, path)

    def _has_ended(self, client_order_id: str) -> bool:
        """Whether Alpaca says the order named has ended; not known, it is not said so."""
        try:
            order = self._find(client_order_id)
        except BrokerException:
            return False
        return order is not None and str(order.get("status")) in ALPACA_ENDED

    def _headers(self) -> dict[str, str]:
        if not self._is_configured():
            raise BrokerNotConfiguredException(message="Alpaca is not configured: a key id and its secret are needed.")
        return {ALPACA_KEY_HEADER: str(self.api_key), ALPACA_SECRET_HEADER: str(self.api_secret)}

    def _is_configured(self) -> bool:
        return bool(self.api_key) and bool(self.api_secret)

    def _json(self, response: requests.Response, subject: str) -> Any:
        """An answer's JSON, its numbers as the text Alpaca wrote: a price given as a number goes through no float."""
        try:
            return response.json(parse_float=Decimal)
        except ValueError as error:
            raise BrokerException(message=f"Alpaca's answer to {subject} cannot be read.") from error

    def _keep_price(self, symbol: str, price: Any) -> Decimal:
        kept = self._read(f"the price of {symbol}", lambda: decimal_amount(price, "price"))
        self._prices[symbol] = (self.clock().timestamp(), kept)
        return kept

    def _kept_price(self, symbol: str) -> Decimal | None:
        """A market's price read a moment ago: a simulated account looking at its resting orders, then at
        what it holds, asks once."""
        known = self._prices.get(symbol)
        if known is not None and 0 <= self.clock().timestamp() - known[0] < self.prices_seconds:
            return known[1]
        return None

    # What an order is, there and here
    def _kind_of(self, request: OrderRequest) -> tuple[str, str | None]:
        """The Alpaca order a request is sent as, and the price it waits for: a stop's
        `stop_price`, a target's `limit_price`; none at the market."""
        kind = alpaca_wire_type(request.type)
        if kind is None:
            raise BrokerRefusalException(message=f"Orders of type {request.type.value} are not sent to Alpaca from here.")
        if kind == ALPACA_STOP:
            return kind, "stop_price"
        return kind, "limit_price" if kind == ALPACA_LIMIT else None

    def _known(self, client_order_id: str) -> dict[str, Any]:
        """An order named for an action, as Alpaca holds it: one it never heard of is not there to act on."""
        order = self._find(client_order_id)
        if order is None:
            raise BrokerRefusalException(message=f"Alpaca knows no order named {client_order_id}.", kind=RefusalKind.GONE)
        if not order.get("id"):
            raise BrokerException(message="Alpaca's answer to an order cannot be read: it has no id.")
        return order

    def _order_of(self, order: dict[str, Any], subject: str, resting: bool = False, placed: bool = False) -> AccountOrder:
        """An order as Alpaca tells it, in the contract's words. What it traded is what
        Alpaca says it did: filled whole by that, it is filled whatever its
        status; ended with less, it is no longer there with what it traded —
        refused where Alpaca rejected it whole.

        `resting`, Alpaca listed it among its open orders: it is there, whatever
        the word. `placed`, the answer to its sending: one already ended with
        less is said not filled whole."""
        status = str(order.get("status"))

        def build() -> AccountOrder:
            asked = decimal_amount(order["qty"], "qty")
            filled = decimal_amount(order.get("filled_qty") or "0", "filled_qty")
            reason = None
            if filled >= asked:
                state = OrderStatus.FILLED
            elif status in ALPACA_ENDED:
                if status == ALPACA_STATUS_REJECTED and filled == 0:
                    state, reason = OrderStatus.REFUSED, status
                elif placed:
                    state, reason = OrderStatus.CANCELLED, NOT_FILLED_WHOLE
                else:
                    state, reason = OrderStatus.CANCELLED, f"{status}, {NOT_FILLED_WHOLE}" if status == ALPACA_STATUS_FILLED else status
            elif status in ALPACA_OPEN or resting:
                state = OrderStatus.OPEN
            else:
                raise ValueError(f"an order said {status}")
            kind = str(order.get("type") or order.get("order_type"))
            order_type = alpaca_order_type(kind, order.get("limit_price") is not None)
            trigger = order.get("limit_price") if order_type is OrderType.TAKE_PROFIT_MARKET else order.get("stop_price")
            return AccountOrder(
                external_id=str(order["id"]),
                client_order_id=order.get("client_order_id"),
                symbol=order["symbol"],
                side=FillSide.BUY if order["side"] == "buy" else FillSide.SELL,
                type=order_type,
                quantity=asked,
                filled_quantity=filled,
                average_price=order.get("filled_avg_price") if filled > 0 else None,
                trigger_price=None if order_type is OrderType.MARKET else trigger,
                # Alpaca holds no order as only reducing.
                reduce_only=False,
                status=state,
                reason=reason,
                date_updated=self.clock() if order.get("updated_at") is None else alpaca_moment(order["updated_at"]),
                data=order,
            )

        return self._read(subject, build)

    def _order_path(self, order_id: str) -> str:
        return f"/v2/orders/{quote(order_id, safe='')}"

    def _placed(self, said: Any, subject: str) -> AccountOrder:
        """How Alpaca says it holds an order just sent — an answer that is no order says nothing of it."""
        if not isinstance(said, dict):
            raise BrokerException(message=f"Alpaca's answer to {subject} cannot be read.")
        return self._order_of(said, subject, placed=True)

    def _quantity(self, request: OrderRequest) -> str:
        if not counts_quantity(request.quantity):
            raise BrokerRefusalException(message=f"{plain(request.quantity)} is no quantity of {request.symbol}: Alpaca counts {ALPACA_QUANTITY_DECIMALS} decimals at most.")
        return plain(request.quantity)

    def _read(self, subject: str, build: Callable[[], T]) -> T:
        """What an answer says, made of it: one that has not what is read of it cannot be read."""
        try:
            return build()
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise BrokerException(message=f"Alpaca's answer to {subject} cannot be read: {type(error).__name__} {error}.") from error

    def _safe(self, text: str) -> str:
        """A text that may quote an answer, without the key it was asked with."""
        for secret in (self.api_secret, self.api_key):
            if secret:
                text = text.replace(str(secret), REDACTED)
        return text

    def _send(self, method: str, url: str, timeout: float | None = None, **kwargs: Any) -> requests.Response:
        """A request signed with the account's key; without it, nothing leaves."""
        headers = self._headers()
        try:
            return self.send(method, url, headers=headers, timeout=self.timeout if timeout is None else timeout, **kwargs)
        except requests.RequestException as error:
            raise BrokerException(message=self._safe(f"Alpaca is out of reach: {error}")) from error

    def _url(self, path: str, base: str | None = None) -> str:
        """An address of the trading API, or of `base`. No address set is no live one by default."""
        address = base or self.base_url
        if not address:
            raise BrokerNotConfiguredException(message="Alpaca is not configured: no address of its trading API.")
        return f"{str(address).rstrip('/')}{path}"
