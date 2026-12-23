from __future__ import annotations

import base64
import hashlib
import hmac
import re
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from wexample_remote_market_broker.const.kraken import (
    KRAKEN_FAILED,
    KRAKEN_GONE,
    KRAKEN_RATE_LIMITED,
    KRAKEN_RENAMED,
    KRAKEN_SERVICE,
    KRAKEN_SERVICE_REFUSALS,
    KRAKEN_STOP_LOSS,
    KRAKEN_TAKE_PROFIT,
    KRAKEN_TOKENISED_BASE,
    KRAKEN_TOKENISED_CLASS,
)
from wexample_remote_market_broker.enums.order_type import OrderType
from wexample_remote_market_broker.enums.refusal_kind import RefusalKind
from wexample_remote_market_broker.helper.amount import decimal_amount

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

# Its orders in the contract's words: those waiting for a trigger before going to the market, or to a limit.
ORDER_TYPES = {
    "market": OrderType.MARKET,
    "settle-position": OrderType.MARKET,
    KRAKEN_STOP_LOSS: OrderType.STOP_MARKET,
    "trailing-stop": OrderType.STOP_MARKET,
    KRAKEN_TAKE_PROFIT: OrderType.TAKE_PROFIT_MARKET,
    "stop-loss-limit": OrderType.STOP_LIMIT,
    "take-profit-limit": OrderType.STOP_LIMIT,
    "trailing-stop-limit": OrderType.STOP_LIMIT,
}


def kraken_asset_code(name: str, codes: dict[str, str]) -> str:
    """An asset of an account as everyone else writes it: what Kraken's list of its
    assets calls it (`ZUSD` is `USD`, `XXBT` is `BTC`), its own name where the
    list does not have it."""
    return codes.get(name) or KRAKEN_RENAMED.get(name, name)


def kraken_client_order_id(said: Any) -> str | None:
    """A Kraken order's name as its sender gave it; none on an order placed by hand.
    Kraken keeps a name of 32 hexadecimal characters as a number, and may write
    it back with a UUID's dashes: they are taken out."""
    if not said:
        return None
    text = str(said)
    bare = text.replace("-", "").lower()
    return bare if len(bare) == 32 and all(character in "0123456789abcdef" for character in bare) else text


def kraken_deadline(moment: datetime) -> str:
    """A moment as Kraken reads the deadline of a request (RFC 3339), to the second before."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def kraken_errors(said: Any) -> list[str]:
    """What an answer says went wrong: its `error` list, a warning (`W…`) left out."""
    errors = said.get("error") if isinstance(said, dict) else None
    if isinstance(errors, str):
        errors = [errors]
    return [str(error) for error in errors or [] if not str(error).startswith("W")]


def kraken_moment(seconds: Any) -> datetime:
    """The moment Kraken writes as seconds, and fractions of one."""
    return datetime.fromtimestamp(float(seconds), UTC)


def kraken_nonce(moment: datetime) -> int:
    """The time in nanoseconds, to the microsecond, as the PHP adapter writes its own:
    Kraken keeps the greatest a key was sent, and one sent in nanoseconds makes
    every one in microseconds too small."""
    return (moment.astimezone(UTC) - EPOCH) // timedelta(microseconds=1) * 1000


def kraken_order_type(kind: str) -> OrderType:
    return ORDER_TYPES.get(kind, OrderType.LIMIT)


def kraken_pair_query(symbol: str) -> dict[str, str]:
    """How a market is asked by on the public endpoints: by its name, its slash
    taken out (`XBT/USD`, `XBTUSD`); a tokenised share by its class too
    (`AAPLx/USD`), without which Kraken does not find it."""
    query = {"pair": symbol.replace("/", "")}
    if "/" in symbol and re.search(KRAKEN_TOKENISED_BASE, symbol.split("/", 1)[0]):
        query["asset_class"] = KRAKEN_TOKENISED_CLASS
    return query


def kraken_price(price: Decimal, tick: Decimal | None) -> Decimal:
    """A price as its market takes it: the nearest multiple of its tick."""
    if tick is None or tick <= 0:
        return price
    return (price / tick).to_integral_value(rounding=ROUND_HALF_EVEN) * tick


def kraken_refusal_kind(errors: list[str], names_an_order: bool = False) -> RefusalKind | None:
    """What Kraken's words for an action it did not do mean to whoever asked. None
    where they are no refusal: its service down, busy, out of time or failing
    on its side says nothing of whether the action was done. Only an action
    naming an order — taking it off — may say that order is gone: an order
    being placed is not there to be."""
    said = [re.sub(r"\s*:\s*", ":", error.strip().lower()) for error in errors]
    for error in said:
        if any(part in error for part in KRAKEN_FAILED):
            return None
        if error.startswith(KRAKEN_SERVICE) and not any(part in error for part in KRAKEN_SERVICE_REFUSALS):
            return None
    if any(part in error for error in said for part in KRAKEN_RATE_LIMITED):
        return RefusalKind.RATE_LIMITED
    if names_an_order and any(part in error for error in said for part in KRAKEN_GONE):
        return RefusalKind.GONE
    return RefusalKind.OTHER


def kraken_signature(path: str, nonce: str, body: str, secret: str) -> str:
    """What signs a private request: HMAC-SHA512, by the key's private key, of the
    path and the SHA-256 of the nonce and the body, as they are sent. Raises
    ValueError for a private key that is not the base64 text Kraken gives."""
    digest = hashlib.sha256((nonce + body).encode()).digest()
    return base64.b64encode(hmac.new(base64.b64decode(secret, validate=True), path.encode() + digest, hashlib.sha512).digest()).decode()


def kraken_trigger(said: Any) -> Decimal | None:
    """The price an order waits for, where Kraken writes one plainly: none for a
    price told from another (`+5%`), as an order placed by hand may have."""
    text = str(said if said is not None else "").strip()
    if not text or text[0] in "+-#" or text.endswith("%"):
        return None
    try:
        price = decimal_amount(text, "price")
    except ValueError:
        return None
    return price if price > 0 else None
