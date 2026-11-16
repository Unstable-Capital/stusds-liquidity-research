# Backtest liquidity episodes and size-specific redemption exits

The new backtest panel observes **every one of the 2,615,833 Ethereum blocks** from 23,808,806 through 26,424,638, covering 2025-11-16 02:37:11 through 2026-11-16 02:37:11 UTC. It finds **107 episodes with global stUSDS withdrawal capacity strictly below 100,000 USDS**, and **100 strict-zero episodes**. This supersedes the earlier candidate-only episode count for the backtest; the original research files remain unchanged.

The earlier scan knew 105 under-100k episodes inside hourly low-liquidity candidate intervals. The complete scan adds **2 shorter episodes** that hourly discovery missed. All earlier episode identifiers and boundaries reconcile. Identifiers use the first block (`lt100k_b<block>` or `zero_b<block>`), so adding missed episodes does not renumber existing work.

## What is measured

Each archive request runs a read-only Multicall at a numbered block and returns:

1. `maxWithdraw(syntheticOwner)`: global available USDS, in exact token wei.
2. `maxRedeem(syntheticOwner)`: the maximum number of shares the contract advertises as redeemable.
3. `convertToAssets(10^27)`: exact accrued `chi` in ray units, since `floor(10^27 × chi / 10^27) = chi`.
4. Multicall's block timestamp.

Only the synthetic owner's stUSDS balance mapping entry is increased in temporary `eth_call` state. Total supply, rates, debt, collateral, auction state, and all other account balances remain historical. The mapping slot was independently validated in the original [override evidence](../data/raw/sky_zero_override_validation.json). These are simulations, with no signed transaction or persistent blockchain mutation.

The contract's withdrawal cap is `floor(max(totalSupply × accruedChi − normalizedDebt × accruedDebtRate − auctionDue, 0) / RAY)`, capped by the holder's assets. Giving the synthetic holder ample shares removes the holder cap. Direct state reads therefore automatically include deposits, withdrawals, repayments, borrowing, rate changes, accrual, auction changes and governance effects, without assuming an exhaustive list of event signatures or monotonic liquidity. The implementation is retained in [StUsds.sol](../data/raw/sky_sources/StUsds.sol).

## Episode boundaries

`first_block` and `last_block` are inclusive end-of-block states satisfying the episode condition. `next_sufficient_block` is the first following state with at least 100,000 USDS capacity, or strictly positive capacity for the zero sensitivity. A null next block means right-censoring at the research anchor, not a future recovery. Left-censoring is separately flagged if an episode begins at the first observed block.

The longest observed under-100k episode begins 2026-11-13T03:23:35+00:00 and reaches the last observed state 2026-11-16T02:37:11+00:00, spanning 71.226667 hours. Its right-censored flag is `True`. The longest strict-zero episode begins 2026-11-14T10:26:47+00:00 and has 32.936667 hours between its first and last zero state; its first following positive state is 2026-11-15T19:23:11+00:00.

The optional `episode_clusters_gap_1h.json` groups episodes separated by reopenings no longer than one hour, making repeated short replenishments easier to describe. It does not replace the exact episode manifest or make overlapping hypothetical trades independent.

## Actual position-size exit lookup

`from scripts.backtest_episodes import first_redemption_exit`

`first_redemption_exit(entry_block, shares_wei, anchor_end=26424638, include_entry=False)` searches **every later block** for the first global `maxRedeem` that covers the position's entire share count. `include_entry=True` provides a separate same-state exit sensitivity. Crossing the episode's 100k threshold is insufficient when the position needs more. A position smaller than 100k may conversely become redeemable before its episode ends.

The exit share test uses exact integers and the contemporaneous contract view, without assuming a monotonic NAV or extrapolating rates. Redemption assets are `floor(shares × chi / RAY)`. At a returned exit, the helper independently re-reads `maxRedeem`, verifies `previewRedeem(shares)`, and simulates the actual `redeem(shares, receiver, owner)` call with the temporary holder balance. It checks the returned assets and records the block hash. A position that never becomes fully redeemable is returned as `right_censored`, with no invented exit or realized return.

The convention prices entry at its end-of-block state and begins exit eligibility at the next block. An observed state is not a guaranteed fill: a real transaction observing block B normally lands in B+1 or later, liquidity can be consumed before inclusion, and brief liquidity between transactions inside a block is not measured. The research therefore identifies the first observed full-capacity state, not the earliest transaction an actual holder could have executed. A next-block delay or priority assumption belongs in the execution sensitivity.

The per-entry exports retain both conventions. If the entry state already supports the entire redemption, classify the same-state case as an **immediate redemption opportunity**, with zero holding time and undefined annualized return. Do not turn the next block's timestamp into an artificial 12-second investment period and report its inflated annualized return. Immediate eligibility also requires the recorded same-state `redeem` simulation to succeed.

The helper uses the historical path. It does not add counterfactual primary deposits, alter subsequent borrowers, reserve liquidity for the strategy, or model its effect on other users. Entry trades, financing, liquidation survival, fees and competing uses of capital are handled by the other backtest components.

## Evidence and reproduction

- `data/backtest/episodes/episodes_lt100k.csv` and `.json`: primary complete episode manifest.
- `episodes_zero.csv` and `.json`: strict-zero sensitivity.
- `state_chunks/*.csv.gz`: resumable exact block states, with columns `block,timestamp,withdrawable_wei,max_redeem_shares_wei,chi_ray`.
- `cache/state_index.npz`: rebuildable integer index for rapid repeated searches; `StateIndex.at(block)` exposes exact state. Compressed raw chunks are the retained source; the duplicate cache can be excluded from Git.
- `exit_queries/*.json`: individual successful/censored exit lookups and direct-call validation.
- `exits_best_1`, `exits_best_1000`, and `exits_best_dollar` CSV/JSON files: both exit conventions for all DEX entry objectives, with input-file hashes in `entry_exits_summary.json`.
- `rpc_method.json`, `validation.json`, and `manifest.json`: snapshot, exact call/override, coverage and checks.

The complete scan reconciles 168,787 previously saved capacity observations. Independent direct calls and block headers validate timestamp, capacity, maxRedeem and chi at 54 points including both endpoints. Missing RPC responses are fatal; they are never converted to zero capacity.

Run `PYTHONPATH=. .venv/bin/python scripts/backtest_episodes.py` to resume collection and rebuild manifests, or add `--index-only` once collection is complete. Existing complete chunks are reused. Once DEX entry files exist, `--entry-exits-only` exports all three position-specific exit panels and their on-chain simulation evidence.
