# SKY collateral: centralized exchange selling depth

**Centralized exchanges materially expand the observed liquidity for SKY collateral.** The 14 measured spot books contain **at least $1.427m of gross bid proceeds within 2% of each venue's midprice**. A conditional merge of their displayed bids covers the SKY quantity corresponding to the original study's $1m reference sale for **$985,743 gross**, with **0.881% average execution impact relative to the best current normalized bid**. A $5m-reference sale **does not fit in the returned books**: only 62.62% of its SKY quantity is visible, yielding $1.907m of **partial** proceeds if every displayed bid survives. This is a measurement of these returned books, not a claim that $5m cannot be traded across the entire global market or over time.

This changes the scope of the earlier DEX-only collateral analysis. It does **not** create a redemption route for stUSDS: selling SKY on a custodial exchange requires someone to control and transfer the underlying SKY. A stUSDS holder cannot withdraw a pro-rata allocation of borrowers' pledged SKY to do that. Automatic SKY auctions were disabled at the original on-chain snapshot; observed CEX liquidity does not enable those auctions or remove the governance dependency documented in [the credit report](sky_credit.md).

## Snapshot and token identity

The measured object is **Sky's governance token**, Ethereum **`0x56072c95faa701256059aa122697b133aded9279`**, not Skycoin, SKYAI, a perpetual contract, or stUSDS. [CoinGecko's exact-contract endpoint](https://api.coingecko.com/api/v3/coins/ethereum/contract/0x56072c95faa701256059aa122697b133aded9279) resolves to `id=sky`. The saved ticker response returned **87 markets**, including DEX markets and multiple quote pairs; that is not a count of 87 independent CEX liquidity sources. Each measured venue/pair is matched to `coin_id=sky`. [Exact-token response](../data/raw/sky_cex_coingecko_contract.json) · [Full discovery table](../data/processed/sky_cex_coingecko_discovery.csv)

The 14 final public book requests ran **2026-11-16 03:58:13–03:58:23 UTC**. Exchange timestamps are retained separately. Gate's book last update is **03:57:06.636 UTC**, earlier than its HTTP response; Kraken gives timestamps for levels, not one authoritative snapshot timestamp, and Bitfinex's response has no book timestamp. These are near-time public snapshots, not an atomic multi-exchange state. [Per-book times and URLs](../data/processed/sky_cex_venue_depth.csv)

CoinGecko discovery was retrieved at **03:48:31 UTC**, and the main table entries report `last_fetch_at=03:46:50 UTC`; some other discovery rows are older or flagged stale/anomalous. CoinGecko's reported depth is kept separate from our direct book calculations, and differences are not interpreted as arbitrage. [Raw discovery with depth](../data/raw/sky_cex_coingecko_tickers_depth.json)

Coinbase, Bitget, Gate and KuCoin public currency metadata explicitly return the exact Ethereum contract. DigiFinex's official migration announcement also gives that contract; Toobit's official migration announcement identifies the same Maker-to-SKY swap. Kraken's asset statement, OKX's completed migration announcement, BloFin's spot migration announcement, and Bitfinex's token page corroborate the project identity. For other venue metadata that omit the address, the saved CoinGecko exact-token mapping and matching spot instrument are the identity evidence; the absence of a contract in those responses is not represented as direct exchange-level address verification. [Coinbase currency](https://api.exchange.coinbase.com/currencies/SKY) · [Bitget currency](https://api.bitget.com/api/v2/spot/public/coins?coin=SKY) · [Gate currency](https://api.gateio.ws/api/v4/spot/currencies/SKY) · [KuCoin currency](https://api.kucoin.com/api/v3/currencies/SKY) · [DigiFinex migration](https://support.digifinex.com/hc/en-us/articles/50972833431577-DigiFinex-has-Cmpleted-the-Maker-MKR-Token-Swap-and-Rebranding-to-Sky-SKY) · [Toobit migration](https://www.toobit.com/en-US/announcement/toobit-to-support-maker-%28mkr%29-contract-swap)

## Measured venue depth

Own “2% depth” is **the sum of price × SKY quantity for returned bids priced at or above 98% of that venue's best-bid/best-ask midpoint**. It is gross cash proceeds available in that price band, not 24-hour turnover, total market value, or exchange reserves. CoinGecko's `cost_to_move_down_usd` is the publisher's reported depth at its own time and methodology. The two columns are not assumed to be identical measurements. [CoinGecko tickers API](https://docs.coingecko.com/reference/coins-id-tickers)

USD pairs retain USD. USDT proceeds are marked using the contemporaneous Kraken USDT/USD midpoint **0.999045 USD/USDT**, from best bid **0.999040** and ask **0.999050**, retrieved **03:58:19.474 UTC**. This is a valuation conversion, not a promise that USDT can be converted at that midpoint at size. Native quote-currency outputs are retained in the CSV. [Saved FX book](../data/raw/sky_cex_kraken_usdt_usd.json)

| Venue / selected spot market | Bid levels | Own 2% bid depth, USD mark | CoinGecko reported 2% bid depth | All returned bid proceeds, USD mark | $100k-reference sale |
|---|---:|---:|---:|---:|---|
| Toobit SKYUSDT | 78 | $238,375 | $224,939 | $308,928 | $98,874; 57.6 bp impact |
| DigiFinex sky_usdt | 64 | $183,716 | $127,408 | $202,316 | $98,559; 87.4 bp impact |
| Bitget SKYUSDT | 121 | $163,193 | $154,407 | $193,407 | $98,722; 63.7 bp impact |
| BloFin SKY-USDT | 100 | $155,069 | $120,565 | $184,842 | $98,546; 79.5 bp impact |
| WhiteBIT SKY_USDT | 100 | $153,048 | $181,637 | $233,191 | $97,998; 132.9 bp impact |
| Phemex sSKYUSDT | 30 | ≥$119,516 | $135,347 | $119,516 | $98,773; 51.2 bp impact |
| Gate SKY_USDT | 174 | $96,380 | $123,662 | $119,944 | $98,214; 113.0 bp impact |
| Coinbase SKY-USD | 129 | $90,533 | $88,928 | $209,261 | $98,243; 119.5 bp impact |
| Kraken SKYUSD | 270 | $88,233 | $65,489 | $158,136 | $98,379; 107.7 bp impact |
| OKX SKY-USDT | 192 | $82,793 | $78,780 | $105,499 | $96,937; 250.7 bp impact |
| KuCoin SKY-USDT | 100 | $53,296 | $52,962 | $66,225 | Incomplete (68.2% of SKY) |
| HTX skyusdt | 20 | $1,184 | $1,152 | $1,457 | Incomplete (1.5% of SKY) |
| MEXC SKYUSDT | 81 | $904 | $1,013 | $2,438 | Incomplete (8.1% of SKY) |
| Bitfinex tSKYUSD | 12 | $327 | $1 | $1,379 | Incomplete (4.6% of SKY) |

Every number is gross before account-specific taker fees and transfer/withdrawal costs. “All returned bid proceeds” includes bids far below current prices; it is not the amount that can be sold near the current mark. In particular, large quantities sitting on tiny-price tail bids can inflate visible SKY capacity without contributing meaningful cash recovery.

Phemex's response stops at **30 levels**, before reaching the 2% downside boundary: its $119,516 figure is a **lower bound** for that band. KuCoin and WhiteBIT return 100 bid levels, BloFin 100 and HTX 20; those snapshots reach beyond the 2% boundary, so their measured 2% band is covered, but their deeper total books can still be truncated. A response below an endpoint's level limit is not a guarantee that hidden liquidity or other order types are absent. No returned boundary is extrapolated. Phemex price and quantity scales are taken from its public spot-product/currency metadata, avoiding a 100-million-fold unit error. [Phemex raw product metadata](../data/raw/sky_cex_phemex_products.json)

![SKY centralized spot liquidity and bounded size scenarios](../figures/sky_cex_depth.png)

## Sized SKY sales and aggregation

To preserve the original on-chain study's quantity ladder, each requested quantity is `reference USD notional / 0.05409755923483283`, where the denominator is the **USDS-per-SKY pool reference at 02:37:11 UTC**. This uses **USDS=$1 only as the reference label**. For example, “$1m” means **18,485,122.326 SKY**, not a promise that those tokens are still worth $1m at 03:58. Current CEX midprices were approximately $0.0538. Consequently, shortfall against the old reference includes intervening price movement and quote-currency basis; it must not be called pure slippage. The following impact column instead compares average fill price with the best current USD-normalized bid in the merged books.

For the conditional merge, bids from **one USD/USDT spot market per measured exchange** are converted to the USD mid mark and sorted from highest price downward. A level can be consumed only once, and a partial last level is allowed. No DEX liquidity, other quote pair, unmeasured venue, or CoinGecko reported depth is added.

| Requested reference value | SKY requested | Gross proceeds marked in USD | SKY filled | VWAP impact vs current best normalized bid |
|---|---:|---:|---:|---:|
| $10,000 | 184,851 | $9,937.29 | 100.00% | 7.75 bp |
| $100,000 | 1,848,512 | $99,185.92 | 100.00% | 26.55 bp |
| $250,000 | 4,621,281 | $247,707.33 | 100.00% | 36.91 bp |
| $500,000 | 9,242,561 | $494,535.99 | 100.00% | 54.58 bp |
| $1,000,000 | 18,485,122 | $985,742.62 | 100.00% | 88.05 bp |
| $2,000,000 | 36,970,245 | $1,886,128.64 | 100.00% | 517.20 bp |
| $5,000,000 | 92,425,612 | $1,906,540.21 **partial only** | 62.62% | Not a full-fill quote |
| $10,000,000 | 184,851,223 | $1,906,540.21 **partial only** | 31.31% | Not a full-fill quote |

The $1m-reference sale's $985,742.62 output is **1.426% below the older reference value**, of which the quoted **0.881%** is execution impact versus the highest current normalized bid. The $2m-reference case reaches **5.172%** average impact. The $5m and $10m rows are **incomplete sales**, not successful trades at a large discount: the model runs out of the **57,874,930.715 SKY** visible across all returned bids and leaves the balance unsold. Its $1,906,540.21 cash total is a bound on this set of displayed orders, not a forecast of recovery from liquidating the debt book.

As a coverage sensitivity, the initial eight venues—Coinbase, Kraken, OKX, Bitget, Gate, KuCoin, WhiteBIT and Toobit—provide $965,852 within 2% of local mids and a conditional $1m-reference output of **$982,373**. Expanding to 14 improves the measured book. The initial-eight label is a research subset, not a venue quality rating. [All individual and merged size ladders](../data/processed/sky_cex_size_ladder.csv) · [Conditional per-venue allocations](../data/processed/sky_cex_conditional_allocations.csv) · [Every measured bid level](../data/processed/sky_cex_bid_levels.csv)

These merges assume the trader has the required SKY balances and exchange access at every allocated venue and that displayed orders remain available. Shared market makers can cancel or reprice correlated orders when another venue is hit, so the summed depth is **not guaranteed additive execution capacity**. Ordinary deposit transfers, confirmations, custody, account limits, KYC and quote withdrawals introduce delay. CEX order books cannot be tapped atomically by an Ethereum flash-loan liquidation in the way an on-chain pool can. Book replenishment and negotiated OTC liquidity may improve a patient sale, while correlated cancellations can worsen it; neither is estimated here.

Exchange order controls also matter. The saved OKX instrument shows a **$15,000 maximum USD amount per market order** and a separate `maxMktSz=1000000` field (documented in USDT for spot); reaching the aggregate book capacity would require appropriately sized orders. Coinbase exposes a 3% maximum-slippage parameter, Gate a 6% slippage field, and KuCoin a 5% price-limit parameter. Those protections and changing reference prices can reject a large market sweep even where the public book contains deep bids. The study walks displayed bids; it does not submit orders or certify a single market order at each requested size. [OKX instrument](../data/raw/sky_cex_okx_instruments.json) · [Coinbase product](../data/raw/sky_cex_coinbase_product.json) · [Gate pair](../data/raw/sky_cex_gate_pair.json) · [KuCoin symbol](../data/raw/sky_cex_kucoin_symbol.json)

## Coverage gaps and transfer status

Binance's public book API returned **HTTP 451**, Bybit **403**, and Bitunix **403** from this server. No geographic restriction was bypassed. Their book liquidity is **unavailable to this collector, not zero**. CoinGecko reports about **$198,197** of 2% bid depth for Binance SKY/USDT, **$52,950** for Binance SKY/USDC, **$80,685** for Bybit SKY/USDT and **$185,917** for Bitunix SKY/USDT. These reported numbers are shown as discovery evidence only and are excluded from every measured merge. [Unavailable endpoints](../data/processed/sky_cex_unavailable.csv)

The discovery table also includes unmeasured venues with substantial reported depth—for example KCEX **$537,589**, Hotcoin **$343,543**, WEEX **$184,440**, and BingX **$152,591** on SKY/USDT. These are not independently reproduced order books here and do not establish usable liquidity for this account. Other EUR, USDC, BTC, KRW and fiat pairs are also excluded from the measured merge. **This is a bounded 14-venue study, not an exhaustive global liquidation-capacity estimate.** Futures/perpetual turnover and open interest are not counted as physical SKY sale proceeds.

Public currency metadata at approximately 03:47–03:51 UTC reports Ethereum deposits and withdrawals enabled on Coinbase, Bitget, Gate and KuCoin; WhiteBIT reports ERC20 deposits and withdrawals enabled. Toobit's current `exchangeInfo` response reports SKY/ETH deposits and withdrawals enabled at **03:51:09 UTC**. Its older November 8 announcement described a temporary withdrawal suspension with automatic resumption; the newer live status, rather than that old notice alone, is used for the snapshot. No account-specific permission or actual transfer was tested, and quote-asset withdrawal/funding availability is not comprehensively verified. [Toobit live metadata](../data/raw/sky_cex_toobit_metadata.json) · [Earlier Toobit notice](https://www.toobit.com/announcement/suspension-of-withdrawals-for-sky-on-ethereum-eth-network-26-11-09) · [WhiteBIT assets](../data/raw/sky_cex_whitebit_assets.json)

For risk assessment, the additional books are relevant evidence that SKY can be sold beyond Ethereum DEXs. They do not turn the **$494.94m marked SKY collateral in indebted positions** into executable cash or establish recovery against **$161.745m debt** during a stressed, correlated liquidation. The earlier DEX ladder and this CEX study have different timestamps and execution assumptions; their outputs should not simply be summed. The sensible conclusion is **broader observed sale options, with recovery at debt scale still unproven**, rather than a claim of proven structural insolvency or guaranteed liquidity. [Market value and collateral context](../REPORT.md) · [On-chain SKY depth](psm_and_collateral_depth.md)

## Reproduction and audit evidence

Run the analysis offline, retaining the recorded public quotes:

```bash
.venv/bin/python scripts/sky_cex_depth.py
```

This regenerates the CSVs, summary, validation and PNG/SVG figures without network requests. `--refresh` explicitly requests new public books and preserves the prior response under an `_initial.json` suffix; it never uses account credentials or trading endpoints. The report's fixed snapshot values must be updated if a new snapshot is intentionally collected. All HTTP envelopes retain request/retrieval times, source URLs, status and response hashes; the first collection and the invalid initial HTX depth request are preserved as provenance.

The 12 checks pass: exact-token mapping, spot selection, positive uncrossed books, Phemex scaling, fill conservation, partial-fill handling, no unmeasured/duplicate pair addition, no extrapolation, FX ordering, an independent partial-fill arithmetic fixture, and monotone proceeds. [Validation](../data/processed/sky_cex_validation.json) · [Summary JSON](../data/processed/sky_cex_summary.json) · [Script](../scripts/sky_cex_depth.py)

Book methodology follows each exchange's public endpoint: [Coinbase](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-book), [Kraken](https://docs.kraken.com/api-reference/market-data/get-order-book), [OKX](https://www.okx.com/docs-v5/en/), [Bitget](https://www.bitget.com/legacy-docs/classic/spot/market/Get-Orderbook), [DigiFinex](https://docs.digifinex.com/en-ww/spot/v3/rest.html), [BloFin spot](https://docs.blofin.com/spot.html), and [Phemex spot](https://github.com/phemex/phemex-api-docs/blob/master/Public-Spot-API-en.md). Direct URLs for every actual request are in the raw envelopes and venue CSV. All results are read-only observations and calculations; no trade, asset transfer or approval was submitted.
