from __future__ import annotations

import base64
import calendar
import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any
from urllib.parse import urlencode

from wexample_remote_market_broker.const.okx import (
    OKX_AMBIGUOUS,
    OKX_AT_MARKET,
    OKX_CONDITIONAL,
    OKX_EXPIRED,
    OKX_GONE,
    OKX_HEDGE_MODE,
    OKX_LINEAR,
    OKX_LONG,
    OKX_NAMED_ALREADY,
    OKX_OCO,
    OKX_RATE_LIMITED,
    OKX_SHORT,
    OKX_SPOT,
    OKX_SWAP,
    OKX_TIMED_OUT,
    OKX_TRAILING,
    OKX_TRIGGER,
    OKX_UNKNOWN,
)
from wexample_remote_market_broker.enums.order_type import OrderType
from wexample_remote_market_broker.enums.position_mode import PositionMode
from wexample_remote_market_broker.enums.position_side import PositionSide
from wexample_remote_market_broker.enums.refusal_kind import RefusalKind
from wexample_remote_market_broker.helper.amount import decimal_amount

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def okx_closes(side: str, position_side: PositionSide | None) -> bool:
    """Whether an order closes the side it trades on an account holding both: a sale
    of the long one, a purchase of the short one. OKX never lets such an order
    open or grow a position, whatever it is told."""
    if position_side is None:
        return False
    return (side == "sell") == (position_side is PositionSide.LONG)


def okx_contract(instrument: dict[str, Any]) -> Decimal | None:
    """How much of its asset one contract of a swap is worth (`ctVal`): what brings
    a size in contracts to the asset. None for a swap that says no such thing —
    an inverse one, worth so many dollars a contract, whose size in its asset
    moves with its price —, or says it with a multiplier (`ctMult`) other than
    one, which OKX's own formulas for a swap leave out."""
    value = okx_decimal(instrument.get("ctVal"))
    if value is None or instrument.get("ctType") != OKX_LINEAR:
        return None
    base = okx_pair(instrument)[0]
    if (instrument.get("ctValCcy") or base) != base:
        return None
    multiplier = okx_decimal(instrument.get("ctMult"))
    if multiplier is not None and decimal_amount(multiplier, "ctMult") != 1:
        return None
    contract = decimal_amount(value, "ctVal")
    return contract if contract > 0 else None


def okx_contracts(quantity: Decimal, contract: Decimal, lot: Decimal | None) -> Decimal | None:
    """A quantity of an asset as so many contracts of its swap; None when it is no
    whole number of the lots the swap counts by — nothing is rounded here."""
    contracts = quantity / contract
    if contracts <= 0 or contracts * contract != quantity:
        return None
    if lot is not None and lot > 0 and contracts % lot != 0:
        return None
    return contracts


def okx_decimal(value: Any) -> str | None:
    """A value OKX sends, as text; none for the empty text it sends for one it has not."""
    return None if value is None or value == "" else str(value)


def okx_instrument_type(symbol: str) -> str:
    """The kind of instrument a name says: a pair (`BTC-USDT`), a swap (`BTC-USDT-SWAP`), or another."""
    parts = symbol.split("-")
    if len(parts) == 2:
        return OKX_SPOT
    return OKX_SWAP if parts[-1] == OKX_SWAP else ""


def okx_is_unknown(code: str, words: str) -> bool:
    """Whether a code says nothing of whether what was asked was done."""
    return code in OKX_UNKNOWN or (code == OKX_AMBIGUOUS and OKX_TIMED_OUT in words.lower())


def okx_milliseconds(moment: datetime) -> int:
    """A moment as OKX counts it: whole milliseconds since 1970, no float in between."""
    return calendar.timegm(moment.utctimetuple()) * 1000 + moment.microsecond // 1000


def okx_moment(milliseconds: Any) -> datetime:
    return EPOCH + timedelta(milliseconds=int(milliseconds))


def okx_named_already(code: str) -> bool:
    return code in OKX_NAMED_ALREADY


def okx_pair(instrument: dict[str, Any]) -> tuple[str, str]:
    """What a swap trades and what it is priced in, by its underlying (`BTC-USDT`)."""
    parts = str(instrument.get("uly") or instrument.get("instFamily") or "").split("-")
    return parts[0], parts[1] if len(parts) > 1 else ""


def okx_position_mode(account: dict[str, Any]) -> PositionMode:
    """How an account holds positions (`posMode`): a long and a short side by side, else their sum."""
    return PositionMode.HEDGE if account.get("posMode") == OKX_HEDGE_MODE else PositionMode.NET


def okx_position_side(value: Any) -> PositionSide | None:
    """The side an order or a position says it is on (`posSide`); none on an account holding their sum."""
    if value == OKX_LONG:
        return PositionSide.LONG
    return PositionSide.SHORT if value == OKX_SHORT else None


def okx_query(query: dict[str, Any]) -> str:
    """A request's query as it is signed and sent, what has no value left out."""
    return urlencode({name: value for name, value in query.items() if value is not None})


def okx_refusal_kind(code: str, status: int = 200) -> RefusalKind:
    """What OKX's code for a refusal means to whoever asked."""
    if status == 429 or code in OKX_RATE_LIMITED:
        return RefusalKind.RATE_LIMITED
    if code in OKX_EXPIRED:
        return RefusalKind.EXPIRED
    return RefusalKind.GONE if code in OKX_GONE else RefusalKind.OTHER


def okx_signature(secret: str, timestamp: str, method: str, request_path: str, body: str = "") -> str:
    """A request's signature: its moment, its method, its path — query included —
    and its body, one after the other, under the key's secret."""
    signed = f"{timestamp}{method.upper()}{request_path}{body}".encode()
    return base64.b64encode(hmac.new(secret.encode(), signed, hashlib.sha256).digest()).decode()


def okx_tick(price: Decimal, tick: Decimal | None) -> Decimal:
    """A price on its market's tick: the nearest one."""
    if tick is None or tick <= 0:
        return price
    return (price / tick).to_integral_value(rounding=ROUND_HALF_EVEN) * tick


def okx_timestamp(moment: datetime) -> str:
    """A moment as a request states it: UTC, to the millisecond (`2020-12-08T09:08:57.715Z`)."""
    moment = moment.astimezone(UTC)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z"


def okx_trigger_of(order: dict[str, Any]) -> tuple[OrderType, str | None]:
    """What an order waiting for a price is, and the price it waits for. A stop or a
    target goes to the market once set off when its order's price is `-1`, to
    a limit otherwise; one holding both a stop and a target is told by its
    stop."""
    kind = order.get("ordType")

    def waits(price: Any, market: OrderType) -> OrderType:
        return market if okx_decimal(price) == OKX_AT_MARKET else OrderType.STOP_LIMIT

    if kind in (OKX_CONDITIONAL, OKX_OCO):
        stop, target = okx_decimal(order.get("slTriggerPx")), okx_decimal(order.get("tpTriggerPx"))
        if stop is not None:
            return waits(order.get("slOrdPx"), OrderType.STOP_MARKET), stop
        if target is not None:
            return waits(order.get("tpOrdPx"), OrderType.TAKE_PROFIT_MARKET), target
        return OrderType.LIMIT, None
    if kind == OKX_TRIGGER:
        return waits(order.get("ordPx"), OrderType.STOP_MARKET), okx_decimal(order.get("triggerPx"))
    if kind == OKX_TRAILING:
        return OrderType.STOP_MARKET, okx_decimal(order.get("moveTriggerPx"))
    return OrderType.STOP_LIMIT, None
