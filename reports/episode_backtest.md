# stUSDS episode backtest: maximum hindsight discount, sizing and financing

**Window:** 16 November 2025 02:37:11–16 November 2026 02:37:11 UTC. **Cutoff:** Ethereum block 26,424,638. All strategy purchases are **stUSDS**. This report extends the [complete decision memo](../REPORT.md).

## What the backtest says

**This history does not support a frequently repeatable, million-dollar discount strategy.** The complete block scan finds **107 periods below 100,000 USDS of withdrawal capacity**, containing **100 strict-zero intervals**. Only **three** periods offer more than 100 USDS of entry NAV uplift after Curve fees: two overlapping April 19 entries and the unfinished November episode. Nineteen periods predate both covered Curve pools. Many remaining percentage discounts occur in tiny pools and disappear economically after gas.

The main table uses the **largest discount on a 1,000-USDS quote**, then optimizes the **total purchase size** at that historical state. Financing maximizes purchase-to-equity leverage including estimated entry gas across the verified Morpho market combinations, subject to consistency with observed external flows and no liquidation at any checked block. This is a hindsight constraint. The separate entry-time protocol maximum is also reported, including where its replay breaks.

For the largest completed April entry, the purchase was **1,021,043.65 USDS**. The selected financing supplied **243,562.68 USDS**, requiring **777,487.87** of initial equity including entry gas. Exit became possible after **1.40h**. Modeled net profit is **1,359.26 USDS**, or **0.175%** on equity. Its very large mechanical APY is not a repeatable annual return.

The November 14 peak supported a **667,430.55-USDS** purchase with **4,294.05 USDS** of entry NAV uplift after Curve fees. The small-quote discount reached **3.926%**; at the optimized size the average discount was only **0.6393%**. **There is no qualifying full-position redemption exit by the cutoff, so there is no realized profit or realized APY for this trade.** The original hourly chart missed the brief intrahour peak. The peak existed for one recorded block state; next-block execution at that price is not established.

![Full-year episode outcomes](../figures/backtest_episodes_1y.png)

## Main results and holding periods

All amounts below are stablecoin units near USD par. “Debt proceeds” includes measured conversion into USDS. Equity starts and ends in USDC through the historical PSM route; the route's measured tolls are zero at the tested execution blocks. Purchase size is the **entire acquisition across the loop**, not equity multiplied again by leverage. Leverage is purchase cost divided by starting equity including gas.

| Entry UTC / episode | Purchase USDS | Debt proceeds USDS | Initial equity | Leverage | Holding period | Net profit USDS | Period ROE | Mechanical compounded APY |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| #65 · 2026-04-19 16:22:23 | 297,577.94 | 255,984.57 | 41,597.98 | 7.154× | 1.4m | 74.31 | 0.179% | 9.69e+292% |
| #66 · 2026-04-19 16:26:47 | 1,021,043.65 | 243,562.68 | 777,487.87 | 1.313× | 1.40h | 1,359.26 | 0.175% | 5.44e+06% |
| #67 · 2026-04-19 16:30:23 | 916,265.78 | 243,562.68 | 672,708.07 | 1.362× | 1.34h | 1,028.23 | 0.153% | 2.12e+06% |
| #68 · 2026-04-19 17:14:47 | 256,329.48 | 220,469.67 | 35,864.98 | 7.147× | 36.2m | 42.59 | 0.119% | 3.05e+09% |
| #105 · 2026-11-12 08:44:11 | 31,175.75 | 26,813.08 | 4,362.74 | 7.146× | 3.03h | 2.42 | 0.056% | 397.960% |
| #107 · 2026-11-14 19:07:11 | 667,430.55 | 333,588.61 | 333,842.55 | 1.999× | ≥31.50h | Open; no realized P&L | — | — |

These are **independent counterfactuals**. In particular, the two April 19 positions overlap and both first become fully redeemable at **17:50:59 UTC**. Their profits cannot be added to represent sequential reuse of the same capital, pool inventory or redemption capacity. No portfolio total is reported.

At a fixed optimized gross purchase, leverage changes funding rather than multiplying the available discount. In the two large completed trades, financing reduces absolute net profit while increasing return on the smaller equity contribution:

| Episode | Unleveraged net USDS | Unleveraged ROE | Financed net USDS | Financed ROE | Borrow assets |
| --- | --- | --- | --- | --- | --- |
| #66 | 1,383.09 | 0.135% | 1,359.26 | 0.175% | USDC+USDC+USDS+USDT |
| #67 | 1,050.43 | 0.115% | 1,028.23 | 0.153% | USDC+USDC+USDS+USDT |
| #107 | — | — | — | — | USDC+USDC+USDS+USDT |

Repeated USDC in the asset list denotes two distinct Morpho markets, including a tiny second cash pool; it does not reuse collateral. That extra market is selected only when its contribution exceeds its estimated entry-gas cost.

![Full-position redemption windows](../figures/backtest_redemption_windows.png)

## Profit attribution after fees

The Curve fee is valued in USDS at entry NAV. The price gap before that fee minus the fee equals entry discount profit. stUSDS yield is the exact change in the share position's contract NAV. Loan interest is accrued by replaying the deployed integer interest model after adding the hypothetical loan. Stablecoin conversion includes sized on-chain quotes, PSM tolls, basis and rounding; a negative value is a conversion benefit. Gas uses actual block fee data and historical ETH/USDS oracle marks, with estimated gas units calibrated where possible to actual transaction receipts.

| Episode | NAV gap before Curve fee | Curve fee | Discount profit after fee | stUSDS yield | Loan interest | Conversion / basis cost | Estimated gas | Net profit USDS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| #25 | 2.63 | 0.66 | 1.97 | 0.00 | 0.00 | 1.3e-06 | 0.13 | 1.84 |
| #27 | 13.66 | 2.29 | 11.36 | 0.0016 | 0.00 | 8e-07 | 1.57 | 9.79 |
| #32 | 2.46 | 1.19 | 1.27 | 0.90 | 0.00 | 8e-07 | 0.15 | 2.02 |
| #35 | 11.34 | 8.08 | 3.26 | 3.70 | 0.00 | 6.6e-07 | 0.09 | 6.87 |
| #65 | 401.53 | 318.51 | 83.02 | 0.12 | 0.11 | 1.5e-06 | 8.73 | 74.31 |
| #66 | 2,533.57 | 1,172.30 | 1,361.27 | 24.62 | 5.57 | 10.92 | 10.14 | 1,359.26 |
| #67 | 2,071.57 | 1,039.99 | 1,031.58 | 21.14 | 5.35 | 10.92 | 8.22 | 1,028.23 |
| #68 | 334.25 | 273.46 | 60.79 | 2.65 | 2.16 | 10.67 | 8.01 | 42.59 |
| #69 | 70.21 | 66.69 | 3.53 | 0.0036 | 0.002 | 1.1e-06 | 1.11 | 2.42 |
| #105 | 35.09 | 32.83 | 2.26 | 1.18 | 0.69 | 7.9e-07 | 0.32 | 2.42 |
| #107 | 5,153.56 | 859.51 | 4,294.05 | 305.03 | 163.16 | 9.97 | 0.94 | Mark only: 4,425.01 |

The November row is a **nonredeemable NAV mark**, including a modeled exit cost for comparability; it is not cash profit and does not receive an APY. This mark assumes NAV realization and is not an executable DEX exit valuation.

![Profit attribution and leverage limits](../figures/backtest_profit_and_leverage.png)

The accounting identity is:

```text
net profit = (entry NAV value − purchase cost)
           + (exit NAV value − entry NAV value)
           − loan interest − conversion/basis costs − gas

initial equity = purchase cost − converted loan proceeds + entry costs
period return  = net profit / initial equity
simple APR     = period return × 365 days / holding time
compounded APY = (1 + period return)^(365 days / holding time) − 1
```

Curve fees are already in the purchase output and are not deducted twice. An immediate same-state redemption has **zero holding time**, so its APY is undefined. A 12-second positive return can produce astronomical annualization; negative returns can round to −100% APY. Those mathematical results do not imply an investment can be repeated at that frequency. Use the dollar profit and actual period return first.

![Holding periods and annualization](../figures/backtest_returns_and_holding.png)

## Maximum leverage versus a viable replay

The verified active stUSDS markets share an **86% liquidation LTV**, but available cash, loan-token oracle marks and rounding determine actual debt. The ideal NAV-based 1/(1−0.86) ≈ 7.14× ratio is not a guaranteed borrowing amount. A discounted purchase can make cost-based leverage slightly higher; gas and cash limits can make it much lower.

The cross-market allocator pledges each stUSDS share **once** and may split the position among USDS, USDC and USDT markets. Within a chosen market subset it maximizes converted initial loan proceeds. The final selection compares **every funded-market subset, every individual market and an unleveraged purchase**, then chooses the smallest initial equity **including estimated entry gas**. Thus adding a dust loan that costs more gas than it funds cannot improve the headline leverage. Full-market maximum-borrowing results remain separately available as benchmarks. Selection maximizes leverage rather than final profit or the lowest borrow rate.

Every allocation leg is replayed. If all market caps fit, that subset's allocation bound is direct; otherwise this run uses ordered marginal allocation on a sampled requirement curve followed by integer feasibility repair. SciPy/SLSQP is an optional implementation path and was not used for these results. The large April and November hindsight allocations fit all the relevant per-market caps. Collateral-constrained continuous allocations are numerical optima, not certified global maxima; exhaustive subset enumeration does not remove that within-subset qualification. [Financing method](backtest_financing_method.md) · [Allocation implementation](../scripts/backtest_portfolio.py)

| Episode | Entry-time max debt proceeds | Entry-time leverage | First external-flow divergence block | First liquidatable block | Replay-consistent debt proceeds |
| --- | --- | --- | --- | --- | --- |
| #65 | 255,984.57 | 7.154 | — | 24915103 | 255,984.57 |
| #66 | 395,135.54 | 1.631 | 24915238 | — | 243,562.68 |
| #67 | 395,135.54 | 1.758 | 24915238 | — | 243,562.68 |
| #68 | 220,469.70 | 7.147 | — | 24915365 | 220,469.67 |
| #107 | 577,761.88 | 7.443 | 26415767 | — | 333,588.61 |

An **external-flow divergence** means a later historical withdrawal or borrow cannot execute unchanged after our loan consumes cash. It does **not** mean our borrower is automatically liquidated or required to repay. After that point, the actual later utilization and interest path would differ, so the study does not invent a realized debt balance or APY. A **liquidation breach** is separately recorded when hypothetical debt exceeds the contemporaneous oracle-based limit. The smaller “replay-consistent” amount is the hindsight maximum compatible with these assumptions, not a prospective safety guarantee.

Borrowing costs are not copied from the original posted APR: the hypothetical loan changes utilization immediately and changes subsequent adaptive rates. The passive, unchanged-rate benchmark remains in the raw financing records. Every-block health checks use the exact stUSDS NAV and event-complete Chainlink answer history; intrablock liquidation races and other borrowers' behavioral changes are outside scope.

## How entries, exits and zero-balance periods are defined

Every one of the year's **2,615,833 block end states** was inspected for global withdrawal capacity, maximum redeemable shares and NAV. The 107 under-100k episodes are split whenever capacity returns to 100k, even briefly; the 100 strict-zero intervals and 39 descriptive clusters separated by at least one hour are exported separately. This avoids mistaking a short reopening for recovery of large-size liquidity. [Episode method and all-block evidence](backtest_episode_method.md)

Within each under-100k period, both identified Curve pools are examined at every deployed block state: **110,104 states**, with **434,394 successful benchmark quotes** exactly checked against the deployed contract. The initial 69 zero-reserve blocks of the secondary pool are recorded as unquotable. Each optimized selected size is separately verified by historical `get_dy`. Pool fees, stored rate multipliers and the exact mint cost of the secondary pool's sUSDS counterasset are included. The strategy asset remains stUSDS. [Entry method](backtest_entry_method.md)

Exit is the first observed state in which **all acquired shares** can be redeemed, not merely the first positive balance or the first 100k reopening. An actual read-only `redeem()` simulation confirms each eligible exit using an ephemeral holder balance. If entry already has enough capacity for the smaller optimized trade, it is an **immediate opportunity**, not a lockup trade. Both same-state and next-state exit conventions are retained in the raw exit files. The headline uses same-state eligibility where it exists and does not manufacture a holding-period APY.

The below-100k threshold is a discovery rule, not an economic requirement. A 3,000-USDS trade may be redeemable during a below-100k episode, while a million-USDS trade may remain stuck after it ends. The full-position exit rule resolves that mismatch. [Strict-zero manifest](../data/backtest/episodes/episodes_zero.csv) · [Under-100k manifest](../data/backtest/episodes/episodes_lt100k.csv)

## Sensitivity to the definition of “largest discount”

| Entry objective | Positive fee-net entry candidates | Immediate redemption candidates | Positive net completed results | Net completed profit >100 USDS | Still open |
| --- | --- | --- | --- | --- | --- |
| Largest 1-USDS discount | 51 | 23 | 11 | 2 | 1 |
| Largest 1,000-USDS discount | 26 | 10 | 12 | 2 | 1 |
| Largest dollar NAV uplift | 59 | 30 | 12 | 2 | 1 |

The literal 1-USDS percentage peak often selects a sub-dollar pool trade. The 1,000-USDS benchmark avoids much of that effect; the dollar objective instead searches for the greatest total NAV uplift. All three are fully exported. The user-specified sizing objective maximizes **entry NAV uplift**, not net profit after interest and gas; a different size/time optimized for final profit is a different hindsight experiment. The results therefore do not claim a universal maximum attainable profit across every venue, portfolio, gas strategy or execution ordering.

## Complete episode table

The table includes every one of the 107 periods. “No positive uplift” refers to the state and venue selected by the 1,000-USDS objective; the other objective files can still identify a tiny opportunity. Blank APY means unavailable, no qualifying trade, or zero duration. Net losses are retained rather than relabeled as profitable trades. All times are UTC.

| # | Episode start UTC | Below-100k hours | Entry UTC | Purchase USDS | Leverage × | Hold | Net USDS | Period ROE | Mechanical APY | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2025-11-21 10:30 | 12.300 | — | — | — | — | — | — | — | covered pools not deployed |
| 2 | 2025-11-21 22:55 | 13.807 | — | — | — | — | — | — | — | covered pools not deployed |
| 3 | 2025-11-22 12:53 | 2.767 | — | — | — | — | — | — | — | covered pools not deployed |
| 4 | 2025-11-23 14:23 | 11.510 | — | — | — | — | — | — | — | covered pools not deployed |
| 5 | 2025-11-24 05:57 | 7.617 | — | — | — | — | — | — | — | covered pools not deployed |
| 6 | 2025-11-24 13:35 | 0.400 | — | — | — | — | — | — | — | covered pools not deployed |
| 7 | 2025-11-24 18:13 | 0.993 | — | — | — | — | — | — | — | covered pools not deployed |
| 8 | 2025-11-24 22:17 | 3.260 | — | — | — | — | — | — | — | covered pools not deployed |
| 9 | 2025-11-25 18:38 | 5.583 | — | — | — | — | — | — | — | covered pools not deployed |
| 10 | 2025-11-26 01:05 | 5.117 | — | — | — | — | — | — | — | covered pools not deployed |
| 11 | 2025-11-26 10:29 | 5.103 | — | — | — | — | — | — | — | covered pools not deployed |
| 12 | 2025-11-26 17:41 | 0.543 | — | — | — | — | — | — | — | covered pools not deployed |
| 13 | 2025-11-26 20:14 | 2.833 | — | — | — | — | — | — | — | covered pools not deployed |
| 14 | 2025-11-26 23:51 | 1.130 | — | — | — | — | — | — | — | covered pools not deployed |
| 15 | 2025-11-27 01:02 | 4.287 | — | — | — | — | — | — | — | covered pools not deployed |
| 16 | 2025-11-27 10:22 | 1.630 | — | — | — | — | — | — | — | covered pools not deployed |
| 17 | 2025-11-27 19:43 | 0.847 | — | — | — | — | — | — | — | covered pools not deployed |
| 18 | 2025-11-27 21:08 | 0.317 | — | — | — | — | — | — | — | covered pools not deployed |
| 19 | 2025-11-27 22:11 | 4.917 | — | — | — | — | — | — | — | covered pools not deployed |
| 20 | 2025-11-28 12:51 | 12.253 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 21 | 2025-11-29 01:58 | 4.243 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 22 | 2025-11-29 15:39 | 0.123 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 23 | 2025-11-29 15:50 | 0.127 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 24 | 2025-11-29 15:59 | 0.007 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 25 | 2025-11-29 16:01 | 0.027 | 11-29 16:02:47 | 2,225.09 | 1.000 | immediate | 1.84 | 0.083% | — | immediate |
| 26 | 2025-11-29 16:04 | 0.033 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 27 | 2025-11-29 16:08 | 0.120 | 11-29 16:14:11 | 7,709.13 | 1.000 | 24s | 9.79 | 0.127% | ≈10^726.3% | closed |
| 28 | 2025-11-29 16:16 | 0.087 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 29 | 2025-11-29 16:24 | 0.087 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 30 | 2025-11-29 16:30 | 0.050 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 31 | 2025-11-29 16:42 | 0.230 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 32 | 2025-11-29 20:46 | 3.407 | 11-29 21:59:11 | 11,889.82 | 1.000 | 2.20h | 2.02 | 0.017% | 96.711% | closed |
| 33 | 2025-11-30 00:35 | 0.757 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 34 | 2025-11-30 01:21 | 0.047 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 35 | 2025-11-30 01:29 | 2.127 | 11-30 02:17:11 | 80,731.91 | 1.000 | 1.34h | 6.87 | 0.009% | 74.608% | closed |
| 36 | 2025-11-30 04:59 | 6.977 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 37 | 2025-11-30 12:02 | 1.013 | 11-30 12:02:35 | 4,502.68 | 1.000 | immediate | 0.56 | 0.012% | — | immediate |
| 38 | 2025-11-30 13:34 | 0.110 | 11-30 13:41:11 | 2,732.40 | 1.000 | immediate | 0.17 | 0.006% | — | immediate |
| 39 | 2025-11-30 14:56 | 0.190 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 40 | 2026-01-11 10:11 | 23.070 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 41 | 2026-01-12 12:29 | 0.617 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 42 | 2026-01-12 13:31 | 6.587 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 43 | 2026-01-12 21:12 | 0.320 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 44 | 2026-02-01 13:38 | 19.130 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 45 | 2026-02-02 08:50 | 7.100 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 46 | 2026-02-02 15:58 | 0.273 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 47 | 2026-02-04 22:14 | 1.543 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 48 | 2026-02-05 00:01 | 3.500 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 49 | 2026-02-05 04:15 | 3.047 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 50 | 2026-02-05 07:22 | 2.640 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 51 | 2026-02-05 10:08 | 0.270 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 52 | 2026-02-05 10:52 | 2.683 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 53 | 2026-02-05 13:34 | 0.753 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 54 | 2026-02-05 14:22 | 3.313 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 55 | 2026-02-05 17:43 | 1.577 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 56 | 2026-02-05 19:26 | 4.033 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 57 | 2026-02-05 23:30 | 3.650 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 58 | 2026-02-06 03:14 | 1.087 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 59 | 2026-02-06 04:27 | 11.810 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 60 | 2026-02-09 16:42 | 1.707 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 61 | 2026-02-09 18:26 | 7.257 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 62 | 2026-02-10 06:57 | 0.207 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 63 | 2026-02-13 08:33 | 2.923 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 64 | 2026-02-13 12:34 | 3.463 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 65 | 2026-04-19 04:23 | 12.010 | 04-19 16:22:23 | 297,577.94 | 7.154 | 1.4m | 74.31 | 0.179% | 9.69e+292% | closed |
| 66 | 2026-04-19 16:24 | 0.043 | 04-19 16:26:47 | 1,021,043.65 | 1.313 | 1.40h | 1,359.26 | 0.175% | 5.44e+06% | closed |
| 67 | 2026-04-19 16:27 | 0.207 | 04-19 16:30:23 | 916,265.78 | 1.362 | 1.34h | 1,028.23 | 0.153% | 2.12e+06% | closed |
| 68 | 2026-04-19 16:39 | 1.187 | 04-19 17:14:47 | 256,329.48 | 7.147 | 36.2m | 42.59 | 0.119% | 3.05e+09% | closed |
| 69 | 2026-04-19 17:52 | 7.437 | 04-20 01:18:35 | 63,415.26 | 7.145 | 12s | 2.42 | 0.027% | ≈10^312.7% | closed |
| 70 | 2026-04-20 01:55 | 0.203 | 04-20 02:07:35 | 70.47 | 6.637 | immediate | -1.41 | -13.258% | — | immediate; net loss |
| 71 | 2026-04-20 02:08 | 0.050 | 04-20 02:11:23 | 73.50 | 6.702 | immediate | -1.27 | -11.568% | — | immediate; net loss |
| 72 | 2026-04-20 02:13 | 1.037 | 04-20 03:15:23 | 97.47 | 6.829 | immediate | -1.17 | -8.228% | — | immediate; net loss |
| 73 | 2026-04-20 03:25 | 0.157 | 04-20 03:34:35 | 104.07 | 6.900 | immediate | -0.96 | -6.366% | — | immediate; net loss |
| 74 | 2026-04-20 03:41 | 0.447 | 04-20 04:08:35 | 118.08 | 6.801 | immediate | -1.55 | -8.949% | — | immediate; net loss |
| 75 | 2026-04-20 04:09 | 1.437 | 04-20 05:35:35 | 152.54 | 6.732 | immediate | -2.44 | -10.761% | — | immediate; net loss |
| 76 | 2026-04-20 05:40 | 0.340 | 04-20 05:53:11 | 159.30 | 6.721 | 7.4m | -2.30 | -9.701% | -100.000% | closed; net loss |
| 77 | 2026-04-20 06:04 | 2.613 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 78 | 2026-04-20 09:29 | 4.523 | 04-20 12:19:47 | 24,695.19 | 7.134 | 1.69h | -22.96 | -0.663% | -100.000% | closed; net loss |
| 79 | 2026-04-20 14:01 | 1.007 | 04-20 15:02:11 | 24,448.23 | 7.133 | 12s | -9.22 | -0.269% | -100.000% | closed; net loss |
| 80 | 2026-04-20 15:03 | 0.800 | 04-20 15:51:11 | 24,467.52 | 7.134 | 12s | -8.28 | -0.241% | -100.000% | closed; net loss |
| 81 | 2026-04-20 15:53 | 1.363 | 04-20 17:15:35 | 24,529.95 | 7.127 | 12s | -13.35 | -0.388% | -100.000% | closed; net loss |
| 82 | 2026-04-20 17:16 | 0.287 | 04-20 17:33:47 | 24,538.19 | 1.002 | 12s | -6.91 | -0.028% | -100.000% | closed; net loss |
| 83 | 2026-04-23 19:06 | 1.177 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 84 | 2026-04-23 22:14 | 3.337 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 85 | 2026-04-24 02:29 | 0.650 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 86 | 2026-04-24 09:53 | 4.723 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 87 | 2026-04-24 14:58 | 0.387 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 88 | 2026-04-24 15:25 | 0.203 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 89 | 2026-06-25 15:23 | 5.477 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 90 | 2026-06-26 00:30 | 8.607 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 91 | 2026-06-26 10:28 | 11.187 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 92 | 2026-06-27 00:44 | 0.017 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 93 | 2026-06-27 01:56 | 2.303 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 94 | 2026-06-27 04:15 | 4.240 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 95 | 2026-06-27 08:30 | 0.580 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 96 | 2026-06-27 09:05 | 4.360 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 97 | 2026-06-27 13:27 | 0.230 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 98 | 2026-06-27 13:47 | 4.320 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 99 | 2026-06-27 18:12 | 1.087 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 100 | 2026-06-27 22:03 | 6.520 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 101 | 2026-10-30 23:48 | 11.037 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 102 | 2026-10-31 12:00 | 2.883 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 103 | 2026-11-10 19:50 | 9.053 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 104 | 2026-11-11 05:02 | 20.710 | — | — | — | — | — | — | — | no positive uplift at selected 1k peak |
| 105 | 2026-11-12 05:03 | 6.713 | 11-12 08:44:11 | 31,175.75 | 7.146 | 3.03h | 2.42 | 0.056% | 397.960% | closed |
| 106 | 2026-11-12 12:02 | 15.340 | 11-12 18:24:47 | 3,337.80 | 7.139 | immediate | -0.53 | -0.113% | — | immediate; net loss |
| 107 | 2026-11-13 03:23 | 71.227+ | 11-14 19:07:11 | 667,430.55 | 1.999 | ≥31.50h | — | — | — | open / censored |

## Execution evidence and limits

The study uses historical contract state and executable quote functions, with a hypothetical purchase and financing overlay. It does not assert that these hypothetical transactions occurred. The historical block is known only after publication; a trader must compete for inclusion in a later block, and MEV can consume the edge. No allowance, signed transaction or fund transfer has been submitted.

Morpho's callback ordering supports a collateral-supply callback that borrows, combines the loan with prefunded equity and buys the shares before the final collateral pull. On exit, a repay callback can release the collateral and redeem it before repayment tokens are pulled. That contract-supported path does not inherently require a fee-bearing third-party flash loan. Four complete historical single-market entry probes passed against actual Morpho, Curve and PSM contracts, with only temporary helper code and prefunded helper equity supplied. The April exit route passes at the first eligible block and fails one block earlier. The exit probe tests plumbing with a temporary same-state loan and quarantined proceeds; the intervening counterfactual debt history is validated by the separate integer replay. It does not constitute an EVM replay of every historical cross-market portfolio. [Official Morpho contract reference](https://docs.morpho.org/developers/contracts/blue/) · [Execution-scope audit and probes](backtest_execution_scope.md)

The execution probe caught a one-atomic-unit discrepancy in legacy Curve 3pool: its quote can exceed actual exchange output by one USDC/USDT unit. Both entry conversion and exact-output repayment now include that verified rounding margin. This is a micro-unit adjustment, not a discretionary slippage allowance; subsequent-block price changes remain outside the assumed fill.

**Gas units are estimated, not asserted as exact for each hypothetical bundle.** Actual receipt calibration, actual entry/exit block gas prices and oracle conversions are retained. The unoptimized callback probes use about 610k execution gas for USDC entries and 776k for the USDT entry, before transaction intrinsic gas. The final budgets are 650k for a leveraged entry plus 175k when it includes USDT conversion; additional markets add 150k entry/130k exit units each. Plain redemption adds a 100k-unit USDS-to-USDC wrapper allowance to its no-USDT receipt median; USDT exits add 100k. Secondary-pool entry adds 65k. Failed transactions, MEV bribes, deployment and one-time authorization costs are not included. Every completed row includes half-gas and double-gas sensitivities. Such costs can erase the very small opportunities. [Receipt calibration and its sample limitations](backtest_gas_calibration.md)

Historical lending coverage is complete for the scanned Ethereum Morpho deployment's stUSDS market creations. The broader current protocol/chain search found no additional usable venue, but current negative registry results cannot prove that no unindexed historical wrapper ever offered more leverage. Historical RFQs and expired limit orders are not reconstructed. Entries select one of the two studied Curve pools; simultaneous optimization across every venue is outside scope. [Broader lending coverage](lending_crosschain.md)

## Files and reproduction

- [Main result CSV](../data/backtest/results/episodes_best_1000.csv), including unleveraged, single-market and cross-market variants.
- [Literal 1-USDS objective results](../data/backtest/results/episodes_best_1.csv) and [maximum-dollar objective results](../data/backtest/results/episodes_best_dollar.csv).
- [All scenario JSON](../data/backtest/results/all_scenarios.json), [summary](../data/backtest/results/summary.json) and [validation](../data/backtest/results/validation.json).
- Per-case records under `data/backtest/results/cases/` contain exact inputs, financing legs, conversion quotes, gas assumptions, PSM states and exit-proof links. Financing files preserve raw integer amounts; avoid importing wei columns as floating point.
- [Gas calibration](../data/backtest/costs/gas_calibration.json), [entry validation](../data/backtest/entries/validation.json) and [financing validation](../data/backtest/financing/validation.json).

```bash
.venv/bin/python scripts/backtest_episodes.py --index-only
.venv/bin/python scripts/backtest_entries.py --workers 4
.venv/bin/python scripts/backtest_episodes.py --entry-exits-only
.venv/bin/python scripts/backtest_gas_calibration.py
.venv/bin/python scripts/backtest_results.py --portfolio
.venv/bin/python scripts/backtest_report.py
.venv/bin/python scripts/validate_backtest.py
```

All figure PNGs have matching standalone SVGs in `figures/`. The fixed cutoff keeps every component comparable; later current-market updates elsewhere in the repository are explicitly timestamped.
