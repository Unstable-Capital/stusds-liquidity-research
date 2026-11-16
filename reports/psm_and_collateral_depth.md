# Redemption route and SKY collateral sale depth

The stUSDS withdrawal bottleneck is separate from the USDS-to-USDC conversion facility. At Ethereum block **26,424,638 (2026-11-16 02:37:11 UTC)**, LitePSM holds **2,667,289,991 USDC** in its pocket and **790,036,257 DAI** in its conversion buffer. Both swap directions are enabled and both fees are zero. These balances are sufficient for the user's contemplated stablecoin conversion sizes at this snapshot, subject to intervening transactions. They do **not** give stUSDS holders an unconditional claim on PSM cash.

## What the PSM does

The deployed [USDS wrapper](https://etherscan.io/address/0xA188EEC8F81263234dA3622A406892F3D630f98c#code) internally converts USDS/DAI and routes to [LitePSM](https://etherscan.io/address/0xf6e72Db5454dd049d0788e411b06CfAF16853042#code). USDC inventory is held at `0x37305b1cd40574e4c5ce33f8e8306be057fd7341`. We read `pocket()`, `tin()`, `tout()`, `buf()`, the actual token balances, and the pocket's spending allowance at every hourly block. The accounting and route are described in [Sky's LitePSM guide](https://developers.skyeco.com/guides/psm/litepsm/) and [Spark's contract reference](https://docs.spark.finance/dev/integration-guides/litepsm/contract-reference).

The primary exit has two gates:

1. Redeem stUSDS for USDS within the stUSDS module's global withdrawal capacity, also limited by the holder's shares.
2. Swap the resulting USDS for USDC through the PSM, within its inventory and fee settings.

At the research snapshot, the first gate is shut and the second is open. A large PSM reserve cannot bypass a rejected stUSDS redemption. A secondary exit transfers existing stUSDS to another buyer, generally using Curve's USDS inventory, after which the received USDS can pass through the PSM.

The stUSDS deposit is economically segregated risk capital. It increases the capital available to support the SKY borrowing debt ceiling. The underlying system uses Vat debt issuance; it is not a simple transfer of the same deposited USDC from a savings account to a borrower. Physical USDS held by the stUSDS contract can remain substantial while its redemption capacity is zero. See the [contract accounting analysis](sky_credit.md).

## PSM history

Over the last 30 days, USDC inventory decreased from **4.193 billion** to **2.667 billion**, with hourly sampled reserves between **2.574 billion and 4.248 billion**. Neither swap direction was disabled at any of the 721 hourly observations. This is inventory evidence, not a claim about the entire Sky balance sheet or a guarantee of future liquidity.

![One-year PSM balances](../figures/psm_reserves_1y.png)

[One-year hourly CSV](../data/processed/psm_hourly_1y.csv) · [30-day detail](../figures/psm_reserves.png) · [Snapshot and month summary](../data/processed/psm_summary.json)

## SKY collateral is much less liquid than its marked value

The largest discovered SKY pool is the [Uniswap V2 SKY/USDS pair](https://etherscan.io/address/0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c#code). Its token identities and Uniswap factory were verified on-chain. At the same block it holds **74.635 million SKY** and **4.038 million USDS**, implying a reserve spot of **0.05409756 USDS per SKY**. We reconstruct its one-year reserve history and constant-product quotes, including the 0.3% trading fee, using [Uniswap's documented pricing mechanics](https://developers.uniswap.org/docs/protocols/v2/concepts/pricing).

![SKY price and USDS inventory over one year](../figures/sky_depth_1y.png)

The dashed $0.025 line is the **current** lending-oracle cap shown as a reference, not a claim that this cap applied unchanged throughout the year. The series is this pool's reserve spot, not a consolidated fair-value oracle.

To assess liquidity outside that one pool, the saved live Kyber API responses quote SKY sales across multiple venues. Their reference notional uses the fixed-block V2 spot; API quotes were fetched later and are indicative, not transaction simulations. Consequently the shortfall includes pool fees, price impact, and small time/basis differences.

| SKY sale notional at reference spot | Indicative USDC proceeds | Shortfall from reference value |
|---:|---:|---:|
| $10,000 | $9,949 | 0.51% |
| $50,000 | $49,582 | 0.84% |
| $100,000 | $98,784 | 1.22% |
| $250,000 | $243,916 | 2.43% |
| $500,000 | $477,160 | 4.57% |
| $1 million | $913,523 | 8.65% |
| $2 million | $1.631 million | 18.44% |
| $5 million | $2.898 million | 42.04% |
| $10 million | $3.655 million | 63.45% |
| $50 million | $4.814 million | 90.37% |

These are independent quotes against each contemporaneous initial state. They cannot be added together. A future liquidation wave would occur under different prices, pool reserves, LP behavior, arbitrage and possibly external capital. This table is neither a prediction of liquidation recoveries nor a complete inventory of centralized/OTC SKY liquidity.

The practical inference is narrower: **current marked SKY collateral value cannot be treated as cash recoverable at that price**. The debt book is approximately $161.7 million, whereas even a $1 million immediate sale produces material price impact. The current debt-bearing collateral has market-price coverage, but borrower concentration, discretionary liquidation, and sale-depth risk remain material. A zero historical loss count does not remove them.

## Reproduction

Run `scripts/psm_reserves.py` and `scripts/sky_depth.py` for the 30-day snapshot. Use `--suffix _1y` for annual data; `scripts/sky_depth.py --suffix _1y --skip-live` reuses only pinned historical RPC data and avoids refreshing live quotes. The annual scripts use `data/blocks_1y.csv` and `data/snapshot_1y.json`. Raw results, ABI signatures, metadata and public API responses are retained in `data/raw/psm_*` and `data/raw/sky_depth_*`; no RPC credentials are stored.
