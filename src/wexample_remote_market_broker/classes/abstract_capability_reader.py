from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.broker_capabilities import (
        BrokerCapabilities,
    )


class AbstractCapabilityReader(AbstractBroker):
    """A broker that says what its accounts may do (`BrokerCapabilities`): the
    app offers no more."""

    @abstract_method
    def read_capabilities(self) -> BrokerCapabilities:
        pass
