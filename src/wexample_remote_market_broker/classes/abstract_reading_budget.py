from __future__ import annotations

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker


class AbstractReadingBudget(AbstractBroker):
    """A broker counting what an account reads of it, the account keeping within a
    share of that: a reading past it fails where it is asked
    (`BrokerThrottledException`), nothing sent.

    Not every reading is worth the same. Some cannot wait — what became of an
    order sent, the price an order is sized at —, others can — looking the
    account over, again, to check what is already known. Whoever reads asks
    before one that can wait, and what is left is kept for those that
    cannot."""

    @abstract_method
    def can_spare_reading(self) -> bool:
        """Whether a reading that can wait may be asked now."""
