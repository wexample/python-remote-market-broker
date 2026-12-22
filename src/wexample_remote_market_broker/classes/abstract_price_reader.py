from __future__ import annotations

from decimal import Decimal

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker


class AbstractPriceReader(AbstractBroker):
    """Where the price of a broker's market is read now: the broker itself, or
    whatever the app holds of its markets under the broker's name. What a paper
    order is filled at."""

    @abstract_method
    def read_price(self, symbol: str) -> Decimal:
        """The last price of the broker's own `symbol`, in the market's quote
        currency. Raises BrokerException: no such market, or no price now."""

    def read_prices(self, symbols: list[str]) -> dict[str, Decimal]:
        """Those markets' prices, by symbol — one asked after the other unless the
        broker gives them all in one answer. A market without a price now is
        left out, not an error."""
        from wexample_remote_market_broker.exception.broker_exception import (
            BrokerException,
        )

        prices = {}
        for symbol in symbols:
            try:
                prices[symbol] = self.read_price(symbol)
            except BrokerException:
                continue
        return prices
