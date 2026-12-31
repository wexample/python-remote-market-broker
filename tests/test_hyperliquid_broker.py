"""The Hyperliquid account against a Hyperliquid that answers from a script: what it asks,
and what it makes of each answer. The answers have the shape of the real ones."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
import requests

from wexample_remote_market_broker import (
    AbstractOrderGateway,
    BrokerException,
    BrokerNotConfiguredException,
    BrokerRefusalException,
    BrokerThrottledException,
    FillSide,
    MarketKind,
    OrderRequest,
    OrderStatus,
    OrderType,
    PositionSide,
    RefusalKind,
)
from wexample_remote_market_broker.classes.hyperliquid_broker import HyperliquidBroker
from wexample_remote_market_broker.helper.hyperliquid import hyperliquid_price

ADDRESS = "0x00000000000000000000000000000000000000aa"
NAME = "0123456789abcdef0123456789abcdef"
OTHER = "fedcba9876543210fedcba9876543210"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
NOW_MS = int(NOW.timestamp() * 1000)

META = {
    "": {"universe": [
        {"szDecimals": 5, "name": "BTC", "maxLeverage": 40, "marginTableId": 56},
        {"szDecimals": 4, "name": "ETH", "maxLeverage": 25, "marginTableId": 55},
        {"szDecimals": 0, "name": "OLD", "maxLeverage": 3, "marginTableId": 1, "isDelisted": True},
        {"szDecimals": 2, "name": "SOL", "maxLeverage": 20, "marginTableId": 54},
    ]},
    "xyz": {"universe": [
        {"szDecimals": 4, "name": "xyz:XYZ100", "maxLeverage": 30, "marginTableId": 30},
        {"szDecimals": 2, "name": "xyz:GOLD", "maxLeverage": 20, "marginTableId": 20, "onlyIsolated": True},
    ]},
}
MIDS = {"": {"BTC": "100000.5", "ETH": "3000.25", "SOL": "150.123"}, "xyz": {"xyz:GOLD": "4100.5"}}


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Signer:
    """Signs nothing: says what it was asked to sign."""

    def __init__(self) -> None:
        self.signed: list[tuple[dict, int, int | None]] = []

    def sign(self, action: dict, nonce: int, expires_after: int | None) -> dict:
        self.signed.append((action, nonce, expires_after))
        return {"r": "0x1", "s": "0x2", "v": 27}


class Hyperliquid:
    """What a test's Hyperliquid answers: each reading by its type, each action in turn."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict]] = []
        self.info: dict[str, Any] = {
            "perpDexs": [None, {"name": "xyz"}, {"name": "flx"}],
            "meta": lambda payload: META[payload.get("dex", "")],
            "allMids": lambda payload: MIDS[payload.get("dex", "")],
        }
        self.exchange: list[Any] = []

    def __call__(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        payload = kwargs["json"]
        path = url.rsplit("/", 1)[-1]
        self.asked.append((path, payload))
        if path == "exchange":
            said = self.exchange.pop(0)
        else:
            said = self.info[payload["type"]]
            said = said(payload) if callable(said) else said
        if isinstance(said, Exception):
            raise said
        status, body = said if isinstance(said, tuple) else (200, said)
        response = requests.Response()
        response.status_code = status
        response._content = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        return response

    def actions(self) -> list[dict]:
        return [payload for path, payload in self.asked if path == "exchange"]

    def readings(self, kind: str) -> list[dict]:
        return [payload for path, payload in self.asked if path == "info" and payload["type"] == kind]


def make(signed: bool = True, **options: Any) -> tuple[HyperliquidBroker, Hyperliquid, Signer, Clock]:
    hyperliquid, signer, clock = Hyperliquid(), Signer(), Clock()
    broker = HyperliquidBroker(address=ADDRESS, signer=signer if signed else None, transport=hyperliquid, clock=clock, **options)
    return broker, hyperliquid, signer, clock


def ok(*statuses: Any, kind: str = "order") -> dict:
    return {"status": "ok", "response": {"type": kind, "data": {"statuses": list(statuses)}}}


def market(side: FillSide, quantity: str, symbol: str = "BTC", **options: Any) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=side, quantity=quantity, kind=MarketKind.PERPETUAL, client_order_id=NAME, **options)


def trigger(kind: OrderType, side: FillSide, quantity: str, price: str, symbol: str = "BTC", name: str = NAME) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=side, quantity=quantity, type=kind, trigger_price=price, reduce_only=True, kind=MarketKind.PERPETUAL, client_order_id=name)


def held(status: str, order: dict, stamp: int = NOW_MS) -> dict:
    base = {
        "coin": "BTC", "side": "A", "limitPx": "94525.0", "sz": "0.01", "oid": 4242, "timestamp": NOW_MS - 60_000, "triggerCondition": "N/A",
        "isTrigger": False, "triggerPx": "0.0", "children": [], "isPositionTpsl": False, "reduceOnly": True, "orderType": "Limit",
        "origSz": "0.01", "tif": "Ioc", "cloid": f"0x{NAME}",
    }
    return {"status": "order", "order": {"order": {**base, **order}, "status": status, "statusTimestamp": stamp}}


def fill(tid: int, size: str, price: str, oid: int = 4242, **more: Any) -> dict:
    return {
        "coin": "BTC", "px": price, "sz": size, "side": "A", "time": NOW_MS - 1000, "startPosition": "0.01", "dir": "Close Long", "closedPnl": "1.5",
        "hash": "0xabc", "oid": oid, "crossed": True, "fee": "0.045", "tid": tid, "feeToken": "USDC", "twapId": None, "cloid": f"0x{NAME}", **more,
    }


# Its markets


def test_it_is_an_account_orders_are_placed_on() -> None:
    broker, _, _, _ = make()

    assert isinstance(broker, AbstractOrderGateway)
    assert (broker.get_name(), broker.get_key()) == ("hyperliquid", "market_broker_hyperliquid")


def test_its_exchanges_perpetuals_are_listed_but_the_delisted() -> None:
    broker, hyperliquid, _, _ = make()

    markets = {listed.symbol: listed for listed in broker.read_markets()}

    assert sorted(markets) == ["BTC", "ETH", "SOL", "xyz:GOLD", "xyz:XYZ100"]
    gold = markets["xyz:GOLD"]
    assert (gold.base_asset, gold.quote_asset, gold.kind, gold.min_notional, gold.quantity_step, gold.max_leverage) == ("GOLD", "USDC", MarketKind.PERPETUAL, Decimal("10"), Decimal("0.01"), Decimal("20"))
    assert markets["BTC"].quantity_step == Decimal("0.00001")
    # Listed once, kept: a second reading asks nothing.
    broker.read_markets()
    assert len(hyperliquid.readings("meta")) == 2


@pytest.mark.parametrize(
    ("price", "decimals", "taken"),
    [
        ("1234.5678", 2, "1234.6"),
        ("105000.525", 5, "105000"),
        ("123456.7", 0, "123460"),
        ("123456", 0, "123456"),
        ("0.00123456", 0, "0.001235"),
        ("3000.2449", 4, "3000.2"),
        ("12.34567", 4, "12.35"),
        ("0.5", 2, "0.5"),
    ],
)
def test_a_price_has_five_significant_figures_and_no_more_decimals_than_its_market_takes(price: str, decimals: int, taken: str) -> None:
    assert hyperliquid_price(Decimal(price), decimals) == Decimal(taken)


# Orders


def test_an_order_at_the_market_is_a_limit_taken_at_once_priced_off_the_mid() -> None:
    broker, hyperliquid, signer, clock = make()
    hyperliquid.exchange.append(ok({"filled": {"totalSz": "0.01", "avgPx": "100010.0", "oid": 4242}}))

    order = broker.place_order(market(FillSide.BUY, "0.01", expires_at=NOW + timedelta(seconds=15)))

    [sent] = hyperliquid.actions()
    assert sent["action"] == {
        "type": "order",
        "orders": [{"a": 0, "b": True, "p": "105000", "s": "0.01", "r": False, "t": {"limit": {"tif": "Ioc"}}, "c": f"0x{NAME}"}],
        "grouping": "na",
    }
    assert list(sent["action"]["orders"][0]) == ["a", "b", "p", "s", "r", "t", "c"]
    assert (sent["nonce"], sent["expiresAfter"], sent["vaultAddress"]) == (NOW_MS, NOW_MS + 15_000, None)
    assert signer.signed == [(sent["action"], NOW_MS, NOW_MS + 15_000)]
    assert (order.status, order.filled_quantity, order.average_price, order.external_id, order.client_order_id) == (OrderStatus.FILLED, Decimal("0.01"), Decimal("100010.0"), "4242", NAME)


def test_a_sale_at_the_market_is_priced_under_the_mid_on_its_market_s_own_number() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange.append(ok({"filled": {"totalSz": "1.5", "avgPx": "3000.0", "oid": 7}}))

    broker.place_order(market(FillSide.SELL, "1.5", symbol="ETH", reduce_only=True))

    wire = hyperliquid.actions()[0]["action"]["orders"][0]
    # 3000.25 less 5 %: 2850.2375, five significant figures.
    assert (wire["a"], wire["b"], wire["p"], wire["s"], wire["r"]) == (1, False, "2850.2", "1.5", True)


def test_a_market_of_a_builders_exchange_is_numbered_past_the_main_one_s() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange.append(ok({"filled": {"totalSz": "0.5", "avgPx": "4100.0", "oid": 7}}))

    broker.place_order(market(FillSide.BUY, "0.5", symbol="xyz:GOLD"))

    # The second market of the first builders' exchange. SOL, on the main one, is the fourth: a delisted one keeps its number.
    assert hyperliquid.actions()[0]["action"]["orders"][0]["a"] == 110_001
    assert hyperliquid.readings("allMids")[-1] == {"type": "allMids", "dex": "xyz"}
    assert broker._market("SOL")["asset"] == 3


def test_what_the_book_did_not_take_of_an_order_at_the_market_is_dropped() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange.append(ok({"filled": {"totalSz": "0.004", "avgPx": "100010.0", "oid": 4242}}))

    order = broker.place_order(market(FillSide.BUY, "0.01"))

    assert (order.status, order.filled_quantity, order.reason) == (OrderStatus.CANCELLED, Decimal("0.004"), "not filled whole")


def test_a_stop_is_a_market_order_once_set_off_bounded_a_little_past_its_trigger() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange.append(ok({"resting": {"oid": 5151, "cloid": f"0x{NAME}"}}))

    order = broker.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.01", "95000.123"))

    wire = hyperliquid.actions()[0]["action"]["orders"][0]
    assert wire == {"a": 0, "b": False, "p": "94525", "s": "0.01", "r": True, "t": {"trigger": {"isMarket": True, "triggerPx": "95000", "tpsl": "sl"}}, "c": f"0x{NAME}"}
    assert list(wire["t"]["trigger"]) == ["isMarket", "triggerPx", "tpsl"]
    assert (order.status, order.external_id, order.trigger_price, order.filled_quantity) == (OrderStatus.OPEN, "5151", Decimal("95000"), Decimal("0"))


def test_a_target_buying_a_short_back_is_bounded_above_its_trigger() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange.append(ok({"resting": {"oid": 5152}}))

    broker.place_order(trigger(OrderType.TAKE_PROFIT_MARKET, FillSide.BUY, "2", "140.004", symbol="SOL"))

    wire = hyperliquid.actions()[0]["action"]["orders"][0]
    assert (wire["p"], wire["t"]["trigger"]["triggerPx"], wire["t"]["trigger"]["tpsl"]) == ("140.7", "140", "tp")


def test_a_size_its_market_does_not_count_is_refused_before_anything_is_sent() -> None:
    broker, hyperliquid, _, _ = make()

    with pytest.raises(BrokerRefusalException):
        broker.place_order(market(FillSide.BUY, "1.234", symbol="SOL"))
    with pytest.raises(BrokerRefusalException):
        broker.place_order(market(FillSide.BUY, "1", symbol="DOGE"))

    assert hyperliquid.actions() == []


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        ({"status": "err", "response": "Too many cumulative requests sent (10001 > 10000) for cumulative volume traded $0.00."}, RefusalKind.RATE_LIMITED),
        (ok({"error": "Order must have minimum value of $10. asset=0"}), RefusalKind.OTHER),
        (ok({"error": "Order could not immediately match against any resting orders. asset=0"}), RefusalKind.OTHER),
        # Said of an order being placed, « filled » is no order gone.
        (ok({"error": "Insufficient margin: order would be filled past the account's margin."}), RefusalKind.OTHER),
        ((429, "rate limited"), RefusalKind.RATE_LIMITED),
        ((422, "Failed to deserialize the JSON body into the target type"), RefusalKind.OTHER),
        # Signed with a moment it may be taken until, reaching it later: not looked at, sent again in time it may go.
        ({"status": "err", "response": "Action already expired"}, RefusalKind.EXPIRED),
    ],
)
def test_an_answer_saying_no_is_a_refusal_in_hyperliquid_s_words(answer: Any, kind: RefusalKind) -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange.append(answer)

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.place_order(market(FillSide.BUY, "0.01"))

    assert refusal.value.kind is kind


@pytest.mark.parametrize("answer", [(502, "Bad Gateway"), (200, "<html>"), requests.ConnectionError("reset"), requests.Timeout("too long")])
def test_no_answer_that_can_be_read_is_no_refusal_the_order_may_be_there(answer: Any) -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange.append(answer)

    with pytest.raises(BrokerException) as failure:
        broker.place_order(market(FillSide.BUY, "0.01"))

    assert not isinstance(failure.value, BrokerRefusalException)


def test_an_order_is_taken_off_by_hyperliquid_s_id_once_known_by_its_name_else() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange += [ok("success", kind="cancel"), ok("success", kind="cancel")]

    broker.cancel_order("ETH", client_order_id=NAME, external_id="5151")
    broker.cancel_order("xyz:GOLD", client_order_id=NAME)

    by_id, by_name = (sent["action"] for sent in hyperliquid.actions())
    assert by_id == {"type": "cancel", "cancels": [{"a": 1, "o": 5151}]}
    assert by_name == {"type": "cancelByCloid", "cancels": [{"asset": 110_001, "cloid": f"0x{NAME}"}]}


def test_an_order_no_longer_there_is_refused_as_gone() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange.append(ok({"error": "Order was never placed, already canceled, or filled. asset=0"}, kind="cancel"))

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.cancel_order("BTC", external_id="5151")

    assert refusal.value.kind is RefusalKind.GONE


def test_a_resting_order_is_replaced_in_one_action_under_a_new_name() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange += [ok({"resting": {"oid": 6161}}), {"status": "err", "response": "Cannot modify canceled or filled order"}]

    moved = broker.modify_order("BTC", NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.01", "96000", name=OTHER))

    action = hyperliquid.actions()[0]["action"]
    assert (action["type"], action["modifies"][0]["oid"], action["modifies"][0]["order"]["c"]) == ("batchModify", f"0x{NAME}", f"0x{OTHER}")
    assert action["modifies"][0]["order"]["t"]["trigger"]["triggerPx"] == "96000"
    assert (moved.status, moved.external_id, moved.client_order_id) == (OrderStatus.OPEN, "6161", OTHER)
    with pytest.raises(BrokerRefusalException) as refusal:
        broker.modify_order("BTC", NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.01", "97000", name=OTHER))
    assert refusal.value.kind is RefusalKind.GONE


def test_two_actions_of_one_millisecond_are_signed_with_two_nonces() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.exchange += [ok("success", kind="cancel")] * 3

    for _ in range(3):
        broker.cancel_order("BTC", external_id="1")

    assert [sent["nonce"] for sent in hyperliquid.actions()] == [NOW_MS, NOW_MS + 1, NOW_MS + 2]


def test_an_account_without_a_key_is_read_and_sends_nothing() -> None:
    broker, hyperliquid, _, _ = make(signed=False)

    for act in (
        lambda: broker.place_order(market(FillSide.BUY, "0.01")),
        lambda: broker.cancel_order("BTC", external_id="1"),
        lambda: broker.set_leverage("BTC", 3),
    ):
        hyperliquid.info["activeAssetData"] = {"leverage": {"type": "cross", "value": 20}}
        with pytest.raises(BrokerNotConfiguredException) as failure:
            act()
        assert not isinstance(failure.value, BrokerRefusalException)

    assert hyperliquid.actions() == []
    assert broker.read_price("BTC") == Decimal("100000.5")


# An order read back


def test_an_order_hyperliquid_never_heard_of_is_none() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["orderStatus"] = {"status": "unknownOid"}

    assert broker.read_order("BTC", NAME) is None
    assert hyperliquid.readings("orderStatus") == [{"type": "orderStatus", "user": ADDRESS, "oid": f"0x{NAME}"}]


def test_a_stop_resting_is_open_and_no_fill_is_read_for_it() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["orderStatus"] = held("open", {"isTrigger": True, "triggerPx": "95000.0", "orderType": "Stop Market", "tif": None})

    order = broker.read_order("BTC", NAME)

    assert (order.status, order.type, order.trigger_price, order.filled_quantity, order.reduce_only) == (OrderStatus.OPEN, OrderType.STOP_MARKET, Decimal("95000.0"), Decimal("0"), True)
    assert (order.external_id, order.client_order_id, order.side) == ("4242", NAME, FillSide.SELL)
    assert hyperliquid.readings("userFillsByTime") == []


def test_an_order_filled_says_what_it_traded_by_the_account_s_fills_of_it() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["orderStatus"] = held("filled", {"sz": "0.0"})
    hyperliquid.info["userFillsByTime"] = [fill(1, "0.004", "100000"), fill(2, "0.006", "100010"), fill(3, "5", "1", oid=999)]

    order = broker.read_order("BTC", NAME)

    assert (order.status, order.filled_quantity, order.average_price, order.type) == (OrderStatus.FILLED, Decimal("0.01"), Decimal("100006"), OrderType.MARKET)


def test_a_stop_set_off_is_said_triggered_and_its_fills_say_it_is_filled() -> None:
    # As Hyperliquid tells it: `triggered`, its size still whole, its fills under the same id.
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["orderStatus"] = held("triggered", {"isTrigger": True, "triggerPx": "95000.0", "orderType": "Stop Market", "tif": None})
    hyperliquid.info["userFillsByTime"] = [fill(1, "0.01", "94990")]

    order = broker.read_order("BTC", NAME)

    assert (order.status, order.filled_quantity, order.average_price) == (OrderStatus.FILLED, Decimal("0.01"), Decimal("94990"))


def test_a_stop_set_off_a_moment_ago_is_still_there_until_its_fills_show() -> None:
    broker, hyperliquid, _, clock = make()
    hyperliquid.info["orderStatus"] = held("triggered", {"isTrigger": True, "triggerPx": "95000.0", "orderType": "Stop Market"}, stamp=NOW_MS - 2000)
    hyperliquid.info["userFillsByTime"] = []

    assert broker.read_order("BTC", NAME).status is OrderStatus.OPEN

    # Still nothing ten seconds on: what it was set off for found no taker within its bound.
    clock.now += timedelta(seconds=20)
    dropped = broker.read_order("BTC", NAME)

    assert (dropped.status, dropped.filled_quantity, dropped.reason) == (OrderStatus.CANCELLED, Decimal("0"), "triggered, not filled whole")


def test_a_stop_set_off_and_filled_in_part_ends_with_what_it_traded() -> None:
    broker, hyperliquid, _, clock = make()
    hyperliquid.info["orderStatus"] = held("triggered", {"isTrigger": True, "triggerPx": "95000.0", "orderType": "Stop Market"}, stamp=NOW_MS - 60_000)
    hyperliquid.info["userFillsByTime"] = [fill(1, "0.004", "94990")]

    order = broker.read_order("BTC", NAME)

    assert (order.status, order.filled_quantity, order.average_price) == (OrderStatus.CANCELLED, Decimal("0.004"), Decimal("94990"))


@pytest.mark.parametrize(
    ("said", "status", "reason"),
    [
        ("canceled", OrderStatus.CANCELLED, "canceled"),
        ("reduceOnlyCanceled", OrderStatus.CANCELLED, "reduceOnlyCanceled"),
        ("marginCanceled", OrderStatus.CANCELLED, "marginCanceled"),
        ("minTradeNtlRejected", OrderStatus.REFUSED, "minTradeNtlRejected"),
        ("reduceOnlyRejected", OrderStatus.REFUSED, "reduceOnlyRejected"),
    ],
)
def test_an_order_hyperliquid_dropped_says_why_in_its_word(said: str, status: OrderStatus, reason: str) -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["orderStatus"] = held(said, {"isTrigger": True, "triggerPx": "95000.0", "orderType": "Stop Market"})

    order = broker.read_order("BTC", NAME)

    assert (order.status, order.reason, order.filled_quantity) == (status, reason, Decimal("0"))
    assert hyperliquid.readings("userFillsByTime") == []


def test_an_order_said_filled_whose_fills_are_too_old_to_read_is_filled_at_its_limit() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["orderStatus"] = held("filled", {"sz": "0.0", "limitPx": "94525.0"}, stamp=NOW_MS - 86_400_000)
    hyperliquid.info["userFillsByTime"] = []

    order = broker.read_order("BTC", NAME)

    assert (order.status, order.filled_quantity, order.average_price) == (OrderStatus.FILLED, Decimal("0.01"), Decimal("94525.0"))


def test_an_order_only_reducing_said_filled_for_less_than_it_asked_ends_with_what_it_traded() -> None:
    # As Hyperliquid tells a stop set off for more than the account still held: `filled`, nothing left of it,
    # and one fill for what there was to reduce.
    broker, hyperliquid, _, _ = make()
    stop = {"isTrigger": True, "triggerPx": "85.117", "orderType": "Stop Market", "tif": None, "side": "B", "origSz": "0.126", "sz": "0.0", "limitPx": "85.5"}
    hyperliquid.info["orderStatus"] = held("filled", stop, stamp=NOW_MS - 60_000)
    hyperliquid.info["userFillsByTime"] = [fill(1, "0.006", "85.17")]

    order = broker.read_order("BTC", NAME)

    assert (order.status, order.quantity, order.filled_quantity, order.average_price) == (OrderStatus.CANCELLED, Decimal("0.126"), Decimal("0.006"), Decimal("85.17"))
    assert order.reason == "filled, not filled whole"


def test_an_order_said_filled_a_moment_ago_waits_for_its_fills_to_show() -> None:
    broker, hyperliquid, _, clock = make()
    hyperliquid.info["orderStatus"] = held("filled", {"sz": "0.0"}, stamp=NOW_MS - 2000)
    hyperliquid.info["userFillsByTime"] = [fill(1, "0.004", "100000")]

    soon = broker.read_order("BTC", NAME)
    assert (soon.status, soon.filled_quantity) == (OrderStatus.OPEN, Decimal("0.004"))

    # The rest of them shown: filled.
    hyperliquid.info["userFillsByTime"] = [fill(1, "0.004", "100000"), fill(2, "0.006", "100010")]
    assert broker.read_order("BTC", NAME).status is OrderStatus.FILLED

    # None other ten seconds on: it traded that much.
    hyperliquid.info["userFillsByTime"] = [fill(1, "0.004", "100000")]
    clock.now += timedelta(seconds=20)
    later = broker.read_order("BTC", NAME)
    assert (later.status, later.filled_quantity, later.reason) == (OrderStatus.CANCELLED, Decimal("0.004"), "filled, not filled whole")


def test_what_an_order_traded_is_read_since_it_was_placed_where_the_moment_it_ended_says_less() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["orderStatus"] = held("filled", {"sz": "0.0"}, stamp=NOW_MS - 60_000)
    # Around the moment it ended, its last fill alone; since it was placed, the one before too.
    hyperliquid.info["userFillsByTime"] = lambda payload: [fill(2, "0.006", "100010")] if "endTime" in payload else [fill(1, "0.004", "100000"), fill(2, "0.006", "100010")]

    order = broker.read_order("BTC", NAME)

    assert (order.status, order.filled_quantity, order.average_price) == (OrderStatus.FILLED, Decimal("0.01"), Decimal("100006"))
    assert len(hyperliquid.readings("userFillsByTime")) == 2


def test_every_order_resting_on_its_exchanges_is_read_whoever_placed_it() -> None:
    broker, hyperliquid, _, _ = make()
    resting = held("open", {"isTrigger": True, "triggerPx": "95000.0", "orderType": "Stop Market"})["order"]["order"]
    by_hand = {**resting, "coin": "xyz:GOLD", "oid": 77, "cloid": None, "orderType": "Limit", "isTrigger": False, "tif": "Gtc", "reduceOnly": False, "side": "B"}
    hyperliquid.info["frontendOpenOrders"] = lambda payload: [by_hand] if payload.get("dex") == "xyz" else [resting]

    ours, theirs = broker.read_open_orders()

    assert [payload.get("dex") for payload in hyperliquid.readings("frontendOpenOrders")] == [None, "xyz"]
    assert (ours.client_order_id, ours.type, ours.status, ours.trigger_price) == (NAME, OrderType.STOP_MARKET, OrderStatus.OPEN, Decimal("95000.0"))
    assert (theirs.client_order_id, theirs.symbol, theirs.type, theirs.side, theirs.trigger_price) == (None, "xyz:GOLD", OrderType.LIMIT, FillSide.BUY, None)


# The account


def test_what_it_holds_is_read_on_each_of_its_exchanges() -> None:
    broker, hyperliquid, _, _ = make()

    def state(payload: dict) -> dict:
        held_there = {
            None: [("BTC", "0.5", "100000.0", "50500.0"), ("ETH", "0.0", None, "0.0")],
            "xyz": [("xyz:GOLD", "-2.5", "4000.0", "10250.0")],
        }[payload.get("dex")]
        return {"assetPositions": [
            {"type": "oneWay", "position": {"coin": coin, "szi": size, "entryPx": entry, "positionValue": value, "unrealizedPnl": "12.5", "leverage": {"type": "cross", "value": 3}}}
            for coin, size, entry, value in held_there
        ]}

    hyperliquid.info["clearinghouseState"] = state

    long, short = broker.read_positions()

    assert (long.symbol, long.side, long.quantity, long.entry_price, long.mark_price, long.leverage) == ("BTC", PositionSide.LONG, Decimal("0.5"), Decimal("100000.0"), Decimal("101000"), Decimal("3"))
    assert (short.symbol, short.side, short.quantity, short.signed_quantity(), short.mark_price) == ("xyz:GOLD", PositionSide.SHORT, Decimal("2.5"), Decimal("-2.5"), Decimal("4100"))
    assert hyperliquid.readings("clearinghouseState") == [{"type": "clearinghouseState", "user": ADDRESS}, {"type": "clearinghouseState", "user": ADDRESS, "dex": "xyz"}]


def test_its_fills_are_read_page_after_page_each_known_by_its_id() -> None:
    broker, hyperliquid, _, _ = make(weight_per_minute=10_000)
    first = [fill(tid, "0.001", "100000", time=NOW_MS + tid) for tid in range(2000)]
    # The next page starts on the last one's millisecond: it gives that fill again.
    second = [fill(1999, "0.001", "100000", time=NOW_MS + 1999), fill(2000, "0.5", "99000", time=NOW_MS + 5000, cloid=None, side="B")]
    hyperliquid.info["userFillsByTime"] = lambda payload: first if payload["startTime"] == NOW_MS else second

    fills = broker.read_fills(NOW)

    assert len(fills) == 2001
    assert [payload["startTime"] for payload in hyperliquid.readings("userFillsByTime")] == [NOW_MS, NOW_MS + 1999]
    ours, by_hand = fills[0], fills[-1]
    assert (ours.external_id, ours.order_id, ours.client_order_id, ours.side, ours.fee, ours.fee_currency_code, ours.realized_pnl) == ("0", "4242", NAME, FillSide.SELL, Decimal("0.045"), "USDC", Decimal("1.5"))
    assert (by_hand.external_id, by_hand.client_order_id, by_hand.side, by_hand.quantity, by_hand.price) == ("2000", None, FillSide.BUY, Decimal("0.5"), Decimal("99000"))
    assert by_hand.date_executed == NOW + timedelta(seconds=5)


def test_a_market_its_exchange_settled_is_told_from_an_order_of_the_account_s() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["userFillsByTime"] = [
        fill(1, "1.288", "755.16", coin="xyz:SNDK", cloid=None, dir="Settlement", startPosition="1.288", closedPnl="-18.92072", fee="0.0"),
        fill(2, "0.001", "100000"),
    ]

    settled, sold = broker.read_fills(NOW)

    assert (settled.settlement, settled.symbol, settled.side, settled.price, settled.fee, settled.client_order_id) == (True, "xyz:SNDK", FillSide.SELL, Decimal("755.16"), Decimal("0"), None)
    assert sold.settlement is False


def test_several_markets_prices_are_one_answer_by_exchange() -> None:
    broker, hyperliquid, _, _ = make()

    prices = broker.read_prices(["BTC", "ETH", "xyz:GOLD", "DOGE"])

    assert prices == {"BTC": Decimal("100000.5"), "ETH": Decimal("3000.25"), "xyz:GOLD": Decimal("4100.5")}
    assert len(hyperliquid.readings("allMids")) == 2
    with pytest.raises(BrokerException):
        broker.read_price("DOGE")


def test_an_exchange_s_prices_are_kept_a_moment_then_read_again() -> None:
    broker, hyperliquid, _, clock = make()

    broker.read_price("BTC")
    broker.read_prices(["BTC", "ETH"])
    broker.read_price("xyz:GOLD")
    clock.now += timedelta(milliseconds=900)
    broker.read_price("ETH")
    assert [payload.get("dex") for payload in hyperliquid.readings("allMids")] == [None, "xyz"]

    clock.now += timedelta(milliseconds=200)
    MIDS[""]["BTC"] = "100001.5"
    try:
        assert broker.read_price("BTC") == Decimal("100001.5")
    finally:
        MIDS[""]["BTC"] = "100000.5"
    assert len(hyperliquid.readings("allMids")) == 3


def test_its_fees_are_kept_an_hour() -> None:
    broker, hyperliquid, _, clock = make()
    hyperliquid.info["userFees"] = {"userAddRate": "0.00015", "userCrossRate": "0.00045"}

    for _ in range(5):
        assert broker.read_fees(MarketKind.PERPETUAL).taker_rate == Decimal("0.00045")
    clock.now += timedelta(minutes=59)
    broker.read_fees(MarketKind.PERPETUAL)
    assert len(hyperliquid.readings("userFees")) == 1

    clock.now += timedelta(minutes=2)
    broker.read_fees(MarketKind.PERPETUAL)
    assert len(hyperliquid.readings("userFees")) == 2


def test_its_allowance_its_fees_and_a_market_s_leverage_are_read() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["userRateLimit"] = {"cumVlm": "18914.2", "nRequestsUsed": 24509, "nRequestsCap": 28914, "nRequestsSurplus": 0}
    hyperliquid.info["userFees"] = {"userAddRate": "0.00015", "userCrossRate": "0.00045", "userSpotCrossRate": "0.0007"}
    hyperliquid.info["activeAssetData"] = {"user": ADDRESS, "coin": "xyz:GOLD", "leverage": {"type": "isolated", "value": 20}, "markPx": "4100"}
    hyperliquid.exchange.append({"status": "ok", "response": {"type": "default"}})

    allowance = broker.read_allowance()
    fees = broker.read_fees(MarketKind.PERPETUAL)

    assert (allowance.used, allowance.allowed, allowance.remaining()) == (24509, 28914, 4405)
    assert (fees.taker_rate, fees.maker_rate, fees.currency_code) == (Decimal("0.00045"), Decimal("0.00015"), "USDC")
    assert broker.read_leverage("xyz:GOLD") == 20

    broker.set_leverage("xyz:GOLD", 1)

    # Set on the margin the market is held on, read a moment ago: asked once.
    assert hyperliquid.actions()[0]["action"] == {"type": "updateLeverage", "asset": 110_001, "isCross": False, "leverage": 1}
    assert len(hyperliquid.readings("activeAssetData")) == 1


def test_its_readings_stay_within_its_share_of_what_its_address_may_ask() -> None:
    broker, hyperliquid, _, clock = make(weight_per_minute=42, prices_seconds=0.0)
    hyperliquid.info["userRateLimit"] = {"nRequestsUsed": 1, "nRequestsCap": 2}

    broker.read_allowance()
    broker.read_allowance()
    broker.read_price("BTC")
    # Two heavy readings and a light one, forty-two: nothing more leaves, heavy or light — throttled here,
    # no silence of Hyperliquid's and no refusal.
    with pytest.raises(BrokerThrottledException):
        broker.read_allowance()
    with pytest.raises(BrokerThrottledException):
        broker.read_price("BTC")
    assert len(hyperliquid.asked) == 3

    # Half a minute gives half of it back.
    clock.now += timedelta(seconds=30)
    broker.read_allowance()
    assert len(hyperliquid.asked) == 4


def test_a_reading_of_several_requests_goes_whole_or_not_at_all() -> None:
    broker, hyperliquid, _, clock = make(weight_per_minute=60)
    hyperliquid.info["frontendOpenOrders"] = []
    hyperliquid.info["userRateLimit"] = {"nRequestsUsed": 1, "nRequestsCap": 2}

    # Sixty: the orders resting on its two exchanges, forty; twenty left.
    broker.read_open_orders()
    assert len(hyperliquid.asked) == 2

    # Forty again: not one of its two requests leaves, and what was left is not spent — a lighter reading goes.
    with pytest.raises(BrokerThrottledException):
        broker.read_open_orders()
    assert len(hyperliquid.asked) == 2
    broker.read_allowance()
    assert len(hyperliquid.asked) == 3

    # Forty given back, forty seconds on: whole.
    clock.now += timedelta(seconds=40)
    broker.read_open_orders()
    assert len(hyperliquid.asked) == 5


def test_a_reading_heavier_than_its_whole_share_goes_once_all_of_it_is_there() -> None:
    # Its markets listed on two exchanges weigh sixty: more than this account may ever have at once.
    broker, hyperliquid, _, clock = make(weight_per_minute=42)

    assert len(broker.read_markets()) > 0
    with pytest.raises(BrokerThrottledException):
        broker.read_price("BTC")

    # What it took past its share is given back first.
    clock.now += timedelta(seconds=30)
    broker.read_price("BTC")


def test_a_reading_that_can_wait_goes_only_while_more_than_half_its_share_is_left() -> None:
    broker, hyperliquid, _, clock = make(weight_per_minute=100)
    hyperliquid.info["userRateLimit"] = {"nRequestsUsed": 1, "nRequestsCap": 2}

    assert broker.can_spare_reading()
    broker.read_allowance()
    broker.read_allowance()
    assert broker.can_spare_reading()
    # Forty left of a hundred: kept for what cannot wait.
    broker.read_allowance()
    assert not broker.can_spare_reading()
    broker.read_allowance()

    # Given back as time passes.
    clock.now += timedelta(seconds=20)
    assert broker.can_spare_reading()


def test_whether_hyperliquid_knows_the_account_is_its_status() -> None:
    broker, hyperliquid, _, _ = make()
    hyperliquid.info["userRole"] = {"role": "user"}

    assert broker.check_status().is_up()
    hyperliquid.info["userRole"] = {"role": "missing"}
    assert not broker.check_status().is_up()
    assert HyperliquidBroker(transport=hyperliquid).check_status().state.value == "unconfigured"
