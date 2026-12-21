from __future__ import annotations

from wexample_helpers.classes.abstract_method import abstract_method


class AbstractBroker:
    """A trading account held at a broker or an exchange. What it offers is said
    by the capabilities it takes — its balance, its positions, its orders —: one
    whose key only reads the balance is an AbstractAccountBalanceReader and
    nothing else.

    Carries no field, as every capability built on it: a class already built on
    another base — a gateway, a remote — takes them as mixins."""

    @abstract_method
    def get_name(self) -> str:
        """Unique among the app's brokers — `hyperliquid`, `ibkr` —: what a registry
        finds it by, and what a history of its readings is kept under."""
