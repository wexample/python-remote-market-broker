from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, ClassVar
from urllib.parse import urlencode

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
from wexample_remote_market_broker.const.kraken import (
    KRAKEN_ASSET_CLASSES,
    KRAKEN_BUY,
    KRAKEN_CASH,
    KRAKEN_DEADLINE_MOST,
    KRAKEN_FEE_IN_QUOTE,
    KRAKEN_FEE_REFERENCE,
    KRAKEN_FILLS_PAGE,
    KRAKEN_KEY,
    KRAKEN_MARKET,
    KRAKEN_NAME,
    KRAKEN_NOT_FILLED_WHOLE,
    KRAKEN_PAIR_ONLINE,
    KRAKEN_PUBLISHED_MAKER,
    KRAKEN_PUBLISHED_TAKER,
    KRAKEN_QUOTE,
    KRAKEN_RENAMED,
    KRAKEN_SELL,
    KRAKEN_STATUSES_ENDED,
    KRAKEN_STATUSES_OPEN,
    KRAKEN_STOP_LOSS,
    KRAKEN_TAKE_PROFIT,
    KRAKEN_TOKENISED_CLASS,
    KRAKEN_TRIGGERED,
    KRAKEN_URL,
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
from wexample_remote_market_broker.helper.amount import (
    decimal_amount,
    optional_amount,
    plain,
)
from wexample_remote_market_broker.helper.kraken import (
    kraken_asset_code,
    kraken_client_order_id,
    kraken_deadline,
    kraken_errors,
    kraken_moment,
    kraken_nonce,
    kraken_order_type,
    kraken_pair_query,
    kraken_price,
    kraken_refusal_kind,
    kraken_signature,
    kraken_trigger,
)

# What reading an answer of another shape than Kraken documents raises: such an answer cannot be read.
UNREADABLE = (ArithmeticError, AttributeError, IndexError, KeyError, TypeError, ValueError)


@base_class
class KrakenBroker(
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
    """An account on Kraken's spot exchange: its cryptos, and its tokenised shares
    and funds (`NVDAx/USD`), each market named as Kraken's websocket names it
    (`XBT/USD`), its base and quote as everyone else writes them (`BTC`,
    `DOGE`).

    Its markets and their prices are public, read without a key. With a key
    (`api_key`, `api_secret`) the account is read and acted on: a private
    request is a POST carrying a nonce — the time in nanoseconds, only ever
    growing —, signed with the key's private key. Without one, every such call
    is refused as not configured, and nothing is sent.

    Every request goes through the gateway's transport: what observes it
    (wexample-remote's ReportingTransport) sees each reading and each action.

    How it keeps the contract of an order sent:

    - an order is named after its sender's `client_order_id` (Kraken's
      `cl_ord_id`), and read back by it, whatever became of the answer;
    - the request's expiry is Kraken's own `deadline` for it: past it, its
      matching engine refuses the order — one it does not know then never
      will;
    - an answer saying no is a refusal, nothing done; an answer that did not
      come, or cannot be read, says nothing — the order may be there. So does
      one saying Kraken's service failed, was busy or ran out of time: that
      is no refusal either.

    Kraken answers an order with its id and not with what was filled of it: the
    order is read back by that id before anything is answered. What an order
    traded is Kraken's own executed volume and average price, never what its
    status lets suppose.

    Bought outright, nothing is lent and nothing sold short: a sale sells what
    the account holds, so one asked only to reduce is a plain sale, and what
    would trade a short side is refused before anything is sent. Fees are
    asked in the quote currency: what is bought is what is held.

    A spot account holds balances, not positions: what it holds of an asset is
    read as a long position on that asset's market against `quote_currency`.
    Cash is no position — the quote currency, and Kraken's fiat —, nor is an
    asset with no market against the quote: what is staked or earning is
    listed under a name of its own (`XBT.F`), which no market trades.

    A resting order cannot be renamed there: replacing one takes the old off,
    then places the new — two actions, the second refused as `gone` once the
    first is done."""

    NAME: ClassVar[str] = KRAKEN_NAME
    KEY: ClassVar[str] = KRAKEN_KEY
    # How long the markets and the assets listed, and the account's rates, are kept.
    MARKETS_SECONDS: ClassVar[float] = 3600.0
    FEES_SECONDS: ClassVar[float] = 3600.0
    api_key: str | None = public_field(default=None, repr=False, description="The account's API key; none, markets and prices only.")
    api_secret: str | None = public_field(default=None, repr=False, description="Its private key, as Kraken gives it (base64): never logged.")
    base_url: str | None = public_field(default=KRAKEN_URL, description="Kraken's API.")
    cash_currencies: tuple[str, ...] = public_field(
        default=KRAKEN_CASH, description="The currencies held as cash beside the quote one, as everyone writes them: no position is read of them."
    )
    clock: Callable[[], datetime] = public_field(factory=lambda: (lambda: datetime.now(UTC)), description="What time it is.")
    prices_seconds: float = public_field(default=1.0, description="How long a market's price is kept before it is read again.")
    quote_currency: str = public_field(default=KRAKEN_QUOTE, description="What the account's holdings are counted against: each is a position on its market against it.")
    _assets: dict[str, str] = private_field(factory=dict, description="Each of Kraken's assets, by its name there, as everyone else writes it.")
    _assets_at: float | None = private_field(default=None, description="When they were listed.")
    _fees: tuple[float, BrokerFees] | None = private_field(default=None, description="The account's rates as last read, and when.")
    _listed: list[ListedMarket] = private_field(factory=list, description="The markets an order may be placed on, as listed.")
    _markets_at: float | None = private_field(default=None, description="When they were listed.")
    _names: dict[str, str] = private_field(factory=dict, description="Each name Kraken gives a pair — its id, its other name, its websocket's — and the market's symbol.")
    _nonce: int = private_field(default=0, description="The last nonce a private request was sent with.")
    _pairs: dict[str, dict[str, Any]] = private_field(factory=dict, description="Its pairs, by symbol: what an order there is written with.")
    _prices: dict[str, tuple[float, Decimal]] = private_field(factory=dict, description="Each market's price as last read, and when.")

    def cancel_order(self, symbol: str, client_order_id: str | None = None, external_id: str | None = None) -> None:
        self._keys()
        self._take_off(client_order_id, external_id)

    def check_status(self) -> RemoteStatus:
        """Up when the key reads the account's balance."""
        if not self._configured():
            return RemoteStatus.unconfigured("No Kraken API key or private key: markets and prices only.")
        self._private("/0/private/Balance")
        return RemoteStatus.up()

    def get_key(self) -> str:
        return self.KEY

    def get_label(self) -> str:
        return "Kraken account"

    def get_name(self) -> str:
        return self.NAME

    def modify_order(self, symbol: str, client_order_id: str, request: OrderRequest) -> AccountOrder:
        """Kraken changes a resting order in place and under the name it has, never
        under a new one: the old one is taken off, then the new one placed. What
        the request itself is refused for is said before anything is sent — the
        old one rests as it was —; the new one refused once the old one is off
        is a refusal saying that one `gone`."""
        self._keys()
        body = self._wire(request)
        self._take_off(client_order_id, None)
        try:
            taken = self._private("/0/private/AddOrder", body, acts=True)
        except BrokerRefusalException as refusal:
            raise BrokerRefusalException(message=f"{refusal} — the order it was to replace is taken off.", kind=RefusalKind.GONE) from refusal
        return self._placed(request, body, taken)

    # Actions
    def place_order(self, request: OrderRequest) -> AccountOrder:
        self._keys()
        body = self._wire(request)
        return self._placed(request, body, self._private("/0/private/AddOrder", body, acts=True))

    def read_balance(self) -> AccountBalance:
        """Its worth is Kraken's own equivalent balance in the quote currency
        (`TradeBalance`), every asset it holds at Kraken's prices; what is free
        is what it holds of that currency."""
        self._keys()
        asset = self._quote_asset()
        worth = self._private("/0/private/TradeBalance", {"asset": asset})
        held = self._private("/0/private/Balance")
        equity = worth.get("eb") if isinstance(worth, dict) else None
        if equity is None:
            raise BrokerException(message="Kraken answered no balance.")
        try:
            return AccountBalance(
                equity=equity,
                currency_code=self.quote_currency,
                available=held.get(asset, "0"),
                read_at=self.clock(),
                data={"assets": [name for name, amount in held.items() if decimal_amount(amount, name) > 0]},
            )
        except UNREADABLE as error:
            raise BrokerException(message="Kraken's balance cannot be read.") from error

    def read_capabilities(self) -> BrokerCapabilities:
        """Spot alone, bought outright: nothing sold short, nothing lent, one position a market."""
        return BrokerCapabilities(
            can_short=False,
            position_modes=[PositionMode.NET],
            max_leverage=1,
            margin_modes=[MarginMode.CASH],
            order_types=[OrderType.MARKET, OrderType.LIMIT, OrderType.STOP_MARKET, OrderType.STOP_LIMIT, OrderType.TAKE_PROFIT_MARKET],
        )

    def read_fees(self, kind: MarketKind) -> BrokerFees:
        """The account's own tier on a pair (`TradeVolume`), read on a crypto — its API
        lists no schedule of their own for tokenised shares — and kept an hour;
        without a key, Kraken's published first tier."""
        if kind.value not in KRAKEN_ASSET_CLASSES.values():
            raise BrokerException(message=f"Kraken sells cryptos and tokenised shares outright, not {kind.value} markets.")
        published = BrokerFees(maker_rate=KRAKEN_PUBLISHED_MAKER, taker_rate=KRAKEN_PUBLISHED_TAKER, currency_code=self.quote_currency)
        if not self._configured():
            return published
        stamp = self.clock().timestamp()
        if self._fees is None or not 0 <= stamp - self._fees[0] < self.FEES_SECONDS:
            volume = self._private("/0/private/TradeVolume", {"pair": KRAKEN_FEE_REFERENCE})
            try:
                # Kraken says them in percent, by the pair's own name.
                taker = next(iter((volume.get("fees") or {}).values()), {}).get("fee")
                maker = next(iter((volume.get("fees_maker") or {}).values()), {}).get("fee")
                fees = published if taker is None else BrokerFees(
                    maker_rate=decimal_amount(taker if maker is None else maker, "fee") / 100,
                    taker_rate=decimal_amount(taker, "fee") / 100,
                    currency_code=self.quote_currency,
                )
            except UNREADABLE as error:
                raise BrokerException(message="Kraken's fees cannot be read.") from error
            self._fees = (stamp, fees)
        return self._fees[1]

    def read_fills(self, date_from: datetime, date_to: datetime | None = None) -> list[AccountFill]:
        """Its trades' history, `KRAKEN_FILLS_PAGE` a page, a full one asking for the
        next. Kraken counts from after `start` to `end`, in seconds: asked a
        second wider each way, and kept those executed in [date_from, date_to]."""
        trades: dict[str, dict[str, Any]] = {}
        offset = 0
        while True:
            body: dict[str, Any] = {"start": int(date_from.timestamp()) - 1}
            if date_to is not None:
                body["end"] = int(date_to.timestamp()) + 1
            body["ofs"] = offset
            page = self._private("/0/private/TradesHistory", body)
            known = len(trades)
            try:
                found = page.get("trades") or {}
                trades.update({str(trade_id): trade for trade_id, trade in found.items()})
                offset += len(found)
                more = len(found) == KRAKEN_FILLS_PAGE and offset < int(page.get("count") or 0)
            except UNREADABLE as error:
                raise BrokerException(message="Kraken's trades cannot be read.") from error
            # A page giving nothing new would be asked for again and again.
            if not more or len(trades) == known:
                break
        if trades:
            self._list_markets()
        fills = [self._fill_of(trade_id, trade) for trade_id, trade in trades.items()]
        since, until = date_from.astimezone(UTC), None if date_to is None else date_to.astimezone(UTC)
        return sorted(
            (fill for fill in fills if fill.date_executed >= since and (until is None or fill.date_executed <= until)),
            key=lambda fill: (fill.date_executed, fill.external_id),
        )

    # Readings
    def read_markets(self) -> list[ListedMarket]:
        """Its cryptos and its tokenised shares still traded, kept an hour."""
        self._list_markets()
        return list(self._listed)

    def read_open_orders(self) -> list[AccountOrder]:
        said = self._private("/0/private/OpenOrders")
        try:
            found = dict(said.get("open") or {})
        except UNREADABLE as error:
            raise BrokerException(message="Kraken's open orders cannot be read.") from error
        return [self._order_of(str(txid), order) for txid, order in found.items()]

    def read_order(self, symbol: str, client_order_id: str) -> AccountOrder | None:
        """The order of that name: among those still at Kraken, then among those ended.
        Kraken is asked for that name alone, and what it answers is still told
        by its name: an order of another is never taken for it."""
        self._keys()
        name = kraken_client_order_id(client_order_id)
        for path, key in (("/0/private/OpenOrders", "open"), ("/0/private/ClosedOrders", "closed")):
            said = self._private(path, {"cl_ord_id": client_order_id})
            try:
                named = [(str(txid), order) for txid, order in (said.get(key) or {}).items() if kraken_client_order_id(order.get("cl_ord_id")) == name]
                # Two orders under one name — a sender that sent twice —: the latest.
                latest = max(named, key=lambda held: float(held[1].get("closetm") or held[1].get("opentm") or 0)) if named else None
            except UNREADABLE as error:
                raise BrokerException(message=f"Kraken's answer to {path} cannot be read.") from error
            if latest is not None:
                return self._order_of(*latest)
        return None

    def read_positions(self) -> list[AccountPosition]:
        """What the account holds of each asset, as a long position on that asset's
        market against the quote currency. Left out: cash, and what no market
        trades against the quote — what is staked or earning among it, which
        Kraken lists under a name of its own."""
        held = self._private("/0/private/Balance")
        codes = self._asset_codes()
        self._list_markets()
        markets: dict[str, str] = {}
        for symbol, pair in self._pairs.items():
            if pair["quote"] == self.quote_currency:
                markets.setdefault(pair["base"], symbol)
        cash = {self.quote_currency, *self.cash_currencies}
        quantities: dict[str, Decimal] = {}
        assets: dict[str, dict[str, Any]] = {}
        try:
            for name, amount in held.items():
                code = kraken_asset_code(str(name), codes)
                quantity = decimal_amount(amount, str(name))
                symbol = markets.get(code)
                if quantity <= 0 or code in cash or symbol is None:
                    continue
                quantities[symbol] = quantities.get(symbol, Decimal(0)) + quantity
                assets.setdefault(symbol, {})[str(name)] = amount
        except UNREADABLE as error:
            raise BrokerException(message="Kraken's balances cannot be read.") from error
        return [
            AccountPosition(symbol=symbol, side=PositionSide.LONG, quantity=quantity, currency_code=self.quote_currency, data={"assets": assets[symbol]})
            for symbol, quantity in quantities.items()
        ]

    def read_price(self, symbol: str) -> Decimal:
        """The market's last trade, kept a moment: a simulated account looking at its
        resting orders each time it is asked something asks once."""
        stamp = self.clock().timestamp()
        known = self._prices.get(symbol)
        if known is None or not 0 <= stamp - known[0] < self.prices_seconds:
            tickers = self._public("/0/public/Ticker", kraken_pair_query(symbol))
            try:
                known = (stamp, decimal_amount(next(iter(tickers.values()))["c"][0], "price"))
            except (StopIteration, *UNREADABLE) as error:
                raise BrokerException(message=f"Kraken has no market {symbol}.") from error
            self._prices[symbol] = known
        return known[1]

    def read_prices(self, symbols: list[str]) -> dict[str, Decimal]:
        """One answer by class of asset, however many of its markets are asked; a
        market Kraken does not list is left out, and not asked."""
        stamp = self.clock().timestamp()
        prices: dict[str, Decimal] = {}
        stale: list[str] = []
        for symbol in symbols:
            known = self._prices.get(symbol)
            if known is not None and 0 <= stamp - known[0] < self.prices_seconds:
                prices[symbol] = known[1]
            elif symbol not in stale:
                stale.append(symbol)
        if not stale:
            return prices
        self._list_markets()
        for tokenised in (False, True):
            asked = [symbol for symbol in stale if symbol in self._pairs and self._pairs[symbol]["tokenised"] is tokenised]
            if not asked:
                continue
            query = {"pair": ",".join(self._pairs[symbol]["pair"] for symbol in asked)}
            if tokenised:
                query["asset_class"] = KRAKEN_TOKENISED_CLASS
            tickers = self._public("/0/public/Ticker", query)
            try:
                # Answered by the pair's own name (`XXBTZUSD`).
                for name, ticker in tickers.items():
                    symbol = self._names.get(str(name))
                    if symbol in asked:
                        self._prices[symbol] = (stamp, decimal_amount(ticker["c"][0], "price"))
                        prices[symbol] = self._prices[symbol][1]
            except UNREADABLE as error:
                raise BrokerException(message="Kraken's prices cannot be read.") from error
        return prices

    def _asset_codes(self) -> dict[str, str]:
        """Each asset's Kraken name and what everyone else calls it: its own other name
        (`ZUSD` is `USD`, `XXBT` is `XBT`), renamed as elsewhere. Kept an hour."""
        stamp = self.clock().timestamp()
        if self._assets_at is None or not 0 <= stamp - self._assets_at < self.MARKETS_SECONDS:
            listed = self._public("/0/public/Assets")
            try:
                codes = {}
                for name, asset in listed.items():
                    code = str(name if asset.get("altname") is None else asset["altname"])
                    codes[str(name)] = KRAKEN_RENAMED.get(code, code)
            except UNREADABLE as error:
                raise BrokerException(message="Kraken's assets cannot be read.") from error
            self._assets, self._assets_at = codes, stamp
        return self._assets

    def _configured(self) -> bool:
        return bool(self.api_key) and bool(self.api_secret)

    def _fill_of(self, trade_id: str, trade: dict[str, Any]) -> AccountFill:
        """A trade as Kraken tells it, on its market as `read_markets()` names it. Its fee is in the pair's quote
        currency; Kraken does not say on a trade the name its order's sender gave that order, only the order's id."""
        try:
            symbol = self._symbol_of(trade["pair"])
            pair = self._pairs.get(symbol)
            return AccountFill(
                external_id=trade_id,
                order_id=None if trade.get("ordertxid") is None else str(trade["ordertxid"]),
                client_order_id=kraken_client_order_id(trade.get("cl_ord_id")),
                symbol=symbol,
                side=FillSide.SELL if trade["type"] == KRAKEN_SELL else FillSide.BUY,
                quantity=trade["vol"],
                price=trade["price"],
                fee=trade.get("fee", "0"),
                fee_currency_code=self.quote_currency if pair is None else pair["quote"],
                date_executed=kraken_moment(trade["time"]),
                data=trade,
            )
        except UNREADABLE as error:
            raise BrokerException(message=f"Kraken's trade {trade_id} cannot be read.") from error

    def _keys(self) -> tuple[str, str]:
        if not self._configured():
            raise BrokerNotConfiguredException(message="Kraken is not configured: an API key and its private key are needed for the account.")
        return str(self.api_key), str(self.api_secret)

    def _list_markets(self) -> None:
        """Its pairs, of each class of asset, kept an hour: those traded now are its
        markets; every one is kept by each name Kraken gives it, an order or a
        trade being told on a pair by another name than its market's."""
        stamp = self.clock().timestamp()
        if self._markets_at is not None and 0 <= stamp - self._markets_at < self.MARKETS_SECONDS:
            return
        listed: list[ListedMarket] = []
        pairs: dict[str, dict[str, Any]] = {}
        names: dict[str, str] = {}
        for aclass, kind in KRAKEN_ASSET_CLASSES.items():
            answer = self._public("/0/public/AssetPairs", {"aclass_base": aclass})
            try:
                for name, pair in answer.items():
                    if pair.get("wsname") is None:
                        continue
                    symbol = str(pair["wsname"])
                    base, quote = (KRAKEN_RENAMED.get(part, part) for part in (symbol.split("/") + [""])[:2])
                    decimals = None if pair.get("lot_decimals") is None else int(pair["lot_decimals"])
                    tick = optional_amount(pair.get("tick_size"), "tick_size")
                    if tick is None and pair.get("pair_decimals") is not None:
                        tick = Decimal(1).scaleb(-int(pair["pair_decimals"]))
                    pairs[symbol] = {
                        "pair": str(pair.get("altname") or symbol.replace("/", "")),
                        "base": base,
                        "quote": quote,
                        "quote_asset": pair.get("quote"),
                        "tokenised": aclass == KRAKEN_TOKENISED_CLASS,
                        "lot_decimals": decimals,
                        "tick": tick,
                    }
                    for known in (name, pair.get("altname"), symbol, symbol.replace("/", "")):
                        if known:
                            names.setdefault(str(known), symbol)
                    if pair.get("status", KRAKEN_PAIR_ONLINE) != KRAKEN_PAIR_ONLINE:
                        continue
                    leverage = pair.get("leverage_buy") or []
                    listed.append(ListedMarket(
                        symbol=symbol,
                        base_asset=base,
                        quote_asset=quote,
                        kind=MarketKind(kind),
                        min_notional=pair.get("costmin"),
                        min_quantity=pair.get("ordermin"),
                        quantity_step=None if decimals is None else Decimal(1).scaleb(-decimals),
                        price_step=pair.get("tick_size"),
                        max_leverage=max(leverage) if leverage else None,
                        data=pair,
                    ))
            except UNREADABLE as error:
                raise BrokerException(message="Kraken's markets cannot be read.") from error
        self._listed, self._pairs, self._names, self._markets_at = listed, pairs, names, stamp

    def _order_of(self, txid: str, order: dict[str, Any]) -> AccountOrder:
        """An order as Kraken tells it, in the contract's words. What it traded is
        Kraken's own executed volume and average price. Ended — `closed`,
        `canceled`, `expired` — it is filled only if that volume is all it
        asked; with less, it ended there, for Kraken's reason where it gives
        one. A sale of an account nothing is lent to can only reduce what it
        holds: it is said so, Kraken having no word for it on spot."""
        self._list_markets()
        try:
            described = order["descr"]
            kind = str(described["ordertype"])
            sells = described["type"] == KRAKEN_SELL
            asked = decimal_amount(order["vol"], "vol")
            filled = decimal_amount(order.get("vol_exec") or "0", "vol_exec")
            price = decimal_amount(order.get("price") or "0", "price")
            said = str(order["status"])
            if said in KRAKEN_STATUSES_OPEN:
                status, reason = OrderStatus.OPEN, None
            elif said not in KRAKEN_STATUSES_ENDED:
                raise ValueError(said)
            elif filled >= asked:
                status, reason = OrderStatus.FILLED, None
            else:
                status, reason = OrderStatus.CANCELLED, str(order.get("reason") or KRAKEN_NOT_FILLED_WHOLE)
            stamp = order.get("closetm") or order.get("opentm")
            return AccountOrder(
                external_id=txid,
                client_order_id=kraken_client_order_id(order.get("cl_ord_id")),
                symbol=self._symbol_of(described["pair"]),
                side=FillSide.SELL if sells else FillSide.BUY,
                type=kraken_order_type(kind),
                quantity=asked,
                filled_quantity=filled,
                average_price=price if filled > 0 and price > 0 else None,
                trigger_price=(kraken_trigger(described.get("price")) or kraken_trigger(order.get("stopprice"))) if kind in KRAKEN_TRIGGERED else None,
                reduce_only=bool(order.get("reduce_only")) or (sells and str(described.get("leverage") or "none") == "none"),
                status=status,
                reason=reason,
                date_updated=kraken_moment(stamp) if stamp else self.clock(),
                data=order,
            )
        except UNREADABLE as error:
            raise BrokerException(message=f"Kraken's order {txid} cannot be read.") from error

    # Its markets
    def _pair(self, symbol: str) -> dict[str, Any]:
        self._list_markets()
        if symbol not in self._pairs:
            raise BrokerRefusalException(message=f"Kraken has no market {symbol}.")
        return self._pairs[symbol]

    def _placed(self, request: OrderRequest, body: dict[str, str], taken: Any) -> AccountOrder:
        """How Kraken holds an order it has just taken. It answers with the order's id
        and not with what was filled of it: the order is read back by that id,
        so that what is answered is fact. Taken and not shown yet, it is open,
        nothing known filled of it. Taken and not read back — no answer —, that
        is said as no answer: the order is there, to be read back by its name."""
        txids = taken.get("txid") if isinstance(taken, dict) else None
        if not txids:
            raise BrokerException(message="Kraken's answer to the order names none: it may be there.")
        txid = str(txids[0] if isinstance(txids, list) else txids)
        try:
            found = self._private("/0/private/QueryOrders", {"txid": txid})
        except BrokerException as silence:
            raise BrokerException(message=f"Kraken took the order as {txid} and did not say how it stands: {silence}") from silence
        held = found.get(txid) if isinstance(found, dict) else None
        if held is not None:
            return self._order_of(txid, held)
        return AccountOrder(
            external_id=txid,
            client_order_id=request.client_order_id,
            symbol=request.symbol,
            side=request.side,
            type=request.type,
            quantity=request.quantity,
            trigger_price=body.get("price"),
            reduce_only=request.side is FillSide.SELL,
            status=OrderStatus.OPEN,
            date_updated=self.clock(),
            data={"txid": txid},
        )

    # The wire
    def _private(self, path: str, body: dict[str, Any] | None = None, acts: bool = False, names_an_order: bool = False) -> Any:
        """The `result` of a private POST, signed with the key's private key over the
        path, its nonce and its body as they are sent. The nonce is the time in
        nanoseconds and only ever grows: two requests of one instant are a
        nonce apart."""
        key, secret = self._keys()
        self._nonce = max(self._nonce + 1, kraken_nonce(self.clock()))
        nonce = str(self._nonce)
        text = urlencode({"nonce": nonce, **(body or {})})
        try:
            signature = kraken_signature(path, nonce, text, secret)
        except ValueError as error:
            raise BrokerNotConfiguredException(message="Kraken's private key is not the base64 text Kraken gives.") from error
        headers = {"API-Key": key, "API-Sign": signature, "Content-Type": "application/x-www-form-urlencoded"}
        try:
            response = self.send("POST", self._url(path), data=text, headers=headers, timeout=self.timeout)
        except requests.RequestException as error:
            raise BrokerException(message=f"Kraken is out of reach: {self._quoted(str(error))}") from error
        return self._read(response, path, acts, names_an_order)

    def _public(self, path: str, query: dict[str, Any] | None = None) -> Any:
        """The `result` of a public GET."""
        try:
            response = self.send("GET", self._url(path), params=query or {}, timeout=self.timeout)
        except requests.RequestException as error:
            raise BrokerException(message=f"Kraken is out of reach: {error}") from error
        return self._read(response, path)

    def _quote_asset(self) -> str:
        """The quote currency as Kraken names it (`ZUSD`): what its markets against it say they are priced in."""
        self._list_markets()
        for pair in self._pairs.values():
            if pair["quote"] == self.quote_currency and pair["quote_asset"]:
                return str(pair["quote_asset"])
        raise BrokerException(message=f"Kraken has no market against {self.quote_currency}.")

    def _quoted(self, text: str) -> str:
        """What Kraken said, the account's key kept out of it."""
        for secret in (self.api_key, self.api_secret):
            if secret:
                text = text.replace(secret, "***")
        return text

    def _read(self, response: requests.Response, subject: str, acts: bool = False, names_an_order: bool = False) -> Any:
        """The `result` of an answer. Kraken says what went wrong in an `error` list,
        under any status. Of an action (`acts`), a refusal is raised only where
        Kraken said no: no answer, one that cannot be read, or one saying its
        service did not get to it, says nothing of whether it was done. Of a
        reading, any of them is a reading that failed."""
        status = response.status_code
        try:
            said = response.json()
        except ValueError:
            said = None
        errors = kraken_errors(said)
        words = self._quoted(", ".join(errors) or response.text[:500] or f"HTTP {status}")
        if acts and status < 500:
            if status == 429:
                raise BrokerRefusalException(message=words if errors else "Rate limited by Kraken.", kind=RefusalKind.RATE_LIMITED)
            if errors:
                kind = kraken_refusal_kind(errors, names_an_order)
                if kind is None:
                    raise BrokerException(message=f"Kraken did not get to {subject}: {words}")
                raise BrokerRefusalException(message=words, kind=kind)
            if status >= 400:
                # Not taken: what it could not read, it did not do.
                raise BrokerRefusalException(message=words)
        elif errors and status < 500:
            raise BrokerException(message=f"Kraken refused {subject}: {words}")
        elif status >= 400:
            raise BrokerException(message=f"Kraken answered {status} to {subject}: {words[:200]}")
        if not isinstance(said, dict) or "result" not in said:
            raise BrokerException(message=f"Kraken's answer to {subject} cannot be read.")
        return said["result"]

    def _symbol_of(self, name: Any) -> str:
        """A pair as Kraken names it in an order (`XBTUSD`) or a trade (`XXBTZUSD`), by its market's symbol
        (`XBT/USD`); Kraken's own name for one it lists no more."""
        return self._names.get(str(name), str(name))

    def _take_off(self, client_order_id: str | None, external_id: str | None) -> None:
        """An order taken off, by Kraken's id once known, by its sender's name else.
        Refused as gone when Kraken says it knows no such order, or took none
        off."""
        if external_id is not None:
            body = {"txid": external_id}
        elif client_order_id is not None:
            body = {"cl_ord_id": client_order_id}
        else:
            raise BrokerRefusalException(message="An order is taken off by its sender's name for it, or by Kraken's id.")
        said = self._private("/0/private/CancelOrder", body, acts=True, names_an_order=True)
        try:
            taken = int(said.get("count") or 0) > 0 or bool(said.get("pending"))
        except UNREADABLE as error:
            raise BrokerException(message="Kraken's answer to /0/private/CancelOrder cannot be read.") from error
        if not taken:
            raise BrokerRefusalException(message="Kraken took no order off: none rests under that name.", kind=RefusalKind.GONE)

    def _url(self, path: str) -> str:
        return f"{(self.base_url or KRAKEN_URL).rstrip('/')}{path}"

    # What an order is, there and here
    def _wire(self, request: OrderRequest) -> dict[str, str]:
        """An order as Kraken reads it: at the market, or waiting for its trigger —
        its `stop-loss` and `take-profit`, market orders once set off —, its
        fee asked in the quote currency, its name and its deadline the
        request's. Refused here, before anything is sent, what its spot
        exchange cannot do: another kind of market, a short side, a size or a
        market it does not have. A sale asked only to reduce is a plain sale:
        Kraken has no such flag on spot, and a sale sells what is held."""
        if request.kind.value not in KRAKEN_ASSET_CLASSES.values():
            raise BrokerRefusalException(message=f"Kraken sells cryptos and tokenised shares outright, not {request.kind.value} markets.")
        buys = request.side is FillSide.BUY
        if request.position_side is PositionSide.SHORT or (buys and request.reduce_only):
            raise BrokerRefusalException(message="Kraken sells nothing short: there is no short side to trade there, nor to buy back.")
        if request.type is OrderType.MARKET:
            kind = KRAKEN_MARKET
        elif request.type is OrderType.STOP_MARKET:
            kind = KRAKEN_STOP_LOSS
        elif request.type is OrderType.TAKE_PROFIT_MARKET:
            kind = KRAKEN_TAKE_PROFIT
        else:
            raise BrokerRefusalException(message=f"Orders of type {request.type.value} are not sent to Kraken from here.")
        pair = self._pair(request.symbol)
        decimals = pair["lot_decimals"]
        try:
            counted = decimals is None or request.quantity % Decimal(1).scaleb(-decimals) == 0
        except ArithmeticError:
            counted = False
        if not counted:
            raise BrokerRefusalException(message=f"{plain(request.quantity)} is no size of {request.symbol}: its sizes have {decimals} decimals.")
        body = {"ordertype": kind, "type": KRAKEN_BUY if buys else KRAKEN_SELL, "volume": plain(request.quantity), "pair": pair["pair"]}
        if pair["tokenised"]:
            body["asset_class"] = KRAKEN_TOKENISED_CLASS
        if request.trigger_price is not None:
            trigger = kraken_price(request.trigger_price, pair["tick"])
            if trigger <= 0:
                raise BrokerRefusalException(message=f"{plain(request.trigger_price)} is no price of {request.symbol}.")
            body["price"] = plain(trigger)
        body["oflags"] = KRAKEN_FEE_IN_QUOTE
        if request.client_order_id is not None:
            body["cl_ord_id"] = request.client_order_id
        if request.expires_at is not None:
            now = self.clock()
            if request.expires_at <= now:
                raise BrokerRefusalException(message="The order expired before it was sent to Kraken.", kind=RefusalKind.EXPIRED)
            # No further ahead than Kraken takes one: refused sooner, never later than asked.
            body["deadline"] = kraken_deadline(min(request.expires_at, now + timedelta(seconds=KRAKEN_DEADLINE_MOST)))
        return body
