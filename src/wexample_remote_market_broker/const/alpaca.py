from __future__ import annotations

ALPACA_NAME = "alpaca"
ALPACA_KEY = "market_broker_alpaca"

# Its trading API: a live account's address, and a paper one's. Each key answers on its own address only.
ALPACA_URL = "https://api.alpaca.markets"
ALPACA_PAPER_URL = "https://paper-api.alpaca.markets"
# Its market data API, read with the same key, whichever the account.
ALPACA_DATA_URL = "https://data.alpaca.markets"
ALPACA_CURRENCY = "USD"

# The headers a request is signed with: the key's id and its secret.
ALPACA_KEY_HEADER = "APCA-API-KEY-ID"
ALPACA_SECRET_HEADER = "APCA-API-SECRET-KEY"

# The feed a share's last trade is read on: the one a free plan reads live.
ALPACA_STOCK_FEED = "iex"

# An asset's class, where it is a crypto: a pair, `BTC/USD`, where a share is a ticker, `SPY`.
ALPACA_CRYPTO_CLASS = "crypto"
ALPACA_PAIR_SEPARATOR = "/"

# The smallest order on a share sold in fractions, in dollars; the most Alpaca lends on a marginable one.
ALPACA_FRACTIONAL_NOTIONAL = "1"
ALPACA_MARGINABLE_LEVERAGE = "4"

# Its published fees, its API not saying them: no commission on shares, a first tier on cryptos.
ALPACA_STOCK_MAKER_RATE = "0"
ALPACA_STOCK_TAKER_RATE = "0"
ALPACA_CRYPTO_MAKER_RATE = "0.0015"
ALPACA_CRYPTO_TAKER_RATE = "0.0025"

# The activities one answer holds at most, and the orders: a full one asks for the next.
ALPACA_ACTIVITIES_PAGE = 100
ALPACA_ORDERS_PAGE = 500

# The decimals a quantity has there at most: what is past them, Alpaca cuts off without a word.
ALPACA_QUANTITY_DECIMALS = 9

# The decimals a share's stop or limit price has at most: two from a dollar up, four under it.
ALPACA_PRICE_DECIMALS = 2
ALPACA_PENNY_PRICE_DECIMALS = 4

# Its orders' types and how long they stay.
ALPACA_MARKET = "market"
ALPACA_LIMIT = "limit"
ALPACA_STOP = "stop"
ALPACA_STOP_LIMIT = "stop_limit"
ALPACA_TRAILING_STOP = "trailing_stop"
ALPACA_DAY = "day"
ALPACA_GTC = "gtc"

# How an order stands there. The five it ends by, each for good; the others, where it is still at Alpaca.
ALPACA_STATUS_FILLED = "filled"
ALPACA_STATUS_REJECTED = "rejected"
ALPACA_ENDED = ("filled", "canceled", "expired", "replaced", "rejected")
ALPACA_OPEN = (
    "new",
    "partially_filled",
    "done_for_day",
    "pending_cancel",
    "pending_replace",
    "accepted",
    "pending_new",
    "accepted_for_bidding",
    "pending_review",
    "stopped",
    "suspended",
    "calculated",
    "held",
)

# What its answer to an order asked by its sender's name says, with HTTP 404, of a name it never heard:
# both parts, or the 404 is of something else — an address that is not its own.
ALPACA_UNKNOWN_ORDER = ("order", "not found")

# The statuses that say no: asked too much; of an order named, that it is not there, or can no longer be taken off.
ALPACA_HTTP_RATE_LIMITED = 429
ALPACA_HTTP_NOT_FOUND = 404
ALPACA_HTTP_UNPROCESSABLE = 422
