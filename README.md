# stUSDS liquidity research

**Read [REPORT.md](REPORT.md)** for the decision memo, one-year plots, longest withdrawal lockups, credit analysis, DEX execution sizes and leverage scenarios.

Private research for Unstable Capital. The original annual study is anchored to Ethereum finalized block **26,424,638**, **2026-11-16 02:37:11 UTC**. Later follow-up snapshots and live API quotes carry separate timestamps. Annual coverage is **2025-11-16 through 2026-11-16**; a separate 30-day dataset preserves the recent liquidity-crunch detail. Markets and pools created later have explicit missing history before deployment.

## Contents

| Artifact | Contents |
|---|---|
| [Decision memo](REPORT.md) | All trade questions, conclusions, plotted evidence and execution constraints |
| [Sky credit](reports/sky_credit.md) | Underlying debt, collateral, cash-flow history, governance, loss mechanism and exact withdrawal durations |
| [Morpho financing](reports/morpho_leverage.md) | Every Ethereum stUSDS market, funding history, rates, oracle configuration and leverage stress |
| [DEX execution](reports/dex_execution.md) | Both historical Curve venues, prices, TVL, current sized quotes, aggregators and CEX checks |
| [PSM and SKY depth](reports/psm_and_collateral_depth.md) | Stablecoin conversion reserves and sized SKY sale-depth evidence |
| [Redemption and finer sizing follow-up](reports/followup_sizing_and_redemption.md) | Why the PSM cannot bypass stUSDS redemption, episode dates, 29 purchase sizes and ten aggregator allocations |
| [SKY market value and liquidation](reports/sky_market_value.md) | One-year outstanding-token value, actual pledged collateral, debt, individual thresholds and scoped liquidation history |
| [Sky rate mechanism](reports/sky_rate_mechanism.md) | Off-chain policy versus on-chain limits, keeper activation and separately timestamped latest rates |
| [Curve fees and spread](reports/curve_fees_and_spread.md) | Measured fees in each direction and decomposition of NAV discounts into fees and invariant pricing |
| [SKY CEX depth](reports/sky_cex_depth.md) | Fourteen spot order books, CoinGecko venue discovery, bid-depth and conditional recovery calculations |
| [Other lenders and chains](reports/lending_crosschain.md) | Primary registries and contract checks across major EVM and Solana lending protocols |
| [Alternative stUSDS exits](reports/stusds_exit_venues.md) | Curve, Uniswap v4, limit orders and aggregator/solver quote status |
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

The exact withdrawal checks query every block in the hourly candidate episodes plus their boundaries. An unscanned episode is shorter than the hourly grid gap, which is below the reported maximum. This establishes the longest **end-of-block** capacity episode within the year; it does not reconstruct transient intrablock liquidity or a particular investor's ability to win competing withdrawals.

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

No private keys, token approvals, signed transactions or fund transfers are part of this repository. Morpho accrual and synthetic-holder withdrawal reads use only temporary `eth_call` state. Full trade-bundle simulation is outside this study.

## Methods and licensing

Primary historical prices are actual contract quotes at explicit block numbers, not chart-provider candles. DEX asset values marked at NAV are distinguished from stablecoin inventory and executable proceeds. Stored Morpho debt is virtually accrued before rate evaluation. Supply APY, borrow APY, realized NAV growth, instantaneous annualized carry and conditional return scenarios are labeled separately.

Protocol source copies in `data/raw/*sources/` retain upstream SPDX notices, license files and provenance manifests. Their original licenses apply. Research code, analysis and account-independent public-chain observations are private repository content; no broader redistribution license is granted here.
