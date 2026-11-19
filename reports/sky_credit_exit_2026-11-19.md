# SKY collateral supporting stUSDS on November 19, 2026

At **Ethereum block 26,446,457, November 19, 2026, 03:32:23 UTC**, the current SKY credit book has **9,149,116,600.441103 SKY in 39 indebted positions**, supporting **161,947,156.600100 USDS of accrued debt**. These positions belong to 36 distinct owner addresses. Several addresses may share an economic owner. The collateral's marginal pool value is **447.991m USDS**, or **276.63%** of debt. A marginal mark values the inventory. Large sales realize the depth-dependent proceeds measured in the execution study.

The full-book quantity for the execution analysis is exactly **9,149,116,600.441102947790765285 SKY**, raw integer `9149116600441102947790765285`. The collateral amounts below are rounded directly from their exact raw integers.

At the governance oracle cap, **9.1491166 billion SKY × $0.025 = approximately $228.728 million**. This capped collateral valuation helps interpret the roughly $200 million reference. The current debt totals **161.947m USDS**, while the pool's marginal price gives the higher **447.991m USDS** collateral mark.

| Inventory and accounting | Pinned amount |
|---|---:|
| All locked SKY in current engine | 17,434,166,729.387144 SKY |
| SKY in positions with debt | **9,149,116,600.441103 SKY** |
| SKY in positions without debt | **8,285,050,128.946041 SKY** |
| Positions enumerated from all current-engine `Open` events | 7,053 |
| Positions with debt / owner addresses | 39 / 36 |
| Accrued debt, including interest since last Jug update | **161,947,156.600100 USDS** |
| Stored Vat debt, before that accrual | 161,928,734.902158 USDS |
| stUSDS accrued total assets | 161,946,880.562265 USDS |
| Global stUSDS primary withdrawal capacity | **0 USDS** |
| Largest position / largest five positions as share of debt | 25.0712% / 73.8451% |

Every position is re-read at the same block. Sum of position `art` exactly equals the Vat ilk's global `Art`. Sum of position `ink` exactly equals lsSKY total supply. The lifetime inventory was advanced with 22 additional `Open` events since the previous November 16 snapshot. [Exact positions](../data/live/sky-exit-2026-11-19/credit/positions.csv), [raw reads](../data/live/sky-exit-2026-11-19/credit/urn_reads.json), and [summary](../data/live/sky-exit-2026-11-19/credit/summary.json) preserve both integer amounts and display units.

Debt-free positions remain their owners' collateral. Recovery comparisons use the SKY attached to the 39 indebted positions. SKY may also be delegated. The collector reconciles undelegated collateral to the engine's actual SKY balance and each delegated group to `stake(engine)` on its delegate. Every group has enough recorded custody to cover its positions. Small unassigned token surpluses are recorded separately. lsSKY represents the same underlying SKY for staking, so the inventory counts that asset once. The [engine source](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeEngine.sol) and [official staking-engine documentation](https://developers.skyeco.com/protocol/rewards/staking-engine/) describe these relationships. [Custody reconciliation](../data/live/sky-exit-2026-11-19/credit/custody_reconciliation.json) retains the individual readings.

## Debt, oracle marks, and market price

Borrowers receive **USDS**, via `LockstakeEngine.draw` and `usdsJoin.exit`, and their debt is denominated in USDS. USDS can separately be converted to native USDC through the USDS/LitePSM wrapper if its conversion route remains funded and enabled. At this block, LitePSM's USDC pocket holds **2,550,776,148.680983 USDC** and both tolls are zero. A stUSDS holder must first obtain USDS through redemption or a market sale to use this reserve. A comparison between USDS debt and USDC sale proceeds therefore includes the conversion assumption and execution costs. [USDS wrapper](https://etherscan.io/address/0xA188EEC8F81263234dA3622A406892F3D630f98c#code), [LitePSM](https://etherscan.io/address/0xf6e72Db5454dd049d0788e411b06CfAF16853042#code).

| Price or health measure | Value |
|---|---:|
| Deep SKY/USDS pool marginal price | **0.048965442598 USDS/SKY** |
| Uncapped SKY OSM reading | 0.049663017469 USD/SKY |
| Capped oracle and actual stored Vat effective price | **0.025 USD/SKY** |
| Debt-bearing collateral value at the oracle cap | **228.728m USD** |
| Required collateralization ratio | **120%** |
| Debt-bearing collateral value at pool marginal price | **447.991m USDS** |
| Aggregate market collateralization | **276.63%** |
| Weakest position's market collateralization | **194.07%** |
| Weakest position's uncapped 120% threshold price | 0.030277323061 USDS/SKY |
| Weakest position's principal-parity price | 0.025231102551 USDS/SKY |
| Aggregate book principal-parity price | 0.017700851751 USDS/SKY |

The pool is [SKY/USDS at `0x2621…9e3c`](https://etherscan.io/address/0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c). Its reserves were updated 24 seconds before the pinned block, and contain **3.844m USDS** against **78.505m SKY**. The marginal price values a small additional trade. The DEX and centralized-exchange depth analyses measure the proceeds available for larger quantities.

At current market marks, every position's collateral value covers its principal. The weakest position would reach an **uncapped, hypothetical** 120% threshold after a **38.166%** uniform price decrease, and principal parity after **48.472%**. The actual stored liquidation trigger uses the capped mark and is already breached by some positions. Recovery must also be assessed for each position because each borrower retains the surplus from their own collateral.

## Uniform price stresses

These scenarios multiply every pledged SKY token by the same assumed price, hold debt fixed at the snapshot, and test each loan separately. They measure collateral coverage under **uniform price changes**. Execution depth and auction terms determine the proceeds a sale could realize. USDS is the accounting unit. Comparing it with USD adds an assumption of parity.

| Uniform SKY price fall | Assumed USDS/SKY | Debt-bearing collateral value, m USDS | Aggregate CR | Weakest CR | Positions below hypothetical uncapped 120% | Per-position principal deficits |
|---|---:|---:|---:|---:|---:|---:|
| 0% | 0.04896544 | 447.991 | 276.63% | 194.07% | 0 | 0 |
| 1% | 0.04847579 | 443.511 | 273.86% | 192.13% | 0 | 0 |
| 2% | 0.04798613 | 439.031 | 271.09% | 190.19% | 0 | 0 |
| 5% | 0.04651717 | 425.591 | 262.80% | 184.36% | 0 | 0 |
| 10% | 0.04406890 | 403.191 | 248.96% | 174.66% | 0 | 0 |
| 20% | 0.03917235 | 358.392 | 221.30% | 155.25% | 0 | 0 |
| 40% | 0.02937927 | 268.794 | 165.98% | 116.44% | 1 | 0 |
| 50% | 0.02448272 | 223.995 | 138.31% | 97.03% | 14 | 51,495 USDS |
| 60% | 0.01958618 | 179.196 | 110.65% | 77.63% | 25 | 7,760,624 USDS |

In the 60% scenario, aggregate collateral value exceeds total debt while individual loans have 7.761m USDS of principal deficits. [Full stress CSV](../data/live/sky-exit-2026-11-19/credit/uniform_price_stress.csv) includes the sum of positive per-position deficits and a hypothetical stUSDS loss fraction if those deficits were recognized.

## Actual liquidation eligibility and the route to recovery

The exact current `Dog.bark` safety test uses **stored** Vat `rate` and `spot`. A position is unsafe when `spot > 0 && ink × spot < art × rate`. **12 positions**, with **71,804,054.241084 USDS** of accrued exposure and **3,270,246,969.444905 SKY**, fail this test. Accruing Jug interest first would make a thirteenth position fail, bringing the total to **13 positions and 71,877,807.674563 USDS**. The extra position has 73,753.433479 USDS of debt.

The active Clipper has **`stopped = 3`**, which disables auction starts, resets, and purchases. We executed read-only `eth_call` attempts to `Dog.bark` for **all 39 indebted positions using the unchanged pinned state**. The 12 stored-unsafe positions revert with `LockstakeClipper/stopped-incorrect`, and the other 27 revert with `Dog/not-unsafe`. This directly verifies both the stored gate and the active breaker. [Simulation evidence](../data/live/sky-exit-2026-11-19/credit/bark_simulations.json), [Dog source](https://github.com/sky-ecosystem/dss/blob/master/src/dog.sol), [Clipper breaker](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeClipper.sol#L109).

If governance enables that path, the code confiscates collateral and debt from a particular unsafe position, removes its delegation and staking, and starts an auction. Auction purchases release SKY to the buyer and collect internal Vat DAI credit. A buyer can use a callback to sell the collateral and fund settlement at the available market price. Unused collateral is returned to the original position after the debt target is met. If collateral is exhausted before principal is recovered, the Clipper can call stUSDS `cut`, reducing the share accumulator and socializing the uncovered amount across holders. [Engine callbacks](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeEngine.sol#L391), [auction settlement](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeClipper.sol#L344), [stUSDS loss recognition](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol#L250).

Current per-ilk auction capacity is **250,000** in internal DAI debt-plus-penalty units, with a **13%** liquidation penalty. At zero existing auction debt, that usually permits about **221,238.94 USDS-equivalent principal** outstanding in auctions. The per-ilk ceiling binds before the 150m global ceiling. It limits outstanding auction inventory, with settlements freeing capacity for subsequent auctions. A residual position below the 30,000 debt floor can make a final auction exceed the usual ceiling. Governance can also change these parameters. Per-block and daily throughput depend on settlement activity, network gas, transaction ordering, keeper capital, auction price, and available bids. Prices can change throughout that process. [Dog capacity and partial-liquidation logic](https://github.com/sky-ecosystem/dss/blob/master/src/dog.sol#L157), [official liquidation documentation](https://developers.skyeco.com/protocol/vaults/collateral-liquidation/).

There are **zero active auctions**, **zero active-auction principal**, and **zero lifetime starts on the active Clipper**. Extending the earlier full-lifetime event evidence through this block adds zero engine liquidation callbacks, current-ilk Dog events, active-Clipper events, or stUSDS `Cut` events. The event coverage comprises the present SKY engine, its active Clipper, and stUSDS. Legacy Maker markets and discretionary governance interventions require separate classification. [Incremental logs and prior-evidence hashes](../data/live/sky-exit-2026-11-19/credit/liquidation_events_increment.json).

Sky's launch disclosure described disabled automatic auctions and intended manual governance handling of undercollateralized positions. This report uses the current pinned on-chain configuration for the cap and collateralization settings. Any manual intervention depends on governance decisions, funding, counterparties, and execution terms at that time. [Launch disclosure](https://forum.skyeco.com/t/critical-information-about-stusds-before-launch/27315).

For decision-making, the evidence supports **substantial market-value collateral coverage, zero current primary withdrawal capacity, and dependence on borrower repayments, new deposits, or discretionary/auction recovery**. The full-book sale quote measures a severe immediate-sale stress. Real recovery may involve staged sales, OTC settlement, new bids, or borrower repayments. Its value and timing depend on how those paths develop.

## Reproduction and limitations

Run `PYTHONPATH=. .venv/bin/python scripts/sky_credit_exit_20261119.py` from the repository root. The script uses the local private Ethereum archive and the fixed DEX snapshot, records exact ABI reads and new event logs, checks collateral and debt reconciliation, calculates accrued interest with Maker fixed-point arithmetic, and validates all current auction-initiation outcomes. All calls are read-only and use unchanged protocol state. The anchor was initially unfinalized, and its exact hash is preserved.

[Collector](../scripts/sky_credit_exit_20261119.py), [contract calls](../data/live/sky-exit-2026-11-19/credit/contract_reads.json), [source and runtime provenance](../data/live/sky-exit-2026-11-19/credit/provenance.json), [borrowing-owner aggregates](../data/live/sky-exit-2026-11-19/credit/borrowing_owners.csv). The source review uses pinned upstream files and records runtime code hashes. Compiler-level equivalence would require an additional verification step. Prices, interest, governance parameters, token inventories, and transaction ordering can change after the anchor.
