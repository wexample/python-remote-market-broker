## Brokers

A broker is an account held at a broker or an exchange. What it offers is said by the capabilities it takes, each an abstract class without a field — a class built on another base takes them as mixins:

| Capability | What it gives |
|---|---|
| `AbstractAccountBalanceReader` | `read_balance()`: its worth now |
| `AbstractPositionReader` | `read_positions()`: what it holds, whoever opened it |
| `AbstractFillReader` | `read_fills(date_from, date_to)`: its executions, whoever placed the orders |
| `AbstractPriceReader` | `read_price(symbol)`, `read_prices(symbols)` |
| `AbstractMarketListReader` | `read_markets()`: what it lists, and by which steps |
| `AbstractFeeReader` | `read_fees(kind)` |
| `AbstractCapabilityReader` | `read_capabilities()`: what its accounts may do |
| `AbstractOrderGateway` | `place_order()`, `cancel_order()`, `modify_order()` |
| `AbstractOrderReader` | `read_order(symbol, client_order_id)`, `read_open_orders()` |
| `AbstractLeverageGateway` | `read_leverage(symbol)`, `set_leverage(symbol, leverage)` |
| `AbstractAllowanceReader` | `read_allowance()`: how many actions it sent, how many it may |
| `AbstractReadingBudget` | `can_spare_reading()`: whether a reading that can wait may be asked now |

## What a broker hands back

Provider-neutral objects, their amounts, prices and quantities `Decimal`: `AccountBalance`, `AccountPosition`, `AccountFill`, `AccountOrder`, `ListedMarket`, `BrokerFees`, `BrokerCapabilities`, `ActionAllowance`. An amount is built from a `Decimal`, an `int` or the decimal text a broker sends; a `float` is refused, having already rounded.

## Orders

An `OrderRequest` is so much of a symbol bought or sold: now (`OrderType.MARKET`), or once its market reaches `trigger_price` — a stop (`STOP_MARKET`) or a target (`TAKE_PROFIT_MARKET`). `reduce_only` asks the broker never to let it open or grow a position.

`client_order_id` is the sender's own name for the order: what it is read back by, whatever became of the answer. Give one to every order.

`expires_at` is until when the request may still be taken: a broker receiving it later refuses it. A sender left without an answer can then say, once that moment is past and the broker still knows nothing of the order, that it never will — and only then send another.

How a call to `AbstractOrderGateway` ends is the contract:

- it returns: done — an `AccountOrder` says how the order stands (`OrderStatus`: `open`, `filled`, `cancelled`, `refused`);
- it raises `BrokerRefusalException`: the broker answered no, nothing was done. Its `kind` (`RefusalKind`) says what that means — `rate_limited`, asked later it may go through; `gone`, the order named is no longer there; `other`;
- it raises any other `BrokerException`: no answer that can be read. The order may or may not be at the broker: `read_order()` before sending anything again.

## Paper accounts

`PaperBroker(source=broker)` is a simulated account at `broker`: every capability above, on the prices — and, where it offers them, the fees, markets and capabilities — of its `source`. Nothing is sent.

```python
paper = PaperBroker(source=FakeBroker(prices={"BTC": Decimal("100")}))
paper.place_order(OrderRequest(symbol="BTC", side=FillSide.BUY, quantity="1", client_order_id="a1"))
```

An order at the market is executed at once at the price read. One waiting for a trigger rests until the price reaches it: nothing runs by itself, the account's resting orders are looked at each time it is read or acted on.

It refuses what a broker refuses, in Hyperliquid's words: an order under its market's smallest, a trigger its price has already passed, an order that only reduces with nothing to reduce, a leverage past the market's most. Set `allowance` and it counts its actions, one more earned by unit of currency traded, and past them takes one every ten seconds. Set `liquidity` for a market and an order there is filled in pieces. `position_mode=PositionMode.HEDGE` keeps a long and a short side by side.

A broker sometimes settles a market itself: a share that splits, a contract that ends. It closes every position there at one price, at no fee, takes every order off, and keeps the market halted until it reopens. The prices a paper account reads do not tell it — whoever knows of it does:

```python
paper.settle_market("xyz:SNDK", Decimal("755.16"))   # what was closed, each a fill told `settlement`
paper.halted.add("xyz:SNDK")                         # no order taken there until it is taken out of it
```

Its state is kept by a ledger (`AbstractPaperLedger`): in memory by default (`InMemoryPaperLedger`); an app stores `PaperAccountState.to_dict()` where it likes. `seed(positions)` makes an account never opened hold what it held before it was simulated here; one already opened is left as it is.

## Hyperliquid

`HyperliquidBroker` is an account's perpetuals at Hyperliquid, on its main exchange and on the builders' (`dexes`, `("", "xyz")` unless said): every capability above but the balance. It is a wexample-api gateway and a wexample-remote remote (`market_broker_hyperliquid`): each request goes through its `transport`.

```python
broker = HyperliquidBroker(
    address="0x…",                                   # the account: what is read
    signer=HyperliquidSigner(private_key="0x…"),     # what signs its actions; needs the `hyperliquid` extra
    transport=ReportingTransport(remote_key=HyperliquidBroker.KEY, reporter=reporter),
)
```

Without a `signer` it is an account read: every action raises `BrokerNotConfiguredException` and nothing is sent — no key is there to sign with. The key is an account's own, or an API wallet's the account approved, which trades and can neither transfer nor withdraw; it is kept out of everything the objects print of themselves.

What it does with the contract:

- **Names.** An order is named after its `client_order_id` — 32 hexadecimal characters, Hyperliquid's `cloid` — and read back by it (`read_order`); a name Hyperliquid never heard of is `None`. Its fills carry that name too.
- **Expiry.** `OrderRequest.expires_at` is signed into the action: past it, Hyperliquid refuses it.
- **At the market.** A limit taken at once or dropped, priced `slippage` (5 %) off the mid, as Hyperliquid's own interface sends it. What the book did not take comes back `cancelled`, with what was filled.
- **Waiting for a trigger.** A stop or a target is a market order once set off, bounded `trigger_slippage` (0.5 %) past its trigger. Set off, Hyperliquid says it `triggered`, whatever it then traded: what was filled of it is read from the account's fills, and one that found no taker within `triggered_grace` is `cancelled`.
- **What an order traded.** Its fills, never what its status lets suppose. An order only reducing stops at what the account holds — two stops set off together for more than it holds, the second trades what is left — and Hyperliquid says it `filled` all the same: it comes back `cancelled`, with what it traded. Ended a moment ago with less than it asked, it is still `open`: its fills may be on their way (`triggered_grace`).
- **A market settled.** A fill Hyperliquid made itself — the market halted and settled whole, as a builder does of a share that splits — comes with `settlement` true. Its `order_id` is none of the account's, and it carries no name.
- **Refusals.** Hyperliquid's own words, with what they mean: `rate_limited` for an account past its allowance of actions, `gone` for an order taken off or replaced that is no longer there. An answer that did not come, or cannot be read, is no refusal.
- **Weight.** Hyperliquid allows an address 1200 a minute, most readings weighing 20. The account asks within `weight_per_minute` (600) — the processes of one address share its allowance, each given its share — and fails a reading past it: `BrokerThrottledException`, nothing asked — no silence of Hyperliquid's. A reading of several requests — the positions or the resting orders of each exchange, the markets listed — is weighed whole before its first: it goes whole or not at all, and one that did not go has spent nothing. The upper part of the share alone is for the readings that can wait: `can_spare_reading()` is false once `spare_above` (half) or less is left, kept for those that cannot. Actions are never held back.

An exchange's prices are kept `prices_seconds` (one second): an order sized at a price and bounded off it asks once, and so does a simulated account looking at its resting orders each time it is asked something.

Prices are put on what Hyperliquid takes — five significant figures, no more decimals than six less the market's size decimals —; a size its market does not count is refused before anything is sent.

## OKX, Kraken, Alpaca

Three more accounts on the same contract, their readings ported from the PHP adapters (`symfony-remote-market-broker-okx`, `-kraken`, `-alpaca`) — the same endpoints, the same names of markets. Each is built with the account's keys and refuses every call that needs them as not configured without (`BrokerNotConfiguredException`), nothing sent.

**What is proven.** Their readings were run against real accounts; their tests exercise every action on a scripted transport. **Not one real order was ever sent through them**: until one is — an application's smoke test, a handful of orders as small as the broker takes them — their orders are written, not proven, and an application should hold no real account on them.

| | `OkxBroker` | `KrakenBroker` | `AlpacaBroker` |
|---|---|---|---|
| Keys | `api_key`, `api_secret`, `passphrase`; `url` (OKX serves accounts from several domains), `position_mode`, `margin_mode`, `demo` | `api_key`, `api_secret`; `quote_currency` (`USD`) | `api_key`, `api_secret`; `base_url` (a paper key answers on `paper-api.alpaca.markets` only) |
| Markets listed | Spot pairs and swaps, under OKX's names (`BTC-USDT`, `BTC-USDT-SWAP`) | Spot pairs, as Kraken's websocket names them (`XBT/USD`) | Shares (`SPY`); a share sold in fractions counted to nine decimals |
| Orders placed on | Linear perpetual swaps only; a spot pair is refused before anything is sent | Spot; nothing sold short | Shares |
| Quantities | In the base asset: OKX's sizes in contracts (`ctVal`) brought to it both ways | In the base asset | In shares |
| Positions | Its swaps' | What the account holds of each asset, read as a long position on that asset's market against `quote_currency`; cash is none | Its positions |
| An order's name | `clOrdId`, or `algoClOrdId` for one waiting for a trigger; read back by either | `cl_ord_id` | `client_order_id` |
| At the market | Taken at once within OKX's price limits, the rest dropped; what it traded read back | Read back by its id before anything is answered | Comes back `open`: Alpaca fills after it answers, and waits for the open when the market is closed |
| Waiting for a trigger | An algo order (`conditional`), a market order once set off | `stop-loss`, `take-profit` | A `stop`; a target is a `limit` order at its trigger, Alpaca having none going to the market once touched |
| Only reducing | `reduceOnly` | No such flag: a sale sells what is held | No such flag |
| The request's deadline | `expTime` | `deadline` | None |
| Replacing a resting order | Taken off, then placed anew: refused as `gone` once the first is done | The same | In one action, under a new name |
| Also | Leverage read and set (`AbstractLeverageGateway`) | Fees asked in the quote currency, so that what is bought is what is held | The account's own shorting and leverage as its capabilities |

What an engine should know of Alpaca before holding an account there: a stop and a target cannot both rest on the same shares (the second is refused); an order opposite a resting one is refused as a wash trade; a fraction of a share takes orders for the day only; and with no order only reducing, a stop left after its position is gone can open a short.

## Testing against a broker that fails

`FakeBroker` gives every reading from memory: set its `prices`, `markets`, `fees`, or make it `unreachable`.

`FaultyBroker(broker=paper)` is the broker it wraps, but for the calls a test scripted:

```python
faulty.refuse("place_order", "Too many requests.", RefusalKind.RATE_LIMITED)  # the broker says no
faulty.fail("place_order")                # the request never arrives
faulty.fail("place_order", after=True)    # the order is placed, the answer lost
faulty.throttle("read_positions")         # the account has read its share: not asked
faulty.spare = False                      # no reading that can wait may go
```
