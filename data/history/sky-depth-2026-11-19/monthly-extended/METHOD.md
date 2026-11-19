# Five spot exchanges and SKY/USDS V2 at monthly midnight

All 12 monthly dates qualify for the fixed cohort of OKX, Gate, Bybit, Binance, Coinbase and Ethereum Uniswap V2 SKY/USDS. The observations run from December 1, 2025 through November 1, 2026. Each exchange book and pool state falls within 60 seconds of its requested UTC midnight. The largest absolute offset is 6.008191 seconds and the largest span between source timestamps is 7.008191 seconds. Individual exchange and vendor arrival timestamps are retained in [coverage.csv](coverage.csv).

| Monthly date | Largest absolute offset from midnight, seconds | Earliest-to-latest source span, seconds |
|---|---:|---:|
| 2025-12-01 | 1.796280 | 2.796280 |
| 2026-01-01 | 2.396356 | 3.396356 |
| 2026-02-01 | 2.821848 | 3.821848 |
| 2026-03-01 | 1.835915 | 2.835915 |
| 2026-04-01 | 3.407627 | 4.407627 |
| 2026-05-01 | 3.503558 | 4.503558 |
| 2026-06-01 | 4.970752 | 5.970752 |
| 2026-07-01 | 5.272661 | 6.272661 |
| 2026-08-01 | 6.008191 | 7.008191 |
| 2026-09-01 | 1.389009 | 2.389009 |
| 2026-10-01 | 2.000000 | 2.809222 |
| 2026-11-01 | 2.224000 | 3.224000 |

Each date uses the median of all five CEX midpoints after translating USDT quotes with the historical USDT/USD Chainlink answer. Coinbase USD is valued at face. The common marginal price floors are 1%, 2%, 5%, 10% and 20% below that median. Each CEX contributes its captured bids at or above the same USD floor. The V2 calculation solves for the maximum SKY input whose marginal swap output still meets that floor, including the pool's 0.3% fee and integer output rounding.

| Marginal band | Median combined proceeds across 12 observations, USD value | Dates with a captured lower bound |
|---|---:|---:|
| 1% | 414,742 | 0 |
| 2% | 738,050 | 0 |
| 5% | 822,474 | 0 |
| 10% | 979,287 | 4 |
| 20% | 1,269,930 | 10 |

Bybit's 200-level snapshots cause every lower-bound flag. Its book ends above the common floor on four dates at 10% and ten dates at 20%. The retained amount contributes to the total and the uncaptured deeper bids remain unknown. The other five venues reach the requested floor in every monthly observation. The 10% and 20% summary statistics therefore combine complete captured bands with identified lower bounds. [Venue-level calculations](venue_bands.csv)

Native settlement remains USDT for OKX, Gate, Bybit and Binance, USD for Coinbase, and USDS for V2. The CSV preserves each component and translates USDT and USDS to a common USD valuation. This conversion does not simulate a stablecoin-to-USD trade. CEX taker fees, gas, withdrawals and cross-venue transfers are excluded. Visible bids can cancel and these static observations leave subsequent replenishment unmeasured.

The historical FX answers are read from the same Ethereum block as the pool reserves. Their publication timestamps are older than that block. USDT answers are 16,128–50,400 seconds old and USDS answers are 1,956–71,304 seconds old. These ages are explicit in the coverage table. The 60-second matching rule applies to the book and chain-state observations, while the FX valuation uses the latest recorded answer available at that chain state.

The cohort contains 12 monthly point observations with no excluded monthly date. It does not fill the intervening days. V3 remains separate because its saved observations have different timestamps.

The collector reuses `desk_books()` and `pool_at_usd_floor()` from `scripts/sky_daily_depth_history.py`, the saved Tardis snapshots, and `matched/midnight_chain.json`. Run `.venv/bin/python scripts/sky_monthly_extended_depth.py` from the repository root. It performs no downloads or transactions. The outputs include [60 cohort rows](monthly_extended.csv), [360 source rows](venue_bands.csv), [summary statistics](summary.csv), [coverage](coverage.csv), [source hashes](source_manifest.json) and the extracted inputs in `selected_sources.json.gz`. Validation reconciles SKY quantities, native proceeds and USD values across all six venues, and checks the V2 output and marginal boundary with integer arithmetic. [Validation result](validation.json)
