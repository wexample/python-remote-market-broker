from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.listed_market import ListedMarket


class AbstractMarketListReader(AbstractBroker):
    """A broker whose markets can be listed: what an account there can trade,
    and by which steps."""

    @abstract_method
    def read_markets(self) -> list[ListedMarket]:
        """Raises BrokerException."""
