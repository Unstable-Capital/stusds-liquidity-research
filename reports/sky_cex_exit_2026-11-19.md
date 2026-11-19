# SKY spot CEX exit depth — 19 November 2026

**The 27 measured, distinct selected spot books contain at least $1.711 million of displayed gross bids within 2% of a common $0.048795/SKY reference, and $2.647 million within 20%.** The latter absorbs **55,752,161.38646135304630592 SKY**, with a 2.686% average execution discount if all selected bids can be filled. The marginal-price floor is **$0.039036**, 20% below the reference. The average discount therefore understates the price decline at the end of the sale.

Every aggregate band is a **lower bound on the returned-book coverage**, because at least one endpoint stops before its cutoff. Actual cash proceeds remain uncertain. Orders can be canceled, shared market makers can withdraw liquidity, and exchange access or transfer delays can prevent fills. The audit used public data requests without trading or accessing authenticated accounts.

![Visible SKY CEX sell depth](../data/live/sky-exit-2026-11-19/cex/visible_depth.png)

## Reference, scope and the five requested bands

The reference is the median of three fresh best-bid/ask midpoints converted into USD using measured FX books. Coinbase is **$0.048795**, Kraken is **$0.048800**, and OKX is **0.048850 USDT × 0.998865 USD/USDT = $0.04879455525**. Their requests completed **03:32:31–03:32:32 UTC**. The equivalent USDC mark is **0.04880720180045 USDC/SKY**, using 0.99975 USD/USDC. Both stablecoins use their observed exchange rates. [Reference inputs](../data/live/sky-exit-2026-11-19/cex/reference.json).

The final selected books were retrieved **03:32:31–03:40:47 UTC**, so their observation times differ. Binance was added last through its official public market-data service, which returned 215 bid levels. Its main `api.binance.com` endpoint separately returned HTTP 451. Binance documents `data-api.binance.vision` as its public [market-data-only service](https://developers.binance.com/en/docs/products/spot/faqs/market_data_only). Both responses are retained. The aggregate includes only measured direct books.

For each band, include returned bids whose USD-marked price is at least `reference × (1 − band/100)`, then sum the actual level quantities and `price × quantity`. Each band limits the **marginal price decline**. The table also reports the average execution discount across all included bids. The main table uses one common denominator. Local venue-midpoint results are saved separately.

| Maximum marginal decline | Cutoff USD/SKY | Cumulative SKY | Gross proceeds, USD mark | Net at assumed 10 bp sale fee | Average impact | Books reaching cutoff |
|---|---:|---:|---:|---:|---:|---:|
| 1% | $0.04830705 | 15,194,767 | ≥$736,738 | ≥$736,002 | 0.633% | 26/27 |
| 2% | $0.04781910 | 35,493,457 | ≥$1,710,971 | ≥$1,709,260 | 1.209% | 25/27 |
| 5% | $0.04635525 | 48,972,575 | ≥$2,351,892 | ≥$2,349,540 | 1.579% | 22/27 |
| 10% | $0.04391550 | 52,477,279 | ≥$2,510,128 | ≥$2,507,618 | 1.972% | 20/27 |
| 20% | $0.03903600 | 55,752,161 | ≥$2,647,346 | ≥$2,644,699 | 2.686% | 17/27 |

Net amounts in this table assume **10 bp charged once on each SKY sale's proceeds**. The user's applicable fee tier remains unverified. At 20%, the same sale-only 60 bp assumption gives **$2,631,462**. Fees differ by account, product and venue. [Coinbase publishes tier-dependent taker fees](https://help.coinbase.com/en/exchange/trading-and-funding/exchange-fees), and [Kraken publishes different fee schedules](https://www.kraken.com/features/fee-schedule). Withdrawal, bank-transfer, custody and cross-venue costs remain unmeasured. Exact net proceeds require the account's applicable charges.

A separately reported **14-venue sensitivity subset** includes Binance, Coinbase, Kraken, OKX, Bitget, Gate, KuCoin, Bitvavo, Upbit, Bithumb, Bitbank, Bitstamp, Gemini and Crypto.com. Its common-reference proceeds are **$774,848 at 2%** and **$1,116,292 at 20%**. This subset shows how much of the full total depends on the remaining venues. Venue safety and the persistence of displayed orders require separate evidence. [All group results](../data/live/sky-exit-2026-11-19/cex/aggregate_bands.csv).

## Direct books versus CoinGecko and CoinMarketCap

The object is Sky's governance token, Ethereum **`0x56072c95faa701256059aa122697b133aded9279`**. CoinGecko's exact-contract lookup resolves to **`sky`**, and CoinMarketCap identifies **UCID 33038**, with the same contract in its explorer links. Discovery returned **90 CoinGecko tickers** and **121 unique CoinMarketCap CEX spot pairs across two pages**. DEX pairs, perpetuals, Skycoin and other tokens sharing the symbol are not added. [CoinGecko Sky](https://www.coingecko.com/en/coins/sky), [CoinMarketCap Sky](https://coinmarketcap.com/currencies/sky/), [saved identity checks](../data/live/sky-exit-2026-11-19/cex/identity_checks.csv).

Each measured market is tied to that exact asset's directory entry. Coinbase, Bitget, Gate and KuCoin additionally return the exact Ethereum address in fresh public currency metadata. Identity checks for other venues rely on the asset-directory mapping and the exchange's spot-market response. Direct exchange confirmation of the contract address is limited to those four venues. Phemex integer prices and sizes are scaled using its fresh spot-product and currency metadata.

The direct column below uses **each venue's own midpoint**, matching the intended local-band interpretation of the publisher comparison. Consequently its sum differs from the main common-reference total. CoinGecko's sampled entries generally report **03:30:50 UTC**. CoinMarketCap's selected market timestamps span several minutes and are retained individually. The API retrieval times and source-book times are different fields. [Full comparison with times and differences](../data/live/sky-exit-2026-11-19/cex/discovery_depth_comparison.csv).

| Selected spot book | Local 2% direct bids, USD mark | CoinGecko reported 2% | CoinMarketCap reported 2% | Common 20% direct bids, USD mark | 20% cutoff reached? |
|---|---:|---:|---:|---:|---|
| DigiFinex sky_usdt | $286,213 | $189,295 | $6,644 | $293,452 | Yes |
| Toobit SKYUSDT | $228,802 | $65,983 | $49,905 | ≥$299,676 | No |
| BingX SKY-USDT | $195,011 | $81,544 | $123,311 | $201,262 | Yes |
| Binance SKYUSDT | $194,238 | $193,534 | $199,556 | $234,056 | Yes |
| BloFin SKY-USDT | $110,932 | $154,614 | $82,953 | ≥$262,493 | No |
| Phemex sSKYUSDT | ≥$110,400 | $107,350 | $108,369 | ≥$110,400 | No |
| Bitget SKYUSDT | $106,229 | $36,416 | $159,532 | $220,872 | Yes |
| WhiteBIT SKY_USDT | $96,420 | $58,434 | $36,958 | ≥$248,869 | No |
| Coinbase SKY-USD | $96,277 | $64,530 | $96,577 | $127,116 | Yes |
| Kraken SKYUSD | $95,384 | $108,353 | $106,607 | $122,125 | Yes |
| Gate SKY_USDT | $79,933 | $120,436 | $107,250 | $99,423 | Yes |
| OKX SKY-USDT | $74,576 | $14,358 | $75,446 | $87,929 | Yes |
| KuCoin SKY-USDT | $50,581 | $50,757 | $51,519 | ≥$71,399 | No |
| Bitvavo SKY-EUR | $30,651 | $29,556 | $36,811 | $45,046 | Yes |
| Upbit KRW-SKY | $29,860 | $42,057 | $48,452 | ≥$41,559 | No |
| XT sky_usdt | $25,669 | $21,467 | $27,139 | $95,863 | Yes |
| Bitstamp skyeur | $8,793 | $9,045 | $9,178 | $8,904 | Yes |
| Bithumb SKY_KRW | $7,311 | $8,409 | $7,473 | ≥$18,923 | No |
| CoinW SKY_USDT | $6,803 | $6,493 | $6,158 | ≥$7,982 | No |
| MEXC SKYUSDC | ≥$6,341 | $6,742 | $7,757 | ≥$6,341 | No |
| Bitbank sky_jpy | $3,314 | $2,101 | $2,746 | $22,655 | Yes |
| Coinstore SKYUSDT | $1,593 | $10,560 | $1,871 | $2,247 | Yes |
| HTX skyusdt | $1,392 | $994 | $324 | ≥$1,492 | No |
| Crypto.com SKY_USD | $909 | $858 | $978 | $10,530 | Yes |
| Bitfinex tSKYUSD | $270 | $299 | $305 | $934 | Yes |
| Poloniex SKY_USDT | $15 | — | $0 | $44 | Yes |
| Gemini skyusd | $0 | $0 | $0 | $5,755 | Yes |

For the **26 matched CoinGecko books**, its reported local 2% depths total **$1,384,185**, versus **$1,847,902** measured from their returned direct books. For **27 matched CoinMarketCap books**, the corresponding totals are **$1,353,821** and **$1,847,917**. Poloniex has a CMC mapping but no matching CoinGecko row in this snapshot. Each comparison uses the same selected markets for the publisher and direct-book totals. Aliases and reported turnover are excluded from those sums. [Comparison totals](../data/live/sky-exit-2026-11-19/cex/discovery_comparison_totals.json).

Differences are material and vary by venue. OKX direct local 2% depth is **$74,576**, versus CoinGecko **$14,358** and CMC **$75,446**. Toobit is **$228,802** direct versus **$65,983/$49,905**. DigiFinex is **$286,213** versus **$189,295/$6,644**. Coinbase direct **$96,277** closely matches CMC **$96,577**, but exceeds CoinGecko **$64,530**. The different observation times limit conclusions about systematic publisher errors. Whether orders would survive execution also remains untested. Retaining the actual bid levels makes these differences and limits reviewable.

Small reference changes can also move an entire large level across a cutoff. BingX has **2,263,050.5 SKY at 0.04787 USDT**, worth **$108,209** at the FX mark. That level lies inside its local 2% band but just outside the common **$0.04781910** cutoff. Thus BingX's local-band depth is **$195,011**, while its common-reference depth is **$86,801**. Both denominators and their results are retained. CoinGecko's official [Boolean `depth` parameter specification](https://docs.coingecko.com/reference/coins-id-tickers) defines `depth=true` as including **2% order-book depth** in `cost_to_move_up_usd` and `cost_to_move_down_usd`. It does not select arbitrary percentage bands. The requested wider bands therefore use direct books. CoinGecko's reported 24-hour volume remains a separate discovery field.

## Truncation, deduplication and excluded markets

At the common 20% floor, **10 of 27 books stop before the boundary**. These are Bithumb, BloFin, CoinW, HTX, KuCoin, MEXC, Phemex, Toobit, Upbit and WhiteBIT. Phemex stops before even the 1% cutoff. MEXC's selected SKY/USDC book stops before 2%. WhiteBIT returns 100 bid levels despite a request for 1,000. CoinW returns 20 despite requesting 200. Deeper liquidity may exist even when a response is shorter than the requested limit. A band is marked covered only when the returned book reaches a price at or below its cutoff. Missing levels remain unestimated. [Every venue/band and boundary flag](../data/live/sky-exit-2026-11-19/cex/venue_bands.csv).

The audit selects **one spot book per venue**. Additional quote aliases and regional interfaces require evidence of independent liquidity before aggregation. This applies to Coinbase's USD/USDC interfaces and unverified regional mirror relationships. MEXC contributes SKY/USDC. Its separately captured SKY/USDT book remains outside the sum. Binance contributes SKY/USDT only. Its discovered SKY/USDC and SKY/TRY pairs also remain outside the sum. Identical full returned books are checked before aggregation. None of the final 27 were exact duplicates. Coverage is limited to these selected markets.

Bybit and Bitunix returned **HTTP 403**. Bitazza's primary instrument registry identifies SKYTHB and SKYUSDT, but valid requests for both returned empty books. CoinGecko reports about **$864,728** of THB turnover and about **$479** of 2% THB depth. The turnover figure measures past trading activity. Bybit's discovered SKY/USDT market reports about **$77,006** of 2% depth, which is excluded from the direct sum. Material unmeasured venues and pairs, including other publisher-listed markets, remain explicit in [coverage.csv](../data/live/sky-exit-2026-11-19/cex/coverage.csv). Liquidity at unavailable endpoints remains unmeasured.

CoinGecko marks the sampled Upbit, Bithumb and Gemini rows anomalous. The data retain those flags, and the calculations use their measured native books. Gemini's wide spread produces zero bids inside its local 2% midpoint band. Public exchange responses establish the source of the displayed orders. **Their availability for future fills remains unverified.** Spoofing, cancelable quotes, cross-venue market-maker inventory overlap and wash-traded volume cannot be ruled out from these public snapshots. The named subset and full set are overlapping conditional scenarios and should be assessed separately.

## Native proceeds and optional conversion

**Proceeds may remain in their native quote currencies.** At the common 20% band, gross proceeds are approximately **2,240,000.333592 USDT + 266,460.424712 USD + 6,342.642743 USDC + 82,016,187.439172 KRW + 49,241.944673 EUR + 3,619,955.751620 JPY**. Their common USD mark totals $2,647,346.10. Each native amount is retained in the results. [Native proceeds by band](../data/live/sky-exit-2026-11-19/cex/aggregate_native_proceeds.csv).

Measured FX midpoints are **0.998865 USD/USDT**, **0.99975 USD/USDC**, and **1.09560 USD/EUR**. KRW is marked through the contemporaneous Upbit USDT/KRW midpoint of **1,354.5 KRW/USDT**. JPY uses Bitbank BTC/JPY and Kraken BTC/USD. These cross-market valuation rates require separate conversion trades to realize. Fiat redemption remains outside the model. [FX marks](../data/live/sky-exit-2026-11-19/cex/fx_marks.csv).

As an optional separate exercise, the script sells pooled USDT/EUR/BTC into USD bids, buys USDT/BTC with KRW/JPY at actual ask levels, then spends pooled USD on USDC asks. Each shared FX book is consumed **once per aggregate scenario**. The 20% band's quantities fit the sampled FX books and produce approximately **2,647,595.73 USDC before fees**, **2,639,857.05 with 10 bp on every trade**, or **2,601,392.28 with 60 bp on every trade**. These calculations assume funded venues and apply the visible FX levels in order. Transfers, settlement delays and jurisdiction/account restrictions remain outside the simulation. The output is slightly above the USD mark because USDC itself trades below one USD. [Optional conversion scenarios and residual checks](../data/live/sky-exit-2026-11-19/cex/optional_conversion_usdc.csv).

## Reproduction

```bash
.venv/bin/python scripts/sky_cex_exit_20261119.py
```

The default run is offline and reproduces the tables from retained raw envelopes. `--refresh` requests the same public sources again, first preserving the previous envelopes in a timestamped directory. It changes the observation time and may change the derived reference. The collector reuses existing validated exchange parsers, checks exact asset identity, bid/ask order, deduplication, monotone cumulative depth and native-currency aggregation. Bitvavo's timestamp is decoded in its [documented nanosecond units](https://docs.bitvavo.com/docs/rest-api/get-order-book/). [Source script](../scripts/sky_cex_exit_20261119.py), [raw response manifest](../data/live/sky-exit-2026-11-19/cex/raw_manifest.json), [individual bid levels](../data/live/sky-exit-2026-11-19/cex/bid_levels.csv).

These results describe selling **SKY already under the seller's control on those exchanges**. They do not give stUSDS holders a right to withdraw borrowers' pledged SKY, activate disabled liquidation mechanisms, or establish that the on-chain collateral portfolio can be sold atomically into these CEX bids.
