# stUSDS borrowing and leverage on Morpho

The three active Ethereum markets support the proposed loop, but they provide only **572,292 USDC, 82,123 USDS and 24,801 USDT** of incremental borrowing liquidity at the snapshot. That is approximately **$679,216** in nominal stablecoin units. An additional $1 million loan is unavailable from these markets at this state. A larger gross position could still be funded with more equity; market depth and exit liquidity impose separate constraints.

The financing cost is size dependent. An extra **100,000 USDC** changes the current borrowing APY from **6.98% to 9.46%**; an extra **500,000 USDC** changes it to **19.97%**. The stUSDS posted supply APY is **13.59%**. At higher utilization, the AdaptiveCurveIRM also raises its target rate over time, so using today's small-trade borrowing rate for the entire holding period materially overstates expected carry. These observations do not establish the safety of the underlying SKY credit or the reliability of stUSDS redemption; see [Sky credit analysis](sky_credit.md).

## Scope and evidence

All principal figures are direct Ethereum archive reads at finalized block **26,424,638**, **2026-11-16 02:37:11 UTC**. The retained 30-day series starts at **2026-10-17 02:37:11 UTC** and contains 721 hourly observations per market. The annual series uses the same ending block. Missing dates before market creation are explicitly missing, never zero-filled.

The complete Ethereum Morpho registry was scanned from its deployment block 18,883,124: **1,888 `CreateMarket` events identify exactly five markets using stUSDS as collateral**. Three currently have meaningful supply; two old USDC deployments have zero and two USDC of supply. Each market ID was independently recomputed from its on-chain loan token, collateral token, oracle, IRM and LLTV. This establishes coverage for this Ethereum Morpho deployment, not every possible lending protocol or bridged token.

The collateral token is `0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9`; Morpho is `0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb`.

## Active markets at the snapshot

| Loan token | Lender supply | Borrowed | Available cash | Utilization | Borrow APY | Liquidation LTV |
|---|---:|---:|---:|---:|---:|---:|
| [USDC](https://app.morpho.org/ethereum/variable/0xd570c19c0dc0fbe4ab7faf4a37c4150e1c141c8aada8ca3e1b4b6c1b712af93d/usdc-stusds) | 6,500,832 | 5,928,540 | **572,292** | 91.197% | 6.981% | 86% |
| [USDS](https://app.morpho.org/ethereum/variable/0x77e624dd9dd980810c2b804249e88f3598d9c7ec91f16aa5fbf6e3fdf6087f82/usds-stusds) | 1,001,431 | 919,308 | **82,123** | 91.799% | 7.157% | 86% |
| [USDT](https://app.morpho.org/ethereum/variable/0x710f02caee4555b8ff75b7d48e5b52adc48898dc0c670b977fb1ea83bf4e7d8a/usdt-stusds) | 238,036 | 213,235 | **24,801** | 89.581% | 1.871% | 86% |

Amounts are loan-token units; treating their sum as dollars is an approximation. The three cash pools are distinct, and combining them adds conversion and debt-management requirements. The two dormant USDC markets are `0xccc12702…4314e6` (no supply) and `0x9a3d1bae…c968a5` (two USDC); neither adds practical trade capacity. Fees in all five markets are zero at this block. Borrow APYs exclude optional rewards.

The snapshot has **32 collateral positions**. Direct `position` reads reconcile **100% of total borrow shares** in all markets. This avoids using the API's potentially stale reported debt or collateral for the health calculations. [Snapshot CSV](../data/processed/morpho_snapshot.csv), [positions](../data/processed/morpho_positions.csv), [registry scan](../data/raw/morpho_registry_scan.json), [verification results](../data/processed/morpho_verification.json).

## One-year borrowing versus stUSDS supply yield

The annual comparison and measured durations are generated from the paired, same-block `str()` and Morpho observations in `morpho_hourly_1y.csv`. The posted stUSDS rate is an accrual rate; it excludes any principal loss and does not promise an exit at NAV.

**Borrowing materially exceeded stUSDS supply yield in observed history.** On **2026-02-10**, the USDS borrowing market reached **26.62% APY** while stUSDS supplied **7.57%**, with **13.35 million USDS borrowed** and zero available cash. On **2026-09-10**, USDT borrowing reached **22.14%** against **5.30%** supply yield. In the USDC market, **2026-04-19** showed **17.56% borrowing versus 5.55% supply**, with **16.24 million USDC debt**. These are real, economically material snapshots, not only hypothetical rate-model limits.

The active USDS market was created **2026-01-21 17:58:11 UTC**; the active USDC and USDT markets were created **2026-02-21 21:13:11** and **22:24:35 UTC**, respectively. Therefore the annual charts contain their complete operating histories within the last year, with blank borrowing data beforehand. stUSDS supply rate is observed throughout **2025-11-16 to 2026-11-16**.

The two dormant USDC deployments had no borrowing at any sampled time; their maximum observed supplies were zero and two USDC. They are retained in the annual CSV but omitted from the active-market plots.

| Active market | Maximum sampled borrow APY | Supply APY at that same peak | Approximate hours with borrowing above supply | Share of observed operating hours | Longest such episode |
|---|---:|---:|---:|---:|---:|
| USDC | 20.53% on Apr 20 | 26.09% | 1,192 | 18.59% | 104 hours |
| USDS | 26.62% on Feb 10 | 7.57% | 334 | 4.66% | 27 hours |
| USDT | 22.14% on Sep 10 | 5.30% | 598 | 9.33% | 72 hours |

USDC's absolute peak occurred after stUSDS supply yield had risen; the worst negative spread occurred a day earlier. At a hypothetical constant **75% LTV**, total position carry would have been negative for approximately **188 USDC-market hours, 145 USDS-market hours and 401 USDT-market hours**, using the observed posted rates and excluding fees and losses. These are rate-condition estimates, not a backtest of actual entry, exit, leverage rebalancing or realized P&L. All three markets touched zero available cash at an hourly sample during their histories.

![One-year funding comparison](../figures/morpho_vs_stusds_1y.png)

![One-year Morpho supply, debt and liquidity](../figures/morpho_liquidity_1y.png)

See [annual statistics](../data/processed/morpho_year_summary.csv) and [sampled negative marginal carry episodes](../data/processed/morpho_negative_marginal_carry_episodes.csv). Duration estimates use hourly sampling, not transaction-level crossings.

## What changed in the past month and few days

USDC lender supply fell from **7.977 million to 6.501 million**, while debt fell from **7.149 million to 5.929 million**. Cash contracted by **255,582 USDC**. Thus this market's lower liquidity mainly reflects lenders withdrawing faster than borrowers repaid, rather than a net expansion of borrowing. Direct events show **7.441 million supplied, 8.944 million withdrawn, 4.801 million borrowed and 6.048 million repaid**. These are gross flows; they include repeated movements by the same addresses.

Over the last three days, USDC supply fell by **954,411**, debt fell by **74,388**, and available cash fell by **880,023**. Over the final day, cash recovered by **137,945** as debt fell by **178,736**, partly offset by **40,791** less supply. The final point therefore should not be extrapolated into a stable liquidity regime.

USDS cash declined by **17,682** over the month, principally from net borrowing. USDT cash declined by **33,248**, with supply down **60,571** and debt down **27,322**. All three markets experienced sharper intramonth constraints than their final snapshots: the hourly cash minima were **55,530 USDC, 864 USDS and zero USDT**. The sampled borrowing APY maxima were **16.62%, 18.25% and 8.07%**, respectively.

No `Liquidate` events or realized Morpho bad-debt events were found in these five markets during the 30-day interval. That is a historical observation, not evidence that stUSDS credit losses or future liquidation problems cannot occur. The event flows independently reconcile the change in cash balances. [Hourly data](../data/processed/morpho_hourly.csv), [decoded flows](../data/processed/morpho_events_30d.csv).

![Thirty-day liquidity](../figures/morpho_liquidity_30d.png)

![Thirty-day rates](../figures/morpho_rates_30d.png)

## The oracle values NAV, rather than the stUSDS DEX exit price

The active USDC oracle is `0xba3D2Dc1670763c6729CC923A922C7513C0f9DD0`. Its base vault is stUSDS and its base conversion sample is one whole share. It combines the vault's `convertToAssets` value with Chainlink USDS/USD and USDC/USD. The USDT market uses the same structure with USDT/USD. The USDS market uses the stUSDS-to-USDS vault conversion alone, with no external price feeds.

At the snapshot:

| Measurement | Value per stUSDS |
|---|---:|
| Contract NAV | 1.0854194676 USDS |
| USDC collateral oracle | 1.0855835199 USDC |
| USDT collateral oracle | 1.0860145588 USDT |

The differences come from the stablecoin feeds, not an estimate of executable stUSDS liquidity. The general formula is vault conversion × base feeds ÷ quote feeds, with decimal normalization. [Morpho oracle implementation](https://github.com/morpho-org/morpho-blue-oracles/blob/main/src/morpho-chainlink/MorphoChainlinkOracleV2.sol), [all decoded deployed oracle settings and rounds](../data/raw/morpho_oracle_configs.json).

A wider Curve discount alone does not normally lower these oracles. It still hurts liquidation recovery and the trader's ability to sell collateral and repay. A reduction in the vault's conversion value from a realized loss does affect the oracle. This creates different economic and contractual liquidation thresholds; it does not eliminate the borrower's exit risk.

The three largest USDC borrowers owe approximately **3.015 million, 2.021 million and 863,186 USDC**, with oracle LTVs of **82.93%, 78.34% and 85.08%**. The third is only about **1.07% of oracle value** away from liquidation, ignoring further accrual. A simultaneous **2% NAV/oracle decline** would make about **863,220 USDC** of current debt liquidatable; a **5% decline** would affect about **3.878 million USDC, 619,018 USDS and 164,066 USDT**. These figures describe affected debt, not guaranteed immediate liquidation volume or realized losses.

For a new position, a 75% starting oracle LTV has about **12.79%** of oracle-price headroom to the 86% threshold; 80% LTV has **6.98%**, and 85% LTV only **1.16%**. Interest, stablecoin feed changes and a vault loss reduce that headroom. No allowance for DEX slippage is embedded in LLTV.

## Funding changes with trade size and time

The AdaptiveCurveIRM targets **90% utilization**. Its curve responds immediately to utilization, and its target rate adapts exponentially over time. In the current parameterization the target adaptation coefficient is 50 per year times the normalized utilization deviation. The rate at target is bounded from 0.1% to 200% in annualized continuously compounded terms; the utilization curve can multiply it by four at full utilization. This allows borrowing rates to rise far above stUSDS supply yield. [Deployed-model source](https://github.com/morpho-org/morpho-blue-irm/blob/main/src/adaptive-curve-irm/AdaptiveCurveIrm.sol), [model constants](https://github.com/morpho-org/morpho-blue-irm/blob/main/src/adaptive-curve-irm/libraries/ConstantsLib.sol), [Morpho interest-rate documentation](https://docs.morpho.org/developers/blue/concepts/interest-rates/).

The following USDC scenarios keep lender supply fixed. The day-7 and day-30 columns keep utilization fixed as well, to isolate rate adaptation. They are **conditional sensitivities, not forecasts**: deposits, repayments, other trades, accrued utilization changes and voluntary deleveraging alter the path.

| Added USDC borrowing | Initial utilization | Immediate borrow APY | Day-7 APY at fixed utilization | Day-30 APY at fixed utilization |
|---:|---:|---:|---:|---:|
| 0 | 91.20% | 6.98% | 7.86% | 11.67% |
| 10,000 | 91.35% | 7.23% | 8.27% | 12.92% |
| 50,000 | 91.97% | 8.21% | 10.00% | 19.37% |
| 100,000 | 92.73% | 9.46% | 12.47% | 32.06% |
| 250,000 | 95.04% | 13.29% | 22.43% | 169.35% |
| 500,000 | 98.89% | 19.97% | 53.25% | Extreme rate-cap scenario; see CSV |
| 1,000,000 or more | Unavailable | Insufficient cash | — | — |

USDT is cheapest at tiny size, but only **24,801 USDT** is available. Another 10,000 USDT already raises its instantaneous borrow APY to **4.05%**. USDS adds route flexibility but only **82,123** of cash; another 50,000 USDS raises its current borrow APY to **14.61%**. These are market-wide rates after the additional borrowing, not guaranteed marginal quotes on a separate loan tranche. [Complete size ladder](../data/processed/morpho_borrow_scenarios.csv).

![Funding by position size](../figures/morpho_borrow_size.png)

## Negative marginal spread and negative total carry are different

Use annualized log rates consistently: `rs = log(1 + supply APY)` and `rb = log(1 + borrow APY)`. For collateral NAV `A`, debt `D`, and oracle LTV `L = D/A`, the initial carry in stablecoin units is approximately `A × rs − D × rb`. Marginal leverage stops helping when `rb > rs`. Total position carry turns negative when **`rb > rs / L`**. This is an instantaneous financing calculation before losses, slippage, gas and any convergence gain.

At 75% LTV and a constant 13.59% stUSDS supply APY, total carry turns negative above approximately **18.52% borrowing APY**. Thus the extra-500,000-USDC scenario is already beyond that threshold. If stUSDS supply resets to **7% APY**, the same total-carry threshold falls to approximately **9.44% borrowing APY**; if it resets to **5%**, the threshold is about **6.72%**. Supply rate and funding rate do not move in contractual lockstep.

The [1,944 carry sensitivities](../data/processed/morpho_carry_stress.csv) combine feasible added borrowing, days 0/1/3/7/14/30, stUSDS supply APYs of 13.59%/7%/5%, and LTVs of 50%–85%. `carry_on_nav_equity_apr` measures carry relative to `A − D`, not to purchase cost after a DEX discount. For executable entry cost and actual equity, use the strategy sizing analysis in the main report. A potential discount-convergence gain is separate from recurring carry and from potential principal loss.

## Reproduction and calculation checks

Run from the repository root with the shared virtual environment:

```bash
.venv/bin/python scripts/morpho_collect.py --discover
.venv/bin/python scripts/morpho_collect.py --year
.venv/bin/python scripts/morpho_registry.py
.venv/bin/python scripts/morpho_verify.py
.venv/bin/python scripts/morpho_carry_stress.py
.venv/bin/python scripts/morpho_plot.py
.venv/bin/python scripts/morpho_year_analysis.py
```

`eth_call` to Multicall3 simulates the public `accrueInterest` method before reading debt and `rateAtTarget`. This mutates only the call's temporary state; no transaction is broadcast. Merely reading stored `market(id)` would omit accrued interest, while `borrowRateView` on stale state returns an averaged rate for the elapsed period rather than the exact current instantaneous curve.

The locally implemented integer curve was compared against the deployed IRM for each of the five markets at zero added debt, 10,000 units or the available maximum, and the full cash amount: **15 exact matches**. All monthly cash changes reconcile event flows, and all borrower share totals reconcile contract totals. Raw hexadecimal responses are retained; annual evidence is gzip-compressed. No signing, approvals, transactions or fund movement occurred.

Upstream source copies retain their SPDX headers, upstream license files and a URL/SHA-256 manifest under `data/raw/morpho_sources/`. On-chain addresses, parameters, curve outputs and market IDs are independently checked rather than inferred solely from a current source branch.
