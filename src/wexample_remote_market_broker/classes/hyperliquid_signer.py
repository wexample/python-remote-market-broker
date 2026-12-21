from __future__ import annotations

from typing import Any

from wexample_helpers.classes.base_class import BaseClass
from wexample_helpers.classes.field import public_field
from wexample_helpers.classes.private_field import private_field
from wexample_helpers.decorator.base_class import base_class


@base_class
class HyperliquidSigner(BaseClass):
    """What signs an account's actions at Hyperliquid: the key of the account, or
    of an API wallet the account approved — which places, moves and takes off
    orders and sets a leverage, and can neither transfer nor withdraw.

    The signature is Hyperliquid's own SDK's (`hyperliquid-python-sdk`): an
    action hashed with its nonce and its expiry, signed as typed data. The key
    is never shown: it is kept out of what the object prints of itself."""

    mainnet: bool = public_field(default=True, description="Whether it signs for the real exchange, or its test one.")
    private_key: str = public_field(repr=False, description="The key it signs with: never logged.")
    _wallet: Any = private_field(default=None, repr=False, description="The key, as the SDK holds it.")

    def sign(self, action: dict[str, Any], nonce: int, expires_after: int | None) -> dict[str, Any]:
        """An action's signature: valid for that action, that nonce and that expiry alone."""
        from eth_account import Account
        from hyperliquid.utils.signing import sign_l1_action

        if self._wallet is None:
            self._wallet = Account.from_key(self.private_key)
        return sign_l1_action(self._wallet, action, None, nonce, expires_after, self.mainnet)
