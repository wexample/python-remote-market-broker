from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.broker_fees import BrokerFees
    from wexample_remote_market_broker.enums.market_kind import MarketKind


class AbstractFeeReader(AbstractBroker):
    """A broker whose fees on one kind of market can be read: the account's own
    tier where its API says it, its published schedule otherwise."""

    @abstract_method
    def read_fees(self, kind: MarketKind) -> BrokerFees:
        """Raises BrokerException."""
