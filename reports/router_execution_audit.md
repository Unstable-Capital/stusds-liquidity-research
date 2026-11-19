# KyberSwap and ParaSwap execution audit — November 19, 2026

The approximately 10% output difference is reproducible in actual router execution against the measured Ethereum state. At block **26,446,231**, 2026-11-19 **02:46:47 UTC**, a 2.1 million USDC purchase delivers **1,935,432.232255 stUSDS through KyberSwap**, versus **1,768,498.187378 through ParaSwap/Velora**: **9.4393% more stUSDS**. Both consume the identical input and complete successfully. These are recipient token-balance changes from read-only EVM execution, after route fees and before transaction gas.

## Results at the same block

Buy sizes are USDC input. Sell sizes are the input stUSDS's USDS NAV at the original normalization block 26,446,197; both providers receive exactly the same integer share amount. The percentage below is `Kyber output / ParaSwap output − 1`, rather than a comparison of their displayed USD marks.

| Direction and input size | Kyber actual output | ParaSwap actual output | Extra output through Kyber |
|---|---:|---:|---:|
| Buy, 2,100,000 USDC | 1,935,432.232255 stUSDS | 1,768,498.187378 stUSDS | **9.4393%** |
| Buy, 2,200,000 USDC | 2,027,456.235477 stUSDS | 1,770,475.128512 stUSDS | **14.5148%** |
| Sell, 100,000 USDS NAV | 96,411.798688 USDC | 94,844.124329 USDC | **1.6529%** |
| Sell, 175,000 USDS NAV | 167,340.415730 USDC | 155,770.621008 USDC | **7.4275%** |
| Sell, 200,000 USDS NAV | 190,735.892073 USDC | 169,921.590569 USDC | **12.2494%** |
| Sell, 1,000,000 USDS NAV | 332,752.291380 USDC | 200,348.805669 USDC* | 66.0865%* |

All 12 transactions represented in this table execute successfully at the same block. Exact integer outputs, input equality checks and individual evidence paths are in [paired final comparisons](../data/live/router-audit-2026-11-19/execution/paired_final_comparisons.json).

**The asterisk is material:** ParaSwap's original million-dollar sell response was **HTTP 400**, with `ESTIMATED_LOSS_GREATER_THAN_MAX_IMPACT`. Its transaction builder also refused that original route, even with `ignoreChecks=true`. The table's ParaSwap value comes from a separate, explicitly labeled experiment that re-requested the quote with **`maxImpact=100`** and then simulated the resulting transaction. It is not an ordinary accepted quote or evidence that the original UI would permit the trade. [Original builder rejection](../data/live/router-audit-2026-11-19/execution/velora_sell_1000000_canonical_diagnostic_build.json), [wider-guard quote](../data/live/router-audit-2026-11-19/execution/velora_sell_1000000_maximpact100_quote.json).

The same audit also executes both directions at 10,000, 100,000 and 1,000,000 input NAV/USDC, with the preceding ParaSwap million-dollar sell qualification. The smaller-size results and every execution attempt are preserved in [execution results CSV](../data/live/router-audit-2026-11-19/execution/execution_results.csv) and [JSON](../data/live/router-audit-2026-11-19/execution/execution_results.json).

## Why the output differs

Kyber's larger buy route combines the Curve discount with **direct stUSDS minting from USDS**. ParaSwap's tested route continues through Curve as the trade depletes the available stUSDS inventory. The direct deposit/mint leg executes in the actual deployed vault. This does not require stUSDS redemption liquidity; the original baseline has zero primary redemption capacity but substantial deposit capacity. [Baseline controls](../data/live/router-audit-2026-11-19/baseline/controls.json), [2.1 million buy execution](../data/live/router-audit-2026-11-19/execution/kyberswap_buy_2100000_canonical_final_b26446231_simulation.json).

For sells, Kyber accesses **signed limit orders and additional conversion paths** beyond the principal Curve pool. Full execution validates the relevant maker balances, approvals, predicates and downstream swaps at that block. One counterasset is **scrvUSD**, which redeems to **crvUSD**; an ERC-4626 hop in this path is not evidence that stUSDS itself was redeemed. The on-chain symbol checks are saved in [route token metadata](../data/live/router-audit-2026-11-19/execution/route_tokens.json). Other routes also contain token and pool combinations that vary by size. Route-level success is the evidence here; no standalone depth guarantee is assigned to those individual sources.

ParaSwap's tested anonymous quote includes a **0.01% output fee, or one basis point**. The actual transaction return and recipient balance confirm that withholding for the 2.1 million buy and 175,000 NAV sell, subject to integer rounding. A direct Curve-plus-zero-fee-PSM gross-output control reconciles to the router's gross within one atomic output unit. That fee is far smaller than the large output gaps. [Fee reconciliation](../data/live/router-audit-2026-11-19/execution/paraswap_direct_fee_reconciliation.json). Kyber's measured output likewise includes the fees charged within its executed paths and limit-order fills.

The million-dollar sell remains an extremely poor exit in absolute terms: even Kyber returns only about 33.28% of the input's normalization NAV. A relative improvement between aggregators does not imply near-NAV liquidity at that size.

## Route freshness matters

The original Kyber 100,000 and 1,000,000 NAV sell calldata succeeds at **every block 26,446,197–26,446,214**, then fails from **26,446,215**, timestamp **02:43:35 UTC**, through the inspected recheck block 26,446,226. The router returns the generic nested error `Call failed`; input and output balance changes are both zero on those reverts. Every block in this interval was checked. [100,000-size failure window](../data/live/router-audit-2026-11-19/execution/kyber_sell_100000_failure_window.json), [million-size failure window](../data/live/router-audit-2026-11-19/execution/kyber_sell_1000000_failure_window.json).

The old router payloads explicitly contain an outer transaction deadline of **03:42:27 UTC**, and their shared large limit order expires on December 17. Those expiries do not explain the 02:43:35 failure. No stUSDS or the inspected limit-order-contract logs occur in that first failing block. The specific failing nested hop or constraint was not localized; these observations do **not** establish that maker or pool liquidity disappeared.

Fresh quotes and rebuilt calldata restore successful execution at block **26,446,231**, with the sell outputs shown in the table. The 2.1 million buy and 175,000 NAV sell also pass repeated execution at both the original common block and later states. This demonstrates a price advantage available in the sampled states and a concrete need to refresh the complete route before execution. Future inclusion, competing fills and future state are outside the proof.

## Method and reproducibility

[router_execution_audit.py](../scripts/router_execution_audit.py) sends the unmodified provider route object to the unsigned transaction builder. Kyber uses `POST /ethereum/api/v1/route/build`; ParaSwap uses `POST /transactions/1`. Builds request 100 bps slippage tolerance, and the results report the **actual balance delta**, not the transaction's lower minimum-output bound. Kyber's API gas estimation is disabled, and ParaSwap's builder balance/gas checks are skipped because the synthetic account is funded only inside the subsequent local `eth_call`. Those API flags do not bypass any on-chain checks in our execution. [Kyber official builder specification](https://api-docs.kyberswap.com/aggregator-api.html), [Velora official SDK transaction implementation](https://github.com/VeloraDEX/paraswap-sdk/blob/master/src/methods/swap/transaction.ts).

The synthetic helper first performs a normal token approval, then calls the exact returned router target and calldata. It records the caller's input and output balances before and after the router call, plus success/revert data. Successful cases consume the full specified input. Reverting cases leave token balances unchanged.

Only two items are overridden: the helper's code at a synthetic address, and that wallet's input-token balance. The input balance storage slot is validated by a separate `balanceOf` call: USDC slot 9, stUSDS slot 2. **No protocol cash, pool reserves, maker balances, maker approvals, vault redemption limits, or oracle values are changed.** The public ParaSwap builder rejects the initial low numerical synthetic address; a deterministic unused address resolves that input-validation issue. Both identities and checks are retained in the evidence.

The [helper source](../data/live/router-audit-2026-11-19/execution/RouterExecutionProbe.sol), [compiler version/settings/runtime hash](../data/live/router-audit-2026-11-19/execution/compiler.json), full build requests/responses, calldata, block hashes, state overrides and EVM returns are retained under [the execution directory](../data/live/router-audit-2026-11-19/execution/). No private key, signature generation, transaction submission, or persistent on-chain approval is used.

Example reproduction from the repository root:

```bash
.venv/bin/python scripts/router_execution_audit.py \
  --quote data/live/router-audit-2026-11-19/quotes/kyberswap_buy_2100000.json \
  --provider KyberSwap --label example_buy_2100000 --block 26446231
.venv/bin/python scripts/router_execution_audit.py --summarize
```

Rebuilding later can fail if the public API rejects an aged route, even though its saved original calldata remains reproducible against the recorded archive state. Saved transaction metadata can be replayed with `--transaction PATH --block BLOCK --label LABEL`. The measurements are independent state-reset simulations, not cumulative trades and not firm orders reserving liquidity. Gas figures in raw results cover the router call only; the output comparisons exclude network gas and any transaction inclusion premium.
