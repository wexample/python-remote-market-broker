"""The OKX account against an OKX that answers from a script: what it asks — the method, the
path, the query, the signature, the body —, and what it makes of each answer. The answers have
the shape OKX's documentation gives them. Nothing here reaches OKX, and no key is a real one."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
import requests

from wexample_remote_market_broker import (
    AbstractAccountBalanceReader,
    AbstractLeverageGateway,
    AbstractOrderGateway,
    AbstractOrderReader,
    BrokerException,
    BrokerNotConfiguredException,
    BrokerRefusalException,
    FillSide,
    MarginMode,
    MarketKind,
    OrderRequest,
    OrderStatus,
    OrderType,
    PaperBroker,
    PositionMode,
    PositionSide,
    RefusalKind,
)
from wexample_remote_market_broker.classes.okx_broker import OkxBroker
from wexample_remote_market_broker.helper.okx import (
    okx_contract,
    okx_contracts,
    okx_milliseconds,
    okx_moment,
    okx_signature,
    okx_tick,
    okx_timestamp,
)

KEY = "key-of-a-test"
SECRET = "secret-of-a-test"
PASSPHRASE = "passphrase-of-a-test"
URL = "https://eea.okx.com"
NAME = "0123456789abcdef0123456789abcdef"
OTHER = "fedcba9876543210fedcba9876543210"
NOW = datetime(2026, 12, 21, 12, 0, 0, 123000, tzinfo=UTC)
NOW_MS = int(datetime(2026, 12, 21, 12, 0, tzinfo=UTC).timestamp()) * 1000 + 123
BTC = "BTC-USDT-SWAP"

GONE = "Order cancellation failed as the order has been filled, canceled or does not exist."
UNKNOWN = "Order does not exist."

SPOT = [
    {"instType": "SPOT", "instId": "BTC-USDT", "baseCcy": "BTC", "quoteCcy": "USDT", "minSz": "0.00001", "lotSz": "0.00000001", "tickSz": "0.1", "lever": "10", "ctVal": "", "ctType": "", "uly": "", "state": "live"},
    {"instType": "SPOT", "instId": "OLD-USDT", "baseCcy": "OLD", "quoteCcy": "USDT", "minSz": "1", "lotSz": "1", "tickSz": "0.1", "state": "suspend"},
]
SWAPS = [
    # One contract is a hundredth of a bitcoin, counted by hundredths of a contract.
    {"instType": "SWAP", "instId": BTC, "uly": "BTC-USDT", "instFamily": "BTC-USDT", "ctVal": "0.01", "ctMult": "1", "ctValCcy": "BTC", "ctType": "linear", "settleCcy": "USDT", "minSz": "0.01", "lotSz": "0.01", "tickSz": "0.1", "lever": "100", "state": "live"},
    {"instType": "SWAP", "instId": "ETH-USDT-SWAP", "uly": "ETH-USDT", "instFamily": "ETH-USDT", "ctVal": "0.1", "ctMult": "1", "ctValCcy": "ETH", "ctType": "linear", "settleCcy": "USDT", "minSz": "0.01", "lotSz": "0.01", "tickSz": "0.01", "lever": "100", "state": "live"},
    # One contract is ten million of them, counted by tenths of a contract.
    {"instType": "SWAP", "instId": "PEPE-USDT-SWAP", "uly": "PEPE-USDT", "instFamily": "PEPE-USDT", "ctVal": "10000000", "ctMult": "1", "ctValCcy": "PEPE", "ctType": "linear", "settleCcy": "USDT", "minSz": "0.1", "lotSz": "0.1", "tickSz": "0.000000001", "lever": "50", "state": "live"},
    # An inverse one: a contract is a hundred dollars, whatever a bitcoin is worth.
    {"instType": "SWAP", "instId": "BTC-USD-SWAP", "uly": "BTC-USD", "instFamily": "BTC-USD", "ctVal": "100", "ctMult": "1", "ctValCcy": "USD", "ctType": "inverse", "settleCcy": "BTC", "minSz": "1", "lotSz": "1", "tickSz": "0.1", "lever": "100", "state": "live"},
    {"instType": "SWAP", "instId": "HALT-USDT-SWAP", "uly": "HALT-USDT", "instFamily": "HALT-USDT", "ctVal": "1", "ctMult": "1", "ctValCcy": "HALT", "ctType": "linear", "settleCcy": "USDT", "minSz": "1", "lotSz": "1", "tickSz": "0.01", "lever": "20", "state": "suspend"},
]
LAST = {BTC: "100000.5", "ETH-USDT-SWAP": "3000.25", "BTC-USDT": "100001", "ETH-USDT": "3000", "NEW-USDT-SWAP": ""}


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Asked:
    """One request as OKX received it."""

    def __init__(self, method: str, url: str, kwargs: dict[str, Any]) -> None:
        split = urlsplit(url)
        self.method = method
        self.host = f"{split.scheme}://{split.netloc}"
        self.path = split.path
        self.target = split.path + (f"?{split.query}" if split.query else "")
        self.query = dict(parse_qsl(split.query))
        self.headers: dict[str, str] = kwargs.get("headers") or {}
        self.raw: str = kwargs.get("data") or ""
        self.body = json.loads(self.raw) if self.raw else None
        self.timeout = kwargs.get("timeout")

    def signed(self) -> bool:
        """Whether it carries the key's signature of exactly what was sent."""
        if "OK-ACCESS-SIGN" not in self.headers:
            return False
        message = f"{self.headers['OK-ACCESS-TIMESTAMP']}{self.method}{self.target}{self.raw}".encode()
        expected = base64.b64encode(hmac.new(SECRET.encode(), message, hashlib.sha256).digest()).decode()
        return self.headers["OK-ACCESS-SIGN"] == expected and self.headers["OK-ACCESS-KEY"] == KEY and self.headers["OK-ACCESS-PASSPHRASE"] == PASSPHRASE


class Turns:
    """Several answers, given in turn."""

    def __init__(self, answers: tuple[Any, ...]) -> None:
        self.answers = list(answers)


class Okx:
    """What a test's OKX answers, by method and path: a body, a status and a body, a failure of
    the network, or what a function makes of the request — once for all, or one after the other."""

    def __init__(self) -> None:
        self.asked: list[Asked] = []
        self.said: dict[tuple[str, str], Any] = {}
        self.on("GET", "/api/v5/public/instruments", lambda asked: ok(*{"SPOT": SPOT, "SWAP": SWAPS}[asked.query["instType"]]))
        self.on("GET", "/api/v5/market/ticker", lambda asked: ok({"instId": asked.query["instId"], "last": LAST[asked.query["instId"]]}) if asked.query["instId"] in LAST else no("51001", "Instrument ID doesn't exist."))
        self.on("GET", "/api/v5/market/tickers", lambda asked: ok(*[{"instId": name, "last": last} for name, last in LAST.items() if name.endswith("-SWAP") == (asked.query["instType"] == "SWAP")]))

    def __call__(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        asked = Asked(method, url, kwargs)
        self.asked.append(asked)
        said = self.said[(method, asked.path)]
        if isinstance(said, Turns):
            said = said.answers.pop(0)
        if callable(said):
            said = said(asked)
        if isinstance(said, Exception):
            raise said
        status, body = said if isinstance(said, tuple) else (200, said)
        response = requests.Response()
        response.status_code = status
        response._content = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        return response

    def gets(self, path: str) -> list[Asked]:
        return [asked for asked in self.asked if asked.method == "GET" and asked.path == path]

    def on(self, method: str, path: str, *answers: Any) -> None:
        self.said[(method, path)] = answers[0] if len(answers) == 1 else Turns(answers)

    def posts(self, path: str | None = None) -> list[Asked]:
        return [asked for asked in self.asked if asked.method == "POST" and path in (None, asked.path)]

    def private(self) -> list[Asked]:
        """Everything asked but the public lists and prices."""
        return [asked for asked in self.asked if not asked.path.startswith(("/api/v5/public/", "/api/v5/market/"))]


def make(keys: bool = True, **options: Any) -> tuple[OkxBroker, Okx, Clock]:
    okx, clock = Okx(), Clock()
    credentials = {"api_key": KEY, "api_secret": SECRET, "passphrase": PASSPHRASE} if keys else {}
    return OkxBroker(transport=okx, clock=clock, url=URL, **credentials, **options), okx, clock


def ok(*rows: Any) -> dict:
    return {"code": "0", "msg": "", "data": list(rows)}


def no(code: str, words: str) -> dict:
    return {"code": code, "msg": words, "data": []}


def refused(code: str, words: str, **row: Any) -> dict:
    """An order OKX did not take, as it says it: the answer failed, the order's own code and words."""
    return {"code": "1", "msg": "All operations failed", "data": [{"clOrdId": "", "ordId": "", "tag": "", "sCode": code, "sMsg": words, **row}]}


def taken(order_id: str = "4242") -> dict:
    return ok({"clOrdId": NAME, "ordId": order_id, "tag": "", "ts": str(NOW_MS), "sCode": "0", "sMsg": "", "subCode": ""})


def resting(algo_id: str = "9001", name: str = NAME) -> dict:
    return ok({"algoClOrdId": name, "algoId": algo_id, "clOrdId": "", "sCode": "0", "sMsg": "", "tag": ""})


def market(side: FillSide, quantity: str, symbol: str = BTC, **options: Any) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=side, quantity=quantity, kind=MarketKind.PERPETUAL, client_order_id=NAME, **options)


def trigger(kind: OrderType, side: FillSide, quantity: str, price: str, symbol: str = BTC, name: str = NAME, **options: Any) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=side, quantity=quantity, type=kind, trigger_price=price, reduce_only=True, kind=MarketKind.PERPETUAL, client_order_id=name, **options)


def plain_row(state: str, **more: Any) -> dict:
    """A plain order as `GET /api/v5/trade/order` tells it: three contracts bought at the market."""
    return {
        "instType": "SWAP", "instId": BTC, "ordId": "4242", "clOrdId": NAME, "algoClOrdId": "", "algoId": "", "side": "buy", "posSide": "net",
        "ordType": "optimal_limit_ioc", "sz": "3", "accFillSz": "0", "avgPx": "", "px": "", "state": state, "reduceOnly": "false", "tdMode": "cross",
        "cancelSource": "", "cancelSourceReason": "", "source": "", "cTime": str(NOW_MS - 60_000), "uTime": str(NOW_MS - 1000), **more,
    }


def algo_row(state: str, **more: Any) -> dict:
    """An order waiting for a trigger as `GET /api/v5/trade/order-algo` tells it: a stop selling three contracts."""
    return {
        "instType": "SWAP", "instId": BTC, "algoId": "9001", "algoClOrdId": NAME, "clOrdId": "", "ordType": "conditional", "side": "sell",
        "posSide": "net", "sz": "3", "state": state, "reduceOnly": "true", "tdMode": "cross", "slTriggerPx": "95000", "slTriggerPxType": "last",
        "slOrdPx": "-1", "tpTriggerPx": "", "tpTriggerPxType": "", "tpOrdPx": "", "triggerPx": "", "ordPx": "", "ordId": "", "ordIdList": [],
        "actualSz": "0", "actualPx": "", "actualSide": "", "triggerTime": "", "failCode": "", "closeFraction": "", "cTime": str(NOW_MS - 3_600_000),
        "uTime": str(NOW_MS - 60_000), **more,
    }


def made(state: str, **more: Any) -> dict:
    """The order OKX made when the stop was set off: it has no name of its own, and says the stop's."""
    return plain_row(state, **{"ordId": "5151", "clOrdId": "", "algoClOrdId": NAME, "algoId": "9001", "side": "sell", "ordType": "market", "reduceOnly": "true", "source": "7", **more})


def fill_row(trade: int, size: str, price: str, **more: Any) -> dict:
    return {
        "instType": "SWAP", "instId": BTC, "tradeId": str(trade), "billId": str(7000 + trade), "ordId": "4242", "clOrdId": NAME, "side": "buy",
        "posSide": "net", "fillSz": size, "fillPx": price, "fee": "-0.5", "feeCcy": "USDT", "fillPnl": "0", "execType": "T", "subType": "1",
        "ts": str(NOW_MS - 1000), "fillTime": str(NOW_MS - 1001), **more,
    }


def by_order(orders: dict[str, dict]) -> Any:
    """`GET /api/v5/trade/order` answering each order by OKX's id of it, and no other."""
    return lambda asked: ok(orders[asked.query["ordId"]]) if asked.query.get("ordId") in orders else no("51603", UNKNOWN)


# What it is


def test_it_is_an_account_orders_are_placed_on_and_read_back() -> None:
    broker, _, _ = make()

    assert all(isinstance(broker, capability) for capability in (AbstractOrderGateway, AbstractOrderReader, AbstractLeverageGateway, AbstractAccountBalanceReader))
    assert (broker.get_name(), broker.get_key(), broker.get_label()) == ("okx", "market_broker_okx", "OKX account")
    assert OkxBroker().url == "https://www.okx.com"
    assert (broker.position_mode, broker.margin_mode, broker.demo) == (PositionMode.NET, MarginMode.CROSS, False)


def test_what_it_prints_of_itself_shows_no_credential() -> None:
    broker, _, _ = make()

    assert not any(secret in repr(broker) for secret in (KEY, SECRET, PASSPHRASE))


def test_what_its_accounts_may_do_is_said() -> None:
    capabilities = make()[0].read_capabilities()

    assert (capabilities.can_short, capabilities.max_leverage, capabilities.allows_hedging()) == (True, 100, True)
    assert capabilities.position_modes == [PositionMode.NET, PositionMode.HEDGE]
    assert capabilities.margin_modes == [MarginMode.CROSS, MarginMode.ISOLATED, MarginMode.CASH]
    assert OrderType.STOP_MARKET in capabilities.order_types and OrderType.TAKE_PROFIT_MARKET in capabilities.order_types


# The wire


def test_each_private_request_is_signed_with_the_secret_and_carries_the_passphrase() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/balance", ok({"totalEq": "1"}))

    broker.read_balance()

    [asked] = okx.asked
    assert (asked.method, asked.host, asked.target) == ("GET", URL, "/api/v5/account/balance")
    assert asked.headers["OK-ACCESS-TIMESTAMP"] == "2026-12-21T12:00:00.123Z"
    assert asked.headers["OK-ACCESS-SIGN"] == base64.b64encode(hmac.new(SECRET.encode(), b"2026-12-21T12:00:00.123ZGET/api/v5/account/balance", hashlib.sha256).digest()).decode()
    assert asked.signed()
    assert "x-simulated-trading" not in asked.headers and "expTime" not in asked.headers


def test_a_query_is_signed_with_its_path_and_a_body_as_it_is_sent() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/leverage-info", ok({"instId": BTC, "mgnMode": "cross", "posSide": "net", "lever": "3"}))
    okx.on("POST", "/api/v5/account/set-leverage", ok({"instId": BTC, "lever": "5", "mgnMode": "cross", "posSide": "net"}))

    broker.read_leverage(BTC)
    broker.set_leverage(BTC, 5)

    read, sent = okx.asked
    assert read.target == f"/api/v5/account/leverage-info?instId={BTC}&mgnMode=cross" and read.signed()
    assert sent.raw == '{"instId":"BTC-USDT-SWAP","lever":"5","mgnMode":"cross"}'
    assert sent.headers["Content-Type"] == "application/json" and sent.signed()
    assert sent.headers["OK-ACCESS-SIGN"] == okx_signature(SECRET, "2026-12-21T12:00:00.123Z", "POST", "/api/v5/account/set-leverage", sent.raw)


def test_a_demo_account_says_so_on_each_request_the_public_ones_too() -> None:
    broker, okx, _ = make(demo=True)
    okx.on("GET", "/api/v5/account/balance", ok({"totalEq": "1"}))

    broker.read_balance()
    broker.read_price(BTC)

    assert [asked.headers.get("x-simulated-trading") for asked in okx.asked] == ["1", "1"]


def test_a_moment_is_written_and_counted_to_the_millisecond() -> None:
    assert okx_timestamp(datetime(2020, 12, 8, 10, 8, 57, 715999, tzinfo=UTC)) == "2020-12-08T10:08:57.715Z"
    assert okx_timestamp(datetime.fromisoformat("2020-12-08T11:08:57.005+02:00")) == "2020-12-08T09:08:57.005Z"
    assert okx_milliseconds(NOW) == NOW_MS
    assert okx_moment(str(NOW_MS)) == NOW
    assert okx_signature("22582BD0CFF14C41EDBF1AB98506286D", "2020-12-08T09:08:57.715Z", "get", "/api/v5/account/balance?ccy=BTC") == base64.b64encode(
        hmac.new(b"22582BD0CFF14C41EDBF1AB98506286D", b"2020-12-08T09:08:57.715ZGET/api/v5/account/balance?ccy=BTC", hashlib.sha256).digest()
    ).decode()


def test_an_error_from_okx_fails_a_reading_and_is_no_refusal() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/balance", no("50119", "API key doesn't exist"))

    with pytest.raises(BrokerException, match="50119") as failure:
        broker.read_balance()

    assert not isinstance(failure.value, BrokerRefusalException)


@pytest.mark.parametrize("answer", [(502, "Bad Gateway"), (200, "<html>"), (200, "[]"), (429, {"code": "50011", "msg": "Too Many Requests", "data": []}), requests.ConnectionError("reset"), requests.Timeout("too long")])
def test_a_reading_okx_did_not_answer_is_a_failure_and_no_refusal(answer: Any) -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/positions", answer)

    with pytest.raises(BrokerException) as failure:
        broker.read_positions()

    assert not isinstance(failure.value, (BrokerRefusalException, BrokerNotConfiguredException))


def test_what_okx_says_never_shows_a_credential() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/balance", no("50105", f"Request header OK-ACCESS-PASSPHRASE incorrect: {PASSPHRASE} for {KEY}"))

    with pytest.raises(BrokerException) as failure:
        broker.read_balance()

    assert PASSPHRASE not in str(failure.value) and KEY not in str(failure.value)


def test_without_its_key_it_reads_what_is_public_and_sends_nothing_else() -> None:
    broker, okx, _ = make(keys=False)

    for ask in (
        broker.read_balance,
        broker.read_positions,
        broker.read_open_orders,
        broker.read_position_mode,
        lambda: broker.read_fills(NOW),
        lambda: broker.read_fees(MarketKind.PERPETUAL),
        lambda: broker.read_order(BTC, NAME),
        lambda: broker.read_leverage(BTC),
        lambda: broker.place_order(market(FillSide.BUY, "0.03")),
        lambda: broker.cancel_order(BTC, client_order_id=NAME),
        lambda: broker.modify_order(BTC, NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "96000", name=OTHER)),
        lambda: broker.set_leverage(BTC, 3),
    ):
        with pytest.raises(BrokerNotConfiguredException) as failure:
            ask()
        assert not isinstance(failure.value, BrokerRefusalException)

    assert okx.asked == []
    assert broker.read_price(BTC) == Decimal("100000.5")
    assert len(broker.read_markets()) == 5
    assert not any("OK-ACCESS-KEY" in asked.headers or "OK-ACCESS-SIGN" in asked.headers for asked in okx.asked)
    # A key without its passphrase is none.
    assert OkxBroker(transport=okx, api_key=KEY, api_secret=SECRET).check_status().state.value == "unconfigured"


def test_whether_okx_knows_the_key_is_its_status_and_what_would_keep_it_from_trading_is_said() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/config", ok({"perm": "read_only", "posMode": "net_mode"}))

    status = broker.check_status()
    assert (status.is_up(), status.message) == (True, None)
    assert okx.asked[0].timeout == 10.0 and okx.asked[0].signed()

    okx.on("GET", "/api/v5/account/config", ok({"perm": "read_only,trade", "posMode": "long_short_mode"}))
    status = broker.check_status()
    assert status.is_up()
    assert "read_only,trade" in status.message and "hedge mode at OKX, this broker is set for net" in status.message

    assert make(keys=False)[0].check_status().state.value == "unconfigured"


# The account


def test_its_worth_is_okx_s_total_equity_in_dollars() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/balance", ok({"totalEq": "213.87", "uTime": "1764950400123", "details": []}))

    balance = broker.read_balance()

    assert (balance.equity, balance.currency_code, balance.available) == (Decimal("213.87"), "USD", None)
    assert balance.read_at == datetime(2025, 12, 5, 16, 0, 0, 123000, tzinfo=UTC)
    assert balance.data["details"] == []
    okx.on("GET", "/api/v5/account/balance", ok())
    with pytest.raises(BrokerException, match="no account"):
        broker.read_balance()


def test_the_account_says_which_way_it_holds_positions() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/config", ok({"posMode": "long_short_mode"}), ok({"posMode": "net_mode"}))

    assert broker.read_position_mode() is PositionMode.HEDGE
    assert broker.read_position_mode() is PositionMode.NET
    assert okx.private()[0].target == "/api/v5/account/config"


def test_what_it_holds_is_read_in_the_asset_its_side_by_the_mode_it_is_held_in() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/positions", ok(
        {"instType": "SWAP", "instId": BTC, "pos": "-2", "posSide": "net", "avgPx": "90000", "markPx": "89000", "upl": "20", "lever": "3", "ccy": "USDT"},
        {"instType": "SWAP", "instId": "ETH-USDT-SWAP", "pos": "15", "posSide": "short", "avgPx": "3000", "markPx": "", "upl": "", "lever": "", "ccy": "USDT"},
        {"instType": "SWAP", "instId": "PEPE-USDT-SWAP", "pos": "0.5", "posSide": "long", "avgPx": "0.00001", "ccy": ""},
        {"instType": "SWAP", "instId": "ETH-USDT-SWAP", "pos": "0", "posSide": "net"},
        {"instType": "SWAP", "instId": "ETH-USDT-SWAP", "pos": "", "posSide": "long"},
        # A hundred dollars a contract: no size in bitcoin that holds.
        {"instType": "SWAP", "instId": "BTC-USD-SWAP", "pos": "10", "posSide": "net", "avgPx": "90000", "ccy": "BTC"},
        {"instType": "SWAP", "instId": "HALT-USDT-SWAP", "pos": "4", "posSide": "net", "avgPx": "2", "ccy": "USDT"},
    ))

    net, short, long, halted = broker.read_positions()

    assert okx.private()[0].target == "/api/v5/account/positions?instType=SWAP" and okx.private()[0].signed()
    # Two contracts short of a hundredth of a bitcoin each.
    assert (net.symbol, net.side, net.quantity, net.signed_quantity(), net.entry_price, net.mark_price, net.unrealized_pnl, net.leverage, net.currency_code) == (
        BTC, PositionSide.SHORT, Decimal("0.02"), Decimal("-0.02"), Decimal("90000"), Decimal("89000"), Decimal("20"), Decimal("3"), "USDT",
    )
    assert (short.symbol, short.side, short.quantity, short.mark_price, short.unrealized_pnl, short.leverage) == ("ETH-USDT-SWAP", PositionSide.SHORT, Decimal("1.5"), None, None, None)
    assert (long.side, long.quantity, long.currency_code) == (PositionSide.LONG, Decimal("5000000"), "USD")
    # No longer live, held all the same.
    assert (halted.symbol, halted.quantity) == ("HALT-USDT-SWAP", Decimal("4"))


def test_its_fills_are_read_page_after_page_oldest_first_in_the_asset_the_fee_turned_over() -> None:
    broker, okx, _ = make()
    newest = [fill_row(300 - index, "3", "100000", ts=str(NOW_MS - index)) for index in range(100)]
    older = [
        fill_row(2, "1", "99000.5", ts=str(NOW_MS - 5000), fee="0.02", side="sell", fillPnl="-12.5", ordId="5151", clOrdId=""),
        fill_row(1, "0.5", "0.00001", ts=str(NOW_MS - 9000), instId="PEPE-USDT-SWAP", fee="0", ordId="777", clOrdId=""),
        fill_row(9, "10", "99000", ts=str(NOW_MS - 9500), instId="BTC-USD-SWAP"),
    ]
    okx.on("GET", "/api/v5/trade/fills-history", lambda asked: ok(*(older if "after" in asked.query else newest)))
    okx.on("GET", "/api/v5/trade/order", by_order({"5151": made("filled"), "777": plain_row("filled", ordId="777", clOrdId="", instId="PEPE-USDT-SWAP")}))

    fills = broker.read_fills(NOW - timedelta(days=2), NOW)

    first, second = okx.gets("/api/v5/trade/fills-history")
    assert first.target == f"/api/v5/trade/fills-history?instType=SWAP&begin={NOW_MS - 172_800_000}&limit=100&end={NOW_MS}" and first.signed()
    # The second page asked for what is older than the first one's last bill.
    assert second.query == {**first.query, "after": "7201"}
    assert len(fills) == 102
    by_hand, stopped, ours = fills[0], fills[1], fills[-1]
    assert [fill.date_executed for fill in fills] == sorted(fill.date_executed for fill in fills)
    assert (ours.external_id, ours.order_id, ours.client_order_id, ours.symbol, ours.side, ours.quantity, ours.price, ours.fee, ours.fee_currency_code, ours.realized_pnl) == (
        "SWAP:BTC-USDT-SWAP:300", "4242", NAME, BTC, FillSide.BUY, Decimal("0.03"), Decimal("100000"), Decimal("0.5"), "USDT", Decimal("0"),
    )
    assert ours.date_executed == NOW
    # The order OKX made when the stop was set off has no name: its fill goes by the stop's. A rebate is negative here.
    assert (stopped.external_id, stopped.order_id, stopped.client_order_id, stopped.side, stopped.quantity, stopped.fee, stopped.realized_pnl) == (
        "SWAP:BTC-USDT-SWAP:2", "5151", NAME, FillSide.SELL, Decimal("0.01"), Decimal("-0.02"), Decimal("-12.5"),
    )
    assert (by_hand.external_id, by_hand.client_order_id, by_hand.quantity, by_hand.fee) == ("SWAP:PEPE-USDT-SWAP:1", None, Decimal("5000000"), Decimal("0"))
    assert len({fill.external_id for fill in fills}) == 102
    assert [asked.query for asked in okx.gets("/api/v5/trade/order")] == [{"instId": BTC, "ordId": "5151"}, {"instId": "PEPE-USDT-SWAP", "ordId": "777"}]

    # Read again to the present: no end, and each order's name asked once.
    broker.read_fills(NOW - timedelta(hours=1))
    assert "end" not in okx.gets("/api/v5/trade/fills-history")[2].query
    assert len(okx.gets("/api/v5/trade/order")) == 2


def test_its_fees_are_the_account_s_tier_their_sign_turned_over_kept_an_hour() -> None:
    broker, okx, clock = make()
    okx.on("GET", "/api/v5/account/trade-fee", lambda asked: ok(
        {"maker": "-0.0008", "taker": "-0.001", "makerU": "", "takerU": ""} if asked.query["instType"] == "SPOT" else {"maker": "-0.0003", "taker": "-0.0006", "makerU": "0.0001", "takerU": "-0.0005"}
    ))

    spot = broker.read_fees(MarketKind.SPOT)
    swap = broker.read_fees(MarketKind.PERPETUAL)

    assert (spot.maker_rate, spot.taker_rate, spot.currency_code) == (Decimal("0.0008"), Decimal("0.001"), "USD")
    # A contract margined in USDT: its own rates, a rebate negative.
    assert (swap.maker_rate, swap.taker_rate) == (Decimal("-0.0001"), Decimal("0.0005"))
    assert [asked.target for asked in okx.private()] == ["/api/v5/account/trade-fee?instType=SPOT", "/api/v5/account/trade-fee?instType=SWAP"]

    clock.now += timedelta(minutes=59)
    broker.read_fees(MarketKind.PERPETUAL)
    assert len(okx.private()) == 2
    clock.now += timedelta(minutes=2)
    broker.read_fees(MarketKind.PERPETUAL)
    broker.read_fees(MarketKind.FUTURE)
    assert [asked.query["instType"] for asked in okx.private()[2:]] == ["SWAP", "FUTURES"]

    with pytest.raises(BrokerException, match="not stock markets"):
        broker.read_fees(MarketKind.STOCK)


@pytest.mark.parametrize("answer", [ok(), ok({"maker": "", "taker": "", "makerU": "", "takerU": ""})])
def test_a_rate_okx_does_not_say_is_no_rate_of_zero(answer: dict) -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/account/trade-fee", answer)

    with pytest.raises(BrokerException, match="no fee"):
        broker.read_fees(MarketKind.PERPETUAL)


# Prices and markets


def test_a_price_is_the_public_last_trade_asked_without_signing_and_kept_a_moment() -> None:
    broker, okx, clock = make()

    assert broker.read_price(BTC) == Decimal("100000.5")
    assert broker.read_price(BTC) == Decimal("100000.5")

    [asked] = okx.asked
    assert asked.target == f"/api/v5/market/ticker?instId={BTC}"
    assert asked.headers == {}

    clock.now += timedelta(milliseconds=1100)
    broker.read_price(BTC)
    assert len(okx.asked) == 2
    with pytest.raises(BrokerException, match="51001"):
        broker.read_price("NOPE-USDT")
    with pytest.raises(BrokerException, match="no price"):
        broker.read_price("NEW-USDT-SWAP")


def test_several_markets_prices_are_one_answer_by_kind_a_market_alone_asked_by_itself() -> None:
    broker, okx, _ = make()

    prices = broker.read_prices(["ETH-USDT-SWAP", BTC, "BTC-USDT", "NOPE-USDT-SWAP", "NEW-USDT-SWAP"])

    assert prices == {"ETH-USDT-SWAP": Decimal("3000.25"), BTC: Decimal("100000.5"), "BTC-USDT": Decimal("100001")}
    assert [asked.target for asked in okx.asked] == ["/api/v5/market/tickers?instType=SWAP", "/api/v5/market/ticker?instId=BTC-USDT"]
    # Kept: asked again within the second, nothing leaves — nor for one market read by itself.
    assert broker.read_prices([BTC, "ETH-USDT-SWAP"]) == {BTC: Decimal("100000.5"), "ETH-USDT-SWAP": Decimal("3000.25")}
    assert broker.read_price("ETH-USDT-SWAP") == Decimal("3000.25")
    assert len(okx.asked) == 2
    assert broker.read_prices([]) == {}


def test_its_markets_are_its_live_pairs_and_swaps_a_swap_s_steps_brought_to_its_asset() -> None:
    broker, okx, clock = make()

    markets = {listed.symbol: listed for listed in broker.read_markets()}

    # OKX's own names, the pairs first: what the application already stores.
    assert list(markets) == ["BTC-USDT", BTC, "ETH-USDT-SWAP", "PEPE-USDT-SWAP", "BTC-USD-SWAP"]
    pair, swap = markets["BTC-USDT"], markets[BTC]
    assert (pair.base_asset, pair.quote_asset, pair.kind, pair.min_quantity, pair.quantity_step, pair.price_step, pair.max_leverage, pair.min_notional) == (
        "BTC", "USDT", MarketKind.SPOT, Decimal("0.00001"), Decimal("0.00000001"), Decimal("0.1"), None, None,
    )
    # A hundredth of a contract of a hundredth of a bitcoin.
    assert (swap.base_asset, swap.quote_asset, swap.kind, swap.min_quantity, swap.quantity_step, swap.price_step, swap.max_leverage, swap.min_notional) == (
        "BTC", "USDT", MarketKind.PERPETUAL, Decimal("0.0001"), Decimal("0.0001"), Decimal("0.1"), Decimal("100"), None,
    )
    assert (markets["PEPE-USDT-SWAP"].min_quantity, markets["PEPE-USDT-SWAP"].quantity_step) == (Decimal("1000000"), Decimal("1000000"))
    # Listed, under its name, without a step in its asset: it has none.
    inverse = markets["BTC-USD-SWAP"]
    assert (inverse.base_asset, inverse.quote_asset, inverse.min_quantity, inverse.quantity_step, inverse.max_leverage) == ("BTC", "USD", None, None, Decimal("100"))
    assert [asked.target for asked in okx.asked] == ["/api/v5/public/instruments?instType=SPOT", "/api/v5/public/instruments?instType=SWAP"]
    assert all(asked.headers == {} for asked in okx.asked)

    # Listed once, kept an hour.
    clock.now += timedelta(minutes=59)
    broker.read_markets()
    assert len(okx.asked) == 2
    clock.now += timedelta(minutes=2)
    broker.read_markets()
    assert len(okx.asked) == 4


@pytest.mark.parametrize(
    ("instrument", "contract"),
    [
        ({"ctVal": "0.01", "ctType": "linear", "ctValCcy": "BTC", "ctMult": "1", "uly": "BTC-USDT"}, Decimal("0.01")),
        ({"ctVal": "10000000", "ctType": "linear", "ctValCcy": "PEPE", "ctMult": "", "uly": "PEPE-USDT"}, Decimal("10000000")),
        ({"ctVal": "1", "ctType": "linear", "ctValCcy": "", "instFamily": "SOL-USDT"}, Decimal("1")),
        ({"ctVal": "100", "ctType": "inverse", "ctValCcy": "USD", "ctMult": "1", "uly": "BTC-USD"}, None),
        ({"ctVal": "0.01", "ctType": "linear", "ctValCcy": "USD", "ctMult": "1", "uly": "BTC-USDT"}, None),
        ({"ctVal": "0.01", "ctType": "linear", "ctValCcy": "BTC", "ctMult": "10", "uly": "BTC-USDT"}, None),
        ({"ctVal": "", "ctType": "linear", "ctValCcy": "BTC", "uly": "BTC-USDT"}, None),
        ({"ctVal": "0", "ctType": "linear", "ctValCcy": "BTC", "uly": "BTC-USDT"}, None),
    ],
)
def test_a_contract_is_worth_so_much_of_its_asset_on_a_linear_swap_alone(instrument: dict, contract: Decimal | None) -> None:
    assert okx_contract(instrument) == contract


@pytest.mark.parametrize(
    ("quantity", "contract", "lot", "contracts"),
    [
        ("0.03", "0.01", "0.01", "3"),
        ("0.0001", "0.01", "0.01", "0.01"),
        ("0.00015", "0.01", "0.01", None),
        ("1.5", "0.1", "0.01", "15"),
        ("5000000", "10000000", "0.1", "0.5"),
        ("500000", "10000000", "0.1", None),
        ("7", "1", "1", "7"),
        ("7.5", "1", "1", None),
        ("1", "3", None, None),
        ("0.03", "0.01", None, "3"),
    ],
)
def test_a_quantity_is_so_many_contracts_or_none_where_the_swap_does_not_count_it(quantity: str, contract: str, lot: str | None, contracts: str | None) -> None:
    counted = okx_contracts(Decimal(quantity), Decimal(contract), None if lot is None else Decimal(lot))

    assert counted == (None if contracts is None else Decimal(contracts))
    # Brought back to the asset, it is what was asked: nothing was rounded on the way.
    assert counted is None or counted * Decimal(contract) == Decimal(quantity)


@pytest.mark.parametrize(("price", "tick", "taken"), [("95000.123", "0.1", "95000.1"), ("95000.15", "0.1", "95000.2"), ("95000.25", "0.1", "95000.2"), ("0.0000123456", "0.000000001", "0.000012346"), ("95000", "0.1", "95000"), ("95000.123", None, "95000.123")])
def test_a_price_is_put_on_its_market_s_tick(price: str, tick: str | None, taken: str) -> None:
    assert okx_tick(Decimal(price), None if tick is None else Decimal(tick)) == Decimal(taken)


# Leverage


def test_a_market_s_leverage_is_read_on_the_margin_the_account_is_held_on_and_set_there() -> None:
    broker, okx, _ = make()
    okx.on(
        "GET", "/api/v5/account/leverage-info",
        ok({"instId": BTC, "mgnMode": "cross", "posSide": "long", "lever": "10"}, {"instId": BTC, "mgnMode": "cross", "posSide": "short", "lever": "10"}),
        ok({"instId": BTC, "mgnMode": "cross", "posSide": "long", "lever": "10"}, {"instId": BTC, "mgnMode": "cross", "posSide": "short", "lever": "5"}),
        ok({"instId": BTC, "mgnMode": "cross", "posSide": "net", "lever": "2.5"}),
        ok(),
    )
    okx.on("POST", "/api/v5/account/set-leverage", ok({"instId": BTC, "lever": "3", "mgnMode": "cross", "posSide": "net"}))

    assert broker.read_leverage(BTC) == 10
    # Its two sides set apart, or what is no whole number: OKX says no one leverage an engine could compare.
    assert broker.read_leverage(BTC) is None
    assert broker.read_leverage(BTC) is None
    assert broker.read_leverage(BTC) is None
    assert okx.private()[0].query == {"instId": BTC, "mgnMode": "cross"}

    broker.set_leverage(BTC, 3)

    [sent] = okx.posts()
    assert (sent.path, sent.body, sent.signed()) == ("/api/v5/account/set-leverage", {"instId": BTC, "lever": "3", "mgnMode": "cross"}, True)


def test_an_account_holding_both_sides_on_their_own_margin_sets_each() -> None:
    broker, okx, _ = make(margin_mode=MarginMode.ISOLATED, position_mode=PositionMode.HEDGE)
    okx.on("POST", "/api/v5/account/set-leverage", ok({"lever": "4"}))
    okx.on("GET", "/api/v5/account/leverage-info", ok({"instId": BTC, "mgnMode": "isolated", "posSide": "long", "lever": "4"}, {"instId": BTC, "mgnMode": "isolated", "posSide": "short", "lever": "4"}))

    broker.set_leverage(BTC, 4)

    assert [sent.body for sent in okx.posts()] == [
        {"instId": BTC, "lever": "4", "mgnMode": "isolated", "posSide": "long"},
        {"instId": BTC, "lever": "4", "mgnMode": "isolated", "posSide": "short"},
    ]
    assert broker.read_leverage(BTC) == 4
    assert okx.gets("/api/v5/account/leverage-info")[0].query["mgnMode"] == "isolated"


def test_a_leverage_okx_refuses_leaves_the_market_as_it_was() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/account/set-leverage", no("59102", "Leverage exceeds the maximum limit. Please lower the leverage."))

    with pytest.raises(BrokerRefusalException, match="Leverage exceeds the maximum limit") as refusal:
        broker.set_leverage(BTC, 500)

    assert refusal.value.kind is RefusalKind.OTHER


# Orders


def test_an_order_at_the_market_is_sent_in_contracts_under_its_name_and_read_back() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/order", taken())
    okx.on("GET", "/api/v5/trade/order", ok(plain_row("filled", accFillSz="3", avgPx="100010.5")))

    order = broker.place_order(market(FillSide.BUY, "0.03", expires_at=NOW + timedelta(seconds=15)))

    [sent] = okx.posts()
    # Three contracts of a hundredth of a bitcoin: taken at once within OKX's price limits, what is left dropped.
    assert (sent.path, sent.body) == ("/api/v5/trade/order", {"instId": BTC, "tdMode": "cross", "side": "buy", "posSide": "net", "sz": "3", "ordType": "optimal_limit_ioc", "clOrdId": NAME})
    assert sent.signed() and sent.host == URL
    # The request's expiry is OKX's own deadline for it, and it is not waited for past it.
    assert (sent.headers["expTime"], sent.timeout) == (str(NOW_MS + 15_000), 15.0)
    [read] = okx.gets("/api/v5/trade/order")
    assert read.query == {"instId": BTC, "ordId": "4242"} and "expTime" not in read.headers
    assert (order.status, order.quantity, order.filled_quantity, order.average_price, order.external_id, order.client_order_id, order.type, order.side, order.reason) == (
        OrderStatus.FILLED, Decimal("0.03"), Decimal("0.03"), Decimal("100010.5"), "4242", NAME, OrderType.MARKET, FillSide.BUY, None,
    )
    assert order.date_updated == NOW - timedelta(seconds=1)


def test_a_sale_only_reducing_says_so_and_counts_its_market_s_own_contracts() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/order", taken())
    okx.on("GET", "/api/v5/trade/order", ok(plain_row("filled", instId="PEPE-USDT-SWAP", side="sell", sz="0.5", accFillSz="0.5", avgPx="0.000012", reduceOnly="true")))

    order = broker.place_order(market(FillSide.SELL, "5000000", symbol="PEPE-USDT-SWAP", reduce_only=True))

    assert okx.posts()[0].body == {"instId": "PEPE-USDT-SWAP", "tdMode": "cross", "side": "sell", "posSide": "net", "reduceOnly": True, "sz": "0.5", "ordType": "optimal_limit_ioc", "clOrdId": NAME}
    assert okx.posts()[0].timeout == 30
    assert (order.status, order.filled_quantity, order.average_price, order.reduce_only, order.side) == (OrderStatus.FILLED, Decimal("5000000"), Decimal("0.000012"), True, FillSide.SELL)


def test_what_the_book_did_not_take_of_an_order_at_the_market_is_dropped() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/order", taken())
    okx.on("GET", "/api/v5/trade/order", ok(plain_row("canceled", accFillSz="1", avgPx="100010", cancelSource="14", cancelSourceReason="Order canceled: IOC order was partially canceled due to incompletely filled.")))

    order = broker.place_order(market(FillSide.BUY, "0.03"))

    assert (order.status, order.filled_quantity, order.average_price, order.reason) == (OrderStatus.CANCELLED, Decimal("0.01"), Decimal("100010"), "not filled whole")
    assert len(okx.gets("/api/v5/trade/order")) == 1

    okx.on("GET", "/api/v5/trade/order", ok(plain_row("canceled")))
    nothing = broker.place_order(market(FillSide.BUY, "0.03"))
    assert (nothing.status, nothing.filled_quantity, nothing.average_price, nothing.reason) == (OrderStatus.CANCELLED, Decimal("0"), None, "not filled whole")


def test_an_order_at_the_market_okx_has_not_ended_yet_is_still_there_to_be_read_back() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/order", taken())
    # Read a moment too soon, then ended.
    okx.on("GET", "/api/v5/trade/order", ok(plain_row("live")), ok(plain_row("filled", accFillSz="3", avgPx="100010")))
    assert broker.place_order(market(FillSide.BUY, "0.03")).status is OrderStatus.FILLED

    # Still in the book after two readings: open, with what it traded so far.
    okx.on("GET", "/api/v5/trade/order", ok(plain_row("partially_filled", accFillSz="2", avgPx="100010")))
    resting_still = broker.place_order(market(FillSide.BUY, "0.03"))
    assert (resting_still.status, resting_still.filled_quantity, resting_still.average_price, resting_still.reason) == (OrderStatus.OPEN, Decimal("0.02"), Decimal("100010"), None)
    assert len(okx.gets("/api/v5/trade/order")) == 4

    # Taken, and not shown yet: open under OKX's id, nothing said filled of it.
    okx.on("GET", "/api/v5/trade/order", no("51603", UNKNOWN))
    unseen = broker.place_order(market(FillSide.BUY, "0.03"))
    assert (unseen.status, unseen.external_id, unseen.client_order_id, unseen.filled_quantity, unseen.quantity) == (OrderStatus.OPEN, "4242", NAME, Decimal("0"), Decimal("0.03"))


def test_an_order_placed_whose_reading_fails_is_no_refusal_it_is_there() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/order", taken())
    okx.on("GET", "/api/v5/trade/order", (502, "Bad Gateway"))

    with pytest.raises(BrokerException) as failure:
        broker.place_order(market(FillSide.BUY, "0.03"))

    assert not isinstance(failure.value, BrokerRefusalException)


def test_a_stop_is_an_order_waiting_for_its_trigger_a_market_order_once_set_off() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/order-algo", resting())

    order = broker.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "95000.123", expires_at=NOW + timedelta(seconds=15)))

    [sent] = okx.posts()
    assert sent.path == "/api/v5/trade/order-algo" and sent.signed()
    # Named by `algoClOrdId`, its trigger on the market's tick, `-1` for a market order once set off.
    assert sent.body == {
        "instId": BTC, "tdMode": "cross", "side": "sell", "posSide": "net", "reduceOnly": True, "sz": "3", "ordType": "conditional",
        "slTriggerPx": "95000.1", "slTriggerPxType": "last", "slOrdPx": "-1", "algoClOrdId": NAME,
    }
    assert sent.headers["expTime"] == str(NOW_MS + 15_000)
    assert (order.status, order.external_id, order.client_order_id, order.type, order.trigger_price, order.quantity, order.filled_quantity, order.reduce_only) == (
        OrderStatus.OPEN, "9001", NAME, OrderType.STOP_MARKET, Decimal("95000.1"), Decimal("0.03"), Decimal("0"), True,
    )
    # Resting: nothing of it is read back.
    assert okx.private() == [sent]


def test_a_target_buying_a_short_back_waits_for_its_own_trigger() -> None:
    broker, okx, _ = make(trigger_on="mark", margin_mode=MarginMode.ISOLATED)
    okx.on("POST", "/api/v5/trade/order-algo", resting())

    order = broker.place_order(trigger(OrderType.TAKE_PROFIT_MARKET, FillSide.BUY, "1.5", "2800.004", symbol="ETH-USDT-SWAP"))

    assert okx.posts()[0].body == {
        "instId": "ETH-USDT-SWAP", "tdMode": "isolated", "side": "buy", "posSide": "net", "reduceOnly": True, "sz": "15", "ordType": "conditional",
        "tpTriggerPx": "2800", "tpTriggerPxType": "mark", "tpOrdPx": "-1", "algoClOrdId": NAME,
    }
    assert (order.type, order.trigger_price, order.status) == (OrderType.TAKE_PROFIT_MARKET, Decimal("2800"), OrderStatus.OPEN)


def test_an_account_holding_both_sides_says_which_one_an_order_trades() -> None:
    broker, okx, _ = make(position_mode=PositionMode.HEDGE)
    okx.on("POST", "/api/v5/trade/order", taken())
    okx.on("POST", "/api/v5/trade/order-algo", resting())
    okx.on("GET", "/api/v5/trade/order", ok(plain_row("filled", posSide="short", side="sell", accFillSz="3", avgPx="100000")), ok(plain_row("filled", posSide="short", side="buy", accFillSz="3", avgPx="99000")))

    opened = broker.place_order(market(FillSide.SELL, "0.03", position_side=PositionSide.SHORT))
    closed = broker.place_order(market(FillSide.BUY, "0.03", position_side=PositionSide.SHORT, reduce_only=True))
    stop = broker.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "95000", position_side=PositionSide.LONG))

    opening, closing, waiting = (sent.body for sent in okx.posts())
    # OKX lets no order closing a side grow it, whatever it is told: nothing is said of only reducing.
    assert opening == {"instId": BTC, "tdMode": "cross", "side": "sell", "posSide": "short", "sz": "3", "ordType": "optimal_limit_ioc", "clOrdId": NAME}
    assert closing == {"instId": BTC, "tdMode": "cross", "side": "buy", "posSide": "short", "sz": "3", "ordType": "optimal_limit_ioc", "clOrdId": NAME}
    assert (waiting["posSide"], waiting["side"], "reduceOnly" in waiting) == ("long", "sell", False)
    assert (opened.position_side, opened.reduce_only) == (PositionSide.SHORT, False)
    # Read back, an order closing its side only reduces — as OKX holds it.
    assert (closed.position_side, closed.reduce_only) == (PositionSide.SHORT, True)
    assert (stop.position_side, stop.reduce_only) == (PositionSide.LONG, True)


def test_a_request_past_its_deadline_is_refused_as_expired_before_anything_is_sent() -> None:
    broker, okx, _ = make()

    with pytest.raises(BrokerRefusalException, match="Order expired") as refusal:
        broker.place_order(market(FillSide.BUY, "0.03", expires_at=NOW))

    assert refusal.value.kind is RefusalKind.EXPIRED
    assert okx.private() == []


@pytest.mark.parametrize(
    ("request_", "options", "words"),
    [
        (market(FillSide.BUY, "0.001", symbol="BTC-USDT"), {}, "Spot orders are not placed from here yet"),
        (market(FillSide.BUY, "1", symbol="DOGE-USDT-SWAP"), {}, "no market DOGE-USDT-SWAP"),
        (market(FillSide.BUY, "0.00015"), {}, "0.00015 is no size of BTC-USDT-SWAP: it counts by 0.0001"),
        (market(FillSide.BUY, "100", symbol="BTC-USD-SWAP"), {}, "not sized in its asset"),
        (OrderRequest(symbol=BTC, side=FillSide.BUY, quantity="0.03", type=OrderType.STOP_LIMIT, trigger_price="95000", client_order_id=NAME), {}, "stop_limit are not sent to OKX"),
        (OrderRequest(symbol=BTC, side=FillSide.BUY, quantity="0.03", client_order_id="a-name-with-dashes"), {}, "no name OKX takes"),
        (market(FillSide.BUY, "0.03"), {"margin_mode": MarginMode.CASH}, "cross or isolated margin"),
        (market(FillSide.BUY, "0.03"), {"position_mode": PositionMode.HEDGE}, "told which side an order trades"),
        (market(FillSide.BUY, "0.03", position_side=PositionSide.LONG, reduce_only=True), {"position_mode": PositionMode.HEDGE}, "does not reduce the long one"),
    ],
)
def test_what_okx_would_not_take_is_refused_before_anything_is_sent(request_: OrderRequest, options: dict, words: str) -> None:
    broker, okx, _ = make(**options)

    with pytest.raises(BrokerRefusalException, match=words) as refusal:
        broker.place_order(request_)

    assert refusal.value.kind is RefusalKind.OTHER
    assert okx.private() == []


@pytest.mark.parametrize(
    ("answer", "kind", "words"),
    [
        (no("50011", "Rate limit reached. Please refer to API documentation and throttle requests accordingly."), RefusalKind.RATE_LIMITED, "Rate limit reached"),
        ((429, no("50011", "Too Many Requests")), RefusalKind.RATE_LIMITED, "Too Many Requests"),
        ((429, no("50013", "Systems are busy. Please try again later.")), RefusalKind.RATE_LIMITED, "Systems are busy"),
        ((429, "<html>slow down</html>"), RefusalKind.RATE_LIMITED, "Rate limited by OKX"),
        (refused("50061", "You've reached the maximum order rate limit for this account."), RefusalKind.RATE_LIMITED, "maximum order rate limit"),
        (refused("51008", "Order failed. Insufficient USDT margin in account"), RefusalKind.OTHER, "Order failed. Insufficient USDT margin in account"),
        (refused("51020", "Your order should meet or exceed the minimum order amount."), RefusalKind.OTHER, "minimum order amount"),
        (no("50037", "Order expired."), RefusalKind.EXPIRED, "Order expired."),
        # Said of an order being placed, « does not exist » is no order gone.
        (refused("51603", "Order does not exist."), RefusalKind.OTHER, "Order does not exist."),
        ((400, no("51000", "Parameter posSide error")), RefusalKind.OTHER, "Parameter posSide error"),
        ((401, no("50113", "Invalid signature.")), RefusalKind.OTHER, "Invalid signature."),
        ((403, "<html>Forbidden</html>"), RefusalKind.OTHER, "Forbidden"),
    ],
)
@pytest.mark.parametrize("kind_of_order", [OrderType.MARKET, OrderType.STOP_MARKET])
def test_an_answer_saying_no_is_a_refusal_in_okx_s_words(answer: Any, kind: RefusalKind, words: str, kind_of_order: OrderType) -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/order", answer)
    okx.on("POST", "/api/v5/trade/order-algo", answer)

    with pytest.raises(BrokerRefusalException, match=words) as refusal:
        broker.place_order(market(FillSide.BUY, "0.03") if kind_of_order is OrderType.MARKET else trigger(kind_of_order, FillSide.SELL, "0.03", "95000"))

    assert refusal.value.kind is kind
    # Refused: nothing is read back, there is nothing there.
    assert len(okx.private()) == 1


@pytest.mark.parametrize(
    "answer",
    [
        (502, "Bad Gateway"),
        (503, no("50001", "Service temporarily unavailable. Please try again later.")),
        (200, "<html>"),
        (200, {"data": []}),
        requests.ConnectionError("reset"),
        requests.Timeout("too long"),
        # A timeout of OKX's own comes as HTTP 400, or as the order's code: it says nothing of whether the order is there.
        (400, no("50004", "API endpoint request timeout. (does not mean that the request was successful or failed, please check the request result).")),
        refused("51149", "Order timed out. Please try again. (does not mean that the request was successful or failed, please check the request result)"),
        # A name already taken: this request placed nothing, and an order is there under it.
        refused("51016", "Client order ID already exists."),
        refused("51065", "algoClOrdId already exists."),
    ],
)
@pytest.mark.parametrize("kind_of_order", [OrderType.MARKET, OrderType.TAKE_PROFIT_MARKET])
def test_no_answer_that_can_be_read_is_no_refusal_the_order_may_be_there(answer: Any, kind_of_order: OrderType) -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/order", answer)
    okx.on("POST", "/api/v5/trade/order-algo", answer)

    with pytest.raises(BrokerException) as failure:
        broker.place_order(market(FillSide.BUY, "0.03") if kind_of_order is OrderType.MARKET else trigger(kind_of_order, FillSide.SELL, "0.03", "105000"))

    assert not isinstance(failure.value, BrokerRefusalException)


# An order taken off, an order replaced


def test_an_order_is_taken_off_by_its_name_among_those_waiting_for_a_trigger_first() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/cancel-algos", resting())

    broker.cancel_order(BTC, client_order_id=NAME, external_id="9001")

    [sent] = okx.posts()
    assert (sent.path, sent.body, sent.signed()) == ("/api/v5/trade/cancel-algos", [{"instId": BTC, "algoClOrdId": NAME}], True)
    assert sent.raw == '[{"instId":"BTC-USDT-SWAP","algoClOrdId":"' + NAME + '"}]'


def test_a_name_okx_holds_among_no_order_waiting_is_a_plain_order_s() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/cancel-algos", refused("51400", GONE, algoId=""))
    okx.on("POST", "/api/v5/trade/cancel-order", ok({"clOrdId": NAME, "ordId": "4242", "ts": str(NOW_MS), "sCode": "0", "sMsg": ""}))

    broker.cancel_order(BTC, client_order_id=NAME)
    broker.cancel_order(BTC, external_id="4242")

    assert [(sent.path, sent.body) for sent in okx.posts()] == [
        ("/api/v5/trade/cancel-algos", [{"instId": BTC, "algoClOrdId": NAME}]),
        ("/api/v5/trade/cancel-order", {"instId": BTC, "clOrdId": NAME}),
        # Without a name, by OKX's id — of one kind, then of the other.
        ("/api/v5/trade/cancel-algos", [{"instId": BTC, "algoId": "4242"}]),
        ("/api/v5/trade/cancel-order", {"instId": BTC, "ordId": "4242"}),
    ]


@pytest.mark.parametrize(
    ("waiting", "plain"),
    [
        (refused("51400", GONE), refused("51400", GONE)),
        (refused("51400", GONE), no("51603", UNKNOWN)),
        (refused("51416", "Order has been triggered and can't be canceled"), refused("51400", GONE)),
        (refused("51412", "The order has been triggered and can't be canceled."), refused("51410", "Cancellation failed as the order is already in canceling status or pending settlement.")),
    ],
)
def test_an_order_no_longer_there_is_refused_as_gone(waiting: dict, plain: dict) -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/cancel-algos", waiting)
    okx.on("POST", "/api/v5/trade/cancel-order", plain)

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.cancel_order(BTC, client_order_id=NAME)

    assert refusal.value.kind is RefusalKind.GONE
    assert len(okx.posts()) == 2


def test_an_order_not_taken_off_for_another_reason_is_asked_of_no_other_kind() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/cancel-algos", (429, no("50011", "Too Many Requests")), refused("51412", "Cancellation timed out, please try again later."), (502, "Bad Gateway"))

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.cancel_order(BTC, client_order_id=NAME)
    assert refusal.value.kind is RefusalKind.RATE_LIMITED

    # A cancellation that timed out, a server error: nothing is known of whether it was taken off.
    for _ in range(2):
        with pytest.raises(BrokerException) as failure:
            broker.cancel_order(BTC, client_order_id=NAME)
        assert not isinstance(failure.value, BrokerRefusalException)

    assert [sent.path for sent in okx.posts()] == ["/api/v5/trade/cancel-algos"] * 3

    with pytest.raises(BrokerRefusalException):
        broker.cancel_order(BTC)
    with pytest.raises(BrokerRefusalException) as unnamed:
        broker.cancel_order(BTC, client_order_id="no such name")
    assert unnamed.value.kind is RefusalKind.GONE
    assert len(okx.posts()) == 3


def test_a_resting_order_is_replaced_by_taking_it_off_then_placing_the_new_one_under_its_own_name() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/cancel-algos", resting())
    okx.on("POST", "/api/v5/trade/order-algo", resting("9002", OTHER))

    moved = broker.modify_order(BTC, NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "96000", name=OTHER, expires_at=NOW + timedelta(seconds=15)))

    off, placed = okx.posts()
    assert (off.path, off.body) == ("/api/v5/trade/cancel-algos", [{"instId": BTC, "algoClOrdId": NAME}])
    assert (placed.path, placed.body["algoClOrdId"], placed.body["slTriggerPx"], placed.body["sz"], placed.body["reduceOnly"]) == ("/api/v5/trade/order-algo", OTHER, "96000", "3", True)
    # The deadline is the new order's: taking the old one off has none.
    assert "expTime" not in off.headers and placed.headers["expTime"] == str(NOW_MS + 15_000)
    assert (moved.status, moved.external_id, moved.client_order_id, moved.trigger_price) == (OrderStatus.OPEN, "9002", OTHER, Decimal("96000"))


@pytest.mark.parametrize(
    "answer",
    [
        refused("51280", "SL trigger price cannot be higher than the last price."),
        (429, no("50011", "Too Many Requests")),
        refused("51008", "Order failed. Insufficient USDT margin in account"),
    ],
)
def test_the_new_one_refused_once_the_old_one_is_off_is_told_as_the_old_one_gone(answer: Any) -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/cancel-algos", resting())
    okx.on("POST", "/api/v5/trade/order-algo", answer)

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.modify_order(BTC, NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "196000", name=OTHER))

    # Whatever OKX refused the new one for, the old one rests no more: it is read back, and rested again.
    assert refusal.value.kind is RefusalKind.GONE
    assert str(refusal.value) in ("SL trigger price cannot be higher than the last price.", "Too Many Requests", "Order failed. Insufficient USDT margin in account")
    assert [sent.path for sent in okx.posts()] == ["/api/v5/trade/cancel-algos", "/api/v5/trade/order-algo"]


def test_the_deadline_past_once_the_old_one_is_off_the_new_one_is_not_sent_and_the_old_one_is_gone() -> None:
    broker, okx, clock = make()

    def slow(asked: Asked) -> dict:
        clock.now += timedelta(seconds=20)
        return resting()

    okx.on("POST", "/api/v5/trade/cancel-algos", slow)

    with pytest.raises(BrokerRefusalException, match="Order expired") as refusal:
        broker.modify_order(BTC, NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "96000", name=OTHER, expires_at=NOW + timedelta(seconds=15)))

    assert refusal.value.kind is RefusalKind.GONE
    assert [sent.path for sent in okx.posts()] == ["/api/v5/trade/cancel-algos"]


def test_an_order_that_rests_no_more_is_not_replaced_and_nothing_is_placed() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/cancel-algos", refused("51400", GONE), (429, no("50011", "Too Many Requests")))
    okx.on("POST", "/api/v5/trade/cancel-order", refused("51400", GONE))
    stop = trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "96000", name=OTHER)

    with pytest.raises(BrokerRefusalException) as gone:
        broker.modify_order(BTC, NAME, stop)
    # Refused for another reason, the old one rests as it was.
    with pytest.raises(BrokerRefusalException) as limited:
        broker.modify_order(BTC, NAME, stop)

    assert (gone.value.kind, limited.value.kind) == (RefusalKind.GONE, RefusalKind.RATE_LIMITED)
    assert okx.posts("/api/v5/trade/order-algo") == []


def test_what_could_not_be_sent_is_refused_before_the_old_order_is_touched() -> None:
    broker, okx, _ = make()

    for unsendable, kind in (
        (trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.00015", "96000", name=OTHER), RefusalKind.OTHER),
        (trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "96000", name=OTHER, expires_at=NOW - timedelta(seconds=1)), RefusalKind.EXPIRED),
        (trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "96000", name=OTHER, symbol="BTC-USDT"), RefusalKind.OTHER),
    ):
        with pytest.raises(BrokerRefusalException) as refusal:
            broker.modify_order(BTC, NAME, unsendable)
        assert refusal.value.kind is kind

    assert okx.posts() == []


def test_the_new_one_left_without_an_answer_is_no_refusal_it_may_be_there() -> None:
    broker, okx, _ = make()
    okx.on("POST", "/api/v5/trade/cancel-algos", resting())
    okx.on("POST", "/api/v5/trade/order-algo", requests.Timeout("too long"))

    with pytest.raises(BrokerException) as failure:
        broker.modify_order(BTC, NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "96000", name=OTHER))

    assert not isinstance(failure.value, BrokerRefusalException)


# An order read back


def test_an_order_okx_never_heard_of_is_none() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", no("51603", UNKNOWN))
    okx.on("GET", "/api/v5/trade/order-algo", no("51603", UNKNOWN), ok())

    assert broker.read_order(BTC, NAME) is None
    assert broker.read_order(BTC, NAME) is None

    plain, waiting = okx.private()[:2]
    # Looked for among the plain orders, then among those waiting for a trigger.
    assert (plain.target, waiting.target) == (f"/api/v5/trade/order?instId={BTC}&clOrdId={NAME}", f"/api/v5/trade/order-algo?algoClOrdId={NAME}")
    assert plain.signed() and waiting.signed()
    # A name OKX takes for no order was never given to one: nothing is asked.
    assert broker.read_order(BTC, "not a name") is None
    assert len(okx.private()) == 4


def test_a_reading_that_fails_says_nothing_of_an_order_never_placed() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", no("51603", UNKNOWN))
    okx.on("GET", "/api/v5/trade/order-algo", no("50001", "Service temporarily unavailable. Please try again later."))

    with pytest.raises(BrokerException):
        broker.read_order(BTC, NAME)


@pytest.mark.parametrize(
    ("row", "status", "filled", "average", "reason"),
    [
        (plain_row("live"), OrderStatus.OPEN, "0", None, None),
        (plain_row("partially_filled", accFillSz="1", avgPx="100000"), OrderStatus.OPEN, "0.01", "100000", None),
        (plain_row("filled", accFillSz="3", avgPx="100006.5"), OrderStatus.FILLED, "0.03", "100006.5", None),
        (plain_row("canceled", accFillSz="2", avgPx="100002", cancelSourceReason="Order canceled: IOC order was partially canceled due to incompletely filled."), OrderStatus.CANCELLED, "0.02", "100002", "Order canceled: IOC order was partially canceled due to incompletely filled."),
        (plain_row("canceled"), OrderStatus.CANCELLED, "0", None, "canceled"),
        (plain_row("mmp_canceled"), OrderStatus.CANCELLED, "0", None, "mmp_canceled"),
        # Said filled for less than it asked: what it traded is what OKX counts, not what the word lets suppose.
        (plain_row("filled", accFillSz="2", avgPx="100002"), OrderStatus.CANCELLED, "0.02", "100002", "filled, not filled whole"),
    ],
)
def test_a_plain_order_says_what_it_traded_by_okx_s_own_count(row: dict, status: OrderStatus, filled: str, average: str | None, reason: str | None) -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", ok(row))

    order = broker.read_order(BTC, NAME)

    assert (order.status, order.filled_quantity, order.average_price, order.reason) == (status, Decimal(filled), None if average is None else Decimal(average), reason)
    assert (order.external_id, order.client_order_id, order.symbol, order.quantity, order.type, order.side, order.trigger_price, order.reduce_only) == (
        "4242", NAME, BTC, Decimal("0.03"), OrderType.MARKET, FillSide.BUY, None, False,
    )
    # Found among the plain orders: those waiting for a trigger are not asked.
    assert [asked.path for asked in okx.private()] == ["/api/v5/trade/order"]


def test_a_stop_resting_is_open_and_nothing_is_read_of_what_it_traded() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", no("51603", UNKNOWN))
    okx.on("GET", "/api/v5/trade/order-algo", ok(algo_row("live")), ok(algo_row("pause", tpTriggerPx="105000", tpOrdPx="-1", slTriggerPx="", slOrdPx="", side="buy")))

    stop = broker.read_order(BTC, NAME)
    target = broker.read_order(BTC, NAME)

    assert (stop.status, stop.type, stop.trigger_price, stop.quantity, stop.filled_quantity, stop.average_price, stop.reduce_only, stop.side) == (
        OrderStatus.OPEN, OrderType.STOP_MARKET, Decimal("95000"), Decimal("0.03"), Decimal("0"), None, True, FillSide.SELL,
    )
    assert (stop.external_id, stop.client_order_id, stop.symbol, stop.date_updated) == ("9001", NAME, BTC, NOW - timedelta(minutes=1))
    assert (target.status, target.type, target.trigger_price, target.side) == (OrderStatus.OPEN, OrderType.TAKE_PROFIT_MARKET, Decimal("105000"), FillSide.BUY)
    assert [asked.path for asked in okx.private()] == ["/api/v5/trade/order", "/api/v5/trade/order-algo"] * 2


def test_a_stop_taken_off_is_cancelled_with_nothing_filled() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", no("51603", UNKNOWN))
    okx.on("GET", "/api/v5/trade/order-algo", ok(algo_row("canceled")))

    order = broker.read_order(BTC, NAME)

    assert (order.status, order.filled_quantity, order.average_price, order.reason) == (OrderStatus.CANCELLED, Decimal("0"), None, "canceled")
    assert len(okx.private()) == 2


def test_a_stop_set_off_says_what_the_order_it_made_traded() -> None:
    broker, okx, _ = make()
    set_off = algo_row("effective", ordId="5151", ordIdList=["5151"], triggerTime=str(NOW_MS - 2000), actualSz="3", actualPx="94990.5", actualSide="sl")
    okx.on("GET", "/api/v5/trade/order", by_order({"5151": made("filled", accFillSz="3", avgPx="94990.5")}))
    okx.on("GET", "/api/v5/trade/order-algo", ok(set_off))

    order = broker.read_order(BTC, NAME)

    assert [asked.query for asked in okx.gets("/api/v5/trade/order")] == [{"instId": BTC, "clOrdId": NAME}, {"instId": BTC, "ordId": "5151"}]
    assert (order.status, order.quantity, order.filled_quantity, order.average_price, order.reason) == (OrderStatus.FILLED, Decimal("0.03"), Decimal("0.03"), Decimal("94990.5"), None)
    # It is the stop still: its own id and name, its trigger.
    assert (order.external_id, order.client_order_id, order.type, order.trigger_price, order.reduce_only) == ("9001", NAME, OrderType.STOP_MARKET, Decimal("95000"), True)


@pytest.mark.parametrize(
    ("child", "status", "filled", "average", "reason"),
    [
        # Still in the book: open, with what it traded so far.
        (made("partially_filled", accFillSz="1", avgPx="94990"), OrderStatus.OPEN, "0.01", "94990", None),
        (made("live"), OrderStatus.OPEN, "0", None, None),
        # Ended with less than the stop asked.
        (made("canceled", accFillSz="1", avgPx="94990"), OrderStatus.CANCELLED, "0.01", "94990", "effective, not filled whole"),
        (made("canceled"), OrderStatus.CANCELLED, "0", None, "effective, not filled whole"),
        # OKX says the stop effective whatever its order then traded: only what that order traded says it is filled.
        (made("filled", accFillSz="2", avgPx="94990"), OrderStatus.CANCELLED, "0.02", "94990", "effective, not filled whole"),
    ],
)
def test_a_stop_set_off_is_filled_only_for_what_its_order_traded(child: dict, status: OrderStatus, filled: str, average: str | None, reason: str | None) -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", by_order({"5151": child}))
    okx.on("GET", "/api/v5/trade/order-algo", ok(algo_row("effective", ordId="5151", ordIdList=["5151"], triggerTime=str(NOW_MS - 60_000))))

    order = broker.read_order(BTC, NAME)

    assert (order.status, order.filled_quantity, order.average_price, order.reason) == (status, Decimal(filled), None if average is None else Decimal(average), reason)


def test_a_stop_whose_order_okx_no_longer_holds_says_what_it_traded_by_its_fills() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", no("51603", UNKNOWN))
    okx.on("GET", "/api/v5/trade/order-algo", ok(algo_row("effective", ordId="5151", ordIdList=["5151"], triggerTime=str(NOW_MS - 86_400_000))))
    okx.on("GET", "/api/v5/trade/fills-history", ok(fill_row(2, "2", "94990", ordId="5151", clOrdId="", side="sell"), fill_row(1, "1", "95020", ordId="5151", clOrdId="", side="sell")))

    order = broker.read_order(BTC, NAME)

    [fills] = okx.gets("/api/v5/trade/fills-history")
    assert fills.query == {"instType": "SWAP", "instId": BTC, "ordId": "5151", "limit": "100"}
    assert (order.status, order.filled_quantity, order.average_price) == (OrderStatus.FILLED, Decimal("0.03"), Decimal("95000"))


def test_a_stop_set_off_a_moment_ago_is_still_there_until_what_it_traded_shows() -> None:
    broker, okx, clock = make()
    okx.on("GET", "/api/v5/trade/order", no("51603", UNKNOWN))
    okx.on("GET", "/api/v5/trade/fills-history", ok())
    # Set off two seconds ago: OKX says it effective, and neither its order nor a fill shows yet.
    okx.on("GET", "/api/v5/trade/order-algo", ok(algo_row("effective", ordId="5151", ordIdList=["5151"], triggerTime=str(NOW_MS - 2000))))

    soon = broker.read_order(BTC, NAME)
    assert (soon.status, soon.filled_quantity) == (OrderStatus.OPEN, Decimal("0"))

    # The same of one OKX names no order for yet.
    okx.on("GET", "/api/v5/trade/order-algo", ok(algo_row("effective", triggerTime=str(NOW_MS - 2000))))
    assert broker.read_order(BTC, NAME).status is OrderStatus.OPEN

    # Still nothing ten seconds on: it traded nothing that OKX tells.
    clock.now += timedelta(seconds=20)
    dropped = broker.read_order(BTC, NAME)
    assert (dropped.status, dropped.filled_quantity, dropped.reason) == (OrderStatus.CANCELLED, Decimal("0"), "effective, not filled whole")


def test_a_stop_set_off_whose_order_okx_did_not_take_says_why_in_okx_s_code() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", no("51603", UNKNOWN))
    okx.on("GET", "/api/v5/trade/order-algo", ok(algo_row("order_failed", failCode="51058", triggerTime=str(NOW_MS - 60_000))))

    order = broker.read_order(BTC, NAME)

    assert (order.status, order.filled_quantity, order.reason) == (OrderStatus.REFUSED, Decimal("0"), "order_failed 51058")


def test_a_target_set_off_in_several_orders_sums_what_each_traded() -> None:
    broker, okx, _ = make()
    target = algo_row("effective", side="buy", slTriggerPx="", slOrdPx="", tpTriggerPx="90000", tpOrdPx="-1", ordId="5152", ordIdList=["5151", "5152"], triggerTime=str(NOW_MS - 60_000))
    okx.on("GET", "/api/v5/trade/order", by_order({"5151": made("filled", sz="1", accFillSz="1", avgPx="90010", side="buy"), "5152": made("filled", ordId="5152", sz="2", accFillSz="2", avgPx="89995", side="buy")}))
    okx.on("GET", "/api/v5/trade/order-algo", ok(target))

    order = broker.read_order(BTC, NAME)

    assert (order.status, order.type, order.filled_quantity, order.average_price) == (OrderStatus.FILLED, OrderType.TAKE_PROFIT_MARKET, Decimal("0.03"), Decimal("90000"))
    assert [asked.query.get("ordId") for asked in okx.gets("/api/v5/trade/order")] == [None, "5151", "5152"]


def test_an_order_on_a_swap_not_sized_in_its_asset_cannot_be_said_in_it() -> None:
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/order", ok(plain_row("filled", instId="BTC-USD-SWAP", accFillSz="3", avgPx="100000")))

    with pytest.raises(BrokerException, match="BTC-USD-SWAP is no swap OKX sizes in its asset") as failure:
        broker.read_order("BTC-USD-SWAP", NAME)

    assert not isinstance(failure.value, BrokerRefusalException)


def test_every_order_resting_on_its_swaps_is_read_those_waiting_for_a_price_too() -> None:
    broker, okx, _ = make()
    limit = plain_row("partially_filled", ordId="77", clOrdId="", ordType="limit", px="90000", sz="5", accFillSz="2", avgPx="90000")
    working = made("live")
    okx.on("GET", "/api/v5/trade/orders-pending", ok(limit, working, plain_row("live", instId="BTC-USD-SWAP", ordId="78")))
    by_kind = {
        "conditional": [
            algo_row("live"),
            algo_row("live", algoId="9002", algoClOrdId="", instId="ETH-USDT-SWAP", side="buy", posSide="short", sz="15", reduceOnly="false", slTriggerPx="", slOrdPx="", tpTriggerPx="2800", tpOrdPx="2799"),
            # Made to close the whole position: it states no size, and asks what the account holds there now.
            algo_row("live", algoId="9003", algoClOrdId="", instId="PEPE-USDT-SWAP", sz="", closeFraction="1", slTriggerPx="0.000009"),
            algo_row("live", algoId="9004", algoClOrdId="", instId="HALT-USDT-SWAP", sz="", closeFraction="1"),
            algo_row("live", algoId="9005", instId="BTC-USD-SWAP"),
        ],
        "oco": [algo_row("live", algoId="9010", algoClOrdId=OTHER, ordType="oco", tpTriggerPx="105000", tpOrdPx="-1")],
        "trigger": [algo_row("live", algoId="9020", algoClOrdId="", ordType="trigger", slTriggerPx="", slOrdPx="", triggerPx="94000", ordPx="93900", reduceOnly="false")],
        "move_order_stop": [algo_row("pause", algoId="9030", algoClOrdId="", ordType="move_order_stop", slTriggerPx="", slOrdPx="", moveTriggerPx="93000.5")],
    }
    okx.on("GET", "/api/v5/trade/orders-algo-pending", lambda asked: ok(*by_kind[asked.query["ordType"]]))
    okx.on("GET", "/api/v5/account/positions", ok({"instType": "SWAP", "instId": "PEPE-USDT-SWAP", "pos": "0.5", "posSide": "net", "ccy": "USDT"}))

    orders = {order.external_id: order for order in broker.read_open_orders()}

    assert [asked.target for asked in okx.private()] == [
        "/api/v5/trade/orders-pending?instType=SWAP&limit=100",
        "/api/v5/trade/orders-algo-pending?ordType=conditional&instType=SWAP&limit=100",
        "/api/v5/account/positions?instType=SWAP",
        "/api/v5/trade/orders-algo-pending?ordType=oco&instType=SWAP&limit=100",
        "/api/v5/trade/orders-algo-pending?ordType=trigger&instType=SWAP&limit=100",
        "/api/v5/trade/orders-algo-pending?ordType=move_order_stop&instType=SWAP&limit=100",
    ]
    assert all(asked.signed() for asked in okx.private())
    # Those on a swap not sized in its asset, and one closing a position the account does not hold, are left out.
    assert list(orders) == ["77", "5151", "9001", "9002", "9003", "9010", "9020", "9030"]
    assert all(order.status is OrderStatus.OPEN for order in orders.values())
    by_hand = orders["77"]
    assert (by_hand.client_order_id, by_hand.type, by_hand.quantity, by_hand.filled_quantity, by_hand.average_price, by_hand.trigger_price) == (None, OrderType.LIMIT, Decimal("0.05"), Decimal("0.02"), Decimal("90000"), None)
    # The order a stop made goes by the stop's name: it is the stop still at work.
    assert (orders["5151"].client_order_id, orders["5151"].type, orders["5151"].reduce_only) == (NAME, OrderType.MARKET, True)
    ours = orders["9001"]
    assert (ours.client_order_id, ours.symbol, ours.type, ours.side, ours.trigger_price, ours.quantity, ours.reduce_only, ours.position_side) == (
        NAME, BTC, OrderType.STOP_MARKET, FillSide.SELL, Decimal("95000"), Decimal("0.03"), True, None,
    )
    # A target going to a limit; buying on the short side, it closes it.
    assert (orders["9002"].client_order_id, orders["9002"].type, orders["9002"].trigger_price, orders["9002"].quantity, orders["9002"].position_side, orders["9002"].reduce_only) == (
        None, OrderType.STOP_LIMIT, Decimal("2800"), Decimal("1.5"), PositionSide.SHORT, True,
    )
    assert (orders["9003"].quantity, orders["9003"].trigger_price) == (Decimal("5000000"), Decimal("0.000009"))
    # A stop and a target in one is told by its stop.
    assert (orders["9010"].client_order_id, orders["9010"].type, orders["9010"].trigger_price) == (OTHER, OrderType.STOP_MARKET, Decimal("95000"))
    assert (orders["9020"].type, orders["9020"].trigger_price, orders["9020"].reduce_only) == (OrderType.STOP_LIMIT, Decimal("94000"), False)
    assert (orders["9030"].type, orders["9030"].trigger_price) == (OrderType.STOP_MARKET, Decimal("93000.5"))


def test_resting_orders_are_read_page_after_page() -> None:
    broker, okx, _ = make()
    full = [algo_row("live", algoId=str(9500 - index), algoClOrdId="") for index in range(100)]
    okx.on("GET", "/api/v5/trade/orders-pending", ok())
    okx.on("GET", "/api/v5/trade/orders-algo-pending", lambda asked: ok(*((full if "after" not in asked.query else [algo_row("live", algoId="9400")]) if asked.query["ordType"] == "conditional" else [])))

    orders = broker.read_open_orders()

    assert len(orders) == 101
    first, second = okx.gets("/api/v5/trade/orders-algo-pending")[:2]
    assert "after" not in first.query and second.query == {"ordType": "conditional", "instType": "SWAP", "limit": "100", "after": "9401"}


def test_a_kind_okx_will_not_list_fails_the_reading_whole_unless_it_is_left_out() -> None:
    answer = lambda asked: no("51000", "Parameter ordType error") if asked.query["ordType"] == "trigger" else ok(algo_row("live", algoId=asked.query["ordType"]))  # noqa: E731
    broker, okx, _ = make()
    okx.on("GET", "/api/v5/trade/orders-pending", ok())
    okx.on("GET", "/api/v5/trade/orders-algo-pending", answer)

    # Never a list said whole with a kind missing from it.
    with pytest.raises(BrokerException, match="51000"):
        broker.read_open_orders()

    narrowed, okx, _ = make(algo_types=("conditional", "oco"))
    okx.on("GET", "/api/v5/trade/orders-pending", ok())
    okx.on("GET", "/api/v5/trade/orders-algo-pending", answer)

    assert [order.external_id for order in narrowed.read_open_orders()] == ["conditional", "oco"]
    assert [asked.query.get("ordType") for asked in okx.private()] == [None, "conditional", "oco"]


# A simulated account on its prices


def test_a_paper_account_is_simulated_on_okx_s_prices_fees_and_markets() -> None:
    broker, okx, clock = make()
    okx.on("GET", "/api/v5/account/trade-fee", ok({"maker": "-0.0003", "taker": "-0.0006", "makerU": "-0.0002", "takerU": "-0.0005"}))
    paper = PaperBroker(source=broker, clock=clock)

    bought = paper.place_order(market(FillSide.BUY, "0.03"))
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.03", "95000"))

    assert (paper.get_name(), bought.status, bought.filled_quantity, bought.average_price) == ("okx_paper", OrderStatus.FILLED, Decimal("0.03"), Decimal("100000.5"))
    [fill] = paper.read_fills(NOW - timedelta(minutes=1))
    # Three hundredths of a bitcoin at OKX's last price, at the account's own taker rate.
    assert fill.fee == Decimal("0.03") * Decimal("100000.5") * Decimal("0.0005")
    [position] = paper.read_positions()
    assert (position.symbol, position.quantity, position.mark_price) == (BTC, Decimal("0.03"), Decimal("100000.5"))
    assert paper.read_capabilities().allows_hedging()
    # Nothing was sent to OKX but readings — public, and the account's rates.
    assert okx.posts() == [] and {asked.path for asked in okx.private()} == {"/api/v5/account/trade-fee"}
