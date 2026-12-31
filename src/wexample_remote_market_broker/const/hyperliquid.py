from __future__ import annotations

HYPERLIQUID_NAME = "hyperliquid"
HYPERLIQUID_KEY = "market_broker_hyperliquid"
HYPERLIQUID_URL = "https://api.hyperliquid.xyz"
HYPERLIQUID_CURRENCY = "USDC"

# The smallest order Hyperliquid takes, in USDC, on every market.
HYPERLIQUID_MIN_NOTIONAL = "10"

# The exchanges an account is read and traded on: the main perpetuals' one, named by nothing, and the builders'
# one its markets beyond crypto are on.
HYPERLIQUID_MAIN_DEX = ""
HYPERLIQUID_BUILDER_DEX = "xyz"

# Where a builders' exchange's markets are numbered from, the first of them; ten thousand further each next one.
HYPERLIQUID_BUILDER_ASSET_OFFSET = 110_000
HYPERLIQUID_BUILDER_ASSET_STEP = 10_000

# What a reading weighs of what Hyperliquid allows an address a minute (1200): 2 for these, 20 for any other,
# and one more by so many items answered for a few.
HYPERLIQUID_LIGHT_INFO_TYPES = ("l2Book", "allMids", "clearinghouseState", "orderStatus", "spotClearinghouseState", "exchangeStatus")
HYPERLIQUID_LIGHT_WEIGHT = 2
HYPERLIQUID_INFO_WEIGHT = 20
HYPERLIQUID_WEIGHT_PER_MINUTE = 1200

# The fills one answer holds at most: a full one asks for the next.
HYPERLIQUID_FILLS_PAGE = 2000

# What a fill says it did (`dir`) when no order of the account's made it: its market halted and settled whole, the
# position closed at the settlement's price — a share that splits, a market taken off.
HYPERLIQUID_SETTLEMENT = "Settlement"

# What Hyperliquid says of an account that sent more than it allows, and of an order it no longer holds.
HYPERLIQUID_RATE_LIMITED = ("too many cumulative requests", "rate limited")
HYPERLIQUID_GONE = ("never placed", "already canceled", "already cancelled", "filled", "cannot modify")
# An action signed with a moment it may be taken until (`expiresAfter`), reaching it later.
HYPERLIQUID_EXPIRED = ("already expired",)

# How an order stands there (`orderStatus`), beyond `open` and `filled`: set off, its fills say what it traded.
HYPERLIQUID_STATUS_OPEN = "open"
HYPERLIQUID_STATUS_FILLED = "filled"
HYPERLIQUID_STATUS_TRIGGERED = "triggered"
HYPERLIQUID_STATUS_UNKNOWN = "unknownOid"

# Its names for the orders waiting for a trigger.
HYPERLIQUID_STOP_MARKET = "Stop Market"
HYPERLIQUID_TAKE_PROFIT_MARKET = "Take Profit Market"
HYPERLIQUID_STOP_LIMIT = "Stop Limit"
HYPERLIQUID_TAKE_PROFIT_LIMIT = "Take Profit Limit"
