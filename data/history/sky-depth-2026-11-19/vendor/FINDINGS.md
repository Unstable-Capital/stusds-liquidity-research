# Historical SKY spot order-book samples

Historical SKY depth is available from archived exchange order books. This delivery contains 24 initial captured L2 snapshots, with one observation on the first day of each month from December 2025 through November 2026 for Binance SKYUSDT and Coinbase SKY-USD. Every archive request returned HTTP 200 without credentials. The collector streamed 3,145,968 compressed bytes in total and retained 22,592 snapshot rows. These observations fall within the requested November 19, 2025 to November 19, 2026 window.

The monthly samples measure visible liquidity at their recorded timestamps. They leave the intervening days and intraday changes unmeasured. A continuous daily or hourly series can be reconstructed from the vendor's authenticated archives. The unauthenticated November 18, 2026 probe returned HTTP 401 for both instruments and explicitly limited free access to the first day of each month. Both response bodies are retained. Tardis documents the same free-sample policy. [Tardis download API](https://docs.tardis.dev/downloadable-csv-files/api.md)

| Instrument | Vendor coverage begins | Archive coverage endpoint reported on retrieval | Samples collected |
|---|---|---|---|
| Binance SKYUSDT | September 17, 2025 | November 19, 2026 00:00 UTC | 12 |
| Coinbase SKY-USD | July 9, 2025 | November 19, 2026 00:00 UTC | 12 |

The coverage dates come from the saved [Binance metadata](binance_metadata.json) and [Coinbase metadata](coinbase_metadata.json). They describe the vendor's recorded availability. Binance separately confirms that the current Sky governance token began trading in SKY/USDT at September 17, 2025 08:00 UTC. The Coinbase date above is a coverage start, with no claim about the exact exchange launch time. [Binance listing announcement](https://www.binance.com/en/support/announcement/detail/77f45eea5e7e482497153c7536781a8d), [Tardis Binance metadata API](https://api.tardis.dev/v1/exchanges/binance), [Tardis Coinbase metadata API](https://api.tardis.dev/v1/exchanges/coinbase)

SKY ticker history requires care. Binance previously used SKY for Skycoin and later reused the ticker for Sky governance. The older SKYBTC history was excluded. This study uses SKYUSDT after the governance-token listing and the corresponding Coinbase SKY-USD market. [Binance ticker-change announcement](https://www.binance.com/en/support/announcement/detail/bf29506a33a94c17a5d5a01e74e646d2)

The table below summarizes proceeds from consuming bids priced within the stated percentage below each snapshot's midpoint. Each cell gives the minimum, median and maximum across the 12 monthly observations. Binance amounts are thousands of USDT and Coinbase amounts are thousands of USD. Fees and the USDT/USD basis are excluded.

| Terminal-price band below midpoint | Binance proceeds, min / median / max, thousand USDT | Coinbase proceeds, min / median / max, thousand USD |
|---|---|---|
| 1% | 41.7 / 75.1 / 134.8 | 24.4 / 56.7 / 115.0 |
| 2% | 68.6 / 187.0 / 319.9 | 52.0 / 109.4 / 211.4 |
| 5% | 101.5 / 199.5 / 347.2 | 53.0 / 117.1 / 214.4 |
| 10% | 104.7 / 205.0 / 378.0 | 58.2 / 170.1 / 231.1 |
| 20% | 121.8 / 215.8 / 404.7 | 65.9 / 207.6 / 269.5 |

The most recent historical observation is November 1, 2026. Binance's midpoint was 0.068170 USDT per SKY at 00:00:00.612381 UTC. Its 1%, 2%, 5%, 10% and 20% terminal-band proceeds were 41,660.40, 114,303.26, 132,314.73, 153,451.25 and 184,961.45 USDT. Coinbase's midpoint was 0.068065 USD at 00:00:00.358508 UTC, with corresponding proceeds of 43,725.40, 77,403.17, 87,668.17, 89,258.67 and 125,251.98 USD. These are historical observations, and current executable quotes require a fresh book.

The parser reads `incremental_book_L2`, skips any updates preceding the initial snapshot, then retains every consecutive snapshot row sharing its local arrival timestamp. It stops when the first subsequent message arrives. Absolute quantities reconstruct price levels, and a zero quantity removes a level. Every retained book has bids and asks with an uncrossed best bid and ask. Both the exchange timestamp and the local arrival timestamp are preserved. The normalized exchange timestamp can use the local timestamp when the exchange supplies no timestamp. [Tardis CSV schema](https://docs.tardis.dev/downloadable-csv-files/data-types.md)

The complete captured initial snapshot is deeper than the vendor's separate top-25 product. It remains bounded by what the venue and vendor captured. Binance's initial REST snapshot covers up to 1,000 levels per side, while subsequent updates follow the exchange depth feed. The collector checks the deepest retained price against every requested band. All 120 bid bands and all 120 ask bands reach sufficiently far in these samples. [Tardis Binance collection details](https://docs.tardis.dev/historical-data-details/binance), [Tardis Coinbase collection details](https://docs.tardis.dev/historical-data-details/coinbase.md)

For midpoint `m` and band fraction `h`, terminal bid depth sums each level with `price >= m * (1-h)`. Proceeds sum `price * amount` across those levels. The CSV also contains the distinct maximum quantity whose volume-weighted average sale price remains at least `m * (1-h)`. That calculation consumes bids in descending price order and uses a partial final level when necessary. It can consume prices below the terminal band because earlier fills provide a better average.

Average-price capacity reaches the edge of the captured book in 14 observations, all at the 20% average-discount budget. Those values are flagged as censored and represent captured lower bounds. The 1%, 2%, 5% and 10% average-price budgets reach their threshold inside the retained book in every observation. Visible bids can change or cancel before execution. These measurements also exclude replenishment, transaction fees, deposit access, withdrawals and trading limits. Exchange books are kept separate, with their native quote currencies and individual timestamps.

Each archive manifest stores its URL, HTTP status, headers, retrieval time, snapshot boundary row, byte count and SHA-256 of the extracted CSV and compressed artifact. The original daily archive's full-file checksum is unverified because streaming stops after the first complete snapshot. The saved compressed files contain the extracted snapshot, rather than the original daily archive.

The reproducible outputs are [monthly snapshot metadata](monthly_snapshots.csv), [all depth bands](monthly_depth_bands.csv), [monthly band statistics](monthly_band_statistics.csv), [collection summary](summary.json), the `samples/` request manifests and the `snapshots/` compressed initial books. Run `PYTHONPATH=. .venv/bin/python scripts/sky_vendor_depth_history.py` from the repository root to reuse completed samples and retrieve missing ones. Run the same command with `--summarize` to rebuild the tables entirely from the saved snapshots.
