# stUSDS Morpho oracle audit

All state is pinned to Ethereum block 26,446,582 at 2026-11-19 03:57:47 UTC. The retained full registry scan and its continuation identify five stUSDS collateral markets. The continuation contains one new market for another collateral and zero new stUSDS markets.

Every oracle uses the stUSDS ERC-4626 conversion value. None reads SKY spot prices, stUSDS DEX prices, available redemption cash or the amount of bad debt in the SKY lending system. A widening stUSDS secondary-market discount therefore does not directly lower Morpho collateral values or trigger liquidation. It can still make liquidation unprofitable.

| Market | Loan units per stUSDS | Available loan cash | Formula |
|---|---:|---:|---|
| [USDC 0xccc12702](https://app.morpho.org/ethereum/variable/0xccc12702b53f19835bd043f65c3317c886b44d5e747ce1da3ef502947a4314e6/usdc-stusds) | 1.086677643890033338 | 0 USDC | NAV |
| [USDC 0x9a3d1bae](https://app.morpho.org/ethereum/variable/0x9a3d1baed83bc5c05739810350a7224617f41cd809a85f0db7aad0772ec968a5/usdc-stusds) | 1.086922620541576159419073 | 2 USDC | NAV × USDS/USD ÷ USDC/USD |
| [USDS 0x77e624dd](https://app.morpho.org/ethereum/variable/0x77e624dd9dd980810c2b804249e88f3598d9c7ec91f16aa5fbf6e3fdf6087f82/usds-stusds) | 1.086677643890033338 | 81638.962888670660530708 USDS | NAV |
| [USDC 0xd570c19c](https://app.morpho.org/ethereum/variable/0xd570c19c0dc0fbe4ab7faf4a37c4150e1c141c8aada8ca3e1b4b6c1b712af93d/usdc-stusds) | 1.086922620541576159419073 | 372332.121633 USDC | NAV × USDS/USD ÷ USDC/USD |
| [USDT 0x710f02ca](https://app.morpho.org/ethereum/variable/0x710f02caee4555b8ff75b7d48e5b52adc48898dc0c670b977fb1ea83bf4e7d8a/usdt-stusds) | 1.087885552958204090365456 | 20703.444274 USDT | NAV × USDS/USD ÷ USDT/USD |

The stUSDS conversion sample is exactly 1e18 shares and its current value is 1.086677643890033338 USDS. Every quote vault is the zero address with sample 1. Second feeds are zero addresses. USDC and USDT loan markets use SCALE_FACTOR 1e6. The USDS loan market uses 1e18. `markets.csv`, `oracle_configs.json` and `feeds.json` preserve every address, immutable value, raw integer price, feed answer and round timestamp.

The active USDS, USDC and USDT oracle contracts have Sourcify exact-match source and runtime. The dormant USDC feed oracle has exactly the active USDC oracle's runtime. The other dormant USDC oracle matches the verified runtime outside the compiler's immutable slots. Its immutable getters and price are independently checked. These two dormant addresses did not have their own Sourcify source record at retrieval. The evidence preserves those HTTP404 responses and the source witnesses.

The deployed formula is `SCALE_FACTOR * baseAssets * baseFeed1 * baseFeed2 / (quoteAssets * quoteFeed1 * quoteFeed2)`, with integer division. All five current prices reconstruct exactly. Source evidence is retained in `sources/`. The [Morpho oracle implementation](https://github.com/morpho-org/morpho-blue-oracles/blob/main/src/morpho-chainlink/MorphoChainlinkOracleV2.sol), [vault helper](https://github.com/morpho-org/morpho-blue-oracles/blob/main/src/morpho-chainlink/libraries/VaultLib.sol) and [feed helper](https://github.com/morpho-org/morpho-blue-oracles/blob/main/src/morpho-chainlink/libraries/ChainlinkDataFeedLib.sol) explain these inputs.

The latest USDS/USD answer is 0.99997538, USDC/USD is 0.99975 and USDT/USD is 0.99886508. At the pinned block their answer ages are 18,048, 25,272 and 47,004 seconds respectively. These are measured ages. They do not independently establish feed failure. The oracle feed helper rejects a negative answer but does not enforce an `updatedAt` age limit or independent minimum and maximum answers.

A 10% fall in `convertToAssets` reduces all five oracle values by 10%. A 10% USDS/USD feed decline also reduces the feed-based oracles by 10%. A 10% decline in the loan token's USD feed raises its normalized loan-token oracle value by 11.111%. The two vault-only oracles do not react to these USD-feed changes. These are conditional input sensitivities. They do not assert that the current vault will automatically recognize a credit loss as a NAV haircut.

All five markets have 86% LLTV. At fixed debt and shares, an initial 75% LTV reaches the liquidation boundary after a 12.7906977% oracle-value decline. The corresponding buffers are 6.9767442% at 80% LTV and 1.1627907% at 85%. At exactly 86% there is no buffer. Debt accrual and changes in relative stablecoin feed values can change health even when the DEX price is unchanged.

Morpho's standard liquidation incentive at 86% LLTV is approximately 1.0438413. Its theoretical break-even exit discount is 4.2% before execution fees, price impact, gas and funding costs. A deeper stUSDS discount can therefore deter liquidators even while the oracle still reports NAV. This incentive does not establish a firm market floor or a guaranteed exit. The calculation follows the [Morpho liquidation implementation](https://github.com/morpho-org/morpho-blue/blob/main/src/Morpho.sol) and [liquidation constants](https://github.com/morpho-org/morpho-blue/blob/main/src/libraries/ConstantsLib.sol).

Reproduce with `.venv/bin/python scripts/stusds_oracle_floor_20261119.py`. This runs read-only calls against the existing local Ethereum archive and saves RPC results without the endpoint URL.
