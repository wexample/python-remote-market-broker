from __future__ import annotations

from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.classes.abstract_paper_ledger import (
    AbstractPaperLedger,
)
from wexample_remote_market_broker.classes.paper_account_state import PaperAccountState


def _copy(data: Any) -> Any:
    """Plain data copied through: what a ledger hands out is never what it keeps."""
    if isinstance(data, dict):
        return {key: _copy(value) for key, value in data.items()}
    if isinstance(data, list):
        return [_copy(value) for value in data]
    return data


@base_class
class InMemoryPaperLedger(AbstractPaperLedger, BaseClass):
    """Paper accounts kept for as long as the process lives: a test's, a demo's.
    Each is kept as the plain data it would be stored as: what is read back
    went through `to_dict()` and `from_dict()`, as from any ledger."""

    accounts: dict[str, dict[str, Any]] = public_field(factory=dict, description="Each account's state, as plain data.")

    def load(self, account: str) -> PaperAccountState | None:
        data = self.accounts.get(account)
        return None if data is None else PaperAccountState.from_dict(_copy(data))

    def save(self, account: str, state: PaperAccountState) -> None:
        self.accounts[account] = _copy(state.to_dict())
