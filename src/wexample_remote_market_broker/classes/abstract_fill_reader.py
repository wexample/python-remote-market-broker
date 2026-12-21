from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from datetime import datetime

    from wexample_remote_market_broker.classes.account_fill import AccountFill


class AbstractFillReader(AbstractBroker):
    """A broker whose executions can be read back, whoever placed the orders:
    what a trade made by hand is known by."""

    @abstract_method
    def read_fills(self, date_from: datetime, date_to: datetime | None = None) -> list[AccountFill]:
        """Executions in [date_from, date_to], oldest first; to the present when
        `date_to` is None. A broker keeping a shorter history than asked gives
        what it still has. Raises BrokerException."""
