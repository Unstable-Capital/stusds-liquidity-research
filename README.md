# stUSDS liquidity research

**Read [REPORT.md](REPORT.md)** for the decision memo, one-year plots, longest withdrawal lockups, credit analysis, DEX execution sizes and leverage scenarios.

**Every stUSDS withdrawal shortage through 20 November.** The report traces what depleted and replenished the vault in each episode since first funding, how long each reopening lasted, and which SKY and stUSDS exchanges have historical depth data. [Research memo and chart](reports/stusds_liquidity_drains_2026-11-20.md) · [Transaction-by-transaction evidence for each episode](reports/stusds_liquidity_drain_episodes_2026-11-20.md)

**Why stUSDS utilization hit 100%.** Suppliers redeemed a net 21.85m USDS on 29–30 October and 17.15m on 9–10 November. No new loans were drawn during either wave. [Withdrawal attribution, recovery timeline and chart](reports/stusds_utilization_spikes_2026-11-19.md)

**The founder-linked Sky loans.** The rune.eth Safe owed 77.08m USDS across four vaults on 19 November, including debt that originated in 2024. Its latest draw was 1m on 26 October. [Borrowing timeline, dashboard reconciliation and chart](reports/sky_founder_loan_2026-11-19.md)

**Borrowing against stUSDS, 19 November.** At 06:57 UTC, Ethereum Morpho offered 89,854.87 USDS and 20,703.44 USDT. The main USDC market was fully drawn. [Other lending markets, tested loan sizes and rates](reports/stusds_collateral_lending_markets_2026-11-19.md)

**What happened during stUSDS withdrawal shortages?** In earlier sub-100k periods, all 290 observed 100k-NAV main Curve sales cleared 99% of NAV. During the six-day November shortage, 79 of 145 cleared it. At 04:49 UTC on 19 November the same trade returned 96,715 USDS. The report compares SKY collateral depth, attributes changes in pool reserves, and traces what USDS and stUSDS holders own. [Shortage history, token mechanics and charts](reports/stusds_and_sky_during_withdrawal_shortages_2026-11-19.md)

**One year of SKY collateral depth.** Three CEX books and Ethereum’s SKY/USDS pool yielded a median **$422,484 at a 2% marginal price drop** across 362 matched days. Adding Binance and Coinbase on the 12 dates with six-venue coverage gave a **$738,050** median at 2%. The report includes coverage at five price floors, the hourly and daily Ethereum series, and instructions for collecting books. [Historical SKY sell depth and plots](reports/sky_depth_history_2026-11-19.md)

**stUSDS exit at 04:18 UTC, 19 November 2026.** The main Morpho USDC oracle marked one share at **1.08693037 USDC**. The best verified 10,000-share sale was **2.13% below Sky NAV**. The small Curve stUSDS/sUSDS pool met a 1% limit for **2.849 shares before gas**. [Morpho oracles, exit simulations and pool sizing](reports/stusds_oracle_and_one_percent_exit_2026-11-19.md)

**Broader liquidity snapshot, 19 November 2026 at 03:32–03:45 UTC.** The 20% price floor supported about **74.72m SKY for $3.48m** across 27 exchange books and Ethereum DEX routes. Borrowers pledged 9.149bn SKY against 161.947m USDS. The study also shows the buy and sell price of identical stUSDS shares and walks both a $200m collateral sale and the whole loan book. [SKY depth, stUSDS sale prices, simulations and charts](reports/sky_exit_depth_2026-11-19.md)

**Earlier router comparison at 02:59 UTC.** Selling 175,000 stUSDS returned 181,534.88 USDC through Kyber versus 164,889.82 through ParaSwap in same-block simulations. Kyber accessed additional limit-order liquidity. [stUSDS to USDC router audit](reports/stusds_to_usdc_2026-11-19.md)

**New: [episode-by-episode backtest](reports/episode_backtest.md)** covers all 107 periods below 100k of withdrawal capacity, optimized historical purchases, financing after market impact, first full-position redemption, profit attribution and APY. It includes four additional chart sets and complete per-period tables.

Private research for Unstable Capital. The original annual study is anchored to Ethereum finalized block **26,424,638**, **2026-11-16 02:37:11 UTC**. Later follow-up snapshots and live API quotes carry separate timestamps. Annual coverage is **2025-11-16 through 2026-11-16**; a separate 30-day dataset preserves the recent liquidity-crunch detail. Markets and pools created later have explicit missing history before deployment.

## Contents

| Artifact | Contents |
|---|---|
| [Where to borrow against stUSDS](reports/stusds_collateral_lending_markets_2026-11-19.md) | Current variable and fixed markets, size-dependent borrow rates, independent protocols and cross-chain checks |
| [Liquidity during stUSDS withdrawal shortages](reports/stusds_and_sky_during_withdrawal_shortages_2026-11-19.md) | Every shortage, Curve exit by size, underlying SKY sale depth, recent fund flows, and what pledges and funds each loan |
| [One year of SKY depth](reports/sky_depth_history_2026-11-19.md) | Exchange archives, spot bid books, Ethereum V2 and V3 price boundaries, common-reference history, figures and collection |
| [Morpho oracles and a 1% stUSDS exit](reports/stusds_oracle_and_one_percent_exit_2026-11-19.md) | Oracle formulas by loan asset, executable Curve size, gas and two timed router checks |
| [SKY and stUSDS exit depth on 19 November](reports/sky_exit_depth_2026-11-19.md) | Five price-drop bands, native settlement currencies, full collateral-sale stresses, matched stUSDS buy and sell prices |
| [Decision memo](REPORT.md) | All trade questions, conclusions, plotted evidence and execution constraints |
| [Sky credit](reports/sky_credit.md) | Underlying debt, collateral, cash-flow history, governance, loss mechanism and exact withdrawal durations |
| [Morpho financing](reports/morpho_leverage.md) | Every Ethereum stUSDS market, funding history, rates, oracle configuration and leverage stress |
| [DEX execution](reports/dex_execution.md) | Both historical Curve venues, prices, TVL, current sized quotes, aggregators and CEX checks |
| [USDC redemption since USDS launched](reports/psm_and_collateral_depth.md#ethereum-usdc-redemption-since-usds-launched) | Daily shared PSM capacity, the legacy DAI migration and independent Curve quotes |
| [PSM and SKY depth](reports/psm_and_collateral_depth.md) | Stablecoin conversion reserves and sized SKY sale-depth evidence |
| [Redemption and finer sizing follow-up](reports/followup_sizing_and_redemption.md) | Why the PSM cannot bypass stUSDS redemption, episode dates, 29 purchase sizes and ten aggregator allocations |
| [SKY market value and liquidation](reports/sky_market_value.md) | One-year outstanding-token value, actual pledged collateral, debt, individual thresholds and scoped liquidation history |
| [Sky rate mechanism](reports/sky_rate_mechanism.md) | Off-chain policy versus on-chain limits, keeper activation and separately timestamped latest rates |
| [Curve fees and spread](reports/curve_fees_and_spread.md) | Measured fees in each direction and decomposition of NAV discounts into fees and invariant pricing |
| [SKY CEX depth](reports/sky_cex_depth.md) | Fourteen spot order books, CoinGecko venue discovery, bid-depth and conditional recovery calculations |
| [Other lenders and chains](reports/lending_crosschain.md) | Primary registries and contract checks across major EVM and Solana lending protocols |
| [Alternative stUSDS exits](reports/stusds_exit_venues.md) | Curve, Uniswap v4, limit orders and aggregator/solver quote status |
| [Historical episode backtest](reports/episode_backtest.md) | Each episode's entry size, leverage, equity, holding period, net profit, APY and fee/interest attribution |
| [Backtest execution audit](reports/backtest_execution_scope.md) | Historical callback entry/repayment simulations, one-unit conversion rounding and gas evidence |
| [19 November router comparison](reports/router_quote_audit_2026-11-19.md) | KyberSwap/ParaSwap price and output by size, actual router simulations, mint versus Curve routing, fees and freshness |
| [Latest stUSDS sale comparison](reports/stusds_to_usdc_2026-11-19.md) | stUSDS → USDC only, sizes in actual shares, fresh quotes and nine complete-router simulations |
| `data/backtest/` | Full-year block capacity scan, historical entry quotes, exact interest replay, all financing combinations and result CSVs |
| `data/processed/` | CSV time series, current snapshots, positions, episodes, quote ladders and scenarios |
| `data/raw/` | RPC results, event logs, public API responses, source provenance and licenses |
| `figures/` | Exportable PNG and SVG plots; the Markdown reports embed PNGs |
| [Validation](data/validation.json) | Cross-dataset consistency, accounting, provenance and report-link checks |

The Markdown reports use relative image links and render on GitHub or in a local Markdown viewer. Retain the directory structure when downloading the report. Individual figures are also available as SVG for zooming or export.

## Environment

Python **3.12** was used. Install the exact observed dependencies with:

```bash
uv venv .venv
uv pip sync --python .venv/bin/python requirements.lock
export PYTHONPATH="$PWD"
```

`requirements.txt` describes direct dependency ranges; `requirements.lock` contains exact package versions used for this run. `common/research_rpc.py` uses the existing private local Ethereum archive at loopback by default. It permits only read methods and sanitizes provider errors. The broader lending follow-up uses the existing external private Alchemy configuration for Base, Arbitrum, Optimism and Gnosis. Credentials are neither copied nor committed.

## Reproduce the fixed snapshot

Run from the repository root with `PYTHONPATH` set as above. Existing `data/snapshot.json` fixes the end block; it is **not** automatically replaced. Source manifests and discovery metadata are already retained.

```bash
# Exact hourly block grids; --refresh is deliberately omitted.
.venv/bin/python scripts/snapshot.py
.venv/bin/python scripts/snapshot.py --days 365 --suffix _1y

# Underlying SKY credit, annual history, borrower health and exact durations.
.venv/bin/python scripts/sky_collect.py
.venv/bin/python scripts/sky_year.py
.venv/bin/python scripts/sky_config.py
.venv/bin/python scripts/sky_zero_scan.py
.venv/bin/python scripts/sky_capacity_scan.py
.venv/bin/python scripts/sky_episode_recoveries.py
.venv/bin/python scripts/sky_credit_health.py
.venv/bin/python scripts/sky_plot.py

# Morpho state, complete market registry, funding history and checks.
.venv/bin/python scripts/morpho_collect.py
.venv/bin/python scripts/morpho_collect.py --year
.venv/bin/python scripts/morpho_registry.py
.venv/bin/python scripts/morpho_verify.py
.venv/bin/python scripts/morpho_carry_stress.py
.venv/bin/python scripts/morpho_plot.py
.venv/bin/python scripts/morpho_year_analysis.py

# Curve historical prices, depth, both annual venues and factory checks.
.venv/bin/python scripts/dex_collect.py
.venv/bin/python scripts/dex_events.py
.venv/bin/python scripts/dex_capacity.py
.venv/bin/python scripts/dex_factories.py
.venv/bin/python scripts/dex_v4.py
.venv/bin/python scripts/dex_year.py
.venv/bin/python scripts/dex_year_secondary.py
.venv/bin/python scripts/dex_plots.py
.venv/bin/python scripts/dex_plot_year.py
.venv/bin/python scripts/dex_validate.py

# PSM reserves and SKY pool depth.
.venv/bin/python scripts/psm_reserves.py
.venv/bin/python scripts/psm_reserves.py --suffix _1y
.venv/bin/python scripts/sky_depth.py --skip-live
.venv/bin/python scripts/sky_depth.py --suffix _1y --skip-live

# Additional fixed-snapshot valuation, rate and sizing studies.
.venv/bin/python scripts/sky_market_value.py --reuse
.venv/bin/python scripts/sky_rate_mechanism.py --block 26424862
.venv/bin/python scripts/followup_sizing.py --skip-api
.venv/bin/python scripts/curve_fee_analysis.py
.venv/bin/python scripts/validate_followup.py
.venv/bin/python scripts/sky_cex_depth.py
.venv/bin/python scripts/stusds_exit_venues.py --reuse
.venv/bin/python scripts/lending_crosschain.py --summary-only

# Position sizing and conditional funding/return scenarios.
.venv/bin/python scripts/strategy_scenarios.py
.venv/bin/python scripts/risk_plots.py
.venv/bin/python scripts/validate.py
```

The initial exact-duration checks refined hourly candidate episodes and bounded any unscanned episode by the hourly grid gap. The later backtest scans **every one of the 2,615,833 blocks** in the year, finding 107 under-100k episodes and 100 strict-zero intervals. It does not reconstruct transient intrablock liquidity or guarantee priority over competing withdrawals.

The episode backtest reuses retained historical reads. To rebuild its derived results:

```bash
.venv/bin/python scripts/backtest_episodes.py --index-only
.venv/bin/python scripts/backtest_entries.py --workers 4
.venv/bin/python scripts/backtest_episodes.py --entry-exits-only
.venv/bin/python scripts/backtest_financing.py --prepare --prepare-oracles --validate
.venv/bin/python scripts/backtest_gas_calibration.py
.venv/bin/python scripts/backtest_results.py --portfolio
.venv/bin/python scripts/backtest_report.py
.venv/bin/python scripts/validate_backtest.py
.venv/bin/python scripts/validate.py
```

Omit `--index-only` to recollect missing annual capacity chunks. The derived 69MB state index under `data/backtest/episodes/cache/` is ignored by Git and reconstructs from committed gzip chunks. SciPy is optional for the allocation helper; this run used its disclosed ordered marginal allocation and exact integer verification. `backtest_results.py` enumerates funded-market subsets before comparing leverage after entry costs. The execution-probe source, compiled runtime and reproduction script are linked in the execution audit; their temporary state overrides do not submit a transaction.

## Refresh live discovery or start a new analysis

The following commands query current public APIs. Their responses are live evidence, separate from pinned historical calls:

```bash
.venv/bin/python scripts/dex_discover.py
.venv/bin/python scripts/dex_aggregators.py
.venv/bin/python scripts/sky_depth.py
.venv/bin/python scripts/morpho_collect.py --discover
.venv/bin/python scripts/sky_cex_depth.py --refresh
.venv/bin/python scripts/stusds_exit_venues.py
.venv/bin/python scripts/lending_crosschain.py --refresh-api --block 26424862
```

To move the historical anchor, use `scripts/snapshot.py --refresh` and then regenerate the annual grid and dependent datasets. Preserve the existing snapshot before doing so if comparisons are needed. Source addresses, pool deployments and literal dates in some plot annotations are specific to this study and must be reviewed for a new run. The Markdown interpretation is an analyst-written artifact and does not update automatically when data changes. Re-running live SKY quotes overwrites the corresponding quote artifact; use `--skip-live` for historical reserve reproduction.

No private keys, on-chain token approvals, signed transactions or fund transfers are part of this repository. Morpho accrual, synthetic-holder withdrawals and selected complete historical callback probes use only temporary `eth_call` state. The probes cover specified single-market entry/exit routes; every cross-market historical portfolio and a current production execution bundle are not EVM-simulated.

## Methods and licensing

Primary historical prices are actual contract quotes at explicit block numbers, not chart-provider candles. DEX asset values marked at NAV are distinguished from stablecoin inventory and executable proceeds. Stored Morpho debt is virtually accrued before rate evaluation. Supply APY, borrow APY, realized NAV growth, instantaneous annualized carry and conditional return scenarios are labeled separately.

Protocol source copies in `data/raw/*sources/` retain upstream SPDX notices, license files and provenance manifests. Their original licenses apply. Research code, analysis and account-independent public-chain observations are private repository content; no broader redistribution license is granted here.
