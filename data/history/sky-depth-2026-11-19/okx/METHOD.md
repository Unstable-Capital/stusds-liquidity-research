# OKX historical SKY sell depth

The collection contains **365 daily SKY-USDT spot snapshots from 2025-11-19 through 2026-11-18**. Each snapshot is between 00:00:00.000 and 00:00:00.009 UTC. Every retained bid book reaches the 20% cutoff, so all 1,825 band observations have complete coverage within the published snapshot.

The 2% marginal-depth median is **101,648.62 USDT**, with sampled lows of **11,314.64 USDT on October 30** and highs of **199,119.83 USDT on May 23**. At 20%, the median is **132,410.36 USDT**, with a minimum of **20,194.82 USDT on September 20** and a maximum of **301,937.98 USDT on April 4**. These extrema are across daily midnight samples. Intraday depth can be lower or higher.

![Daily SKY price and visible bid depth](daily_depth.png)

| Marginal cutoff below midpoint | First sample, USDT | Median, USDT | Last sample, USDT | Minimum, USDT | Maximum, USDT |
|---|---:|---:|---:|---:|---:|
| 1.00% | 50,059.73 | 44,362.30 | 30,534.49 | 9,341.73 | 99,207.16 |
| 2.00% | 118,346.10 | 101,648.62 | 33,664.02 | 11,314.64 | 199,119.83 |
| 5.00% | 119,515.33 | 110,367.49 | 79,724.03 | 13,368.85 | 249,048.80 |
| 10.0% | 121,595.22 | 121,552.10 | 99,813.37 | 16,836.18 | 257,579.10 |
| 20.0% | 124,629.99 | 132,410.36 | 110,028.32 | 20,194.82 | 301,937.98 |

The last snapshot is 2026-11-18 00:00:00.009 UTC with a midpoint of 0.05343 USDT/SKY. The 20% band contains 2,141,208.8 SKY and produces 110,028.315029 USDT before trading fees. Its average execution price is 0.0513860745524 USDT/SKY, a 3.8254% average discount to the midpoint. A 20% marginal cutoff allows the last included order to be as much as 20% below the reference. It does not imply a 20% loss on every unit sold.

The [official historical API](https://www.okx.com/docs-v5/en/#public-data-rest-api-get-historical-market-data) provides download URLs for spot order books. Module 5 has up to 5,000 levels per side and begins in November 2025. Queries use UTC dates for order books and cover at most ten inclusive days. The exchange describes typical order-book publication as T+3 and notes variable backfill coverage. The [historical-data page](https://www.okx.com/historical-data) identifies its L2 archive. [OKX's migration announcement](https://www.okx.com/en-us/help/okx-completed-mkr-token-migration) identifies SKY as the successor to MKR and gives the SKY-USDT spot opening date as September 11, 2025.

The API directly listed 364 dates. November 18 was absent from both module 5 and module 4 responses when queried. A separately recorded request to the predictable official CDN path returned its archive successfully. That file's Last-Modified header is November 19 at 00:27:11 UTC. The data marks this date as an inferred URL independently validated against the official CDN. It does not mark it as API-listed. There are no remaining date gaps.

The collector requests the first 16,384 compressed bytes of each gzip/tar archive, then extracts the first complete JSON record whose action is `snapshot`. It retains that line verbatim and checks the instrument, date, bid and ask ordering, positive quantities, uncrossed best prices and depth cap. The saved prefix and snapshot each have a SHA256 hash. All 365 prefixes match their retained snapshot bytes. Two complete archive downloads, November 19, 2025 and November 17, 2026, independently pass gzip CRC validation and reproduce the same first snapshots. The other files were deliberately read only in part, so their full archive CRCs were not checked.

For a band `b`, the reference is `m = (best bid + best ask) / 2` from the same snapshot. Included bids satisfy `price >= m × (1 − b)`. Cumulative SKY is the sum of those bid quantities. Gross native USDT proceeds are the sum of `price × quantity`. The average price is gross proceeds divided by cumulative SKY. A band's coverage flag is true only when the deepest recorded bid reaches its cutoff. An unreached cutoff would be reported as a lower bound. The 10 bp fee column is a sensitivity assumption, not a verified account fee. No USDT/USD peg or historical FX rate is assumed.

These are visible quantities in the exchange's published spot L2 archive. Records contain price, quantity and order count. They do not establish that orders would persist or that an account could execute all of them. One venue's daily snapshots also cannot establish aggregate CEX depth or intraday liquidity minima.

The reproducible collector is [sky_okx_depth_history.py](../../../../scripts/sky_okx_depth_history.py). Run `.venv/bin/python scripts/sky_okx_depth_history.py` from the repository root. Successful listings and snapshots are cached. `--analyze-only` rebuilds the tables and figure without network requests.

[Daily calculations](daily_depth.csv), [monthly medians](monthly_medians.csv), [coverage](coverage.csv), [summary](summary.json) and [independent validation](validation.json) contain the derived evidence. Raw records are in `snapshots/YYYY-MM-DD.json`. Their exact exchange timestamp is `ts` in milliseconds. `bids` and `asks` are arrays of string-valued `[price, SKY quantity, order count]`. `provenance/YYYY-MM-DD.json` records source URLs, retrieval times, HTTP range headers and hashes. `prefixes/` retains the compressed bytes used. `listings/`, `probes/` and `sources/` preserve discovery and source checks.
