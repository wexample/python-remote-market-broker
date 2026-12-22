from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.paper_account_state import (
        PaperAccountState,
    )


class AbstractPaperLedger:
    """Where paper accounts are kept from one process to the next: the app's
    database, a file, memory for a test. A state goes through `to_dict()` and
    `from_dict()`: plain data, stored as the app likes."""

    @abstract_method
    def load(self, account: str) -> PaperAccountState | None:
        """The account's state as last saved, or None for one never opened."""

    @abstract_method
    def save(self, account: str, state: PaperAccountState) -> None:
        pass
