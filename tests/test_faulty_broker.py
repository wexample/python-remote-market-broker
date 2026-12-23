from __future__ import annotations

from decimal import Decimal

import pytest

from wexample_remote_market_broker.classes.abstract_order_gateway import (
    AbstractOrderGateway,
)
from wexample_remote_market_broker.classes.fake_broker import FakeBroker
from wexample_remote_market_broker.classes.faulty_broker import FaultyBroker
from wexample_remote_market_broker.classes.order_request import OrderRequest
from wexample_remote_market_broker.classes.paper_broker import PaperBroker
from wexample_remote_market_broker.enums.fill_side import FillSide
from wexample_remote_market_broker.enums.order_status import OrderStatus
from wexample_remote_market_broker.enums.refusal_kind import RefusalKind
from wexample_remote_market_broker.exception.broker_exception import BrokerException
from wexample_remote_market_broker.exception.broker_refusal_exception import (
    BrokerRefusalException,
)
from wexample_remote_market_broker.exception.broker_throttled_exception import (
    BrokerThrottledException,
)


def buy(client_order_id: str) -> OrderRequest:
    return OrderRequest(symbol="BTC", side=FillSide.BUY, quantity="1", client_order_id=client_order_id)


def make() -> FaultyBroker:
    return FaultyBroker(broker=PaperBroker(source=FakeBroker(prices={"BTC": Decimal("100")})))


def test_a_fault_may_let_the_first_calls_through() -> None:
    faulty = make().refuse("place_order", "Insufficient margin.", skip=2)

    assert faulty.place_order(buy("a")).status is OrderStatus.FILLED
    assert faulty.place_order(buy("b")).status is OrderStatus.FILLED
    with pytest.raises(BrokerRefusalException):
        faulty.place_order(buy("c"))
    assert faulty.place_order(buy("d")).status is OrderStatus.FILLED


def test_a_fault_scripted_for_several_calls_lasts_as_many() -> None:
    faulty = make().fail("read_positions", times=2)

    for _ in range(2):
        with pytest.raises(BrokerException):
            faulty.read_positions()
    assert faulty.read_positions() == []



def test_a_reading_throttled_is_not_sent_and_says_so_in_its_own_way() -> None:
    faulty = make().throttle("read_positions")

    with pytest.raises(BrokerThrottledException):
        faulty.read_positions()
    assert faulty.read_positions() == []


def test_a_refusal_does_nothing_and_is_used_up() -> None:
    faulty = make().refuse("place_order", "Too many requests.", RefusalKind.RATE_LIMITED)

    with pytest.raises(BrokerRefusalException) as refusal:
        faulty.place_order(buy("a"))

    assert refusal.value.kind is RefusalKind.RATE_LIMITED
    assert faulty.read_order("BTC", "a") is None
    assert faulty.place_order(buy("a")).status is OrderStatus.FILLED


def test_a_request_lost_on_its_way_does_nothing() -> None:
    faulty = make().fail("place_order")

    with pytest.raises(BrokerException) as failure:
        faulty.place_order(buy("a"))

    assert not isinstance(failure.value, BrokerRefusalException)
    assert faulty.read_order("BTC", "a") is None


def test_an_answer_lost_leaves_the_order_placed() -> None:
    faulty = make().fail("place_order", after=True)

    with pytest.raises(BrokerException):
        faulty.place_order(buy("a"))

    assert faulty.read_order("BTC", "a").status is OrderStatus.FILLED


def test_it_is_the_broker_it_wraps_to_whoever_asks() -> None:
    faulty = make()

    assert isinstance(faulty, AbstractOrderGateway)
    assert faulty.get_name() == "fake_paper"
    assert faulty.place_order(buy("a")).status is OrderStatus.FILLED
    assert faulty.calls == ["place_order"]


def test_whether_a_reading_that_can_wait_may_go_is_what_a_test_says() -> None:
    faulty = make()

    assert faulty.can_spare_reading()
    faulty.spare = False
    assert not faulty.can_spare_reading()
    # A simulated account says what its source says: none counting, always.
    assert faulty.broker.can_spare_reading()
