from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.account_balance import AccountBalance


class AbstractAccountBalanceReader(AbstractBroker):
    """A broker whose account's worth can be read now."""

    @abstract_method
    def read_balance(self) -> AccountBalance:
        """Raises BrokerException."""
