from __future__ import annotations

from collections.abc import Callable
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
from wexample_remote_market_broker.classes.account_fill import AccountFill
from wexample_remote_market_broker.classes.account_order import AccountOrder
from wexample_remote_market_broker.classes.account_position import AccountPosition
from wexample_remote_market_broker.classes.action_allowance import ActionAllowance
from wexample_remote_market_broker.classes.broker_capabilities import BrokerCapabilities
from wexample_remote_market_broker.classes.broker_fees import BrokerFees
from wexample_remote_market_broker.classes.listed_market import ListedMarket
from wexample_remote_market_broker.classes.order_request import OrderRequest
from wexample_remote_market_broker.const.hyperliquid import (
    HYPERLIQUID_BUILDER_ASSET_OFFSET,
    HYPERLIQUID_BUILDER_ASSET_STEP,
    HYPERLIQUID_BUILDER_DEX,
    HYPERLIQUID_CURRENCY,
    HYPERLIQUID_FILLS_PAGE,
    HYPERLIQUID_INFO_WEIGHT,
    HYPERLIQUID_KEY,
    HYPERLIQUID_LIGHT_INFO_TYPES,
    HYPERLIQUID_LIGHT_WEIGHT,
    HYPERLIQUID_MAIN_DEX,
    HYPERLIQUID_MIN_NOTIONAL,
    HYPERLIQUID_NAME,
    HYPERLIQUID_SETTLEMENT,
    HYPERLIQUID_STATUS_FILLED,
    HYPERLIQUID_STATUS_OPEN,
    HYPERLIQUID_STATUS_TRIGGERED,
    HYPERLIQUID_STATUS_UNKNOWN,
    HYPERLIQUID_STOP_LIMIT,
    HYPERLIQUID_STOP_MARKET,
    HYPERLIQUID_TAKE_PROFIT_LIMIT,
    HYPERLIQUID_TAKE_PROFIT_MARKET,
    HYPERLIQUID_URL,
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
from wexample_remote_market_broker.exception.broker_throttled_exception import (
    BrokerThrottledException,
)
from wexample_remote_market_broker.helper.amount import decimal_amount, plain
from wexample_remote_market_broker.helper.hyperliquid import (
    client_order_id_of,
    dex_of,
    hyperliquid_cloid,
    hyperliquid_price,
    milliseconds_of,
    moment_of,
    refusal_kind_of,
)

# How wide a window an order's fills are read in around the moment it was set off, in milliseconds.
FILLS_WINDOW = 300_000


@base_class
class HyperliquidBroker(
    AbstractRemote,
    AbstractPositionReader,
    AbstractFillReader,
    AbstractPriceReader,
    AbstractMarketListReader,
    AbstractFeeReader,
    AbstractCapabilityReader,
    AbstractOrderGateway,
    AbstractOrderReader,
    AbstractLeverageGateway,
    AbstractAllowanceReader,
    AbstractReadingBudget,
    AbstractGateway,
):
    """An account at Hyperliquid: its perpetuals on the main exchange and on the
    builders' (`dexes`), read by its address, acted on with a signer.

    Without a signer it is an account read: every action is refused as not
    configured, and nothing can be sent by mistake — no key is there to sign.

    Every request goes through the gateway's transport: what observes it
    (wexample-remote's ReportingTransport) sees each reading and each action.

    How it keeps the contract of an order sent:

    - an order is named after its sender's `client_order_id` (Hyperliquid's
      `cloid`), and read back by it, whatever became of the answer;
    - each action is signed with the request's expiry: past it, Hyperliquid
      refuses it — an order it does not know then never will;
    - an answer saying no is a refusal, nothing done; an answer that did not
      come, or cannot be read, says nothing — the order may be there.

    An order at the market is sent as Hyperliquid's own interface sends it: a
    limit taken at once or dropped, priced `slippage` off the market's mid. One
    waiting for a trigger is a market order once set off, bounded
    `trigger_slippage` past its trigger.

    Hyperliquid counts what an address asks, by weight, a minute: this account
    asks within `weight_per_minute`, its share of it — the processes sharing an
    address share its allowance —, and fails a reading past it
    (`BrokerThrottledException`) rather than be refused by Hyperliquid for all
    of them. A reading of several requests is weighed whole before its first:
    it goes whole or not at all, and one that did not go has spent nothing.
    The upper part of the share alone is for the readings that can wait
    (`can_spare_reading`): what is under `spare_above` is kept for those that
    cannot. Actions are never held back here: there are few, and they are
    what closes.

    What an order traded is what the account's fills of it say, never what its
    status lets suppose: one only reducing stops at what the account holds, and
    Hyperliquid says it `filled` all the same."""

    NAME: ClassVar[str] = HYPERLIQUID_NAME
    KEY: ClassVar[str] = HYPERLIQUID_KEY
    # How long the markets listed are kept, and how a market is set for the account.
    MARKETS_SECONDS: ClassVar[float] = 3600.0
    LEVERAGE_SECONDS: ClassVar[float] = 5.0
    FEES_SECONDS: ClassVar[float] = 3600.0
    address: str | None = public_field(default=None, description="The account's address: what is read.")
    base_url: str | None = public_field(default=HYPERLIQUID_URL, description="Hyperliquid's API.")
    clock: Callable[[], datetime] = public_field(factory=lambda: (lambda: datetime.now(UTC)), description="What time it is.")
    dexes: tuple[str, ...] = public_field(
        default=(HYPERLIQUID_MAIN_DEX, HYPERLIQUID_BUILDER_DEX),
        description="The exchanges the account is read and traded on: the main one, named by nothing, and builders' by their name.",
    )
    prices_seconds: float = public_field(default=1.0, description="How long an exchange's prices are kept before they are read again.")
    signer: Any = public_field(default=None, description="What signs its actions (HyperliquidSigner); none, an account read only.")
    slippage: Decimal = public_field(default=Decimal("0.05"), converter=decimal_amount, description="How far off the mid an order at the market may be filled, a share of it.")
    spare_above: Decimal = public_field(
        default=Decimal("0.5"), converter=decimal_amount, description="The share of what it may read a minute kept for the readings that cannot wait: one that can goes only while more is left."
    )
    trigger_slippage: Decimal = public_field(
        default=Decimal("0.005"), converter=decimal_amount, description="How far past its trigger an order set off may be filled, a share of it."
    )
    triggered_grace: float = public_field(default=10.0, description="How long, in seconds, an order ended is waited for its fills to show before what they say is taken as all it traded.")
    weight_per_minute: int = public_field(default=600, description="What this account's readings may weigh a minute, of the 1200 Hyperliquid allows its address.")
    _fees: tuple[float, BrokerFees] | None = private_field(default=None, description="The account's rates as last read, and when.")
    _leverages: dict[str, tuple[float, dict[str, Any]]] = private_field(factory=dict, description="How its markets are set, as last read, and when.")
    _markets: dict[str, dict[str, Any]] = private_field(factory=dict, description="Its markets, by symbol: their number there, their decimals, as listed.")
    _markets_at: float | None = private_field(default=None, description="When they were listed.")
    _nonce: int = private_field(default=0, description="The last nonce an action was signed with.")
    _prices: dict[str, tuple[float, dict[str, Any]]] = private_field(factory=dict, description="Each exchange's prices as last read, and when.")
    _weight: float | None = private_field(default=None, description="What its readings may still weigh now.")
    _weight_at: float = private_field(default=0.0, description="When that was counted.")

    @staticmethod
    def _dex(dex: str) -> dict[str, str]:
        return {"dex": dex} if dex else {}

    @staticmethod
    def _fill_of(fill: dict[str, Any]) -> AccountFill:
        return AccountFill(
            external_id=str(fill["tid"]),
            order_id=str(fill["oid"]),
            client_order_id=client_order_id_of(fill.get("cloid")),
            symbol=fill["coin"],
            side=FillSide.BUY if fill["side"] == "B" else FillSide.SELL,
            quantity=fill["sz"],
            price=fill["px"],
            fee=fill.get("fee", "0"),
            fee_currency_code=fill.get("feeToken", HYPERLIQUID_CURRENCY),
            realized_pnl=fill.get("closedPnl"),
            settlement=fill.get("dir") == HYPERLIQUID_SETTLEMENT,
            date_executed=moment_of(fill["time"]),
            data=fill,
        )

    @staticmethod
    def _first_status(answer: Any) -> Any:
        statuses = ((answer or {}).get("data") or {}).get("statuses") or []
        return statuses[0] if statuses else None

    @staticmethod
    def _refusal(words: str, names_an_order: bool = False) -> BrokerRefusalException:
        """A refusal in Hyperliquid's words. Only one of an action naming an order —
        taking it off, replacing it — may say that order is gone: an order
        being placed is not there to be."""
        kind = refusal_kind_of(words)
        return BrokerRefusalException(message=words, kind=RefusalKind.OTHER if kind is RefusalKind.GONE and not names_an_order else kind)

    @staticmethod
    def _type_of(kind: str, tif: Any) -> OrderType:
        if kind == HYPERLIQUID_STOP_MARKET:
            return OrderType.STOP_MARKET
        if kind == HYPERLIQUID_TAKE_PROFIT_MARKET:
            return OrderType.TAKE_PROFIT_MARKET
        if kind in (HYPERLIQUID_STOP_LIMIT, HYPERLIQUID_TAKE_PROFIT_LIMIT):
            return OrderType.STOP_LIMIT
        # An order at the market is a limit there, taken at once or dropped.
        return OrderType.MARKET if kind == "Market" or tif in ("Ioc", "FrontendMarket") else OrderType.LIMIT

    def can_spare_reading(self) -> bool:
        return self._weight_left() > float(self.weight_per_minute * self.spare_above)

    def cancel_order(self, symbol: str, client_order_id: str | None = None, external_id: str | None = None) -> None:
        asset = self._market(symbol)["asset"]
        if external_id is not None:
            action: dict[str, Any] = {"type": "cancel", "cancels": [{"a": asset, "o": int(external_id)}]}
        elif client_order_id is not None:
            action = {"type": "cancelByCloid", "cancels": [{"asset": asset, "cloid": hyperliquid_cloid(client_order_id)}]}
        else:
            raise BrokerRefusalException(message="An order is taken off by its sender's name for it, or by Hyperliquid's id.")
        said = self._first_status(self._act(action, None))
        if isinstance(said, dict) and "error" in said:
            raise self._refusal(str(said["error"]), names_an_order=True)

    def check_status(self) -> RemoteStatus:
        if not self.address:
            return RemoteStatus.unconfigured("No Hyperliquid address.")
        role = (self._info({"type": "userRole", "user": self.address}) or {}).get("role", "missing")
        return RemoteStatus.down("Hyperliquid knows no account at this address.") if role == "missing" else RemoteStatus.up()

    def get_key(self) -> str:
        return self.KEY

    def get_label(self) -> str:
        return "Hyperliquid account"

    def get_name(self) -> str:
        return self.NAME

    def modify_order(self, symbol: str, client_order_id: str, request: OrderRequest) -> AccountOrder:
        answer = self._act(
            {"type": "batchModify", "modifies": [{"oid": hyperliquid_cloid(client_order_id), "order": self._wire(request)}]},
            request.expires_at,
        )
        return self._placed(request, answer, names_an_order=True)

    # Actions
    def place_order(self, request: OrderRequest) -> AccountOrder:
        answer = self._act({"type": "order", "orders": [self._wire(request)], "grouping": "na"}, request.expires_at)
        return self._placed(request, answer)

    def read_allowance(self) -> ActionAllowance:
        said = self._info({"type": "userRateLimit", "user": self._account()})
        return ActionAllowance(used=int(said["nRequestsUsed"]), allowed=int(said["nRequestsCap"]))

    def read_capabilities(self) -> BrokerCapabilities:
        """Perpetuals sold short as easily as bought, one net position a market, up
        to 50× on its main exchange — its markets allow less, the builders'
        often isolated margin alone."""
        return BrokerCapabilities(
            can_short=True,
            position_modes=[PositionMode.NET],
            max_leverage=50,
            margin_modes=[MarginMode.CROSS, MarginMode.ISOLATED],
            order_types=[OrderType.MARKET, OrderType.LIMIT, OrderType.STOP_MARKET, OrderType.STOP_LIMIT, OrderType.TAKE_PROFIT_MARKET],
        )

    def read_fees(self, kind: MarketKind) -> BrokerFees:
        """The account's own rates, kept an hour: a simulated account on this one asks them at each fill."""
        if kind is not MarketKind.PERPETUAL:
            raise BrokerException(message=f"Hyperliquid's {kind.value} markets are not traded from here.")
        stamp = self.clock().timestamp()
        if self._fees is None or not 0 <= stamp - self._fees[0] < self.FEES_SECONDS:
            fees = self._info({"type": "userFees", "user": self._account()})
            self._fees = (stamp, BrokerFees(maker_rate=fees["userAddRate"], taker_rate=fees["userCrossRate"], currency_code=HYPERLIQUID_CURRENCY))
        return self._fees[1]

    def read_fills(self, date_from: datetime, date_to: datetime | None = None) -> list[AccountFill]:
        """`HYPERLIQUID_FILLS_PAGE` fills an answer: a full one asks for the next, from
        its last millisecond on — what it gives again is known by its id."""
        fills: dict[str, AccountFill] = {}
        start = milliseconds_of(date_from)
        while True:
            page = self._info({
                "type": "userFillsByTime",
                "user": self._account(),
                "startTime": start,
                **({} if date_to is None else {"endTime": milliseconds_of(date_to)}),
            }, items=HYPERLIQUID_FILLS_PAGE)
            known = len(fills)
            for fill in page:
                fills[str(fill["tid"])] = self._fill_of(fill)
                start = max(start, int(fill["time"]))
            # A full page of one millisecond would be asked for again and again.
            if len(page) < HYPERLIQUID_FILLS_PAGE or len(fills) == known:
                break
        return sorted(fills.values(), key=lambda fill: (fill.date_executed, fill.external_id))

    def read_leverage(self, symbol: str) -> int | None:
        value = self._leverage(symbol).get("value")
        return None if value is None else int(value)

    # Readings
    def read_markets(self) -> list[ListedMarket]:
        """The perpetuals of its exchanges still listed."""
        self._list_markets()
        return [market["listed"] for market in self._markets.values() if market["listed"] is not None]

    def read_open_orders(self) -> list[AccountOrder]:
        orders = []
        self._weigh(HYPERLIQUID_INFO_WEIGHT * len(self.dexes))
        for dex in self.dexes:
            for order in self._info({"type": "frontendOpenOrders", "user": self._account(), **self._dex(dex)}, weighed=True) or []:
                orders.append(self._order_of(order, HYPERLIQUID_STATUS_OPEN, int(order["timestamp"])))
        return orders

    def read_order(self, symbol: str, client_order_id: str) -> AccountOrder | None:
        said = self._info({"type": "orderStatus", "user": self._account(), "oid": hyperliquid_cloid(client_order_id)})
        if said.get("status") == HYPERLIQUID_STATUS_UNKNOWN or "order" not in said:
            return None
        return self._order_of(said["order"]["order"], said["order"]["status"], int(said["order"]["statusTimestamp"]))

    def read_positions(self) -> list[AccountPosition]:
        positions = []
        self._weigh(HYPERLIQUID_LIGHT_WEIGHT * len(self.dexes))
        for dex in self.dexes:
            state = self._info({"type": "clearinghouseState", "user": self._account(), **self._dex(dex)}, weighed=True)
            for asset in state.get("assetPositions", []):
                held = asset["position"]
                size = decimal_amount(held["szi"], "szi")
                if size == 0:
                    continue
                value = held.get("positionValue")
                positions.append(AccountPosition(
                    symbol=held["coin"],
                    side=PositionSide.LONG if size > 0 else PositionSide.SHORT,
                    quantity=abs(size),
                    currency_code=HYPERLIQUID_CURRENCY,
                    entry_price=held.get("entryPx"),
                    mark_price=None if value is None else decimal_amount(value, "positionValue") / abs(size),
                    unrealized_pnl=held.get("unrealizedPnl"),
                    leverage=(held.get("leverage") or {}).get("value"),
                    data={**held, "dex": dex},
                ))
        return positions

    def read_price(self, symbol: str) -> Decimal:
        prices = self._mids(dex_of(symbol))
        if symbol not in prices:
            raise BrokerException(message=f"Hyperliquid has no market {symbol}.")
        return decimal_amount(prices[symbol], "price")

    def read_prices(self, symbols: list[str]) -> dict[str, Decimal]:
        """One answer by exchange, however many of its markets are asked."""
        prices: dict[str, Decimal] = {}
        for dex in sorted({dex_of(symbol) for symbol in symbols}):
            mids = self._mids(dex)
            prices.update({symbol: decimal_amount(mids[symbol], "price") for symbol in symbols if dex_of(symbol) == dex and symbol in mids})
        return prices

    def set_leverage(self, symbol: str, leverage: int) -> None:
        """One setting by market, every position there sharing it, on the margin the
        market is already held on — its own, where it allows no other."""
        cross = self._leverage(symbol).get("type", "cross") == "cross"
        self._act({"type": "updateLeverage", "asset": self._market(symbol)["asset"], "isCross": cross, "leverage": int(leverage)}, None)
        self._leverages.pop(symbol, None)

    def _account(self) -> str:
        if not self.address:
            raise BrokerNotConfiguredException(message="No Hyperliquid address.")
        return self.address

    def _act(self, action: dict[str, Any], expires_at: datetime | None) -> Any:
        """An action, signed and sent. A refusal is raised only where Hyperliquid said
        no: no answer, or one that cannot be read, says nothing of whether it was
        done."""
        if self.signer is None:
            raise BrokerNotConfiguredException(message="No key to sign with: this Hyperliquid account is read only.")
        self._nonce = max(self._nonce + 1, milliseconds_of(self.clock()))
        expires_after = None if expires_at is None else milliseconds_of(expires_at)
        response = self._post("/exchange", {
            "action": action,
            "nonce": self._nonce,
            "signature": self.signer.sign(action, self._nonce, expires_after),
            "vaultAddress": None,
            "expiresAfter": expires_after,
        })
        if response.status_code == 429:
            raise BrokerRefusalException(message="Rate limited by Hyperliquid.", kind=RefusalKind.RATE_LIMITED)
        names_an_order = action["type"] in ("cancel", "cancelByCloid", "batchModify")
        if 400 <= response.status_code < 500:
            # Not taken: what it could not read, it did not do.
            raise self._refusal(response.text[:500] or f"HTTP {response.status_code}", names_an_order)
        if response.status_code >= 500:
            raise BrokerException(message=f"Hyperliquid answered {response.status_code} to {action['type']}: {response.text[:200]}")
        try:
            said = response.json()
        except ValueError as error:
            raise BrokerException(message=f"Hyperliquid's answer to {action['type']} cannot be read.") from error
        if said.get("status") != "ok":
            raise self._refusal(str(said.get("response")), names_an_order)
        return said.get("response")

    def _filled(self, order: dict[str, Any], stamp: int, asked: Decimal) -> tuple[Decimal, Decimal | None]:
        """What an order traded, by the account's fills of it: how much, at what price
        on average. Looked for around the moment it ended; where that says less
        than it asked, since it was placed — every fill it ever had."""
        traded, average = Decimal(0), None
        for date_from, date_to in ((moment_of(stamp - FILLS_WINDOW), moment_of(stamp + FILLS_WINDOW)), (moment_of(order["timestamp"]), None)):
            fills = [fill for fill in self.read_fills(date_from, date_to) if fill.order_id == str(order["oid"])]
            if fills:
                traded = sum((fill.quantity for fill in fills), Decimal(0))
                average = sum((fill.quantity * fill.price for fill in fills), Decimal(0)) / traded
            if traded >= asked:
                break
        return traded, average

    # The wire
    def _info(self, payload: dict[str, Any], items: int | None = None, weighed: bool = False) -> Any:
        """A reading. Weighed first against the account's share of what its address
        may ask — unless `weighed` already, with the others of its reading —:
        past it, it fails here rather than at Hyperliquid for every process of
        the address."""
        if not weighed:
            self._weigh(HYPERLIQUID_LIGHT_WEIGHT if payload["type"] in HYPERLIQUID_LIGHT_INFO_TYPES else HYPERLIQUID_INFO_WEIGHT)
        response = self._post("/info", payload)
        if response.status_code >= 400:
            raise BrokerException(message=f"Hyperliquid answered {response.status_code} to {payload['type']}: {response.text[:200]}")
        try:
            said = response.json()
        except ValueError as error:
            raise BrokerException(message=f"Hyperliquid's answer to {payload['type']} cannot be read.") from error
        if items is not None and isinstance(said, list):
            # A few readings weigh one more by twenty items answered.
            self._weight -= len(said) // 20
        return said

    def _leverage(self, symbol: str) -> dict[str, Any]:
        """How a market is set for the account — its leverage, and the margin it is held
        on —, kept a few seconds: read, then set, it is asked once."""
        stamp = self.clock().timestamp()
        known = self._leverages.get(symbol)
        if known is None or stamp - known[0] >= self.LEVERAGE_SECONDS:
            known = (stamp, self._info({"type": "activeAssetData", "user": self._account(), "coin": symbol}).get("leverage") or {})
            self._leverages[symbol] = known
        return known[1]

    def _list_markets(self) -> None:
        """Its exchanges' perpetuals, each with the number Hyperliquid's actions name it
        by: its place on its exchange — delisted ones counted —, a builders'
        exchange starting further on."""
        stamp = self.clock().timestamp()
        if self._markets_at is not None and stamp - self._markets_at < self.MARKETS_SECONDS:
            return
        offsets = {HYPERLIQUID_MAIN_DEX: 0}
        with_builders = any(dex != HYPERLIQUID_MAIN_DEX for dex in self.dexes)
        self._weigh(HYPERLIQUID_INFO_WEIGHT * (len(self.dexes) + (1 if with_builders else 0)))
        if with_builders:
            builders = [exchange["name"] for exchange in self._info({"type": "perpDexs"}, weighed=True) if exchange]
            offsets.update({name: HYPERLIQUID_BUILDER_ASSET_OFFSET + index * HYPERLIQUID_BUILDER_ASSET_STEP for index, name in enumerate(builders)})
        markets: dict[str, dict[str, Any]] = {}
        for dex in self.dexes:
            if dex not in offsets:
                raise BrokerException(message=f"Hyperliquid has no exchange {dex}.")
            for index, perpetual in enumerate(self._info({"type": "meta", **self._dex(dex)}, weighed=True).get("universe", [])):
                name = perpetual["name"]
                decimals = int(perpetual["szDecimals"])
                markets[name] = {
                    "asset": offsets[dex] + index,
                    "size_decimals": decimals,
                    "listed": None if perpetual.get("isDelisted") else ListedMarket(
                        symbol=name,
                        base_asset=name.split(":", 1)[-1],
                        quote_asset=HYPERLIQUID_CURRENCY,
                        kind=MarketKind.PERPETUAL,
                        min_notional=HYPERLIQUID_MIN_NOTIONAL,
                        quantity_step=Decimal(1).scaleb(-decimals),
                        max_leverage=perpetual.get("maxLeverage"),
                        data={**perpetual, "dex": dex},
                    ),
                }
        self._markets = markets
        self._markets_at = stamp

    # Its markets
    def _market(self, symbol: str) -> dict[str, Any]:
        self._list_markets()
        if symbol not in self._markets:
            raise BrokerRefusalException(message=f"Hyperliquid has no market {symbol}.")
        return self._markets[symbol]

    def _mids(self, dex: str) -> dict[str, Any]:
        """An exchange's prices, kept a moment: an order sized at a price and bounded off it asks once, and
        so does a simulated account looking at its resting orders at each thing it is asked."""
        stamp = self.clock().timestamp()
        known = self._prices.get(dex)
        if known is None or not 0 <= stamp - known[0] < self.prices_seconds:
            known = (stamp, self._info({"type": "allMids", **self._dex(dex)}))
            self._prices[dex] = known
        return known[1]

    def _order_of(self, order: dict[str, Any], status: str, stamp: int) -> AccountOrder:
        """An order as Hyperliquid tells it, in the contract's words. What was filled
        of one no longer open is read from the account's fills, and from them
        alone: Hyperliquid says an order set off `triggered` whatever it then
        traded, and one only reducing `filled` once it traded what the account
        held, however much less than it asked."""
        asked = decimal_amount(order["origSz"], "origSz")
        left = decimal_amount(order["sz"], "sz")
        filled, average, reason = asked - left, None, None
        if status == HYPERLIQUID_STATUS_OPEN:
            state = OrderStatus.OPEN
        elif status in (HYPERLIQUID_STATUS_FILLED, HYPERLIQUID_STATUS_TRIGGERED):
            filled, average = self._filled(order, stamp, asked)
            if filled >= asked:
                state = OrderStatus.FILLED
            elif (milliseconds_of(self.clock()) - stamp) / 1000 < self.triggered_grace:
                # Ended a moment ago: what it traded may still be on its way.
                state = OrderStatus.OPEN
            elif status == HYPERLIQUID_STATUS_FILLED and filled == 0:
                # Said filled and not one of its fills left to read — too old —: whole, its limit standing for its price.
                filled, average, state = asked, decimal_amount(order["limitPx"], "limitPx"), OrderStatus.FILLED
            else:
                # It ended having traded that much, and no more.
                state, reason = OrderStatus.CANCELLED, f"{status}, not filled whole"
        elif status.lower().endswith("rejected"):
            state, reason, filled = OrderStatus.REFUSED, status, Decimal(0)
        else:
            state, reason = OrderStatus.CANCELLED, status
        if filled > 0 and average is None:
            filled, average = self._filled(order, stamp, filled)
        kind = str(order.get("orderType", ""))
        return AccountOrder(
            external_id=str(order["oid"]),
            client_order_id=client_order_id_of(order.get("cloid")),
            symbol=order["coin"],
            side=FillSide.BUY if order["side"] == "B" else FillSide.SELL,
            type=self._type_of(kind, order.get("tif")),
            quantity=asked,
            filled_quantity=filled,
            average_price=average,
            trigger_price=order.get("triggerPx") if order.get("isTrigger") else None,
            reduce_only=bool(order.get("reduceOnly")),
            status=state,
            reason=reason,
            date_updated=moment_of(stamp),
            data=order,
        )

    def _placed(self, request: OrderRequest, answer: Any, names_an_order: bool = False) -> AccountOrder:
        """How Hyperliquid says it holds an order just sent: filled, resting, or refused."""
        said = self._first_status(answer)
        if isinstance(said, dict) and "error" in said:
            raise self._refusal(str(said["error"]), names_an_order)
        trigger = None if request.trigger_price is None else hyperliquid_price(request.trigger_price, self._market(request.symbol)["size_decimals"])
        common = {
            "client_order_id": request.client_order_id,
            "symbol": request.symbol,
            "side": request.side,
            "type": request.type,
            "quantity": request.quantity,
            "trigger_price": trigger,
            "reduce_only": request.reduce_only,
            "date_updated": self.clock(),
            "data": said if isinstance(said, dict) else {"status": said},
        }
        if isinstance(said, dict) and "filled" in said:
            filled = decimal_amount(said["filled"]["totalSz"], "totalSz")
            # Taken at once or dropped: what the book did not take of it is no longer there.
            return AccountOrder(
                external_id=str(said["filled"]["oid"]),
                status=OrderStatus.FILLED if filled >= request.quantity else OrderStatus.CANCELLED,
                filled_quantity=filled,
                average_price=said["filled"]["avgPx"],
                reason=None if filled >= request.quantity else "not filled whole",
                **common,
            )
        resting = said.get("resting") if isinstance(said, dict) else None
        return AccountOrder(external_id=None if resting is None else str(resting["oid"]), status=OrderStatus.OPEN, **common)

    def _post(self, path: str, payload: dict[str, Any]) -> requests.Response:
        try:
            return self.send("POST", f"{self.base_url}{path}", json=payload, headers={"Content-Type": "application/json"}, timeout=self.timeout)
        except requests.RequestException as error:
            raise BrokerException(message=f"Hyperliquid is out of reach: {error}") from error

    def _weigh(self, weight: int) -> None:
        """What a reading weighs taken off what the account may still read, or the
        reading failed with nothing taken: what was left goes on filling up."""
        # One weighing more than the whole share goes once all of it is there: it would never otherwise.
        if self._weight_left() < min(weight, self.weight_per_minute):
            raise BrokerThrottledException(message="This account's share of what its address may ask Hyperliquid a minute is spent.")
        self._weight -= weight

    def _weight_left(self) -> float:
        """What the account may still read now: its share a minute, given back as time passes."""
        stamp = self.clock().timestamp()
        if self._weight is None:
            self._weight = float(self.weight_per_minute)
        else:
            self._weight = min(float(self.weight_per_minute), self._weight + (stamp - self._weight_at) * self.weight_per_minute / 60)
        self._weight_at = stamp
        return self._weight

    # What an order is, there and here
    def _wire(self, request: OrderRequest) -> dict[str, Any]:
        """An order as Hyperliquid reads it, its keys in the order its signature is
        made over: `a`, `b`, `p`, `s`, `r`, `t`, then `c`."""
        market = self._market(request.symbol)
        decimals = market["size_decimals"]
        size = request.quantity.quantize(Decimal(1).scaleb(-decimals))
        if size != request.quantity or size <= 0:
            raise BrokerRefusalException(message=f"{plain(request.quantity)} is no size of {request.symbol}: its sizes have {decimals} decimals.")
        buys = request.side is FillSide.BUY
        if request.type is OrderType.MARKET:
            limit = hyperliquid_price(self.read_price(request.symbol) * (1 + self.slippage if buys else 1 - self.slippage), decimals)
            kind: dict[str, Any] = {"limit": {"tif": "Ioc"}}
        elif request.type in (OrderType.STOP_MARKET, OrderType.TAKE_PROFIT_MARKET):
            trigger = hyperliquid_price(request.trigger_price, decimals)
            limit = hyperliquid_price(trigger * (1 + self.trigger_slippage if buys else 1 - self.trigger_slippage), decimals)
            kind = {"trigger": {"isMarket": True, "triggerPx": plain(trigger), "tpsl": "sl" if request.type is OrderType.STOP_MARKET else "tp"}}
        else:
            raise BrokerRefusalException(message=f"Orders of type {request.type.value} are not sent to Hyperliquid from here.")
        wire: dict[str, Any] = {"a": market["asset"], "b": buys, "p": plain(limit), "s": plain(size), "r": request.reduce_only, "t": kind}
        if request.client_order_id is not None:
            wire["c"] = hyperliquid_cloid(request.client_order_id)
        return wire
