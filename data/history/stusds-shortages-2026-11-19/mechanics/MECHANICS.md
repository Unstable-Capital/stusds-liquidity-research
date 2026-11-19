# USDS, stUSDS and the two lending layers

The SKY-backed borrower owes **USDS**. A stUSDS holder owns shares in the separate USDS risk-capital module that supports those loans. All current figures below use Ethereum block **26,446,481**, dated **November 19, 2026 at 03:37:11 UTC**.

USDS is the protocol's fungible stablecoin. Its broader collateral arrangements include stablecoins, crypto-backed credit and real-world financial assets. A USDS token issued through a SKY loan is the same token used elsewhere in the system. This review checks the SKY credit module and conversion route, and does not independently revalue the entire USDS backing portfolio. [Official USDS description](https://sky.money/blog/what-is-usds)

The two lending relationships have different collateral and creditors.

| Relationship | Borrower posts | Borrower receives and owes | Funding or risk capital |
|---|---|---|---|
| Sky Lockstake | SKY in a Lockstake urn | USDS | stUSDS supplies segregated USDS risk capital |
| Morpho looping market | stUSDS shares | The market's USDC, USDT or USDS | That Morpho market's stablecoin suppliers |

The current Morpho market parameters independently confirm stUSDS as collateral for all three listed loan tokens. Morpho keeps its own loan balances, liquidity, interest model and liquidation rules. An empty stUSDS redemption allowance does not establish that a Morpho market has no stablecoins to lend. [Pinned market parameters](morpho_market_relationships.json), [Morpho market launch description](https://forum.morpho.org/t/announcing-sky-money-usdc-usdt-risk-capital-vaults/2182)

A primary stUSDS deposit transfers USDS into the stUSDS contract and mints shares. Those deposited tokens remain in the contract. The stUSDS accounting sets a ceiling for the separate SKY loan book. A SKY draw increases debt in Vat and mints USDS to the borrower through UsdsJoin. A repayment transfers USDS to the Lockstake engine and burns it. Repayment releases the debt encumbrance on stUSDS capital without depositing the repaid tokens into stUSDS. The underlying accounting uses legacy Dai terminology, while the actual loan token is USDS. [Lockstake source](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeEngine.sol), [UsdsJoin source](https://github.com/sky-ecosystem/usds/blob/master/src/UsdsJoin.sol)

This is visible in actual receipts. A [1,000,000-USDS draw on October 26](https://etherscan.io/tx/0xe9613b5b7b564f6bcba047ae1e19dd2403845a7b2dd4072994e6597be05915e9) minted USDS directly to the borrower, with no transfer out of stUSDS. A [196,817-USDS repayment on October 27](https://etherscan.io/tx/0xfc04207ec59dc17e442a13cf1c8e65eaa0bedc48130ec782753b7a98cae5d848) transferred USDS into the engine and burned it. Full receipts and decoded transfers are saved in [receipt evidence](receipt_transfer_evidence.json).

Buying stUSDS from another holder transfers existing shares. That secondary purchase adds no primary USDS capital. Primary minting does add capital, subject to the deposit cap. The withdrawal allowance is the positive remainder of share assets after accrued SKY debt and auction debt excluding liquidation penalties, with fixed-point rounding and an additional limit for the owner's balance. [stUSDS implementation](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol)

| Pinned balance-sheet item | Amount |
|---|---:|
| stUSDS total assets | 161,947,147.002135 USDS |
| Physical USDS held by stUSDS | 161,944,371.608319 USDS |
| Accrued SKY loan debt | 161,947,427.357154 USDS |
| Auction debt | 0 USDS |
| Assets less accrued debt | −280.355018 USDS |
| Global primary withdrawal allowance | 0 USDS |
| New SKY borrowing headroom after accrual | 0 USDS |
| Remaining primary deposit allowance | 57,052,852.997865 USDS |
| NAV per stUSDS share | 1.086669971132901617 USDS |
| Supplier APY / borrower APY | 19.74% / 20.09% |

The 2,775.393817-USDS difference between physical tokens and accrued asset value is unbooked supplier yield, apart from negligible share-rounding dust. The −280.355018-USDS funding gap is sufficient to block redemption. It is a difference between accrued accounting balances and does not establish an equivalent realized SKY collateral loss. Supplier yield is accrued by minting USDS through Vat and UsdsJoin. It is not a direct transfer of each borrower's cash interest. [Exact balance sheets and raw integers](balance_sheets.json), [stUSDS accrual source](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol)

There are **39 indebted urns** owned by 36 addresses, holding exactly **9,149,116,600.441102947790765285 SKY**. All locked SKY totals **17,434,166,729.387144219311829854 SKY**. The remaining **8,285,050,128.946041271521064569 SKY** belongs to debt-free positions and is excluded from borrower backing. SKY custody is at the engine or its governance delegates. Current delegate stakes and the engine's balance cover the indebted urn quantities. The stUSDS contract itself holds zero SKY. Candidate normalized debts reconcile exactly to Vat's total debt quantity. [Inventory and custody evidence](credit_inventory_summary.json), [custody checks](custody.json)

stUSDS is designed to absorb losses from this credit book. When collateral is exhausted and an auction leaves debt uncovered, the Clipper can call `cut`. That call reduces the share-value accumulator and burns up to the available stUSDS USDS assets through UsdsJoin, crediting the Vow's internal balance. This is economic loss absorption in code, with a limit set by available capital. It does not guarantee full insulation of ordinary USDS, an unconditional legal priority, or immediate dollar redemption. Other USDS system exposures remain separate risks. [Clipper loss path](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeClipper.sol), [stUSDS loss implementation](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol)

Governance can upgrade stUSDS and call `cut` directly. Rates and limits can change, and the source explicitly notes that supplied assets need not always cover accrued debt. There is no contractual recovery deadline for withdrawals. At the pinned block, the Clipper remains at `stopped = 3`, with zero auction starts and zero active auctions. Twelve positions carrying **71,804,174.289219 USDS** of accrued debt are below the actual stored Vat safety threshold. The configured oracle cap is $0.025 and the required collateral ratio is 120%. The launch notice described manual governance intervention while automatic SKY liquidations were disabled. That historical policy is not evidence of a scheduled rescue or tested automatic liquidation throughput. [stUSDS trust assumptions](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/README.md), [official launch notice](https://forum.skyeco.com/t/critical-information-about-stusds-before-launch/27315)

The PSM operates on USDS and USDC rather than stUSDS shares. It holds **2,550,405,668.155642 USDC** at this block, with zero swap tolls and sufficient pocket allowance. Read-only execution of the actual wrapper converted **1,000,000 USDS to exactly 1,000,000 USDC**, and the reverse route also succeeded. At the same block, redeeming one stUSDS share reverted with `StUsds/insufficient-unused-funds`. The simulations changed only a synthetic wallet's input balance and helper code. Protocol inventories and withdrawal limits were unchanged. [Primary-route proofs](primary_route_summary.json), [PSM documentation](https://developers.skyeco.com/protocol/liquidity/litepsm/), [wrapper source](https://github.com/sky-ecosystem/usds-wrappers/blob/dev/src/UsdsPsmWrapper.sol)

Recent flows explain the shrinking allowance. The table uses USDS amounts and ends at the common snapshot.

| Window | Deposits | Withdrawals | Net deposits | SKY draws | SKY repayments |
|---|---:|---:|---:|---:|---:|
| 30 days from October 20 | 68,170,723.05 | 87,293,777.74 | −19,123,054.70 | 1,273,443.00 | 1,086,484.83 |
| 7 days from November 12 | 3,150,616.32 | 7,400,421.71 | −4,249,805.40 | 0 | 0 |
| Since November 16 at 02:37:11 | 608,768.69 | 593,144.10 | +15,624.59 | 0 | 0 |

No `Cut` occurred in these windows. Physical token changes reconcile exactly to deposits minus withdrawals plus minted supplier yield. Since the prior November 16 snapshot, assets rose by 201,978.042465 USDS while debt accrued by 202,249.414551 USDS. Recent positive net deposits therefore did not restore a meaningful unused balance. Gross deposits and withdrawals can reuse the same capital. Retaining loans while interest accrues establishes current behavior, rather than future borrower solvency. [Exact flow windows](flow_windows.json), [ordered events](events.csv)

End-of-block shortage durations need an execution caveat. On November 16, block **26,425,749** contained a **339,999.198531-USDS deposit** in transaction 35 followed by a **275,282.328256-USDS withdrawal** in transaction 36. The block ended with only **63,862.579942 USDS** available and the next block ended below one withdrawable wei. A continuous series of sub-100,000-USDS end states therefore coexists with a larger successful intrablock withdrawal. The observed ordering does not establish that another holder could reserve that opening. [Deposit transaction](https://etherscan.io/tx/0xb6b432d96fcabf299e8c32f54627c86beb38b0aa8b66559ccf3d08ede6f27587), [withdrawal transaction](https://etherscan.io/tx/0x9130cf8adafb44593b6e708ba03c5347dba4c0ba3438eb57b72594bfbde07209)

The latest strict-zero episode starts on November 18 at 22:05:59 UTC. A 17.608554-USDS deposit during that episode reduced the accounting deficit from about 252.81 to 235.39 USDS, while end-of-block withdrawal capacity stayed zero. There were no withdrawal, draw, repayment or cut events in that episode through the anchor. The full continuous-capacity scan is in the sibling `capacity/` folder. [Episode flow context](episode_flow_context.json)

Canonical Ethereum addresses are independently checked against the Sky chainlog at the common block.

| Contract | Address |
|---|---|
| USDS | `0xdC035D45d973E3EC169d2276DDab16f1e407384F` |
| stUSDS | `0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9` |
| SKY | `0x56072C95FAA701256059aa122697B133aDEd9279` |
| Lockstake engine | `0xCe01C90dE7FD1bcFa39e237FE6D8D9F569e8A6a3` |
| UsdsJoin | `0x3C0f895007CA717Aa01c8693e59DF1e8C3777FEB` |
| USDS PSM wrapper | `0xA188EEC8F81263234dA3622A406892F3D630f98c` |
| Underlying LitePSM | `0xf6e72Db5454dd049d0788e411b06CfAF16853042` |
| Morpho | `0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb` |

[addresses.json](addresses.json) records the other linked contracts and deployed-code hashes. Reproduce the state and event ledger with `collect.py` in this folder, then run `context_and_psm.py` for the ordered-event context and read-only route proofs. Use the repository's `.venv/bin/python`. Public-source snapshots and hashes are retained. The analysis combines source review with deployed-contract state and execution checks, without claiming an independent full bytecode rebuild of every protocol contract.
