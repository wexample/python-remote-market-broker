## Architecture

### A mirror

Every name here is `symfony-remote-market-broker`'s: `AccountFill`, `OrderRequest`, `FillSide`, a PHP `PositionReaderInterface` being `AbstractPositionReader`. What the PHP package does not have yet was added for an engine placing orders: `AccountOrder`, `OrderStatus`, `RefusalKind`, `ActionAllowance`, `AbstractOrderReader`, `AbstractLeverageGateway`, `AbstractAllowanceReader`, `OrderType.TAKE_PROFIT_MARKET`, and on `OrderRequest` a type, a trigger price, `reduce_only`, `client_order_id`, `position_side` and `expires_at`; on `AccountFill`, `settlement`.

### Layout

- src/wexample_remote_market_broker/classes: the capabilities (`abstract_*.py`), what a broker hands back, and the three brokers that are no broker — `PaperBroker`, `FakeBroker`, `FaultyBroker`.
- src/wexample_remote_market_broker/enums, src/wexample_remote_market_broker/exception.
- src/wexample_remote_market_broker/helper/amount.py: what makes an amount a `Decimal`, and writes it back as a broker would.

### Hyperliquid

src/wexample_remote_market_broker/classes/hyperliquid_broker.py asks two addresses: `/info`, readings by the account's address, and `/exchange`, actions signed by src/wexample_remote_market_broker/classes/hyperliquid_signer.py. `_info()` weighs a reading before it leaves; `_act()` signs, sends, and raises a refusal only where Hyperliquid answered no.

The signature is the SDK's own (`sign_l1_action`), and the actions are built here, their keys in the SDK's order: Hyperliquid hashes an action as it is packed, key after key. tests/test_hyperliquid_signing.py packs each action beside the SDK's and compares the bytes, and reads the signer back from a signature; it runs where the SDK is installed and is skipped elsewhere. tests/test_hyperliquid_broker.py needs no SDK: a scripted Hyperliquid answers with the shape of the real answers, a `triggered` stop among them.

A market's number in an action is its place on its exchange, delisted ones counted, a builders' exchange starting at 110 000 and each next one 10 000 further: `_list_markets()` keeps it with the market, for an hour.

### The paper account

src/wexample_remote_market_broker/classes/paper_broker.py keeps its account as plain data (`PaperAccountState`): each public method loads it from the ledger, looks at the resting orders against the prices now (`_set_off`), does what was asked, and saves it — whatever it ends as, a refusal included: the orders set off on the way are kept. `settle_market` alone does not look at them: it is asked as a market changes price altogether, and a stop would be executed at the new one.

It holds no clock of its own and no thread: time is `clock`, and prices move only when its `source` is read. A test is therefore a sequence of calls, and says the same thing each time it runs.

Its refusals are worded as Hyperliquid words them, so that what reads a refusal reads the same one on paper.
