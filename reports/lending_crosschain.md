# stUSDS lending venues beyond Ethereum Morpho

**16 November 2026 snapshot.** The [19 November follow-up](stusds_collateral_lending_markets_2026-11-19.md) checks additional protocols and fixed-rate markets, and tests the cash that can be borrowed after the main USDC market was fully drawn.

**No additional usable stUSDS-backed stablecoin borrowing venue was identified in the protocol registries and on-chain checks below.** The actionable markets remain the three funded Ethereum Morpho markets borrowing USDC, USDS or USDT. Moving to another chain did not reveal another verified financing source for this specific token.

One additional Euler vault genuinely holds the right token as its underlying asset, but it is empty and unreviewed. None of the 905 indexed Ethereum Euler debt vaults checked on-chain permits borrowing against either that wrapper or stUSDS directly. It therefore adds no observed borrowing capacity.

This is a scoped discovery result, not proof that no permissionless market or third-party wrapper exists anywhere. Solana is included through the Kamino, Save/Solend and Jupiter Lend registries. Off-Ethereum contract checks use the user's paid Alchemy connection; Ethereum checks use the local archive. No transactions were submitted.

## Token identity and bridge checks

The target is Sky's Ethereum stUSDS at **`0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9`**, an ERC-4626 share over USDS. Sky's [stUSDS deployment documentation](https://developers.skyeco.com/protocol/tokens/stusds/) lists its native token/vault on Ethereum. The Morpho asset registry's cross-chain search returns exactly this asset on Ethereum and no second deployment named stUSDS.

A listing for USDS, sUSDS, Angle stUSD, stcUSD, or another similarly named token does not establish stUSDS collateral support. In particular, Sky's [Solana bridge documentation](https://developers.skyeco.com/guides/skylink/usds-ethereum-solana-bridge/) identifies **USDS**, mint `USDSwr9ApdHk5bvJKMjzff41FfuX8bSxdKcR81vTwcA`. That mint appears in the Solana lending data, but it represents USDS, not shares in the stUSDS risk-capital vault. No canonical or independently verified bridged stUSDS mint was identified in the searched sources.

Native deployment documentation alone cannot rule out arbitrary bridge wrappers. Here the native address check is combined with searches of underlying token addresses, symbols and names in multiple lending registries. Any future candidate on another chain needs an origin-token/bridge mapping and redemption-path verification before its liquidity can be counted.

## What was checked

| Protocol | Registry scope | Result for stUSDS | Independent on-chain checks |
|---|---|---|---|
| Morpho Blue | 15 networks; five stUSDS markets returned | Three funded Ethereum markets; two dormant Ethereum markets | All five markets use the verified Ethereum token; current debt and rates recomputed after virtual accrual |
| Aave V3 | 24 markets on 21 mainnet chains; 317 reserve entries | No matching reserve | Eight pools / 152 reserve entries across Ethereum, Base, Arbitrum, Optimism and Gnosis |
| SparkLend | Ethereum and Gnosis | No matching reserve | Both pools; 29 reserve entries |
| Euler V2 | 2,514 indexed EVK vaults on ten chains, including visible, warning, hidden and pending-review entries | One empty Ethereum estUSDS wrapper | Its underlying and zero balances verified; 1,810 permission reads across 905 Ethereum vaults all return zero |
| Fluid | 292 vaults on Ethereum, Arbitrum, Base, Plasma, Polygon and BSC | No matching collateral | Registry evidence only |
| Compound V3 | 18 Comets on Ethereum, Base, Arbitrum and Optimism | No matching collateral among 135 entries | All 18 collateral lists read on-chain |
| Curve Lend | 105 distinct controllers on Ethereum, Arbitrum, Optimism, Sonic and Fraxtal | No matching collateral | All 55 Ethereum lending controllers checked |
| Curve crvUSD mint | Nine Ethereum controllers | No matching collateral | All nine collateral-token views checked |
| Silo's current app | 23 borrow routes in 21 displayed markets on six chains | No matching collateral | Registry evidence only; legacy and unlisted markets not exhausted |
| Kamino Lend | 52 Solana markets; 298 reserve entries | No matching stUSDS mint/name | API evidence only |
| Save/Solend | 209 returned Solana markets; 604 reserve entries | No matching stUSDS mint/name | API evidence only |
| Jupiter Lend | 88 Solana borrowing vaults | No matching stUSDS mint/name | API evidence only |

Morpho's 15 reported networks are Ethereum, Base, Katana, HyperEVM, Arbitrum, Polygon, Unichain, Optimism, World Chain, Monad, Stable, Tempo, Robinhood Chain, Arc and X Layer. Euler's ten are Ethereum, Arbitrum, Base, Monad, HyperEVM, BSC, Unichain, Plasma, Avalanche and Linea. Silo's current app returned routes on Ethereum, Sonic, Avalanche, Injective, Pharos and XDC. Complete chain lists and counts are in the [coverage CSV](../data/processed/lending_crosschain_registry_coverage.csv).

The searches used the protocols' primary interfaces: [Morpho GraphQL](https://api.morpho.org/graphql), [Aave GraphQL](https://api.v3.aave.com/graphql), [Euler's documented data API](https://docs.euler.finance/build/data-querying/), [Fluid's vault endpoint](https://api.fluid.instadapp.io/v2/1/vaults), [Curve's API documentation](https://prices.curve.finance/feeds-docs), [Silo's app](https://app.silo.finance/borrow), [Kamino's API](https://api.kamino.finance/v2/kamino-market), [Save's documented API](https://dev.solend.fi/docs/api/), and [Jupiter's borrowing-vault endpoint](https://lite-api.jup.ag/lend/v1/borrow/vaults). Compound contract addresses come from its [deployment registry at commit f766f515](https://github.com/compound-finance/comet/tree/f766f51583c23acc33b2a7824654ef2029a96804/deployments); Spark addresses come from its [official registry](https://github.com/sparkdotfi/spark-address-registry).

The DefiLlama discovery cross-check covered 15,293 yield-pool entries. Its six stUSDS matches were all on Ethereum: Sky itself, three Morpho collateral entries, Curve and a Beefy vault over Curve. The Curve/Beefy entries establish liquidity-pool exposure, not another independent lending venue. This third-party index is supplementary discovery evidence; the positive lending findings above use direct protocol data.

## Why the Aave proposal does not establish a live market

There was an [Aave onboarding proposal](https://governance.aave.com/t/arfc-onboard-stusds-to-aave-v3-core-instance/23028), but ACI's October 17, 2025 follow-up recommended stopping its progression. A subsequent [LlamaRisk assessment](https://governance.aave.com/t/arfc-onboard-stusds-to-aave-v3-core-instance/23028/5) discussed stUSDS withdrawal constraints and manually controlled underlying SKY liquidations. The current registry search and on-chain reserve lists independently confirm that this proposal has not resulted in an observed stUSDS reserve in the covered Aave V3 instances. The historical governance discussion is context rather than a substitute for today's contract check.

## The Euler candidate

The complete Euler API query includes `pending_review`; omitting this status misses the candidate:

| Property | Verified value |
|---|---|
| Vault | `0x9083E7AEd4192C8dC8ad799aCb6E1fAE23b46f6c` |
| API name | `EVK Vault estUSDS-1` |
| Chain | Ethereum |
| API visibility | `pending_review`, unclaimed; not explorable for supply or borrow |
| On-chain `asset()` | The correct Ethereum stUSDS address |
| On-chain `totalAssets`, `totalSupply`, `totalBorrows` | All zero |
| `LTVBorrow(stUSDS)` across 905 indexed Ethereum EVK vaults | All zero |
| `LTVBorrow(estUSDS wrapper)` across the same vaults | All zero |

All 1,810 permission reads succeeded at the Ethereum anchor. The absence of a positive borrow LTV means these debt vaults grant no new borrowing power to either candidate. No stablecoin cash, APY or liquidation LTV should be presented as an executable stUSDS financing offer merely because the wrapper contract exists. Raw calls and [decoded permission results](../data/processed/lending_crosschain_euler_acceptance.csv) are retained.

## Financing capacity that remains available

The following figures use the separately labelled follow-up anchor **Ethereum block 26,424,862, 2026-11-16 03:21:59 UTC**. They do not replace the original report's earlier cutoff. Interest is virtually accrued at that block before measuring utilization and the instantaneous borrowing APY.

| Ethereum Morpho debt token | Loan supply | Loan debt | Available cash | Utilization | Borrow APY before this trade | Maximum protocol LTV / liquidation LTV |
|---|---:|---:|---:|---:|---:|---:|
| [USDC](https://app.morpho.org/ethereum/market/0xd570c19c0dc0fbe4ab7faf4a37c4150e1c141c8aada8ca3e1b4b6c1b712af93d) | 6,500,866 | 5,928,574 | **572,292** | 91.20% | **6.9843%** | 86% / 86% |
| [USDS](https://app.morpho.org/ethereum/market/0x77e624dd9dd980810c2b804249e88f3598d9c7ec91f16aa5fbf6e3fdf6087f82) | 1,001,436 | 919,313 | **82,123** | 91.80% | **7.1627%** | 86% / 86% |
| [USDT](https://app.morpho.org/ethereum/market/0x710f02caee4555b8ff75b7d48e5b52adc48898dc0c670b977fb1ea83bf4e7d8a) | 238,036 | 213,235 | **24,801** | 89.58% | **1.8712%** | 86% / 86% |

Amounts are in the loan token's units, rounded to the nearest unit; interpreting the sum as dollars assumes stablecoin parity. The three funded markets hold **679,216 stablecoin units** of aggregate cash. Aggregating does not make this amount available in one market or at the initial quoted rates. The two additional USDC markets hold zero and two USDC respectively, with no debt; they offer no meaningful capacity for the requested sizes.

All three funded markets are isolated Morpho markets with separate lenders and a shared stUSDS collateral risk. Their immutable market parameters impose an 86% LLTV; this is a protocol boundary, not a recommended operating LTV. There is no separate Morpho market-level numeric supply/borrow cap. Available cash, collateral valuation, LLTV and lender allocation decisions constrain actual capacity.

The oracles use stUSDS's ERC-4626 redemption value. The USDC and USDT markets additionally apply the respective USDS/USD and loan-token/USD feeds; the USDS market uses the share-to-USDS conversion directly. These are the [previously verified immutable oracle configurations](../data/raw/morpho_oracle_configs.json); current oracle values are in the new CSV. Secondary-market stUSDS slippage is not directly marked into those oracles.

This broader search therefore adds no observed capacity for a million-dollar leveraged debt position. A smaller position still needs the marginal-rate and exit-depth analysis in the main report: borrowing itself increases utilization, the Morpho curve can adapt upward, and stUSDS's 13.87% supplier APY at this follow-up block is variable. See [the original Morpho analysis](morpho_leverage.md) and [Sky's rate mechanism](sky_rate_mechanism.md).

## Snapshot and coverage limits

| Independently read chain | Finalized block | Block UTC |
|---|---:|---|
| Ethereum | 26,424,862 | 2026-11-16 03:21:59 |
| Base | 58,050,383 | 2026-11-16 03:40:52 |
| Arbitrum | 524,639,725 | 2026-11-16 03:40:42 |
| Optimism | 159,600,698 | 2026-11-16 03:36:13 |
| Gnosis | 49,303,117 | 2026-11-16 03:57:00 |

API searches and these chain anchors are not simultaneous. The files retain their API responses, capture times, exact contract calls and block hashes. API-only negative results are weaker than enumerating the complete on-chain factory: unindexed deployments and unfamiliar wrappers can be missing. No Solana RPC was used because no verified stUSDS mint candidate was found; the Solana conclusions are registry-only.

Marginfi's attempted public endpoint could not be retrieved because TLS verification failed; its full bank list was not independently enumerated. Aave V4 and legacy Compound, Euler and Silo deployments were not exhaustively scanned. These gaps are not reported as verified absence. Bridge and wrapped-token support can also change after the snapshot.

## Reproduce

```bash
# Repeat the on-chain checks using the saved protocol discovery records.
# Non-Ethereum finalized block anchors will advance on a new run.
.venv/bin/python scripts/lending_crosschain.py --block 26424862

# Refresh all supported public registry queries before checking the chains.
.venv/bin/python scripts/lending_crosschain.py --refresh-api --block 26424862

# Reassemble the coverage summary without any network request.
.venv/bin/python scripts/lending_crosschain.py --summary-only
```

- [Machine-readable registry coverage](../data/processed/lending_crosschain_registry_coverage.csv)
- [Registry findings and provenance](../data/processed/lending_crosschain_registry_summary.json)
- [On-chain checks and separate block anchors](../data/processed/lending_crosschain_summary.json)
- [Aave and Spark reserve lists](../data/processed/lending_crosschain_pool_reserves.csv)
- [Compound collateral lists](../data/processed/lending_crosschain_compound_collaterals.csv)
- [Curve controller collateral checks](../data/processed/lending_crosschain_curve_collaterals.csv)
- [Current Morpho markets](../data/processed/lending_crosschain_morpho_current.csv)
- [Ethereum raw calls](../data/raw/lending_crosschain_rpc_1.json), [Base](../data/raw/lending_crosschain_rpc_8453.json), [Arbitrum](../data/raw/lending_crosschain_rpc_42161.json), [Optimism](../data/raw/lending_crosschain_rpc_10.json), [Gnosis](../data/raw/lending_crosschain_rpc_100.json)
