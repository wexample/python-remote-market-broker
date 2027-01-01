from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from wexample_remote_market_broker.classes.broker_fees import BrokerFees
from wexample_remote_market_broker.classes.fake_broker import FakeBroker
from wexample_remote_market_broker.classes.in_memory_paper_ledger import (
    InMemoryPaperLedger,
)
from wexample_remote_market_broker.classes.listed_market import ListedMarket
from wexample_remote_market_broker.classes.order_request import OrderRequest
from wexample_remote_market_broker.classes.paper_broker import PaperBroker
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


def make(**options) -> tuple[PaperBroker, FakeBroker, Clock]:
    clock = Clock()
    source = FakeBroker(
        name="hyperliquid",
        prices={"BTC": Decimal("100"), "ETH": Decimal("10")},
        fees=BrokerFees(currency_code="USD", maker_rate="0", taker_rate="0.001"),
        markets=[ListedMarket(symbol="BTC", base_asset="BTC", quote_asset="USD", kind=MarketKind.PERPETUAL, min_notional="10", quantity_step="0.001", max_leverage="20")],
    )
    return PaperBroker(source=source, clock=clock, **options), source, clock


def market(side: FillSide, quantity: str, symbol: str = "BTC", **options) -> OrderRequest:
    return OrderRequest(symbol=symbol, side=side, quantity=quantity, kind=MarketKind.PERPETUAL, **options)


def test_a_closing_under_the_market_s_smallest_is_taken_only_when_it_closes_the_whole_position() -> None:
    # As Hyperliquid does: a position worth less than ten dollars is closed whole, never in part.
    paper, source, _ = make()
    paper.place_order(market(FillSide.BUY, "0.11"))
    # Eleven dollars bought, worth 9.35 now.
    source.prices["BTC"] = Decimal("85")

    with pytest.raises(BrokerRefusalException) as refusal:
        paper.place_order(market(FillSide.SELL, "0.05", reduce_only=True))
    assert str(refusal.value) == "Order must have minimum value of $10."
    with pytest.raises(BrokerRefusalException):
        paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.05", "80", reduce_only=True))

    # Whole, it is taken: as a stop, and at the market.
    assert paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.11", "80", reduce_only=True)).status is OrderStatus.OPEN
    assert paper.place_order(market(FillSide.SELL, "0.11", reduce_only=True)).status is OrderStatus.FILLED
    assert paper.read_positions() == []


def test_a_leverage_past_the_market_s_most_is_refused() -> None:
    paper, _, _ = make()

    paper.set_leverage("BTC", 5)

    assert paper.read_leverage("BTC") == 5
    with pytest.raises(BrokerRefusalException):
        paper.set_leverage("BTC", 25)
    assert paper.read_leverage("BTC") == 5


def test_a_market_halted_takes_no_order_and_executes_none() -> None:
    paper, source, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "95", reduce_only=True, client_order_id="s1"))
    paper.halted.add("BTC")
    source.prices["BTC"] = Decimal("90")

    with pytest.raises(BrokerRefusalException) as refusal:
        paper.place_order(market(FillSide.BUY, "1"))

    assert str(refusal.value) == "Trading is halted."
    assert paper.read_order("BTC", "s1").status is OrderStatus.OPEN
    assert paper.place_order(market(FillSide.BUY, "5", symbol="ETH")).status is OrderStatus.FILLED

    paper.halted.discard("BTC")
    assert paper.read_order("BTC", "s1").status is OrderStatus.FILLED


def test_a_market_settled_closes_a_short_and_both_sides_of_an_account_holding_them() -> None:
    paper, _, _ = make(position_mode=PositionMode.HEDGE)
    paper.place_order(market(FillSide.BUY, "2", position_side=PositionSide.LONG))
    paper.place_order(market(FillSide.SELL, "1", position_side=PositionSide.SHORT))

    settled = paper.settle_market("BTC", Decimal("90"))

    assert [(fill.side, fill.quantity, fill.realized_pnl) for fill in settled] == [(FillSide.SELL, Decimal("2"), Decimal("-20")), (FillSide.BUY, Decimal("1"), Decimal("10"))]
    assert paper.read_positions() == []


def test_a_market_settled_closes_what_is_held_there_and_takes_its_orders_off() -> None:
    paper, source, clock = make()
    paper.place_order(market(FillSide.BUY, "2"))
    paper.place_order(market(FillSide.BUY, "5", symbol="ETH"))
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "2", "95", reduce_only=True, client_order_id="s1"))
    before = paper.read_balance().available
    # The share is cut in eight: the price now is already the new one, far under the stop.
    source.prices["BTC"] = Decimal("13")

    settled = paper.settle_market("BTC", Decimal("104"))

    assert [(fill.symbol, fill.side, fill.quantity, fill.price, fill.fee, fill.realized_pnl, fill.order_id, fill.settlement) for fill in settled] == [
        ("BTC", FillSide.SELL, Decimal("2"), Decimal("104"), Decimal("0"), Decimal("8"), None, True)
    ]
    assert paper.read_balance().available == before + Decimal("8")
    assert [position.symbol for position in paper.read_positions()] == ["ETH"]
    stop = paper.read_order("BTC", "s1")
    assert (stop.status, stop.filled_quantity, stop.reason) == (OrderStatus.CANCELLED, Decimal("0"), "market settled")
    assert [fill.settlement for fill in paper.read_fills(clock.now)] == [False, False, True]


def test_a_market_settled_where_nothing_is_held_changes_nothing() -> None:
    ledger = InMemoryPaperLedger()
    paper, _, clock = make(ledger=ledger)

    assert paper.settle_market("BTC", Decimal("104")) == []
    # An account never opened is not opened by it.
    assert ledger.load("default") is None

    paper.place_order(market(FillSide.BUY, "5", symbol="ETH"))
    assert paper.settle_market("BTC", Decimal("104")) == []
    assert len(paper.read_fills(clock.now)) == 1


def test_a_market_taking_less_than_asked_fills_an_order_in_pieces() -> None:
    paper, source, _ = make(liquidity={"BTC": Decimal("0.4")})

    bought = paper.place_order(market(FillSide.BUY, "1"))

    # At the market, what the book does not take is dropped.
    assert (bought.status, bought.filled_quantity, bought.reason) == (OrderStatus.CANCELLED, Decimal("0.4"), "not filled whole")

    paper.liquidity = {}
    paper.place_order(market(FillSide.BUY, "0.6"))
    paper.liquidity = {"BTC": Decimal("0.4")}
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "95", reduce_only=True, client_order_id="s1"))
    source.prices["BTC"] = Decimal("94")

    # Set off, a resting order goes on being filled until it is whole — even with the price back above.
    assert paper.read_order("BTC", "s1").filled_quantity == Decimal("0.4")
    source.prices["BTC"] = Decimal("96")
    assert paper.read_order("BTC", "s1").filled_quantity == Decimal("0.8")
    last = paper.read_order("BTC", "s1")
    assert (last.status, last.filled_quantity) == (OrderStatus.FILLED, Decimal("1"))
    assert [fill.quantity for fill in paper.read_fills(datetime(2026, 1, 1, tzinfo=UTC)) if fill.client_order_id == "s1"] == [Decimal("0.4"), Decimal("0.4"), Decimal("0.2")]


def test_a_replacement_refused_leaves_the_old_order_resting() -> None:
    paper, _, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "95", reduce_only=True, client_order_id="s1"))

    with pytest.raises(BrokerRefusalException):
        paper.modify_order("BTC", "s1", trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "105", reduce_only=True, client_order_id="s2"))

    assert [order.client_order_id for order in paper.read_open_orders()] == ["s1"]
    with pytest.raises(BrokerRefusalException) as refusal:
        paper.modify_order("BTC", "unknown", trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "96", reduce_only=True, client_order_id="s3"))
    assert refusal.value.kind is RefusalKind.GONE


def test_a_request_received_past_its_expiry_is_refused() -> None:
    paper, _, clock = make()
    request = market(FillSide.BUY, "1", client_order_id="a1", expires_at=clock.now + timedelta(seconds=15))
    clock.pass_seconds(16)

    with pytest.raises(BrokerRefusalException) as refusal:
        paper.place_order(request)

    assert str(refusal.value) == "Action expired." and refusal.value.kind is RefusalKind.EXPIRED
    assert paper.read_order("BTC", "a1") is None


def test_a_resting_order_is_replaced_by_another_in_one_action() -> None:
    paper, _, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "95", reduce_only=True, client_order_id="s1"))

    moved = paper.modify_order("BTC", "s1", trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "97", reduce_only=True, client_order_id="s2"))

    assert (moved.client_order_id, moved.trigger_price, moved.status) == ("s2", Decimal("97"), OrderStatus.OPEN)
    old = paper.read_order("BTC", "s1")
    assert (old.status, old.reason) == (OrderStatus.CANCELLED, "replaced")
    assert [order.client_order_id for order in paper.read_open_orders()] == ["s2"]


def test_a_resting_order_taken_off_is_gone_the_second_time() -> None:
    paper, _, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "95", reduce_only=True, client_order_id="s1"))

    paper.cancel_order("BTC", client_order_id="s1")

    assert paper.read_order("BTC", "s1").status is OrderStatus.CANCELLED
    with pytest.raises(BrokerRefusalException) as refusal:
        paper.cancel_order("BTC", client_order_id="s1")
    assert refusal.value.kind is RefusalKind.GONE


def test_a_sale_past_what_is_held_turns_the_position_over() -> None:
    paper, _, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))

    paper.place_order(market(FillSide.SELL, "3"))

    [position] = paper.read_positions()
    assert (position.side, position.quantity) == (PositionSide.SHORT, Decimal("2"))


def test_a_source_out_of_reach_midway_leaves_no_order_half_made() -> None:
    # 22/12/2026: the fees read after the order was written failed; the order stayed open, a market order with no
    # trigger, and every later reading of the account failed on it.
    paper, _, _ = make()

    class FeesOutOfReach(FakeBroker):
        def read_fees(self, kind) -> None:  # noqa: ANN001, ANN202
            raise BrokerException(message="out of reach")

    failing = PaperBroker(source=FeesOutOfReach(prices={"BTC": Decimal("100")}), clock=paper.clock, ledger=paper.ledger)

    with pytest.raises(BrokerException):
        failing.place_order(market(FillSide.BUY, "1", client_order_id="a1"))

    assert failing.read_order("BTC", "a1") is None
    assert failing.read_positions() == []
    assert failing.read_allowance().used == 0


def test_a_stop_rests_until_its_price_is_reached_then_is_filled_at_the_price_read() -> None:
    paper, source, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))

    stop = paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "95", reduce_only=True, client_order_id="s1"))

    assert stop.status is OrderStatus.OPEN
    assert [order.client_order_id for order in paper.read_open_orders()] == ["s1"]
    source.prices["BTC"] = Decimal("96")
    assert paper.read_order("BTC", "s1").status is OrderStatus.OPEN
    source.prices["BTC"] = Decimal("94")
    filled = paper.read_order("BTC", "s1")
    assert (filled.status, filled.filled_quantity, filled.average_price) == (OrderStatus.FILLED, Decimal("1"), Decimal("94"))
    assert paper.read_positions() == []
    assert paper.read_open_orders() == []


def test_a_target_is_set_off_as_the_price_moves_its_way() -> None:
    paper, source, _ = make()
    paper.place_order(market(FillSide.SELL, "1"))
    paper.place_order(trigger(OrderType.TAKE_PROFIT_MARKET, FillSide.BUY, "1", "90", reduce_only=True, client_order_id="t1"))

    source.prices["BTC"] = Decimal("89")

    assert paper.read_order("BTC", "t1").status is OrderStatus.FILLED
    assert paper.read_positions() == []


def test_a_trigger_its_price_has_already_passed_is_refused() -> None:
    paper, _, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))

    with pytest.raises(BrokerRefusalException) as refusal:
        paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "101", reduce_only=True, client_order_id="s1"))

    assert str(refusal.value) == "Invalid TP/SL price."
    assert paper.read_order("BTC", "s1") is None


def test_an_account_holding_both_sides_keeps_a_long_and_a_short_side_by_side() -> None:
    paper, _, _ = make(position_mode=PositionMode.HEDGE)
    paper.place_order(market(FillSide.BUY, "2", position_side=PositionSide.LONG))
    paper.place_order(market(FillSide.SELL, "1", position_side=PositionSide.SHORT))

    held = {position.side: position.quantity for position in paper.read_positions()}
    assert held == {PositionSide.LONG: Decimal("2"), PositionSide.SHORT: Decimal("1")}

    # An order against a side reduces it, never turns it over.
    closed = paper.place_order(market(FillSide.SELL, "5", position_side=PositionSide.LONG))
    assert closed.filled_quantity == Decimal("2")
    assert {position.side: position.quantity for position in paper.read_positions()} == {PositionSide.SHORT: Decimal("1")}
    with pytest.raises(BrokerRefusalException):
        paper.place_order(market(FillSide.BUY, "1"))


def test_an_account_never_opened_is_made_to_hold_what_it_held_before() -> None:
    from wexample_remote_market_broker.classes.account_position import AccountPosition

    paper, source, _ = make()

    seeded = paper.seed([
        AccountPosition(symbol="BTC", side=PositionSide.LONG, quantity="0.5", currency_code="USD", entry_price="90"),
        AccountPosition(symbol="BTC", side=PositionSide.LONG, quantity="0.5", currency_code="USD", entry_price="110"),
        AccountPosition(symbol="ETH", side=PositionSide.SHORT, quantity="4", currency_code="USD", entry_price="12"),
    ])

    assert seeded
    held = {position.symbol: (position.side, position.quantity, position.entry_price) for position in paper.read_positions()}
    assert held == {"BTC": (PositionSide.LONG, Decimal("1"), Decimal("100")), "ETH": (PositionSide.SHORT, Decimal("4"), Decimal("12"))}
    assert paper.read_balance().available == Decimal("1000")
    # Opened now: asked again, it is left as it is.
    paper.place_order(market(FillSide.SELL, "1"))
    assert not paper.seed([AccountPosition(symbol="BTC", side=PositionSide.LONG, quantity="9", currency_code="USD", entry_price="1")])
    assert [position.symbol for position in paper.read_positions()] == ["ETH"]


def test_an_order_at_the_market_is_filled_at_once_at_the_price_read_and_charged_the_fee() -> None:
    paper, _, _ = make()

    order = paper.place_order(market(FillSide.BUY, "2", client_order_id="a1"))

    assert order.status is OrderStatus.FILLED
    assert order.filled_quantity == Decimal("2")
    assert order.average_price == Decimal("100")
    assert order.client_order_id == "a1"
    [position] = paper.read_positions()
    assert (position.symbol, position.side, position.quantity, position.entry_price) == ("BTC", PositionSide.LONG, Decimal("2"), Decimal("100"))
    [fill] = paper.read_fills(datetime(2026, 1, 1, tzinfo=UTC))
    assert (fill.order_id, fill.client_order_id, fill.quantity, fill.price, fill.fee) == (order.external_id, "a1", Decimal("2"), Decimal("100"), Decimal("0.2"))
    assert paper.read_balance().available == Decimal("999.8")


def test_an_order_left_half_made_by_an_older_version_is_ended_not_failed_on() -> None:
    paper, _, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))
    state = paper.ledger.load(paper.account)
    state.sequence += 1
    state.orders[str(state.sequence)] = {
        "external_id": str(state.sequence), "client_order_id": "z1", "symbol": "BTC", "side": "sell", "type": "market", "quantity": "1",
        "trigger_price": None, "reduce_only": False, "position_side": None, "status": "open", "filled_quantity": "0", "average_price": None,
        "reason": None, "triggered": False, "date_updated": paper.clock().isoformat(),
    }
    paper.ledger.save(paper.account, state)

    order = paper.read_order("BTC", "z1")

    assert (order.status, order.reason, order.filled_quantity) == (OrderStatus.CANCELLED, "not filled whole", Decimal("0"))
    assert [position.quantity for position in paper.read_positions()] == [Decimal("1")]


def test_an_order_that_only_reduces_ends_with_nothing_to_reduce() -> None:
    paper, _, _ = make()

    order = paper.place_order(market(FillSide.SELL, "1", reduce_only=True))

    assert (order.status, order.filled_quantity, order.reason) == (OrderStatus.CANCELLED, Decimal("0"), "Reduce only order would increase position.")
    assert paper.read_positions() == []


def test_an_order_that_only_reduces_is_cut_to_what_is_held() -> None:
    paper, _, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))

    order = paper.place_order(market(FillSide.SELL, "3", reduce_only=True))

    assert (order.status, order.filled_quantity) == (OrderStatus.CANCELLED, Decimal("1"))
    assert paper.read_positions() == []


def test_an_order_under_the_market_s_smallest_is_refused_in_the_broker_s_words() -> None:
    paper, _, _ = make()

    with pytest.raises(BrokerRefusalException) as refusal:
        paper.place_order(market(FillSide.BUY, "0.05"))

    assert str(refusal.value) == "Order must have minimum value of $10."
    assert refusal.value.kind is RefusalKind.OTHER
    assert paper.read_positions() == []


def test_it_is_named_after_the_broker_it_simulates() -> None:
    assert make()[0].get_name() == "hyperliquid_paper"


def test_past_its_allowance_the_account_sends_one_action_every_ten_seconds() -> None:
    paper, _, clock = make(allowance=2)
    # Ten cents each: nothing earned back yet.
    paper.place_order(market(FillSide.BUY, "0.01", symbol="ETH"))
    clock.pass_seconds(1)
    paper.place_order(market(FillSide.BUY, "0.01", symbol="ETH"))
    clock.pass_seconds(1)
    assert paper.read_allowance().remaining() == 0

    with pytest.raises(BrokerRefusalException) as refusal:
        paper.place_order(market(FillSide.BUY, "0.01", symbol="ETH"))
    assert refusal.value.kind is RefusalKind.RATE_LIMITED
    assert [position.quantity for position in paper.read_positions()] == [Decimal("0.02")]

    clock.pass_seconds(10)
    assert paper.place_order(market(FillSide.BUY, "0.01", symbol="ETH")).status is OrderStatus.FILLED


def test_prices_out_of_reach_set_nothing_off() -> None:
    paper, source, _ = make()
    paper.place_order(market(FillSide.BUY, "1"))
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "95", reduce_only=True, client_order_id="s1"))
    source.prices["BTC"] = Decimal("90")
    source.unreachable = True

    assert paper.read_order("BTC", "s1").status is OrderStatus.OPEN
    assert [position.mark_price for position in paper.read_positions()] == [None]

    source.unreachable = False
    assert paper.read_order("BTC", "s1").status is OrderStatus.FILLED


def test_the_account_is_kept_by_its_ledger_from_one_broker_to_the_next() -> None:
    ledger = InMemoryPaperLedger()
    paper, source, clock = make(ledger=ledger, account="mine")
    paper.place_order(market(FillSide.BUY, "1"))
    paper.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "1", "95", reduce_only=True, client_order_id="s1"))

    again = PaperBroker(source=source, clock=clock, ledger=ledger, account="mine")

    assert [position.quantity for position in again.read_positions()] == [Decimal("1")]
    assert again.read_order("BTC", "s1").status is OrderStatus.OPEN
    assert PaperBroker(source=source, clock=clock, ledger=ledger, account="another").read_positions() == []


def test_what_a_closing_made_is_added_to_the_cash() -> None:
    paper, source, _ = make()
    paper.place_order(market(FillSide.BUY, "2"))
    source.prices["BTC"] = Decimal("110")

    paper.place_order(market(FillSide.SELL, "2"))

    assert paper.read_positions() == []
    # 1000 - 0.2 (fee in) + 20 (gain) - 0.22 (fee out)
    assert paper.read_balance().equity == Decimal("1019.58")


def test_what_the_account_trades_earns_its_allowance_back() -> None:
    paper, _, clock = make(allowance=1)
    # Fifty dollars traded: fifty more actions allowed.
    paper.place_order(market(FillSide.BUY, "5", symbol="ETH"))

    allowance = paper.read_allowance()

    assert (allowance.used, allowance.allowed, allowance.remaining()) == (1, 51, 50)
    assert paper.place_order(market(FillSide.SELL, "5", symbol="ETH")).status is OrderStatus.FILLED


def trigger(order_type: OrderType, side: FillSide, quantity: str, price: str, **options) -> OrderRequest:
    return OrderRequest(symbol="BTC", side=side, quantity=quantity, type=order_type, trigger_price=price, kind=MarketKind.PERPETUAL, **options)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def pass_seconds(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)

