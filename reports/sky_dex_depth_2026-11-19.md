# Ethereum SKY DEX exit depth — 19 November 2026

This study measures exact-input sales of Ethereum SKY into USDC, USDT, and USDS using saved KyberSwap and Velora routes. The providers and settlement endpoints overlap in their underlying pools. Each quoted route is an alternative way to sell the same SKY inventory. The headline depth uses the best captured route at each measured input. A globally optimal allocation across every Ethereum venue would require a wider search.

Controls and simulations use Ethereum block **26,446,457**, timestamp **2026-11-19T03:32:23+00:00**, and hash `0x5dfc05e2f27760e75052d6a5d72bda446a590050f3a4dc3ccf17995ecbd7444f`. This was the latest block at retrieval and was still awaiting finality. Public API quote observations span **2026-11-19T03:35:30.507708+00:00 to 2026-11-19T03:45:00.373759+00:00**. Those quotes use each provider’s live state. The evidence preserves their original output amounts alongside the separate common-block controls.

The common reference is **$0.048795 per SKY**, the median of Coinbase SKY/USD, Kraken SKY/USD, and FX-normalized OKX SKY/USDT mids at 03:32:31–32 UTC. Fixed valuation rates are USDC/USD 0.99975 and USDT/USD 0.998865. USDS is valued through the Sky PSM conversion into USDC, followed by the USDC/USD rate. An on-chain check confirmed `tin=tout=0`. The routes deliver native USDC, USDT, or USDS. Dollar figures value those stablecoin proceeds, and receiving fiat would require a separate conversion. Every row also carries its provider and endpoint’s small-trade reference, allowing the reader to distinguish a local DEX premium or discount from sale impact.

Average execution loss means `1 − total dollar proceeds / (SKY sold × reference price)`. Marginal depth estimates the price for additional SKY near the sale size through finite differences. A 20% average loss can accompany a larger drop in the final traded price. Route output includes swap and quoted partner fees. Gas is reported separately. CEX combination figures exclude CEX taker fees and gas.

| Price-drop definition | Target vs common reference | SKY input bracket | Reference input value bracket | Cash at retained lower input |
|---|---:|---:|---:|---:|
| Average execution | 1% | 1,905,042–1,943,819 | $92,957–$94,849 | $92,064 |
| Average execution | 2% | 3,611,200–3,649,976 | $176,208–$178,101 | $172,808 |
| Average execution | 5% | 9,626,531–9,704,083 | $469,727–$473,511 | $446,489 |
| Average execution | 10% | 18,477,535–18,632,640 | $901,611–$909,180 | $813,777 |
| Average execution | 20% | 35,404,018–35,714,229 | $1,727,539–$1,742,676 | $1,382,967 |
| Marginal finite difference | 1% | 819,306–858,082 | $39,978–$41,870 | $39,772 |
| Marginal finite difference | 2% | 1,905,042–1,943,819 | $92,957–$94,849 | $92,064 |
| Marginal finite difference | 5% | 4,740,716–4,818,269 | $231,323–$235,107 | $225,419 |
| Marginal finite difference | 10% | 9,636,537–9,791,643 | $470,215–$477,783 | $446,800 |
| Marginal finite difference | 20% | 18,962,864–19,273,075 | $925,293–$940,430 | $832,868 |

The marginal metric is the centered slope `[C(1.025Q) − C(0.975Q)] / (0.05Q)`, with a minimum half-width of 1,000 SKY, using independently quoted candidate routes. It estimates the average incremental price over that interval. An exact final pool price would require a separate state calculation. Bisection uses the best captured Kyber/Velora USDC outputs. All three settlement endpoints are compared at each retained lower input. USDT or USDS outputs can be better at individual points, so the bounds apply to the stated candidate search. The exact input/quote pairs and every bisection observation are retained in `threshold_search.json`.

Quotes were acquired at different times and route optimization is discrete. This can make the apparent cash curve or its finite differences noisy. For example, the initial $100,000 Kyber/USDC observation showed approximately 0.9917% average shortfall, while the later 1% bisection returned a lower input bracket. One of 142 densely adjacent cash intervals decreases near $902,000 input. That interval produces an economically unusable raw secant and should be flagged as quote noise. The displayed brackets describe the saved search observations and can differ from earlier or later quotes. The evidence retains the raw adjacent secants and flags for decreasing cash. At retained band inputs, allowing USDT/USDS settlement improves captured cash by 0–14.24 basis points relative to the USDC candidates. The cash column includes those improvements, and the bisection retains its stated USDC scope.

The verified Uniswap V2 SKY/USDS pool `0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c` held **78,505,155.496790 SKY and 3,844,039.685115 USDS** at the common block. Its fee-free reserve mid was 0.048965442598 USDS/SKY. An exact constant-product control includes the pool’s 0.3% fee and computes average and marginal thresholds directly from those reserves. This single-pool control is shown separately because aggregator routes already use its inventory. Its 20% marginal-derivative threshold is approximately $454,008 of reference SKY value, versus approximately $961,663 for 20% average loss. See `v2_exact_threshold_control.csv`.

The fixed $200 million input is 4,098,780,612.767701608771390511 SKY. Actual debt-bearing pledged collateral is 9,149,116,600.441102947790765285 SKY at this block, confirmed separately by the complete urn inventory. Debt-free locked SKY is excluded. Selling all pledged collateral is an intentionally severe stress test. The sale simulates an unencumbered owner. Currently the auction circuit breaker prevents this disposition. The simulation scope covers an immediate sale from a synthetic wallet. Repayment, collateral unlocking, auction pacing, market-maker replenishment, arbitrage inflows, and off-chain buyers would require additional modeling.

| Stress scenario | DEX SKY input | Best simulated DEX cash, USD mark | CEX gross cash | Conditional combined cash |
|---|---:|---:|---:|---:|
| $200 million sale on DEXs | 4,098,780,612.767702 | $4,764,984.44 | $0.00 | $4,764,984.44 |
| All pledged SKY sold on DEXs | 9,149,116,600.441103 | $4,823,705.55 | $0.00 | $4,823,705.55 |
| $200 million sale through CEXs, then DEXs | 4,043,028,451.381240 | $4,762,550.86 | $2,647,346.10 | $7,409,896.96 |
| All pledged SKY through CEXs, then DEXs | 9,093,364,439.054642 | $4,822,208.99 | $2,647,346.10 | $7,469,555.09 |

The two residual scenarios first remove **55,752,161.38646135304630592 SKY**, the final 27-book CEX inventory at a 20% bid-price cutoff, with gross proceeds of **$2,647,346.0992705382452**. They then quote and simulate the remaining tokens on DEXs. CEX and DEX snapshots are independent. Shared market makers, transfers, fees, order limits, latency, and liquidity withdrawal can invalidate this conditional combination. Each token and each cash receipt is counted once. Native output amounts, chosen provider, original impact guard, and each execution artifact are retained in `stress_scenarios.json`.

Velora default HTTP 400 responses containing a `priceRoute` are retained as diagnostic rejected routes. For extreme stress inputs, a separate request explicitly sets `maxImpact=100`. Those controlled quotes are labeled and their unsigned calldata is simulated. This setting permits a quote with a larger price impact while preserving existing pool liquidity. The evidence also preserves each original rejection. Kyber and Velora are benchmarked using identical integer SKY input, and Velora output uses `destAmountAfterFee`.

Execution checks use the existing research router probe. The SKY balance mapping was independently verified at slot 2 against a real pool holder. The overrides fund the synthetic wallet’s SKY balance entry and install its helper runtime. Pool reserves, oracle values, maker inventories, router code, and protocol limits retain their actual state. Passing simulations consume the entire specified SKY input and measure actual recipient output at the common block. A later transaction would require a fresh execution check. The work used unsigned calldata and read-only calls.

**9 consistency checks passed**, covering **378 quote records** and **10/10 successful saved simulations**. The directory `data/live/sky-exit-2026-11-19/dex/` contains full quote envelopes, the shared reference, reserve snapshot, both depth definitions, every search observation, all simulation requests/responses, and exact CEX residual arithmetic.

```bash
.venv/bin/python scripts/sky_dex_depth_20261119.py --validate --report
# Optional collection of missing quotes. Existing responses are reused.
.venv/bin/python scripts/sky_dex_depth_20261119.py --collect
.venv/bin/python scripts/sky_dex_depth_20261119.py --refine
```

The interfaces are documented in the [Kyber aggregator API](https://api-docs.kyberswap.com/aggregator-api.html), [Velora Market API](https://www.velora.xyz/docs/api-reference/market/prices), and [Uniswap V2 pair source](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol). The saved API and Ethereum records support the numerical findings.
