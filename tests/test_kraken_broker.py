"""The Kraken account against a Kraken that answers from a script: what it asks, and what it
makes of each answer. The answers have the shape Kraken's documentation gives them."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl

import pytest
import requests

from wexample_remote_market_broker import (
    AbstractOrderGateway,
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
from wexample_remote_market_broker.classes.kraken_broker import KrakenBroker
from wexample_remote_market_broker.helper.kraken import (
    kraken_client_order_id,
    kraken_price,
    kraken_refusal_kind,
    kraken_signature,
)

# No account's: a key made up, and a private key that is base64 as Kraken gives one.
KEY = "test-key-7f3a"
SECRET = "c2VjcmV0LWtleQ=="
NAME = "0123456789abcdef0123456789abcdef"
DASHED = "01234567-89ab-cdef-0123-456789abcdef"
OTHER = "fedcba9876543210fedcba9876543210"
TXID = "OU22CG-KLAF2-FWUDD7"
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
NOW_S = int(NOW.timestamp())
NOW_NS = NOW_S * 1_000_000_000


def pair(altname: str, wsname: str | None, base: str, quote: str, tick: str, price_decimals: int, **more: Any) -> dict:
    listed = {
        "altname": altname, "aclass_base": "currency", "base": base, "aclass_quote": "currency", "quote": quote, "pair_decimals": price_decimals,
        "cost_decimals": 5, "lot_decimals": 8, "lot_multiplier": 1, "leverage_buy": [], "leverage_sell": [], "fees": [], "fees_maker": [],
        "fee_volume_currency": "ZUSD", "margin_call": 80, "margin_stop": 40, "ordermin": "0.002", "costmin": "0.5", "tick_size": tick, "status": "online", **more,
    }
    return listed if wsname is None else {**listed, "wsname": wsname}


PAIRS = {
    "currency": {
        "XXBTZUSD": pair("XBTUSD", "XBT/USD", "XXBT", "ZUSD", "0.1", 1, ordermin="0.00005", leverage_buy=[2, 3, 4, 5]),
        "XETHZUSD": pair("ETHUSD", "ETH/USD", "XETH", "ZUSD", "0.01", 2),
        "XDGUSD": pair("XDGUSD", "XDG/USD", "XXDG", "ZUSD", "0.0000001", 7, ordermin="50"),
        "XXBTZEUR": pair("XBTEUR", "XBT/EUR", "XXBT", "ZEUR", "0.1", 1),
        "ZEURZUSD": pair("EURUSD", "EUR/USD", "ZEUR", "ZUSD", "0.00001", 5),
        "USDTZUSD": pair("USDTUSD", "USDT/USD", "USDT", "ZUSD", "0.00001", 5),
        # Taking no order now: no market to list, a pair all the same.
        "SOLUSD": pair("SOLUSD", "SOL/USD", "SOL", "ZUSD", "0.01", 2, status="cancel_only"),
        "OLDUSD": pair("OLDUSD", None, "OLD", "ZUSD", "0.01", 2),
    },
    "tokenized_asset": {
        "AAPLxUSD": pair("AAPLxUSD", "AAPLx/USD", "AAPLx", "ZUSD", "0.01", 2, aclass_base="tokenized_asset", lot_decimals=2, ordermin="0.00000001"),
    },
}
ASSETS = {
    name: {"aclass": "currency", "altname": altname, "decimals": 10, "display_decimals": 5, "status": "enabled"}
    for name, altname in {
        "XXBT": "XBT", "XETH": "ETH", "XXDG": "XDG", "ZUSD": "USD", "ZEUR": "EUR", "SOL": "SOL", "USDT": "USDT", "XBT.F": "XBT.F", "ETH2.S": "ETH2.S", "KFEE": "FEE",
    }.items()
}
# Kraken answers a price under the pair's own name, whatever name it was asked by.
TICKERS = {"XBTUSD": ("XXBTZUSD", "54499.0"), "ETHUSD": ("XETHZUSD", "3000.25"), "AAPLxUSD": ("AAPLxUSD", "347.48")}


def tickers(query: dict) -> Any:
    asked = query["pair"].split(",")
    if any(name not in TICKERS for name in asked):
        return refused("EQuery:Unknown asset pair")
    return {
        TICKERS[name][0]: {"a": ["54500.0", "1", "1.000"], "b": ["54498.0", "1", "1.000"], "c": [TICKERS[name][1], "0.01"], "v": ["1", "2"], "o": "54000.0"}
        for name in asked
    }


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Kraken:
    """What a test's Kraken answers: each call by its endpoint — one answer for all of
    them, or a list of answers taken in turn."""

    def __init__(self) -> None:
        self.asked: list[dict[str, Any]] = []
        self.public: dict[str, Any] = {"AssetPairs": lambda query: PAIRS[query["aclass_base"]], "Assets": ASSETS, "Ticker": tickers}
        self.private: dict[str, Any] = {}

    def __call__(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        scope, name = url.split("/0/", 1)[1].split("/")
        text = kwargs.get("data") or ""
        body = dict(parse_qsl(text, keep_blank_values=True))
        self.asked.append({
            "method": method, "scope": scope, "name": name, "path": f"/0/{scope}/{name}", "url": url, "query": kwargs.get("params"),
            "body": body, "text": text, "headers": kwargs.get("headers") or {},
        })
        said = (self.public if scope == "public" else self.private)[name]
        if isinstance(said, list):
            said = said.pop(0)
        if callable(said):
            said = said(kwargs.get("params") if scope == "public" else body)
        if isinstance(said, Exception):
            raise said
        status, payload = said if isinstance(said, tuple) else (200, {"error": [], "result": said})
        response = requests.Response()
        response.status_code = status
        response._content = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
        return response

    def calls(self, name: str) -> list[dict[str, Any]]:
        return [asked for asked in self.asked if asked["name"] == name]

    def posts(self) -> list[str]:
        return [asked["name"] for asked in self.asked if asked["method"] == "POST"]

    def sent(self, name: str) -> list[dict[str, str]]:
        """What each call of an endpoint said, its nonce apart."""
        return [{key: value for key, value in asked["body"].items() if key != "nonce"} for asked in self.calls(name)]


def make(keys: bool = True, **options: Any) -> tuple[KrakenBroker, Kraken, Clock]:
    kraken, clock = Kraken(), Clock()
    account = {"api_key": KEY, "api_secret": SECRET} if keys else {}
    return KrakenBroker(transport=kraken, clock=clock, **account, **options), kraken, clock


def refused(*errors: str, status: int = 200) -> tuple[int, dict]:
    return status, {"error": list(errors)}


def taken(txid: str = TXID) -> dict:
    return {"descr": {"order": "buy 0.00100000 XBTUSD @ market"}, "txid": [txid]}


def market(side: FillSide, quantity: str, symbol: str = "XBT/USD", **options: Any) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=side, quantity=quantity, client_order_id=NAME, **options)


def trigger(kind: OrderType, quantity: str, price: str, symbol: str = "XBT/USD", name: str = NAME, **options: Any) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=FillSide.SELL, quantity=quantity, type=kind, trigger_price=price, reduce_only=True, client_order_id=name, **options)


def held(status: str, descr: dict | None = None, **more: Any) -> dict:
    """An order as Kraken tells one: a stop resting for a hundredth of a bitcoin, unless said."""
    return {
        "refid": None, "userref": None, "cl_ord_id": DASHED, "status": status, "opentm": NOW_S - 60.25, "starttm": 0, "expiretm": 0,
        "descr": {
            "pair": "XBTUSD", "aclass": "forex", "type": "sell", "ordertype": "stop-loss", "price": "95000.0", "price2": "0", "leverage": "none",
            "order": "sell 0.01000000 XBTUSD @ stop loss 95000.0", "close": "", **(descr or {}),
        },
        "vol": "0.01000000", "vol_exec": "0.00000000", "cost": "0.00000", "fee": "0.00000", "price": "0.00000", "stopprice": "0.00000",
        "limitprice": "0.00000", "misc": "", "oflags": "fciq", "trigger": "last", **more,
    }


def bought(descr: dict | None = None, **more: Any) -> dict:
    """A thousandth of a bitcoin bought at the market, as Kraken tells it once filled — unless said."""
    said = {
        "status": "closed", "vol": "0.00100000", "vol_exec": "0.00100000", "cost": "54.5", "fee": "0.14", "price": "54500.0", "closetm": NOW_S - 0.5,
        "reason": None, **more,
    }
    return held(said.pop("status"), {"type": "buy", "ordertype": "market", "price": "0", "order": "buy 0.00100000 XBTUSD @ market", **(descr or {})}, **said)


def trade(time: float, kind: str, **more: Any) -> dict:
    return {
        "ordertxid": "O1", "pair": "XXBTZUSD", "time": time, "type": kind, "ordertype": "market", "price": "50000.0", "cost": "15.00000", "fee": "0.06",
        "vol": "0.0003", "margin": "0.00000", "misc": "", "trade_id": 40274859, "maker": False, **more,
    }


# The account, and its key


def test_it_is_an_account_orders_are_placed_on_and_never_shows_its_key() -> None:
    broker, _, _ = make()

    assert isinstance(broker, AbstractOrderGateway)
    assert (broker.get_name(), broker.get_key(), broker.get_label()) == ("kraken", "market_broker_kraken", "Kraken account")
    assert KEY not in repr(broker) and SECRET not in repr(broker)


def test_a_private_request_is_signed_with_the_path_its_nonce_and_its_body() -> None:
    broker, kraken, _ = make()
    kraken.private["Balance"] = {"ZUSD": "1"}

    assert broker.check_status().is_up()

    [request] = kraken.asked
    expected = base64.b64encode(hmac.new(
        base64.b64decode(SECRET), b"/0/private/Balance" + hashlib.sha256((request["body"]["nonce"] + request["text"]).encode()).digest(), hashlib.sha512,
    ).digest()).decode()
    assert (request["method"], request["url"], request["text"]) == ("POST", "https://api.kraken.com/0/private/Balance", f"nonce={NOW_NS}")
    assert request["headers"] == {"API-Key": KEY, "API-Sign": expected, "Content-Type": "application/x-www-form-urlencoded"}


def test_the_signature_is_the_one_of_kraken_s_own_documentation() -> None:
    # The example of Kraken's authentication guide: a published vector, no account's key.
    signature = kraken_signature(
        "/0/private/AddOrder",
        "1616492376594",
        "nonce=1616492376594&ordertype=limit&pair=XBTUSD&price=37500&type=buy&volume=1.25",
        "kQH5HW/8p1uGOVjbgWA7FunAmGO8lsSUXNsu3eow76sz84Q18fWxnyRzBHCd3pd5nE9qa99HAZtuZuj6F1huXg==",
    )

    assert signature == "4/dpxb3iT4tp/ZCVEwSnEsLxx0bqyhLpdfOpc6fn7OR8+UClSV5n9E6aSS8MPtnRfp32bAb0nmbRn6H8ndwLUQ=="


def test_the_nonce_is_the_time_in_nanoseconds_and_only_ever_grows() -> None:
    broker, kraken, clock = make()
    kraken.private["Balance"] = {"ZUSD": "1"}

    for _ in range(3):
        broker.check_status()
    # A clock put back: no nonce under the last one sent.
    clock.now -= timedelta(seconds=5)
    broker.check_status()
    clock.now += timedelta(seconds=65, microseconds=7)
    broker.check_status()

    assert [int(asked["body"]["nonce"]) for asked in kraken.asked] == [NOW_NS, NOW_NS + 1, NOW_NS + 2, NOW_NS + 3, NOW_NS + 60_000_007_000]


def test_whether_the_key_reads_the_account_is_its_status() -> None:
    broker, kraken, _ = make()
    kraken.private["Balance"] = [{"ZUSD": "1"}, refused("EAPI:Invalid key")]

    assert broker.check_status().is_up()
    with pytest.raises(BrokerException, match="EAPI:Invalid key"):
        broker.check_status()

    unkeyed, asked, _ = make(keys=False)
    assert unkeyed.check_status().state.value == "unconfigured"
    assert asked.asked == []


def test_an_account_without_a_key_is_refused_as_not_configured_and_sends_nothing() -> None:
    broker, kraken, _ = make(keys=False)

    for call in (
        lambda: broker.place_order(market(FillSide.BUY, "0.001")),
        lambda: broker.cancel_order("XBT/USD", client_order_id=NAME),
        lambda: broker.modify_order("XBT/USD", NAME, trigger(OrderType.STOP_MARKET, "0.01", "96000", name=OTHER)),
        lambda: broker.read_order("XBT/USD", NAME),
        broker.read_open_orders,
        broker.read_positions,
        broker.read_balance,
        lambda: broker.read_fills(NOW),
    ):
        with pytest.raises(BrokerNotConfiguredException) as failure:
            call()
        assert not isinstance(failure.value, BrokerRefusalException)

    assert kraken.asked == []
    # Its markets and their prices are read all the same.
    assert broker.read_price("XBT/USD") == Decimal("54499.0")


def test_a_private_key_that_is_not_base64_signs_nothing() -> None:
    kraken = Kraken()
    broker = KrakenBroker(transport=kraken, clock=Clock(), api_key=KEY, api_secret="not base64!")

    with pytest.raises(BrokerNotConfiguredException):
        broker.read_open_orders()

    assert kraken.asked == []


# Its markets


def test_its_markets_are_its_cryptos_and_its_tokenised_shares_named_as_everyone_writes_them() -> None:
    broker, kraken, clock = make(keys=False)

    markets = {listed.symbol: listed for listed in broker.read_markets()}

    # Not the pair taking no order now, nor the one its websocket does not name.
    assert sorted(markets) == ["AAPLx/USD", "ETH/USD", "EUR/USD", "USDT/USD", "XBT/EUR", "XBT/USD", "XDG/USD"]
    bitcoin = markets["XBT/USD"]
    assert (bitcoin.base_asset, bitcoin.quote_asset, bitcoin.kind, bitcoin.min_notional, bitcoin.min_quantity) == ("BTC", "USD", MarketKind.SPOT, Decimal("0.5"), Decimal("0.00005"))
    assert (bitcoin.quantity_step, bitcoin.price_step, bitcoin.max_leverage, bitcoin.data["altname"]) == (Decimal("0.00000001"), Decimal("0.1"), Decimal("5"), "XBTUSD")
    assert (markets["XDG/USD"].base_asset, markets["XBT/EUR"].quote_asset) == ("DOGE", "EUR")
    share = markets["AAPLx/USD"]
    assert (share.base_asset, share.kind, share.quantity_step, share.max_leverage) == ("AAPLx", MarketKind.STOCK, Decimal("0.01"), None)
    assert [(asked["method"], asked["url"], asked["query"]) for asked in kraken.asked] == [
        ("GET", "https://api.kraken.com/0/public/AssetPairs", {"aclass_base": "currency"}),
        ("GET", "https://api.kraken.com/0/public/AssetPairs", {"aclass_base": "tokenized_asset"}),
    ]

    # Listed once, kept an hour.
    clock.now += timedelta(minutes=59)
    broker.read_markets()
    assert len(kraken.asked) == 2
    clock.now += timedelta(minutes=2)
    broker.read_markets()
    assert len(kraken.asked) == 4


def test_a_price_is_the_last_trade_a_tokenised_share_asked_by_its_class() -> None:
    broker, kraken, _ = make(keys=False)

    assert broker.read_price("XBT/USD") == Decimal("54499.0")
    assert broker.read_price("AAPLx/USD") == Decimal("347.48")
    assert [(asked["method"], asked["path"], asked["query"]) for asked in kraken.asked] == [
        ("GET", "/0/public/Ticker", {"pair": "XBTUSD"}),
        ("GET", "/0/public/Ticker", {"pair": "AAPLxUSD", "asset_class": "tokenized_asset"}),
    ]
    with pytest.raises(BrokerException) as failure:
        broker.read_price("NOPE/USD")
    assert "EQuery:Unknown asset pair" in str(failure.value)


def test_several_markets_prices_are_one_answer_by_class_of_asset() -> None:
    broker, kraken, _ = make(keys=False)

    prices = broker.read_prices(["XBT/USD", "ETH/USD", "AAPLx/USD", "NOPE/USD"])

    # The one Kraken does not list is left out, and not asked: it would have the others refused.
    assert prices == {"XBT/USD": Decimal("54499.0"), "ETH/USD": Decimal("3000.25"), "AAPLx/USD": Decimal("347.48")}
    assert [asked["query"] for asked in kraken.calls("Ticker")] == [{"pair": "XBTUSD,ETHUSD"}, {"pair": "AAPLxUSD", "asset_class": "tokenized_asset"}]


def test_a_market_s_price_is_kept_a_moment_then_read_again() -> None:
    broker, kraken, clock = make(keys=False)

    broker.read_prices(["XBT/USD", "ETH/USD"])
    broker.read_price("XBT/USD")
    clock.now += timedelta(milliseconds=900)
    assert broker.read_prices(["ETH/USD", "XBT/USD"]) == {"ETH/USD": Decimal("3000.25"), "XBT/USD": Decimal("54499.0")}
    assert len(kraken.calls("Ticker")) == 1

    clock.now += timedelta(milliseconds=200)
    broker.read_price("XBT/USD")
    assert [asked["query"] for asked in kraken.calls("Ticker")][1:] == [{"pair": "XBTUSD"}]


def test_an_answer_that_fails_a_reading_is_a_broker_exception_and_no_refusal() -> None:
    broker, kraken, _ = make()

    for answer in (refused("EAPI:Rate limit exceeded"), (429, "slow down"), (502, "Bad Gateway"), (200, "<html>"), (200, {"error": []}), requests.ConnectionError("reset")):
        kraken.private["OpenOrders"] = [answer]
        with pytest.raises(BrokerException) as failure:
            broker.read_open_orders()
        assert not isinstance(failure.value, BrokerRefusalException)


def test_a_simulated_account_runs_on_its_prices_its_fees_and_its_markets() -> None:
    broker, kraken, clock = make(keys=False)
    paper = PaperBroker(source=broker, clock=clock, kind=MarketKind.SPOT, currency_code="USD")

    order = paper.place_order(OrderRequest(symbol="XBT/USD", side=FillSide.BUY, quantity="0.01", client_order_id=NAME))

    assert (paper.get_name(), order.status, order.average_price) == ("kraken_paper", OrderStatus.FILLED, Decimal("54499.0"))
    # Kraken's published first tier, no key being there to read the account's own.
    assert paper.read_fills(NOW)[0].fee == Decimal("54499.0") * Decimal("0.01") * Decimal("0.004")
    assert not paper.read_capabilities().can_short
    assert kraken.posts() == []


# The account


def test_the_balance_is_kraken_s_equivalent_in_the_quote_currency_and_what_is_free_of_it() -> None:
    broker, kraken, _ = make()
    kraken.private["TradeBalance"] = {"eb": "213.8700", "tb": "100.0000"}
    kraken.private["Balance"] = {"ZUSD": "100.0000", "XXBT": "0.0008012100", "XETH": "0.0000000000"}

    balance = broker.read_balance()

    assert (balance.equity, balance.currency_code, balance.available, balance.read_at) == (Decimal("213.8700"), "USD", Decimal("100.0000"), NOW)
    assert balance.data["assets"] == ["ZUSD", "XXBT"]
    assert kraken.posts() == ["TradeBalance", "Balance"]
    # The quote currency, as Kraken names it.
    assert kraken.sent("TradeBalance") == [{"asset": "ZUSD"}]

    kraken.private["TradeBalance"] = {}
    with pytest.raises(BrokerException, match="no balance"):
        broker.read_balance()


def test_what_it_holds_is_read_as_long_positions_against_the_quote_currency() -> None:
    broker, kraken, _ = make()
    kraken.private["Balance"] = {
        "ZUSD": "1500.0000", "ZEUR": "20.0000", "XXBT": "0.0105000000", "XXDG": "250.00000000", "XETH": "0.0000000000", "XBT.F": "0.5000000000",
        "ETH2.S": "1.2000000000", "KFEE": "12.00", "SOL": "3.5000000000", "USDT": "40.00000000", "AAPLx": "2.00", "NEWCOIN": "7",
    }

    positions = {position.symbol: position for position in broker.read_positions()}

    # Left out: the dollars and the euros, cash; what is held of nothing (XETH); what no market trades against the
    # dollar — what earns or is staked, listed under a name of its own, among it.
    assert sorted(positions) == ["AAPLx/USD", "SOL/USD", "USDT/USD", "XBT/USD", "XDG/USD"]
    bitcoin = positions["XBT/USD"]
    assert (bitcoin.side, bitcoin.quantity, bitcoin.currency_code, bitcoin.entry_price, bitcoin.mark_price) == (PositionSide.LONG, Decimal("0.0105"), "USD", None, None)
    assert bitcoin.data == {"assets": {"XXBT": "0.0105000000"}}
    assert (positions["XDG/USD"].quantity, positions["SOL/USD"].quantity, positions["AAPLx/USD"].signed_quantity()) == (Decimal("250"), Decimal("3.5"), Decimal("2"))
    # Each named as `read_markets()` names its market.
    assert set(positions) - {"SOL/USD"} <= {listed.symbol for listed in broker.read_markets()}
    assert [(asked["method"], asked["path"]) for asked in kraken.asked] == [
        ("POST", "/0/private/Balance"), ("GET", "/0/public/Assets"), ("GET", "/0/public/AssetPairs"), ("GET", "/0/public/AssetPairs"),
    ]
    assert kraken.sent("Balance") == [{}]


def test_what_counts_as_cash_and_what_holdings_are_counted_against_are_the_account_s_to_say() -> None:
    broker, kraken, _ = make(quote_currency="EUR")
    kraken.private["Balance"] = {"ZUSD": "1500.0000", "ZEUR": "20.0000", "XXBT": "0.0105000000", "XXDG": "250.00000000"}

    [bitcoin] = broker.read_positions()

    # Against the euro: its one market there; the dollars are cash still.
    assert (bitcoin.symbol, bitcoin.quantity, bitcoin.currency_code) == ("XBT/EUR", Decimal("0.0105"), "EUR")

    stable, asked, _ = make(cash_currencies=("EUR", "USDT"))
    asked.private["Balance"] = {"ZUSD": "1500.0000", "USDT": "40.00000000", "XXBT": "0.0105000000"}
    assert [position.symbol for position in stable.read_positions()] == ["XBT/USD"]


def test_its_fills_are_read_page_after_page_oldest_first_on_the_markets_as_they_are_named() -> None:
    broker, kraken, _ = make()
    first = {f"T{index}": trade(1764950400.5 + index, "buy") for index in range(50)}
    kraken.private["TradesHistory"] = [
        {"count": 51, "trades": first},
        {"count": 51, "trades": {"OLD": trade(1764900000.0, "sell", pair="XXBTZEUR", ordertxid="O2")}},
    ]

    fills = broker.read_fills(datetime(2025, 12, 1, tzinfo=UTC))

    assert len(fills) == 51
    oldest, next_one = fills[0], fills[1]
    assert (oldest.external_id, oldest.order_id, oldest.client_order_id, oldest.symbol, oldest.side) == ("OLD", "O2", None, "XBT/EUR", FillSide.SELL)
    assert (oldest.quantity, oldest.price, oldest.fee, oldest.fee_currency_code, oldest.realized_pnl) == (Decimal("0.0003"), Decimal("50000.0"), Decimal("0.06"), "EUR", None)
    assert (next_one.external_id, next_one.symbol, next_one.side, next_one.fee_currency_code) == ("T0", "XBT/USD", FillSide.BUY, "USD")
    assert next_one.date_executed == datetime(2025, 12, 5, 16, 0, 0, 500000, tzinfo=UTC)
    # Kraken counts from after `start`: asked a second before.
    assert kraken.sent("TradesHistory") == [{"start": "1764547199", "ofs": "0"}, {"start": "1764547199", "ofs": "50"}]
    assert [asked["method"] for asked in kraken.calls("TradesHistory")] == ["POST", "POST"]


def test_its_fills_are_those_executed_between_the_two_moments_asked() -> None:
    broker, kraken, _ = make()
    kraken.private["TradesHistory"] = {"count": 3, "trades": {
        "BEFORE": trade(1764950400.5, "buy"), "WITHIN": trade(1764950401.5, "buy", cl_ord_id=DASHED), "AFTER": trade(1764950402.5, "buy"),
    }}

    fills = broker.read_fills(datetime.fromtimestamp(1764950400.7, UTC), datetime.fromtimestamp(1764950402.2, UTC))

    # Named after its order where Kraken says it.
    assert [(fill.external_id, fill.client_order_id) for fill in fills] == [("WITHIN", NAME)]
    assert kraken.sent("TradesHistory") == [{"start": "1764950399", "end": "1764950403", "ofs": "0"}]


def test_its_fees_are_the_account_s_tier_in_percent_kept_an_hour() -> None:
    broker, kraken, clock = make()
    schedule = {"minfee": "0.1000", "maxfee": "0.2600", "nextfee": None, "nextvolume": None, "tiervolume": "0.0000"}
    kraken.private["TradeVolume"] = {
        "currency": "ZUSD", "volume": "1200.0000", "fees": {"XXBTZUSD": {"fee": "0.2600", **schedule}}, "fees_maker": {"XXBTZUSD": {"fee": "0.1600", **schedule}},
    }

    fees = broker.read_fees(MarketKind.STOCK)

    assert (fees.maker_rate, fees.taker_rate, fees.currency_code) == (Decimal("0.0016"), Decimal("0.0026"), "USD")
    assert kraken.sent("TradeVolume") == [{"pair": "XBTUSD"}]
    clock.now += timedelta(minutes=59)
    assert broker.read_fees(MarketKind.SPOT).taker_rate == Decimal("0.0026")
    assert len(kraken.calls("TradeVolume")) == 1
    clock.now += timedelta(minutes=2)
    # Its API saying none for the pair: the published ones.
    kraken.private["TradeVolume"] = {"currency": "ZUSD", "volume": "0.0000", "fees": None, "fees_maker": None}
    assert broker.read_fees(MarketKind.SPOT).taker_rate == Decimal("0.004")
    assert len(kraken.calls("TradeVolume")) == 2


def test_without_a_key_its_fees_are_kraken_s_published_first_tier_and_it_sells_no_perpetual() -> None:
    broker, kraken, _ = make(keys=False)

    published = broker.read_fees(MarketKind.SPOT)

    assert (published.maker_rate, published.taker_rate, published.currency_code) == (Decimal("0.0025"), Decimal("0.004"), "USD")
    assert kraken.asked == []
    with pytest.raises(BrokerException):
        broker.read_fees(MarketKind.PERPETUAL)


def test_it_sells_nothing_short_and_holds_one_position_a_market() -> None:
    capabilities = make(keys=False)[0].read_capabilities()

    assert (capabilities.can_short, capabilities.position_modes, capabilities.max_leverage, capabilities.margin_modes) == (False, [PositionMode.NET], 1, [MarginMode.CASH])
    assert {OrderType.MARKET, OrderType.STOP_MARKET, OrderType.TAKE_PROFIT_MARKET} <= set(capabilities.order_types)


# Orders


def test_an_order_at_the_market_is_named_and_read_back_before_it_is_answered() -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {TXID: bought()}

    order = broker.place_order(market(FillSide.BUY, "0.001", expires_at=NOW + timedelta(seconds=15, milliseconds=900)))

    # Its fee in the quote currency, its name the sender's, its deadline the request's — to the second before.
    assert kraken.sent("AddOrder") == [{
        "ordertype": "market", "type": "buy", "volume": "0.001", "pair": "XBTUSD", "oflags": "fciq", "cl_ord_id": NAME, "deadline": "2026-12-23T12:00:15Z",
    }]
    assert kraken.sent("QueryOrders") == [{"txid": TXID}]
    assert kraken.posts() == ["AddOrder", "QueryOrders"]
    assert [asked["url"] for asked in kraken.asked[-2:]] == ["https://api.kraken.com/0/private/AddOrder", "https://api.kraken.com/0/private/QueryOrders"]
    assert (order.status, order.quantity, order.filled_quantity, order.average_price, order.reason) == (OrderStatus.FILLED, Decimal("0.001"), Decimal("0.001"), Decimal("54500.0"), None)
    assert (order.external_id, order.client_order_id, order.symbol, order.side, order.type, order.trigger_price) == (TXID, NAME, "XBT/USD", FillSide.BUY, OrderType.MARKET, None)
    assert order.date_updated == datetime.fromtimestamp(NOW_S - 0.5, UTC)


def test_a_sale_asked_only_to_reduce_is_a_plain_sale() -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {TXID: bought(descr={"type": "sell", "ordertype": "market", "price": "0"})}

    order = broker.place_order(market(FillSide.SELL, "0.001", reduce_only=True))

    # No such flag on spot, nothing lent, and no deadline where the request has no expiry.
    assert kraken.sent("AddOrder") == [{"ordertype": "market", "type": "sell", "volume": "0.001", "pair": "XBTUSD", "oflags": "fciq", "cl_ord_id": NAME}]
    # A sale there can only sell what is held.
    assert (order.status, order.side, order.reduce_only) == (OrderStatus.FILLED, FillSide.SELL, True)


def test_an_order_on_a_tokenised_share_is_asked_by_its_class() -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {TXID: bought(descr={"pair": "AAPLxUSD", "type": "buy", "ordertype": "market"}, vol="1.50", vol_exec="1.50", price="347.50")}

    order = broker.place_order(market(FillSide.BUY, "1.5", symbol="AAPLx/USD", kind=MarketKind.STOCK))

    assert kraken.sent("AddOrder") == [{"ordertype": "market", "type": "buy", "volume": "1.5", "pair": "AAPLxUSD", "asset_class": "tokenized_asset", "oflags": "fciq", "cl_ord_id": NAME}]
    assert (order.symbol, order.status, order.filled_quantity) == ("AAPLx/USD", OrderStatus.FILLED, Decimal("1.5"))


@pytest.mark.parametrize(
    ("said", "status", "filled", "average", "reason"),
    [
        # Ended with less than it asked: what Kraken says was executed, and no more.
        ({"status": "canceled", "vol_exec": "0.00040000", "price": "54510.0", "reason": None}, OrderStatus.CANCELLED, "0.0004", "54510.0", "not filled whole"),
        ({"status": "closed", "vol_exec": "0.00040000", "price": "54510.0"}, OrderStatus.CANCELLED, "0.0004", "54510.0", "not filled whole"),
        ({"status": "canceled", "vol_exec": "0.00000000", "price": "0.00000", "reason": "Out of funds"}, OrderStatus.CANCELLED, "0", None, "Out of funds"),
        # Not settled yet: still there.
        ({"status": "pending", "vol_exec": "0.00000000", "price": "0.00000", "closetm": None}, OrderStatus.OPEN, "0", None, None),
        ({"status": "open", "vol_exec": "0.00040000", "price": "54510.0", "closetm": None}, OrderStatus.OPEN, "0.0004", "54510.0", None),
    ],
)
def test_an_order_at_the_market_comes_back_as_kraken_holds_it(said: dict, status: OrderStatus, filled: str, average: str | None, reason: str | None) -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {TXID: bought(**said)}

    order = broker.place_order(market(FillSide.BUY, "0.001"))

    assert (order.status, order.filled_quantity, order.average_price, order.reason) == (status, Decimal(filled), None if average is None else Decimal(average), reason)


def test_an_order_taken_and_not_shown_yet_is_open_under_kraken_s_id() -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {}

    order = broker.place_order(market(FillSide.SELL, "0.001", reduce_only=True))

    assert (order.status, order.external_id, order.client_order_id, order.filled_quantity, order.average_price) == (OrderStatus.OPEN, TXID, NAME, Decimal("0"), None)
    assert (order.symbol, order.side, order.quantity, order.reduce_only, order.date_updated) == ("XBT/USD", FillSide.SELL, Decimal("0.001"), True, NOW)


@pytest.mark.parametrize("answer", [refused("EAPI:Rate limit exceeded"), (502, "Bad Gateway"), requests.Timeout("too long"), {TXID: {"status": "closed"}}])
def test_an_order_taken_that_cannot_be_read_back_is_no_refusal_it_is_there(answer: Any) -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = [answer]

    with pytest.raises(BrokerException) as failure:
        broker.place_order(market(FillSide.BUY, "0.001"))

    assert not isinstance(failure.value, BrokerRefusalException)
    assert TXID in str(failure.value)


def test_a_stop_is_kraken_s_stop_loss_its_trigger_on_the_market_s_tick() -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {TXID: held("open", {"price": "95000.1"})}

    order = broker.place_order(trigger(OrderType.STOP_MARKET, "0.01", "95000.123", expires_at=NOW + timedelta(seconds=15)))

    assert kraken.sent("AddOrder") == [{
        "ordertype": "stop-loss", "type": "sell", "volume": "0.01", "pair": "XBTUSD", "price": "95000.1", "oflags": "fciq", "cl_ord_id": NAME,
        "deadline": "2026-12-23T12:00:15Z",
    }]
    assert (order.status, order.type, order.trigger_price, order.filled_quantity, order.reduce_only) == (OrderStatus.OPEN, OrderType.STOP_MARKET, Decimal("95000.1"), Decimal("0"), True)
    assert (order.external_id, order.client_order_id) == (TXID, NAME)


def test_a_target_is_kraken_s_take_profit() -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {TXID: held("open", {"pair": "ETHUSD", "ordertype": "take-profit", "price": "4000.01"}, vol="1.50000000")}

    order = broker.place_order(trigger(OrderType.TAKE_PROFIT_MARKET, "1.5", "4000.006", symbol="ETH/USD"))

    assert kraken.sent("AddOrder") == [{"ordertype": "take-profit", "type": "sell", "volume": "1.5", "pair": "ETHUSD", "price": "4000.01", "oflags": "fciq", "cl_ord_id": NAME}]
    assert (order.symbol, order.type, order.trigger_price, order.status) == ("ETH/USD", OrderType.TAKE_PROFIT_MARKET, Decimal("4000.01"), OrderStatus.OPEN)


def test_a_deadline_is_no_further_ahead_than_kraken_takes_one() -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {TXID: bought()}

    broker.place_order(market(FillSide.BUY, "0.001", expires_at=NOW + timedelta(minutes=5)))

    # A minute at most: refused sooner than asked, never later.
    assert kraken.sent("AddOrder")[0]["deadline"] == "2026-12-23T12:01:00Z"


def test_a_request_past_its_deadline_is_refused_as_expired_before_anything_is_sent() -> None:
    broker, kraken, _ = make()

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.place_order(market(FillSide.BUY, "0.001", expires_at=NOW))

    assert refusal.value.kind is RefusalKind.EXPIRED
    assert kraken.sent("AddOrder") == []


@pytest.mark.parametrize(
    "request_of",
    [
        lambda: market(FillSide.BUY, "0.001", kind=MarketKind.PERPETUAL),
        lambda: market(FillSide.SELL, "0.001", position_side=PositionSide.SHORT),
        lambda: market(FillSide.BUY, "0.001", position_side=PositionSide.SHORT, reduce_only=True),
        # Buying back only: there is no short there to buy back.
        lambda: market(FillSide.BUY, "0.001", reduce_only=True),
        lambda: market(FillSide.BUY, "0.001", type=OrderType.LIMIT),
        lambda: market(FillSide.SELL, "0.001", type=OrderType.STOP_LIMIT, trigger_price="95000"),
        lambda: market(FillSide.BUY, "0.123456789"),
        lambda: market(FillSide.BUY, "1.555", symbol="AAPLx/USD"),
        lambda: market(FillSide.BUY, "1", symbol="NOPE/USD"),
    ],
)
def test_what_its_spot_exchange_cannot_do_is_refused_before_anything_is_sent(request_of: Any) -> None:
    broker, kraken, _ = make()

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.place_order(request_of())

    assert refusal.value.kind is RefusalKind.OTHER
    assert kraken.posts() == []


@pytest.mark.parametrize(
    ("answer", "kind", "words"),
    [
        (refused("EAPI:Rate limit exceeded"), RefusalKind.RATE_LIMITED, "EAPI:Rate limit exceeded"),
        (refused("EOrder:Rate limit exceeded"), RefusalKind.RATE_LIMITED, "EOrder:Rate limit exceeded"),
        (refused("EService: Throttled: 1798027200"), RefusalKind.RATE_LIMITED, "EService: Throttled: 1798027200"),
        ((429, "<html>Too Many Requests</html>"), RefusalKind.RATE_LIMITED, "Rate limited by Kraken."),
        (refused("EAPI:Rate limit exceeded", status=429), RefusalKind.RATE_LIMITED, "EAPI:Rate limit exceeded"),
        (refused("EOrder:Insufficient funds"), RefusalKind.OTHER, "EOrder:Insufficient funds"),
        (refused("EGeneral:Invalid arguments:volume minimum not met"), RefusalKind.OTHER, "EGeneral:Invalid arguments:volume minimum not met"),
        (refused("EOrder:Orders limit exceeded"), RefusalKind.OTHER, "EOrder:Orders limit exceeded"),
        (refused("EService:Market in cancel_only mode"), RefusalKind.OTHER, "EService:Market in cancel_only mode"),
        (refused("EAPI:Invalid nonce"), RefusalKind.OTHER, "EAPI:Invalid nonce"),
        # Said of an order being placed, an unknown order is no order gone.
        (refused("EOrder:Unknown order"), RefusalKind.OTHER, "EOrder:Unknown order"),
        ((400, "Bad Request"), RefusalKind.OTHER, "Bad Request"),
    ],
)
def test_an_answer_saying_no_is_a_refusal_in_kraken_s_words(answer: Any, kind: RefusalKind, words: str) -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = [answer]

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.place_order(market(FillSide.BUY, "0.001"))

    assert (refusal.value.kind, str(refusal.value)) == (kind, words)
    # Nothing was placed: nothing is read back.
    assert kraken.posts() == ["AddOrder"]


@pytest.mark.parametrize(
    "answer",
    [
        (502, "Bad Gateway"),
        (200, "<html>"),
        (200, {"error": []}),
        {"descr": {"order": "buy"}},
        requests.ConnectionError("reset"),
        requests.Timeout("too long"),
        # Kraken's own words for not having got to it: « the order may have been placed despite the timeout ».
        refused("EService:Deadline elapsed"),
        refused("EService:Unavailable"),
        refused("EService:Busy"),
        refused("EGeneral:Internal error"),
        refused("EService:Unavailable", status=503),
    ],
)
def test_no_answer_that_can_be_read_is_no_refusal_the_order_may_be_there(answer: Any) -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = [answer]

    with pytest.raises(BrokerException) as failure:
        broker.place_order(market(FillSide.BUY, "0.001"))

    assert not isinstance(failure.value, BrokerRefusalException)


def test_a_warning_beside_what_was_done_is_no_refusal() -> None:
    broker, kraken, _ = make()
    kraken.private["AddOrder"] = (200, {"error": ["WOrder:Something to know"], "result": taken()})
    kraken.private["QueryOrders"] = {TXID: bought()}

    assert broker.place_order(market(FillSide.BUY, "0.001")).status is OrderStatus.FILLED


def test_an_order_is_taken_off_by_kraken_s_id_once_known_by_its_name_else() -> None:
    broker, kraken, _ = make()
    kraken.private["CancelOrder"] = [{"count": 1}, {"count": 1}, {"count": 0, "pending": True}]

    broker.cancel_order("XBT/USD", client_order_id=NAME, external_id=TXID)
    broker.cancel_order("XBT/USD", client_order_id=NAME)
    # Being taken off: done, as far as Kraken says.
    broker.cancel_order("XBT/USD", external_id=TXID)

    assert kraken.sent("CancelOrder") == [{"txid": TXID}, {"cl_ord_id": NAME}, {"txid": TXID}]
    assert [(asked["method"], asked["path"]) for asked in kraken.asked] == [("POST", "/0/private/CancelOrder")] * 3
    with pytest.raises(BrokerRefusalException):
        broker.cancel_order("XBT/USD")
    assert len(kraken.asked) == 3


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (refused("EOrder:Unknown order"), RefusalKind.GONE),
        # Nothing taken off: none rests under that name.
        ({"count": 0}, RefusalKind.GONE),
        (refused("EOrder:Rate limit exceeded"), RefusalKind.RATE_LIMITED),
        (refused("EGeneral:Permission denied"), RefusalKind.OTHER),
    ],
)
def test_an_order_that_could_not_be_taken_off_is_refused_as_gone_when_it_rests_no_more(answer: Any, kind: RefusalKind) -> None:
    broker, kraken, _ = make()
    kraken.private["CancelOrder"] = [answer]

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.cancel_order("XBT/USD", client_order_id=NAME)

    assert refusal.value.kind is kind


@pytest.mark.parametrize("answer", [(502, "Bad Gateway"), requests.Timeout("too long"), refused("EService:Unavailable"), (200, "<html>")])
def test_no_answer_to_taking_an_order_off_is_no_refusal(answer: Any) -> None:
    broker, kraken, _ = make()
    kraken.private["CancelOrder"] = [answer]

    with pytest.raises(BrokerException) as failure:
        broker.cancel_order("XBT/USD", external_id=TXID)

    assert not isinstance(failure.value, BrokerRefusalException)


# An order replaced


def test_a_resting_order_is_replaced_by_taking_it_off_then_placing_the_new_one_under_its_name() -> None:
    broker, kraken, _ = make()
    kraken.private["CancelOrder"] = {"count": 1}
    kraken.private["AddOrder"] = taken()
    kraken.private["QueryOrders"] = {TXID: held("open", {"price": "96000.0"}, cl_ord_id=OTHER)}

    moved = broker.modify_order("XBT/USD", NAME, trigger(OrderType.STOP_MARKET, "0.01", "96000", name=OTHER, expires_at=NOW + timedelta(seconds=15)))

    assert kraken.posts() == ["CancelOrder", "AddOrder", "QueryOrders"]
    assert kraken.sent("CancelOrder") == [{"cl_ord_id": NAME}]
    assert kraken.sent("AddOrder") == [{
        "ordertype": "stop-loss", "type": "sell", "volume": "0.01", "pair": "XBTUSD", "price": "96000", "oflags": "fciq", "cl_ord_id": OTHER,
        "deadline": "2026-12-23T12:00:15Z",
    }]
    assert (moved.status, moved.external_id, moved.client_order_id, moved.trigger_price) == (OrderStatus.OPEN, TXID, OTHER, Decimal("96000.0"))


@pytest.mark.parametrize("answer", [refused("EOrder:Insufficient funds"), refused("EOrder:Rate limit exceeded"), (400, "Bad Request")])
def test_the_new_one_refused_once_the_old_one_is_off_is_a_refusal_saying_it_gone(answer: Any) -> None:
    broker, kraken, _ = make()
    kraken.private["CancelOrder"] = {"count": 1}
    kraken.private["AddOrder"] = [answer]

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.modify_order("XBT/USD", NAME, trigger(OrderType.STOP_MARKET, "0.01", "96000", name=OTHER))

    # In Kraken's words, whatever they were: the old one rests no more, and is to be read back.
    assert refusal.value.kind is RefusalKind.GONE
    assert str(refusal.value).startswith(answer[1] if isinstance(answer[1], str) else answer[1]["error"][0])
    assert kraken.posts() == ["CancelOrder", "AddOrder"]


@pytest.mark.parametrize(
    ("answer", "kind"),
    [(refused("EOrder:Unknown order"), RefusalKind.GONE), ({"count": 0}, RefusalKind.GONE), (refused("EOrder:Rate limit exceeded"), RefusalKind.RATE_LIMITED)],
)
def test_an_order_that_could_not_be_taken_off_is_not_replaced(answer: Any, kind: RefusalKind) -> None:
    broker, kraken, _ = make()
    kraken.private["CancelOrder"] = [answer]

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.modify_order("XBT/USD", NAME, trigger(OrderType.STOP_MARKET, "0.01", "96000", name=OTHER))

    assert refusal.value.kind is kind
    assert kraken.posts() == ["CancelOrder"]


def test_a_replacement_refused_for_what_it_asks_leaves_the_old_one_resting() -> None:
    broker, kraken, _ = make()

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.modify_order("XBT/USD", NAME, trigger(OrderType.STOP_MARKET, "0.123456789", "96000", name=OTHER))

    assert refusal.value.kind is RefusalKind.OTHER
    assert kraken.posts() == []


def test_no_answer_while_replacing_is_no_refusal() -> None:
    broker, kraken, _ = make()
    request = trigger(OrderType.STOP_MARKET, "0.01", "96000", name=OTHER)

    # To taking the old one off: the new one is not sent.
    kraken.private["CancelOrder"] = [requests.Timeout("too long")]
    with pytest.raises(BrokerException) as failure:
        broker.modify_order("XBT/USD", NAME, request)
    assert not isinstance(failure.value, BrokerRefusalException)
    assert kraken.posts() == ["CancelOrder"]

    # To placing the new one: it may be there.
    kraken.private["CancelOrder"] = [{"count": 1}]
    kraken.private["AddOrder"] = [(502, "Bad Gateway")]
    with pytest.raises(BrokerException) as failure:
        broker.modify_order("XBT/USD", NAME, request)
    assert not isinstance(failure.value, BrokerRefusalException)
    assert kraken.posts() == ["CancelOrder", "CancelOrder", "AddOrder"]


# An order read back


def test_an_order_kraken_never_heard_of_is_none() -> None:
    broker, kraken, _ = make()
    kraken.private["OpenOrders"] = {"open": {}}
    kraken.private["ClosedOrders"] = {"closed": {}, "count": 0}

    assert broker.read_order("XBT/USD", NAME) is None
    assert kraken.posts() == ["OpenOrders", "ClosedOrders"]
    assert (kraken.sent("OpenOrders"), kraken.sent("ClosedOrders")) == ([{"cl_ord_id": NAME}], [{"cl_ord_id": NAME}])


def test_an_order_of_another_name_is_never_taken_for_the_one_asked() -> None:
    broker, kraken, _ = make()
    kraken.private["OpenOrders"] = {"open": {TXID: held("open", cl_ord_id=OTHER), "OB5VMB-B4U2U-DK2WRW": held("open", cl_ord_id=None)}}
    kraken.private["ClosedOrders"] = {"closed": {"O37652-RJWRT-IMO74O": held("closed", cl_ord_id="arb-20240509-00010")}, "count": 1}

    assert broker.read_order("XBT/USD", NAME) is None


def test_a_stop_resting_is_open_under_its_name_and_kraken_s_id() -> None:
    broker, kraken, _ = make()
    kraken.private["OpenOrders"] = {"open": {TXID: held("open")}}

    order = broker.read_order("XBT/USD", NAME)

    assert (order.status, order.type, order.trigger_price, order.quantity, order.filled_quantity, order.average_price) == (
        OrderStatus.OPEN, OrderType.STOP_MARKET, Decimal("95000.0"), Decimal("0.01"), Decimal("0"), None,
    )
    # Kraken wrote its name with a UUID's dashes: it is the sender's all the same.
    assert (order.external_id, order.client_order_id, order.symbol, order.side, order.reduce_only) == (TXID, NAME, "XBT/USD", FillSide.SELL, True)
    assert order.date_updated == datetime.fromtimestamp(NOW_S - 60.25, UTC)
    assert kraken.posts() == ["OpenOrders"]


@pytest.mark.parametrize(
    ("said", "status", "filled", "average", "reason"),
    [
        # Set off and filled whole: Kraken's own executed volume and average price.
        ({"status": "closed", "vol_exec": "0.01000000", "price": "94990.0", "misc": "stopped"}, OrderStatus.FILLED, "0.01", "94990.0", None),
        # Set off for more than the account still held: ended with what it traded.
        ({"status": "canceled", "vol_exec": "0.00400000", "price": "94990.0", "reason": "Out of funds"}, OrderStatus.CANCELLED, "0.004", "94990.0", "Out of funds"),
        ({"status": "closed", "vol_exec": "0.00400000", "price": "94990.0"}, OrderStatus.CANCELLED, "0.004", "94990.0", "not filled whole"),
        ({"status": "canceled", "reason": "User requested"}, OrderStatus.CANCELLED, "0", None, "User requested"),
        ({"status": "expired"}, OrderStatus.CANCELLED, "0", None, "not filled whole"),
    ],
)
def test_an_order_ended_says_what_it_traded_by_kraken_s_own_count(said: dict, status: OrderStatus, filled: str, average: str | None, reason: str | None) -> None:
    broker, kraken, _ = make()
    kraken.private["OpenOrders"] = {"open": {}}
    kraken.private["ClosedOrders"] = {"closed": {TXID: held(**{"closetm": NOW_S - 5.5, **said})}, "count": 1}

    order = broker.read_order("XBT/USD", NAME)

    assert (order.status, order.filled_quantity, order.average_price, order.reason) == (status, Decimal(filled), None if average is None else Decimal(average), reason)
    assert (order.external_id, order.client_order_id, order.date_updated) == (TXID, NAME, datetime.fromtimestamp(NOW_S - 5.5, UTC))


@pytest.mark.parametrize(("said", "filled"), [({"status": "pending"}, "0"), ({"status": "open", "vol_exec": "0.00400000", "price": "94990.0"}, "0.004")])
def test_an_order_not_ended_is_open_with_what_was_filled_of_it_so_far(said: dict, filled: str) -> None:
    broker, kraken, _ = make()
    kraken.private["OpenOrders"] = {"open": {TXID: held(**said)}}

    order = broker.read_order("XBT/USD", NAME)

    assert (order.status, order.filled_quantity, order.reason) == (OrderStatus.OPEN, Decimal(filled), None)


def test_of_two_orders_under_one_name_the_latest_is_read() -> None:
    broker, kraken, _ = make()
    kraken.private["OpenOrders"] = {"open": {}}
    kraken.private["ClosedOrders"] = {"closed": {
        "OFIRST-AAAAA-AAAAAA": held("canceled", closetm=NOW_S - 50.0, reason="User requested"),
        "OLATER-BBBBB-BBBBBB": held("closed", closetm=NOW_S - 5.0, vol_exec="0.01000000", price="94990.0"),
    }, "count": 2}

    assert (broker.read_order("XBT/USD", NAME).external_id, broker.read_order("XBT/USD", NAME).status) == ("OLATER-BBBBB-BBBBBB", OrderStatus.FILLED)


@pytest.mark.parametrize("said", [{"status": "somewhere"}, {"vol": None}, {"vol_exec": 0.004}, {"descr": {"type": None, "pair": None, "ordertype": None}, "status": None}])
def test_an_order_that_cannot_be_read_is_a_broker_exception(said: dict) -> None:
    broker, kraken, _ = make()
    kraken.private["OpenOrders"] = {"open": {TXID: held(**{"status": "open", **said})}}

    with pytest.raises(BrokerException) as failure:
        broker.read_order("XBT/USD", NAME)

    assert not isinstance(failure.value, BrokerRefusalException)


def test_every_order_resting_is_read_whoever_placed_it() -> None:
    broker, kraken, _ = make()
    kraken.private["OpenOrders"] = {"open": {
        TXID: held("open"),
        "OB5VMB-B4U2U-DK2WRW": held("open", {"pair": "XBTEUR", "type": "buy", "ordertype": "limit", "price": "14500.0"}, cl_ord_id=None, vol="0.27500000"),
        "OTARGT-AAAAA-BBBBBB": held("open", {"pair": "ETHUSD", "ordertype": "take-profit", "price": "4000.00"}, cl_ord_id=OTHER, vol="1.50000000"),
        "OTRAIL-AAAAA-BBBBBB": held("open", {"ordertype": "trailing-stop", "price": "+500.0"}, cl_ord_id="by-hand-0001", stopprice="94000.0"),
    }}

    ours, by_hand, target, trailing = broker.read_open_orders()

    assert kraken.sent("OpenOrders") == [{}]
    assert (ours.client_order_id, ours.external_id, ours.type, ours.status, ours.trigger_price) == (NAME, TXID, OrderType.STOP_MARKET, OrderStatus.OPEN, Decimal("95000.0"))
    assert (by_hand.client_order_id, by_hand.symbol, by_hand.type, by_hand.side, by_hand.trigger_price, by_hand.reduce_only) == (None, "XBT/EUR", OrderType.LIMIT, FillSide.BUY, None, False)
    assert (target.client_order_id, target.symbol, target.type, target.trigger_price, target.quantity) == (OTHER, "ETH/USD", OrderType.TAKE_PROFIT_MARKET, Decimal("4000.00"), Decimal("1.5"))
    # A name that is no UUID is left as it is; a price told from another is not one, the stop it stands at is.
    assert (trailing.client_order_id, trailing.type, trailing.trigger_price) == ("by-hand-0001", OrderType.STOP_MARKET, Decimal("94000.0"))


# What its words mean


@pytest.mark.parametrize(
    ("said", "name"),
    [(DASHED, NAME), (NAME, NAME), (NAME.upper(), NAME), ("arb-20240509-00010", "arb-20240509-00010"), (None, None), ("", None)],
)
def test_an_order_s_name_is_its_sender_s_whatever_dashes_kraken_writes_it_with(said: str | None, name: str | None) -> None:
    assert kraken_client_order_id(said) == name


@pytest.mark.parametrize(
    ("price", "tick", "taken_as"),
    [("95000.123", "0.1", "95000.1"), ("95000.15", "0.1", "95000.2"), ("4000.006", "0.01", "4000.01"), ("0.12345678", "0.0000001", "0.1234568"), ("95000", "0.1", "95000"), ("12.3", None, "12.3")],
)
def test_a_price_is_put_on_its_market_s_tick(price: str, tick: str | None, taken_as: str) -> None:
    assert kraken_price(Decimal(price), None if tick is None else Decimal(tick)) == Decimal(taken_as)


@pytest.mark.parametrize(
    ("errors", "names_an_order", "kind"),
    [
        (["EOrder:Unknown order"], True, RefusalKind.GONE),
        (["EOrder:Unknown order"], False, RefusalKind.OTHER),
        (["EGeneral:Temporary lockout"], False, RefusalKind.RATE_LIMITED),
        (["EOrder:Domain rate limit exceeded"], True, RefusalKind.RATE_LIMITED),
        (["EService:Market in post_only mode"], False, RefusalKind.OTHER),
        (["EOrder:Insufficient funds", "EService:Unavailable"], False, None),
        (["EService:Deadline elapsed"], True, None),
        (["EGeneral:Internal error:5"], False, None),
    ],
)
def test_kraken_s_words_say_a_refusal_s_kind_or_that_it_is_none(errors: list[str], names_an_order: bool, kind: RefusalKind | None) -> None:
    assert kraken_refusal_kind(errors, names_an_order) is kind
