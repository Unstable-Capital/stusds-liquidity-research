# Ethereum stUSDS: KyberSwap versus ParaSwap execution audit

**19 November 2026.** Live quote collection: **02:41:48–02:43:27 UTC**. Contract normalization: Ethereum mainnet block **26,446,197**, **02:39:59 UTC**, initially unfinalized. Complete-router checks additionally use block **26,446,226, 02:45:47 UTC**, and final paired comparisons use block **26,446,231, 02:46:47 UTC**. These observations supersede the November 16 live price check; the annual study retains its own historical cutoff.

## Finding

**The roughly 10% quote gap is reproducible and largely reflects different route selection, not a fictitious Kyber stUSDS price.** A **2.1m USDC buy** returns **9.4395% more stUSDS through Kyber** in the API comparison. Both routers' complete calldata successfully executed in read-only Ethereum simulations with identical input amounts. On the sell side, Kyber offers **12.2493% more USDC for 200k of stUSDS at NAV**, also confirmed by complete-router simulation.

**A 9.44% router advantage is not a 9.44% discount to NAV.** For the 2.1m buy, Kyber's quoted cost is **1.085027 USDC/stUSDS**, about **0.1492% below NAV**. ParaSwap's cost is **1.187448**, about **9.2762% above NAV**. Kyber uses the discounted portion of Curve liquidity, then mints the remainder at NAV. ParaSwap sends the entire purchase through the same Curve pool and incurs severe price impact.

There is a separate route-freshness issue: old Kyber 100k and 1m sell calldata passed initially and reverted at later blocks. **Fetching and building new quotes restored successful execution at nearly identical economics.** Therefore the evidence supports Kyber's additional liquidity at the sampled state, but a saved API quote alone is insufficient evidence of current executability. The precise nested reason for those old-call failures is not established; it is not evidence that the stUSDS NAV or the Curve price was wrong.

## Same tokens, amounts and units

This audit uses **stUSDS only**, [Ethereum contract 0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9](https://etherscan.io/address/0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9), with USDC as the purchase/settlement asset. There is no substitution of sUSDS, USDT or similarly named tokens. Where another vault token appears inside a route, it is identified as an intermediate asset.

- A buy uses the same integer USDC input for both routers; USDC has 6 decimals and stUSDS has 18.
- A sell of “200k NAV” means **184,052.128502510029872775 stUSDS**, valued using fixed NAV **1.086648666479684202 USDS/stUSDS**. It does not mean 200,000 shares. One million NAV corresponds to **920,260.642512550149363879 shares**.
- Tables report actual output token quantities **after quoted pool and router/partner fees**, before Ethereum gas. They do not use API dollar-value labels as executable prices.
- “Kyber extra output” is `(Kyber output / ParaSwap output − 1) × 100`. Buy cost is `USDC input / stUSDS output`; sell price is `USDC output / stUSDS input`. NAV comparisons assume USDC/USDS conversion at the observed zero-fee PSM parity.

There are **42 preserved API observations across 21 equal-input comparisons**, covering 10k–5m and additional sizes around the reported gap. The public ParaSwap API identifies its current product as Velora; the files use `velora` as the provider key. The two API requests cannot be pinned to the same live block; the contract checks below remove that timing ambiguity for the important examples.

## Purchase ladder: USDC → stUSDS

| USDC purchase input | Kyber stUSDS received | ParaSwap stUSDS received | Kyber extra output |
|---:|---:|---:|---:|
| 10,000 | 9,422.11 | 9,421.16 | 0.0100% |
| 50,000 | 46,923.65 | 46,918.95 | 0.0100% |
| 100,000 | 93,520.77 | 93,511.40 | 0.0100% |
| 250,000 | 232,447.42 | 232,424.16 | 0.0100% |
| 500,000 | 462,969.86 | 462,923.50 | 0.0100% |
| 1,000,000 | 923,149.52 | 922,841.85 | 0.0333% |
| 2,000,000 | 1,843,409.66 | 1,762,469.21 | 4.5924% |
| 2,100,000 | 1,935,434.88 | 1,768,498.26 | 9.4395% |
| 2,200,000 | 2,027,459.01 | 1,770,475.16 | 14.5150% |
| 5,000,000 | 4,604,190.07 | 1,773,487.51 **rejected** | — |

## Sale ladder: stUSDS → USDC

| stUSDS sold, at NAV in USDS | Kyber USDC received | ParaSwap USDC received | Kyber extra output |
|---:|---:|---:|---:|
| 10,000 | 9,700.46 | 9,699.49 | 0.0100% |
| 50,000 | 48,269.17 | 48,152.60 | 0.2421% |
| 100,000 | 96,411.98 | 94,843.98 | 1.6532% |
| 150,000 | 143,932.59 | 137,699.47 | 4.5266% |
| 175,000 | 167,340.29 | 155,770.51 | 7.4275% |
| 200,000 | 190,735.76 | 169,921.50 | 12.2493% |
| 250,000 | 235,852.20 | 185,674.84 **rejected** | — |
| 500,000 | 319,471.46 | 198,178.62 **rejected** | — |
| 1,000,000 | 332,752.26 | 200,348.81 **rejected** | — |
| 2,000,000 | 335,675.74 | 200,995.30 **rejected** | — |
| 5,000,000 | 339,076.81 | 201,188.24 **rejected** | — |

**Rejected** means ParaSwap returned **HTTP 400 with an excessive-price-impact error**. The number is the diagnostic route contained in that error, not an accepted executable offer. The default builder also rejected the original 1m sell response. A separately fetched quote with an explicitly widened `maxImpact=100` diagnostic setting could be built and executed; that does not retroactively make the default response accepted. No recommendation to disable impact protection is implied.

![Average execution price by trade size](../figures/router-audit-2026-11-19/average_execution_price.png)

![Size-dependent output advantage](../figures/router-audit-2026-11-19/router_output_gap.png)

[All integer inputs, outputs, fees, quote times and statuses](../data/live/router-audit-2026-11-19/quote_ladder.csv) · [Equal-input comparisons](../data/live/router-audit-2026-11-19/quote_comparisons.csv)

## What produces the difference?

### Buying: Kyber includes primary minting

At **2.1m USDC**, both routes first convert USDC to USDS through the Lite PSM. Kyber then allocates:

| Source | USDS allocated | stUSDS quoted output | Share of input |
|---|---:|---:|---:|
| Main Curve stUSDS/USDS pool | 649,131.49 | 600,258.969623 | 30.9110% |
| Direct stUSDS vault deposit, at NAV | 1,450,868.51 | 1,335,175.906699 | 69.0890% |
| Total | 2,100,000.00 | 1,935,434.876322 | 100% |

ParaSwap instead allocates the whole 2.1m to Curve, obtaining **1,768,675.131714 stUSDS before its partner fee** and **1,768,498.264200 after it**. That pool has only about **1.776m stUSDS shares** in inventory at the normalization block. Attempting to purchase almost the entire balance makes its marginal price very expensive. This is a route-selection limitation in the tested API response, not an inaccurate Curve quote. It does not prove that every ParaSwap integration or configuration lacks a mint route.

At **1m USDC**, Kyber sends about **649,136.50 USDS to Curve** and **350,863.50 USDS to minting**: **35.0864% of the purchase input mints new stUSDS**. The resulting router advantage over ParaSwap is still only **0.0333%**, because Curve's adverse price impact accelerates at larger sizes.

Minting is actually available: on-chain `maxDeposit` is **57,056,045.65 USDS**. At the same block `maxWithdraw` and `maxRedeem` are **zero**, checked with a funded synthetic holder and independently with a real large holder. Deposits and withdrawals have different constraints. Zero withdrawal capacity does **not** imply that deposits are disabled.

The PSM has **2,544,996,705.11 USDC**, zero observed conversion fees and about **798,660,483.05 DAI of conversion buffer**. Those reserves enable the USDC/USDS leg; they do not bypass the stUSDS redemption restriction. [Direct contract controls and pool balances](../data/live/router-audit-2026-11-19/baseline/controls.json)

### Selling: Kyber includes additional limit orders and pools

ParaSwap routes the tested sells principally through stUSDS → USDS on Curve, then the PSM to USDC. The main Curve pool has only **202,011.41 USDS** on its stablecoin side, despite **2.132m USDS of total NAV-marked TVL**. TVL is not an executable stablecoin bid balance.

At 175k NAV, Kyber instead divides the **161,045.612440 stUSDS** input across:

| Initial stUSDS exit | stUSDS allocated | Immediate quoted output |
|---|---:|---:|
| Curve → USDS | 68,258.617756 | 71,001.293221 USDS |
| Kyber limit orders → scrvUSD | 67,051.964271 | 63,174.013918 scrvUSD |
| Kyber limit orders → USDC | 25,735.030413 | 26,181.454408 USDC |

The **scrvUSD** leg subsequently uses its own ERC-4626 redemption into **crvUSD**, plus other pools/conversions, to reach USDC. That is **not a stUSDS redemption**. The route's token addresses and vault `asset()` checks identify these assets; a redemption of a different vault must not be confused with unavailable primary stUSDS liquidity. The 1m sell also includes a small Uniswap v4 allocation.

The additional bids explain why Kyber receives more USDC, but they do not make a large exit close to NAV. The successfully refreshed 1m-NAV sale receives only about **332,752 USDC**, a roughly **66.72% shortfall to NAV**. This is evidence of severe large-sale price impact, even with the better router.

## Actual execution checks and route freshness

The audit builds the routers' unsigned transaction calldata and calls the real router and pool contracts through `eth_call`. A temporary helper wallet receives exactly the input-token balance; ordinary approval and the swap happen only inside that ephemeral call. **Pool inventories, maker balances, allowances owned by makers, vault cash, debt, deposit/withdrawal limits and global token supply are not overridden.** The helper checks input consumed and output actually received, rather than trusting a router's return-value estimate.

The following later-block comparisons use the same block and input quantity for both providers. Buy outputs are shares; sell outputs are USDC:

| Full router call | Block | Kyber actual output | ParaSwap actual output | Result |
|---|---:|---:|---:|---|
| Buy 10k USDC | 26,446,226 | [9,422.094550 stUSDS](../data/live/router-audit-2026-11-19/execution/kyberswap_buy_10000_canonical_latest_simulation.json) | [9,421.152340 stUSDS](../data/live/router-audit-2026-11-19/execution/velora_buy_10000_canonical_latest_simulation.json) | Both passed |
| Buy 100k USDC | 26,446,226 | [93,520.620021 stUSDS](../data/live/router-audit-2026-11-19/execution/kyberswap_buy_100000_canonical_latest_simulation.json) | [93,511.267959 stUSDS](../data/live/router-audit-2026-11-19/execution/velora_buy_100000_canonical_latest_simulation.json) | Both passed |
| Buy 1m USDC | 26,446,226 | [923,148.198913 stUSDS](../data/live/router-audit-2026-11-19/execution/kyber_buy_1000000_latest_simulation.json) | [922,840.597994 stUSDS](../data/live/router-audit-2026-11-19/execution/velora_buy_1000000_canonical_latest_simulation.json) | Both passed |
| Buy 2.1m USDC | 26,446,231 | [1,935,432.232255 stUSDS](../data/live/router-audit-2026-11-19/execution/kyberswap_buy_2100000_canonical_final_b26446231_simulation.json) | [1,768,498.187378 stUSDS](../data/live/router-audit-2026-11-19/execution/velora_buy_2100000_canonical_final_b26446231_simulation.json) | Both passed |
| Buy 2.2m USDC | 26,446,231 | [2,027,456.235477 stUSDS](../data/live/router-audit-2026-11-19/execution/kyberswap_buy_2200000_canonical_final_b26446231_simulation.json) | [1,770,475.128512 stUSDS](../data/live/router-audit-2026-11-19/execution/velora_buy_2200000_canonical_final_b26446231_simulation.json) | Both passed |
| Sell 100k NAV, refreshed | 26,446,231 | [96,411.798688 USDC](../data/live/router-audit-2026-11-19/execution/kyber_sell_100000_fresh_final_b26446231_simulation.json) | [94,844.124329 USDC](../data/live/router-audit-2026-11-19/execution/paraswap_sell_100000_valid_sender_final_b26446231_simulation.json) | Both passed |
| Sell 175k NAV | 26,446,231 | [167,340.415730 USDC](../data/live/router-audit-2026-11-19/execution/kyberswap_sell_175000_canonical_final_b26446231_simulation.json) | [155,770.621008 USDC](../data/live/router-audit-2026-11-19/execution/velora_sell_175000_canonical_final_b26446231_simulation.json) | Both passed |
| Sell 200k NAV | 26,446,231 | [190,735.892073 USDC](../data/live/router-audit-2026-11-19/execution/kyberswap_sell_200000_canonical_final_b26446231_simulation.json) | [169,921.590569 USDC](../data/live/router-audit-2026-11-19/execution/velora_sell_200000_canonical_final_b26446231_simulation.json) | Both passed |

The 2.1m buy at this later block still gives approximately **9.4393% extra stUSDS** through Kyber. The small difference from the API comparison comes from state/time accrual, not a ten-percent oracle error. Curve/ERC-4626 hop validation includes **210 block-specific checks**; the largest absolute API-versus-common-block discrepancy among those checks is below **0.01 basis point**. Complete-router calls additionally test the limit-order and non-Curve legs for the sampled routes.

The original 100k and 1m Kyber sell calldata passed block **26,446,197**, continued to pass through **26,446,214**, and first failed at **26,446,215, 02:43:35 UTC**. The reverted calls spent no input tokens in the simulation. Fresh quotes and fresh builds passed at **26,446,231**, receiving **96,411.798688 USDC** and **332,752.291380 USDC**, respectively. The nested old-call revert is generic; do not infer that an order was filled, expired or cancelled from this alone. It demonstrates the need to refresh **both the quote and calldata** before submitting an actual transaction.

Some Kyber hops advertise old pool-update block numbers. Such a number can describe the last indexed update and is not by itself proof of stale pricing. For the relevant Curve/vault legs, direct contract evaluation agrees with the quoted economics; for sampled full routes, actual router execution is the stronger check.

These are **read-only execution simulations**, not submitted trades or guarantees of future fills. Calls used a disclosed synthetic wallet and **100bp build slippage tolerance for validation**, not a recommended trading tolerance. Subsequent transactions, order validity, recipient-specific conditions, gas requirements and pending competing trades can change execution. Only listed complete calls are execution-verified; API acceptance and individual hop checks do not certify every ladder size.

[Execution method, all successes and failures](router_execution_audit.md) · [Quote/hop collection method](router_quote_audit_method.md) · [Independent fee and unit checks](router_quote_interpretation.md)

## Fees and misleading displayed dollar amounts

The observed default ParaSwap `partnerFee=0.01` is **0.01%, or 1 basis point**, not 1% or 10%. Its `destAmountAfterFee` is 99.99% of gross output, subject to integer rounding. An explicit zero-partner-fee control removes that difference. Kyber's tested responses have no extra partner fee. At 10k, both providers select effectively the same pool route, and this one-basis-point fee accounts for almost all the output gap after accounting for quote-block timing.

The main Curve pool has a **0.10% base fee** and a **5× off-peg multiplier**. In separate 10k controls, actual measured effective fees are about **0.2081% buying** and **0.2136% selling**. The sell control uses **10,000 raw shares**, unlike the NAV-normalized ladder. Fees vary with pool imbalance and trade size. The 50% admin share is paid from the existing pool fee; it is not another 50% charge. Curve's invariant price impact is additional to those fees and is the main reason large trades diverge.

The APIs also use different mark prices for their descriptive dollar fields: small controls imply approximately **$1.05643/stUSDS for Kyber** versus **$1.07745 for ParaSwap**, about a **1.99% difference**, while the on-chain NAV is about **$1.08665 USDS/stUSDS**. These dollar labels are neither guaranteed settlement proceeds nor the vault NAV. Compare raw output amounts and the actual input/output ratio. The different labels cannot explain the reproduced 9.44% raw-token output advantage.

The official [Kyber route/build/execute guide](https://docs.kyberswap.com/developer-guide/aggregator-api/how-to-guides/execute-a-swap-with-the-aggregator-api) separates route discovery, transaction building and execution. This audit retains evidence at all three stages, with the last stage simulated rather than broadcast.

## How much discount value is available now?

The main Curve pool's best measured purchase size is about **649,109.41 USDS**, obtaining approximately **3,139.74 USDS of total NAV uplift** after pool fees but before gas, funding and eventual exit costs. Its average discount is **0.4814%**. This is the result of a dense numerical search around the best observed region, not a proof of a unique optimum at the individual wei.

About **326,741 USDS** captures 90% of that maximum, **407,629** captures 95%, and **533,442** captures 99%. Additional purchase input can be minted at NAV; it does not create proportional extra discount dollars. The Kyber route around 649k Curve input closely matches this independent contract-quote optimum.

![Discount dollars versus purchase size](../figures/router-audit-2026-11-19/discount_capacity.png)

This is **NAV uplift in an illiquid credit position**, not immediately realizable cash arbitrage: primary redemption capacity is still zero. The current price audit does not refresh financing markets or extend the annual backtest. For leverage, holding-period risk and simulated historic returns, use the separately dated [full decision memo](../REPORT.md), [episode backtest](episode_backtest.md) and [historical execution audit](backtest_execution_scope.md).

## Reproduction and evidence

- [Snapshot and NAV](../data/live/router-audit-2026-11-19/snapshot.json), [raw quote directory](../data/live/router-audit-2026-11-19/quotes/), [direct hop checks](../data/live/router-audit-2026-11-19/onchain_hop_checks.csv), [router simulation directory](../data/live/router-audit-2026-11-19/execution/).
- [Fixed-block Curve sizing](../data/live/router-audit-2026-11-19/baseline/curve_optimum_nov19.json), [direct quotes and mint capacity by size](../data/live/router-audit-2026-11-19/baseline/direct_quotes.csv).
- [Collector](../scripts/router_quote_audit.py), [execution probe](../scripts/router_execution_audit.py), [market baseline](../scripts/router_market_baseline.py), [report/plots renderer](../scripts/router_audit_report.py).
- [Accounting, execution-override and provenance validation](../data/live/router-audit-2026-11-19/report_validation.json), reproducible with `.venv/bin/python scripts/validate_router_audit.py`.
- Run `.venv/bin/python scripts/router_audit_report.py` to regenerate these plots and this report from the saved evidence. API collection is explicit and timestamped; it is not part of rendering.

The raw artifacts include public protocol addresses and route data only. Private RPC credentials, wallet keys, signed user transactions and on-chain approvals are not part of this study.
