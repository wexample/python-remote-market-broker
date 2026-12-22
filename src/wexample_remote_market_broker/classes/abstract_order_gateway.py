from __future__ import annotations

from typing import TYPE_CHECKING

from wexample_helpers.classes.abstract_method import abstract_method

from wexample_remote_market_broker.classes.abstract_broker import AbstractBroker

if TYPE_CHECKING:
    from wexample_remote_market_broker.classes.account_order import AccountOrder
    from wexample_remote_market_broker.classes.order_request import OrderRequest


class AbstractOrderGateway(AbstractBroker):
    """An account orders can be placed on, changed and taken off.

    How each call ends is the contract:

    - it returns: done, the answer says how the order stands;
    - it raises BrokerRefusalException: the broker answered no, nothing was
      done — its `kind` says what the refusal means;
    - it raises any other BrokerException: no answer that can be read. What was
      asked may or may not have been done: read the order back by its
      `client_order_id` (AbstractOrderReader) before anything is sent again."""

    @abstract_method
    def cancel_order(self, symbol: str, client_order_id: str | None = None, external_id: str | None = None) -> None:
        """Takes a resting order off, named by its sender's id or the broker's.
        Refused as `gone` when it rests no more — filled, or taken off already."""

    @abstract_method
    def modify_order(self, symbol: str, client_order_id: str, request: OrderRequest) -> AccountOrder:
        """Replaces the resting order named by `client_order_id` with `request`, in
        one action: the new order comes back, under its own `client_order_id`;
        the old one is taken off. Refused, the old one rests as it was — `gone`
        when it rests no more."""

    @abstract_method
    def place_order(self, request: OrderRequest) -> AccountOrder:
        """Sends the order. What comes back is how the broker holds it now: ended
        already, for one at the market — `filled`, or `cancelled` with what the
        book took of it —; `open`, for one resting."""
