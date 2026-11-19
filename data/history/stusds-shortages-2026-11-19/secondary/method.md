# stUSDS secondary exit depth during vault liquidity shortages

The comparison covers 2025-11-19T03:37:11+00:00 through 2026-11-19T03:37:11+00:00. It contains 8,761 hourly targets and 68,136 actual historical Curve quotes. Every quote matches the independent integer StableSwap calculation. The block grid is shared with the exact primary-redemption-capacity study.

Amounts called 10,000, 100,000 and 1 million are USDS-denominated NAV notionals. Each input is the integer stUSDS share quantity at or immediately below the chosen NAV. The denominator is the actual same-block stUSDS previewRedeem result for that input. The additional 1 USDS size measures a small-trade reference. These prices include Curve fees and price impact. Gas, MEV and a subsequent USDS-to-USDC conversion are outside this comparison.

The main pool pays USDS directly. The secondary pool pays sUSDS, which is a counterasset in this route. Its historical output is converted with an actual same-block sUSDS previewRedeem call. Its pool holder has enough maxRedeem capacity to cover every quoted output. These are contract quotes and capacity checks. A full two-hop transaction is outside the annual reconstruction.

The three regimes are mutually exclusive. They represent at least 100,000 USDS of global primary redemption capacity, positive capacity below that level, and exactly zero capacity. They describe the capacity threshold and do not classify overall credit quality. The capacity data come from a synthetic sufficiently funded holder with no changes to global protocol state.

| Primary capacity | Main-pool quote observations | 100k recovery median | Recovery p10 | Observations within 1% of NAV |
|---|---:|---:|---:|---:|
| At least 100k | 8,071 | 99.9500% | 99.8404% | 99.9752% |
| Positive and below 100k | 131 | 99.8961% | 99.7818% | 100.0000% |
| Exactly zero | 304 | 99.7572% | 97.9983% | 78.2895% |

Before the ongoing episode, all 162 sampled main-pool zero-capacity observations allowed a 100,000 USDS NAV exit within 1%. Their median recovery was 99.8723%. The ongoing under-100k episode began at block 26,403,326 on 2026-11-13T03:23:35+00:00. Its 145 hourly quotes have a median 100k recovery of 99.0726%, compared with 99.8678% over the preceding seven days. 54.48% of current-episode observations meet the 1% floor.

For a 100k exit, shortfalls beyond 1% are concentrated in the current episode. Larger sales faced limits earlier. Before the current episode, only 65.43% of sampled 1 million NAV exits during exact-zero capacity met the 1% floor. Their recovery p10 was 85.3845%. None of the current episode's 145 sampled 1 million exits meet that floor, and their median recovery is 40.5930%.

This is an observational comparison. Both vault utilization and secondary-market pricing can respond to the same flows and risk expectations. A causal estimate would require controlling for those joint drivers.

| Current NAV input | Main Curve USDS proceeds | Main recovery | Secondary Curve USDS redemption value |
|---|---:|---:|---:|
| 10,000 | 9,749.65 | 97.4965% | 20.04 |
| 100,000 | 95,939.62 | 95.9396% | 20.04 |
| 1,000,000 | 220,297.74 | 22.0298% | 20.04 |

The latest main-pool USDS reserve is 222,011.41. The secondary pool holds counterassets worth 20.05 USDS. The secondary pool historically held substantial liquidity, so it remains in the annual comparison. During the 8,506 hours with both pools deployed, it provided a better 100k single-pool exit in 5 observations.

Each size starts from the original block state. The best single-pool series chooses one of the two alternative outputs. Its scope covers those two independently measured routes. Historical aggregator, RFQ and v4 liquidity, split-pool optimization and a continuous maximum-size search fall outside this reconstruction. The 1% indicators establish whether each sampled trade size meets the floor.

Main-pool reserve attribution is measured from actual TokenExchange, AddLiquidity and removal events. ERC20 USDS transfers and endpoint admin balances reconcile the available reserve to the wei.

| Window | Starting USDS reserve | Ending reserve | Net swaps into pool | Net LP flows into pool | Other reserve adjustment |
|---|---:|---:|---:|---:|---:|
| Trailing 7 days | 864,649.26 | 222,011.41 | -1,062,401.77 | 422,977.77 | -3,213.84 |
| Trailing 30 days | 1,274,055.80 | 222,011.41 | -1,339,770.26 | 291,113.18 | -3,387.31 |
| Current exact shortage episode | 863,132.95 | 222,011.41 | -1,015,388.11 | 377,448.24 | -3,181.67 |

Net selling removed USDS from the main pool during the current episode while LP flows added USDS. The remaining reserve adjustment combines other ERC20 transfers with the change in admin balances. Exact component values and the reconciliation identity are retained in reserve_flows_summary.json. This accounting separates actual swap flows from LP cash withdrawal.

The main pool first existed at block 23,906,029. The secondary pool first existed at block 23,899,524. Earlier observations have missing quotes. A failed quote would also remain explicitly unavailable. A pool with a very poor but successfully returned price remains in the sample. Different deployment dates create different denominators when comparing the main series with the best single-pool series. Hourly observations measure the sampled distribution. The companion study captures short episodes and reopenings between those samples.

The latest uninterrupted hourly shortage begins earlier than the exact episode because brief reopenings occur between hourly targets. Recent-episode comparisons use the exact Nov13 start. The requested preceding-365-day comparison is limited by the available one-year archive window, and its first and last actual sample times are saved beside its observation count.

The archive read functions, output-fee calculation and reserve accounting are described by [Curve integration documentation](https://docs.curve.finance/developer/integration/stableswap-ng/), the [StableSwap-NG views source](https://docs.curve.finance/developer/stableswap-exchange/stableswap-ng/utility_contracts/views), and the [pool balance implementation](https://docs.curve.finance/developer/amm/stableswap-ng/overview/). The NAV and primary withdrawal constraints follow the [Sky stUSDS source](https://github.com/sky-ecosystem/stusds/blob/master/src/StUsds.sol). Actual historical RPC responses determine every numeric result here.

Run the collector after the companion capacity grid exists.

```bash
.venv/bin/python scripts/stusds_shortage_secondary.py --collect --summarize --flows --validate --report
```

Offline regeneration uses the retained quotes and flow evidence.

```bash
.venv/bin/python scripts/stusds_shortage_secondary.py --summarize --validate --report
```

All 20 saved validation checks pass. Raw hourly RPC results, fixed-size quotes, regime statistics and event evidence are retained in this directory.
