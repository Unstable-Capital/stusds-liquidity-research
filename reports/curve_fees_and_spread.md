# Curve fees and the buy/sell discount gap

**Measured pool:** Ethereum [Curve USDS/stUSDS](https://etherscan.io/address/0x2c7c98a3b1582d83c43987202aeff638312478ae). **Quote snapshot:** finalized block **26,424,830, 16 November 2026 03:15:35 UTC**. The original 02:37:11 snapshot is also reproduced in the data.

**The pool charges a fee in each direction. That raises the buy price and lowers the sell price, so the buy/sell gap includes roughly two fees, plus price impact.** Both prices are below stUSDS NAV because of the pool's imbalance. The reported NAV discounts are not fee percentages.

## The actual fee

| Fee measure | On-chain result |
|---|---:|
| Configured base swap fee | **0.10000% = 10 basis points** |
| Current marginal dynamic fee, either direction | **0.12715651% = 12.715651 basis points** |
| Off-peg multiplier | 5× |
| Maximum dynamic fee under these parameters | **0.50000% = 50 basis points** |
| Protocol share of the fee already charged | 50%; not an additional charge |

The base fee applies at balanced, value-adjusted reserves. The dynamic fee rises when the pool is imbalanced. For a finite swap, the fee uses the average of the before/after normalized balances. Smaller stUSDS purchases add scarce USDS and move this pool toward balance. Very large purchases can overshoot that balance, even while their midpoint-based fee remains low. Selling stUSDS removes USDS and makes the imbalance worse, increasing the fee over these sizes.

The contract expresses fees in units of `10^10`; `fee=10,000,000` means 0.10%. The fee is deducted from the swap's gross output. The table's percentages therefore measure the fraction of output removed relative to the same invariant calculation without the trading fee. They are not an extra charge on top of `get_dy`: quoted outputs already include them. Gas, aggregator charges and other route legs remain separate. [Curve integration guide](https://docs.curve.finance/developer/integration/stableswap-ng/)

## Measured buy and sell fees by size

Buys spend the stated amount of USDS. Sells tender stUSDS worth that amount at NAV. Every quote begins from the same pool state; these are alternative trades, not a sequential round trip.

| Notional, USDS | Buy fee | Sell fee | Buy discount to NAV, after fee | Sell discount to NAV, after fee |
|---:|---:|---:|---:|---:|
| 1 | 0.127156% | 0.127157% | 0.255210% | 0.508714% |
| 1,000 | 0.127089% | 0.127224% | 0.254369% | 0.509686% |
| **10,000** | **0.126491%** | **0.127833%** | **0.246948%** | **0.518615%** |
| 50,000 | 0.123958% | 0.130681% | 0.216970% | 0.562413% |
| 100,000 | 0.121065% | 0.134585% | 0.185169% | 0.628974% |
| 200,000 | 0.116075% | 0.143725% | 0.134943% | 0.826774% |
| 250,000 | 0.113927% | 0.149080% | 0.114554% | 0.984208% |
| 286,000 | 0.112509% | 0.153309% | 0.101300% | 1.142852% |
| 500,000 | 0.105961% | 0.181743% | 0.038232% | 8.459069% |
| 1,000,000 | 0.100016% | 0.197549% | −0.090168% | 52.175166% |

The **52.18% million-dollar sell discount is predominantly price impact and depleted stablecoin inventory**, not a 52% Curve fee. Its trading fee is approximately 0.19755% of gross output. Even with the trading fee removed from the calculation, the sell discount would be **52.08050%**.

![Fees and the gap between buy and sell quotes](../figures/curve_fee_analysis.png)

## Why a roughly 0.127% fee creates a roughly 0.254% tiny-trade gap

Let `P` be the marginal price before fees, `N` stUSDS NAV and `f` the output fee fraction. Ignoring price impact and rounding:

```text
Buy price per stUSDS  = P / (1 − f)
Sell price per stUSDS = P × (1 − f)
Price gap / NAV      = (P / N) × [1 / (1 − f) − (1 − f)]
                    ≈ 2 × f × P / N
```

At tiny size, the pool's pre-fee price is about **0.38204% below NAV**. The fee moves the purchase price up, leaving a **0.25521% buy discount**, and moves the sale price down, creating a **0.50871% sell discount**. Their gap is **0.25350 percentage point**, approximately two one-way fees. Subtracting the buy fee from the sell fee would give the wrong explanation.

At 10k, the decomposition is:

| Component | Buy discount to NAV | Sell discount to NAV | Gap, percentage points |
|---|---:|---:|---:|
| Same invariant quotes before trading fees | 0.373127% | 0.391282% | 0.018155 |
| Actual quotes after dynamic fees | 0.246948% | 0.518615% | 0.271667 |

Thus approximately **0.253511 percentage point** of this gap comes from fees applied on both sides, with **0.018155 percentage point** already present from the two finite trades' opposite price impacts. The formula is slightly more precise than simply adding the two quoted fee percentages because the fee is charged on output, while discounts are expressed relative to NAV.

No additional fixed bid/ask spread is charged independently. The spread emerges from fees and the pool invariant. For larger trades, finite price impact can dominate. Buying then selling in succession changes the pool state, so this table does not directly measure the proceeds of a same-wallet round trip.

## Reproduction and validation

The script reads the pool's balances, rate multipliers, amplification, base fee, off-peg multiplier and directional `dynamic_fee` views at both historical blocks. It reproduces the invariant, output and fee using the exact integer operation order in the retained contract source. **All 40 calculated net outputs exactly match deployed `get_dy`**, and the marginal fee calculation matches both directional on-chain getters.

The no-fee column holds the invariant and initial balances fixed and removes only the fee term. It is an analytical decomposition, not an available execution route or a transaction with fee settings changed. Curve's [view-contract implementation](https://docs.curve.finance/developer/amm/stableswap-ng/utility-contracts/views/) specifies the same average-balance fee calculation.

Run `.venv/bin/python scripts/curve_fee_analysis.py` from the repository root. Outputs: [all directional quotes](../data/processed/curve_fee_analysis.csv), [fee parameters and checks](../data/processed/curve_fee_summary.json), [raw reads and integer calculations](../data/raw/curve_fee_analysis.json), [retained Curve source](../data/raw/dex_CurveStableSwapNG.vy). No transactions or persistent state changes are used.
