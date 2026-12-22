from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.account_order import AccountOrder


class AbstractOrderReader(AbstractBroker):
    """A broker whose orders can be read back: the one its sender named, and
    every one resting on the account."""

    @abstract_method
    def read_open_orders(self) -> list[AccountOrder]:
        """Every order resting on the account, whoever placed it: a sender tells
        its own by their `client_order_id`. Raises BrokerException."""

    @abstract_method
    def read_order(self, symbol: str, client_order_id: str) -> AccountOrder | None:
        """The order its sender named so, as the broker holds it now, however it
        ended; None when the broker never heard of it. Raises BrokerException."""
