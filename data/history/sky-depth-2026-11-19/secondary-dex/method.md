# Daily SKY/WETH Uniswap v3 depth

The study covers **366 daily Ethereum snapshots** from **2025-11-19T03:37:11+00:00 through 2026-11-19T03:37:11+00:00**. All observations use archive calls to pool `0x764510ab1d39cf300e7abe8f5b8977d18f290628` and QuoterV2 `0x61ffe014ba17989e743c5f6cb21bf9697530b21e`. The selected 0.3% fee tier is the deepest of the four standard SKY/WETH Uniswap v3 tiers at the final snapshot. It also appears in the current routes that passed full router execution. This ranking covers those v3 fee tiers. Other exchanges, including RingSwap, have separate inventories.

Each threshold measures the available sale before the fee-adjusted marginal WETH price falls 1%, 2%, 5%, 10%, or 20% below that day’s starting pool mid. The marginal price includes the 0.3% swap fee. Every saved row also reports the terminal pool mid before that fee, average execution price, input SKY quantity, and WETH proceeds. Gas is excluded.

A historical exact-input quote with a large input and an explicit square-root-price limit finds the WETH available before the boundary. An exact-output quote recovers the SKY required for that amount. A third exact-input quote verifies the recovered input, WETH received, and terminal price. This captures initialized ticks and liquidity changes through actual pool execution. Integer rounding can leave the final price slightly inside the requested boundary. The reported quantity acquires the available whole-wei WETH output before the cutoff.

**1830 of 1830 boundaries verified.** The largest output difference between the boundary quote and its exact-input verification is 0 wei of WETH. Missing state or failed quotes retain explicit status fields. These observations describe independent starting states. Sequential sales and replenishment would require an additional model.

The cash asset is WETH. Dollar figures separately mark those WETH proceeds using the same-block Chainlink ETH/USD feed. Realized stablecoin or fiat proceeds would require a separate conversion. The largest feed age observed is 3588 seconds. Each row preserves the feed age so readers can distinguish pool liquidity changes from ETH price changes.

| Final marginal drop | SKY sold | WETH received | Dollar mark of WETH |
|---:|---:|---:|---:|
| 1% | 266,135 | 7.275208 | $12,932.34 |
| 2% | 651,202 | 17.711510 | $31,483.82 |
| 5% | 1,837,350 | 49.203241 | $87,463.24 |
| 10% | 3,641,229 | 95.250405 | $169,316.26 |
| 20% | 4,242,784 | 109.523932 | $194,688.76 |

![Daily SKY/WETH depth](daily_depth.png)

The directory contains `daily_bands.csv`, `daily_states.csv`, `summary.json`, the exact daily block grid, fee-tier discovery, and four compressed streams of raw Ethereum request/response evidence. Full boundary objects are in `boundary_cases.json`. Nine offline consistency checks pass, including monotone nested bands, exact cash reconciliation, available WETH inventory, and oracle freshness. The primary implementation reference is the [Uniswap QuoterV2 source](https://github.com/Uniswap/v3-periphery/blob/main/contracts/lens/QuoterV2.sol).

```bash
.venv/bin/python scripts/sky_v3_history_20261119.py --validate --plot --report
# Recollects historical archive evidence at the recorded grid.
.venv/bin/python scripts/sky_v3_history_20261119.py --collect --report
```
