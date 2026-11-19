# Supplementary stUSDS wrapper and bridge checks

Ethereum contract reads are pinned to block 26,447,381 at 2026-11-19T06:37:35+00:00. The endpoint block hash is rechecked. Arbitrum and Base registry reads use their separately recorded finalized blocks through the private Alchemy connection. Public catalogs retain their actual response times and serve as discovery evidence. Contract reads establish token origin and current registry membership.

The supplementary checks found no additional funded borrowing route through a verified stUSDS derivative. Pendle has an expired stUSDS market. Spectra, Gearbox and the inspected Dolomite deployments have no matching registered collateral or wrapper in the measured scope. The independent Morpho creation-event and Euler scans in the broader study determine their final coverage.

| Pendle component | Address | State at anchor |
|---|---|---|
| Standardized yield token | 0x57e16654b9e42ef4df30006e4c60f5a475a2f0e9 | Backed by 1,343.753873944683 stUSDS shares |
| Principal token | 0xd7a8fc30e2e5f196c076f00eb2edc835528be564 | Matured June 25, 2026 |
| Yield token | 0x56c8e8836a6c5c0c49f5a67c674aeb4b93a766ce | Same maturity |
| Market and LP token | 0xd8fdddf9ea5a3b703f6ffdf8e4329d0d4083f1f5 | Matured market |

Pendle's Ethereum catalog contains 511 markets and one stUSDS market. Its all-chain catalog contains 3,813 assets. All four stUSDS derivatives appear on Ethereum. The market's readTokens result matches the listed SY, PT and YT addresses, and SY yieldToken resolves to canonical stUSDS. [Pendle API documentation](https://api-v2.pendle.finance/core/docs) describes the catalog endpoints.

The SY token wraps stUSDS one for one. Its preview for 1 SY returns 1 stUSDS, while its USDS-denominated exchange rate is 1.086737165467577948 at the anchor. The underlying stUSDS maxRedeem and maxWithdraw for the funded SY holder are both zero. A USDS preview therefore describes NAV while actual primary redemption capacity remains exhausted. Wrapping the shares preserves that constraint. Pendle explains how SY and expiring PT claims differ in its [architecture documentation](https://docs.pendle.finance/pendle-v2-dev/HighLevelArchitecture) and [SY pricing guide](https://docs.pendle.finance/pendle-v2-dev/Contracts/StandardizedYield).

The PT, SY, YT and LP addresses return zero indexed Morpho collateral markets in the retained exact-address query. The broader study also scans Morpho market-creation events independently. A matured PT or an SY wrapper is a separate collateral asset whose acceptance must be verified by its own address. The wrapper's backing and Pendle AMM inventory are not loan cash.

Gearbox's current Ethereum contracts registry contains 34 managers. Version-specific enumeration covers all 857 collateral entries, including legacy V1 credit filters and V2/V3 token lists. None matches canonical stUSDS or the four verified Pendle derivatives. This excludes an opening collateral route through this registry. Unregistered deployments and other Gearbox chains remain outside the scan. The [Gearbox collateral implementation](https://github.com/Gearbox-protocol/core-v3/blob/main/contracts/credit/CreditManagerV3.sol) defines the token-mask acceptance check.

| Dolomite deployment | Current market count | Matching stUSDS or inspected wrapper |
|---|---:|---|
| Ethereum | 23 | 0 |
| Arbitrum | 78 | 0 |
| Base | 1 | 0 |

Dolomite discovery uses getNumMarkets and getMarketTokenAddress, followed by token names and isolation-factory UNDERLYING_TOKEN reads. The target checks include exact Ethereum addresses and stUSDS name candidates on other chains. Custom wrappers with opaque names or unsupported underlying getters remain outside that identification method. The addresses come from [Dolomite's official core catalog](https://docs.dolomite.io/smart-contract-addresses/core-immutable), and its [risk documentation](https://docs.dolomite.io/risk-management) explains isolation wrappers.

Spectra's public pool catalog returns no stUSDS candidate across 12 queried EVM networks. Its official token catalog has 505 entries and no stUSDS match. The Ethereum registry independently lists 152 PTs, including expired markets. Each PT's getIBT result and up to six ERC4626 asset links were inspected. None reaches canonical stUSDS. The registry is sourced from the [official deployment list](https://dev.spectra.finance/docs/technical-reference/deployed-contracts), and its enumeration functions are documented in the [registry reference](https://dev.spectra.finance/docs/technical-reference/contract-functions/registry). Removed registrations, arbitrary opaque wrappers and unlisted non-EVM markets are outside this bounded check.

Sky's official stUSDS deployment catalog lists Ethereum. The live Ethereum Chainlog identifies the current Base, Arbitrum, Optimism and Unichain bridges. Each bridge's l1ToL2Token mapping returns the zero address for stUSDS. USDS and sUSDS return valid destination addresses as positive controls. These official bridge deployments currently provide no stUSDS counterpart. Permissionless third-party bridges can create separate representations, so this evidence establishes the official scope. See the [stUSDS deployment page](https://developers.skyeco.com/protocol/tokens/stusds/) and [SkyLink token-support check](https://developers.skyeco.com/guides/skylink/base-eth-native-bridge/).

All observed positive Pendle identities are verified against the actual canonical token. No positive additional collateral permission was found, so the scan adds no executable borrowing capacity. Stablecoin cash in unrelated protocol markets would not change that eligibility result.

Reproduce the catalog and archive reads with the shared snapshot present. Existing public responses are reused from the raw cache.

```bash
.venv/bin/python scripts/stusds_wrapper_markets_20261119.py --api --onchain --report
```

The report and validation can be regenerated offline.

```bash
.venv/bin/python scripts/stusds_wrapper_markets_20261119.py --report
```

All 9 saved checks pass. Raw RPC results, complete inspected registries and public response bodies remain in this directory.
