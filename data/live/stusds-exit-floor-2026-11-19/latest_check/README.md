# Fresh stUSDS exit check

All contract state and execution calls use Ethereum block **26,446,686**, **2026-11-19 04:18:35 UTC**. Public quotes were requested at 04:18:47 UTC and returned at 04:18:49 UTC. The APIs have their own live caches. Their built transactions were independently evaluated against the one pinned block.

The vault's exact one-share NAV is **1.086685391194920056 USDS/stUSDS**. The active Morpho USDC oracle reports **1.086930369592987083839181 USDC/stUSDS**. The main Curve pool holds **1,739,597.963807068360203424 stUSDS**, but its primary `maxWithdraw` and `maxRedeem` are both zero. Calls using that actual holder's balance to withdraw 1 USDS or redeem 1 share both revert with `StUsds/insufficient-unused-funds`. No state override is used for these primary-holder calls.

All six fresh Kyber and Velora quote/build/execution checks passed. The following outputs are actual balance increases during read-only simulations of built router calldata. No transaction was broadcast.

| Actual stUSDS shares sold | Kyber USDC received | Kyber shortfall to NAV | Velora USDC received | Velora shortfall to NAV |
|---|---:|---:|---:|---:|
| 2 | 2.155307 | 0.831141% | 2.128675 | 2.056519% |
| 10,000 | 10,635.095798 | 2.132707% | 10,634.032290 | 2.142493% |
| 100,000 | 105,290.949169 | 3.108158% | 104,889.826308 | 3.477283% |

| Main Curve sale followed by PSM | Actual USDC received | Shortfall to NAV |
|---|---:|---:|
| 1 stUSDS | 1.064458 | 2.045430% |
| 10,000 stUSDS | 10,635.095798 | 2.132707% |
| 100,000 stUSDS | 104,900.316338 | 3.467630% |

These comparisons use each input's exact `previewRedeem` value and assume USDC/USDS parity. Route fees and execution price impact are included. Gas is excluded from the tables. The public API responses and actual execution amounts are retained separately because they differ slightly. Neither provider timed out.

The corrected small Curve pool calculation finds a maximum **2.849240735097826178 stUSDS** within a **1% gross shortfall**, corresponding to **3.096228282828282828 USDS NAV** and **3.065266 USDC output**. The exact candidate passes and one additional share wei fails. Its full Curve → sUSDS redemption → PSM call also returns exactly 3.065266 USDC.

That helper uses 513,738 measured execution gas plus 23,964 estimated intrinsic gas, totaling **537,702 gas**. At the pinned base fee of **97,675,087 wei** and Chainlink ETH/USD of **1,796.14**, the estimated base-fee-only cost is **$0.09433343**. With a zero priority fee assumption and stablecoin parity, the resulting net shortfall is **4.04672%**. This is the measured helper route's cost estimate. It is not a claim that every possible implementation has the same gas cost.

[Capture script](capture.py), [summary](summary.json), [primary and oracle evidence](primary_and_oracle.json), [aggregator results](router_summary.csv), [main Curve results](main_curve.csv) and [validation](validation.json) contain the evidence. The `quotes/`, `routers/` and `pools/` folders retain full public responses, built calldata, simulation requests and output balances. All eleven router or pool simulations pass at the same block.

The script runs the existing corrected `curve()` and `simulate_curve()` helpers with their output folder and block overridden locally. The default aggregator probe source is captured before those helpers run. Its hash is asserted for all six aggregator simulations and restored after pool simulations. The two helper sources have separate compilation artifacts. Router simulations override only a synthetic wallet's input-token balance and its helper bytecode. Protocol cash, pool reserves and vault limits remain unchanged.

Run `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/live/stusds-exit-floor-2026-11-19/latest_check/capture.py` from the repository root. The saved snapshot and quote files preserve this capture's anchor.
