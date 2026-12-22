"""What is signed is what Hyperliquid's own SDK would sign: the same actions, byte for
byte, and the same signature. Run where the SDK is installed; skipped elsewhere."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

msgpack = pytest.importorskip("msgpack")
pytest.importorskip("hyperliquid")
pytest.importorskip("eth_account")

from eth_account import Account  # noqa: E402
from hyperliquid.utils.signing import (  # noqa: E402
    order_request_to_order_wire,
    order_wires_to_order_action,
    recover_agent_or_user_from_l1_action,
    sign_l1_action,
)
from hyperliquid.utils.types import Cloid  # noqa: E402
from test_hyperliquid_broker import (  # noqa: E402
    NAME,
    NOW,
    NOW_MS,
    OTHER,
    Hyperliquid,
    market,
    ok,
    trigger,
)

from wexample_remote_market_broker import FillSide, OrderType  # noqa: E402
from wexample_remote_market_broker.classes.hyperliquid_broker import (  # noqa: E402
    HyperliquidBroker,
)
from wexample_remote_market_broker.classes.hyperliquid_signer import (  # noqa: E402
    HyperliquidSigner,
)

# A key made for this test: it holds nothing, anywhere.
KEY = "0x" + "5a" * 32


def make() -> tuple[HyperliquidBroker, Hyperliquid]:
    hyperliquid = Hyperliquid()
    return HyperliquidBroker(address="0x" + "aa" * 20, signer=HyperliquidSigner(private_key=KEY), transport=hyperliquid, clock=lambda: NOW), hyperliquid


def same_bytes(ours: Any, theirs: Any) -> bool:
    """Whether two actions hash alike: the same keys, in the same order, the same values."""
    return msgpack.packb(ours) == msgpack.packb(theirs)


def test_a_stop_and_a_target_are_the_sdk_s_byte_for_byte() -> None:
    broker, hyperliquid = make()
    hyperliquid.exchange += [ok({"resting": {"oid": 1}}), ok({"resting": {"oid": 2}})]

    broker.place_order(trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.01", "95000.123"))
    broker.place_order(trigger(OrderType.TAKE_PROFIT_MARKET, FillSide.BUY, "2.5", "4200.26", symbol="xyz:GOLD"))

    stop = order_wires_to_order_action([order_request_to_order_wire(
        {"coin": "BTC", "is_buy": False, "sz": 0.01, "limit_px": 94525.0, "order_type": {"trigger": {"isMarket": True, "triggerPx": 95000.0, "tpsl": "sl"}}, "reduce_only": True, "cloid": Cloid(f"0x{NAME}")},
        0,
    )])
    target = order_wires_to_order_action([order_request_to_order_wire(
        {"coin": "xyz:GOLD", "is_buy": True, "sz": 2.5, "limit_px": 4221.3, "order_type": {"trigger": {"isMarket": True, "triggerPx": 4200.3, "tpsl": "tp"}}, "reduce_only": True, "cloid": Cloid(f"0x{NAME}")},
        110_001,
    )])
    ours = [sent["action"] for sent in hyperliquid.actions()]
    assert same_bytes(ours[0], stop)
    assert same_bytes(ours[1], target)


def test_an_action_is_signed_as_the_sdk_signs_it_for_its_nonce_and_its_expiry() -> None:
    broker, hyperliquid = make()
    hyperliquid.exchange.append(ok({"filled": {"totalSz": "0.01", "avgPx": "100010.0", "oid": 1}}))
    expires = NOW + timedelta(seconds=15)

    broker.place_order(market(FillSide.BUY, "0.01", expires_at=expires))

    [sent] = hyperliquid.actions()
    wallet = Account.from_key(KEY)
    assert sent["signature"] == sign_l1_action(wallet, sent["action"], None, NOW_MS, NOW_MS + 15_000, True)
    # Hyperliquid reads back, from the signature, who signed — for that expiry alone.
    assert recover_agent_or_user_from_l1_action(sent["action"], sent["signature"], None, sent["nonce"], sent["expiresAfter"], True) == wallet.address
    assert recover_agent_or_user_from_l1_action(sent["action"], sent["signature"], None, sent["nonce"], None, True) != wallet.address


def test_an_order_at_the_market_is_the_sdk_s_byte_for_byte() -> None:
    broker, hyperliquid = make()
    hyperliquid.exchange.append(ok({"filled": {"totalSz": "0.01", "avgPx": "100010.0", "oid": 1}}))

    broker.place_order(market(FillSide.BUY, "0.01"))

    theirs = order_wires_to_order_action([order_request_to_order_wire(
        {"coin": "BTC", "is_buy": True, "sz": 0.01, "limit_px": 105000.0, "order_type": {"limit": {"tif": "Ioc"}}, "reduce_only": False, "cloid": Cloid(f"0x{NAME}")},
        0,
    )])
    assert same_bytes(hyperliquid.actions()[0]["action"], theirs)


def test_taking_off_replacing_and_setting_a_leverage_are_the_sdk_s_byte_for_byte() -> None:
    broker, hyperliquid = make()
    hyperliquid.info["activeAssetData"] = {"leverage": {"type": "cross", "value": 20}}
    hyperliquid.exchange += [ok("success", kind="cancel"), ok("success", kind="cancel"), ok({"resting": {"oid": 3}}), {"status": "ok", "response": {"type": "default"}}]

    broker.cancel_order("ETH", external_id="5151")
    broker.cancel_order("ETH", client_order_id=NAME)
    broker.modify_order("BTC", NAME, trigger(OrderType.STOP_MARKET, FillSide.SELL, "0.01", "96000", name=OTHER))
    broker.set_leverage("ETH", 3)

    # As `Exchange.bulk_cancel`, `bulk_cancel_by_cloid`, `bulk_modify_orders_new` and `update_leverage` build them.
    theirs = [
        {"type": "cancel", "cancels": [{"a": 1, "o": 5151}]},
        {"type": "cancelByCloid", "cancels": [{"asset": 1, "cloid": Cloid(f"0x{NAME}").to_raw()}]},
        {"type": "batchModify", "modifies": [{
            "oid": Cloid(f"0x{NAME}").to_raw(),
            "order": order_request_to_order_wire(
                {"coin": "BTC", "is_buy": False, "sz": 0.01, "limit_px": 95520.0, "order_type": {"trigger": {"isMarket": True, "triggerPx": 96000.0, "tpsl": "sl"}}, "reduce_only": True, "cloid": Cloid(f"0x{OTHER}")},
                0,
            ),
        }]},
        {"type": "updateLeverage", "asset": 1, "isCross": True, "leverage": 3},
    ]
    for sent, expected in zip(hyperliquid.actions(), theirs, strict=True):
        assert same_bytes(sent["action"], expected)


def test_the_key_is_shown_by_nothing() -> None:
    broker, _ = make()

    assert "5a5a" not in repr(broker) + str(broker) + repr(broker.signer)
