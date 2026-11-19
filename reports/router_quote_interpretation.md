# Interpreting KyberSwap and ParaSwap/Velora stUSDS quotes

**The reported approximately 10% difference is reproducible in actual token output at sufficiently large sizes. It is principally a routing difference in the tested cases.** At a common Ethereum state, a 2.1 million USDC purchase returned **1,935,436.727135 stUSDS through Kyber versus 1,768,498.332466 through Velora: 9.439556% more shares**. Both built router calls succeeded and consumed the entire same input. A separate 175,000 USDS NAV-equivalent sale returned **167,340.234944 USDC through Kyber versus 155,770.406629 through Velora: 7.427488% more USDC**. These are simulated balance deltas from the real router calldata, not their USD display estimates.

The buy-side comparison does **not** imply a 9.44% discount to stUSDS NAV. At the common block, Kyber's average purchase price was **1.08502643 USDC/stUSDS, only 0.149288% below NAV** assuming USDC/USDS parity; Velora's price was **1.18744811, 9.276176% above NAV**. Kyber's additional shares correspond to an 8.625360% lower unit purchase price than Velora. Distinguish a router's extra output, the inverse unit price, and discount to NAV.

Evidence is from **2026-11-19 approximately 02:40–02:45 UTC**, with common-state router simulations at block **26,446,197**, timestamp **02:39:59 UTC**, hash `0xd08aaa28cc8624c85121a8d7218292df845f99d32050b8a4275dc2d03b0cee80`. API quotes were requested later and do not themselves support a common historical block parameter. The simulations deliberately replay their built calldata against the common state. This establishes feasibility in that state, not a persistent fill guarantee. Later live-repeat evidence, if available, is retained separately in the execution directory.

Only stUSDS at `0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9` and USDC at `0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48` are the comparison's endpoints. stUSDS uses 18 decimals; USDC uses 6. The common NAV, queried from the stUSDS contract, is **1.086648666479684202 USDS/stUSDS**. A later independent metadata control at block 26,446,198 gives 1.086648740970750994; these anchors are kept distinct.

## How the larger differences arise

For the 2.1 million USDC buy, both providers first convert USDC into USDS through the LitePSM. **Kyber's selected route sends 649,131.489048 USDS through Curve and deposits the remaining 1,450,868.510952 USDS directly into the stUSDS ERC-4626 vault.** Velora sends all 2.1 million USDS through the same Curve pool. The Curve-only path moves the pool far enough that additional purchases cost much more than minting at NAV. Actual router execution verifies that Kyber's direct deposit leg is usable in the tested state. Inability to redeem existing stUSDS for cash does not, by itself, prohibit depositing new USDS.

For the 175,000 NAV-equivalent sell, the fixed input is **161,045.612439696276138678 stUSDS**. Kyber routes approximately 68,258.617756 shares through the main Curve pool, 67,051.964271 through stUSDS/scrvUSD limit orders, and 25,735.030413 through stUSDS/USDC limit orders. Subsequent legs convert intermediate assets into USDC. Velora routes the full input through the main stUSDS/USDS Curve pool and LitePSM. Kyber's additional sell liquidity is executable in the tested state, but is order-dependent and should not be treated as permanently available pool TVL.

The raw Kyber responses also contain fallback comparisons under `extra._ce.ces`. These are **not additional selected allocations**. Counting them as actual trades would double-count input and misdescribe the route. [Selected and fallback hops are explicitly separated](../data/live/router-audit-2026-11-19/route_hops.csv).

| Direction and input label | Kyber quoted output | Velora quoted output after partner fee | Kyber extra output | Quote status |
|---|---:|---:|---:|---|
| Buy, 10,000 USDC | 9,422.107500 stUSDS | 9,421.164672 stUSDS | 0.010008% | Both accepted |
| Buy, 100,000 USDC | 93,520.768992 stUSDS | 93,511.398295 stUSDS | 0.010021% | Both accepted |
| Buy, 1,000,000 USDC | 923,149.517900 stUSDS | 922,841.852122 stUSDS | 0.033339% | Both accepted |
| Buy, 2,000,000 USDC | 1,843,409.655700 stUSDS | 1,762,469.208952 stUSDS | 4.592446% | Both accepted |
| Buy, 2,100,000 USDC | 1,935,434.876322 stUSDS | 1,768,498.264200 stUSDS | 9.439456% | Both accepted; execution verified separately |
| Buy, 2,200,000 USDC | 2,027,459.005594 stUSDS | 1,770,475.162406 stUSDS | 14.514965% | Both accepted |
| Sell, 10,000 NAV-equivalent | 9,700.456028 USDC | 9,699.486612 USDC | 0.009995% | Both accepted |
| Sell, 100,000 NAV-equivalent | 96,411.975683 USDC | 94,843.982680 USDC | 1.653234% | Both accepted |
| Sell, 175,000 NAV-equivalent | 167,340.293332 USDC | 155,770.507519 USDC | 7.427456% | Both accepted; execution verified separately |
| Sell, 200,000 NAV-equivalent | 190,735.764421 USDC | 169,921.504626 USDC | 12.249338% | Both accepted |

This table shows API quotes at their individual request times, **not** common-state simulation outputs. The exact inputs match across each provider pair. Buy labels are USDC input; sell labels convert USDS NAV notional into the same number of stUSDS shares using the common NAV. Outputs exclude separately paid transaction gas. [All 21 paired sizes](../data/live/router-audit-2026-11-19/interpretation/ladder_comparison.csv), [same-block execution comparisons](../data/live/router-audit-2026-11-19/interpretation/execution_comparison.csv).

At a 1 million NAV-equivalent sell, Velora returned **HTTP 400**, `ESTIMATED_LOSS_GREATER_THAN_MAX_IMPACT`, with a diagnostic impact of **79.80%**. Its embedded 200,348.806840 USDC result is **a rejected diagnostic route**, not a normal accepted quote. Kyber's 332,752.257284 quote was accepted and its built route executed for 332,751.873656 USDC in the common-state simulation. A separately requested Velora `maxImpact=100` control executed for 200,348.807266 USDC; that changed acceptance policy rather than improving the route. Do not silently replace the rejected default request with this control. The official [Velora SDK](https://github.com/VeloraDEX/sdk/blob/master/src/methods/swap/rates.ts) defines `maxImpact` in percent and a default 15% check.

## Fees, metadata and units do not explain the large tested gap

Independent controls use exactly **10,000 USDC** for the buy and **10,000 stUSDS shares** for the sell. The latter differs from the ladder's 10,000 NAV-equivalent sell.

| Fixed-input control | Kyber output | Velora gross output | Velora output after fee |
|---|---:|---:|---:|
| 10,000 USDC buy | 9,422.113050062172 stUSDS | 9,422.111816086210 stUSDS | 9,421.169604904601 stUSDS |
| 10,000 stUSDS sell | 10,539.654298 USDC | 10,539.656350 USDC | 10,538.602384 USDC |

In both controls, Velora reports `partner="anon"`, `partnerFee=0.01`: a **1 bp, or 0.01%, deduction from output**. Across all 21 ladder responses, the API's exact raw amount follows **`destAmountAfterFee = round_half_up(destAmount × 9999 / 10000)`**, rounding to the nearest output atomic unit. Ten responses are one atomic unit above flooring; the two independent controls happen to give the same result under either rule. Repeating the controls with `partnerFeeBps=0` preserves the same gross quote, changes `partnerFee` to zero, and removes the deduction. This establishes the observed API fee and rounding behavior, not a universal claim about contract fee arithmetic. Do not confuse response `partnerFee=0.01` with request `partnerFeeBps=0.01`; the [request parameter is documented in basis points](https://github.com/VeloraDEX/sdk/blob/master/src/methods/swap/rates.ts).

The sampled Kyber responses have empty `extraFee` fields. Its [published fee schedule](https://docs.kyberswap.com/getting-started/fee-schedule.md) distinguishes direct same-chain aggregator protocol fees from integrator fees, positive-slippage surplus, and other Kyber products. These sampled output amounts do not show an additional configured integrator deduction. Pool fees still apply; fees for other Kyber products should not be added indiscriminately to an aggregator quote.

The **main Curve pool's base fee is 10 bp, not 1 bp**. Its off-peg multiplier is 5×. Integer reconstruction at the controls' advertised blocks gives an effective **20.807273 bp buy fee** and **21.364874 bp sell fee** for the relevant 10,000-unit trades. These are already included in `get_dy` and the route output. The administrator receives 50% of the charged fee; it is not a second trader fee. The [Curve views implementation](https://docs.curve.finance/developer/amm/stableswap-ng/utility-contracts/views/) calculates the dynamic fee on the swap output before converting back to token units. All six retained integer reconstructions exactly match the deployed `get_dy` calls. [Raw calls and fee calculations](../data/live/router-audit-2026-11-19/interpretation/curve_fee_controls.json).

USD metadata differs even when token output is essentially the same. For the control buy, Kyber values its stUSDS output at **$9,956.424465**, while Velora values its gross output at **$10,151.807704**. The implied per-share display prices are **$1.05670824** and **$1.07744505**, respectively: Velora's metadata mark is 1.962397% higher. For the control sell, the implied stUSDS marks are $1.05643132 and $1.07744505, a 1.989124% difference in the same direction. The metadata also assigns slightly different USD marks to USDC. These display estimates are neither contract NAV nor the quantity the router transfers. They do **not** account for the observed 9.44% extra-share result, which is independently measured in token balances. [Exact control calculations](../data/live/router-audit-2026-11-19/interpretation/control_reconciliation.csv).

Using an assumed one-dollar share instead of the control NAV would introduce an **8.664874% unit-value difference**. That is numerically close to the reported discrepancy, but **the controlled requests do not make that error**, and execution evidence supports route choice as the explanation for the tested large trades. We cannot infer the exact configuration of the user's earlier UI comparison from this audit alone.

## Timing, slippage and the comparison rule

The small pre-partner-fee differences reconcile exactly to state timing. Kyber's control buy and sell Curve outputs match `get_dy` at hop block **26,446,196**. Velora's control buy matches block **26,446,198**, and its control sell matches **26,446,199**. Velora's route-level block can differ from a hop's block. The USDS-to-USDC conversion additionally truncates 18-decimal USDS into 6-decimal USDC; the API then rounds its fee-adjusted output to the nearest atomic unit. These rounding effects do not create a percentage-scale discrepancy. Velora's control responses advertised `Cache-Control: public, max-age=4`; Kyber's HTTP response reported a dynamic cache result. Neither HTTP header establishes that every underlying pricing state is from the latest block.

Some complex Kyber hops report block zero or much older block metadata. That alone does not prove stale pricing: the tested complex routes actually succeeded against the common state. Treat each field according to its source and rely on the built calldata and measured balance changes. The [Kyber API specification](https://docs.kyberswap.com/developer-guide/aggregator-api/aggregator-api-specification/evm-swaps.md) separates route discovery from transaction construction, describes USD amounts as estimates, and recommends refreshing routes after short delays. Our controls use its public V1 route endpoint.

For both directions we use **exact-input requests**, therefore Velora's API `side=SELL` is correct even for a human-described “buy stUSDS” trade. API `side=BUY` means specifying a destination amount instead. [Velora's SDK documents those raw-unit semantics](https://github.com/VeloraDEX/sdk/blob/master/src/methods/swap/rates.ts). Compare Kyber `amountOut` with Velora **`destAmountAfterFee` when present**, otherwise `destAmount`, after applying the destination token's decimals. Compare raw token amounts, then separately subtract gas if calculating net economics.

Slippage tolerance is a transaction's adverse-execution allowance, not an additional quoted exchange fee. The execution probes use a 100 bp tolerance and record actual received output; they do not subtract 1% from the measured receipt. Likewise, an API price-impact percentage depends on its reference valuation and trade size and should not be substituted for the stUSDS NAV discount. At 175,000 NAV-equivalent, even Kyber's better executed sale is **4.377009% below NAV**; Velora's is **10.988339% below NAV**.

## Reproduction and limits

Run the offline reconciliation from the repository root:

```bash
.venv/bin/python data/live/router-audit-2026-11-19/interpretation/analyze.py
```

It checks identical paired inputs, exact half-up fee-adjusted output rounding across all 21 Velora ladder responses, zero-fee controls, six exact Curve outputs, and the two selected same-state router execution pairs. It writes precise decimal CSVs and a SHA-256 input manifest under [`interpretation/`](../data/live/router-audit-2026-11-19/interpretation/). Original responses, request parameters, HTTP statuses, timestamps and retrieved official documentation are retained there or under the adjacent [`quotes/`](../data/live/router-audit-2026-11-19/quotes/) directory.

The execution proofs use actual deployed router calldata with synthetic wallet balances and a local helper-code override. They do not override protocol liquidity, vault limits, order-maker balances or allowances, and no transaction is signed or submitted. They prove receipt of final tokens in the selected state. They do not reproduce a public-mempool transaction's ordering, future order availability, wallet-specific restrictions, or gas cost paid by a real transaction. The displayed internal gas counts are not transaction-receipt gas and should not be presented as a precise execution-cost estimate. The parent execution audit owns fresh-state repeats and the complete probe methodology.
