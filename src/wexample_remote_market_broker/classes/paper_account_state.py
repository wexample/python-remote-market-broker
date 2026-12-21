from __future__ import annotations

from decimal import Decimal
from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.helper.amount import decimal_amount, plain


@base_class
class PaperAccountState(BaseClass):
    """What a paper account holds: its cash — what it started with, plus what
    its closed trades made, less the fees —, its open positions, its orders and
    the fills that made them, the leverage each market is set at, and how many
    actions it sent. Plain data once through `to_dict()`: stored as an app
    likes, read back by `from_dict()`."""

    actions: int = public_field(default=0, description="How many actions the account sent.")
    cash: Decimal = public_field(converter=decimal_amount, description="What it holds in cash.")
    currency_code: str = public_field(description="The account's own currency.")
    fills: list[dict[str, Any]] = public_field(factory=list, description="Its executions, oldest first.")
    last_action_at: float | None = public_field(default=None, description="When it last sent an action, in seconds.")
    leverages: dict[str, int] = public_field(factory=dict, description="The leverage each market is set at.")
    orders: dict[str, dict[str, Any]] = public_field(factory=dict, description="Its orders, by the id it gave them.")
    positions: dict[str, dict[str, str]] = public_field(
        factory=dict,
        description="By book — a market, or one side of it —: `quantity`, above zero bought, under zero sold short, and `entry_price`.",
    )
    sequence: int = public_field(default=0, description="The last id given to an order or a fill.")
    volume: Decimal = public_field(default=Decimal(0), converter=decimal_amount, description="What it traded, in its currency.")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PaperAccountState:
        """A state as `to_dict()` gave it."""
        return cls(
            actions=int(data.get("actions", 0)),
            cash=data["cash"],
            currency_code=str(data["currency_code"]),
            fills=list(data.get("fills", [])),
            last_action_at=data.get("last_action_at"),
            leverages={symbol: int(leverage) for symbol, leverage in (data.get("leverages") or {}).items()},
            orders=dict(data.get("orders") or {}),
            positions=dict(data.get("positions") or {}),
            sequence=int(data.get("sequence", 0)),
            volume=data.get("volume", "0"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "actions": self.actions,
            "cash": plain(self.cash),
            "currency_code": self.currency_code,
            "fills": self.fills,
            "last_action_at": self.last_action_at,
            "leverages": self.leverages,
            "orders": self.orders,
            "positions": self.positions,
            "sequence": self.sequence,
            "volume": plain(self.volume),
        }
