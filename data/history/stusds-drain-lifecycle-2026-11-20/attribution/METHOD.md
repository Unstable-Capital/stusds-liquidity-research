# Causal accounting for every stUSDS withdrawal shortage

This dataset attributes every strict withdrawal-capacity episode from the first funded stUSDS share at Ethereum block 23,517,637 through finalized block 26,453,487. The latter block is dated 2026-11-20 03:02:47 UTC. The episode boundaries come from the complete block-end capacity ledger in the adjacent `capacities` directory. The three conditions are capacity below 100,000 USDS, capacity equal to zero wei and capacity below 1,000,000 USDS. A positive balance smaller than one USDS is therefore distinct from exact zero.

`events.csv` is the reusable lifetime cash-event ledger. `amount_raw` is an integer in the token's smallest unit. `amount_usds` and `amount_sky` preserve exact decimal units in separate columns. Deposit, Withdraw, Draw, Wipe and Cut amounts refer to USDS assets. OnKick, OnTake and OnRemove amounts refer to SKY collateral. Drip records supplier yield that was actually minted. Drip is not added to virtual asset accrual a second time. Each row includes its block, UTC, transaction hash, transaction and log index, and emitted owner, caller or receiver fields where available.

`vat_events.csv` records every relevant normalized-principal mutation and interest-rate crystallization. `governance_events.csv` records configuration logs, including ordinary automatic Vat debt-ceiling refreshes. A configuration log does not by itself establish a new governance decision. `auction_events.csv` retains auction events if any occurred. Compressed raw logs, the exact requests and hashes are retained under `raw` and in `event_manifest.json`.

The deployed Vat and Jug use different anonymous LogNote layouts. Vat puts the ilk in topic 1 and does not include an indexed caller. Jug puts its caller in topic 1 and the ilk in topic 2. The collector uses the appropriate filter for each contract. Every Vat Fold in the interval must equal the rate change calculated from the preceding Jug rate and clock before the replay advances that clock. Vat line changes sharing a stUSDS accounting transaction are identified as such without inferring a caller from a nonexistent field. `configuration_changes.csv` excludes these routine line updates and retains observed policy, rate and authorization changes.

The global accounting identity is evaluated in RAD units of 10^-45 USDS.

```
assets = totalSupply * contemporaneously accrued chi
debt = Vat.Art * contemporaneously accrued Jug rate
signed_gap = assets - debt - Clipper.Due
global_withdrawal_capacity_wei = max(0, signed_gap) // 10^27
```

The stored rates and their clocks are advanced using the contracts' integer exponentiation. The scripts use Python arbitrary-precision integers and Decimal. Every archived boundary state must independently reproduce `totalAssets`, the exact accrued share conversion rate and `maxWithdraw` to the last integer unit. The read-only `maxWithdraw` check overrides one synthetic holder's share balance. It leaves total supply, actual token balances, debt, rates, auction balances and every other historical state unchanged. `boundary_state_method.json` retains the complete calldata and the single mapping-slot override.

`boundaries.csv` contains an entry row and, when observed, a recovery row for each episode. Each compares the end state of block B-1 with the end state of block B. It reports assets, accrued debt, signed gap, floored withdrawal capacity, cash flows, auction-principal change, time accrual, accounting adjustments and the largest transactions. Negative signed gaps are preserved even though withdrawal capacity is floored at zero. A deposit can improve a negative gap while leaving the withdrawal capacity at zero.

Boundary time accrual is a counterfactual that advances the preceding block's exact share balance, normalized debt, rates and clocks to the new timestamp before applying any transaction. Supplier accrual increases the gap and borrower accrual reduces it. Accounting adjustments retain share rounding and changes associated with interest crystallization or repayment timing. Those amounts are not silently labeled interest.

`balance_sheet_event_effects.csv` values each minted or burned share at its transaction's chi and each Vat principal change at its contemporaneous accrued loan rate. Chronological event replay reconstructs the total share balance, normalized loan principal, stored rates and rate clocks exactly at every independently fetched boundary state. This is important for Wipe and WipeAll. Their implementation reads the stored Vat rate without first calling Jug.drip, so the accrued debt removed can exceed the cash repaid. The difference is an explicit accounting adjustment. It is not another cash repayment or a liquidation.

`episodes.csv` gives `low_*` totals over all low-state blocks `[first_block, last_block]`. These include the entry block. `continuation_*` excludes the entry block and covers `[first_block + 1, last_block]`. `recovery_*` describes only the first sufficient block and is excluded from the low-period totals. When the episode is still open, recovery fields stay empty and its recovery cause is `still open at cutoff`. Over each complete span, supplier and borrower accrual are the exact endpoint changes after removing every transaction-ordered share and principal effect. Fixed-point crystallization rounding remains within that accrued component. Cash-versus-share rounding and repayment-rate timing stay separate.

The signed-gap change is checked using the following decomposition. Every row must reconcile with zero RAD residual.

```
signed_gap_change = deposits - redemptions - new_loans + repayments - cuts
                  + supplier_accrual - borrower_accrual
                  + accounting_adjustment - auction_due_change
```

Cause labels identify the largest accounting pressure in the direction of the boundary. Components contributing at least 10% of that directional pressure are shown together as mixed causes. Offsetting flows remain in their own columns and transaction evidence. This is a description of the measured transition, not an inference about an address's intentions. A zero crossing driven by a few seconds of interest can follow a much larger earlier withdrawal. The preceding withdrawals remain visible in the ledger and in the separate lead-up analysis.

The initial period is marked bootstrap with inherited debt. Existing LSEV2-SKY-A borrowing preceded the first funded share, so the zero capacity at inception is not attributed to a later supplier withdrawal. The inherited principal and accrued liability are included in the opening balance sheet.

All episode definitions concern final block states. Deposits, repayments and withdrawals can occur in different transactions of the same block. A low or zero closing balance does not prove that no transaction temporarily had access to more liquidity inside that block. Reopening also does not reserve funds for a particular holder.

The [stUSDS implementation](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol) defines the capacity check, asset accrual, share accounting and authorized cuts. The [Lockstake engine](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeEngine.sol) defines Draw, Wipe and WipeAll. Draw creates USDS debt and USDS for the borrower. It reduces unencumbered capacity without transferring USDS out of the stUSDS token wallet. Repayment frees that capacity through lower debt. Those loan events are distinct from physical deposits into or withdrawals from the stUSDS wallet.

Reproduce the evidence with the repository virtual environment.

```
.venv/bin/python data/history/stusds-drain-lifecycle-2026-11-20/attribution/capture.py
.venv/bin/python data/history/stusds-drain-lifecycle-2026-11-20/attribution/attribute.py
```
