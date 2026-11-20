This ledger covers **every Ethereum block from the first positive stUSDS share mint through the shared finalized anchor**. It begins at block **23,517,637**, **2025-10-06 08:48:11 UTC**, and ends at block **26,453,487**, **2026-11-20 03:02:47 UTC**. All **2,935,851 consecutive blocks** are present. Each state contains the exact integer global withdrawal capacity, maximum redeemable shares, accrued share conversion rate, and block timestamp.

| Window | Strictly below 100,000 USDS | Exactly zero | Strictly below 1 million USDS |
| --- | ---: | ---: | ---: |
| Since first funded share | 108 | 112 | 42 |
| Trailing 365 days | 107 | 111 | 41 |

The trailing-year window is **2025-11-20 03:02:47 UTC through 2026-11-20 03:02:47 UTC**. Canonical episode IDs retain their true start block in both windows. The trailing-year CSVs add explicit window clipping fields. An episode whose recovery remains unobserved is right-censored, with blank future recovery timestamps.

The [official Sky documentation](https://developers.skyeco.com/protocol/tokens/stusds/) identifies the Ethereum stUSDS deployment. The canonical Sky Chainlog resolves `STUSDS` to `0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9` at the anchor. Archive code reads locate the proxy’s first code at block **23,219,535**, **2025-08-25 17:12:23 UTC**. Its preceding block has no code. A complete scan of Deposit events and zero-address Transfer mint events from deployment through the first funding finds the first positive issuance on October 6. Share supply is zero at block 23,517,636 and **0.37 shares** at block 23,517,637. The [first funding transaction](https://etherscan.io/tx/0xb7c422178e9f0159454464fb7e7da48987819f4cc0fe72538b3923f01dae715f) is a dust deposit.

That first deposit predates the public launch period. Sky’s [October 13 pre-launch notice](https://forum.skyeco.com/t/critical-information-about-stusds-before-launch/27315) warned that early funding would remain illiquid while borrowing exceeded supplied capital and described a temporary bootstrapping rate intended to attract sufficient deposits. The ledger therefore labels the initial episode as **bootstrapping**. Its observation begins with funded shares, while the zero-capacity condition already existed before funding. It is left-censored relative to the contract’s earlier unfunded condition.

The initial zero-capacity and below-100,000 episode ends on **October 14 at 21:15:59 UTC**, block **23,578,558**, with **146,358.223754 USDS** available. Capacity first reaches 1 million on **October 14 at 23:19:59 UTC**, block **23,579,175**, with **1,067,566.959085 USDS** available. That above-million interval lasts at least 24 hours. Counting the initial dust-funded interval gives 204.463333 hours until the first above-100,000 state. The bootstrap label prevents this duration from being interpreted as a later market drain.

`episodes_lt100k.csv`, `episodes_zero.csv`, and `episodes_lt1m.csv` contain every strict run. `first_block` is the first state satisfying the condition. `last_block` is the last state satisfying it. `next_sufficient_block` is the first state outside the condition. Each row preserves the preceding, entry, final, and reopening capacities in integer wei and USDS, along with UTC times. Closed duration runs from the entry timestamp to the reopening timestamp. Open duration ends at the observation anchor. The separate `observed_span_seconds` runs only through the final low-state timestamp.

Every below-100,000 row adds four kinds of recovery measurements.

- The duration of the **first** reopening at or above 100,000 ends at the next low-capacity episode. A reopening still present at the anchor is censored.
- The first subsequent state at or above 1 million has elapsed times measured both from episode entry and from the first reopening.
- The first subsequently observed continuous 24-hour interval at or above 1 million records its start and its 24-hour confirmation time. The interval is defined as `[start, start + 86,400 seconds)`. Its confirmation can be established only once all 24 hours are observed.
- Exact-zero subruns are counted within each below-100,000 episode. Their identifiers and total observed duration are retained.

The searches for later above-million recovery can cross intervening short reopenings and repeated shortages. Several episode rows can therefore point to the same eventual recovery. These times are not independent trials and should not be added together. Among **106 completed post-bootstrap episodes**, the first above-100,000 reopening lasts a median **15.7 minutes**. Fifteen last at most 60 seconds, 68 last at most one hour, and ten last at least 24 hours. These are historical episode observations, rather than forecast probabilities.

At the anchor, the below-100,000 episode that began **November 13 at 03:23:35 UTC** remains open after **167.653333 hours**. It contains **17 exact-zero subruns**. The latest zero subrun begins **November 19 at 16:43:35 UTC**, block **26,450,400**. The full period of low capacity includes brief positive reopenings.

The original 2.6-million-block index is reused unchanged. The new prefix contains blocks 23,517,637 through 23,808,805. Two previously captured November 19 extensions are reused, and the new tail covers blocks 26,448,190 through 26,453,487. `panel_manifest.json` records all segments, ranges, and hashes. Compressed prefix and tail observations live in this directory. On a fresh clone, `load_panel()` automatically rebuilds the missing ignored NPZ cache from the 131 tracked compressed state chunks by calling `scripts.backtest_episodes.StateIndex()`. Existing raw chunks and tracked source files remain unchanged. A second copy of the 66 MB index is unnecessary.

Collection uses the local Ethereum archive through read-only calls. The global limit is queried by giving one synthetic holder enough shares through a balance-slot override. Total share supply, protocol assets, debt, rates, and liquidity retain their actual historical values. Each state returns `maxWithdraw`, `maxRedeem`, the exact accrued conversion rate through `convertToAssets(1e27)`, and the timestamp. No transaction is submitted. The capacities are block-end observations. Liquidity that appears and disappears within one block can remain absent from the closing state.

Validation checks all 262 threshold runs, independently repeats direct calls at **874 boundary and recovery blocks**, and reconciles **27 separately read global-accounting states** to `floor(max(0, shares × accrued_chi − normalized_debt × accrued_rate − auction_due) / 1e27)` in USDS wei. The new prefix, old index, both prior extensions, and new tail have contiguous block numbers and strictly increasing timestamps. The anchor hash matches the shared finalized snapshot. `validation.json` and the compressed boundary evidence preserve these checks.

Run these commands from the repository root.

```sh
.venv/bin/python data/history/stusds-drain-lifecycle-2026-11-20/capacities/scan_missing.py
.venv/bin/python data/history/stusds-drain-lifecycle-2026-11-20/capacities/analyze.py
.venv/bin/python data/history/stusds-drain-lifecycle-2026-11-20/capacities/validate.py
```

For other analysis, import `analyze.py` and call `load_panel()`. It returns timestamps and the `cap_lo/cap_hi`, `redeem_lo/redeem_hi`, and `chi_lo/chi_hi` arrays, aligned by `block - first_block`. `at(panel, block)` returns exact quantities. `number(panel, "cap", block)` returns capacity wei. `block_at(panel, timestamp)` returns the last block at or before the requested time. All output writes stay within this capacities directory.
