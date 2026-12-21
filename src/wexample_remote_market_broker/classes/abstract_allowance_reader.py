from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.action_allowance import ActionAllowance


class AbstractAllowanceReader(AbstractBroker):
    """A broker counting the actions an account sends, and saying how many it
    has left (`ActionAllowance`)."""

    @abstract_method
    def read_allowance(self) -> ActionAllowance:
        """Raises BrokerException."""
