from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    pass


class AbstractLeverageGateway(AbstractBroker):
    """A broker holding one leverage by market for an account, every position
    there sharing it, and letting the account set it."""

    @abstract_method
    def read_leverage(self, symbol: str) -> int | None:
        """What the market is set at for this account; none where the broker does
        not say. Raises BrokerException."""

    @abstract_method
    def set_leverage(self, symbol: str, leverage: int) -> None:
        """One action sent. Raises BrokerRefusalException when the broker says no —
        the market is left as it was."""
