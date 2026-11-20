# What caused each stUSDS withdrawal shortage

The attribution covers every block-end shortage from first funding on 2025-10-06 through finalized Ethereum block 26,453,487 at 2026-11-20 03:02:47 UTC. The exact event ledger contains 5,500 deposits, 5,697 redemptions, 288 draws, 299 repayments and 11,364 supplier-accrual Drip logs. There were no supplier Cut events or Lockstake auction events in this interval.

All 262 threshold episodes have entry attribution. Each of the 259 completed episodes also has recovery attribution. The three threshold series overlap, so their episode counts should be read separately.

| Threshold | Entries after the initial funding period | First recoveries, including initial funding | Still open |
|---|---|---|---:|
| Below 100,000 USDS | 106 supplier-redemption entries and one new-borrowing entry | 101 supplier-deposit recoveries and six repayment recoveries | 1 |
| Exactly zero wei | 99 net-interest crossings and 12 supplier-redemption entries | 94 supplier-deposit recoveries and 17 repayment recoveries | 1 |
| Below 1,000,000 USDS | 40 supplier-redemption entries and one net-interest crossing | 41 supplier-deposit recoveries | 1 |

Each series also has one bootstrap entry. At the first positive share mint, funded assets were 0.37 USDS and accrued preexisting LSEV2-SKY-A debt was 52,824,292.880994110349853341 USDS. The initial zero and below-100,000 periods ended on October 14 after capital formation. Their inherited debt condition is identified separately from later supplier exits.

The only post-launch below-100,000 entry directly caused by new borrowing was a 140,000-USDS Draw on 2026-01-12 at 21:12:47 UTC. Its owner and recipient were both `0xf65475e74c1ed6d004d5240b06e3088724dfda5d`. This is the [emitted transaction evidence](https://etherscan.io/tx/0x1af1bcc92346ecff2d0d9a2e8c446ea4f1db47e01c9f27df8d7dde42e8994369). The event identifies the flow and address without establishing a motive.

An exact-zero crossing often marks interest consuming the last small amount of capacity after an earlier withdrawal. The 99 interest-driven zero entries are therefore consistent with redemptions causing almost all entries below 100,000 USDS. The separate lead-up windows and the transaction ledger preserve those earlier withdrawals.

The current below-100,000 episode began on 2026-11-13 at 03:23:35 UTC and remains open at the cutoff. Across its low-state blocks, including the entry block, deposits totaled 824,149.382600600910738957 USDS, redemptions totaled 2,312,849.321163091959540747 USDS and repayments totaled 521,177.170616600525401444 USDS. New borrowing was zero. Supplier accrual was 436,953.373647970402174541 USDS and borrower accrual was 468,858.979228857573707394 USDS. Their net effect reduced the signed withdrawal gap by 31,905.605580887171532854 USDS. Repayment timing and integer share accounting improved the gap by another 45.157328160366084651 USDS.

Recent repayments produced brief positive closing balances while the below-100,000 episode persisted. On November 19 at 12:15:23, a 413,660.170616600525401444-USDS repayment shared its block with 404,578.866661872573376156 USDS of redemptions. Closing capacity was 8,896.686027155297740876 USDS. At 12:34:23, a 7,500-USDS repayment produced closing capacity of 7,483.181950370643735572 USDS. At 16:43:11, a 100,017-USDS repayment and 31,663.875209389264556353 USDS of redemptions left 68,342.233990004162937132 USDS. All three blocks stayed below the 100,000-USDS threshold.

At the final block, accrued supplier assets were 161,515,349.259874213839317303 USDS and accrued debt was 161,515,379.765425322279561219 USDS. Auction principal was zero. The signed gap was therefore negative 30.505551108440243916 USDS and the floored withdrawal capacity was zero. Clipper reported `stopped = 3`, zero lifetime kicks and zero active auctions. These measurements identify the accounting state and observed flows. Recovery value under future collateral sales is a separate question.

Every boundary is verified against independent archive reads. All 863 states reproduce the withdrawal-capacity formula exactly. Chronological replay of the full event ledger also reproduces total shares, normalized debt, stored rates and rate clocks exactly at those same states. All 521 boundary decompositions have zero RAD reconciliation error. Physical USDS cash ledgers also reconcile exactly at every boundary and over every low spell. A separate check matches all 1,250 relevant events in the previously collected independent 30-day ledger.

The [method](METHOD.md), [per-episode totals](episodes.csv), [entry and recovery rows](boundaries.csv), [cash-event ledger](events.csv), [configuration changes](configuration_changes.csv) and [validation results](validation.json) contain the reproducible detail. All amounts in this note are USDS units and displayed decimals are rounded. The CSVs retain exact integer inputs and high-precision decompositions. The limits concern final block states, so they also preserve the distinction between a low closing balance and liquidity that was briefly available within a block.
