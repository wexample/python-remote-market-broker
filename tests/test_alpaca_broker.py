"""The Alpaca account against an Alpaca that answers from a script: what it asks, and what it
makes of each answer. The answers have the shape of those Alpaca's reference gives."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

import pytest
import requests

from wexample_remote_market_broker import (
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
    PositionSide,
    RefusalKind,
)
from wexample_remote_market_broker.classes.alpaca_broker import AlpacaBroker
from wexample_remote_market_broker.helper.alpaca import (
    alpaca_instant,
    alpaca_moment,
    alpaca_price,
    alpaca_time_in_force,
)

KEY_ID = "key-id-of-a-test"
SECRET = "secret-of-a-test"
PAPER = "https://paper-api.alpaca.markets"
DATA = "https://data.alpaca.markets"
NAME = "0123456789abcdef0123456789abcdef"
OTHER = "fedcba9876543210fedcba9876543210"
ORDER_ID = "7b08df51-c1ac-453c-99f9-323a5f075f0d"
NEW_ID = "38e482f3-79a8-4f75-a057-f07a1ec6a397"
NOW = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)
BY_NAME = "/v2/orders:by_client_order_id"
UNKNOWN = (404, {"code": 40410000, "message": f"order not found for {NAME}"})


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Each(list):
    """Answers given each in turn — where a plain list is one answer, a body."""


class Alpaca:
    """What a test's Alpaca answers, by method and path: `Each`, each in turn; anything else, always."""

    def __init__(self) -> None:
        self.asked: list[dict[str, Any]] = []
        self.answers: dict[tuple[str, str], Any] = {}

    def __call__(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        address = urlsplit(url)
        request = {"method": method, "url": url, "host": f"{address.scheme}://{address.netloc}", "path": address.path, **kwargs}
        self.asked.append(request)
        said = self.answers[(method, address.path)]
        if isinstance(said, Each):
            said = said.pop(0)
        if callable(said):
            said = said(request)
        if isinstance(said, Exception):
            raise said
        status, body = said if isinstance(said, tuple) else (200, said)
        response = requests.Response()
        response.status_code = status
        response._content = b"" if body is None else body.encode() if isinstance(body, str) else json.dumps(body).encode()
        return response

    def sent(self, method: str, path: str | None = None) -> list[dict[str, Any]]:
        return [request for request in self.asked if request["method"] == method and path in (None, request["path"])]


def make(**options: Any) -> tuple[AlpacaBroker, Alpaca, Clock]:
    alpaca, clock = Alpaca(), Clock()
    return AlpacaBroker(api_key=KEY_ID, api_secret=SECRET, base_url=PAPER, transport=alpaca, clock=clock, **options), alpaca, clock


def held(**changes: Any) -> dict[str, Any]:
    """An order as Alpaca tells one: a stop resting, unless said otherwise."""
    return {
        "id": ORDER_ID, "client_order_id": NAME, "created_at": "2026-12-21T14:59:58.668464435Z", "updated_at": "2026-12-21T14:59:59.668464435Z",
        "submitted_at": "2026-12-21T14:59:58.577215743Z", "filled_at": None, "expired_at": None, "canceled_at": None, "failed_at": None,
        "replaced_at": None, "replaced_by": None, "replaces": None, "asset_id": "b0b6dd9d-8b9b-48a9-ba46-b9d54906e415", "symbol": "SPY",
        "asset_class": "us_equity", "notional": None, "qty": "10", "filled_qty": "0", "filled_avg_price": None, "order_class": "",
        "order_type": "stop", "type": "stop", "side": "sell", "time_in_force": "gtc", "limit_price": None, "stop_price": "590.5",
        "status": "new", "extended_hours": False, "legs": None, "trail_percent": None, "trail_price": None, "hwm": None, **changes,
    }


def market(side: FillSide, quantity: str, symbol: str = "SPY", **options: Any) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=side, quantity=quantity, kind=MarketKind.STOCK, client_order_id=NAME, **options)


def trigger(kind: OrderType, side: FillSide, quantity: str, price: str, symbol: str = "SPY", name: str | None = NAME, **options: Any) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=side, quantity=quantity, type=kind, trigger_price=price, reduce_only=True, kind=MarketKind.STOCK, client_order_id=name, **options)


def signed(request: dict[str, Any]) -> bool:
    return request["headers"] == {"APCA-API-KEY-ID": KEY_ID, "APCA-API-SECRET-KEY": SECRET}


# What it is


def test_it_is_an_account_orders_are_placed_on_and_read_back() -> None:
    broker, _, _ = make()

    assert isinstance(broker, AbstractOrderGateway) and isinstance(broker, AbstractOrderReader)
    assert (broker.get_name(), broker.get_key(), broker.get_label()) == ("alpaca", "market_broker_alpaca", "Alpaca account")
    # The live account's address unless said, as the PHP adapter's.
    assert AlpacaBroker().base_url == "https://api.alpaca.markets"
    assert KEY_ID not in repr(broker) and SECRET not in repr(broker)


def test_without_its_key_nothing_is_asked() -> None:
    alpaca = Alpaca()
    broker = AlpacaBroker(api_key=KEY_ID, transport=alpaca)

    for call in (
        broker.read_balance,
        broker.read_positions,
        broker.read_markets,
        broker.read_open_orders,
        broker.read_capabilities,
        lambda: broker.read_fills(NOW),
        lambda: broker.read_price("SPY"),
        lambda: broker.read_prices(["SPY"]),
        lambda: broker.read_order("SPY", NAME),
        lambda: broker.place_order(market(FillSide.BUY, "1")),
        lambda: broker.cancel_order("SPY", external_id=ORDER_ID),
        lambda: broker.cancel_order("SPY", client_order_id=NAME),
        lambda: broker.modify_order("SPY", NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "590", name=OTHER)),
    ):
        with pytest.raises(BrokerNotConfiguredException) as failure:
            call()
        assert not isinstance(failure.value, BrokerRefusalException)

    assert alpaca.asked == []
    assert broker.check_status().state.value == "unconfigured"
    # No address is no live address by default.
    with pytest.raises(BrokerNotConfiguredException):
        AlpacaBroker(api_key=KEY_ID, api_secret=SECRET, base_url=None, transport=alpaca).read_balance()
    assert alpaca.asked == []


# The account


def test_the_balance_is_the_account_s_equity_its_cash_available() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", "/v2/account")] = {"equity": "98866.22", "cash": "98000.5", "currency": "USD", "status": "ACTIVE"}

    balance = broker.read_balance()

    assert (balance.equity, balance.available, balance.currency_code, balance.read_at) == (Decimal("98866.22"), Decimal("98000.5"), "USD", NOW)
    [asked] = alpaca.asked
    assert (asked["method"], asked["url"], asked["params"], asked["timeout"]) == ("GET", f"{PAPER}/v2/account", {}, 30)
    assert signed(asked)


def test_what_it_holds_is_read_a_short_one_above_zero() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", "/v2/positions")] = [
        {"symbol": "SPY", "side": "short", "qty": "-3", "avg_entry_price": "600.1", "current_price": "598", "unrealized_pl": "6.3"},
        {"symbol": "TLT", "side": "long", "qty": "1.5", "avg_entry_price": "90", "current_price": None, "unrealized_pl": None},
        {"symbol": "OLD", "side": "long", "qty": "0", "avg_entry_price": "1"},
    ]

    short, long = broker.read_positions()

    assert (short.symbol, short.side, short.quantity, short.signed_quantity(), short.entry_price, short.mark_price, short.unrealized_pnl, short.currency_code, short.leverage) == (
        "SPY", PositionSide.SHORT, Decimal("3"), Decimal("-3"), Decimal("600.1"), Decimal("598"), Decimal("6.3"), "USD", None,
    )
    assert (long.symbol, long.side, long.quantity, long.mark_price) == ("TLT", PositionSide.LONG, Decimal("1.5"), None)
    assert (alpaca.asked[0]["url"], signed(alpaca.asked[0])) == (f"{PAPER}/v2/positions", True)


def test_its_fills_are_read_page_after_page_a_short_sale_a_sale() -> None:
    broker, alpaca, _ = make()

    def fill(index: int, side: str) -> dict[str, Any]:
        return {
            "id": f"20261202150000123::{index:04d}", "activity_type": "FILL", "symbol": "SPY", "side": side, "qty": "1.5", "price": "600.25",
            "transaction_time": "2026-12-02T15:00:00.123456789Z", "order_id": f"o{index}", "type": "fill", "cum_qty": "1.5", "leaves_qty": "0",
        }

    first = [fill(index, "buy") for index in range(100)]
    alpaca.answers[("GET", "/v2/account/activities/FILL")] = Each([first, [fill(100, "sell_short")]])

    fills = broker.read_fills(datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 31, 1, 30, tzinfo=timezone(timedelta(hours=1))))

    assert len(fills) == 101
    first_page, second_page = alpaca.asked
    assert first_page["url"] == f"{PAPER}/v2/account/activities/FILL" and signed(first_page)
    assert first_page["params"] == {"direction": "asc", "page_size": 100, "after": "2026-12-01T00:00:00Z", "until": "2026-12-31T00:30:00Z"}
    assert second_page["params"]["page_token"] == "20261202150000123::0099"
    bought, sold = fills[0], fills[-1]
    assert (bought.external_id, bought.order_id, bought.client_order_id, bought.side, bought.quantity, bought.price) == (
        "20261202150000123::0000", "o0", None, FillSide.BUY, Decimal("1.5"), Decimal("600.25"),
    )
    assert (sold.side, sold.fee, sold.fee_currency_code, sold.order_id) == (FillSide.SELL, Decimal("0"), "USD", "o100")
    assert sold.date_executed == datetime(2026, 12, 2, 15, 0, 0, 123456, tzinfo=UTC)


def test_fills_read_to_the_present_ask_no_end_and_a_page_given_again_is_not_asked_for_ever() -> None:
    broker, alpaca, _ = make()
    page = [
        {"id": f"a{index}", "symbol": "SPY", "side": "buy", "qty": "1", "price": "600", "transaction_time": "2026-12-02T15:00:00Z", "order_id": "o"}
        for index in range(100)
    ]
    alpaca.answers[("GET", "/v2/account/activities/FILL")] = lambda request: page

    fills = broker.read_fills(NOW)

    assert len(fills) == 100 and len({fill.external_id for fill in fills}) == 100
    assert "until" not in alpaca.asked[0]["params"]
    assert len(alpaca.asked) == 2


def test_shares_cost_no_commission_cryptos_the_first_tier() -> None:
    broker, alpaca, _ = make()

    shares, cryptos = broker.read_fees(MarketKind.STOCK), broker.read_fees(MarketKind.SPOT)

    assert (shares.maker_rate, shares.taker_rate, shares.currency_code) == (Decimal("0"), Decimal("0"), "USD")
    assert (cryptos.maker_rate, cryptos.taker_rate, cryptos.currency_code) == (Decimal("0.0015"), Decimal("0.0025"), "USD")
    with pytest.raises(BrokerException):
        broker.read_fees(MarketKind.PERPETUAL)
    assert alpaca.asked == []


def test_what_the_account_may_do_is_what_alpaca_says_of_it_kept_an_hour() -> None:
    broker, alpaca, clock = make()
    alpaca.answers[("GET", "/v2/account")] = {"status": "ACTIVE", "shorting_enabled": True, "multiplier": "4"}

    may = broker.read_capabilities()

    assert (may.can_short, may.max_leverage, may.margin_modes, may.allows_hedging()) == (True, 4, [MarginMode.CROSS], False)
    assert may.order_types == [OrderType.MARKET, OrderType.STOP_MARKET, OrderType.TAKE_PROFIT_MARKET]
    clock.now += timedelta(minutes=59)
    broker.read_capabilities()
    assert len(alpaca.asked) == 1

    # An account lent nothing, not allowed to sell short.
    alpaca.answers[("GET", "/v2/account")] = {"status": "ACTIVE", "shorting_enabled": False, "multiplier": "1"}
    clock.now += timedelta(minutes=2)
    cash = broker.read_capabilities()
    assert (cash.can_short, cash.max_leverage, cash.margin_modes) == (False, 1, [MarginMode.CASH])
    assert len(alpaca.asked) == 2


def test_a_blocked_account_is_down_a_paper_one_said_so() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", "/v2/account")] = Each([
        {"status": "ACTIVE", "account_blocked": True},
        {"status": "ONBOARDING", "account_blocked": False},
        {"status": "ACTIVE", "account_blocked": False},
        {"status": "ACTIVE"},
    ])

    blocked, waiting, paper = broker.check_status(), broker.check_status(), broker.check_status()

    assert (blocked.is_up(), blocked.message) == (False, "Alpaca blocked the account.")
    assert (waiting.is_up(), waiting.message) == (False, "The account is ONBOARDING.")
    assert (paper.is_up(), paper.message) == (True, "A paper account.")
    # Within the time a check is given.
    assert alpaca.asked[0]["timeout"] == 10.0
    live = AlpacaBroker(api_key=KEY_ID, api_secret=SECRET, transport=alpaca)
    assert (live.check_status().message, alpaca.asked[-1]["url"]) == (None, "https://api.alpaca.markets/v2/account")


# Its markets and their prices


def test_its_markets_are_its_tradable_assets_shares_in_fractions_from_a_dollar() -> None:
    broker, alpaca, clock = make()
    alpaca.answers[("GET", "/v2/assets")] = [
        {"symbol": "TLT", "class": "us_equity", "tradable": True, "fractionable": True, "marginable": True},
        {"symbol": "ODD", "class": "us_equity", "tradable": True, "fractionable": False, "marginable": False},
        {"symbol": "NOPE", "class": "us_equity", "tradable": False},
        {"symbol": "BTC/USD", "class": "crypto", "tradable": True, "min_order_size": "0.000021", "min_trade_increment": "0.000000001", "price_increment": "1"},
    ]

    fractions, whole, crypto = broker.read_markets()

    assert (fractions.symbol, fractions.base_asset, fractions.quote_asset, fractions.kind) == ("TLT", "TLT", "USD", MarketKind.STOCK)
    assert (fractions.min_notional, fractions.min_quantity, fractions.quantity_step, fractions.price_step, fractions.max_leverage) == (Decimal("1"), None, Decimal("0.000000001"), None, Decimal("4"))
    assert (whole.symbol, whole.min_notional, whole.min_quantity, whole.quantity_step, whole.max_leverage) == ("ODD", None, Decimal("1"), Decimal("1"), None)
    assert (crypto.symbol, crypto.base_asset, crypto.quote_asset, crypto.kind) == ("BTC/USD", "BTC", "USD", MarketKind.SPOT)
    assert (crypto.min_notional, crypto.min_quantity, crypto.quantity_step, crypto.price_step) == (None, Decimal("0.000021"), Decimal("0.000000001"), Decimal("1"))
    [asked] = alpaca.asked
    assert (asked["url"], asked["params"], signed(asked)) == (f"{PAPER}/v2/assets", {"status": "active"}, True)

    # Listed once, kept an hour: the list is long.
    clock.now += timedelta(minutes=59)
    broker.read_markets()
    assert len(alpaca.asked) == 1
    clock.now += timedelta(minutes=2)
    broker.read_markets()
    assert len(alpaca.asked) == 2


def test_a_price_is_the_last_trade_on_the_market_data_api_read_as_alpaca_wrote_it() -> None:
    broker, alpaca, _ = make()
    # Numbers, not text: read through no float.
    alpaca.answers[("GET", "/v2/stocks/BRK.B/trades/latest")] = '{"symbol": "BRK.B", "trade": {"t": "2026-12-21T14:59:59.906486528Z", "p": 728.21, "s": 100}}'
    alpaca.answers[("GET", "/v1beta3/crypto/us/latest/trades")] = '{"trades": {"BTC/USD": {"p": 46083.123456789012345, "s": 0.01}, "ETH/USD": {"p": 2100}}}'

    assert broker.read_price("BRK.B") == Decimal("728.21")
    assert broker.read_price("BTC/USD") == Decimal("46083.123456789012345")

    share, crypto = alpaca.asked
    assert (share["url"], share["params"], signed(share)) == (f"{DATA}/v2/stocks/BRK.B/trades/latest", {"feed": "iex"}, True)
    assert (crypto["url"], crypto["params"], signed(crypto)) == (f"{DATA}/v1beta3/crypto/us/latest/trades", {"symbols": "BTC/USD"}, True)


def test_a_market_without_a_price_fails_its_reading() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", "/v2/stocks/NOPE/trades/latest")] = {"symbol": "NOPE", "trade": None}
    alpaca.answers[("GET", "/v2/stocks/GONE/trades/latest")] = (404, {"message": "no trade found for GONE"})
    alpaca.answers[("GET", "/v1beta3/crypto/us/latest/trades")] = {"trades": {}}

    for symbol in ("NOPE", "GONE", "DOGE/USD"):
        with pytest.raises(BrokerException) as failure:
            broker.read_price(symbol)
        assert not isinstance(failure.value, BrokerRefusalException)


def test_a_price_is_kept_a_moment_then_read_again() -> None:
    broker, alpaca, clock = make()
    alpaca.answers[("GET", "/v2/stocks/SPY/trades/latest")] = Each(['{"trade": {"p": 600.5}}', '{"trade": {"p": 601.25}}'])

    assert broker.read_price("SPY") == Decimal("600.5")
    clock.now += timedelta(milliseconds=900)
    assert broker.read_price("SPY") == Decimal("600.5")
    assert len(alpaca.asked) == 1

    clock.now += timedelta(milliseconds=200)
    assert broker.read_price("SPY") == Decimal("601.25")


def test_several_markets_prices_are_one_answer_for_the_shares_one_for_the_cryptos() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", "/v2/stocks/trades/latest")] = '{"trades": {"SPY": {"p": 600.5}, "TLT": {"p": 90}}}'
    alpaca.answers[("GET", "/v1beta3/crypto/us/latest/trades")] = '{"trades": {"BTC/USD": {"p": 46083.5}}}'

    prices = broker.read_prices(["SPY", "TLT", "NOPE", "BTC/USD", "DOGE/USD", "SPY"])

    assert prices == {"SPY": Decimal("600.5"), "TLT": Decimal("90"), "BTC/USD": Decimal("46083.5")}
    shares, cryptos = alpaca.asked
    assert (shares["url"], shares["params"], signed(shares)) == (f"{DATA}/v2/stocks/trades/latest", {"symbols": "SPY,TLT,NOPE", "feed": "iex"}, True)
    assert (cryptos["url"], cryptos["params"]) == (f"{DATA}/v1beta3/crypto/us/latest/trades", {"symbols": "BTC/USD,DOGE/USD"})
    # Read a moment ago: asked again for none of them.
    assert broker.read_price("TLT") == Decimal("90")
    assert broker.read_prices(["SPY", "BTC/USD"]) == {"SPY": Decimal("600.5"), "BTC/USD": Decimal("46083.5")}
    assert len(alpaca.asked) == 2


def test_prices_refused_together_for_one_of_them_are_asked_each_on_its_own() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", "/v2/stocks/trades/latest")] = (400, {"message": "invalid symbol: N0PE"})
    alpaca.answers[("GET", "/v2/stocks/SPY/trades/latest")] = '{"trade": {"p": 600.5}}'
    alpaca.answers[("GET", "/v2/stocks/N0PE/trades/latest")] = (400, {"message": "invalid symbol: N0PE"})

    assert broker.read_prices(["SPY", "N0PE"]) == {"SPY": Decimal("600.5")}

    # Out of reach, it is: one silence is enough.
    alpaca.answers[("GET", "/v2/stocks/trades/latest")] = (503, "Service unavailable")
    with pytest.raises(BrokerException):
        broker.read_prices(["TLT", "ODD"])
    assert [request["path"] for request in alpaca.asked][-1] == "/v2/stocks/trades/latest"


def test_a_paper_account_is_simulated_on_its_prices_its_fees_and_its_markets() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", "/v2/assets")] = [{"symbol": "SPY", "class": "us_equity", "tradable": True, "fractionable": True, "marginable": True}]
    alpaca.answers[("GET", "/v2/stocks/SPY/trades/latest")] = '{"trade": {"p": 600.5}}'
    paper = PaperBroker(source=broker, kind=MarketKind.STOCK, clock=Clock())

    bought = paper.place_order(OrderRequest(symbol="SPY", side=FillSide.BUY, quantity="2", kind=MarketKind.STOCK, client_order_id=NAME))

    assert (paper.get_name(), bought.status, bought.average_price) == ("alpaca_paper", OrderStatus.FILLED, Decimal("600.5"))
    assert alpaca.sent("POST") == []


# Orders


def test_an_order_at_the_market_is_a_market_order_for_the_day_under_its_sender_s_name() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = held(type="market", order_type="market", side="buy", qty="10", stop_price=None, time_in_force="day", status="accepted")

    order = broker.place_order(market(FillSide.BUY, "10.0", expires_at=NOW + timedelta(seconds=15), reduce_only=True))

    [sent] = alpaca.asked
    assert (sent["method"], sent["url"], signed(sent)) == ("POST", f"{PAPER}/v2/orders", True)
    # Neither a deadline nor an order that only reduces is anything Alpaca knows.
    assert sent["json"] == {"symbol": "SPY", "qty": "10", "side": "buy", "type": "market", "time_in_force": "day", "client_order_id": NAME}
    # Accepted, not filled yet — or waiting for the open, the market closed: still there.
    assert (order.status, order.filled_quantity, order.average_price, order.external_id, order.client_order_id) == (OrderStatus.OPEN, Decimal("0"), None, ORDER_ID, NAME)
    assert (order.type, order.side, order.quantity, order.trigger_price, order.reduce_only, order.reason) == (OrderType.MARKET, FillSide.BUY, Decimal("10"), None, False, None)
    assert order.date_updated == datetime(2026, 12, 21, 14, 59, 59, 668464, tzinfo=UTC)


def test_an_order_alpaca_says_filled_is_filled_for_what_it_says_at_the_price_it_says() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = held(type="market", side="sell", stop_price=None, status="filled", filled_qty="10", filled_avg_price="600.123")

    order = broker.place_order(market(FillSide.SELL, "10"))

    assert (order.status, order.filled_quantity, order.average_price, order.reason) == (OrderStatus.FILLED, Decimal("10"), Decimal("600.123"), None)


@pytest.mark.parametrize(
    ("said", "status", "filled", "reason"),
    [
        ({"status": "canceled", "filled_qty": "4", "filled_avg_price": "600.1"}, OrderStatus.CANCELLED, "4", "not filled whole"),
        ({"status": "expired", "filled_qty": "0"}, OrderStatus.CANCELLED, "0", "not filled whole"),
        ({"status": "rejected", "filled_qty": "0"}, OrderStatus.REFUSED, "0", "rejected"),
        ({"status": "partially_filled", "filled_qty": "4", "filled_avg_price": "600.1"}, OrderStatus.OPEN, "4", None),
        ({"status": "pending_new", "filled_qty": "0"}, OrderStatus.OPEN, "0", None),
    ],
)
def test_an_order_ended_with_less_than_it_asked_is_said_not_filled_whole(said: dict, status: OrderStatus, filled: str, reason: str | None) -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = held(type="market", stop_price=None, **said)

    order = broker.place_order(market(FillSide.SELL, "10"))

    assert (order.status, order.filled_quantity, order.reason) == (status, Decimal(filled), reason)


def test_a_stop_is_a_stop_order_resting_until_taken_off_at_a_price_alpaca_takes() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = held(stop_price="590.12")

    order = broker.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "10", "590.1249"))

    # Two decimals from a dollar up: any other, Alpaca refuses.
    assert alpaca.asked[0]["json"] == {"symbol": "SPY", "qty": "10", "side": "sell", "type": "stop", "time_in_force": "gtc", "stop_price": "590.12", "client_order_id": NAME}
    assert (order.status, order.type, order.trigger_price, order.external_id, order.filled_quantity) == (OrderStatus.OPEN, OrderType.STOP_MARKET, Decimal("590.12"), ORDER_ID, Decimal("0"))


def test_a_target_is_a_limit_order_at_its_trigger_alpaca_having_no_order_set_off_by_a_price_touched() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = held(type="limit", order_type="limit", side="buy", limit_price="0.1235", stop_price=None)

    order = broker.place_order(trigger(OrderType.TAKE_PROFIT_MARKET, FillSide.BUY, "200", "0.12346", symbol="PENNY"))

    # Four decimals under a dollar.
    assert alpaca.asked[0]["json"] == {"symbol": "PENNY", "qty": "200", "side": "buy", "type": "limit", "time_in_force": "gtc", "limit_price": "0.1235", "client_order_id": NAME}
    assert (order.status, order.type, order.trigger_price, order.side) == (OrderStatus.OPEN, OrderType.TAKE_PROFIT_MARKET, Decimal("0.1235"), FillSide.BUY)


def test_a_fraction_of_a_share_waits_for_the_day_only_a_crypto_until_taken_off() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = lambda request: held(qty=request["json"]["qty"], symbol=request["json"]["symbol"])

    broker.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.142857143", "590"))
    broker.place_order(market(FillSide.BUY, "0.5"))
    broker.place_order(market(FillSide.BUY, "0.0001", symbol="BTC/USD"))
    broker.place_order(trigger(OrderType.TAKE_PROFIT_MARKET, FillSide.SELL, "0.0001", "99999.123456", symbol="BTC/USD", name=None))

    fraction, at_market, crypto, crypto_target = (request["json"] for request in alpaca.asked)
    assert (fraction["qty"], fraction["type"], fraction["time_in_force"]) == ("0.142857143", "stop", "day")
    assert (at_market["qty"], at_market["time_in_force"]) == ("0.5", "day")
    assert (crypto["symbol"], crypto["type"], crypto["time_in_force"]) == ("BTC/USD", "market", "gtc")
    # A crypto's price moves by its own step: sent as asked. Without a name, Alpaca gives one.
    assert (crypto_target["limit_price"], crypto_target["time_in_force"], "client_order_id" in crypto_target) == ("99999.123456", "gtc", False)


@pytest.mark.parametrize(
    ("answer", "kind", "words"),
    [
        ((429, {"code": 42910000, "message": "rate limit exceeded"}), RefusalKind.RATE_LIMITED, "rate limit exceeded"),
        ((429, "<html>slow down</html>"), RefusalKind.RATE_LIMITED, "Rate limited by Alpaca."),
        ((403, {"buying_power": "0", "code": 40310000, "cost_basis": "6005", "message": "insufficient buying power"}), RefusalKind.OTHER, "insufficient buying power"),
        ((403, {"code": 40310000, "message": "potential wash trade detected. use complex orders"}), RefusalKind.OTHER, "potential wash trade detected. use complex orders"),
        ((422, {"code": 42210000, "message": "fractional orders must be DAY orders"}), RefusalKind.OTHER, "fractional orders must be DAY orders"),
        ((422, {"code": 40010001, "message": "client_order_id must be unique"}), RefusalKind.OTHER, "client_order_id must be unique"),
        # Said of an order being placed, « not found » is no order gone.
        ((404, {"code": 40410000, "message": "asset not found for N0PE"}), RefusalKind.OTHER, "asset not found for N0PE"),
        ((401, "unauthorized."), RefusalKind.OTHER, "unauthorized."),
        ((400, ""), RefusalKind.OTHER, "HTTP 400"),
    ],
)
def test_an_answer_saying_no_is_a_refusal_in_alpaca_s_words(answer: Any, kind: RefusalKind, words: str) -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = answer

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.place_order(market(FillSide.BUY, "10"))

    assert (refusal.value.kind, str(refusal.value)) == (kind, words)


@pytest.mark.parametrize(
    "answer",
    [
        (500, {"code": 50010000, "message": "internal server error occurred"}),
        (503, "Service unavailable"),
        (504, "Gateway Timeout"),
        (200, "<html>"),
        (200, "[]"),
        (200, {"id": ORDER_ID, "status": "accepted"}),
        (200, {**held(), "status": "a state nobody told of"}),
        (204, None),
        (302, ""),
        requests.ConnectionError("reset"),
        requests.Timeout("too long"),
    ],
)
def test_no_answer_that_can_be_read_is_no_refusal_the_order_may_be_there(answer: Any) -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = answer

    with pytest.raises(BrokerException) as failure:
        broker.place_order(market(FillSide.BUY, "10"))

    assert not isinstance(failure.value, BrokerRefusalException)
    assert len(alpaca.asked) == 1


def test_what_alpaca_would_not_take_as_asked_is_refused_before_anything_is_sent() -> None:
    broker, alpaca, clock = make()

    for request, kind in (
        # More decimals than Alpaca counts: it would cut them off without a word.
        (market(FillSide.BUY, "0.1234567891"), RefusalKind.OTHER),
        # Past the moment it could still be taken: Alpaca keeps no deadline of its own. Sent again in time, it may go.
        (market(FillSide.BUY, "1", expires_at=clock.now - timedelta(seconds=1)), RefusalKind.EXPIRED),
        (OrderRequest(symbol="SPY", side=FillSide.BUY, quantity="1", type=OrderType.LIMIT, client_order_id=NAME), RefusalKind.OTHER),
        (OrderRequest(symbol="SPY", side=FillSide.BUY, quantity="1", type=OrderType.STOP_LIMIT, trigger_price="600", client_order_id=NAME), RefusalKind.OTHER),
    ):
        with pytest.raises(BrokerRefusalException) as refusal:
            broker.place_order(request)
        assert refusal.value.kind is kind

    assert alpaca.asked == []


def test_a_key_an_answer_would_quote_is_kept_out_of_what_is_said_of_it() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("POST", "/v2/orders")] = (500, f"no account for {KEY_ID} / {SECRET}")
    alpaca.answers[("GET", "/v2/account")] = (401, f"key {KEY_ID} is not authorized")

    for call in (lambda: broker.place_order(market(FillSide.BUY, "1")), broker.read_balance):
        with pytest.raises(BrokerException) as failure:
            call()
        assert KEY_ID not in str(failure.value) and SECRET not in str(failure.value) and "[redacted]" in str(failure.value)


# An order taken off


def test_an_order_is_taken_off_by_alpaca_s_id_once_known_read_by_its_name_else() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("DELETE", f"/v2/orders/{ORDER_ID}")] = (204, None)
    alpaca.answers[("GET", BY_NAME)] = held()

    broker.cancel_order("SPY", client_order_id=NAME, external_id=ORDER_ID)
    broker.cancel_order("SPY", client_order_id=NAME)

    by_id, lookup, by_name = alpaca.asked
    assert (by_id["method"], by_id["url"], signed(by_id), "json" in by_id) == ("DELETE", f"{PAPER}/v2/orders/{ORDER_ID}", True, False)
    assert (lookup["method"], lookup["url"], lookup["params"], signed(lookup)) == ("GET", f"{PAPER}{BY_NAME}", {"client_order_id": NAME}, True)
    assert (by_name["method"], by_name["url"]) == ("DELETE", f"{PAPER}/v2/orders/{ORDER_ID}")


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        ((404, {"code": 40410000, "message": f"order not found for {ORDER_ID}"}), RefusalKind.GONE),
        ((422, {"code": 42210000, "message": 'order is already in "filled" state'}), RefusalKind.GONE),
        ((429, {"code": 42910000, "message": "rate limit exceeded"}), RefusalKind.RATE_LIMITED),
        ((403, {"code": 40310000, "message": "forbidden."}), RefusalKind.OTHER),
    ],
)
def test_an_order_no_longer_there_to_take_off_is_refused_as_gone(answer: Any, kind: RefusalKind) -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("DELETE", f"/v2/orders/{ORDER_ID}")] = answer

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.cancel_order("SPY", client_order_id=NAME, external_id=ORDER_ID)

    assert (refusal.value.kind, str(refusal.value)) == (kind, answer[1]["message"])


def test_an_order_alpaca_never_heard_of_is_not_there_to_take_off_and_silence_says_nothing() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = UNKNOWN

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.cancel_order("SPY", client_order_id=NAME)
    assert refusal.value.kind is RefusalKind.GONE
    with pytest.raises(BrokerRefusalException):
        broker.cancel_order("SPY")
    assert alpaca.sent("DELETE") == []

    alpaca.answers[("DELETE", f"/v2/orders/{ORDER_ID}")] = Each([(502, "Bad Gateway"), requests.Timeout("too long")])
    for _ in range(2):
        with pytest.raises(BrokerException) as failure:
            broker.cancel_order("SPY", external_id=ORDER_ID)
        assert not isinstance(failure.value, BrokerRefusalException)


# An order replaced


def test_a_resting_order_is_replaced_in_one_action_under_a_new_name() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = held()
    alpaca.answers[("PATCH", f"/v2/orders/{ORDER_ID}")] = held(id=NEW_ID, client_order_id=OTHER, replaces=ORDER_ID, stop_price="595.25", status="pending_new")

    moved = broker.modify_order("SPY", NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "10", "595.251", name=OTHER))

    lookup, replacing = alpaca.asked
    assert (lookup["method"], lookup["url"], lookup["params"]) == ("GET", f"{PAPER}{BY_NAME}", {"client_order_id": NAME})
    assert (replacing["method"], replacing["url"], signed(replacing)) == ("PATCH", f"{PAPER}/v2/orders/{ORDER_ID}", True)
    # Its quantity is the one resting: only what changes is said.
    assert replacing["json"] == {"stop_price": "595.25", "client_order_id": OTHER}
    assert (moved.status, moved.external_id, moved.client_order_id, moved.trigger_price, moved.type) == (OrderStatus.OPEN, NEW_ID, OTHER, Decimal("595.25"), OrderType.STOP_MARKET)


def test_a_target_replaced_for_another_quantity_says_its_limit_and_its_quantity() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = held(type="limit", order_type="limit", limit_price="610", stop_price=None)
    alpaca.answers[("PATCH", f"/v2/orders/{ORDER_ID}")] = held(id=NEW_ID, client_order_id=OTHER, type="limit", limit_price="612.5", stop_price=None, qty="7")

    moved = broker.modify_order("SPY", NAME, trigger(OrderType.TAKE_PROFIT_MARKET, FillSide.SELL, "7", "612.5", name=OTHER))

    assert alpaca.sent("PATCH")[0]["json"] == {"limit_price": "612.5", "qty": "7", "client_order_id": OTHER}
    assert (moved.type, moved.quantity, moved.trigger_price) == (OrderType.TAKE_PROFIT_MARKET, Decimal("7"), Decimal("612.5"))


@pytest.mark.parametrize("status", ["filled", "canceled", "expired", "replaced", "rejected"])
def test_an_order_already_ended_is_refused_as_gone_and_nothing_is_sent(status: str) -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = held(status=status)

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.modify_order("SPY", NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "10", "595", name=OTHER))

    assert refusal.value.kind is RefusalKind.GONE
    assert alpaca.sent("PATCH") == []


def test_an_order_alpaca_never_heard_of_is_refused_as_gone() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = UNKNOWN

    with pytest.raises(BrokerRefusalException) as refusal:
        broker.modify_order("SPY", NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "10", "595", name=OTHER))

    assert refusal.value.kind is RefusalKind.GONE
    assert alpaca.sent("PATCH") == []


def test_a_replacing_alpaca_refuses_is_gone_where_the_order_ended_meanwhile_and_only_there() -> None:
    broker, alpaca, _ = make()
    request = trigger(OrderType.STOP_MARKET, FillSide.SELL, "10", "595", name=OTHER)
    refused = (422, {"code": 42210000, "message": "unable to replace order"})
    alpaca.answers[("PATCH", f"/v2/orders/{ORDER_ID}")] = refused

    # Filled between its reading and its replacing: read again, Alpaca says so.
    alpaca.answers[("GET", BY_NAME)] = Each([held(), held(status="filled", filled_qty="10", filled_avg_price="590.4")])
    with pytest.raises(BrokerRefusalException) as gone:
        broker.modify_order("SPY", NAME, request)
    assert (gone.value.kind, str(gone.value)) == (RefusalKind.GONE, "unable to replace order")

    # Still resting — not yet at its market, say —: the old one rests as it was.
    alpaca.answers[("GET", BY_NAME)] = Each([held(status="accepted"), held(status="accepted")])
    with pytest.raises(BrokerRefusalException) as kept:
        broker.modify_order("SPY", NAME, request)
    assert kept.value.kind is RefusalKind.OTHER

    # Not read again: what it became is not known, and not said.
    alpaca.answers[("GET", BY_NAME)] = Each([held(), (503, "Service unavailable")])
    with pytest.raises(BrokerRefusalException) as unknown:
        broker.modify_order("SPY", NAME, request)
    assert unknown.value.kind is RefusalKind.OTHER

    # No longer at that id.
    alpaca.answers[("GET", BY_NAME)] = held()
    alpaca.answers[("PATCH", f"/v2/orders/{ORDER_ID}")] = (404, {"code": 40410000, "message": "order not found"})
    with pytest.raises(BrokerRefusalException) as missing:
        broker.modify_order("SPY", NAME, request)
    assert missing.value.kind is RefusalKind.GONE

    alpaca.answers[("PATCH", f"/v2/orders/{ORDER_ID}")] = (429, {"code": 42910000, "message": "rate limit exceeded"})
    with pytest.raises(BrokerRefusalException) as paced:
        broker.modify_order("SPY", NAME, request)
    assert paced.value.kind is RefusalKind.RATE_LIMITED


def test_a_replacing_keeps_its_order_s_kind_side_and_market_or_is_not_sent() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = held()

    for request, kind in (
        (trigger(OrderType.TAKE_PROFIT_MARKET, FillSide.SELL, "10", "610", name=OTHER), RefusalKind.OTHER),
        (trigger(OrderType.STOP_MARKET, FillSide.BUY, "10", "595", name=OTHER), RefusalKind.OTHER),
        (trigger(OrderType.STOP_MARKET, FillSide.SELL, "10", "595", symbol="TLT", name=OTHER), RefusalKind.OTHER),
        (market(FillSide.SELL, "10"), RefusalKind.OTHER),
        (trigger(OrderType.STOP_MARKET, FillSide.SELL, "10", "595", name=OTHER, expires_at=NOW - timedelta(seconds=1)), RefusalKind.EXPIRED),
    ):
        with pytest.raises(BrokerRefusalException) as refusal:
            broker.modify_order("SPY", NAME, request)
        assert refusal.value.kind is kind

    assert alpaca.sent("PATCH") == []


@pytest.mark.parametrize("answer", [(500, "Internal"), (200, "<html>"), (200, "[]"), requests.ConnectionError("reset"), requests.Timeout("too long")])
def test_a_replacing_left_without_an_answer_is_no_refusal(answer: Any) -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = held()
    alpaca.answers[("PATCH", f"/v2/orders/{ORDER_ID}")] = answer

    with pytest.raises(BrokerException) as failure:
        broker.modify_order("SPY", NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "10", "595", name=OTHER))

    assert not isinstance(failure.value, BrokerRefusalException)


# An order read back


def test_an_order_alpaca_never_heard_of_is_none() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = UNKNOWN

    assert broker.read_order("SPY", NAME) is None
    [asked] = alpaca.asked
    assert (asked["method"], asked["url"], asked["params"], signed(asked)) == ("GET", f"{PAPER}{BY_NAME}", {"client_order_id": NAME}, True)


@pytest.mark.parametrize(
    "answer",
    [
        # A 404 that says nothing of an order: an address that is not Alpaca's, a page of something in between.
        (404, {"code": 40410000, "message": "endpoint not found"}),
        (404, "<html>Not Found</html>"),
        (404, ""),
        (401, {"code": 40110000, "message": "request is not authorized"}),
        (429, {"code": 42910000, "message": "rate limit exceeded"}),
        (500, "Internal"),
        (200, "<html>"),
        (200, "[]"),
        requests.ConnectionError("reset"),
    ],
)
def test_an_answer_that_is_not_the_order_never_says_alpaca_does_not_know_it(answer: Any) -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = answer

    with pytest.raises(BrokerException) as failure:
        broker.read_order("SPY", NAME)

    assert not isinstance(failure.value, BrokerRefusalException)


@pytest.mark.parametrize(
    ("said", "status", "filled", "average", "reason"),
    [
        ({"status": "new"}, OrderStatus.OPEN, "0", None, None),
        ({"status": "accepted"}, OrderStatus.OPEN, "0", None, None),
        ({"status": "pending_cancel"}, OrderStatus.OPEN, "0", None, None),
        ({"status": "pending_replace"}, OrderStatus.OPEN, "0", None, None),
        ({"status": "done_for_day", "filled_qty": "2", "filled_avg_price": "590.4"}, OrderStatus.OPEN, "2", "590.4", None),
        ({"status": "partially_filled", "filled_qty": "4", "filled_avg_price": "590.4"}, OrderStatus.OPEN, "4", "590.4", None),
        ({"status": "filled", "filled_qty": "10", "filled_avg_price": "590.375"}, OrderStatus.FILLED, "10", "590.375", None),
        # What it traded is what Alpaca says it did, whatever the word beside it.
        ({"status": "partially_filled", "filled_qty": "10", "filled_avg_price": "590.4"}, OrderStatus.FILLED, "10", "590.4", None),
        ({"status": "filled", "filled_qty": "6", "filled_avg_price": "590.4"}, OrderStatus.CANCELLED, "6", "590.4", "filled, not filled whole"),
        ({"status": "canceled", "filled_qty": "0"}, OrderStatus.CANCELLED, "0", None, "canceled"),
        ({"status": "canceled", "filled_qty": "4", "filled_avg_price": "590.4"}, OrderStatus.CANCELLED, "4", "590.4", "canceled"),
        ({"status": "expired", "filled_qty": "0"}, OrderStatus.CANCELLED, "0", None, "expired"),
        ({"status": "replaced", "filled_qty": "0", "replaced_by": NEW_ID}, OrderStatus.CANCELLED, "0", None, "replaced"),
        ({"status": "rejected", "filled_qty": "0"}, OrderStatus.REFUSED, "0", None, "rejected"),
    ],
)
def test_an_order_read_back_says_how_it_stands_and_what_alpaca_says_it_traded(said: dict, status: OrderStatus, filled: str, average: str | None, reason: str | None) -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = held(**said)

    order = broker.read_order("SPY", NAME)

    assert (order.status, order.filled_quantity, order.average_price, order.reason) == (status, Decimal(filled), None if average is None else Decimal(average), reason)
    assert (order.external_id, order.client_order_id, order.symbol, order.side, order.quantity) == (ORDER_ID, NAME, "SPY", FillSide.SELL, Decimal("10"))
    assert (order.type, order.trigger_price, order.reduce_only) == (OrderType.STOP_MARKET, Decimal("590.5"), False)


def test_a_limit_order_reads_back_as_the_target_it_was_sent_as_at_its_limit() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = Each([
        held(type="limit", order_type="limit", limit_price="610.25", stop_price=None),
        held(type="market", order_type="market", stop_price=None, side="buy"),
        held(type="stop_limit", order_type="stop_limit", limit_price="589", stop_price="590.5"),
        held(type="trailing_stop", order_type="trailing_stop", stop_price="588.2", trail_percent="1.5", hwm="597.16"),
    ])

    target, at_market, stop_limit, trailing = (broker.read_order("SPY", NAME) for _ in range(4))

    assert (target.type, target.trigger_price) == (OrderType.TAKE_PROFIT_MARKET, Decimal("610.25"))
    assert (at_market.type, at_market.trigger_price, at_market.side) == (OrderType.MARKET, None, FillSide.BUY)
    assert (stop_limit.type, stop_limit.trigger_price) == (OrderType.STOP_LIMIT, Decimal("590.5"))
    assert (trailing.type, trailing.trigger_price) == (OrderType.STOP_MARKET, Decimal("588.2"))


def test_an_order_in_a_state_nobody_told_of_cannot_be_read() -> None:
    broker, alpaca, _ = make()
    alpaca.answers[("GET", BY_NAME)] = Each([held(status="a state nobody told of"), held(qty=None, notional="500")])

    for _ in range(2):
        with pytest.raises(BrokerException) as failure:
            broker.read_order("SPY", NAME)
        assert not isinstance(failure.value, BrokerRefusalException)


def test_every_order_still_at_alpaca_is_read_whoever_placed_it() -> None:
    broker, alpaca, _ = make()
    by_hand = held(id="by-hand", client_order_id="2f1a2b3c-0000-4000-8000-000000000001", type="limit", limit_price="610", stop_price=None, side="buy", symbol="TLT", status="accepted")
    in_dollars = held(id="in-dollars", client_order_id="in-dollars", type="market", stop_price=None, qty=None, notional="500", status="accepted")
    unheard = held(id="unheard", client_order_id="unheard", status="a state nobody told of")
    alpaca.answers[("GET", "/v2/orders")] = [held(), by_hand, in_dollars, unheard]

    ours, theirs, listed = broker.read_open_orders()

    [asked] = alpaca.asked
    assert (asked["url"], asked["params"], signed(asked)) == (f"{PAPER}/v2/orders", {"status": "open", "limit": 500, "direction": "asc"}, True)
    assert (ours.client_order_id, ours.external_id, ours.type, ours.status, ours.trigger_price) == (NAME, ORDER_ID, OrderType.STOP_MARKET, OrderStatus.OPEN, Decimal("590.5"))
    # Alpaca names every order, one placed by hand too.
    assert (theirs.client_order_id, theirs.symbol, theirs.type, theirs.side, theirs.trigger_price) == ("2f1a2b3c-0000-4000-8000-000000000001", "TLT", OrderType.TAKE_PROFIT_MARKET, FillSide.BUY, Decimal("610"))
    # Listed as open by Alpaca: there, whatever the word. One asked in dollars has no quantity to tell.
    assert (listed.external_id, listed.status) == ("unheard", OrderStatus.OPEN)


def test_its_open_orders_are_read_page_after_page() -> None:
    broker, alpaca, _ = make()
    first = [held(id=f"order-{index:03d}", client_order_id=f"name-{index:03d}") for index in range(500)]
    alpaca.answers[("GET", "/v2/orders")] = Each([first, [held(id="order-500", client_order_id="name-500")]])

    orders = broker.read_open_orders()

    assert len(orders) == 501 and orders[-1].client_order_id == "name-500"
    assert alpaca.asked[1]["params"] == {"status": "open", "limit": 500, "direction": "asc", "after_order_id": "order-499"}


# What Alpaca takes


@pytest.mark.parametrize(
    ("price", "taken"),
    [("290.123", "290.12"), ("290.125", "290.12"), ("290.135", "290.14"), ("1", "1.00"), ("0.99995", "1.0000"), ("0.123456", "0.1235"), ("95000.5", "95000.50")],
)
def test_a_share_s_price_has_two_decimals_from_a_dollar_up_four_under_it(price: str, taken: str) -> None:
    assert alpaca_price(Decimal(price)) == Decimal(taken)
    assert alpaca_price(Decimal(price), crypto=True) == Decimal(price)


def test_how_long_an_order_stays_and_the_moments_alpaca_writes() -> None:
    assert alpaca_time_in_force("SPY", OrderType.MARKET, Decimal("10")) == "day"
    assert alpaca_time_in_force("SPY", OrderType.STOP_MARKET, Decimal("10.0")) == "gtc"
    assert alpaca_time_in_force("SPY", OrderType.TAKE_PROFIT_MARKET, Decimal("10.5")) == "day"
    assert alpaca_time_in_force("BTC/USD", OrderType.MARKET, Decimal("0.5")) == "gtc"
    assert alpaca_moment("2023-12-12T22:31:24.668464435Z") == datetime(2023, 12, 12, 22, 31, 24, 668464, tzinfo=UTC)
    assert alpaca_moment("2025-12-02T15:00:00Z") == datetime(2025, 12, 2, 15, tzinfo=UTC)
    assert alpaca_moment("2025-12-02T16:00:00.5+01:00") == datetime(2025, 12, 2, 15, 0, 0, 500000, tzinfo=UTC)
    assert alpaca_instant(datetime(2025, 12, 2, 16, 0, 0, 999999, tzinfo=timezone(timedelta(hours=1)))) == "2025-12-02T15:00:00Z"
    with pytest.raises(ValueError):
        alpaca_moment("yesterday")
