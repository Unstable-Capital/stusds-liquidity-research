# Historical financing methodology

The financing engine separates an executable entry borrowing limit from a position that remains healthy under a specified future-flow scenario. It uses all five identified Ethereum Morpho stUSDS collateral markets, including the two small or dormant markets. A market is unavailable before its actual creation block. The broader [lending venue search](lending_crosschain.md) found no additional usable current venue; it does not establish exhaustive historical coverage of every lending protocol.

The analysis stops at the original cutoff, **Ethereum block 26,424,638, 2026-11-16 02:37:11 UTC**. Later rate changes and later liquidity are excluded. The engine never broadcasts transactions.

## Entry capacity

For a fixed quantity of acquired stUSDS shares, each market's initial borrowing limit is the lesser of:

1. Its actual cash after virtually accruing interest at the entry block.
2. The collateral's actual market-oracle value multiplied by the allowed LTV, capped at the market's immutable 86% LLTV.

The calculation uses integer token units and Morpho's actual rounding. Collateral value is `floor(shares × oracle_price / 10^36)`. Borrow shares round upward, and debt in the health check also rounds upward. The nominal limit may therefore need a one-atomic-unit reduction to pass the initial health check. All current entry values are independently checked against archive-node contract views.

The maximum protocol LTV is a boundary, not a safety recommendation. A position opened at precisely that boundary can become liquidatable in the next block as debt accrues or an oracle's stablecoin basis changes. The engine checks the entry block, the next block and every subsequent Ethereum block through the requested exit/cutoff while the counterfactual cash-flow path remains defined.

Each candidate assumes all supplied shares are allocated to that one market. Its capacity must **not** be summed with other candidates using the same shares. Selecting the candidate with the greatest converted loan proceeds gives the maximum **single-market** financing for that fixed purchase.

The companion `backtest_portfolio.py` partitions collateral across the five markets. It maximizes initial loan proceeds using the parent's debt-token-to-USDS conversion quotes and then verifies each leg separately. If every eligible market's full cash/health cap fits within the available collateral, taking those caps is the maximum financing for monotone conversion proceeds. Otherwise, it uses a numerical constrained allocation, followed by exact integer feasibility checks and allocation of residual collateral. For the hindsight version, each debt amount's required collateral is the maximum debt/oracle requirement over the entire checked path. Remaining purchased shares are pledged proportionally as a health buffer; shares are never counted twice.

The collateral-constrained nonlinear allocation is an explicitly labelled numerical result, not a formal proof of the global optimum for an arbitrary conversion-fee curve. The callback's objective is conversion-net initial loan proceeds. Fixed extra gas for activating another market is handled by the parent analysis and may justify omitting a dust-sized leg. The parent backtest also handles aggregate conversion-route capacity, gas and equity accounting.

## Two distinct funding calculations

The **passive benchmark** follows the observed historical borrowing-rate factors without changing market utilization. It compounds the deployed contract's interval factors and prorates a partial initial interval by its accrued factor. This is a useful comparison, but a material added loan would not earn those posted rates without affecting the market. A rate-factor index is used instead of a naïve borrow-share-price ratio, which can reset when all historical debt is repaid.

The **counterfactual financing scenario** inserts the new borrow at the entry block. It holds other users' historical asset-denominated supply, withdrawal, borrowing, repayment and liquidation amounts and their ordering fixed. Their borrow/supply shares are recalculated using the counterfactual asset amounts and share exchange rates. The new loan remains outstanding until the requested exit. No refinancing or additional collateral is assumed.

The counterfactual replays the deployed integer interest model, including:

- 90% target utilization, the asymmetric curve below/above that target, and target-rate adjustment at 50/year times normalized utilization error.
- The contract's bounded exponential approximation, its midpoint/trapezoidal average rate, integer rounding, and minimum/maximum target rates.
- Morpho's three-term compounded-interest approximation and lazy accrual at the actual interaction timestamps. Checking a block uses virtual accrual; it does not insert a real interest-accrual transaction into the market.
- New debt shares and their later repayment value, protocol fee-share accounting, and observed external liquidation asset/bad-debt flows.

The model therefore includes the new borrow's immediate utilization increase and its effect on future adaptive rates. It does not equate counterfactual funding with a static posted APY or assume fixed utilization throughout the holding period. The [deployed IRM source](https://github.com/morpho-org/morpho-blue-irm/blob/main/src/adaptive-curve-irm/AdaptiveCurveIrm.sol), [exponential approximation](https://github.com/morpho-org/morpho-blue-irm/blob/main/src/adaptive-curve-irm/libraries/ExpLib.sol), and [Morpho core](https://github.com/morpho-org/morpho-blue/blob/main/src/Morpho.sol) specify these operations; local source copies and numerical contract comparisons are retained.

This is a conditional scenario, not an observed alternate history. In particular, other borrowers might repay or add collateral in response to the changed rates; lenders might change allocations; and another borrower's collateral health might change. Those behavioral responses and external account health are not modeled.

## Cash-flow divergence is different from liquidation

If a historical external withdrawal or borrow would require more cash than remains after the new loan, the engine records the first such event and stops extending that counterfactual debt path. It returns `debt_exit_raw = null` rather than assuming unavailable cash is supplied. The event's block, transaction hash and reason are retained.

This means the **unchanged-historical-flow assumption has failed**. It does not mean that the new borrower is automatically liquidated, that their loan is recalled, or that the lending market has suffered a loss. A real failed withdrawal/borrow would produce a different later market state and rate path. That alternate path cannot be uniquely inferred from the observed history.

After this divergence, a missing first-liquidation block means no breach was detected before the divergence; it is not proof that the position would remain healthy afterward. Results explicitly set `health_path_complete = false` and retain `health_checked_through_block`. The `liquidation_path_clear` flag covers only that defined path. The separately defined passive benchmark can still be shown, but it does not repair the failed counterfactual assumption.

Liquidation eligibility is recorded separately. At each block, the engine compares the user's rounded debt with the actual oracle-valued collateral multiplied by LLTV. A first breach invalidates a no-liquidation hold-to-redemption result. The engine does not invent a liquidation transaction, an execution price, or permission to ignore liquidators. See [Morpho's liquidation mechanics](https://docs.morpho.org/learn/concepts/liquidation/).

If a position becomes liquidatable but no cash-flow divergence occurs, its returned debt at the requested endpoint is a diagnostic continuation **conditional on no liquidation**. It must not be labelled a realized repayment or assigned a realized exit APY. `counterfactual_feasible` is false whenever either a liquidation breach or a cash-flow inconsistency occurs.

## Hindsight survival bound

`max_safe(...)` searches for the largest initial debt that avoids both failures on the checked path. It first bounds debt by the minimum historical cash across individual ordered events, then reduces it further if necessary to avoid liquidation. The search resolves debt to one-millionth of a loan token or better; entry protocol capacity itself uses exact atomic units.

This is labelled a **hindsight bound under fixed external flows**, not a prospective safe LTV. The engine checks every block's final state, but not transient oracle/health conditions inside a block. The cash test does preserve event ordering inside each block, so it can detect a withdrawal that fails even if a later same-block supply would restore cash. The results do not guarantee transaction inclusion, external borrower solvency, or future behavior.

## Oracle path and completeness

The stUSDS share accumulator and timestamps come from the complete 2,615,833-block [capacity scan](../data/backtest/episodes/manifest.json), using exact integer values. For each Morpho oracle, the share conversion sample and immutable scale factor are applied exactly. USDC and USDT markets also incorporate the actual USDS/USD and loan/USD Chainlink answers. The USDS market uses the vault share conversion directly.

The feed history scans all logs on each Chainlink proxy and every registered phase aggregator. It reads the proxy's actual `latestRoundData` at all associated logged blocks. It also locates exact phase-migration boundaries by binary searching the proxy's monotone `phaseId`: a migration can change the price without a new answer log at that block. Two migrations occur inside this window. Without including them, a narrow maximum-LTV breach could be missed.

Only block-end states are considered for liquidation eligibility. A short-lived intra-block price update that reverses before the block ends is outside this scope. This limitation is retained in every result's `health_grid_scope`.

## Verification

The implementation was checked against independent archive views and the existing raw annual dataset:

- **48,190 annual market/IRM events** are retained, including collateral events used by the parent transaction-cost study. Every emitted rate update and accrued-interest amount in the replay matches the deployed integer model.
- **35,620 existing-market hourly states** match exact supply assets, borrow assets, borrow shares and adaptive target rates.
- **35,620 hourly oracle observations** match exactly, including stablecoin basis and share conversion.
- **Ten direct archive snapshots**, including market creation blocks, reconcile the full stored/virtually accrued state.
- **100 hypothetical deployed-IRM comparisons** cover 0%, 50%, 90%, 95% and 100% utilization over 12 seconds, one hour, one day and 30 days. Every returned rate matches exactly, including the extrapolated high-utilization cases used in the backtest.
- **166 distinct annual entry/share/exit combinations** across the three entry objectives passed both portfolio modes: 332 allocations with no collateral reuse, and no failed health/cash check in the hindsight allocations. Two detailed examples were also exercised with the parent's actual debt-token conversion quotes.

Evidence: [event/state checks](../data/backtest/financing/validation.json), [annual-state checks](../data/backtest/financing/annual_state_validation.json), [oracle checks](../data/backtest/financing/oracle_validation.json), [counterfactual rate checks](../data/backtest/financing/counterfactual_irm_validation.json), [feed migrations and registry](../data/backtest/financing/oracle_feed_registry.json).

The [portfolio checks](../data/backtest/financing/portfolio_annual_smoke_validation.json) cover integer constraints and path feasibility. They are not proof of global optimality for an arbitrary conversion callback. Numerical residual legs worth less than one-millionth of a USDS are omitted, with their total value reported explicitly; fixed transaction costs would dominate such residuals.

## Reproducible interface

```python
from scripts.backtest_financing import FinancingEngine

engine = FinancingEngine()
candidates = engine.entry_candidates(entry_block, shares_wei, ltv=None)

result = engine.simulate(
    entry_block, shares_wei, end_block, market_id,
    initial_debt_raw=None,  # defaults to this market's maximum entry debt
    ltv=None,              # defaults to immutable protocol LLTV
    include_path=False,
)

survival_bound = engine.max_safe(
    entry_block, shares_wei, end_block, market_id,
    include_path=False,
)

from scripts.backtest_portfolio import allocate_portfolio

portfolio = allocate_portfolio(
    engine, entry_block, shares_wei, end_block,
    mode="hindsight",  # or "protocol"
    debt_to_usds=lambda symbol, raw, block: conversion_quote(block, symbol, raw),
)
# conversion_quote returns integer USDS atomic units, after conversion fees.
# Each portfolio["legs"] item is a directly simulated, separately collateralized leg.
```

The main fields are `market_id`, `loan_symbol`, `debt_decimals`, `debt_initial_raw`, `debt_exit_raw`, `passive_debt_exit_raw`, `incremental_interest_raw`, `passive_interest_raw`, `oracle_collateral_value_raw`, `entry_actual_ltv`, `first_liquidatable_block`, `first_cashflow_infeasible_block`, `counterfactual_external_flow_consistent`, `liquidation_path_clear`, and `counterfactual_feasible`.

`incremental_interest_raw` means the entire new position's funding cost in the model, including its rate impact. The excess versus the passive benchmark is their difference; the field does not mean only the additional cost caused by market impact. All raw debt and interest fields use the named debt token's atomic units.

```bash
.venv/bin/python scripts/backtest_financing.py --prepare --prepare-oracles --validate
```

The every-block Sky index must be complete before publishing final survival results. The engine's fallback observation grid explicitly labels refinement as pending; the final backtest uses the complete index. Entry/exit stablecoin conversions, DEX fees, flash-liquidity feasibility, gas, capital committed and APY presentation belong to the parent backtest and are not silently included in these funding numbers.
