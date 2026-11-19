# Maker orders and CoW quotes for a sale within 1% of NAV

Ethereum anchor **26,446,582**, **2026-11-19 03:57:47 UTC**, has stUSDS NAV **1.086677643890033338 USDS per share**. Assuming USDC/USDS parity, a sale within 1% requires at least **1.07581086745113300462 USDC per stUSDS**, after trading fees. The public order books and quote requests have their own live retrieval times retained in their JSON files.

The six advertised Kyber pairs that accept stUSDS contain **38 returned orders**. Their maker assets are USDC, scrvUSD, WETH, USDT and C1USD. The USDS pair returns zero open orders. Direction is determined from `takerAsset=stUSDS`, so these are buyers of the seller's stUSDS. Orders that offer stUSDS in exchange for stablecoins are asks and are excluded.

| Best order or route | Residual stUSDS input | Net proceeds | NAV discount |
|---|---:|---:|---:|
| Direct USDC bid, order 50037667 | 49,000.000000 | 49,850.000000 USDC | 6.3801% |
| scrvUSD bid, order 50679834, then pinned direct crvUSD/USDC conversion | 67,052.334666 | 70,146.782509 USDC | 3.7295% |
| Same scrvUSD residual, live Kyber conversion quote | 67,052.334666 | 70,163.194358 USDC | 3.7070% |
| Best USDT bid, then live USDC conversion quote | 1,110.000000 | 110.561487 USDC | 90.8340% |
| Best WETH bid, then live USDC conversion quote | 2,500.000000 | 89.739836 USDC | 96.6967% |

The direct USDC maker offers 50,000 gross USDC for 49,000 stUSDS. Its 30-basis-point taker fee reduces the receipt to 49,850 USDC, or **1.017346938776 USDC per share**. The two other direct USDC bids offer only 0.0997 and 0.00997 USDC per share after the same fee.

The scrvUSD maker offers **0.945 gross scrvUSD per stUSDS**, reduced to **0.942165** by the 0.3% output fee. Its residual making amount is exactly **63,364.456259559221371930 scrvUSD**. Pinned `remaining(bytes32)` matches this quantity. Maker token balances, allowances and predicates were checked for all 38 orders at the anchor. The USDC maker has 222,538.610437 USDC and the scrvUSD maker has 338,370.020872294583590723 scrvUSD, sufficient for these respective orders. These balances are shared across a maker's orders and should not be independently summed for every order.

scrvUSD redeems into **crvUSD**, and `maxRedeem(maker)` exceeds the order's residual output. At the anchor, one scrvUSD converts to **1.114422308344628538 crvUSD**. The order followed by direct redemption and the crvUSD/USDC Curve quote yields approximately **1.046380 USDC per stUSDS** for a one-share input. Full-residual conversion is slightly worse. The live Kyber conversion uses additional pools and quotes a modest improvement. Exact conversion views and quoted downstream routes are preserved in `scrvusd_conversion_onchain.json` and `scrvusd_conversion.json`.

The two C1USD orders offer 0.0002 C1USD each for approximately 1.13 million stUSDS plus an input fee. The live conversion quote returns **0.000100 USDC** for that counterasset amount. These orders provide negligible economic bids at the target price.

The 0.3% fee is confirmed by the signed order's fee fields and the saved aggregator fill arithmetic. [Kyber's fee documentation](https://raw.githubusercontent.com/KyberNetwork/kyberswap-documentation/main/developer-guide/limit-order-api/fee-structure.md) describes taker fees. [Its taker API](https://raw.githubusercontent.com/KyberNetwork/kyberswap-documentation/main/developer-guide/limit-order-api/api-reference/taker-api.md) explains the order book, operator co-signature and fill process. A listed signature and funded maker are evidence of an available order, while full execution also depends on the operator co-signature, order validity and transaction state. The main execution study validates complete router calls separately.

## CoW observations

Inputs are **USDS NAV notionals**, converted to exact stUSDS quantities with `floor(notional × 10^36 / NAV_raw)`. The 10,000-USDS case supplies **9,202.361027878064016521 stUSDS**. The 100,000-USDS case supplies **92,023.610278780640165213 stUSDS**. In each response, `sellAmount + feeAmount` exactly equals the requested input.

| Quote type | Input NAV | Quoted USDC | NAV discount | Provider verified | Quote ID |
|---|---:|---:|---:|---|---|
| Optimal | 10,000 USDS | 9,785.482803 | 2.1452% | false | 3510497458 |
| Optimal | 100,000 USDS | 96,921.184159 | 3.0788% | false | 3510497737 |
| Streaming best | 10,000 USDS | 9,785.311931 | **2.1469%** | **true** | 3510587819 |
| Streaming best | 100,000 USDS | 96,922.659465 | **3.0773%** | **true** | 3510619437 |

The verified streaming quotes were received around **04:02:58 UTC** and **04:04:10 UTC**, with quoted expirations **04:04:57 UTC** and **04:06:09 UTC**. They are observations with short validity windows. Provider verification indicates CoW's own quote checks. An actual order would still need the owner's authorization and successful settlement. No order was signed or submitted in this analysis.

The quoted input includes CoW's `feeAmount`. Responses also report `protocolFeeBps=2`. Even the displayed `buyAmount` before any further fee adjustment falls below the 99%-of-NAV target, so that fee detail cannot change the result. Fast quotes are also preserved and are marked unverified with null quote IDs. [CoW's API documentation](https://docs.cow.fi/cow-protocol/integrate/api) explains streaming verification and quote IDs.

A limit sell at 99% of NAV would require a new buyer, improved liquidity or a price change relative to these observed bids. Its fill timing is uncertain. A fixed nominal limit also needs review as stUSDS NAV accrues. All USD comparisons assume stablecoin parity, and transaction costs further reduce proceeds.

The reproducible collector is `scripts/stusds_exit_floor_orders.py`. Its phases are the default collection, `--other-books`, `--chain-checks`, `--analyze`, `--followups`, then `--analyze` again. Raw endpoint responses, signed order data, token units, residual balances, on-chain predicates, conversion quotes and streaming events are retained here. Methods use public GET requests, price-quote POST requests and read-only Ethereum calls.
