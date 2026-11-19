# When did the Sky founder-linked wallet borrow its 77 million USDS?

The **77.08 million USDS** was the outstanding balance on four SKY-backed loans held by the `rune.eth` Safe publicly attributed to Rune Christensen. At **08:49 UTC on 19 November 2026**, it accounted for **47.59% of the market’s 161.97 million USDS** of accrued debt. The most recent draw was **1 million USDS on 26 October**. The Safe already owed **75.60 million** in the preceding block. Every dollar of its **483,455 USDS** increase after that transaction through the snapshot came from interest. [Protos report](https://protos.com/wallet-tied-to-sky-founder-borrowed-1m-days-before-his-company-collapsed/) · [October transaction](https://etherscan.io/tx/0xe9613b5b7b564f6bcba047ae1e19dd2403845a7b2dd4072994e6597be05915e9) · [Block-by-block changes around draws](../data/history/founder-loan-2026-11-19/ledger/event_block_changes.csv)

![Lifetime borrowing by the rune.eth Safe compared with the Sky dashboard, and recent debt growth from draws and interest](../figures/sky_founder_loan_2026-11-19.png)

## When the Safe actually borrowed

| Date (UTC) | What the loan records show |
|---|---|
| 5 Nov–1 Dec 2024 | Four draws in Sky’s legacy MKR-backed staking engine totaled **17.70m USDS**. The first was **4.50m**. |
| 20 Feb 2025 | The largest borrowing day. Nine draws totaled **44.80m** and four repayments totaled **18.19m**, leaving **26.61m net new cash**. The largest individual draw was **13.00m**. |
| 19 May 2025 | Four transactions moved **44.81m** of existing debt into the current SKY-backed engine. Each new draw went to the migration contract and matched the old vault repayment. The Safe received **zero USDS** from these four transactions. |
| 9 Jun 2025 | The Safe received **4.25m** in four fresh draws in the new engine. |
| 14 Oct 2025 | At the first individual stUSDS deposit of at least 1m USDS, the Safe already owed **52.78m** of the market’s **53.01m** accrued debt. stUSDS had **2.59m** in assets at that block. |
| 21 and 28 Oct 2025 | Fresh draws of **2.80m** and **6.697m** respectively. The latter was one transaction across all four vaults. |
| Jan–Mar 2026 | Another **6.76m** in fresh draws. The balance reached **72.16m** by the end of March. |
| 30 Apr–19 Nov 2026 | Three draws totaled **1.35m**. The balance rose from **72.667m** to **77.081m**. Interest contributed **3.063m**, or **69.4%** of the increase. |
| 26 Oct–19 Nov 2026 | The **1.00m** October 26 draw brought the immediate balance to **76.597m**. The Safe made zero subsequent draws or repayments through the snapshot. |

The dashboard’s **MAX** line begins on **25 August 2025**, already showing **49.90m USDS** of market debt. It starts six months after the largest borrowing day. Sky designed early stUSDS deposits to back loans that already existed. [Sky’s stUSDS design](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/README.md#trust-assumptions-and-suppliers-considerations)

In total, the Safe drew **21.857m** of fresh USDS in the current engine across **18 transactions** and made zero repayments there. Its balance reconciles to **44.810m carried over + 21.857m fresh draws + 10.414m interest**. The legacy engine recorded four ordinary repayments in February 2025. [First draw](https://etherscan.io/tx/0xb1fee4dc96f50a6b99c63570d0017a46f5a5d7be06868ed1eefee587adf1ab39) · [13m draw](https://etherscan.io/tx/0x962bb20088c2cdf112f52b2ed4597eb38cd2c6c2d905575269cf91e84eb2bf51) · [Legacy cash flows](../data/history/founder-loan-2026-11-19/origin/legacy_daily_flows.csv) · [Migration receipts and amounts](../data/history/founder-loan-2026-11-19/origin/migration_summary.csv) · [Early stUSDS deposits](../data/history/founder-loan-2026-11-19/origin/stusds_launch_context.json) · [Current-engine events](../data/history/founder-loan-2026-11-19/ledger/owner_events.csv) · [Fresh USDS transfers](../data/history/founder-loan-2026-11-19/ledger/modern_cash_transfers.json)

## Where the loan appears on the dashboard

Select **Total Borrow** on the main chart for the daily balance across all borrowers. The dashboard lists the four vaults separately. Sorted by debt, they ranked **first, third, fourth and seventh**. At its **08:51:45 UTC** refresh, those four balances were **40.606m, 16.170m, 8.473m and 11.831m**. They summed to **77.080m** inside the published **161.963m**. Summing all 39 vault rows reproduces the dashboard total within one wei. The October draw appears as a **Borrow** event on the third vault, numbered **2**. The activity-volume bars on the main page track supplier deposits and withdrawals in stUSDS shares. [Sky dashboard](https://info.skyeco.com/stusds) · [Vault 2 activity](https://info.skyeco.com/collateral/staking-engine/cdps/0x7ef9c6bd6e749106b131f981cf041f5a61e0ea69/activity) · [Dashboard borrower inventory](https://info-sky.blockanalitica.com/groups/staked/ilks/LSEV2-SKY-A/cdps/?p_size=100&order=-debt)

| 26 October 2026 dashboard reconciliation | USDS |
|---|---:|
| Total Borrow at 25 October close | 160,747,905.52 |
| Safe’s new draw | +1,000,000.00 |
| Another borrower’s repayment | −33,961.35 |
| Interest recorded across the market | +27,607.92 |
| **Total Borrow at 26 October close** | **161,741,552.09** |

The daily chart therefore rose **993,646.57 USDS**, about **0.62%**. The later November headlines described a concentration that already existed. During **13 November through 08:49 UTC on 19 November**, the entire market recorded **zero draws, repayments or liquidations initiated**. Accrued market debt nevertheless rose **405,296 USDS**, including **192,885 USDS** for this Safe. That week’s upward slope reflects interest, and the Safe’s existing balance leaves nearly half the credit exposure with one wallet. [Daily dashboard series](https://info-sky.blockanalitica.com/stusds/historic/?days_ago=9999) · [Market cash flows and interest](../data/history/founder-loan-2026-11-19/ledger/recent_market_flows.csv) · [stUSDS withdrawal flows over the same episode](stusds_and_sky_during_withdrawal_shortages_2026-11-19.md)

The two market-wide redemption waves are traced separately. [Why stUSDS utilization reached 100%, with daily borrower and supplier flows](stusds_utilization_spikes_2026-11-19.md)

## Scope and verification

The report tracks the Safe and the vaults the two staking engines identify as its own. At block **26,448,036**, Ethereum’s ENS resolver mapped `rune.eth` to the Safe, which required three of five signer addresses. The named-person attribution comes from public reporting. The evidence establishes which wallet received the loan proceeds. The identities of the key holders and the ultimate use of the proceeds remain unverified. [Reporting and ownership evidence](../data/history/founder-loan-2026-11-19/attribution/ATTRIBUTION.md) · [Pinned Ethereum block](https://etherscan.io/block/26448036) · [Finalized archive check](../data/history/founder-loan-2026-11-19/ledger/anchor_finality.json)

For the upper chart, the Safe’s balance uses the debt multiplier recorded in Sky’s Vat ledger at each UTC daily close, with the last observation intraday. The market line uses the dashboard’s own published observations. The lower chart applies the live borrowing-rate accumulator at each historical block to include interest since its last posting. That timing accounts for the small difference between the dashboard’s balance and the fully accrued balance at the snapshot. Comparing the dashboard with the last Ethereum block of each completed UTC day, 22 observations reflected an earlier on-chain balance from the same evening. Both 25 and 26 October 2026 matched the closing block to within one wei. For May 2025, the four actual migration settlements define the amount carried forward. The old engine’s repayment path used its stored multiplier. [Daily legacy balances](../data/history/founder-loan-2026-11-19/origin/legacy_daily_debt.csv) · [Current-engine debt and interest](../data/history/founder-loan-2026-11-19/ledger/debt_history.csv) · [Dashboard definitions and audit](../data/history/founder-loan-2026-11-19/dashboard/summary.md) · [Daily chart versus closing blocks](../data/history/founder-loan-2026-11-19/dashboard/all_dates_timing_comparison.csv) · [Historical migration rate check](../data/history/founder-loan-2026-11-19/origin/legacy_pending_accrual_control.json)

The current-engine reconstruction reconciles normalized debt at **599 blocks**, including **554 daily or snapshot observations** and each cash-event block with its preceding block. Transactions, event amounts, accumulator values, block hashes and the four ownership mappings are retained alongside the collectors. [Archive collector](../scripts/sky_founder_loan.py) · [Market cash-flow collector](../scripts/sky_founder_loan_market.py) · [Plot source](../scripts/sky_founder_loan_plot.py) · [Current balances by vault](../data/history/founder-loan-2026-11-19/ledger/summary.json)
