# Ethereum stUSDS → USDC: current sell quotes

**Direction: sell stUSDS and receive USDC.** All trade sizes below are **actual stUSDS shares**, not dollar values or amounts of USDC being invested.

Quote receipts: **2026-11-19T02:58:38.363389+00:00–2026-11-19T02:58:51.078593+00:00**. On-chain anchor: block **26,446,289**, **2026-11-19T02:58:23+00:00**. NAV: **1.086655519679204752 USDS per stUSDS**. The USDS NAV column assumes stablecoin parity for a dollar interpretation; quoted USDC quantities are literal token outputs.

**The sell-side gap is reproduced:** at **175,000 stUSDS**, Kyber quotes **181,534.88 USDC** versus **164,889.82 USDC** through ParaSwap, **10.0947% more USDC**. Both built routes successfully execute against the same Ethereum state. The tested difference reflects additional executable bids in Kyber's route; there is no evidence of a material overstatement of its final USDC output in these simulations.

At this size, average sale prices are **1.037342 USDC/stUSDS on Kyber** and **0.942228 on ParaSwap**. These are respectively **4.5381%** and **13.2911% below NAV**, assuming stablecoin parity. A better sale quote is still below the vault's accounting value.

## Sale-size comparison

| Actual stUSDS sold | NAV value, USDS | Kyber USDC received | ParaSwap USDC received | Kyber extra output |
|---:|---:|---:|---:|---:|
| 10,000 | 10,866.56 | 10,539.72 | 10,538.66 | 0.0100% |
| 50,000 | 54,332.78 | 52,441.11 | 52,274.21 | 0.3193% |
| 100,000 | 108,665.55 | 104,741.31 | 102,659.95 | 2.0274% |
| 150,000 | 162,998.33 | 156,101.11 | 147,504.77 | 5.8278% |
| 175,000 | 190,164.72 | 181,534.88 | 164,889.82 | 10.0947% |
| 200,000 | 217,331.10 | 206,818.61 | 177,077.30 **rejected diagnostic** | — |
| 250,000 | 271,663.88 | 253,241.51 | 189,053.60 **rejected diagnostic** | — |
| 500,000 | 543,327.76 | 323,251.42 | 198,618.85 **rejected diagnostic** | — |
| 1,000,000 | 1,086,655.52 | 333,523.15 | 200,469.93 **rejected diagnostic** | — |
| 2,000,000 | 2,173,311.04 | 338,401.97 | 201,033.22 **rejected diagnostic** | — |

Outputs include the fees charged in the quoted route and exclude Ethereum gas. **Rejected diagnostic** means the response carries an excessive-price-impact error, even if its body includes a numerical route. Such a response is not an accepted offer. The gap is calculated only for pairs accepted by both APIs.

![stUSDS sale prices by size](../figures/stusds-sell-2026-11-19T0257Z/sell_price.png)

## Kyber's sale quote versus Sky NAV / nominal redemption value

The benchmark is **1.086655519679204752 USDS per stUSDS**, from the stUSDS vault at the stated block. Assuming the observed USDS/USDC PSM parity, the haircut is `1 − quoted USDC / (stUSDS shares × NAV)`. It includes route fees and execution price impact, but excludes gas. This is different from Kyber's percentage advantage over ParaSwap.

| Actual stUSDS sold | Sky NAV value, USDS | Kyber USDC received | Kyber USDC/stUSDS | Below NAV | Shortfall versus NAV, at stablecoin parity |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 10,866.56 | 10,539.72 | 1.053972 | 3.0078% | 326.84 |
| 50,000 | 54,332.78 | 52,441.11 | 1.048822 | 3.4816% | 1,891.66 |
| 100,000 | 108,665.55 | 104,741.31 | 1.047413 | 3.6113% | 3,924.25 |
| 150,000 | 162,998.33 | 156,101.11 | 1.040674 | 4.2315% | 6,897.22 |
| 175,000 | 190,164.72 | 181,534.88 | 1.037342 | 4.5381% | 8,629.84 |
| 200,000 | 217,331.10 | 206,818.61 | 1.034093 | 4.8371% | 10,512.50 |
| 250,000 | 271,663.88 | 253,241.51 | 1.012966 | 6.7813% | 18,422.37 |
| 500,000 | 543,327.76 | 323,251.42 | 0.646503 | 40.5053% | 220,076.34 |
| 1,000,000 | 1,086,655.52 | 333,523.15 | 0.333523 | 69.3074% | 753,132.37 |
| 2,000,000 | 2,173,311.04 | 338,401.97 | 0.169201 | 84.4292% | 1,834,909.07 |

For **175,000 stUSDS**, nominal Sky NAV is **190,164.72 USDS**, while Kyber quotes **181,534.88 USDC**: **4.5381% below NAV**. The better router quote does not remove the discount to Sky's accounting value. NAV is denominated in USDS, not dollars; a stablecoin depeg would change the dollar comparison.

**Nominal redemption value is not available cash.** The funded holder's primary withdrawal capacity is zero at this snapshot. `previewRedeem` or `convertToAssets` reports the conversion value but does not override `maxWithdraw`/`maxRedeem`. [Machine-readable NAV comparison](../data/live/stusds-sell-2026-11-19T0257Z/kyber_nav_comparison.csv).

## Why Kyber can return more USDC

In the captured routes, ParaSwap primarily sells through the main stUSDS/USDS Curve pool and converts USDS to USDC through the PSM. Kyber adds signed limit-order liquidity, including direct USDC orders and orders into scrvUSD that subsequently convert through other contracts/pools. These additional bids reduce the amount that must be sold into Curve's limited USDS inventory.

The 175,000-share Kyber sale begins with the following exact allocation (USDS is the first output, scrvUSD the second, USDC the third):

| Initial exit source | stUSDS sold | Immediate output token |
|---|---:|---|
| curve-stable-ng | 66,041.139290 | `0xdc035d45d973e3ec169d2276ddab16f1e407384f` |
| kyberswap-limit-order-v2 | 67,051.730740 | `0x0655977feb2f289a4ab78af67bab0d17aab84367` |
| kyberswap-limit-order-v2 | 41,907.129970 | `0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48` |

The scrvUSD vault redemption in a route is a conversion of a different intermediate token. It is not direct redemption of stUSDS. At this snapshot, `stUSDS.maxWithdraw(main Curve pool)` is **0.000000 USDS**, despite that address holding stUSDS. The main Curve pool has **202,011.41 USDS** in its internal stablecoin balance.

The prior paired audit found that ParaSwap's anonymous partner fee is **0.01%, or 1bp**; that is much smaller than the large sell-output differences. The present full-router simulations below test whether fresh Kyber routes actually deliver their higher quoted USDC amounts.

## What the limit orders are, and whether this is RFQ

A maker commits to an exchange rate and maximum amount by signing an order. Kyber keeps the order in an off-chain order book; a taker can fill it through a smart contract. The maker's assets remain in the maker wallet until settlement, so an advertised order is conditional on sufficient balance, approval and order validity. [Kyber's off-chain relay and on-chain settlement documentation](https://docs.kyberswap.com/developer-guide/start-here/foundational-solutions/off-chain-relay.md).

The captured route calls the liquidity source **`kyberswap-limit-order-v2`**, settling through **DSLOProtocol at `0xcab2FA2eeab7065B45CBcF6E3936dDE2506b4f6C` on Ethereum**. This address matches Kyber's [official deployment list](https://docs.kyberswap.com/developer-guide/limit-order-api/contracts-and-addresses.md). The aggregator combines those order fills with Curve and downstream conversions in one Ethereum transaction. There is no centralized-exchange deposit or withdrawal in this path.

The relevant distinction is how the price is obtained. A standing limit order already specifies its rate and amount; an RFQ system asks a market maker for a quote in response to a trade request. RFQ can also use signed messages and on-chain settlement, so an off-chain signature alone does not distinguish them. The recorded Kyber legs identify existing limit orders, with the same order hashes reused across sizes and quote times. That evidence supports **standing limit-order liquidity**, rather than a newly priced RFQ for each request. [RFQ mechanism described by 0x](https://docs.0x.org/evm/0x-swap-api/introduction).

In the November 19 follow-up, both selected orders were also found in Kyber's public order-book API at **03:10 UTC**, with exactly the same order hashes and no restriction to a named taker. The direct-USDC order **50037667** offers **50,000 USDC for 49,000 stUSDS before fees**. The 175,000-share route fills **41,907.129970 stUSDS** of that order for **42,762.377520 USDC gross**, less **128.287133 USDC of order fee**, delivering **42,634.090387 USDC** from that leg. Order **50679834** supplies the scrvUSD leg. Both are from the same maker address, so their liquidity is concentrated in one counterparty's available balances and approvals. [Selected orders, public-book matches and fee calculations](../data/live/stusds-sell-2026-11-19T0257Z/limit_order_explanation/selected_orders.json).

Kyber additionally requires a **short-lived operator co-signature** to authorize a fill. Its API documentation advises obtaining that signature immediately before building the transaction. Thus an order's long maker expiry is not the only freshness constraint. A second signature can expire earlier; this is a relevant possible cause of aged-calldata failure, although the earlier generic revert was not conclusively localized. This execution authorization does not by itself turn the standing price into an RFQ. [Kyber fill flow and co-signature requirement](https://docs.kyberswap.com/developer-guide/limit-order-api/how-to-guides/fill-a-limit-order.md).

The two selected limit-order fills in the 175,000-share quote charge **30 basis points (0.30%) of their gross maker-token output**, already deducted in the quoted hop output. This is a liquidity-source fee, separate from the aggregator's empty `extraFee` field and from ParaSwap's 1bp partner fee. It should not be charged again when using the final received-USDC figures. [Kyber limit-order fees](https://docs.kyberswap.com/developer-guide/limit-order-api/fee-structure.md).

## Full-router execution checks

| Actual stUSDS sold | Router | Block | Actual USDC received | Result |
|---:|---|---:|---:|---|
| 10,000 | KyberSwap | 26,446,292 | 10,539.719948 | Passed |
| 10,000 | ParaSwap | 26,446,292 | 10,538.665977 | Passed |
| 100,000 | KyberSwap | 26,446,292 | 104,741.099023 | Passed |
| 100,000 | ParaSwap | 26,446,292 | 102,659.964425 | Passed |
| 150,000 | KyberSwap | 26,446,292 | 156,101.102675 | Passed |
| 150,000 | ParaSwap | 26,446,292 | 147,504.786999 | Passed |
| 175,000 | KyberSwap | 26,446,292 | 181,534.885524 | Passed |
| 175,000 | ParaSwap | 26,446,292 | 164,889.829836 | Passed |
| 1,000,000 | KyberSwap | 26,446,292 | 333,523.135787 | Passed |

All rows above call actual deployed routers using their built calldata at the stated Ethereum block. Only a synthetic wallet's input-token balance and helper code are overridden. Pool balances, vault limits, maker balances and maker approvals are unchanged. Successful calls must consume the complete input and deliver the reported final USDC balance. Build slippage tolerance is 100bp for this validation; it is not an extra fee or a trading recommendation. These are independent read-only simulations, not submitted trades or a reservation of order liquidity.

The largest absolute difference between quoted and simulated actual output among these 9 calls is **0.019793 basis points**. The fresh 175,000-share executions deliver **181,534.885524 USDC through Kyber** and **164,889.829836 through ParaSwap** at block **26,446,292, 2026-11-19T02:58:59+00:00**. This checks the final USDC token balance, including the non-Curve order/conversion legs, rather than trusting a USD display estimate.

Earlier saved Kyber sell calldata stopped executing as the chain advanced, while refreshed quotes and rebuilt calldata succeeded. The nested cause was not established. Consequently, a higher displayed quote should be treated as usable only after a fresh quote, build and simulation; a stored successful simulation is evidence for its recorded block.

[Raw quotes and exact input/output CSV](../data/live/stusds-sell-2026-11-19T0257Z/sell_quotes.csv) · [All simulation results](../data/live/stusds-sell-2026-11-19T0257Z/execution_summary.json) · [Snapshot](../data/live/stusds-sell-2026-11-19T0257Z/snapshot.json) · [Full earlier router audit and route diagnostics](router_quote_audit_2026-11-19.md) · [Execution methodology](router_execution_audit.md)

[Ten-size on-chain redemption-preview checks](../data/live/stusds-sell-2026-11-19T0257Z/limit_order_explanation/redemption_checks.json) · [Limit-order and NAV validation](../data/live/stusds-sell-2026-11-19T0257Z/limit_order_explanation/validation.json) · [Official-documentation provenance](../data/live/stusds-sell-2026-11-19T0257Z/limit_order_explanation/source_manifest.json)

Reproduce the saved report with `.venv/bin/python scripts/stusds_sell_refresh.py --out data/live/stusds-sell-2026-11-19T0257Z --render-only`. Original quotes and simulation requests/responses are retained beside the CSV. This refresh does not alter the one-year historical study.
