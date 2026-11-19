The large October and November declines in redemption capacity were driven by supplier redemptions. Both first exact-zero crossings occurred after redemptions had left a tiny residual buffer. Borrower interest then grew faster than supplier assets and exhausted that residual.

| Milestone | UTC time | Block | Withdrawable USDS after block |
| --- | --- | ---: | ---: |
| October first below 100,000 | 2026-10-30 23:48:59 | 26,308,965 | 1,947.911686 |
| October first exact zero | 2026-10-31 01:58:35 | 26,309,610 | 0 |
| Recovery above 1 million | 2026-10-31 17:11:35 | 26,314,153 | 2,357,696.754417 |
| Recovery peak | 2026-11-02 13:53:59 | 26,327,523 | 25,258,385.493309 |
| November first below 100,000 | 2026-11-10 19:50:47 | 26,386,717 | 75,780.582853 |
| November first exact zero | 2026-11-10 22:22:11 | 26,387,469 | 0 |
| Another recovery above 1 million | 2026-11-12 01:51:47 | 26,395,690 | 1,991,112.978532 |
| Brief near-million reopening | 2026-11-13 03:22:59 | 26,403,323 | 999,354.015028 |
| Ongoing below-100,000 episode begins | 2026-11-13 03:23:35 | 26,403,326 | 997.397444 |
| Latest tiny reopening | 2026-11-19 08:10:47 | 26,447,843 | 23.258078 |
| Latest exact-zero episode begins | 2026-11-19 08:10:59 | 26,447,844 | 0 |
| Shared finalized snapshot | 2026-11-19 09:20:23 | 26,448,189 | 0 |

The October 30 threshold block contains a **640,000 USDS redemption**, taking capacity from 641,948.432618 to 1,947.911686 USDS. The day ends with 1,918.375447 USDS still withdrawable. The last redemption before the first zero occurs at October 31 01:30:59 and withdraws 3,300.421625 USDS, leaving 73.614396 USDS. At the zero-crossing block, there are no deposit, withdrawal, draw, or repayment events. Capacity falls from 0.034624 USDS to zero as accrued borrower debt grows about 0.537081 USDS more than supplier assets over that block.

On November 10, the threshold block contains a **2.2 million USDS redemption**, taking capacity from 2,275,781.076059 to 75,780.582853 USDS. The last redemption before zero withdraws 6,120 USDS at 21:59:35 and leaves 71.060033 USDS. At 22:22:11, capacity moves from 0.054658 USDS to zero with no cash-flow events. Accrued borrower debt grows about 0.633979 USDS more than supplier assets in that block.

The daily cash flows show the scale of the drain. October 30 has **14,180,521.629143 USDS withdrawn**, **200,334.997837 deposited**, **zero new borrowing**, and **5,553.41 repaid**. Its net supplier outflow is 13,980,186.631306 USDS. November 10 has **14,199,121.175439 USDS withdrawn**, **857,624.578780 deposited**, and **zero borrowing or repayments**. Its net supplier outflow is 13,341,496.596660 USDS. These amounts are the USDS asset values in contract events. Share counts are recorded separately.

The recovery between these waves was substantial. Capacity remains at least 1 million USDS at every observed block end from October 31 17:11:35 until November 10 19:50:35. It is 6.209682 million at October 31 day end, 15.247720 million at November 1 day end, and 18.779035 million at November 2 day end. The exact maximum over this interval is 25.258385 million on November 2. The shorter November 12 recovery above 1 million lasts from 01:51:47 until the next below-million block at 05:02:59.

On November 13, a roughly 999,354 USDS reopening lasts 36 seconds before a 998,354.661013 USDS redemption starts the continuing below-100,000 period. That period remains open at the shared finalized snapshot. Positive balances occur within it, so its duration differs from a strict zero-capacity duration. The new 1,708-block extension contains one positive block, at November 19 08:10:47. Deposits and redemptions in that block leave 23.258078 USDS. Subsequent redemptions and accrual reduce the integer withdrawal limit to zero in the following block. A positive signed accounting buffer smaller than one wei still produces an integer `maxWithdraw` of zero.

The measurement reuses the independently validated every-block ledger in `data/backtest/episodes/cache/state_index.npz` and the extension in `data/history/stusds-shortages-2026-11-19/capacity/incremental_states.csv.gz`. The new extension preserves all block-end states from 26,446,482 through 26,448,189 in this folder. Calls use the local Ethereum archive. A read-only balance override gives one synthetic holder enough shares to measure the global limit. It changes neither total supply, debt, rates, nor protocol liquidity. No transaction is submitted. The final block hash is verified against the shared finalized snapshot.

For detailed milestone and daily states, available capacity is independently reconciled to `floor(max(0, S × chi − Art × accruedRate − Due) / 1e27)`, in USDS wei. `chi` and `accruedRate` include elapsed interest at each block timestamp. The cash-flow bridge separately records deposits, withdrawals, draws, repayments, supplier asset growth, borrower debt growth, and auction obligations. Its exact signed-buffer identity is `Δbuffer = deposits − withdrawals − draws + repayments + noncash supplier growth − noncash borrower growth − ΔDue`. Noncash growth includes interest and integer rounding. Clipping negative signed buffers to zero explains why a period can have zero capacity at both endpoints while its deficit changes.

`milestone_attribution.csv` gives each trigger block and its predecessor, including transaction hashes. `daily_attribution.csv` gives complete UTC dates through November 18 and a partial November 19 through 09:20:23. `depletion_intervals.csv` bridges each initial low-capacity block through its first zero. The three episode CSVs distinguish exact zero, strictly below 100,000, and strictly below 1 million. Temporary liquidity within a block can be consumed before its closing state and is outside these duration measurements.

Run `.venv/bin/python data/history/stusds-utilization-2026-11-19/capacity/capture.py` from the repository root. Saved logs and detailed contract states are reused. The outputs remain inside this capacity directory and prior study files remain unchanged.
