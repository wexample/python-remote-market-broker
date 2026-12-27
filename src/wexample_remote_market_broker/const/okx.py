from __future__ import annotations

OKX_NAME = "okx"
OKX_KEY = "market_broker_okx"

# Where an account is asked by default: one opened in the European Economic Area answers on `eea.okx.com` only.
OKX_URL = "https://www.okx.com"

# What an account's worth and its fee rates are said in.
OKX_CURRENCY = "USD"

# Its kinds of instrument. Its markets are listed in the first two — what an account buys outright, and its
# perpetuals —; an account's positions, fills and orders are read, and its orders placed, on the swaps alone.
OKX_SPOT = "SPOT"
OKX_SWAP = "SWAP"
OKX_FUTURES = "FUTURES"
OKX_LISTED_TYPES = (OKX_SPOT, OKX_SWAP)
OKX_ACCOUNT_TYPES = (OKX_SWAP,)

# An instrument traded now (`state`): the only ones listed as markets.
OKX_INSTRUMENT_LIVE = "live"

# A swap whose contract is worth so much of its asset (`ctVal`): the only kind a size in contracts is brought to
# the asset for. An inverse one is worth so many dollars.
OKX_LINEAR = "linear"

# The rows a page of fills, of resting orders, holds at most: a full one asks for the next.
OKX_FILLS_PAGE = 100
OKX_ORDERS_PAGE = 100

# An answer's `code` when nothing is wrong, and an order's own (`sCode`).
OKX_OK = "0"

# The codes saying the account asked too much, or OKX had too much to do: asked later, the same may go through.
OKX_RATE_LIMITED = ("50011", "50013", "50040", "50061")

# The codes saying the order named is no longer there: filled, taken off, set off, never placed.
# Its words for a request reaching it past its deadline (`expTime`): not looked at.
OKX_EXPIRED = ("50037",)
OKX_GONE = ("51063", "51400", "51401", "51402", "51405", "51410", "51412", "51416", "51503", "51603")

# The code of a reading that names an order OKX does not know.
OKX_NOT_FOUND = ("51603",)

# The codes that say nothing of whether what was asked was done — a timeout, a system error —, whatever status
# they come with: `50004` comes with HTTP 400. `51412` is one of them when it says the cancellation timed out, and
# an order gone when it says the order was set off.
OKX_UNKNOWN = ("50001", "50004", "50026", "51054", "51149")
OKX_AMBIGUOUS = "51412"
OKX_TIMED_OUT = "timed out"

# The codes saying an order already rests under the name given: nothing new was placed, and one is there.
OKX_NAMED_ALREADY = ("50071", "51016", "51065")

# How an account holds positions (`posMode`), and how an order says which side it trades (`posSide`).
OKX_HEDGE_MODE = "long_short_mode"
OKX_NET = "net"
OKX_LONG = "long"
OKX_SHORT = "short"

# An order at the market on a swap: taken at once within the exchange's price limits, what is left dropped.
OKX_MARKET_IOC = "optimal_limit_ioc"
OKX_MARKET_TYPES = ("market", OKX_MARKET_IOC)

# A price given to an order waiting for a trigger so that it goes to the market once set off.
OKX_AT_MARKET = "-1"

# How a plain order stands (`state`).
OKX_STATE_LIVE = "live"
OKX_STATE_PARTIAL = "partially_filled"
OKX_STATE_FILLED = "filled"

# The orders waiting for a price (algo orders): a stop or a target (`conditional`), both in one (`oco`), a
# trigger, a trailing stop. Asked one kind a request — a list of kinds would put a comma in what is signed.
OKX_CONDITIONAL = "conditional"
OKX_OCO = "oco"
OKX_TRIGGER = "trigger"
OKX_TRAILING = "move_order_stop"
OKX_ALGO_TYPES = (OKX_CONDITIONAL, OKX_OCO, OKX_TRIGGER, OKX_TRAILING)

# How one of them stands: waiting, taken off, or set off — its order placed (`effective`) or not (`order_failed`).
OKX_ALGO_WAITING = ("live", "pause")
OKX_ALGO_CANCELED = "canceled"
OKX_ALGO_FAILED = "order_failed"

# What a key may do when it only reads (`perm`).
OKX_READ_ONLY = "read_only"

# The name an order may be given: letters and figures, thirty-two at most.
OKX_NAME_PATTERN = r"[A-Za-z0-9]{1,32}"
