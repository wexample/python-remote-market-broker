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
- **Refusals.** Hyperliquid's own words, with what they mean: `rate_limited` for an account past its allowance of actions, `gone` for an order taken off or replaced that is no longer there. An answer that did not come, or cannot be read, is no refusal.
- **Weight.** Hyperliquid allows an address 1200 a minute, most readings weighing 20. The account asks within `weight_per_minute` (600) — the processes of one address share its allowance, each given its share — and fails a reading past it: `BrokerThrottledException`, nothing asked — no silence of Hyperliquid's. A reading of several requests — the positions or the resting orders of each exchange, the markets listed — is weighed whole before its first: it goes whole or not at all, and one that did not go has spent nothing. The upper part of the share alone is for the readings that can wait: `can_spare_reading()` is false once `spare_above` (half) or less is left, kept for those that cannot. Actions are never held back.

An exchange's prices are kept `prices_seconds` (one second): an order sized at a price and bounded off it asks once, and so does a simulated account looking at its resting orders each time it is asked something.

Prices are put on what Hyperliquid takes — five significant figures, no more decimals than six less the market's size decimals —; a size its market does not count is refused before anything is sent.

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
