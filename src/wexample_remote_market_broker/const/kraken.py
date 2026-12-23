from __future__ import annotations

KRAKEN_NAME = "kraken"
KRAKEN_KEY = "market_broker_kraken"
KRAKEN_URL = "https://api.kraken.com"

# What an account's holdings are counted against unless said, as everyone writes the dollar.
KRAKEN_QUOTE = "USD"

# The currencies an account holds as cash, as everyone writes them: Kraken's fiat. Held, none of them is a position.
KRAKEN_CASH = ("USD", "EUR", "GBP", "CAD", "JPY", "CHF", "AUD", "AED")

# Kraken's own names for two cryptos, and what everyone else calls them.
KRAKEN_RENAMED = {"XBT": "BTC", "XDG": "DOGE"}

# The classes of asset its pairs are listed by, asked one at a time, and the kind of market each is.
KRAKEN_ASSET_CLASSES = {"currency": "spot", "tokenized_asset": "stock"}

# The class a tokenised share is asked by: its base ends as Kraken names them (`NVDAx`, `NVDASPV`).
KRAKEN_TOKENISED_CLASS = "tokenized_asset"
KRAKEN_TOKENISED_BASE = r"(x|SPV)$"

# The one status of a pair an order may be placed on at the market.
KRAKEN_PAIR_ONLINE = "online"

# The pair an account's fees are read on, and Kraken's published first tier, charged an account whose key is absent.
KRAKEN_FEE_REFERENCE = "XBTUSD"
KRAKEN_PUBLISHED_MAKER = "0.0025"
KRAKEN_PUBLISHED_TAKER = "0.004"

# The trades a page of the history holds: a full one asks for the next.
KRAKEN_FILLS_PAGE = 50

# Its orders, as it names them.
KRAKEN_MARKET = "market"
KRAKEN_STOP_LOSS = "stop-loss"
KRAKEN_TAKE_PROFIT = "take-profit"
KRAKEN_TRIGGERED = ("stop-loss", "take-profit", "stop-loss-limit", "take-profit-limit", "trailing-stop", "trailing-stop-limit")
KRAKEN_BUY = "buy"
KRAKEN_SELL = "sell"

# The flag that has an order's fee paid in the quote currency: what is bought is then what is held.
KRAKEN_FEE_IN_QUOTE = "fciq"

# How an order stands there: still at Kraken, or ended.
KRAKEN_STATUSES_OPEN = ("pending", "open")
KRAKEN_STATUSES_ENDED = ("closed", "canceled", "expired")

# Why an order ended with less than it asked, where Kraken gives no reason of its own.
KRAKEN_NOT_FILLED_WHOLE = "not filled whole"

# How far ahead Kraken takes the `deadline` of a request at most, in seconds (and no nearer than two).
KRAKEN_DEADLINE_MOST = 60

# What Kraken says of an account that asked too much, and of an order it no longer holds.
KRAKEN_RATE_LIMITED = ("rate limit exceeded", "too many requests", "throttled", "temporary lockout")
KRAKEN_GONE = ("unknown order",)

# What it says when it did not get to an answer rather than said no — its service down, busy, out of time, failing on its
# side: « the order may have been placed despite the timeout », its own guide says of a deadline elapsed. Every error of
# its service is one, but those that do say no: a market that takes no such order now, an account throttled.
KRAKEN_SERVICE = "eservice:"
KRAKEN_SERVICE_REFUSALS = ("market in ", "throttled")
KRAKEN_FAILED = ("internal error",)
