# stUSDS liquidity and leveraged discount strategy

**Decision memo · 16 November 2026**

**Withdrawal history through 20 November at 03:02 UTC.** All 106 completed post-launch shortages below 100,000 USDS first reopened within 24 hours. The median reopening lasted 15 minutes 42 seconds. The ongoing shortage had lasted nearly seven days. [Causes, recovery times, venue coverage and chart](reports/stusds_liquidity_drains_2026-11-20.md) · [Every historical episode](reports/stusds_liquidity_drain_episodes_2026-11-20.md)

**Utilization update, 19 November at 09:20 UTC.** Net supplier redemptions explain **98.7%** of the month’s lost withdrawal headroom. Borrowers drew zero USDS during the two largest withdrawal waves. [Flow attribution, depositor concentration and chart](reports/stusds_utilization_spikes_2026-11-19.md)

**Borrower concentration, 19 November 2026.** The rune.eth Safe publicly attributed to Rune Christensen accounted for **77.08m of 161.97m USDS** in accrued debt (47.59%). Its last draw of **1m USDS** occurred on 26 October. [Lifetime loan history, interest and Sky dashboard reconciliation](reports/sky_founder_loan_2026-11-19.md)

**Lending update, 19 November 2026 at 06:57 UTC.** Only Ethereum Morpho Blue had meaningful verified cash for new loans against stUSDS. The USDS and USDT markets could fund about **$110,558** combined at par. The main USDC market was fully borrowed. Taking the entire USDS balance raised the immediate simulated borrow APY to **21.45%**, above stUSDS’s **19.74%**. [Market inventory, borrow tests and independent protocols](reports/stusds_collateral_lending_markets_2026-11-19.md)

**Withdrawal-shortage update, 19 November 2026.** The latest six-day period below 100k USDS is the longest in the year. The main Curve pool lost 74% of its USDS reserve during the episode as swaps removed a net 1.015m USDS and LPs supplied a net 377k USDS. At 04:49 UTC a 100k-NAV stUSDS sale returned **96,715 USDS**, and 1m NAV returned **240,269 USDS**. The SKY/USDS collateral pool had similar 20% depth in earlier shortages and the current one. [Year of withdrawal conditions, Curve sales, SKY depth and USDS versus stUSDS](reports/stusds_and_sky_during_withdrawal_shortages_2026-11-19.md)

**One-year collateral liquidity update, 19 November 2026.** Across OKX, Gate, Bybit and Ethereum’s Uniswap V2 SKY/USDS pool, median proceeds before exhausting the 2% price band were **$422,484** over 362 matched days. The lowest observed midnight was **$68,944**. At 20%, median visible proceeds were **$901,972**, with truncated Bybit books on 287 dates. Separate histories cover Binance, Coinbase and the Uniswap V3 SKY/WETH pool. [Historical SKY depth, plots and collection method](reports/sky_depth_history_2026-11-19.md)

**stUSDS sale and oracle update, 19 November at 04:18 UTC.** Morpho’s active USDC market marked stUSDS at **1.08693037 USDC** from Sky NAV and two Chainlink stablecoin feeds. The best tested sale of 10,000 actual shares returned **10,635.10 USDC**, **2.13% below NAV**. A small Curve pool met a 1% limit on only **2.849 shares before gas**, and direct vault redemption was unavailable. [Execution results, Morpho contracts and gas](reports/stusds_oracle_and_one_percent_exit_2026-11-19.md)

**Broad market snapshot, 19 November 2026 at 03:32–03:45 UTC.** A $200m SKY position could sell about **1.82%** of its tokens within a 20% marginal price decline across the measured Ethereum routes and 27 spot books. Selling the whole $200m in one stress scenario yielded **$7.41m**. For stUSDS itself, 175,061 shares cost 188,283 USDC to buy and returned 182,366 USDC to sell in independent same-block simulations. The holder's direct redemption limit was zero. [Full SKY depth table, loan coverage, stUSDS simulations and plots](reports/sky_exit_depth_2026-11-19.md)

**Earlier router comparison, 19 November around 02:59 UTC.** Selling 175,000 stUSDS returned 181,534.88 USDC through Kyber versus 164,889.82 through ParaSwap, a 10.09% difference. Both routes passed full-router simulation. [Router sale study](reports/stusds_to_usdc_2026-11-19.md) · [Earlier two-direction audit](reports/router_quote_audit_2026-11-19.md) · [16 November live check](reports/live_discount_2026-11-16T072136Z.md)

**Research window:** 16 November 2025–16 November 2026, with hourly observations and additional block-by-block withdrawal checks.

**Common finalized Ethereum snapshot:** block **26,424,638**, **2026-11-16 02:37:11 UTC**. Live aggregator quotes are separately timestamped.

**Follow-up checks:** [Redemption, episode dates and finer trade sizing](reports/followup_sizing_and_redemption.md) includes an additional finalized check at **03:15:35 UTC** and a 29-size purchase ladder. Original annual observations retain the common snapshot above.

**Rate update after the original cutoff:** at **03:18:35 UTC**, the keeper raised stUSDS supply APY to **13.87%** and SKY-backed borrowing APY to **15.29%**, confirmed at finalized block 26,424,862. The historical tables and leverage scenarios below retain their original inputs. [Rate mechanism and executed update](reports/sky_rate_mechanism.md)

**Token:** [stUSDS, `0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9`](https://etherscan.io/address/0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9).

**Completed historical trade study:** [Episode-by-episode backtest](reports/episode_backtest.md), with all 107 under-100k periods, optimized entry sizes, financing, first full-position redemption, APY and a discount/yield/interest/fee profit breakdown. The study uses a complete 2,615,833-block capacity scan and includes separate entry-time and hindsight financing limits.

## 1. Decision at this snapshot

**I would defer a leveraged, million-dollar discount trade.** The evidence supports a withdrawal-driven liquidity crunch in an operating lending system, but the exposure also carries substantial structural credit and liquidation risk. It is not a redeemable cash substitute or a mechanically guaranteed convergence trade.

The current secondary-market opportunity is much smaller than a scalable 0.5% discount. A 10,000-USDS purchase receives approximately **0.247% below NAV**, a 100,000 purchase **0.185% below NAV**, and the maximum total NAV uplift available from the main pool's discounted inventory is only about **290 USDS** before gas and risk. A million-dollar aggregator purchase mostly **mints new stUSDS at NAV**. Separately, available Morpho borrowing totals only approximately **679,216 stablecoin units**, and borrowing itself raises the financing rate.

For tens of thousands, a purchase can be evaluated as an intentionally illiquid SKY credit position earning variable carry. The present discount alone offers little compensation for the risks documented below. For an existing position, the evidence does not justify an indiscriminate large DEX exit either: exit slippage becomes severe as the pool's stablecoin side is depleted. Selling now generally realizes a **discount**, not a premium.

| Decision input | Observed result |
|---|---:|
| stUSDS NAV | 1.08541947 USDS per stUSDS |
| stUSDS assets / accrued SKY-backed debt | 161.745169m / 161.745178m USDS |
| Global stUSDS withdrawal capacity | **0** |
| Current stUSDS supply / underlying SKY borrow APY | **13.59% / 14.98%** |
| Longest exact zero-capacity episode in the year | **32h 56m 24s; ended Nov 15** |
| Longest measured end-of-block capacity below 100,000 USDS | **At least 71h 13m 36s; ongoing** |
| Longest measured end-of-block capacity below 1m USDS | **At least 93h 34m 12s; ongoing** |
| Main Curve pool TVL / USDS inventory | 1.989m / **480,692 USDS** |
| PSM USDC reserve | **2.667bn USDC**, swaps enabled, zero fees |
| Active Morpho cash: USDC / USDS / USDT | **572,292 / 82,123 / 24,801** |

Dollar shorthand assumes stablecoins near par. The underlying datasets retain token units, actual NAV, stablecoin oracle settings, and quote denominations.

## 2. Is the SKY borrowing market functioning, and what caused the crunch?

The last month is predominantly a supplier-withdrawal event. stUSDS received **70.395m USDS of deposits** and paid **88.028m of withdrawals**, a **17.633m net outflow**. SKY borrowers drew **1.273m** and repaid **1.086m**, a net draw of only **187,000**; approximately **1.069m of interest** accounts for the rest of the debt increase. Over the last seven days there were no new draws and only about **30,030 USDS of repayments**. There were no draws or repayments in the last three days. Borrowers have largely retained their debt while rates rose; that is observable behavior, not proof of their motives or ability to repay.

| Measure | 17 Oct 2026 | 16 Nov 2026 |
|---|---:|---:|
| stUSDS assets | 178.359m | 161.745m USDS |
| Accrued SKY-backed debt | 160.489m | 161.745m USDS |
| Withdrawable capacity | 17.870m | 0 USDS |
| SKY locked, including debt-free positions | 17.396bn | 17.428bn SKY |
| stUSDS supply APY | 5.64% | 13.59% |
| SKY borrower APY | 6.45% | 14.98% |

At the final block, debt exceeds stUSDS assets by about **9 USDS** through accrual. This exhausts headroom; it is not a measured liquidation loss. Interest alone does not replenish withdrawal liquidity when debt accrues faster than the risk-capital balance. Restoring approximately 90% utilization at unchanged debt would require roughly **18.0m USDS of additional risk capital**, or roughly **16.2m of debt repayment** at unchanged assets, or a combination.

The one-year series shows that high rates are not unprecedented: posted stUSDS supply APY reached **38.54%**, and underlying SKY borrowing reached **42.63%**. NAV increased approximately **7.91%** over the year. These are different measurements: a transient posted APY is not the realized return for the whole year.

![One-year Sky debt, assets, withdrawal capacity and rates](figures/sky_credit_history_1y.png)

[Full credit analysis](reports/sky_credit.md) · [Hourly annual data](data/processed/sky_hourly_1y.csv) · [Thirty-day flows](data/processed/sky_daily_flows.csv)

## 3. How long can a position be stuck?

The longest uninterrupted **end-of-block** zero-capacity interval in the one-year window began at **2026-11-14 10:26:47 UTC** and ended with positive capacity at **2026-11-15 19:23:11 UTC**: **32h 56m 24s**, covering 9,856 consecutive zero-capacity blocks.

The longest strict-zero, under-100k and under-1m intervals all belong to the same broader November crunch. **Only the size-based shortages were ongoing at the snapshot.** A small reopening can end a zero interval without permitting a 100k or 1m exit. The further 192-block check through **03:15:35 UTC** found zero capacity throughout, extending the under-100k shortage to **at least 71h 52m** and the under-1m shortage to **at least 94h 12m 36s**. [Detailed follow-up](reports/followup_sizing_and_redemption.md)

| Zero-capacity start, UTC | First subsequent positive-capacity block, UTC | Duration |
|---|---|---:|
| 2026-11-14 10:26:47 | 2026-11-15 19:23:11 | **32.94h** |
| 2025-11-21 23:16:35 | 2025-11-22 12:02:11 | 12.76h |
| 2026-11-13 14:47:23 | 2026-11-14 03:12:11 | 12.41h |
| 2026-02-01 19:41:11 | 2026-02-02 06:58:59 | 11.30h |
| 2026-10-31 01:58:35 | 2026-10-31 10:42:35 | 8.73h |

The practical wait is longer for meaningful trade sizes:

| Required global withdrawal capacity | Longest verified below-size interval | Status at snapshot |
|---|---|---|
| 10,000 USDS | Since 2026-11-13 03:23:35 UTC; **71h 13m 36s** | Ongoing |
| 100,000 USDS | Same start; **71h 13m 36s** | Ongoing |
| 1,000,000 USDS | Since 2026-11-12 05:02:59 UTC; **93h 34m 12s** | Ongoing |

These size thresholds concern capacity for a single withdrawal, not whether an investor could have accumulated smaller withdrawals over time. Available capacity is shared competitively, not reserved for the holder. A positive balance may be too small, disappear before execution, or be consumed by another participant. Historical waits are not a ceiling on future lockups; the current large-size episodes have not ended.

Hourly sampling alone would have reported a **68-hour continuous zero streak**, which is wrong because it misses brief openings. The original analysis refined every block in candidate intervals and their boundaries. The completed backtest now checks **all 2,615,833 blocks in the year**, identifying **107 under-100k periods and 100 strict-zero intervals**, while confirming the longest durations above. This adds short episodes that the earlier hourly screening did not enumerate. The reads use a validated synthetic-holder balance in temporary `eth_call` state to expose the global limit without being capped by one real holder's shares. No on-chain state changed. Liquidity appearing and disappearing between transactions within a single block is outside this end-of-block measurement. [Full-year episode method](reports/backtest_episode_method.md)

![Longest verified zero-capacity periods](figures/sky_longest_zero_1y.png)

[Exact zero-duration evidence](data/processed/sky_exact_zero_summary_1y.json) · [Exact size-duration evidence](data/processed/sky_exact_size_summary_1y.json) · [Complete full-year zero episodes](data/backtest/episodes/episodes_zero.csv)

## 4. Relationship between stUSDS, SKY borrowing and the PSM

The economic path is **USDC → USDS through the PSM → stUSDS risk capital**. This risk capital supports the debt ceiling for borrowers who lock SKY. The system uses Vat debt issuance; it does not simply transfer the same deposited USDC into an ordinary lending pool. Deposited USDS can remain physically in the stUSDS contract while being economically encumbered by outstanding SKY debt.

Ignoring rounding, the global redemption constraint is:

```text
withdrawable USDS = max(stUSDS assets − accrued SKY-backed debt − auction debt, 0)
```

The actual holder's withdrawal is also limited by their share balance. When the risk-capital limit is exhausted, new SKY borrowing is likewise constrained. However, a separately binding governance debt ceiling can stop borrowing while redemption liquidity still exists. The two capacities are related, but are not interchangeable in every parameter regime. The on-chain snapshot shows both at zero here. [stUSDS implementation](https://github.com/sky-ecosystem/stusds/blob/master/src/StUsds.sol)

The **PSM is a separate second step**. Its 2.667bn USDC reserve cannot bypass the first stUSDS redemption gate. Once USDS is obtained through redemption or a DEX sale, the observed zero-fee USDS→USDC route has ample inventory for the contemplated amounts. Over the annual hourly samples, PSM USDC reserves ranged from approximately **2.574bn to 5.677bn**, and neither swap direction was observed disabled. [Sky PSM guide](https://developers.skyeco.com/guides/psm/litepsm/)

In practical terms, **stUSDS → USDS is blocked; USDS → USDC is available**. The PSM does not accept stUSDS or cancel its backing obligations. Selling stUSDS on Curve can obtain USDS for the PSM, but then Curve's much smaller stablecoin inventory determines the available exit price and size. [Refreshed gate comparison](reports/followup_sizing_and_redemption.md#why-a-large-psm-reserve-does-not-permit-stusds-redemption)

[One-year PSM plot](figures/psm_reserves_1y.png) · [Redemption and reserves analysis](reports/psm_and_collateral_depth.md)

Buying existing stUSDS on Curve merely changes its owner. It does not add capital to the underlying module. An aggregator route that deposits USDS into the stUSDS vault does add new capital, but that part of the purchase is at NAV rather than at a secondary-market discount.

## 5. Credit condition and structural risks

There are **39 debt-bearing SKY vaults**. They contain **9.149bn SKY**, versus 17.428bn locked across all vaults. Debt-free collateral must not be counted as automatically available to repay someone else's loan. The largest owner controls **47.59% of debt**, the top two **72.27%**, and the top five **89.93%**.

The lending oracle caps SKY at **$0.025**, with a **120% liquidation ratio**. At that capped valuation, **12 vaults with 71.715m USDS of debt** fail the configured collateral requirement. At the contemporaneous uncapped OSM reference of approximately **$0.054**, all debt-bearing vaults cover principal and the 120% requirement; the weakest has approximately **214% collateralization**. This is mark-based coverage, not cash recovery at scale.

**Automatic SKY auctions are disabled.** The active Clipper has `stopped = 3`, preventing auction initiation, restart and take. Its lifetime configuration shows this setting was established in September 2025 and never lowered through the snapshot. This is a longstanding design choice disclosed in [Sky's pre-launch risk statement](https://forum.skyeco.com/t/critical-information-about-stusds-before-launch/27315), which describes governance intervention for undercollateralized positions. The [liquidity-initiatives discussion](https://forum.skyeco.com/t/stusds-and-sky-stake-borrow-liquidity-initiatives/27465) describes the capped underwriting price and secondary liquidity design. It is not evidence of a newly broken auction service, but it makes recovery dependent on governance decisions rather than an operating automatic liquidation process.

Executable collateral depth is also limited. The largest SKY/USDS V2 pool holds about **4.04m USDS**. A live multi-venue SKY sale with $1m of reference value returned about **$914,000 USDC**; $5m returned about **$2.90m**. These are indicative current-liquidity quotes, not a forecast of future liquidation recoveries. They show why the $161.7m debt book cannot be evaluated using marked collateral value alone.

The follow-up also measures **14 centralized-exchange SKY spot books**, discovered through CoinGecko's exact-token market list and read from exchange APIs at **03:58:13–03:58:23 UTC**. Their displayed bids within 2% of each local mid total **at least $1.427m** after marking USDT at an observed USD rate. A conditional merge of those books returns **$985,743 gross** for the same SKY quantity previously marked at $1m, or **$1,886,129** for a $2m reference quantity. A $5m reference sale cannot be fully filled from the returned books: only **62.62% of the SKY quantity** is covered, yielding **$1.907m of partial proceeds**. Deeper unreturned levels and unmeasured exchanges are unknown. These later CEX observations are not simultaneous with the earlier DEX quotes.

CEX depth improves the recovery picture, but it is not directly available to an atomic on-chain auction. Account access, transfers, taker fees, cancellations and shared market makers constrain execution; summing displayed bids does not guarantee simultaneous fills. CoinGecko/CMC venue listings and reported volume are discovery tools, not substitutes for walking actual bids. This CEX study concerns **SKY collateral**, not stUSDS redemption. [CEX methodology, per-venue depths and size walks](reports/sky_cex_depth.md)

![Displayed centralized-exchange SKY bid depth](figures/sky_cex_depth.png)

The supported conclusion is **an operating but currently illiquid credit system with material structural fragilities**. We have not established a realized market-value principal deficit at the current reference price. We also have not established an enforceable rapid exit or assured recovery under stress. stUSDS holders can absorb losses through `cut`, including governance-authorized slashing; the absence of past auction losses is weak comfort when automatic auctions are disabled.

A complete annual event scan found **no stUSDS `Cut` events and no SKY auction initiations**. A separate reconstruction reconciled every borrower's aggregate debt at **366 daily samples**; debt-bearing collateral grew from **6.777bn to 9.149bn SKY**. No principal deficit appeared at the uncapped OSM reference in those daily samples. This supports the distinction between a current funding shortage and an already demonstrated principal loss, while leaving intraday price risk and executable liquidation recovery unresolved.

The expanded valuation study distinguishes whole-token market value from actual collateral. At the **0.05409756-USDS SKY pool spot**, outstanding Ethereum SKY tokens have a marked value of **1.269bn USDS**, while the tokens pledged in indebted positions are worth **494.94m USDS** against **161.745m USDS of debt**. This gives **306.00% aggregate market-price collateralization**. The whole-token value/debt ratio of 7.84× is not a collateral ratio, and neither marked value is executable recovery proceeds.

The weakest borrower's market-price collateralization is **214.68%**. Holding its position fixed, a **44.10% market-price decline** reaches its 120% coverage price of **0.03023956 USDS/SKY**; a **53.42% decline** reaches principal parity at **0.02519963 USDS/SKY**. These hypothetical market buffers do not override the actual capped feed, under which the same weakest position is already only **99.21% collateralized**. The actual stored Vat safety test confirms **12 unsafe positions with 71.715m USDS of accrued debt**. There is no single positive market-price distance that describes the currently disabled liquidation process.

Across **366 daily observations**, the weakest market-price collateralization reached a minimum of **157.23% on 23 November 2025**, only **7.78% of price decline** above the then-current **145%** requirement. Historical calculations use each day's configured ratio; they do not apply today's 120% retroactively. No daily pool-price mark implies a principal deficit, but this does not establish intraday lows or bulk-sale recoverability.

![One-year SKY token value, pledged collateral, debt and liquidation buffers](figures/sky_market_value_1y.png)

[Full valuation and liquidation-history report](reports/sky_market_value.md) · [Price versus individual borrower thresholds](figures/sky_market_value_price_thresholds_1y.png) · [Daily valuation data](data/processed/sky_market_value_daily_1y.csv) · [Current borrower thresholds](data/processed/sky_market_value_positions_current.csv)

[Borrower inventory and stress analysis](reports/sky_credit.md) · [One-year SKY market-depth plot](figures/sky_depth_1y.png) · [Sized collateral-sale quotes](data/processed/sky_depth_quotes.csv)

### SKY sticky oracle update on 19 November 2026

Sky reduced the launch cap from **$0.04 to $0.025 per SKY** and the required collateral ratio from **145% to 120%** in the same governance transaction on **15 December 2025 at 14:00:23 UTC**. The oracle uses the lower of the upstream SKY oracle price and the cap. At Ethereum block **26,447,928** on **19 November 2026 at 08:27:59 UTC**, the upstream oracle reported **$0.04840067** and the lending oracle applied **$0.025**. [Governance transaction](https://etherscan.io/tx/0x0e371cc8b68be74acd5a8dcbf39c50a1879248278bbc9dc2e33b2413d6ad601f) · [Verified oracle logic](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeCappedOsmWrapper.sol)

The collateral test therefore allowed up to **0.0208333 USDS debt per SKY**. At the Ethereum Uniswap V2 SKY/USDS pool’s spot of **0.04666250 USDS per SKY**, that equated to **44.65% market-value LTV** or **223.98% collateralization**. Using the launch notice’s hypothetical **$0.06** price with today’s parameters gives **34.72% LTV** or **288% collateralization**, assuming $1 per USDS. These percentages describe a position at the collateral limit. At the observed block the market had **zero headroom for additional debt** under its debt ceiling, and the SKY liquidation auction circuit breaker was **3**, which disables automatic auctions. [Same-block contract reads and before-and-after governance evidence](data/live/sky-exit-2026-11-19/sky_sticky_oracle.json)

### How S&P calculated Sky’s 2.1% risk-adjusted capital ratio

On 17 September 2026, Sky had **$2.10 of eligible capital per $100 of risk-weighted exposure**, up from $0.40 in S&P’s July 2025 assessment. S&P’s formula is **100 × total adjusted capital ÷ risk-weighted assets**. The numerator represents resources available to absorb losses. For the denominator, S&P multiplies exposures by weights reflecting their risk under stress. Its general framework also accounts for market, operational and counterparty risk where applicable. [S&P’s October 2026 Sky rating action](https://spratings.spglobal.com/ratings/en/regulatory/article/-/view/type/HTML/id/3637232) · [May 2026 capital methodology](https://spratings.spglobal.com/ratings/en/regulatory/article/-/view/sourceId/101665104)

In its earlier Sky assessment, S&P published the following weights. These illustrate the calculation using equal-sized exposures. The October 2026 update gives the revised ratio and portfolio composition, but omits the September asset-by-asset weights and a full reconciliation. [S&P’s August 2025 Sky asset table](https://spratings.spglobal.com/ratings/en/regulatory/article/-/view/sourceId/101638334)

| Example asset | Published 2025 risk weight | Risk-weighted assets for $100m of exposure |
|---|---:|---:|
| Tokenized money-market funds backed by Treasury bills | 3% | $3m |
| USDC in the peg stability module | 15% | $15m |
| Crypto-backed loans | 75% | $75m |
| Ethena USDe | 1,250% | $1.25bn |

Sky reported about **$92m of reserves** against a governance target of **$150m**. S&P excluded treasury MKR and SKY because their value could fall during the same stress as the protocol. It also excluded junior capital held by individual Prime Agents because it is restricted to those agents. S&P attributed the higher ratio to a growing reserve and a larger share of lower-risk assets. USDC and tokenized Treasury money-market funds rose from 36% to about 50% of combined USDS and DAI supply. [S&P’s October 2026 assessment](https://spratings.spglobal.com/ratings/en/regulatory/article/-/view/type/HTML/id/3637232)

**Illustrative reconstruction.** Using $92m as an approximation for eligible capital gives implied risk-weighted assets of **$92m ÷ 0.021 ≈ $4.38bn**. Dividing the same reserve by the reported **$9.5bn of outstanding USDS and DAI** gives **0.97%**, the unweighted reserve-to-supply ratio. The October release provides rounded figures and does not give an exact dollar total for risk-weighted assets. [Reported inputs](https://spratings.spglobal.com/ratings/en/regulatory/article/-/view/type/HTML/id/3637232)

S&P assessed Sky’s consolidated creditworthiness. For a stUSDS holder, losses on SKY-backed debt can reduce the USDS value per share, and direct withdrawal depends on the vault’s unused funds. The 2.1% describes the protocol-wide capital measure. [Sky’s stUSDS risk disclosure](https://sky.money/stusds) · [Observed vault mechanics](reports/stusds_and_sky_during_withdrawal_shortages_2026-11-19.md#what-additional-risk-does-stusds-carry-over-susds)

## 6. How Sky sets rates, NAV accrual and the looping-market oracle

Sky's SKY-backed borrowing and stUSDS supply rates are selected by a **governance-authorized off-chain model**, designed by BA Labs and submitted by a TechOps keeper. The published policy targets **90% utilization**, uses an approximately **24-hour time-weighted utilization measure**, and adapts rates upward during persistent excess utilization to encourage supply and repayment. Its complete selection algorithm is **closed source**. Public parameters and accepted rate changes can be audited, but the exact next rate cannot be independently reconstructed from an open on-chain formula. [Keeper launch disclosure](https://forum.skyeco.com/t/stusds-keeper-launch/28282)

The on-chain setter enforces authorization, a **16-hour minimum interval**, a **5-percentage-point maximum change per submission**, and current bounds of **2–50% supply APY** and **2.1–50% borrower APY**. It does not itself read utilization or enforce the published supplier/borrower spread. A 20-minute keeper rerun setting does not mean rates change every 20 minutes; the six verified direct keeper submissions have been approximately 16.36–16.71 hours apart. These controls govern the delegated operator and can be changed by governance. [Setter implementation](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsdsRateSetter.sol)

Automatic submissions were enabled on **12 November 2026**. The latest observed update at **16 November, 03:18:35 UTC** increased supply **13.59% → 13.87%** and underlying SKY borrowing **14.98% → 15.29%**. The next ordinary submission becomes eligible at 19:18:35 UTC under the unchanged cooldown; eligibility is not a promised update. Morpho's financing model is separate and can charge more than stUSDS earns. [Executed transaction](https://etherscan.io/tx/0x21d2bfbe15751eb21705ae1a554f6ebcfe9e23932e134cf841eda6bf01041ffd) · [Full rate policy, constraints and event timeline](reports/sky_rate_mechanism.md)

stUSDS is an ERC-4626 share. `convertToAssets(1e18)` is the current USDS value of one token. The exchange rate compounds per second using the configured `str` rate and elapsed time since the last accrual update. Governance-authorized rate setters configure supply and SKY borrowing rates asynchronously; supplier yield is not a contractual one-for-one pass-through of realized cash interest. **NAV generally rises between loss events, but it is not guaranteed to be monotonic:** a loss/slashing operation can reduce it.

Morpho's active USDC and USDT markets value collateral using **stUSDS NAV × USDS/USD ÷ loan-token/USD**. The USDS market uses the vault conversion directly. These are fundamental-value oracles, not Curve exit-price oracles. At the snapshot the USDC oracle values one stUSDS at **1.08558352 USDC**, compared with **1.08541947 USDS** of vault NAV; the difference is stablecoin feed basis. [Oracle implementation](https://github.com/morpho-org/morpho-blue-oracles/blob/main/src/morpho-chainlink/MorphoChainlinkOracleV2.sol)

A wider DEX discount by itself need not trigger liquidation, but it worsens economic exit and lender recovery. A reduction in stUSDS NAV does affect the oracle. At 75% starting LTV against an 86% liquidation threshold, the approximate NAV-loss buffer is **12.79%**; at 80% it is **6.98%**, and at 85% only **1.16%**, before interest and stablecoin basis changes. Existing positions include approximately **863,000 USDC of debt** only about **1.07%** of oracle value away from liquidation, creating an additional potential source of selling pressure after a NAV loss.

[Decoded live oracle configurations](data/raw/morpho_oracle_configs.json) · [Morpho position analysis](reports/morpho_leverage.md)

## 7. Which borrowing markets can finance the loop?

A complete scan of Ethereum Morpho's market-creation registry found five stUSDS collateral markets: three active markets below and two dormant USDC deployments with zero and two USDC of supply. This is exhaustive for the scanned Ethereum Morpho deployment; it is not a claim about every possible lending protocol or wrapper on every chain.

| Borrow asset | Supply | Debt | Available liquidity | Current borrow APY | Liquidation LTV |
|---|---:|---:|---:|---:|---:|
| USDC | 6.501m | 5.929m | **572,292** | **6.98%** | 86% |
| USDS | 1.001m | 919,308 | **82,123** | **7.16%** | 86% |
| USDT | 238,036 | 213,235 | **24,801** | **1.87%** | 86% |

The three cash pools are separate; their sum is not a single guaranteed USDC loan. There is no current capacity for $1m of additional aggregate borrowing from them. A larger gross position would require more equity or new lender liquidity, and would still face the DEX exit constraint.

**Borrowing has exceeded stUSDS supply yield in actual history.** USDS borrowing reached **26.62% versus 7.57% stUSDS supply** on February 10; USDT reached **22.14% versus 5.30%** on September 10. USDC recorded **17.56% versus 5.55%** on April 19. In hourly operating-history samples, the borrow rate exceeded supply yield approximately **18.6% of the time for USDC, 4.7% for USDS, and 9.3% for USDT**. These are historical sample frequencies, not future probabilities. The longest sampled negative marginal-spread episodes were approximately **104, 27 and 72 hours**, respectively.

The active USDS market began in January 2026, and active USDC/USDT markets in February 2026. Annual plots leave earlier borrowing observations blank.

![One-year Morpho borrowing rates versus stUSDS supply](figures/morpho_vs_stusds_1y.png)

[One-year borrowing liquidity plot](figures/morpho_liquidity_1y.png) · [Full financing analysis and market links](reports/morpho_leverage.md)

**Broader lending search:** no additional usable stUSDS-backed stablecoin borrowing venue was identified across the covered Aave, Spark, Euler, Fluid, Compound, Curve and Silo registries, including non-Ethereum networks. Independent contract checks cover five EVM chains through the local archive and private Alchemy connection. The genuine Ethereum Euler estUSDS wrapper is empty, and 1,810 successful permission reads across 905 Euler vaults found no borrowing allowance against it or direct stUSDS. Solana Kamino, Save/Solend and Jupiter registries likewise revealed no verified stUSDS candidate; USDS on Solana is a different asset. This is bounded coverage, with unindexed/legacy markets and the inaccessible Marginfi endpoint explicitly unresolved. [Full protocol and chain coverage](reports/lending_crosschain.md)

## 8. Could borrowing rise significantly above stUSDS supply again?

**Yes. Both historical observations and the deployed interest-rate model demonstrate this.** Morpho targets 90% utilization. New borrowing pushes the immediate rate up; sustained above-target utilization also raises the target rate over time. The stUSDS supply rate follows a different governance/keeper mechanism and can fall independently.

| Loan market and additional debt | Immediate borrow APY | Day-7 terminal APY if utilization stays fixed |
|---|---:|---:|
| USDC +50,000 | 8.21% | 10.00% |
| USDC +100,000 | 9.46% | 12.47% |
| USDC +250,000 | 13.29% | **22.43%** |
| USDC +500,000 | **19.97%** | **53.25%** |
| USDS +25,000 | 10.82% | **16.78%** |
| USDS +50,000 | **14.61%** | **29.89%** |
| USDT +10,000 | 4.05% | 5.87% |
| USDT +20,000 | 6.52% | **14.55%** |

The day-7 column is a conditional **end-rate sensitivity**, not the average cost over seven days and not a forecast. Deposits, repayments, interest-driven utilization changes and other trades alter the outcome. The complete 30-day sensitivities include extreme rate escalation at nearly exhausted markets; that behavior is the model's incentive to attract supply or force deleveraging, not a plausible assumption of indefinitely unchanged behavior. [AdaptiveCurveIRM source](https://github.com/morpho-org/morpho-blue-irm/blob/main/src/adaptive-curve-irm/AdaptiveCurveIrm.sol)

![Borrow size and rate-adaptation scenarios](figures/strategy_borrow_risk.png)

For a consistent carry calculation, use log rates `rs = ln(1 + supply APY)` and `rb = ln(1 + borrow APY)`. Initial carry is approximately `assets × rs − debt × rb`. Borrowing above the supply rate hurts the marginal benefit of leverage; total carry becomes negative when `rb > rs / LTV`. At 75% LTV, the total-carry break-even borrow APY is **18.52%** if stUSDS supplies 13.59%, but only **9.44%** if its supply rate falls to 7%, or **6.72%** if it falls to 5%.

**Concrete size example:** 100,000 USDC of equity targeted to 75% oracle LTV requires approximately **300,962 USDC of borrowing** and **400,962 USDC of total secondary acquisition**. Its average entry discount is only **6.48 basis points**. The immediate borrow APY becomes **14.62%**. At a constant 13.59% supply rate, initial annualized carry is approximately **10.1% of starting equity**, before convergence, fees, slippage and losses. If that post-trade utilization persisted for seven days, the terminal borrow APY would be about **26.94%**; applying that rate to the initial asset/debt balances gives annualized carry of about **−20.7% of starting equity**. Those are instantaneous rate sensitivities, not accrued seven-day positions or realized one-year returns. At 250,000 equity and the same target LTV, approximately **748,000 USDC of debt** would be needed, exceeding current USDC-market cash.

[Exact entry/LTV scenarios](data/processed/strategy_positions.csv) · [Supply-reset and funding sensitivities](data/processed/strategy_carry_sensitivity.csv) · [Conditional return scenarios](data/processed/strategy_return_sensitivities.csv)

## 9. One-year DEX prices, TVL and actual discount capacity

The principal market today is [Curve USDS/stUSDS](https://www.curve.finance/dex/ethereum/pools/0x2C7C98A3b1582D83c43987202aEFf638312478aE). A second Curve pool pairs stUSDS with a different yield-bearing stablecoin, sUSDS. This is a counterasset in that venue, not a change to the strategy's stUSDS target. The second pool is currently negligible, but was historically important: its marked TVL peaked around **63.89m USDS**, while the current principal pool peaked around **40.12m**. Their current values are approximately **223 USDS** and **1.989m USDS**, respectively. Both annual pool histories are included; marking yield-bearing assets at NAV is explicitly distinguished from realizable cash.

**Curve is not the only place stUSDS can be sold.** Ten discovered Uniswap v4 pools and some limit orders exist, but no comparably deep exit near NAV was verified. Fresh Kyber 10k and 100k sell routes use Curve entirely. A million-NAV sale additionally uses v4 and limit orders yet returns only **499,788 USDC**; the non-Curve branches receive approximately 331,899 of NAV and return only 24,632 USDC. CoW provides an unverified 100k quote with an undisclosed route; 1inch remains unverified because unauthenticated access failed. Velora's million-NAV response contains a route amount but rejects it with HTTP 400 for excessive impact. The second Curve pool holds only **20.04 USDS of counterasset value**. [Refreshed exit venues and route evidence](reports/stusds_exit_venues.md)

The pools were deployed on **November 28 and 29, 2025**. Earlier dates in the one-year window have no pool prices or TVL; they are not invented or filled with zero prices. Their combined simultaneous TVL peaked at **99.511m USDS on December 23, 2025**, versus **1.989338m** now, a decline of approximately **98%** from that peak. This annual contraction is distinct from the more recent primary-withdrawal crunch.

The annual price-reference chart selects the higher-TVL of the two pools at each hour, requiring at least 100,000 USDS of marked TVL, to avoid treating dust-pool quotes as a useful market reference. It uses 1-USDS-equivalent buys and 1-stUSDS sells; the sized execution table below is the relevant check for actual trade amounts. The other pool's counterasset is normalized to USDS using its on-chain vault conversion. The series consists of archived quote observations, not fabricated OHLC candles or a claim that trades occurred every hour. Both pools' unfiltered data are retained.

![One-year stUSDS DEX exchange rates, discounts, reserves and TVL](figures/dex_history_1y.png)

At the final block, the main pool's USDS reserve is only **480,692**, despite **1.989m** of total assets at NAV. Independent same-state quotes show:

| Amount spent buying / NAV amount sold | Buy discount to NAV | Sell proceeds, USDS | Sell discount to NAV |
|---:|---:|---:|---:|
| 10,000 | **0.247%** | 9,948 | 0.519% |
| 50,000 | **0.217%** | 49,719 | 0.562% |
| 100,000 | **0.185%** | 99,371 | 0.629% |
| 250,000 | **0.115%** | 247,540 | 0.984% |
| 500,000 | **0.038%** | 457,705 | 8.459% |
| 1,000,000 | **−0.090%**, a premium | 478,248 | 52.175% |
| 2,000,000 | −32.874%, a premium | 479,269 | 76.037% |
| 5,000,000 | −231.958%, a premium | 479,329 | 90.413% |

Pool fees and price impact are included; gas, MEV and subsequent state changes are excluded. These are **independent entry and exit quotes**, not an immediate round-trip simulation. A purchase adds stablecoins to the pool, but other sales or LP withdrawals can remove them before the investor exits. Splitting a purchase into repeated clips does not eliminate cumulative price impact unless other participants replenish liquidity.

A 20-bp average entry discount is available only up to about **75,589 USDS**; a 10-bp discount up to about **289,679 USDS**. Finer same-block quote scans place the maximum total potential NAV uplift near **286,000 USDS of cumulative Curve buying**, at approximately **290 USDS** before costs and credit risk. The earlier one-USDS finite-difference estimate of 284,905 USDS falls on the same flat peak, with less than one cent difference in uplift. Neither a 30-bp nor a 50-bp average discount is available even at tiny size at this snapshot.

**286k maximizes total potential uplift, not percentage discount or risk-adjusted return.** Smaller buys receive better percentage discounts. At the refreshed 03:15:35 block, 200k yields **270.25 USDS** of potential uplift; 250k yields **286.71 USDS**, already **98.86%** of the maximum. Increasing 250k to about 286k only adds **3.30 USDS** of potential benefit. The expanded table covers 1k through 5m, with dense scans between quoted sizes. A million-dollar Kyber purchase allocates **71.3962% to direct minting at NAV**, preserving roughly the same finite discount benefit while increasing the credit exposure. [29-size ladder and ten aggregator routes](reports/followup_sizing_and_redemption.md)

**The buy/sell discount gap is not a single fee percentage.** This pool's base fee is **0.10%**, but its current marginal dynamic fee is **0.12716% each way**. At 10k notional, the actual fee is **0.12649% buying** and **0.12783% selling**. Charging on output raises the buy price and lowers the sell price, contributing roughly two fees to the spread. The 10k discounts of **0.24695% buying** and **0.51862% selling** differ by **0.27167 percentage point**: about 0.25351 from the two fees and 0.01816 from price impact. At 1m, the sell fee is only **0.19755%** of gross output; most of the **52.18% sell discount** is price impact. All 40 fee decompositions exactly match deployed quotes. [Fee table, formulas and plot](reports/curve_fees_and_spread.md)

![Finer trade size versus percentage discount and total NAV uplift](figures/dex_fine_sizing.png)

![Current size-dependent DEX execution](figures/dex_depth.png)

[Separate annual price plots for each venue](figures/dex_venues_1y.png) · [Full venue, quote and annual-history analysis](reports/dex_execution.md) · [Main-pool quotes and both TVLs](data/processed/dex_hourly_1y.csv) · [Second-pool annual quotes](data/processed/dex_secondary_hourly_1y.csv) · [Plotted annual reference](data/processed/dex_two_pool_reference_1y.csv) · [Capacity calculation](data/processed/dex_capacity.json)

## 10. Aggregators, CEX coverage and execution approach

For small purchases, both **KyberSwap and Velora** route through **USDC → LitePSM → USDS → Curve → stUSDS**. Kyber's saved net-output quotes were slightly better in the observed comparison; the saved Velora response applied a 0.01% partner fee, and the comparison uses its output after that fee. For large purchases, Kyber splits the route between discounted Curve inventory and direct stUSDS minting at NAV: a 1m USDC quote has only about **0.029% blended discount**, and 5m approximately **0.0058%**. This is essentially the same finite 290-USDS advantage spread over a much larger investment. A route that buys only through Curve can pay severe premiums at million-dollar size.

No direct stUSDS spot instrument was verified on the public Coinbase, Kraken, OKX, Bitget or Gate instrument APIs. Binance and Bybit access was blocked, so their coverage is unverified. There is no verified centralized-exchange **stUSDS** price in this dataset; the separate CEX order-book study values the underlying **SKY** collateral. Tiny or exceptionally high-fee on-chain pools are also unsuitable as normal-price benchmarks. For this trade, the meaningful comparison is **sized executable bid/ask versus contemporaneous contract NAV**, with stablecoin conversion basis included.

If proceeding after accepting the credit exposure:

1. Set a **total gross acquisition budget**, a minimum NAV discount, and an equity/debt limit. Do not apply today's small-size discount to every loop.
2. Refresh direct Curve and aggregator quotes, inspect any direct-mint portion, and compare net shares after all fees. At present, secondary-only discounted purchases are naturally in the tens-of-thousands to low-hundreds-of-thousands range.
3. Check the chosen Morpho market's cash and **post-borrow** rate, plus a stressed rate and a lower stUSDS supply rate. A conservative LTV does not prevent funding costs from rising.
4. Simulate the complete intended transaction or loop sequence before signing, with a minimum-share output tied to current NAV, fresh borrowing limits and gas. Selected historical single-market callback entries and April repayment routes pass full read-only execution probes; a current production transaction and every historical cross-market portfolio remain outside those proofs. No funds were traded. [Execution evidence](reports/backtest_execution_scope.md)
5. Define an exit funded by external stablecoins as well as collateral sales. Repayment liquidity matters because redeeming the collateral may be unavailable and a large DEX exit may destroy the trade's economics.

For stablecoin input `Q`, NAV `N` and minimum discount `d`, a basic quote guard is `minimum stUSDS = Q / (N × (1 − d))`, adjusted for the actual stablecoin conversion and fees. At a 50,000-USDS buy, the current 21.70-bp discount leaves only about **1.70 bp** above a 20-bp minimum. Loose slippage tolerance can consume the intended edge.

## 11. What would change the decision over the next few days?

The November keeper changes provide a plausible channel for higher rates to attract deposits or induce repayment, but the observation window has not yet shown material borrower deleveraging. Higher rates do not guarantee either response. The [governance keeper discussion](https://forum.skyeco.com/t/stusds-keeper-meta-parameters-configuration/28284) and the on-chain activation are documented in the credit report.

Conditions supporting narrower discounts would include persistent net deposits into stUSDS, meaningful SKY borrower repayments, stable withdrawal capacity above the intended exit size, replenishment of Curve's stablecoin side, and additional Morpho lender supply. Conditions supporting wider discounts include continued withdrawals, declining SKY price or sale depth, a NAV cut, concentrated-holder selling, pool LP withdrawals, or rising Morpho rates forcing loopers to unwind. A NAV-based Morpho oracle can delay liquidation recognition of a market discount; it cannot eliminate these economic pressures.

The 10,000-USDS entry discount briefly reached approximately **2.18%** on November 14 and contracted sharply within hours. That demonstrates episodic dislocation, not a reliable forecast that today's 0.25% will widen or disappear. With only a finite small convergence gain currently available, I would wait for either **better executable entry compensation** or **clearer, sustained primary and secondary exit liquidity**, while separately resolving comfort with the concentrated, discretionary SKY credit structure. There is no maturity date or mechanism promising a particular convergence day.

## 12. Data quality, scope and reproducibility

- The one-year grid contains **8,761 hourly points**. Historical statistics use the user's local Ethereum archive, with block numbers, timestamps and hashes retained. The additional current lending checks on Base, Arbitrum, Optimism and Gnosis use the private Alchemy connection. CEX order books and public protocol registries carry separate capture timestamps.
- Morpho historical debt is virtually accrued through read-only Multicall before pricing the current rate. Stored debt alone would be stale. The integer rate model matched the deployed contract in 15 independent checks. Borrower inventories reconcile contract debt shares; SKY collateral and normalized debt reconcile the Vat; monthly cash changes reconcile event flows.
- Exact withdrawal-duration claims use the block-level method above. Ordinary rate/TVL maxima remain **hourly sampled maxima**, and negative-carry durations remain sampled estimates. Public API discovery and aggregator quotes have separate timestamps and may contain stale route components.
- All prices are conditional quotes or accounting references. Actual trades require current simulation, balances, allowances, minimum outputs, gas and execution. No trades, token approvals or signed transactions were submitted.
- The scripts, raw evidence, CSVs, PNGs and SVGs are included. The repo stores no private RPC keys. Upstream code retains source manifests and license notices.

See [README](README.md) for the run order and [validation results](data/validation.json). Detailed reports: [Sky credit](reports/sky_credit.md), [Morpho financing](reports/morpho_leverage.md), [DEX execution](reports/dex_execution.md), and [PSM plus SKY sale depth](reports/psm_and_collateral_depth.md).

Additional studies: [SKY valuation and liquidations](reports/sky_market_value.md), [rate-setting mechanism](reports/sky_rate_mechanism.md), [redemption and finer sizing](reports/followup_sizing_and_redemption.md), [Curve fees](reports/curve_fees_and_spread.md), [SKY CEX depth](reports/sky_cex_depth.md), [other lending protocols and chains](reports/lending_crosschain.md), [alternative stUSDS exits](reports/stusds_exit_venues.md), and [the complete episode backtest](reports/episode_backtest.md).

## 13. What did the historical liquidity-crunch trade actually offer?

The [complete backtest](reports/episode_backtest.md) tests every under-100k period using historical on-chain quotes after Curve fees, the actual NAV path, borrowing with its effect on interest rates, stablecoin conversion costs and estimated gas. It chooses the first block with enough primary capacity to redeem the entire purchased position. All 107 periods are tabulated; 19 precede both covered Curve pools.

Only three periods offered more than 100 USDS of entry NAV uplift: two overlapping April 19 entries and the still-open November episode. The largest April entry spent approximately **1.021m USDS**, with a qualifying exit about **84 minutes** later. Financing cash and intervening flows limited the viable replay to about **244k USDS of borrowing**, far below a theoretical seven-times loop. Exact net profit, equity, period return and mechanical APY are in the linked result table. The April entries overlap and cannot be added as independent sequential profits.

The full-block November search found a brief **3.926% small-quote discount** at **2026-11-14 19:07:11 UTC**. At that state, the dollar-uplift-maximizing purchase was approximately **667,431 USDS**, with **4,294 USDS** of entry uplift after Curve fees and a sized average discount of **0.6393%**. Its entire position still could not be redeemed at the fixed cutoff. It therefore has **no realized return or APY** in this backtest. This is a past best-state opportunity, not the approximately 290-USDS advantage available at the later current snapshot.

The report distinguishes the maximum loan available at entry from debt compatible with the historical cash-flow and liquidation path. A later external-flow failure does not force our borrower to repay, but it makes the unchanged historical rate path impossible; no fabricated realized APY is assigned after that divergence. Funding combinations are compared after entry gas, including an unleveraged alternative. At a fixed optimal gross purchase, borrowing usually lowers absolute dollar profit even when it raises the return on equity.

![Historical episode profit attribution and leverage](figures/backtest_profit_and_leverage.png)
