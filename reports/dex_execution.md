# stUSDS secondary-market liquidity and execution

The visible discount is substantially smaller for a buyer than for a seller. At Ethereum finalized block **26,424,638, 2026-11-16 02:37:11 UTC**, buying 10,000 USDS of stUSDS on the principal Curve pool gives a **0.24694% discount** to the contract's NAV. Selling stUSDS worth 10,000 USDS at NAV incurs a **0.51861% discount**. The proposed 0.5% entry discount is therefore not available at this snapshot. A price quoted for selling stUSDS cannot be used as the price at which the strategy buys it.

All core results below come from the local Ethereum archive. The full observation window is **2025-11-16 02:37:11 through 2026-11-16 02:37:11 UTC**, comprising **8,761 hourly observations** of NAV and each deployed Curve pool. A **721-observation 30-day drilldown**, beginning 2026-10-17, also includes actual swap logs. The unit of account is USDS. A dollar interpretation requires USDS/USDC/USD basis assumptions; the core NAV-discount calculation does not assume a USD price feed.

**Reference market and usable liquidity.** [Curve's pool API](https://api.curve.finance/v1/getPools/all/ethereum), two independent pool directories, and the actual routes returned by KyberSwap and Velora identify the [USDS/stUSDS StableSwap NG pool](https://www.curve.finance/dex/ethereum/pools/0x2C7C98A3b1582D83c43987202aEFf638312478aE) as the dominant practical market. Contract address: `0x2c7c98a3b1582d83c43987202aeff638312478ae`. The [verified pool contract](https://etherscan.io/address/0x2c7c98a3b1582d83c43987202aeff638312478ae#code) exposes the balances and `get_dy` used here.

| Pinned-block measure | Value |
|---|---:|
| stUSDS contract NAV | 1.08541946765 USDS/stUSDS |
| Principal Curve pool USDS cash | 480,691.64 USDS |
| Principal Curve pool stUSDS balance | 1,389,714.65 stUSDS |
| Principal Curve pool assets marked at NAV | 1,989,114.98 USDS |
| Cash fraction of assets marked at NAV | 24.17% |
| Base pool fee | 10 basis points |
| Off-peg fee multiplier | 5× |
| Amplification parameter | 500 |
| Other Curve stUSDS pool assets marked at NAV | 223.29 USDS |

The other Curve pool pairs stUSDS with sUSDS (`0xb0cefac820228827a3f40deedbca88d5de44bca9`) and is economically negligible **today**, but it held more than 63 million USDS of assets in December 2025 and is included in the full-year analysis below. sUSDS here is only that pool's counterasset; the proposed position remains stUSDS. Both balances and both ERC4626 NAVs were read on-chain. Uniswap v4 pools also exist, but the discovered stablecoin pools have fees of 83%–99.9996% or no active liquidity at the snapshot. These fee values were checked on-chain through the [official Uniswap StateView deployment](https://developers.uniswap.org/docs/protocols/v4/deployments), not inferred only from pool names. An ETH-paired 0.3% pool had no active liquidity. They do not provide a useful normal-price reference. The high-fee pools can still appear in an aggregator's desperate large-exit route; that is not evidence of deep liquidity near NAV.

**Independent Curve quote ladder.** Each row is quoted against the same initial pool state. Buy sizes are USDS spent; sell sizes are the NAV value of the stUSDS submitted. Positive discount means price below NAV; negative discount means a premium. Outputs include pool fees and price impact and exclude gas, MEV, and subsequent state changes.

| Notional, USDS | Buy discount to NAV | Sell proceeds, USDS | Sell discount to NAV |
|---:|---:|---:|---:|
| 10,000 | 0.24694% | 9,948.14 | 0.51861% |
| 25,000 | 0.23516% | 24,866.45 | 0.53420% |
| 50,000 | 0.21696% | 49,718.80 | 0.56241% |
| 100,000 | 0.18516% | 99,371.03 | 0.62897% |
| 250,000 | 0.11455% | 247,539.51 | 0.98420% |
| 500,000 | 0.03823% | 457,704.86 | 8.45903% |
| 1,000,000 | −0.09017% | 478,248.37 | 52.17516% |
| 2,000,000 | −32.87446% | 479,269.17 | 76.03654% |
| 5,000,000 | −231.95829% | 479,328.68 | 90.41343% |

The extreme large-size calls return quotes rather than reverting. Their economic quality is unacceptable for a convergence trade. Pool TVL is not cash exit capacity. These rows **are not a buy-then-sell simulation**: a purchase itself adds USDS to the pool, while LP withdrawals or other holders' sales can subsequently remove it. The table measures exit capacity for existing holders at the specified original state.

**How much discounted inventory can actually be bought?** Bisection of cumulative `get_dy(0,1,amount)` gives the following limits. Independent small quotes must not be added together: doing so would reuse the same inventory and overstate the discount.

| Required average entry discount | Maximum USDS input at this snapshot |
|---|---:|
| 50 bp | Unavailable, even for 1 USDS |
| 30 bp | Unavailable, even for 1 USDS |
| 20 bp | 75,589 |
| 10 bp | 289,679 |
| Any positive discount | Less than 659,288 |

The **marginal** discount reaches zero much earlier, at approximately **284,905 USDS of cumulative purchases**. At that size, the maximum difference between received shares marked at NAV and the USDS paid is only **290 USDS before gas and all credit/liquidity risk**. Above that amount, the next unit is cheaper to mint directly at NAV, even while the earlier discounted units keep the average purchase price below NAV. This is a small finite inventory opportunity, not a scalable 0.5% uplift on several million dollars. NAV convergence is conditional on the ability to redeem or sell later at the assumed rate; the 290 USDS is not an immediately realizable risk-free profit.

**Aggregator comparison.** Read-only API quotes were fetched on 2026-11-16 at approximately 02:56–02:59 UTC, after the finalized research snapshot. Each quote saves its retrieval time, a numbered-block NAV, route details, amounts, and provider response. These are live indicative quotes and **have not been validated by full transaction simulation**. Quotes should be refreshed before any actual execution. [Kyber's documented route API](https://docs.kyberswap.com/developer-guide/aggregator-api/how-to-guides/execute-a-swap-with-the-aggregator-api) is a quote service; it does not create additional pool liquidity.

| USDC buy size | Kyber blended discount | Velora blended discount | Main distinction |
|---:|---:|---:|---|
| 10,000 | 0.24695% | 0.23697% | Both use LitePSM → USDS → Curve |
| 50,000 | 0.21697% | 0.20699% | Same core liquidity |
| 100,000 | 0.18517% | 0.17518% | Same core liquidity |
| 250,000 | 0.11456% | 0.10456% | Same core liquidity |
| 500,000 | 0.05798% | 0.02823% | Kyber splits Curve purchase and direct mint |
| 1,000,000 | 0.02900% | −0.10018% | Kyber mostly mints at NAV |
| 2,000,000 | 0.01451% | −32.88715% | Curve-only oversizing exhausts useful inventory |
| 5,000,000 | 0.00581% | −231.92550% | Kyber mints about 4.72m USDS at NAV |

The aggregator discount uses USDC and USDS at par, consistent with the quoted zero-toll LitePSM hop. Any change in PSM fees/capacity or the USDC/USDS basis changes the result. Velora's saved `destAmountAfterFee`, rather than the larger headline `destAmount`, is used: the response applied a 0.01% partner fee. Gas estimates are saved separately and are not included in the table.

Kyber routes only roughly 280,000–286,000 USDS of its million-dollar purchases through the discounted Curve pool, then deposits the rest into stUSDS. At the fixed research block, stUSDS `maxDeposit` is **56.255 million USDS**, against a **218 million USDS cap** and **161.745 million USDS total assets**, so this mint route is consistent with contract capacity. It is a supply of fresh capital at NAV, not a purchase of pre-existing discounted shares. The new deposit can make liquidity available to incumbent holders; it must not be modelled as an arbitrage uplift on the entire purchase.

Kyber's large sell quotes eventually seek high-fee Uniswap v4 pools and limit orders. Its indicative output for one million USDS of stUSDS NAV was about 499,804 USDC. Velora's response embeds approximately 478,200 USDC of route output but returns HTTP 400 with `ESTIMATED_LOSS_GREATER_THAN_MAX_IMPACT`; this is diagnostic route information, not an accepted quote. Its 2m and 5m sell responses are also rejected. For a five-million sale, Kyber output remained only about 517,211 USDC. Slightly higher emergency proceeds do not make these routes attractive. Some API route components reference older pool-update blocks, and limit-order availability is not guaranteed. Initial Kyber HTTP 429 responses were preserved and retried successfully; they were rate limits, not proof that no liquidity existed. [Later exit-venue check](stusds_exit_venues.md)

**One year of exchange rates and TVL.** The contract's NAV increased from **1.00585348 to 1.08541947 USDS/stUSDS**, a **7.9103% realized one-year increase**. Every measured hourly NAV step was positive; that observation does not make the contract's loss-bearing exchange rate permanently monotonic.

The currently small sUSDS/stUSDS pool was the larger venue for much of its first month. Its bytecode first appears at block **23,899,524, 2025-11-28 20:22:23 UTC**. The USDS/stUSDS pool first appears at block **23,906,029, 2025-11-29 18:11:47 UTC**. Both creation boundaries were checked with `eth_getCode` immediately before and at creation. The dataset has 8,455 hourly observations after the former pool's deployment and 8,433 after the latter's. Earlier pool TVL and exchange rates are explicitly missing, not zero, while the NAV series covers the entire year.

| Historical liquidity measure | Observation |
|---|---:|
| USDS/stUSDS pool peak assets at NAV | 40.119m USDS, Dec 31 2025 01:37 UTC |
| sUSDS/stUSDS pool peak assets at NAV | 63.892m USDS, Dec 23 2025 08:37 UTC |
| Combined simultaneous peak assets at NAV | 99.511m USDS, Dec 23 2025 03:37 UTC |
| Latest combined assets at NAV | 1.989338m USDS |
| Decline from combined peak | 98.00% |
| USDS/stUSDS peak USDS cash | 23.273m USDS, Jan 13 2026 11:37 UTC |
| Latest USDS/stUSDS cash | 0.480692m USDS |

The two individual peaks occurred at different times and must not be added. TVL includes the stUSDS inventory: even the 63.9m pool held only a much smaller amount on its counterasset side. This is a long decline in secondary-market depth, beyond the most recent withdrawal squeeze. It supports conservative exit sizing; it does not by itself prove insolvency of the underlying SKY loans.

| Observation (last hourly sample of period) | USDS/stUSDS TVL | sUSDS/stUSDS TVL | USDS cash in principal pool |
|---|---:|---:|---:|
| Nov 2025 | 10.520m | 49.452m | 5.701m |
| Dec 2025 | 13.212m | 5.225m | 7.593m |
| Jan 2026 | 11.296m | 0.0373m | 6.964m |
| Mar 2026 | 7.014m | 215 USDS | 3.903m |
| Jun 2026 | 6.393m | 218 USDS | 2.977m |
| Sep 2026 | 2.979m | 222 USDS | 1.806m |
| Oct 2026 | 2.257m | 223 USDS | 1.102m |
| Nov 16 2026 snapshot | 1.989m | 223 USDS | 0.481m |

The annual reference-price plot chooses the **larger of the two measured pools at each hour, with a 100,000-USDS minimum TVL**, then displays its fee-inclusive one-USDS-equivalent buy and one-stUSDS sell quotes. This explicit rule prevents a one-dollar quote from today's 223-USDS pool being mistaken for a representative market price. The sUSDS counterasset is converted to USDS value using its on-chain ERC4626 NAV at the same block; an actual deposit/redemption transaction is not simulated. Both pools' unfiltered quotes and TVLs remain in CSV. The largest reference-price buy discount observed hourly was **2.3012% on November 14 2026 at 21:37 UTC**; the 10,000-USDS size available at that hour had a smaller 2.1827% entry discount.

![One year of exchange rates and DEX TVL](../figures/dex_history_1y.png)

The companion view below shows each venue's unfiltered price series separately. Gray periods identify a pool below the reference-liquidity floor or not yet deployed. This makes clear why an attractive tiny quote from the depleted secondary pool is not a scalable exit price.

![Separate one-year quotes for both Curve venues](../figures/dex_venues_1y.png)

This is a two-Curve-pool historical panel, not a universal index of every AMM. The official Curve factory API identified both pools, including the now-empty historical major venue. Thirty-six additional current on-chain factory checks found no Uniswap v2, Sushi v2, or common-fee Uniswap v3 pools for stUSDS against USDS, USDC, USDT, DAI, WETH, or sUSDS. The relevant factory mappings persist after liquidity withdrawal, so this is useful negative discovery evidence for those specific pairs. It does not cover every fee tier, every AMM factory, or every possible counterasset. High-fee v4 pools are documented separately and excluded from the price reference. The annual CSV also preserves the very poor large quotes during thin initial funding: for example, the first hourly principal-pool sample contained only about 100 USDS of total assets, so a 10,000-USDS purchase was not a sensible marginal price observation.

**One month of actual history.**

| Measure | Oct 17 snapshot | Nov 16 snapshot | Change |
|---|---:|---:|---:|
| Contract NAV, USDS/stUSDS | 1.07903872 | 1.08541947 | +0.59134% |
| Curve cash, USDS | 1,273,743 | 480,692 | −62.26% |
| Curve stUSDS inventory | 1,077,523 | 1,389,715 | +28.97% |
| Curve pool value at NAV, USDS | 2,436,433 | 1,989,115 | −18.36% |
| 10,000-USDS entry discount | −0.12025% | +0.24694% | Increased |

There were **121 actual pool swaps**, totalling **4.223 million USDS** in stable-side volume: 1.752 million of stUSDS buys and 2.471 million of stUSDS sells. Swaps alone removed a net **719,625 USDS** of cash. The cash balance fell by 793,051 USDS; the remaining difference includes liquidity changes and fee accounting, which is not attributed to swaps. The concentrated trading on November 11–15 supports an actual rush to secondary liquidity rather than a stale screen price alone.

The worst **hourly observed** 10,000-USDS entry discount was **2.18269% at 2026-11-14 21:37:11 UTC**, when pool cash was just **194,334 USDS**. At that observation a 10,000-stUSDS sale had a 2.85034% discount. The entry discount contracted to about 0.029% later that evening and widened again. Hourly sampling is not a claim to capture the intrahour maximum or every trading opportunity. The data does not establish a monotonic path back to NAV or a forecast of the next day's discount.

![On-chain price and cash history](../figures/dex_history.png)

![Current size-dependent execution](../figures/dex_depth.png)

**CEX checks and price aggregation.** Public spot-instrument APIs returned no stUSDS instruments on [Coinbase](https://api.exchange.coinbase.com/products), [Kraken](https://api.kraken.com/0/public/AssetPairs), [OKX](https://www.okx.com/api/v5/public/instruments?instType=SPOT), [Bitget](https://api.bitget.com/api/v2/spot/public/symbols), or [Gate](https://api.gateio.ws/api/v4/spot/currency_pairs). Binance returned HTTP 451 and Bybit HTTP 403, so their coverage remains unverified. CoinGecko's contract endpoint returned 404. These searches do not prove that every CEX/OTC venue in the world lacks a listing. There is **no verified CEX price in this dataset**, and no invented multi-venue consolidated price. The appropriate comparison is the actual dominant-pool bid/ask at the intended size versus contemporaneous on-chain NAV, not a weighted average of stale and extremely high-fee pools. A wallet or exchange-branded DEX interface offering a swap is not a centralized order-book listing.

**Execution implications.** For small purchases, compare a direct LitePSM-plus-Curve route with fresh Kyber and Velora quotes, including every fee and minimum output. Require a discount guard against the contemporaneous NAV; for stable input `Q`, NAV `N`, and required discount `d`, minimum stUSDS output is `Q / (N × (1 − d))`, adjusted for the USDC/USDS conversion and all fees. A 50,000-USDS buy has only about 1.70 basis points of room above a 20-bp minimum discount at this snapshot. A loose slippage setting can consume the whole intended advantage.

Repeated clips do not avoid cumulative price impact unless other participants replenish the pool. Use a cumulative size budget and refresh quotes after every actual fill. Do not sum the original-state quote ladder or model a constant 0.5% discount across recursive loops. For large deployment, separate the discounted secondary purchase from at-NAV new issuance and treat most expected returns as credit/carry exposure. Pair these results with the [underlying credit analysis](sky_credit.md) and the Morpho borrowing results before sizing leverage. The DEX history alone cannot distinguish temporary illiquidity from an eventual credit loss.

**Reproduction and evidence.** From the repository root, use the environment in `requirements.txt` and run `scripts/dex_discover.py`, `scripts/dex_collect.py`, `scripts/dex_events.py`, `scripts/dex_capacity.py`, `scripts/dex_aggregators.py`, `scripts/dex_v4.py`, `scripts/dex_factories.py`, and `scripts/dex_plots.py`. For the annual panel, run `scripts/dex_year.py`, `scripts/dex_year_secondary.py`, then `scripts/dex_plot_year.py`. `data/snapshot.json` and `data/blocks.csv` determine the 30-day window; `data/snapshot_1y.json` and `data/blocks_1y.csv` supply the 365-day window with the same endpoint. Historical and ladder outputs are in `data/processed/dex_*.csv`; full RPC results, exact event filters/logs, provider responses, fee checks, and bisection inputs/outputs are retained under `data/raw/dex_*` (yearly RPC evidence is gzip-compressed JSON Lines). The year/30-day overlap was compared and agrees to numerical precision. Re-running public APIs changes the live discovery/aggregator evidence, while fixed-block archive calls remain reproducible. Pool quote semantics are documented in [Curve's primary contract source](https://github.com/curvefi/stableswap-ng/blob/main/contracts/main/CurveStableSwapNG.vy); the NAV reference is the [stUSDS contract](https://etherscan.io/address/0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9#code).
