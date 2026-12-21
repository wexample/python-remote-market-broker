from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.account_position import AccountPosition


class AbstractPositionReader(AbstractBroker):
    """A broker whose open positions can be read now, whoever opened them — a
    strategy, or its owner by hand."""

    @abstract_method
    def read_positions(self) -> list[AccountPosition]:
        """None when the account is flat. Raises BrokerException."""
