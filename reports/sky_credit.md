# stUSDS and the SKY-backed credit book

Pinned Ethereum state: **block 26,424,638, 2026-11-16 02:37:11 UTC**. All token references in this report mean **stUSDS**. USDS-denominated accounting is not a guarantee of dollar redemption or executable collateral liquidation value.

The recent withdrawal shortage is predominantly a depositor outflow, while the SKY debt book remains outstanding and accrues higher interest. The full measured year contains no stUSDS `Cut` events or SKY auction initiations. However, the loan book's automatic liquidation mechanism is disabled. This is an intentional, longstanding governance mode with a stated manual-liquidation backstop, rather than evidence that a new shutdown occurred this month. It materially weakens the claim that the trade is simply a temporary cash shortage with an automatic, predictable unwind.

## One-year history and the longest withdrawal shortages

The requested extension covers **2025-11-16 02:37:11 through 2026-11-16 02:37:11 UTC**, with **8,761 hourly observations**. The window starts after the token's October 2025 launch; it is one year, not inception-to-date. At the start, assets were 115.643m USDS and SKY debt 97.775m. Across the year, assets ranged from 94.605m to 215.000m, and global withdrawal capacity ranged from zero to 56.016m USDS. The observed supplier-rate maximum was **38.54% APY** and borrower maximum **42.63% APY**, first seen on November 30, 2025. Earlier liquidity shortages did recover, and rates subsequently declined; that history does not create a contractual deadline for the current shortage.

Full-year events record **1.938bn USDS deposited and 1.904bn withdrawn**, versus **69.669m drawn and 17.881m repaid** by SKY borrowers. NAV rose approximately **7.91%** over the year. Deposit and withdrawal totals are gross turnover and can include the same capital moving repeatedly; they are not unique investor capital. The absence of `Cut` and auction events is verified over the complete year, while the rate/asset maxima above remain hourly sampled maxima.

![One-year credit and liquidity](../figures/sky_credit_history_1y.png)

Hourly sampling alone is insufficient for the duration question. It shows 298 zero-capacity observations (3.40% of samples) across 58 runs. The longest sampled run is 68 hours, November 13–16, 2026. **That is not 68 uninterrupted hours of zero liquidity**: brief replenishment between hourly observations splits it.

We therefore checked **every block** in all 58 candidate zero periods, including the preceding and following hourly boundaries: **105,935 end-of-block states**. The longest verified sequence is **32 hours, 56 minutes, 24 seconds**, from **2026-11-14 10:26:47 to 2026-11-15 19:23:11 UTC**. Blocks **26,412,617 through 26,422,472** had zero global capacity; block **26,422,473** was the first positive observation. Any zero episode outside the expanded candidate periods must fit between two hourly observations, at most 1 hour and 12 seconds in this grid, so it cannot exceed this winner. This establishes the longest end-of-block zero episode within the requested year.

| Start UTC | First subsequent positive capacity UTC | Duration |
|---|---|---:|
| 2026-11-14 10:26:47 | 2026-11-15 19:23:11 | **32h 56m 24s** |
| 2025-11-21 23:16:35 | 2025-11-22 12:02:11 | 12h 45m 36s |
| 2026-11-13 14:47:23 | 2026-11-14 03:12:11 | 12h 24m 48s |
| 2026-02-01 19:41:11 | 2026-02-02 06:58:59 | 11h 17m 48s |
| 2026-10-31 01:58:35 | 2026-10-31 10:42:35 | 8h 44m 00s |

![Longest zero-capacity episodes](../figures/sky_longest_zero_1y.png)

For trade sizing, “positive” capacity may be immaterial. A second scan checked **168,787 end-of-block states** covering all 29 hourly periods below 1m USDS and their boundaries. The longest below-size episodes are all current and **ongoing at the snapshot**:

| Desired single redemption | Capacity has remained below this amount since UTC | Verified duration through snapshot |
|---|---|---:|
| 10,000 USDS | 2026-11-13 03:23:35 | **at least 71h 13m 36s** |
| 100,000 USDS | 2026-11-13 03:23:35 | **at least 71h 13m 36s** |
| 1,000,000 USDS | 2026-11-12 05:02:59 | **at least 93h 34m 12s** |

During the latest 93 hours there were 1,829 blocks with some positive capacity; the maximum was **999,354.015 USDS**. This is why an hourly under-100k streak also exaggerates the true continuous under-100k duration. A holder could potentially redeem in partial amounts across openings, while competing holders may consume capacity first. These measurements concern **global capacity at block boundaries**, not the longest lockup suffered by a particular wallet, and they do not observe openings and consumption within the same block.

The every-block query is a documented **read-only `eth_call` simulation**: it overrides only a synthetic owner's share balance, leaving historical total supply, rates, debt, auction state and bytecode intact. `maxWithdraw` then returns the global cap. Storage layout, real-holder results and exact fixed-point arithmetic are cross-checked at more than 50 historical points. No state changes or transactions occur. Evidence is in `sky_zero_override_validation.json`, `sky_exact_zero_runs_1y.csv`, `sky_exact_size_runs_1y.csv`, their summary JSONs, and the compressed per-block observation files.

The longest zero episode ended with an **81,641.37-USDS deposit**, followed by **74,193.90 USDS of withdrawals in the same block**. The second-longest ended with a **5,555-USDS borrower repayment**. These event-level recoveries illustrate both ways primary liquidity can reopen, and why an opening is not reserved for any particular holder. See `data/processed/sky_episode_recoveries.csv`.

## Current state and the last month

| Measure | 2026-10-17 02:37 UTC | 2026-11-16 02:37 UTC |
|---|---:|---:|
| stUSDS total assets | 178.359m USDS | 161.745169m USDS |
| SKY debt including unbooked interest | 160.489m USDS | 161.745178m USDS |
| Global withdrawal capacity | 17.869806m USDS | **0 USDS** |
| stUSDS supply APY | 5.64% | **13.59%** |
| SKY borrower APY | 6.45% | **14.98%** |
| All locked SKY, including debt-free urns | 17.396b SKY | 17.428b SKY |
| stUSDS NAV | 1.079039 USDS | **1.085419467648 USDS** |
| Liquidation circuit breaker | 3: stopped | 3: stopped |

The physical stUSDS contract still holds approximately **161.745075m USDS**. That balance is encumbered risk capital and is not the amount holders can withdraw. Accrued SKY debt exceeds stUSDS total assets by only **8.98 USDS** at this block, enough to make the withdrawal formula return zero. This tiny accounting gap arises from the rate/accrual relationship; it is not a measured SKY collateral loss of 161m USDS.

In 30 days, deposit events totaled **70.395m USDS**, versus **88.028m withdrawals**: approximately **17.633m net outflow**. Borrowers drew **1.273m** and repaid **1.086m**. The remaining debt increase is principally accrued interest. In the last seven days, deposits were **8.749m**, withdrawals **25.858m**, and borrowers repaid only **30,029.65 USDS**, with no new borrowing. In the last three days there were no draws or repayments; deposits and withdrawals continued, demonstrating brief liquidity replenishment and consumption rather than a market that had ceased all operations. These observations show borrowers retaining their loans as rates rise; they do not establish their future willingness or ability to repay.

![Thirty-day lending state](../figures/sky_credit_history.png)

![Depositor and borrower flows](../figures/sky_liquidity_flows.png)

## What is actually funding what

The economical chain is USDC → USDS → stUSDS risk capital → permission for additional SKY-backed USDS debt. The contract implementation differs from a conventional lending pool that forwards the depositor's tokens to a borrower:

1. A stUSDS depositor transfers USDS into the stUSDS contract and receives shares.
2. stUSDS updates the SKY ilk's debt ceiling to the lesser of its configured maximum and total stUSDS value minus auction principal.
3. A SKY borrower increases debt in Vat and receives newly issued USDS through `usdsJoin.exit`. The original depositor's physical USDS remains in stUSDS as segregated backing/risk capital.
4. Redemption is gated by the outstanding SKY debt and auction obligations. The PSM only becomes relevant after the holder has obtained USDS; it cannot bypass this gate by taking stUSDS instead.

Ignoring rounding, the global limit is:

```text
withdrawable USDS = max(0, stUSDS total assets
                          − current accrued SKY loan debt
                          − active auction original principal)
```

`maxWithdraw(owner)` also caps this amount at the owner's share value. Debt is accrued to the queried block timestamp, rather than simply reading the last stored Vat rate. The collector reproduces the integer `rpow` math and checks it against an ordinary holder's `maxWithdraw`.

At the snapshot, supply cap is **218m USDS** and configured maximum loan ceiling **194m USDS**. The effective Vat ceiling is approximately **161.745075m**, constrained by supplied risk capital. There is no policy floor reserving a fixed fraction for withdrawals. New stUSDS deposits, voluntary borrower repayments, or successful collateral recovery can restore capacity; none gives an existing holder priority. Buying stUSDS on Curve transfers ownership without adding any USDS to this primary risk-capital pool. A large secondary-market purchase therefore does not itself reopen primary redemptions.

The answer to “does zero stUSDS liquidity imply zero SKY lending liquidity?” is **yes for the same collateral ilk's marginal capacity at this snapshot**, where both global redemption capacity and new borrowing headroom are zero. It does not mean zero SKY collateral, an empty USDS wallet, or zero stablecoins in the independent Morpho lending markets. Morpho is a separate pool with separate lenders and rates.

These mechanics follow the [stUSDS implementation](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol) and [Lockstake engine](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeEngine.sol). Raw state and exact addresses are preserved in `data/raw/sky_hourly_reads.json` and `data/raw/sky_chainlog.json`.

## The NAV curve and rates

The economic share rate is an accumulator:

```text
current chi = stored chi × str^(seconds since last drip)
NAV per share = current chi / 10^27 USDS
totalAssets = totalSupply × current chi / 10^27
```

Contract views accrue it to the current block even if no state-changing `drip` has recently executed. `str` is a per-second rate; the displayed APY is `str^(365 days) − 1`, after ray scaling. Rate changes affect the future slope, without repricing past accrual.

The rate setter controls both the stUSDS supplier rate and SKY borrower rate. They are asynchronous policy/model settings, rather than a fixed direct pass-through of each borrower's cash interest. Supplier `drip` mints the accrued USDS through `Vat.suck` and `usdsJoin.exit`, recording a corresponding Vow obligation. Borrower interest is accounted separately through Jug/Vat. Therefore the raw difference between displayed borrow APY and supply APY is not, by itself, the protocol's realized profit margin; utilization and the differing bases matter.

Between loss events and with `str ≥ 1`, NAV increases. **It is not guaranteed to be monotonic over the life of the product**: authorized `cut` calls reduce `chi` and recognize losses. The liquidation clipper can call `cut` after collateral is exhausted with unrecovered principal, and governance also has authority. Such a cut is economically different from a temporary DEX discount.

The on-chain ValueRegistry currently confirms a **90% utilization target**, **24-hour utilization average**, keeper submission enabled, and a **16-hour rate-setter cooldown**. The rate setter allows a maximum change of **5 percentage points per update**, with supplier and borrower maxima of 50%. The November 12 governance post records activation of automatic submission after a shadow-running comparison; that is a relevant recent operational change, not a commitment to when liquidity will return. Continued high utilization can sustain or increase rates; a new deposit wave can reverse them.

Sources: [rate-setter source](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsdsRateSetter.sol), [keeper parameters and November 12 activation](https://forum.skyeco.com/t/stusds-keeper-meta-parameters-configuration/28284), and pinned `data/raw/sky_current_config.json`.

## Collateral quality, concentration, and the disabled auction path

All **7,031 opened urns** were enumerated from the current engine's lifetime `Open` logs. Their pinned balances reconcile to the Vat total normalized debt and lsSKY total supply. There are **39 debt-bearing urns**.

The **17.428b total locked SKY** includes debt-free stakers. Only **9.149b SKY** belongs to indebted urns. It is inappropriate to assume the other stakers' collateral is available to repay these borrowers' debts.

A separate historical reconstruction covers **366 daily samples**. It includes all initially or finally indebted urns and every additional urn with a draw event during the year, yielding 98 candidates. The candidate normalized debts sum **exactly to Vat's total Art at every sample**, validating coverage. Debt-bearing SKY collateral grew from **6.777b to 9.149b** over the year. No principal shortfall appears at the uncapped OSM reference price in any daily sample; intraday prices and actual sale recoveries are outside that result.

![Historical borrower collateral and reference-price health](../figures/sky_collateral_health_1y.png)

The lending oracle returns `min(SKY OSM price, governance cap)`. At the snapshot the uncapped OSM reads **$0.054**, but the cap is **$0.025**, and the liquidation ratio is **120%**. Thus there are two different observations:

- At the configured capped feed, **12 urns holding 71.715m USDS of debt** are below the required ratio. The weakest health ratio is **0.82673**.
- At an assumed uniform $0.054 clearing price, every indebted urn exceeds 120% collateralization, with the weakest at **214.29%**. This is a mark-to-reference calculation, not proof that billions of SKY can be sold at that price.

The most leveraged urn's principal-parity price is approximately **$0.02520** and its 120% threshold is **$0.03024**. Debt-bearing collateral alone gives **141.41%** aggregate collateralization at the capped feed, versus a misleading **269.37%** if all debt-free collateral is included. Individual deficits must be calculated urn by urn; excess collateral in one borrower's position does not automatically cover another borrower's shortfall.

Concentration is high. The largest individual loan is 25.07% of debt. A single owner address, `0xf65475e74c1ed6d004d5240b06e3088724dfda5d`, controls four urns totaling **47.59%**. The largest two owner addresses account for **72.27%**, and the largest five for **89.93%**. These are address groupings, not attributed legal entities or a claim that different addresses are independent.

The active Clipper's `stopped()` value is **3**, its `kicks()` is **0**, and `Due()` is **0**. The same Clipper is referenced by stUSDS and Dog. Source gates at level 3 prevent new auction starts, resets and purchases. The lifetime configuration-log scan finds one breaker setting: [September 8, 2025, block 23,319,630](https://etherscan.io/tx/0x0032e26b8e4b284e3c61ea8aeb0870e3f0dbb7d3173945faf0449ca6ec5138e8), setting level 3, with no later change through the snapshot. The one-year hourly series confirms level 3 and no auctions throughout. No automatic liquidation recovery is available in the current configuration, so zero auction losses cannot be used as evidence of an operationally tested, resilient liquidation backstop. The configured per-ilk auction-debt limit is only **250,000 USDS**, which would also constrain concurrent auction throughput if auctions were enabled without further parameter changes.

This pause is deliberate: the [October 2025 launch notice](https://forum.skyeco.com/t/critical-information-about-stusds-before-launch/27315) described manual governance liquidations while SKY market liquidity was thin. The [November 2025 liquidity initiative](https://forum.skyeco.com/t/stusds-and-sky-stake-borrow-liquidity-initiatives/27465) proposed the 120% ratio and $0.025 cap. They are historical explanations, not evidence of a scheduled current rescue. The [deployment initialization](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/deploy/LockstakeInit.sol) explicitly initializes the replacement Clipper stopped and provides a separate function to enable liquidations. [Clipper source](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeClipper.sol) defines the enforcement.

## Static loss scenarios

These scenarios sum `max(debt_i − SKY_i × clearing_price, 0)` across individual borrowers, assume USDS equals $1, and divide any resulting principal deficit by stUSDS assets. They exclude auction slippage, liquidation penalties, governance interventions and future debt/collateral changes. They are conditional sensitivities, not forecasts or automatically realized cuts.

| Assumed SKY clearing price | Principal shortfall | Illustrative stUSDS NAV reduction |
|---|---:|---:|
| $0.0300 | 0 | 0% |
| $0.0250 | 13,736 USDS | 0.0085% |
| $0.0225 | 190,038 USDS | 0.1175% |
| $0.0200 | 6.314m USDS | 3.90% |
| $0.0175 | 15.953m USDS | 9.86% |
| $0.0150 | 28.195m USDS | 17.43% |

![Per-urn credit stress](../figures/sky_credit_stress.png)

A 0.5% entry discount is therefore meaningful against modest liquidity inconvenience but small relative to plausible tail losses. Discount convergence requires either restored primary redemption, buyers willing to hold the risk, or adequate secondary depth; it is not guaranteed merely by elapsed time.

## Reproduction and evidence

Run `PYTHONPATH=. .venv/bin/python scripts/sky_collect.py`, then `scripts/sky_config.py`. For the year extension, run `scripts/sky_year.py`, `scripts/sky_zero_scan.py`, `scripts/sky_capacity_scan.py`, `scripts/sky_credit_health.py` and `scripts/sky_episode_recoveries.py` after building `data/blocks_1y.csv`; finish with `scripts/sky_plot.py`. Apply the same Python invocation to each script. `sky_collect.py` records hourly raw contract returns, exact integer accounting, deposit/withdraw/borrow/repay events, all current urns, stress scenarios and the liquidation circuit-breaker history. It checks the full urn inventory against both aggregate debt and lsSKY supply. Annual event JSON files are compressed as `.json.gz`; the scripts transparently support these archives. Official source snapshots, their commits and hashes are in `data/raw/sky_sources/`; those source files retain their original AGPL license.
