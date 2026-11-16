# Execution and conversion audit

The Morpho callback mechanism supports an atomic leveraged entry and an atomic debt repayment funded by primary stUSDS redemption. Historical quotes alone do not prove that all legs of a transaction will succeed. This audit therefore separates exact route arithmetic, actual historical-state execution probes, and the counterfactual financing history.

The annual analysis still ends at Ethereum block **26,424,638**, 2026-11-16 02:37:11 UTC. A historical end-of-block simulation describes execution *against that state*. It does not establish that a trader could observe that state and obtain the same execution earlier in its block, or that the next block would leave it unchanged.

## USDC, USDS and USDT conversions

`scripts/backtest_costs.py` reads the underlying DAI/USDC LitePSM at `0xf6e72Db5454dd049d0788e411b06CfAF16853042`. A USDS trader must use the USDS wrapper at `0xA188EEC8F81263234dA3622A406892F3D630f98c`, or explicitly convert DAI and USDS through their adapters. These are distinct contracts. The wrapper sends the USDC through LitePSM, then converts the received DAI through DaiJoin and UsdsJoin; the reverse route converts USDS into DAI before buying USDC. This preserves the underlying PSM's integer toll arithmetic. [Official deployments and route description](https://developers.skyeco.com/guides/psm/litepsm/), [wrapper source](https://github.com/sky-ecosystem/usds-wrappers/blob/dev/src/UsdsPsmWrapper.sol).

For `u` raw USDC units, `g = u × 10^12` is the corresponding 18-decimal amount. The script correctly models the normal, non-exempt routes:

- USDC → USDS: output `g − floor(g × tin / 10^18)`.
- USDS → exactly `u` USDC: required input `g + floor(g × tout / 10^18)`.

`tin` or `tout` equal to the maximum uint256 halts its direction. The normal toll is not bypassed by the wrapper. Fee-exempt LitePSM functions require a whitelist; the analysis assumes no such privilege. USDC → USDS also needs sufficient pre-minted DAI in LitePSM. USDS → USDC needs sufficient USDC in its pocket and pocket allowance. The script checks those inventories. Calling permissionless `fill()` could sometimes restore the DAI buffer, subject to its ceiling and buffer constraints; this additional step is not assumed in the quoted route. [LitePSM implementation](https://github.com/sky-ecosystem/dss-lite-psm/blob/master/src/DssLitePsm.sol).

Archive checks at blocks 24,915,124, 24,915,544 and 26,415,209 confirm the wrapper's underlying PSM, USDC, USDS and UsdsJoin addresses, `tin = tout = 0`, and `live = 1`. These results are saved in [wrapper checks](../data/backtest/costs/review_wrapper_checks.json). Those spot checks do not replace each backtest row's historical inventory checks or guarantee future availability.

For USDT, the input route compares Curve 3pool and Uniswap V3 0.01%/0.05% **exact-input** USDT → USDC quotes. The repayment route finds the USDC needed for **exact-output** USDT, using a binary inversion of Curve's quote or Uniswap's exact-output quoter. Token order, decimals and QuoterV2 tuple order are correct. The PSM then handles the USDC/USDS step. The reported `conversion_cost_usds` includes stablecoin basis and price impact as well as fees. It can be negative; that represents a favorable conversion, not a negative exchange fee. [Uniswap QuoterV2 implementation](https://github.com/Uniswap/v3-periphery/blob/main/contracts/lens/QuoterV2.sol).

**Execution rounding correction:** the April entry's legacy 3pool quote promised 65,960.076481 USDC, while the actual `exchange` delivered **65,960.076480 USDC**. Funding the purchase with the exact unbuffered quote therefore caused a one-micro-USDS shortfall and reverted. The saved [negative control](../data/backtest/costs/review_atomic_entry_april_usdt_unbuffered_failure.json) reproduces the failure; adding that micro-USDS makes the complete entry succeed. The cost model now subtracts one atomic output unit from legacy 3pool quotes both for entry and during the repayment inversion.

This margin follows from the source rather than an empirical guess. For normalized gross output `D`, decimal divisor `m = 10^12`, and fee fraction `f`, `get_dy` computes `a − floor(a f)`, where `a = floor(D/m)`. Actual exchange computes `floor((D − floor(D f))/m)`. With `0 ≤ f ≤ 1` and no token transfer charge, the latter is the former or one atomic output unit smaller. USDT's `basisPointsRate` and `maximumFee` both read zero at all three execution anchors; [transfer checks](../data/backtest/costs/review_usdt_transfer_checks.json) are saved. A changed transfer fee or different state would need separate treatment. [Curve 3pool source](https://github.com/curvefi/curve-contract/blob/master/contracts/pools/3pool/StableSwap3Pool.vy).

The [full-year USDT event check](../data/backtest/costs/review_usdt_year_fee_events.json) covers every block from 23,808,806 to 26,424,638 in 53 contiguous queries. It finds no fee-parameter or deprecation events; fee parameters read zero and `deprecated` reads false at both boundaries. The two queried event topics are also present in the deployed USDT runtime. This supports the zero-transfer-charge assumption over the measured window.

## Atomic entry and exit

Morpho's `supplyCollateral` credits the recipient's collateral ledger, invokes the caller's callback, and only then pulls the collateral tokens. Inside that callback, a contract can borrow against the credited amount, convert the proceeds to USDS, combine them with its prefunded USDS equity, buy the exact required stUSDS, and approve Morpho to collect the shares. Borrowing still checks the oracle, liquidation LTV, integer debt rounding and market liquidity. It also requires the caller to own the position or have authorization. These checks are not relaxed by using a callback. [Morpho source](https://github.com/morpho-org/morpho-blue/blob/main/src/Morpho.sol), [Morpho flash actions](https://docs.morpho.org/learn/concepts/flashloans/).

For exit, `repay` reduces the position's debt before invoking its repayment callback, and pulls repayment tokens only after that callback. A contract repaying **all borrow shares** can therefore withdraw its collateral inside the callback, redeem stUSDS into USDS, convert the required amount into the loan token, and approve the final repayment pull. A separate external flash loan is not inherently necessary. Primary redemption must actually be available for the full share amount at that execution state. The PSM and any USDT bridge must also execute successfully.

The required operational conditions are concrete:

- The callback receiver must be a contract, with the necessary position authority and token approvals. It must authenticate that callbacks originate from Morpho.
- The contract needs the modeled equity before entry. It cannot fund the whole purchase merely by crediting collateral if the permitted borrowing is smaller than the purchase.
- The entry must acquire at least the collateral shares Morpho will pull. Minimum outputs and maximum repayment-conversion inputs need to be enforced atomically.
- The exit should repay borrow **shares**, allowing Morpho to determine the full contemporaneous debt and rounding. Repaying a guessed asset amount can leave debt dust and obstruct full collateral withdrawal.
- USDT approval and transfer calls need to tolerate its non-standard return behavior; legacy Curve 3pool's exchange return ABI differs from the newer stUSDS Curve pool.
- Any failed swap, insufficient primary cash, missing approval, or insufficient repayment proceeds reverts the entire transaction. A successful quote does not remove those conditions.

## Read-only execution evidence

The probe's source is [AtomicExecutionProbe.sol](../data/backtest/costs/AtomicExecutionProbe.sol), with a [reproduction script](../data/backtest/costs/review_atomic_execution.py), [compiler and runtime metadata](../data/backtest/costs/review_atomic_compilation.json), and [execution summary](../data/backtest/costs/review_atomic_summary.json). The compiled helper is injected at a synthetic address through `eth_call` state overrides. No transaction is signed or submitted.

For entry probes, only the helper's runtime code and its prefunded USDS wallet balance are overridden. The balance mapping is explicitly validated through `balanceOf`. Morpho's position/market state, protocol liquidity, pool reserves, oracles, rate parameters, PSM balances and authorization are not overridden. Calls execute through the actual historical deployed contracts.

All four complete entry probes pass. Each returns exactly the selected stUSDS collateral amount and zero unused loan/equity balance. Debt-share results also match the integer financing engine.

| Entry state | Loan asset and amount | USDS equity | stUSDS collateral purchased | Result |
|---|---:|---:|---:|---|
| 24,915,124 — April 19 | 65,929.207952 USDT | 955,083.574184 | 977,359.741976543054825877 | Pass, including one-micro-USDC 3pool correction |
| 24,915,124 — April 19 | 92,055.774380 USDC | 928,987.876284 | 977,359.741976543054825877 | Pass at entry; does not establish subsequent financing survival |
| 26,415,209 — November 14 | 577,761.875890 USDC | 89,668.671090 | 619,142.783052178704184908 | Pass at protocol maximum; does not establish subsequent financing survival |
| 26,415,209 — November 14 | 266,681.952472 USDC | 400,748.594508 | 619,142.783052178704184908 | Pass at the replay's lower debt amount |

The **April 19 exit route passes at block 24,915,544**. It withdraws 977,359.741976543054825877 stUSDS, redeems **1,022,429.538968617075558344 USDS**, and uses **65,972.390312 USDS** through the PSM wrapper and Uniswap V3 0.01% pool to repay **65,930.604054 USDT**. Final debt and collateral are zero. The identical share amount fails one block earlier with `StUsds/insufficient-unused-funds`, independently confirming the selected first-redemption boundary. [Successful exit](../data/backtest/costs/review_atomic_exit_route_24915544_USDT_65930604054.json), [predecessor failure](../data/backtest/costs/review_atomic_exit_route_24915543_USDT_65930604054.json).

A second successful exit forces Curve 3pool with the corrected inverse quote. It requires **65,978.044198 USDS**, $5.653886 more than the selected V3 route. This directly verifies that the one-output-unit margin also permits repayment execution. [3pool repayment proof](../data/backtest/costs/review_atomic_exit_route_24915544_USDT_65930604054_3pool.json).

The exit probe tests the complete **repayment route**, not a full EVM replay of the financing history. It starts with a synthetic wallet balance of the modeled stUSDS shares, supplies them to a new position, temporarily borrows enough to reproduce the modeled repayment amount, and quarantines those borrowed proceeds so they cannot fund repayment. The callback must withdraw collateral, redeem it, and obtain repayment tokens entirely from the redemption. All protocol balances and parameters at the start remain historical; only the helper code and its wallet shares are overridden. The separate financing replay supplies the modeled debt at exit and checks its path. No counterfactual Morpho market storage or protocol liquidity is injected into this proof.

These probes demonstrate route feasibility at the specified historical states. They do not deploy production strategy code, prove transaction ordering against competing traders, guarantee inclusion, simulate intervening counterfactual user behavior, or turn an unclosed episode into a completed trade. The financing replay is a separate model with its own fixed-external-flow assumption and liquidation checks.

## Gas and interpretation

Block base fees, transaction priority-fee observations and ETH/USDS oracle marks are historical inputs. Gas units are a route-dependent estimate unless measured for the exact bundle. The final helper measures **611,338–613,589 internal gas** for the USDC entries and **776,422** for the April USDT entry. These exclude transaction intrinsic/calldata gas, deployment and setup. They exceed the original generic 500,000-gas leveraged-entry budget, and the parent model's budgets were raised accordingly.

For the April exit, the measured repayment leg is **572,252 gas via V3** or **594,107 via 3pool**. Some accounts/storage are already warm because the research probe first creates its temporary position. The entire probe, including that artificial preparation, consumes 807,480 or 829,335 gas and is not the normal exit transaction's cost. These figures support a conservative cost sensitivity, not a promised receipt. Receipt calibration from a different routing contract, storage refunds and transaction-level gas accounting can also differ from these `gasleft()` deltas. Contract deployment, authorization/setup, failed transactions and MEV payments remain separate costs.

No future exit or realized P&L is assigned to the latest still-open episode. First-available primary cash is a historical competitive opportunity, not a reservation for this position. A strategy holding the full modeled shares would still need to win execution while sufficient capacity remained.
