## Architecture

### A mirror

Every name here is `symfony-remote-market-broker`'s: `AccountFill`, `OrderRequest`, `FillSide`, a PHP `PositionReaderInterface` being `AbstractPositionReader`. What the PHP package does not have yet was added for an engine placing orders: `AccountOrder`, `OrderStatus`, `RefusalKind`, `ActionAllowance`, `AbstractOrderReader`, `AbstractLeverageGateway`, `AbstractAllowanceReader`, `OrderType.TAKE_PROFIT_MARKET`, and on `OrderRequest` a type, a trigger price, `reduce_only`, `client_order_id`, `position_side` and `expires_at`.

### Layout

- src/wexample_remote_market_broker/classes: the capabilities (`abstract_*.py`), what a broker hands back, and the three brokers that are no broker — `PaperBroker`, `FakeBroker`, `FaultyBroker`.
- src/wexample_remote_market_broker/enums, src/wexample_remote_market_broker/exception.
- src/wexample_remote_market_broker/helper/amount.py: what makes an amount a `Decimal`, and writes it back as a broker would.

### The paper account

src/wexample_remote_market_broker/classes/paper_broker.py keeps its account as plain data (`PaperAccountState`): each public method loads it from the ledger, looks at the resting orders against the prices now (`_settle`), does what was asked, and saves it — whatever it ends as, a refusal included: the orders set off on the way are kept.

It holds no clock of its own and no thread: time is `clock`, and prices move only when its `source` is read. A test is therefore a sequence of calls, and says the same thing each time it runs.

Its refusals are worded as Hyperliquid words them, so that what reads a refusal reads the same one on paper.
