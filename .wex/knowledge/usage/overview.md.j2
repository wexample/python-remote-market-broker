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

Its state is kept by a ledger (`AbstractPaperLedger`): in memory by default (`InMemoryPaperLedger`); an app stores `PaperAccountState.to_dict()` where it likes.

## Testing against a broker that fails

`FakeBroker` gives every reading from memory: set its `prices`, `markets`, `fees`, or make it `unreachable`.

`FaultyBroker(broker=paper)` is the broker it wraps, but for the calls a test scripted:

```python
faulty.refuse("place_order", "Too many requests.", RefusalKind.RATE_LIMITED)  # the broker says no
faulty.fail("place_order")                # the request never arrives
faulty.fail("place_order", after=True)    # the order is placed, the answer lost
```
