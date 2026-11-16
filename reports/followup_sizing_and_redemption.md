# Redemption, shortage episodes and finer trade sizing

**Follow-up dated 16 November 2026.** The original year ends at block **26,424,638, 02:37:11 UTC**. A separate finalized check at **26,424,830, 03:15:35 UTC** extends withdrawal observations and refreshes the Curve quotes without changing the original annual dataset. Live aggregator requests started **03:32:42–03:32:59 UTC**, with provider quote timestamps extending through **03:33:00 UTC**; these are not quotes pinned to either historical block.

## Why a large PSM reserve does not permit stUSDS redemption

The PSM exchanges **USDS for USDC**. It does not accept stUSDS. Primary exit requires two operations:

```text
stUSDS ── redeem against unencumbered stUSDS capital ──> USDS
USDS   ── PSM swap against USDC inventory ────────────> USDC
```

The first operation is blocked; the second has ample inventory. At the refreshed block:

| Measure | Observed amount |
|---|---:|
| stUSDS total assets, including accrued yield | 161,746,674.75 USDS |
| Accrued debt of the SKY-backed borrowing module | 161,746,827.46 USDS |
| Active auction original principal | 0 USDS |
| Global permitted stUSDS redemption | **0 USDS** |
| Physical USDS balance in stUSDS | 161,745,074.85 USDS |
| USDC held in the PSM's pocket | **2,664,408,382.70 USDC** |
| PSM conversion fees, both directions | **0** |

Ignoring integer rounding, global permitted withdrawal is `max(total assets − accrued SKY debt − auction original principal, 0)`. The user's own share balance is an additional limit. The USDS physically held by stUSDS is segregated risk capital backing SKY credit; its presence does not make it withdrawable. Borrowers receive USDS through the core debt-issuance machinery, rather than simply receiving the depositor's original tokens. Allowing all stUSDS holders to withdraw would remove the capital supporting the outstanding loans.

The PSM's approximately $2.67bn reserve serves stablecoin conversion. It is not an automatically available stUSDS rescue fund or a mechanism that cancels SKY debt. Primary capacity can reopen through deposits, borrower repayment, or appropriate credit recovery. Buying an existing stUSDS position on a DEX does not add primary risk capital.

The secondary exit is `stUSDS → sell on Curve → USDS → PSM → USDC`. It depends on Curve's buyers and stablecoin reserves; the large PSM reserve cannot expand the first leg's depth. A discount to NAV compensates for owning this less liquid credit exposure and does not by itself establish a cash arbitrage.

Sources: [stUSDS withdrawal and accrual implementation](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol), [official PSM conversion guide](https://developers.skyeco.com/guides/psm/litepsm/), [refreshed on-chain gates](../data/followups/2026-11-16-sizing/redemption_gates.json).

## Do the three longest durations describe the current episode?

**They all fall within the same November liquidity crunch, but measure different things.** The longest strict zero-capacity interval already ended. The shortages for a 100k or 1m withdrawal were still continuing at both snapshots.

| Measure | Start UTC | End or observation cutoff UTC | Duration and status |
|---|---|---|---|
| Longest exact zero-capacity interval in the year | Nov 14, 10:26:47 | Nov 15, 19:23:11: first positive block | **32h 56m 24s; ended** |
| Longest capacity below 100,000 USDS, original cutoff | Nov 13, 03:23:35 | Nov 16, 02:37:11 | **At least 71h 13m 36s; ongoing** |
| Same under-100k interval, extended check | Nov 13, 03:23:35 | Nov 16, 03:15:35 | **At least 71h 52m 00s; ongoing** |
| Longest capacity below 1m USDS, original cutoff | Nov 12, 05:02:59 | Nov 16, 02:37:11 | **At least 93h 34m 12s; ongoing** |
| Same under-1m interval, extended check | Nov 12, 05:02:59 | Nov 16, 03:15:35 | **At least 94h 12m 36s; ongoing** |

The zero interval ended in a block containing **81,641.37 USDS deposited and 74,193.90 USDS withdrawn**. After accounting for debt and accrual, only **187.80 USDS** of global withdrawal capacity remained; net token inflow is not itself the available capacity. This reset the strict zero clock without enabling a 100k withdrawal. All **192 blocks** between the two research anchors had zero end-of-block capacity, so the larger-size shortage continued.

These are shared global limits observed at block boundaries, not a wallet-specific queue or a guarantee that a particular holder could obtain the briefly available liquidity. Small partial withdrawals might have been possible; another transaction could consume them first. Ongoing durations are lower bounds on the eventual episode lengths, not predicted waiting times.

Evidence: [exact zero intervals](../data/processed/sky_exact_zero_runs_1y.csv), [size thresholds](../data/processed/sky_exact_size_summary_1y.json), [reopening events](../data/processed/sky_episode_recoveries.csv), [192-block extension](../data/followups/2026-11-16-sizing/withdrawal_capacity_extension.csv).

## Is 286k the optimal purchase?

**Approximately 286k USDS maximizes the total potential NAV uplift available from this Curve pool at the measured state. Smaller trades obtain a higher percentage discount.** This is a quote optimization, not an optimal investment size after financing, credit risk and uncertain exit time.

For input `Q`, quoted shares `S`, and contemporaneous NAV `N`:

```text
purchase discount to NAV = 1 − Q / (S × N)
potential NAV uplift     = S × N − Q
```

The following independent quotes all use the refreshed block. Each starts with the same pool balances. Pool fees and price impact are included; gas, financing and eventual exit costs are excluded. Negative discounts indicate purchases above NAV.

| USDS input | Average purchase discount | Potential NAV uplift, USDS |
|---:|---:|---:|
| 1,000 | 0.25437% | 2.55 |
| 5,000 | 0.25104% | 12.58 |
| 10,000 | 0.24695% | 24.76 |
| 25,000 | 0.23516% | 58.93 |
| 50,000 | 0.21697% | 108.72 |
| 75,000 | 0.20038% | 150.59 |
| 100,000 | 0.18517% | 185.51 |
| 125,000 | 0.17116% | 214.32 |
| 150,000 | 0.15821% | 237.68 |
| 175,000 | 0.14617% | 256.17 |
| **200,000** | **0.13494%** | **270.25** |
| 225,000 | 0.12443% | 280.32 |
| **250,000** | **0.11455%** | **286.71** |
| 275,000 | 0.10524% | 289.71 |
| 280,000 | 0.10344% | 289.92 |
| 285,000 | 0.10165% | 290.01 |
| **286,000** | **0.10130%** | **290.01** |
| 290,000 | 0.09989% | 289.97 |
| 300,000 | 0.09642% | 289.54 |
| 325,000 | 0.08804% | 286.40 |
| 350,000 | 0.08006% | 280.45 |
| 400,000 | 0.06511% | 260.60 |
| 500,000 | 0.03823% | 191.23 |
| 600,000 | 0.01388% | 83.29 |
| 650,000 | 0.00217% | 14.08 |
| 750,000 | −0.02123% | −159.22 |
| 1,000,000 | −0.09017% | −900.87 |
| 2,000,000 | −32.87323% | −494,805.92 |
| 5,000,000 | −231.95520% | −3,493,772.66 |

![Trade size, average discount and total NAV uplift](../figures/dex_fine_sizing.png)

The search covers inputs from 1 USDS to 5m USDS, then refines around the best sampled region. It finds approximately **286,036 USDS** at the refreshed block, producing **290.0125 USDS** of potential NAV uplift. At the original block, the best retained sample was approximately **286,021 USDS**, producing **290.0016 USDS**. Tiny fee-rounding irregularities and the flat maximum make precision to individual dollars economically unhelpful.

The earlier **284,905-USDS** estimate used a one-USDS finite-difference marginal quote. Its potential uplift was about **289.9984 USDS**, less than **one cent** below the refined result at that same original block. The economic conclusion is unchanged; the new scan is a better characterization of the very flat maximum.

Capital efficiency is more useful than chasing that maximum:

| Share of maximum potential uplift | Approximate minimum input |
|---|---:|
| 90% | 182,793 USDS |
| 95% | 211,875 USDS |
| 99% | 252,210 USDS |

**250k captures 98.86% of the available uplift. Adding about 36k only gains another 3.30 USDS.** A 200k purchase captures 93.19%; the additional approximately 86k gains only 19.76 USDS. Borrowing more can consume those tiny incremental gains through the higher funding rate. The capital remains exposed to the same uncertain primary exit and SKY credit losses.

These quotes are alternatives, not opportunities to buy each row successively at its displayed price. Repeated orders consume the same discounted inventory. The relevant size is cumulative Curve allocation across the proposed loop.

Evidence: [29-size quote ladder](../data/followups/2026-11-16-sizing/curve_ladder_refreshed.csv), [dense scan](../data/followups/2026-11-16-sizing/curve_dense_refreshed.csv), [optimization details](../data/followups/2026-11-16-sizing/curve_optimum_refreshed.json), [raw contract quotes](../data/followups/2026-11-16-sizing/curve_raw_refreshed.json).

## How much of a larger aggregator order mints at NAV?

The fresh Kyber quote ladder confirms the split. Once the useful Curve inventory is consumed, the route can put the rest into the stUSDS ERC-4626 vault at NAV. This increases position size without materially increasing the discount opportunity.

| Total USDC purchase | Routed through Curve, USDS | Direct mint, USDS | Percentage minted at NAV |
|---:|---:|---:|---:|
| 100,000 | 100,000 | 0 | 0% |
| 200,000 | 200,000 | 0 | 0% |
| 250,000 | 250,000 | 0 | 0% |
| 275,000 | 275,000 | 0 | 0% |
| 285,000 | 285,000 | 0 | 0% |
| 300,000 | 286,060 | 13,940 | 4.6468% |
| 500,000 | 286,049 | 213,951 | 42.7902% |
| **1,000,000** | **286,038** | **713,962** | **71.3962%** |
| 2,000,000 | 286,057 | 1,713,943 | 85.6971% |
| 5,000,000 | 280,488 | 4,719,512 | 94.3902% |

The 5m quote chooses a slightly smaller Curve allocation, consistent with the flat peak and aggregator optimization tolerances. Quote routes and NAV reads have separately recorded timestamps and blocks. The CSV includes both the original later-NAV estimate and an estimate aligned to the common block reported by the stUSDS hops. The latter gives approximately **290.02 USDS** uplift for 1m and **289.94 USDS** for 5m; using the later NAV would overstate these by about 0.15 and 0.99 USDS respectively. Even aligned API components can differ from an atomic executable transaction. These are indicative API outputs, not simulated signed transactions.

The earlier 02:56 UTC million-dollar quote minted **713,966.41 USDS, or 71.3966%**; the refreshed quote is almost identical. A million-dollar split order can retain roughly the same **290-USDS potential uplift**, while a million-dollar Curve-only order would buy above NAV. Neither turns the investment into an immediately redeemable position.

Evidence: [live aggregator ladder](../data/followups/2026-11-16-sizing/kyber_size_ladder.csv), [million-dollar route](../data/followups/2026-11-16-sizing/kyber_buy_1000000.json), [earlier million-dollar route](../data/raw/dex_aggregator_kyberswap_buy_1000000.json).

## Reproduction

Run `.venv/bin/python scripts/followup_sizing.py --skip-api` from the repository root to reproduce both pinned Curve ladders, the block extension, gate reads and figures. Omitting `--skip-api` obtains new live aggregator responses and overwrites only the follow-up API artifacts. The follow-up snapshot is reused when present; the original annual snapshot is untouched. Run `.venv/bin/python scripts/validate_followup.py` for accounting, route-allocation and continuity checks.
