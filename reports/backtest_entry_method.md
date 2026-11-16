# Backtest entry selection: historical Curve discounts and trade size

This component finds the best **hindsight entry state** within each supplied episode of stUSDS primary withdrawal capacity below 100,000 USDS. It then chooses the single-pool purchase size that maximizes **stUSDS NAV value received minus USDS spent**, after the historical Curve fee. It does not treat that uplift as realized profit: financing, gas, stablecoin conversion costs, liquidation risk, primary-redemption timing and the feasibility of unwinding leverage are handled by the separate financing/exit backtest.

## Scope and episode definitions

The input is the canonical [below-100k episode manifest](../data/backtest/episodes/episodes_lt100k.csv). An episode includes every block from `first_block` through `last_block`; `next_sufficient_block`, where present, is the first subsequent block at or above 100,000 USDS. Stable IDs are `lt100k_b{first_block}`. A one-block reopening can split two episodes; this does not necessarily identify two economically independent funding crises or permit two sequential trades. The canonical discovery examines all **2,615,833 blocks** in the anchored year and finds **107 below-100k episodes**. Its `coverage` field is `complete_year_every_block_end_state`; the [entry summary](../data/backtest/entries/summary.json) carries the same scope.

The search evaluates **every end-of-block state within each episode after pool deployment**, comparing both historically important Curve venues:

| Venue | Pool | Deployment block | Capital path |
|---|---|---:|---|
| USDS / stUSDS | `0x2c7c98a3b1582d83c43987202aeff638312478ae` | 23,906,029 | USDS → stUSDS |
| sUSDS / stUSDS | `0xb0cefac820228827a3f40deedbca88d5de44bca9` | 23,899,524 | USDS → exact historical sUSDS mint → stUSDS |

The strategy asset remains **stUSDS**. sUSDS appears only as the second pool's counterasset. Before deployment, a venue is unavailable rather than assigned a zero price. The secondary pool was unfunded for its first 69 deployed blocks: both tested quote sizes revert against zero reserves, and those states are recorded as unquotable. Missing quotes from a funded pool fail the collector rather than silently disappear.

This is a **single-venue Curve search**, not a claim to find the best trade on every historical DEX or aggregator. It does not reconstruct expired RFQs, limit orders, an aggregator's historical routing policy, or the user's exchange/account permissions. The two pools are compared independently; their independent quotes are never added as if they were a sequential route.

## Three entry objectives

For each block and each available pool, direct archive `eth_call` requests obtain actual fee-inclusive `get_dy` outputs for **1 USDS** and **1,000 USDS** of input capital. The sUSDS route uses the corresponding exact counterasset shares, and its capital cost is checked using `previewMint` at every selected entry. NAV is `stUSDS.convertToAssets(1e18)` at the same block.

For capital cost `q`, output shares `s`, and USDS NAV per share `v`, entry discount is:

```text
D(q) = 1 - q / (s × v)
```

A larger positive number means the stUSDS is cheaper than its contemporaneous NAV. This is distinct from percentage return on invested capital, `(s × v - q) / q`.

The outputs deliberately retain three interpretations:

- [entries_best_1.csv](../data/backtest/entries/entries_best_1.csv): the block/venue with the greatest discount on a 1-USDS purchase, followed by optimal dollar sizing at that state. This closely approximates a small-trade price but can select economically negligible dust pools.
- [entries_best_1000.csv](../data/backtest/entries/entries_best_1000.csv): the block/venue with the greatest discount on a 1,000-USDS purchase, followed by optimal sizing. This is a consistent size-sensitive benchmark; it can miss a real but smaller-than-1,000-USDS opportunity.
- [entries_best_dollar.csv](../data/backtest/entries/entries_best_dollar.csv): the block/venue with the largest numerically optimized total NAV uplift across every scanned block. This answers a different question from the largest percentage discount.

[objective_comparison.csv](../data/backtest/entries/objective_comparison.csv) places all three choices side by side. A nonpositive result at the selected 1,000-USDS peak means **that selected state/venue has no positive optimal uplift**; it is not necessarily a statement that no smaller trade on another venue existed during the episode. The dollar-objective file is the relevant cross-check.

## Trade-size optimization and fees

At the selected state, the objective is:

```text
U(q) = NAV × Curve_output_after_fee(q) - USDS_cost(q)
```

The implementation loads historical balances, rate multipliers, amplification, base fee and off-peg fee multiplier. It follows the retained Curve integer invariant and dynamic-fee arithmetic. Every successful 1-USDS and 1,000-USDS historical output is checked exactly against the deployed `get_dy`; every selected optimized size is then separately verified through another historical `get_dy`. Curve fees are already deducted from output. The protocol/admin share of that fee is **not deducted a second time**. [Curve integration and dynamic fees](https://docs.curve.finance/developer/integration/stableswap-ng/) · [Curve quote implementation](https://docs.curve.finance/developer/amm/stableswap-ng/utility-contracts/views/)

For the secondary venue, the accrued sUSDS conversion factor is recovered at full ray precision via `convertToAssets(1e27)`. Minting `x` counterasset shares costs `ceil(x × factor / 1e27)` USDS; deposit shares round down. The selected quote's `previewMint`, `previewDeposit` for both benchmark amounts, and `maxDeposit` are checked on-chain. The pool's own stored rate is also read, rather than assuming it equals 1 USDS or substituting a rounded display price. The exact input and output integers remain in each entry record.

There is **no arbitrary 1m-USDS search cap**. A purchase cannot return more stUSDS than the pool owns. Therefore, input capital at or above `pool_stUSDS_inventory × contemporaneous_NAV` cannot generate positive NAV uplift. That inventory value provides a sufficient finite upper search bound. Global coarse probes, golden-section searches and multiple local grids retain the best evaluated integer quote; selected results receive finer local probes. An independent 1,024-point global size grid checks each distinct profitable selected candidate.

The result is a practical **numerical optimum**, not an exhaustive proof over every possible wei input. Tiny fee-rounding discontinuities can create almost identical optima at slightly different quantities. The validation reports the largest improvement found by the independent grid and fails if it exceeds 0.01 USDS. It does not claim that the final printed wei quantity is uniquely optimal.

The optimized `quantity_usds` is the **total Curve purchase input**. Leverage changes the equity and debt financing that input; multiplying this already optimized pool input by a leverage factor would move the trade away from the stated optimum. Historical lending capacity can prevent the desired funding even when the DEX quote exists.

## Findings across the complete episode set

The complete 107-episode manifest required **110,104 post-deployment block states** and **434,394 successful benchmark quote checks**. Another 138 quote slots correspond to the two sizes in the secondary pool's 69 unfunded blocks. **Nineteen entire episodes precede both identified pools.** There are no missing quotes in funded pools. [summary.json](../data/backtest/entries/summary.json) provides the machine-readable totals.

The full-block search identifies a larger November dislocation than the earlier hourly chart: **14 November 2026, 19:07:11 UTC, block 26,415,209**. At the main USDS/stUSDS pool, the 1-USDS discount was **3.9260%** and the 1,000-USDS discount **3.9004%**. At that same block, the optimum was approximately **667,430.55 USDS**, receiving **619,142.783 stUSDS** and generating **4,294.05 USDS of NAV uplift after Curve fees**, before the remaining strategy costs. The sized average discount was only **0.6393%**, and the Curve fee valued at NAV was **859.51 USDS**. All three entry objectives select this block for the open November episode. This is an intrahour observation, not a contradiction of the more coarsely sampled hourly peak. The peak lasted only one recorded block state: the following two blocks quoted about **3.443%** for 1 USDS, and the third following block about **2.210%**. The highest discount therefore cannot be assumed to remain available while a trader reacts. [Adjacent-block evidence](../data/backtest/entries/peak_neighborhood.csv)

Two adjacent April 19 episodes also matter:

| Episode | Selected UTC | Curve input | Potential NAV uplift after pool fee |
|---|---|---:|---:|
| `lt100k_b24915112` | 2026-04-19 16:26:47 | 1,021,043.65 USDS | 1,361.27 USDS |
| `lt100k_b24915126` | 2026-04-19 16:30:23 | 916,265.78 USDS | 1,031.58 USDS |

The first demonstrates why an arbitrary 1m cap would be inappropriate. Both entries are hindsight state quotes. Their close timing does not establish that a trader could deploy, redeem, repay and redeploy between them.

Across the complete set, 59 episodes have some positive optimized dollar uplift, but **only 11 exceed 1 USDS and only three exceed 100 USDS** before gas and financing. Many percentage peaks occur in a dust pool and do not support meaningful deployment. Arithmetic sums across these independent counterfactual quotes are **not portfolio profit**: entries can overlap, the trader's own fills would change the historical liquidity path, and the current November episode has no observed qualifying exit at the anchor date.

## Hindsight and reproducibility limits

A quote is measured after the selected historical block. A real trader observes that state only after block publication and competes to execute subsequently; the backtest does not prove that the same fill would survive the next block, fees, MEV or competing orders. The search intentionally uses future information within an episode to select its best state. It is an opportunity upper-bound study, not a deployable signal or an out-of-sample strategy test.

The script and retained state evidence are [backtest_entries.py](../scripts/backtest_entries.py), per-episode `*_states.jsonl.gz` and `*_search.json` files under [data/backtest/entries](../data/backtest/entries). Each selected record includes exact input USDS, pool input, output stUSDS, NAV, block/hash/time, historical pool fee and the counterasset checks. Parse the `*_wei` columns as strings/integers; mixed missing rows can cause automatic dataframe float conversion to lose precision.

```bash
.venv/bin/python scripts/backtest_entries.py --workers 4
```

Completed episodes with unchanged boundaries are reused. New or expanded episodes trigger archive reads only for their own search. The three manifests update atomically as episodes finish. The entry scanner reads only the user's local Ethereum archive and never submits transactions. [Validation](../data/backtest/entries/validation.json) records complete within-episode block coverage, quote agreement, accounting, inventory bounds and independent size checks. Canonical episode discovery and the financing/redemption backtest determine the remaining scope and economic feasibility.
