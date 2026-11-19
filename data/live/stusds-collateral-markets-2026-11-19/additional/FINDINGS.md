# Additional Ethereum stUSDS collateral-market search

At Ethereum block **26,447,381**, dated **2026-11-19 06:37:35 UTC**, this search found **no stUSDS collateral market** in the examined Aave V4, Fraxlend or Ajna inventories. It also found no listing of the checked Pendle stUSDS derivatives and no supported wrapper path from an inventoried collateral token to stUSDS.

The canonical token is [`0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9`](https://etherscan.io/address/0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9). Matching used addresses and on-chain relationships. A similar ticker did not qualify.

| Protocol | Pinned coverage | Matching collateral markets |
|---|---|---:|
| Aave V4 | Five Ethereum Hubs, 47 Hub asset registrations, all 59 Spokes found through the address book and Hub registrations. The 17 lending Spokes have 93 reserve entries and 32 unique underlying tokens. The other Spokes comprise 40 tokenization contracts and two Treasury contracts. | 0 |
| Fraxlend | All 71 entries in the current registry, plus the full arrays of six originating or independently identified deployers. The union contains 72 unique pairs. | 0 |
| Ajna | All 224 pools in the Ethereum ERC20 factory currently published in Ajna's deployment documentation. Empty pools were retained. Every collateral and quote-token getter decoded successfully. | 0 |

No new stUSDS borrowing capacity or LTV can be reported from these three inventories. That result concerns this collateral token. These protocols have other markets and borrowing liquidity.

## Aave V4

The primary [Ethereum address book](https://github.com/aave-dao/aave-address-book/blob/main/src/AaveV4Ethereum.sol) and [Sentora curated address book](https://github.com/aave-dao/aave-address-book/blob/main/src/AaveV4EthereumSentoraCurated.sol) identify five Hubs. The [official addresses page](https://aave.com/docs/reference/addresses) provides a separate check for the main deployment.

| Hub | Address |
|---|---|
| Core | `0xcca852bc40e560adc3b1cc58ca5b55638ce826c9` |
| Plus | `0x06002e9c4412cb7814a791ea3666d905871e536a` |
| Prime | `0x943827dca022d0f354a8a8c332da1e5eb9f9f931` |
| Global Dollar | `0x62d63197660c080236193ca60b70e49a08e90368` |
| Sentora | `0xd138fcb0e8c52fdbb2ac4573fa4d8925cf11e9c2` |

For each Hub, the collector reads `getAssetCount`, every asset's underlying token, and every address returned by `getSpokeCount` and `getSpokeAddress`. It then reads every reserve of each lending Spoke, including frozen or paused reserves. The underlying, Hub, asset ID, collateral factor, collateral risk, borrow flag and freeze/pause flags are retained. These are the enumeration and reserve interfaces specified by [IHub](https://github.com/aave/aave-v4/blob/main/src/hub/interfaces/IHub.sol) and [ISpoke](https://github.com/aave/aave-v4/blob/main/src/spoke/interfaces/ISpoke.sol).

Three tokenization Spokes appeared in Hub registrations beyond the saved address-book entries. They expose PT-USDG-24SEP2026, USDC and USDT. All 40 tokenization Spokes returned a consistent `asset`, `hub` and `assetId`, checked against the enumerated Hub assets. Their ERC4626 deposit interface is specified by [ITokenizationSpoke](https://github.com/aave/aave-v4/blob/main/src/spoke/interfaces/ITokenizationSpoke.sol). Treasury Spokes have a separate interface and are recorded as Treasury contracts. A failed `getReserveCount` call was therefore never treated by itself as proof of an empty lending market.

The 17 lending Spokes include the main deployment's Bluechip, Main, Ethena Correlated, Ethena Ecosystem, Forex, Gold, Lombard BTC, PAXG Gold, USDG Pendle, EtherFi, Kelp, Lido, PAXG Paxos and USDG Maple Spokes. The Sentora deployment contributes Bluechip, OUSD Yield and RLUSD Yield. None lists the canonical stUSDS token or the checked derivatives.

## Fraxlend

The registry is [`0xd6e9d27c75afd88ad24cd5edccdc76fd2fc3a751`](https://etherscan.io/address/0xd6e9d27c75afd88ad24cd5edccdc76fd2fc3a751). Its 71 returned addresses reconcile exactly with `deployedPairsLength`. The registry source appends registered pairs and exposes the complete array through [`getAllPairAddresses`](https://github.com/FraxFinance/fraxlend/blob/main/src/contracts/FraxlendPairRegistry.sol). The collector also reads each pair's immutable originating deployer where exposed, then enumerates the full arrays of the resulting six deployers. This adds one pair outside the current registry.

| Deployer | Pair count |
|---|---:|
| `0x38488de975b77dc1b0d4b8569f596f6fd6ca0b92` | 5 |
| `0x5d6e79bcf90140585ce88c7119b7e43caaa67044` | 8 |
| `0x7ab788d0483551428f2291232477f1818952998c` | 40 |
| `0xaa913c26dd7723fcae9dbd2036d28171a56c6251` | 3 |
| `0xeb8816baeb70690660ce6c0eda2b07a21493e664` | 3 |
| `0xf767a82a188305461b6f01a7706f7bc0ba941fff` | 13 |

The saved owner and registry getters cross-check the deployers against the [official Fraxlend administrative addresses](https://docs.frax.com/protocol/subprotocols/fraxlend/addresses), including the Comptroller and Operator. The six arrays contain 72 distinct pairs. Each pair's actual `collateralContract` and `asset` decoded successfully. The saved inventory includes `maxLTV` and the asset-token balance for every pair, without filtering by TVL. The scan covers arbitrary asset denominations present in those arrays.

Fraxlend's [current deployer source](https://github.com/FraxFinance/fraxlend/blob/main/src/contracts/FraxlendPairDeployer.sol) requires a whitelisted deployer for its current `deploy` method. Historical versions differ. A technically deployable configuration would still need an actual market, appropriate permissions and lender funding to support a trade.

## Ajna

The current documented ERC20 factory is [`0x6146dd43c5622bb6d12a5240ab9cf4de14edc625`](https://etherscan.io/address/0x6146dd43c5622bb6d12a5240ab9cf4de14edc625), published with a 2024-01-04 deployment date in [Ajna's primary deployment list](https://faqs.ajna.finance/info/deployment-addresses-and-bridges). `getDeployedPoolsList` returned 224 addresses, equal to `getNumberOfDeployedPools`.

Every returned pool's `collateralAddress` and `quoteTokenAddress` was read. No TVL or liquidity threshold was applied. This therefore includes empty pools and pools with non-stable quote tokens, not merely pools surfaced by an application. The enumeration methods are in [PoolDeployer](https://github.com/ajna-finance/ajna-core/blob/master/src/base/PoolDeployer.sol). The pool's immutable token getters are in [IPoolImmutables](https://github.com/ajna-finance/ajna-core/blob/master/src/interfaces/pool/commons/IPoolImmutables.sol).

The [ERC20 factory source](https://github.com/ajna-finance/ajna-core/blob/master/src/ERC20PoolFactory.sol) permits a caller to create an eligible collateral/quote pool. Pool creation alone would not provide quote-token deposits or an executable loan. This search created no pool and sent no transaction. It did not enumerate undiscovered legacy Ajna factories or the ERC721 factory.

## Wrapper coverage and reproducibility

The initial inventory contained 217 distinct reserve or collateral tokens. The collector examined 242 tokens after following `asset`, `underlying`, `UNDERLYING_ASSET_ADDRESS`, `SY`, `yieldToken` and Pendle `readTokens` getters. It exhausted the returned frontier within four rounds. Optional methods commonly revert on tokens that do not implement them. Every required protocol enumeration and token-address read succeeded.

The explicit Pendle targets were also confirmed on-chain. `PT-stUSDS-25JUN2026` at `0xd7a8fc30e2e5f196c076f00eb2edc835528be564` returns the SY at `0x57e16654b9e42ef4df30006e4c60f5a475a2f0e9`. That SY's `yieldToken` returns canonical stUSDS. The market LP at `0xd8fdddf9ea5a3b703f6ffdf8e4329d0d4083f1f5` returns that SY and PT through `readTokens`. No inventoried collateral matches or links to these targets. The source code and raw calls are retained in `sources/` and `rpc_evidence.json.gz`.

Generic getters do not establish the absence of every possible custom wrapper, strategy portfolio, unregistered factory or private deployment. The strong negative result is the absence of the exact token and verified derivatives from the complete enumerated arrays. The additional wrapper search extends that coverage only to the getter relationships described above.

The collector is `scripts/stusds_additional_protocols.py`. Run `PYTHONPATH=. .venv/bin/python scripts/stusds_additional_protocols.py` from the repository root. It uses the local read-only Ethereum archive, pins all calls to block 26,447,381, checks chain ID 1 and rechecks the anchor hash. The preserved address-book source files make the address universe reproducible. No signing, approvals, orders or external state changes occur.
