# Alternatives for selling stUSDS

**Curve is not literally the only venue. It remains the dominant verified source of meaningful exit liquidity near NAV in this Ethereum search.** Uniswap v4 pools and limit orders exist, and CoW, KyberSwap and Velora provide alternative execution interfaces. An aggregator or solver service does not itself establish a separate pool of liquidity.

This refresh concerns canonical Ethereum stUSDS, `0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9`. Contract reads share finalized block **26,424,958**, **2026-11-16 03:41:11 UTC**, hash `0xdd63daeb2926b7e75c97b43f17b4717f8b71abd11cf8f88417cc075a33704b34`. Public quotes were retrieved around **03:59–04:00 UTC** and use separately saved numbered-block NAV observations. They are not transactions simulated against that finalized snapshot.

## What exists

| Venue or interface | Refreshed evidence | Implication |
|---|---|---|
| [Curve USDS/stUSDS](https://www.curve.finance/dex/ethereum/pools/0x2C7C98A3b1582D83c43987202aEFf638312478aE) | 480,691.64 USDS cash; 1.989m USDS total assets marked at NAV | The principal observed exit market; cash depth is much smaller than TVL. |
| [Other Curve pool](https://www.curve.finance/dex/ethereum/pools/0xB0CEfaC820228827A3F40dEedBcA88D5De44bCa9) | 223.29 USDS total NAV, of which only 20.04 USDS is counterasset value | Economically negligible for the requested sizes. Its counterasset is sUSDS; the asset being sold remains stUSDS. |
| Uniswap v4 | Ten previously discovered pool IDs still exist; on-chain LP fees range from 83% to 99.9996% among the high-fee pools; the ETH 0.3% pool has zero current active liquidity | Alternative pools exist, but observed large-exit routes using them offer severely discounted proceeds. |
| KyberSwap | Live quotes route small sales entirely through the principal Curve pool and LitePSM; a large sale additionally uses v4 and limit orders | Useful routing service; the small-sale quotes do not add separate stUSDS liquidity. |
| Velora | The million-USDS-NAV query embeds a Curve→LitePSM route but returns HTTP 400 with `ESTIMATED_LOSS_GREATER_THAN_MAX_IMPACT` | Its returned amount is diagnostic route information, not an accepted executable quote. |
| CoW Protocol | Public fast quote available for a 100k-USDS-NAV sale, with `verified=false` and no order ID | Another interface worth comparing, but this response does not expose or establish an independent liquidity source. |
| 1inch | Unauthenticated quote request returned HTTP 402 without a quote | Coverage remains unverified. This is an access result, not evidence that 1inch cannot route stUSDS. |

The v4 fee values are LP fees read from the [official StateView](https://developers.uniswap.org/docs/protocols/v4/deployments), in millionths. They are not inferred from promotional pool names. Protocol fees are recorded separately; a fee percentage alone is not a complete execution-price calculation. Similarly, `getLiquidity()==0` means zero liquidity at the current tick, not proof that no liquidity exists at other ticks. The route evidence below is the practical check on the alternatives' economic quality. [Uniswap explains fee units and configurable v4 fees](https://developers.uniswap.org/docs/get-started/concepts/fees).

## Live sell quotes

Sizes are the USDS NAV of the input stUSDS. USDC proceeds are compared with USDS NAV assuming USDC/USDS parity. Pool fees and impact are in the provider amounts; gas and other fee conventions differ by provider. Each row is an independent quote, not a round trip or additive capacity estimate.

| Input NAV | Provider | Indicative USDC proceeds | Discount to NAV | Observed routing/status |
|---:|---|---:|---:|---|
| 10,000 | KyberSwap | 9,948.14 | 0.51863% | 100% Curve→LitePSM |
| 100,000 | KyberSwap | 99,371.01 | 0.62899% | 100% Curve→LitePSM |
| 100,000 | CoW | 99,351.03 | 0.64897% | Unverified fast solver quote; route undisclosed |
| 1,000,000 | KyberSwap | 499,787.63 | 50.02124% | Curve, v4 and limit orders |
| 1,000,000 | Velora | 478,200.49 | 52.17995% | HTTP 400 impact rejection; embedded route only |

For context, direct Curve calls at the finalized snapshot returned **9,948.14**, **99,371.02**, and **478,248.32 USDS** for the same 10k, 100k, and 1m NAV sale sizes. These direct numbers have a different state timestamp and no aggregator partner fee, so the tiny differences should not be presented as a controlled provider-performance contest.

The million-NAV Kyber quote makes the distinction especially clear:

| First stUSDS venue in each route branch | Share of input | Final USDC proceeds |
|---|---:|---:|
| Principal Curve pool | 66.8101% | 475,155.18 |
| Uniswap v4, pool `0xc857…330f7` | 20.0483% | 12,464.79 |
| Kyber limit orders | 10.8660% | 9,972.12 |
| Uniswap v4, pool `0x78c5…afde9` | 2.2756% | 2,195.53 |

Thus roughly **331,899 USDS of NAV** assigned to non-Curve branches produces only **24,632 USDC** in this quote. These alternatives improve emergency proceeds slightly; they do not supply million-dollar liquidity near NAV. The two v4 branches reference provider pool-update blocks **26,348,530** and **25,985,650**, respectively, much older than retrieval. A pool can legitimately remain unchanged for a long time, but a retained route is not proof that every leg, limit order, balance and allowance will execute now. Full transaction simulation was not performed.

The CoW request used a clearly synthetic `from` address for an informational quote; no user wallet, signed order or transaction was used. Its response includes `verified=false`, `id=null`, and a 2-bp protocol-fee field, so the price should be refreshed and validated with the actual execution context before relying on it. [CoW's API distinguishes obtaining quotes from submitting signed orders](https://docs.cow.fi/cow-protocol/integrate/api). The 1inch result should remain “unverified”; [its official integration documentation requires authenticated API access](https://business.1inch.com/portal/documentation/overview/getting-started).

## Search coverage and limits

The refresh checked the exact token address against the Curve API, DexScreener, GeckoTerminal pages 1–2 and CoinGecko's contract endpoint. Curve returned the same two pools; DexScreener returned one pair; GeckoTerminal returned ten entries on page 1 and none on page 2. CoinGecko returned 404. Earlier aggregator-discovered v4 pool IDs were retained even when absent from a directory page.

At the new finalized block, **36 mapping checks across three factories** again returned no pools: Uniswap v2 and Sushi v2, plus Uniswap v3 fee tiers 0.01%, 0.05%, 0.30%, and 1%, each against USDS, USDC, USDT, DAI, WETH, and sUSDS. This is bounded evidence, not an exhaustive search of every factory, fee tier, counterasset, chain or private OTC market.

The earlier same-day [CEX instrument checks](dex_execution.md) found no stUSDS instruments on Coinbase, Kraken, OKX, Bitget or Gate; Binance and Bybit access was blocked. Those instrument lists were not fetched again for this limited refresh. No independently verified centralized order book has been added. A swap page bearing an exchange's name is not by itself evidence of a centralized listing.

Direct Sky redemption is a separate exit path when the vault has withdrawable liquidity; it is not a secondary-market sale and does not bypass the previously documented liquidity constraint. [The credit report](sky_credit.md) covers that distinction.

## Reproduction

Run `PYTHONPATH=. .venv/bin/python scripts/stusds_exit_venues.py` for a fresh observation, or add `--reuse` to regenerate processed output from this saved observation. New raw evidence is isolated under `data/raw/stusds_exit_venues*`; processed quotes and the structured summary are under `data/processed/stusds_exit_venues*`. Original historical and sized-execution datasets are unchanged. No orders, signed messages, approvals, swaps, or other blockchain mutations were submitted.
