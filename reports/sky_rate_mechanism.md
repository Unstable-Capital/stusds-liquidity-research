# How the SKY-backed borrowing and stUSDS rates are set

Sky uses a governance-authorized **off-chain interest-rate model and keeper** to choose the SKY-backed borrowing rate and the stUSDS supplier rate. Utilization influences that model, but the borrowing rate is not recalculated by an on-chain utilization curve whenever someone borrows. The keeper submits discrete rate changes; interest then accrues continuously at the last accepted rate.

This is separate from the Morpho interest-rate model that prices the USDC loan in the proposed stUSDS loop.

At the additional finalized observation, block **26,424,862**, **2026-11-16 03:21:59 UTC**, the posted annual rates are **13.87% for stUSDS suppliers** and **15.29% for SKY-backed USDS borrowers**. These are APYs, not simple APRs. The original research cutoff remains block 26,424,638 at 02:37:11 UTC, when the rates were 13.59% and 14.98%. The sizing follow-up at block 26,424,830 also precedes the new update. No original snapshot or historical series has been overwritten.

## Who chooses and executes the rates

1. Sky governance authorizes operators and sets the setter's operating bounds.
2. BA Labs designs the Dynamic Interest Rate Model and recommends its parameters. Soter Labs GovOps writes the public parameters into the on-chain `ValueRegistry`.
3. TechOps operates the permissioned keeper developed by Sidestream. It reads market history and the registry, computes `str` (supplier rate), `duty` (borrower rate), `line` (debt ceiling) and `cap` (deposit cap), and submits them to `StUsdsRateSetter.set(...)`.
4. The setter checks permissions, rate bounds, maximum changes and cooldown before updating the contracts.

Previously, a multisig submitted the recommendations manually. The [keeper launch description](https://forum.skyeco.com/t/stusds-keeper-launch/28282) explicitly says the selection algorithm remains closed source. Therefore the full rate formula cannot be independently reconstructed from public code. The public registry supplies inputs; it does not implement the model or require the keeper to follow it. See the [ValueRegistry source](https://github.com/sky-ecosystem/value-registry/blob/0c05c673f530638895ae2c1101ab5efeb6a7ceb5/src/ValueRegistry.sol).

## What is public about the policy

The following values were independently read from the deployed registry at the additional snapshot. Descriptions come from the [published meta-parameter configuration](https://forum.skyeco.com/t/stusds-keeper-meta-parameters-configuration/28284/2).

| Public model input | Current value |
|---|---:|
| Target utilization | 90% |
| Utilization averaging window | 24 hours |
| Distribution reward added to the SSR benchmark | 0.20 percentage point |
| Additional base spread | 0.10 percentage point |
| Share of borrowing rate above the base retained by the module | 10% |
| Time drift speed, `k_p` | 0.03 |
| Above-kink slope multiplier | 0.77 |
| Deposit cap factor relative to borrowing | 1.35 |
| Debt ceiling factor relative to borrowing | 1.20 |
| Suggested minimum rate change for a submission | 2 basis points |
| Minimum keeper rerun interval | 1,200 seconds |
| Keeper submission switch | Enabled (`1`) |

The SSR benchmark is currently **3.80%**, so the published base-rate inputs sum to **4.10%**. That is a model input, not the current borrowing rate or a promise that stUSDS earns 4.10%. The benchmark comes from the separate savings module; the position analyzed here remains stUSDS.

Persistent utilization above 90% pushes the model toward higher rates, encouraging more deposits and debt repayment. Its internal rate-at-target also adapts over time. The [April 27 policy change](https://forum.skyeco.com/t/stusds-beam-rate-setter-configuration/27161/98) illustrates that, at 100% utilization, the internal target rate grows approximately **3% relative per day**, down from approximately 5% before that change. A hypothetical 10% internal target would therefore become roughly 10.3% after a day under that illustration; this is not a forecast of the next posted APY. It does not mean three percentage points per day, and it is insufficient to reconstruct the complete model.

The latest [keeper comparison report](https://forum.skyeco.com/t/stusds-beam-rate-setter-configuration/27161/100) describes event-based, time-weighted utilization over approximately 24 hours. The dashboard instead samples at 20-minute intervals. Calling this an exponential moving average would be unsupported. The report also explains that the keeper skips full runs during the cooldown. Thus a 20-minute rerun setting does not mean the on-chain interest rate changes every 20 minutes.

The published 10% retained share explains the intended borrowing/supplier spread, but it is not a complete supplier-rate equation. In particular, `supplier APY = 90% × borrower APY` is not established. At the current snapshot the actual posted difference is **1.42 percentage points** (15.29% minus 13.87%); both values are set explicitly.

Sky's [August 2026 product explanation](https://sky.money/blog/what-is-stusds) describes the supplier rate economically as a blend of SKY-backed borrowing returns on utilized capital and the SSR benchmark on unused capital. That explains why utilization matters on the supplier side as well as the borrower side. The description does not publish the complete keeper formula, its recursion or its rounding rules; it should not be mistaken for an independently reproduced rate calculation.

## What the contract actually enforces

Independent archive reads give the following current controls. The [setter source](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsdsRateSetter.sol) checks them inside `set` and `_calcRate`.

| Control | Current value |
|---|---:|
| Authorized TechOps operator | `0x068F9c8F33E13c18B852877A5D8Ec61504971376` |
| Circuit breaker, `bad` | 0, setter enabled |
| Minimum interval between submissions, `tau` | 57,600 seconds / 16 hours |
| Supplier APY bounds | 2.00% to 50.00% |
| Borrower APY bounds | 2.10% to 50.00% |
| Maximum supplier change per submission | 500 bps / 5 percentage points |
| Maximum borrower change per submission | 500 bps / 5 percentage points |
| Maximum debt ceiling | 1 billion USDS |
| Maximum deposit cap | 1 billion USDS |

The contract does not consult utilization or the ValueRegistry, validate the model's recommendation, or require the borrowing rate to exceed the supplier rate. These are delegated-operator limits; governance can change them. The step calculation clamps an old rate outside the allowed range to the nearest bound before comparing changes. Re-submitting identical values is allowed and resets the cooldown.

The on-chain submission switch is an instruction to the keeper software, not revocation of the wallet's permission. Disabling that switch alone would not stop an authorized wallet from calling the setter. This distinction is also explicit in the [November 12 activation recommendation](https://forum.skyeco.com/t/stusds-keeper-meta-parameters-configuration/28284/4).

At the additional snapshot, the next setter submission becomes eligible at **2026-11-16 19:18:35 UTC**, assuming governance does not alter the cooldown. Eligibility is not a promise of an update.

## Executed update history

The registry's submission switch was set to `1` on **2026-11-12 16:54:35 UTC**, block **26,400,191**, in the [activation transaction](https://etherscan.io/tx/0x6c8d63fef189e4462a697570fbba8e4fc7ace29e2478f5dbb995a83b0c603bdf). The first direct submission from the published keeper wallet followed at 17:08:11. The table below is decoded from `Set` logs, not inferred from hourly samples.

| Executed UTC | stUSDS supply APY | SKY borrower APY | Execution evidence |
|---|---:|---:|---|
| Oct 25 16:20:23 | 6.51% | 7.41% | [Transaction](https://etherscan.io/tx/0x955a41f2931f56d7705891645f1ef427036090f7642007a576b64fa553b421cc) |
| Oct 31 16:08:35 | 10.70% | 11.84% | [Transaction](https://etherscan.io/tx/0x73d15a453b00d06da998e504e9950fd3b08e48b3a9422ced0c627b464303a9fe) |
| Nov 3 17:38:59 | 6.23% | 7.14% | [Transaction](https://etherscan.io/tx/0xf55a2836d3db7b1c0fd823b5d6895db00b51ff11fdaed1be1cbff3c3367b17a3) |
| Nov 11 18:48:59 | 11.56% | 12.81% | [Transaction](https://etherscan.io/tx/0x659d9af92bd44f6dddbd90707d93120eaa0a9814710efc2a8507c925a3635a34) |
| Nov 12 17:08:11 | 12.35% | 13.63% | [First direct keeper submission](https://etherscan.io/tx/0x2be788003f938b846afbaa0042107c21d75f671a27679a22da417340d86d369f) |
| Nov 13 09:30:35 | 12.79% | 14.09% | [Transaction](https://etherscan.io/tx/0x76cd7e39890394ca1a53ac92646384476eca135004f770a8757cd210f9969ab6) |
| Nov 14 01:52:47 | 13.05% | 14.38% | [Transaction](https://etherscan.io/tx/0xec1ed7f2e2c4cf705f6ed1b64c0db4e1c074443822bf5a4ad6f30081ee697e49) |
| Nov 14 18:14:35 | 13.32% | 14.68% | [Transaction](https://etherscan.io/tx/0xb6aca5ec95bfe87446b03ebf6609093de58fa9477b4e9ef356c4b4cbe4ce179a) |
| Nov 15 10:36:11 | 13.59% | 14.98% | [Transaction](https://etherscan.io/tx/0x6faab9a15dc9239d57e95951f7b659804c7c08c7f3c933c672d478fea5285110) |
| Nov 16 03:18:35 | **13.87%** | **15.29%** | [Latest update, block 26,424,845](https://etherscan.io/tx/0x21d2bfbe15751eb21705ae1a554f6ebcfe9e23932e134cf841eda6bf01041ffd) |

Six submissions are directly attributable to the published TechOps wallet by transaction sender and recipient. The five intervals between them range from **16.36 to 16.71 hours**. Earlier transactions are classified as indirect submissions rather than identifying an internal multisig caller from the outer transaction sender. There are **143 Set events** from the original annual start through the additional observation and **20** in the recent month. A Set event may repeat an existing rate, so these counts are submission counts, not necessarily distinct rate changes. The complete event-level history is retained in the CSV files below.

## How the APY reaches stUSDS NAV

`str` is a per-second growth factor in ray units. Ignoring integer rounding, between updates:

```text
chi(t) = chi(last_accrual) × (str / 10^27)^(seconds elapsed)
NAV per stUSDS share in USDS = chi(t) / 10^27
APY = (str / 10^27)^(365 × 86400) − 1
```

The setter first accrues interest at the old rate and then installs the new rate. The borrower side separately accrues through Jug/Vat. stUSDS `drip()` recognizes supplier interest with Vat accounting and issues the corresponding USDS; it is not a literal contemporaneous transfer of each borrower's interest payment to each supplier. The [stUSDS contract](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol) implements this accrual and also allows `cut()` to reduce NAV when losses are charged.

A higher displayed APY therefore increases accounting NAV more quickly, but does not create assured withdrawal capacity. The redemption restriction can remain binding while NAV rises. High rates alone do not establish collateral recoverability or borrower repayment, and a rising NAV is not guaranteed after losses.

For the proposed loop, compare the **separate Morpho borrowing cost** with the stUSDS return and financing size. Sky's policy does not cap Morpho's cost below stUSDS yield, synchronize their update times, or ensure discount convergence. See [the Morpho analysis](morpho_leverage.md) for those rates and stress paths.

## Reproduction and evidence

Run `.venv/bin/python scripts/sky_rate_mechanism.py --block 26424862` from the repository root. The collector uses the read-only local Ethereum archive node. It saves raw calls and logs, checks round trips through the deployed APY conversion contract, matches the latest event to live `str`, `duty` and `toc`, and checks recent submission intervals and steps against the present controls.

- [Pinned parameters and raw call results](../data/raw/sky_rate_mechanism_snapshot.json)
- [Raw setter events](../data/raw/sky_rate_mechanism_set_events.json)
- [Annual event-level rates, with the separately labelled additional observation](../data/processed/sky_rate_mechanism_updates.csv)
- [Recent month of updates](../data/processed/sky_rate_mechanism_updates_30d.csv)
- [Raw registry events](../data/raw/sky_rate_mechanism_registry_events.json)
- [Decoded registry changes](../data/processed/sky_rate_mechanism_registry_changes.csv)
- [Machine-readable summary](../data/processed/sky_rate_mechanism_summary.json)

The formula limitation is explicit: these artifacts independently reproduce accepted rates, permissions, parameters and execution history. They do not reproduce the unpublished off-chain selection algorithm.
