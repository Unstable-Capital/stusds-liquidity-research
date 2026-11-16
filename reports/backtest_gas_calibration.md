# Historical receipt calibration for backtest gas

Three of the four gas categories have sufficient matching receipts to use empirical gas-unit medians. **The leveraged Curve-entry category has no matching receipt and retains the explicit 650,000-gas budget.** The 650,000-gas estimate is informed by the separate [atomic-entry simulations](../data/backtest/costs/review_atomic_summary.json), not by a matching historical receipt median. The calibration file is [gas_calibration.json](../data/backtest/costs/gas_calibration.json); the backtest's cost engine can use a category median only when `sample_count >= 3`.

| Receipt category | Selected receipts | Median gasUsed | 10th–90th percentile | Calibration evidence |
|---|---:|---:|---:|---|
| Plain Curve purchase | 49 | 483,227.0 | 161,542–761,713 | Historical receipt median |
| Plain primary redemption | 50 | 218,887.5 | 200,615–241,381 | Historical receipt median |
| Curve purchase + Morpho financing | 0 | Unavailable | Unavailable | Explicit 650,000-gas fallback |
| Morpho repayment + primary redemption | 14 | 566,892.5 | 404,613–618,997 | Historical receipt median |

The table retains the full observed category medians. The cost engine uses the **no-USDT subgroup** when it has at least three receipts, then applies its explicit route budgets. Thus the plain-entry baseline is 336,303 gas, rather than the mixed-route 483,227-gas median; the complete transaction estimate can differ further because of wrapper conversions or additional market legs.

These are **whole-transaction gasUsed measurements**, not exact EVM gas estimates for the hypothetical strategy's callback bundle. The cost engine separately applies historical block gas prices and ETH/USDS oracle marks. Receipt `effectiveGasPrice × gasUsed` is also retained for auditing the actual sampled transactions; it is not substituted for the gas price at a different backtest entry or exit block. The inspected receipts contain transaction types 0 and 2, with no blob-gas charge. [Ethereum transaction receipt API](https://ethereum.org/en/developers/docs/apis/json-rpc/#eth_gettransactionreceipt)

## What is matched

The token and pool addresses are the same exact stUSDS contracts used by the DEX study. A Curve entry requires `TokenExchange` from either identified pool, with sold coin 0 and bought coin 1: USDS or sUSDS is spent and stUSDS is received. A primary exit requires a `Withdraw` event emitted by the stUSDS vault.

For a leveraged entry, a receipt must also contain Morpho `Borrow` and `SupplyCollateral` events for the **same market and onBehalf account**. For a leveraged exit, it must contain `Repay` and `WithdrawCollateral` for the same market/account. Callers may differ because a router and callback can execute different steps. Classification examines the actual receipt logs, rather than accepting a transaction hash intersection alone.

The plain categories mean **no detected Morpho position-changing event in that transaction**. They do not prove that the wallet had no debt elsewhere or that another transaction did not establish financing. Transactions mixing buys and sells, entry and primary redemption, or entry and exit position changes are excluded. This keeps the categories mutually exclusive and avoids charging one combined arbitrage transaction once as an entry and again as an exit.

## Sampling and coverage

The annual cached Morpho source has **48,190 events**, and the stUSDS source has **10,337 events**, including **5,327 distinct primary-withdrawal transactions**. These cover the anchored year, blocks **23,808,806–26,424,638**. The annual Morpho source is scoped to the three active stUSDS collateral markets used by the financing study.

All **830** annual same-market/account `Borrow + SupplyCollateral` candidate receipts were inspected. **None contained a buy through either identified Curve pool.** This is a precise event-pattern result, not evidence that no user ever financed a Curve purchase in separate transactions, on another venue or on another protocol. It does not justify presenting a generic mint-based Morpho transaction as a measured gas cost for the requested discounted Curve route.

All **14** annual `Repay + WithdrawCollateral + stUSDS Withdraw` candidates matched the clean leveraged-exit category and are included. Their sample dates span **2026-04-06–2026-11-06**. The plain-exit source has 5,313 preliminary candidates; 400 deterministically spread candidates were inspected, 376 passed receipt classification, and 50 chronologically spread clean receipts were selected. Their dates span **2025-11-16–2026-11-16**.

Plain-entry discovery uses the existing **30-day main Curve pool swap-event archive**, as allowed for this calibration. Of its 51 preliminary buy candidates, 49 passed classification; all 49 are used, dated **2026-10-28–2026-11-15**. This category is **not an annual or secondary-pool sample**. A broad annual two-pool log query hit the local archive's 120-second timeout; annual leveraged matching instead uses cached Morpho events followed by receipt inspection. The plain-entry calibration retains its narrower window rather than representing unavailable annual swap discovery as complete.

Sampling is reproducible: candidates are sorted by `(block, transaction_hash)`, and evenly spaced ordinal ranks are chosen where a cap applies. This spans the available ordered population but is not random sampling, a confidence interval or an estimate of monthly market activity. Every selected receipt is successful; failed attempts and separate approval transactions are not included.

## Route composition and surcharges

The 49 plain-entry receipts all buy through the main pool. **Eight contain USDT logs**, and ten contain LitePSM logs. Their full-category median is **483,227 gas**. The **41 with no USDT log have median 336,303 gas**; the eight with USDT logs have median **671,750.5 gas**. No selected entry includes a secondary-pool buy or sUSDS deposit.

The plain-exit sample contains one transaction with USDT logs and two with LitePSM logs; its 49 no-USDT receipts have median **218,835 gas**. None of the 14 leveraged-exit receipts contains USDT logs, while **12 already contain LitePSM logs**. Those 12 have median **591,210 gas**.

The JSON includes route flags and subgroup medians so a cost model can choose an appropriate baseline. **Adding a USDT conversion allowance to a median that already mixes USDT routes can double count part of the route cost.** Likewise, a receipt's measured gas already includes its actual router, approval calls inside the transaction, conversions, callbacks and batching. Presence of a token log is a route indicator, not a trace-level proof of each internal call; absence of a contract's own event is not proof that it was never called.

Storage warmth, allowance state, transaction batching, router choice and callback implementation differ across users. An optimized hypothetical atomic entry or exit may use materially different gas. Separate transaction approvals, failed transactions and private MEV payments require additional assumptions. The calibration provides empirical proxies and dispersion; it does not turn the historical strategy simulation into an executed trade.

## Files and reproduction

- [Selected receipt table](../data/backtest/costs/gas_calibration_samples.csv): category, transaction/block/hash/time, gasUsed, actual effective gas price and route flags.
- [All 1,295 inspected receipt classifications](../data/backtest/costs/gas_calibration_inspected.csv): includes unmatched and mixed transactions, preserving the zero-match entry finding.
- [Raw receipts](../data/backtest/costs/gas_calibration_receipts.json.gz): complete receipt objects keyed by transaction hash.
- [Curve source events and scope metadata](../data/backtest/costs/gas_calibration_curve_logs.json.gz): retained 30-day event evidence and annual-query limitation.
- [Collector](../scripts/backtest_gas_calibration.py): deterministic matching, sampling, quantiles and fallback flags.

```bash
.venv/bin/python scripts/backtest_gas_calibration.py
```

Cached receipts and source logs are reused. The collector validates successful status, transaction and block correspondence, positive effective gas price, mutually exclusive categories, unique selected transactions, the sample cap and the three-receipt fallback threshold. It uses only read-only local archive RPC calls and does not submit transactions. The root cost engine is maintained separately; this task does not change its route or surcharge rules.
