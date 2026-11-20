# Redemption route and SKY collateral sale depth

## Immediate redemption coverage on 20 November 2026

At **03:02:47 UTC**, Sky's Ethereum PSM held **1.080 billion USDC** available at par. This covered **33.96%** of all issued Ethereum USDS. The sUSDS vault could pay its entire **2.044 billion USDS** of accrued share claims. The stUSDS vault could pay **zero** against **161.515 million USDS** of accrued share claims. All three figures use the same finalized block. [Ethereum block 26,453,487](https://etherscan.io/block/26453487) · [Exact balances and simulated redemptions](../data/history/redemption-coverage-2026-11-20/snapshot.json)

| Ethereum route | Outstanding amount, in USDS | Immediately redeemable | Share payable |
|---|---:|---:|---:|
| USDS → USDC, all issued Ethereum USDS | 3,181,909,213 | 1,080,462,093 USDC | 33.96% |
| USDS → USDC, only USDS already outside both vaults | 976,079,207 | 976,079,207 USDC | 100.00% |
| sUSDS → USDS | 2,044,357,004 | 2,044,357,004 USDS | 100.00% |
| stUSDS → USDS | 161,515,349 | 0 USDS | 0.00% |

The first two rows describe the same USDC. The second subtracts the actual USDS token balances of the sUSDS and stUSDS contracts from Ethereum USDS total supply. It includes USDS at other contracts and bridges. The reserve was **110.69%** of that narrower supply. Those holders could have exchanged their full balance if they reached the PSM first. DAI holders and holders withdrawing sUSDS can also draw from that reserve. If sUSDS holders alone withdrew and asked for USDC next, the same PSM could pay at most **52.85%** of their total claim in USDC. Sky's balance sheet also presents circulating USDS separately from savings and staking balances. [Sky balance-sheet methodology](https://financial.skyeco.com/docs/methodology/balance-sheet) · [Sky LitePSM guide](https://developers.skyeco.com/guides/psm/litepsm/)

**The SKY-backed loan balance explains the stUSDS result.** Open loans including accrued interest totaled **161,515,379.77 USDS**. Auction principal was **zero**. Debt exceeded accrued share claims by **30.51 USDS**, leaving zero available under the withdrawal formula. The contract physically held **161,473,291.54 USDS**. A simulation from a funded holder reverted on a one-share stUSDS redemption. A separate simulation paid **54,936,677.78 USDS** for that holder's full sUSDS balance. The PSM wrapper also exchanged one USDS for one USDC in a simulated call, and the underlying USDC transfer succeeded for the entire pocket balance and reverted for one additional micro-USDC. [sUSDS implementation](https://github.com/sky-ecosystem/sdai/blob/dfc7f41cb7599afcb0f0eb1ddaadbf9dd4015dce/src/SUsds.sol) · [stUSDS implementation](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol) · [Read-only calls](../data/history/redemption-coverage-2026-11-20/snapshot.json)

### How coverage changed

| UTC observation in November 2026 | Ethereum USDS issued, billions | PSM USDC at par, billions | PSM coverage of all USDS | PSM coverage of USDS outside both vaults | sUSDS claims payable in USDS, billions | stUSDS payable in USDS |
|---|---:|---:|---:|---:|---:|---:|
| Nov 13, 03:02 | 5.385 | 2.704 | 50.21% | 100.00% | 3.789 | 0 |
| Nov 19, 03:02 | 5.238 | 2.545 | 48.59% | 100.00% | 3.694 | 0 |
| Nov 19, 17:02 | 3.331 | 0.813 | 24.42% | 79.95% | 2.152 | 0 |
| Nov 19, daily close | 3.205 | 1.074 | 33.51% | 100.00% | 2.068 | 0 |
| Nov 20, 03:02 | 3.182 | 1.080 | 33.96% | 100.00% | 2.044 | 0 |

In the final 24 hours the PSM reserve fell **1.465 billion USDC (57.55%)**, Ethereum USDS supply fell **2.056 billion (39.25%)**, and gross coverage fell **14.64 percentage points**. The November 19 close was the lowest gross coverage among the 794 completed days. Within that day the hourly series reached **24.42%**. Even the narrower outside-vault supply exceeded the reserve at four hourly observations that week. [Hourly CSV](../data/history/redemption-coverage-2026-11-20/hourly.csv) · [November 19 sampled low](https://etherscan.io/block/26450496)

![Hourly amounts and share of outstanding claims payable for each route during the November 19 reserve drawdown](../figures/redemption_coverage_hourly_2026-11-20.png)

sUSDS could pay **100%** of accrued USDS claims at all **795 daily observations**, including the final partial day. Its outstanding balance fell **44.65%** in the last 24 hours. At the October 21 close, stUSDS had **179.47 million USDS** of claims, **160.63 million** of accrued loan debt and **18.84 million** available for withdrawals (**10.50%**). Across stUSDS's **410 completed daily closes** since first issuance, withdrawals were zero at **25**. In the latest week, **166 of 169 hourly observations** showed zero and the largest observed opening was **860.90 USDS**. These are sampled observations. Shorter withdrawal windows can occur between blocks in the series. [Daily CSV](../data/history/redemption-coverage-2026-11-20/daily.csv) · [Hourly CSV](../data/history/redemption-coverage-2026-11-20/hourly.csv)

![Daily amounts, outstanding SKY loan debt and share of claims payable for the three Ethereum routes since launch](../figures/redemption_coverage_daily_2026-11-20.png)

The daily series starts on 17 September 2024 and uses the last Ethereum block of each UTC day, plus the stated November 20 block. The hourly series samples the last block at or before each one-hour interval counting back from that same snapshot. stUSDS fields for shares and claims start at first issuance on 6 October 2025. For the PSM, the CSV reports both at-par USDC reserves and the amount that existing USDS can obtain after supply, adapter and route limits. It counts the shared DAI/USDS pocket once. For each vault the denominator is the USDS value of all shares at the block's accrued exchange rate. The charted percentages cap payable output at the corresponding outstanding claim. The CSV also retains uncapped reserve-to-supply ratios and the SKY loan and auction balances. DEX liquidity, other networks and subsequent reserve replenishment are outside these figures. [Collection and chart code](../scripts/redemption_coverage.py)

## Ethereum USDC redemption since USDS launched

On 19 November 2026 at 07:44:23 UTC, Sky's direct redemption routes offered **2,559,791,051.037246 USDC at par**. The USDS wrapper converts the input to DAI internally and calls the same LitePSM that a DAI holder uses. A manual USDS → DAI conversion reaches the same USDC. At the 20 October UTC close the shared reserve was 4.066 billion USDC, putting the November snapshot 37.0% lower. [Sky token routes](https://developers.skyeco.com/quick-start/protocol-token-routes/) · [Deployed wrapper logic](https://github.com/sky-ecosystem/usds-wrappers/blob/dev/src/UsdsPsmWrapper.sol) · [Snapshot block](https://etherscan.io/block/26447711)

For the outgoing USDC leg, the core contract calls `USDC.transferFrom(pocket, recipient, amount)`. Read `core.pocket()`, then `USDC.balanceOf(pocket)` and `USDC.allowance(pocket, core)` at the same block. The smaller amount is the USDC available to an eligible, funded caller, subject to token transfer restrictions and the public `tout` fee. The maximum unsigned integer for `tout` halts USDC purchases. The DAI held by the core pays users swapping in the opposite direction. At the snapshot the outbound fee was zero. An archive call of the outbound USDC transfer succeeded for the entire pocket and reverted for one extra USDC base unit (0.000001 USDC). [LitePSM source](https://github.com/sky-ecosystem/dss-lite-psm/blob/master/src/DssLitePsm.sol) · [Contract checks and before/after balances](../data/history/psm-usdc-redemption/contract_checks.json)

**DAI briefly had additional protocol liquidity.** The legacy DAI PSM charged 0.01% on the way out and held its own USDC when USDS launched. On 7 October 2024 at 14:00:23 UTC, governance moved its remaining **242,419,072.597932 redeemable USDC** into the LitePSM pocket. The combined capacity was identical immediately before and after that block. The old custody address retained 99.328577 USDC while the legacy PSM's locked collateral and debt both fell to zero. Its public swap can release zero of that residual balance. [Governance decision](https://vote.makerdao.com/executive/template-executive-vote-stability-scope-parameter-changes-lite-psm-usdc-a-phase-3-final-setup-aave-lido-market-spark-usds-ddm-activation-wbtc-legacy-vaults-parameter-changes-october-4-2024) · [Migration transaction](https://etherscan.io/tx/0x0e0dfb0127bda1451386c530c99db25fc3c6373daba1bd96feb16a8a0d18da55) · [Legacy swap logic](https://github.com/sky-ecosystem/dss-psm/blob/master/src/psm.sol)

![Daily Ethereum USDC redemption capacity from September 2024 through November 2026](../figures/psm_usdc_redemption_history.png)

The series contains **793 UTC daily closes starting 17 September 2024 and one partial-day snapshot on 19 November 2026**. The lowest shared close was **671.589 million USDC on 9 December 2024**, and the highest was **5.320 billion on 18 March 2026**. Capacity changed within days as well. The existing hourly series observed **5.677 billion on 13 March 2026 at 11:37 UTC**. The CSV gives the capacity at each route's fee, the amount available at zero fee, and the smaller amount that existing Ethereum USDS could redeem at par. The latter is capped by USDS supply and the conversion adapter's internal DAI credit. Each observation includes its block and hash. [Daily CSV](../data/history/psm-usdc-redemption/daily.csv) · [Earlier hourly CSV](../data/processed/psm_hourly_1y.csv) · [Collection script](../scripts/psm_usdc_redemption_history.py)

**An independent DAI market is accessible with USDS.** At the snapshot, Ethereum Curve 3pool had 24.042 million USDC in its pool accounting and quoted **999,778.007214 USDC for 1 million DAI**, before gas. The CSV includes that same fixed-size quote each day. A separate read-only exchange of 60,000 DAI cleared at **59,989.617911 USDC**. Requiring one extra USDC base unit reverted. The converter and USDS wrapper also passed small read-only swaps using existing approvals. [Curve 3pool](https://www.curve.finance/dex/ethereum/pools/3pool/swap/) · [Replayable swap calls](../data/history/psm-usdc-redemption/sample_swaps_26447711.json)

Curve's pool has its own inventory and a size-dependent exchange rate. Some aggregator routes, including Uniswap routes that use the LitePSM hook, draw from Sky's existing pocket. Spark also operates PSM3 pools serving USDC on other networks. The chart covers native Ethereum protocol redemption. [Sky's Uniswap routing explanation](https://sky.money/blog/what-is-the-peg-stability-module) · [Spark PSM3 deployments](https://docs.spark.finance/dev/savings/spark-psm)

## Redeeming sUSDS and stUSDS into USDS

The two Ethereum vaults hold USDS at separate addresses. Each burns shares and pays the holder in USDS. Both can bring accrued yield into their own balance through Sky's core ledger and the same USDS issuance adapter, `UsdsJoin`. The USDC pocket comes into play if the holder then swaps USDS for USDC. [sUSDS contract](https://github.com/sky-ecosystem/sdai/blob/dfc7f41cb7599afcb0f0eb1ddaadbf9dd4015dce/src/SUsds.sol) · [stUSDS contract](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol)

| Ethereum route | What determines the output available | 19 November 2026 at 08:48:23 UTC |
|---|---|---:|
| sUSDS → USDS | A holder's full share balance at the accrued exchange rate. Across all holders this is `sUSDS.totalAssets()`. | 3,689,794,047 USDS |
| stUSDS → USDS | Accrued vault assets less accrued SKY-backed loan debt and auction principal, floored at zero. Each holder is also limited to the value of their shares. | 0 USDS |
| USDS → USDC | Transferable USDC in the shared LitePSM pocket, at the configured outbound fee. | 2,537,246,176 USDC at par |

At this block the stUSDS vault physically held 161,962,873 USDS. Its accrued share value was 161,964,949 USDS, outstanding loan debt was 161,964,982 USDS, and auction principal was zero. The vault therefore rejected a one-share redemption even though `previewRedeem` quoted 1.086786 USDS. At the same block, a read-only redemption of one sUSDS paid 1.116864 USDS, and a full-balance redemption by the same address paid 57,318,522 USDS. The global vault totals and the USDC pocket measure consecutive steps in a holder’s exit. [Same-block Ethereum reads and replayable redemptions](../data/history/psm-usdc-redemption/vaults_snapshot.json)

![Daily sUSDS and stUSDS redemption capacity compared with the USDC pocket and stUSDS share value](../figures/susds_stusds_redemption_history.png)

The comparison uses all 794 blocks from the USDC study, ending at 07:44 UTC. The table above uses a subsequent finalized block. stUSDS observations begin with its first deposit on 6 October 2025. For the other dates that column is blank. The CSV gives observed wallet balances, accrued yield, withdrawal capacity, debt and APYs. For a particular holder, `maxWithdraw(owner)` gives USDS units and `maxRedeem(owner)` gives eligible shares. [Daily vault CSV](../data/history/psm-usdc-redemption/vaults_daily.csv) · [First stUSDS deposit](https://etherscan.io/tx/0xb7c422178e9f0159454464fb7e7da48987819f4cc0fe72538b3923f01dae715f)

**The SKY loan and stUSDS supply rates are variable.** A governance-authorized keeper applies BA Labs' off-chain model to utilization and submits the two rates on-chain. At the table's block, the model used a 24-hour average and a 90% utilization target. The setter enforced a 16-hour minimum interval and a five-percentage-point maximum step per rate. On 18 November at 20:28 UTC the keeper set the SKY-backed USDS borrowing APY to 20.09% and the stUSDS supply APY to 19.74%. The separate sUSDS savings rate was 3.80%. The model's full formula is unpublished. [Keeper design](https://forum.skyeco.com/t/stusds-keeper-launch/28282) · [November policy update](https://forum.skyeco.com/t/stusds-keeper-meta-parameters-configuration/28284/8) · [Executed rate update](https://etherscan.io/tx/0x23dc399f02280df79c03d467d1e6518dac6c582a777a9b7cf6f0437aa388973e)

## 16 November 2026 snapshot

The stUSDS withdrawal bottleneck is separate from the USDS-to-USDC conversion facility. At Ethereum block **26,424,638 (2026-11-16 02:37:11 UTC)**, LitePSM holds **2,667,289,991 USDC** in its pocket and **790,036,257 DAI** in its conversion buffer. Both swap directions are enabled and both fees are zero. These balances are sufficient for the user's contemplated stablecoin conversion sizes at this snapshot, subject to intervening transactions. They do **not** give stUSDS holders an unconditional claim on PSM cash.

## What the PSM does

The deployed [USDS wrapper](https://etherscan.io/address/0xA188EEC8F81263234dA3622A406892F3D630f98c#code) internally converts USDS/DAI and routes to [LitePSM](https://etherscan.io/address/0xf6e72Db5454dd049d0788e411b06CfAF16853042#code). USDC inventory is held at `0x37305b1cd40574e4c5ce33f8e8306be057fd7341`. We read `pocket()`, `tin()`, `tout()`, `buf()`, the actual token balances, and the pocket's spending allowance at every hourly block. The accounting and route are described in [Sky's LitePSM guide](https://developers.skyeco.com/guides/psm/litepsm/) and [Spark's contract reference](https://docs.spark.finance/dev/integration-guides/litepsm/contract-reference).

The primary exit has two gates:

1. Redeem stUSDS for USDS within the stUSDS module's global withdrawal capacity, also limited by the holder's shares.
2. Swap the resulting USDS for USDC through the PSM, within its inventory and fee settings.

At the research snapshot, the first gate is shut and the second is open. A large PSM reserve cannot bypass a rejected stUSDS redemption. A secondary exit transfers existing stUSDS to another buyer, generally using Curve's USDS inventory, after which the received USDS can pass through the PSM.

The stUSDS deposit is economically segregated risk capital. It increases the capital available to support the SKY borrowing debt ceiling. The underlying system uses Vat debt issuance; it is not a simple transfer of the same deposited USDC from a savings account to a borrower. Physical USDS held by the stUSDS contract can remain substantial while its redemption capacity is zero. See the [contract accounting analysis](sky_credit.md).

## PSM history

Over the last 30 days, USDC inventory decreased from **4.193 billion** to **2.667 billion**, with hourly sampled reserves between **2.574 billion and 4.248 billion**. Neither swap direction was disabled at any of the 721 hourly observations. This is inventory evidence, not a claim about the entire Sky balance sheet or a guarantee of future liquidity.

![One-year PSM balances](../figures/psm_reserves_1y.png)

[One-year hourly CSV](../data/processed/psm_hourly_1y.csv) · [30-day detail](../figures/psm_reserves.png) · [Snapshot and month summary](../data/processed/psm_summary.json)

## SKY collateral is much less liquid than its marked value

The largest discovered SKY pool is the [Uniswap V2 SKY/USDS pair](https://etherscan.io/address/0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c#code). Its token identities and Uniswap factory were verified on-chain. At the same block it holds **74.635 million SKY** and **4.038 million USDS**, implying a reserve spot of **0.05409756 USDS per SKY**. We reconstruct its one-year reserve history and constant-product quotes, including the 0.3% trading fee, using [Uniswap's documented pricing mechanics](https://developers.uniswap.org/docs/protocols/v2/concepts/pricing).

![SKY price and USDS inventory over one year](../figures/sky_depth_1y.png)

The dashed $0.025 line is the **current** lending-oracle cap shown as a reference, not a claim that this cap applied unchanged throughout the year. The series is this pool's reserve spot, not a consolidated fair-value oracle.

To assess liquidity outside that one pool, the saved live Kyber API responses quote SKY sales across multiple venues. Their reference notional uses the fixed-block V2 spot; API quotes were fetched later and are indicative, not transaction simulations. Consequently the shortfall includes pool fees, price impact, and small time/basis differences.

| SKY sale notional at reference spot | Indicative USDC proceeds | Shortfall from reference value |
|---:|---:|---:|
| $10,000 | $9,949 | 0.51% |
| $50,000 | $49,582 | 0.84% |
| $100,000 | $98,784 | 1.22% |
| $250,000 | $243,916 | 2.43% |
| $500,000 | $477,160 | 4.57% |
| $1 million | $913,523 | 8.65% |
| $2 million | $1.631 million | 18.44% |
| $5 million | $2.898 million | 42.04% |
| $10 million | $3.655 million | 63.45% |
| $50 million | $4.814 million | 90.37% |

These are independent quotes against each contemporaneous initial state. They cannot be added together. A future liquidation wave would occur under different prices, pool reserves, LP behavior, arbitrage and possibly external capital. This table is neither a prediction of liquidation recoveries nor a complete inventory of centralized/OTC SKY liquidity.

The practical inference is narrower: **current marked SKY collateral value cannot be treated as cash recoverable at that price**. The debt book is approximately $161.7 million, whereas even a $1 million immediate sale produces material price impact. The current debt-bearing collateral has market-price coverage, but borrower concentration, discretionary liquidation, and sale-depth risk remain material. A zero historical loss count does not remove them.

## Reproduction

Run `.venv/bin/python scripts/redemption_coverage.py --end-block 26453487` for both coverage charts, the daily and hourly CSVs, and the November 20 redemption checks.

Run `.venv/bin/python scripts/psm_usdc_redemption_history.py --end-block 26447711` for the daily Ethereum redemption series and its pocket-transfer checks. The last date uses the stated finalized block. Earlier dates use the last block before midnight UTC.

Run `.venv/bin/python scripts/savings_redemption_history.py --check-block 26448030` to compare both vaults on the same block grid and reproduce the additional finalized redemption checks.

Run `scripts/psm_reserves.py` and `scripts/sky_depth.py` for the 30-day snapshot. Use `--suffix _1y` for annual data; `scripts/sky_depth.py --suffix _1y --skip-live` reuses only pinned historical RPC data and avoids refreshing live quotes. The annual scripts use `data/blocks_1y.csv` and `data/snapshot_1y.json`. Raw results, ABI signatures, metadata and public API responses are retained in `data/raw/psm_*` and `data/raw/sky_depth_*`; no RPC credentials are stored.
