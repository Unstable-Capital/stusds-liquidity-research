# stUSDS withdrawal shortages through November 19

The panel covers **2025-11-19 03:37:11 through 2026-11-19 03:37:11 UTC**, ending at block **26,446,481**. It contains **2,615,988 end-of-block states** and an aligned **8,761-row hourly grid**. The existing validated full-year ledger was reused. Only **21,843 additional blocks** after November 16 were queried.

The current shortage is unusually persistent in this observation window. Capacity has remained below **100,000 USDS for 144.2267 hours**, since November 13 at 03:23:35 UTC. This is the year's longest such episode and the only one that lasts at least 24 hours. Capacity has remained below **1 million USDS for 166.57 hours**, since November 12 at 05:02:59 UTC. Both episodes remain open at the cutoff.

Strict zero is a separate condition. The latest exact-zero spell starts November 18 at 22:05:59 UTC and lasts **5.52 hours** to the cutoff. The last positive end state, twelve seconds earlier, had only **0.070001621489078737 USDS** available. The longest exact-zero spell in the year lasted **32.94 hours**, beginning November 14 at 10:26:47 UTC.

| Condition | Episodes | Fraction of carried-forward block time | Longest observed episode |
|---|---:|---:|---:|
| zero | 107 | 4.22256% | 32.94000 hours |
| lt100k | 107 | 6.09642% | 144.22667 hours |
| lt1m | 41 | 6.99970% | 166.57000 hours |

| Lookback | Exact zero | Below 100,000 USDS | Below 1 million USDS |
|---|---:|---:|---:|
| 1 days | 99.98611% | 100.00000% | 100.00000% |
| 7 days | 95.46627% | 98.97619% | 99.14881% |
| 30 days | 27.17315% | 29.16157% | 29.98935% |
| 365 days | 4.22256% | 6.09642% | 6.99970% |

Within the ongoing below-100k episode, there are **12 reopenings from exact zero**. **10 last only one positive block**. The largest positive capacity inside this episode is **79,823.551301 USDS**. A small positive reading therefore should not be described as recovery of large-size redemption liquidity. The [positive-window table](current_low_episode_positive_windows.csv) preserves every opening, size and duration.

The last end state supporting at least 100,000 USDS was block 26,403,325 on November 13 at 03:23:23 UTC, with **999,352.710647508888604633 USDS**. The last state supporting at least 1 million USDS was block 26,396,642 on November 12 at 05:02:47 UTC, with **2,109,880.442732588051642558 USDS**. These are contract-wide upper bounds at observed states. A particular holder also needs sufficient shares and must compete with other users.

![Withdrawal capacity across the year and the last week](capacity_history.png)

The collector uses the previously validated Multicall containing `maxWithdraw`, `maxRedeem`, exact accrued `chi` and block timestamp. It increases only a synthetic holder's share-balance mapping entry in an ephemeral `eth_call` override. Total supply, debt, rates, auction amounts and all actual liquidity remain historical. This removes the individual holder cap and exposes global redemption capacity. Forty-five direct view/header checks verify the old/new seam, incremental samples and new episode boundaries. The original ledger's independent arithmetic and storage checks are retained by reference.

An exact-zero state means `maxWithdraw == 0` in integer USDS wei. Positive dust is retained separately. Each episode starts at the first qualifying block end and ends when a later block end no longer satisfies the condition. Its endpoints are inclusive. Open episodes are right-censored at the common cutoff. Duration statistics carry each observation forward to the next block timestamp and clip the interval to the requested year. The final point contributes no duration. These percentages describe that explicit observation convention.

The yearly count does not treat hourly samples as exhaustive. Every block is inspected, so brief reopenings can split episodes even when the hourly chart never shows them. Separate one-hour-gap clusters group nearby episodes for description. Clusters do not replace strict episodes or assert uninterrupted unavailability.

End-of-block zero also does not prove zero availability between transactions or inside a transaction. Deposits, repayments, borrowing and withdrawals can pass funds through the system and leave zero capacity when the block finishes. The panel does not identify transaction priority or establish that an outside holder could capture those temporary funds. Flow events and transaction ordering require separate evidence.

[hourly_capacity.csv](hourly_capacity.csv) is the canonical join for other components. It uses the last block at or before each exact hourly UTC target, with target and actual block timestamps and lag recorded. Read `withdrawable_wei`, `max_redeem_shares_wei` and `chi_ray` as exact integers or strings. `regime_100k` separates `zero`, `positive_below_100k` and `at_least_100k`. [Threshold episodes](episodes_lt100k.csv), [zero episodes](episodes_zero.csv), [million-size episodes](episodes_lt1m.csv), [lookback prevalence](lookback_prevalence.csv), [daily prevalence](daily_prevalence.csv), [summary](summary.json) and [validation](validation.json) provide the derived results.

Run `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/history/stusds-shortages-2026-11-19/capacity/capture.py` from the repository root. Run `analyze.py` from the same folder path to regenerate this note and figure offline. The compressed incremental ledger is retained locally. Original [block-state chunks](../../../../data/backtest/episodes/state_chunks) and their [method](../../../../reports/backtest_episode_method.md) remain the historical source. If the optional original index cache is absent, the script rebuilds an index inside this output directory from those chunks without re-querying the chain.
