# Incremental article evidence through 23 November 2026

All current observations use finalized Ethereum block **26,475,366**, timestamp **2026-11-23 04:13:11 UTC**, hash `0xa928738abd3bffaf2ab7a07bb8c0298ff89d7ac260d7459c5957c4e1851f8cd9`.

The previous verified panel ended at block 26,453,487 on November 20. This directory adds every one of the next **21,879 blocks**, producing **2,957,730 contiguous funded-lifetime states** from block 23,517,637. The older panel is reused read-only from the existing private research checkout. No full-year rescan was performed.

`capacities/tail/26453488_26475366.csv.gz` retains the exact incremental states. Its columns are block, timestamp, global withdrawable USDS atomic units, global redeemable stUSDS atomic units and exact accrued conversion rate in ray units. `capacities/incremental_manifest.json` records the unsigned archive-call payload and limited synthetic-holder share-balance override. Global accounting and historical cash are unchanged by that override. Every read is pinned to its historical block.

The seven `attribution/raw/*_logs.json.gz` envelopes retain the new Ethereum event logs, the earlier source path and SHA-256, and the exact contract/topics/block range. The earlier log streams are merged only while rebuilding the derived full-lifetime ledgers. Fresh boundary balance-sheet reads are retained separately. `generated_csv_manifest.json` hashes the larger derived CSVs and header cache. The private research repository includes the generated ledgers and the header cache alongside the inputs needed to rebuild them.

Run the commands below from this directory with the existing research environment. Earlier tracked compressed state chunks and event archives must remain available at their recorded source paths. The old derived NPZ can be rebuilt by the existing `scripts/backtest_episodes.py` index helper when absent.

```sh
research_python=.venv/bin/python
"$research_python" -B extend_capacity.py
"$research_python" -B capacities/analyze.py
"$research_python" -B capacities/validate.py
"$research_python" -B attribution/capture.py
"$research_python" -B attribution/attribute.py
"$research_python" -B attribution/validate.py
```

All validation passed. The capacity checks include 919 direct boundary/recovery observations and 27 independent accounting observations. The event replay reconciles 909 balance-sheet states and 551 threshold boundaries. Cash and exact signed-gap residuals are zero.

The article worktree consumes this directory through `STUSDS_LIFECYCLE_DATA`. Its `evidence/sustained-episodes/build.py` rebuilds the grouped episodes, independently verifies 1,041 archive states and 23 boundary receipts, and reconciles 80 cash-flow periods. Its `refresh_flows.py` checks the 35 new cash logs against successful receipts and produces the exact trailing-30-day totals. Its `concentration/analyze.py` uses the full Vat mutation history and independently checks the current owner mapping, debt and collateral. All three chart outputs and their manifests remain in the article worktree.

The cutoff has zero withdrawable USDS. The ongoing grouped shortage began on 10 November at 19:50:47 UTC and has lasted at least 296.3733 hours. There are no new below-100,000 dips in the extension, because no closing state regained that threshold. Fifteen additional strict-zero spells include dust-level transitions. The largest new positive closing state was only 309.5751 USDS. Repayments and redemptions can occur within a block while its closing balance remains depleted.
