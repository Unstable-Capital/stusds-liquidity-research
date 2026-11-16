# SKY market value, collateral ratios and liquidation distance

**Pinned snapshot:** block 26,424,638, 2026-11-16T02:37:11+00:00. **Window:** 2025-11-16–2026-11-16, 366 daily samples. The underlying price/accounting histories are hourly; per-borrower positions and SKY total supply here are daily.

At the snapshot, debt-bearing SKY collateral is marked at **494.94m USDS** against **161.75m debt**, an aggregate **306.00% collateralization ratio**. The weakest individual position is **214.68% collateralized at the selected pool spot**. Those market marks are above the 120% requirement, but **12 positions already fail the actual capped-feed safety test**, and automatic auctions remain disabled. These are different facts, not conflicting measurements.

![One-year market values, ratios and buffers](../figures/sky_market_value_1y.png)

## What “total SKY market value” means

We read Ethereum SKY `totalSupply()` at every daily block and multiply by the SKY/USDS reserve spot of the verified [Uniswap V2 pair](https://etherscan.io/address/0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c). This is **outstanding-token market value**, not a verified circulating-market-cap series: treasury holdings, escrow and other noncirculating supply have not been classified. It is also not fully diluted value or cash available to creditors. Token market value does not collateralize a specific loan unless that loan actually pledges the tokens.

| Snapshot measure | Value |
|---|---:|
| SKY outstanding ERC-20 supply | 23.452431916bn SKY |
| Selected pool spot | 0.05409756 USDS/SKY |
| Outstanding-token market value | 1.268719bn USDS |
| All locked SKY value, including debt-free stakers | 942.80m USDS |
| Debt-bearing SKY value only | 494.94m USDS |
| SKY-backed accrued debt | 161.75m USDS |
| Outstanding-token value / loan debt (not a collateral ratio) | 7.84× |
| Actual debt-bearing collateral / debt at market | 306.00% |
| Actual debt-bearing collateral / debt at uncapped OSM | 305.45% |
| Actual debt-bearing collateral / debt at capped feed | 141.41% |

There are 17.428bn locked SKY in total, but only 9.149bn are in the 39 indebted positions. Counting debt-free stakers would inflate the apparent backing ratio to 582.89%. Their excess collateral is not automatically available to pay another borrower's debt. Even among indebted positions, excess collateral in a safe urn does not automatically cover a deficit in a different urn.

The price is a marginal pool reference, not an executable quote for selling the collateral book. The pool currently contains only **4.038m USDS**. Its reserves were last updated 528 seconds before the snapshot; the oldest reserve observation in this daily series was 8,640 seconds before its sample. The existing [depth analysis](psm_and_collateral_depth.md) quantifies large-sale price impact. USDS and dollar references are compared assuming USDS=$1; token-denominated fields are retained in the CSV.

## Distance to liquidation is not one number

For a borrower with collateral `Q`, debt `D` and required collateral ratio `m`, its requirement price is `D × m / Q`; its principal-parity price is `D / Q`. The hypothetical market-price decline is `1 − threshold / market_price`. It holds positions and debt fixed; accrued interest raises these thresholds over time.

At the snapshot:

- Highest borrower requirement price: **0.03023956 USDS/SKY**, a **44.10%** decline from the selected pool spot to the weakest position's 120% coverage threshold.
- Highest principal-parity price: **0.02519963 USDS/SKY**, a **53.42%** decline before the first position develops a principal deficit at a uniform clearing price.
- Uncapped OSM: **$0.05400**; configured lending feed: **$0.02500**, constrained by the **$0.02500 cap**.
- Weakest CR at that configured feed: **99.21%**, already below 120%. Its signed feed buffer is **-20.96%**; a negative value means already below the requirement, not a further fall needed.

Thus the 44.10% market-price cushion is **not** a promise that auctions cannot start until SKY falls that far. Under the configured feed, 12 positions with **71.715m USDS of accrued debt** already satisfy the price-safety condition for liquidation. The auction circuit breaker prevents the automatic process from operating. Were governance to enable it, the actual outcome would also depend on debt limits, minimum-auction size, and any simultaneous parameter changes.

The code separately records the safety test with **stored Vat rate**, which `Dog.bark` actually reads, and fully accrued debt, which is the economic exposure. Both classify the same 12 positions as unsafe at this snapshot. They differ on 3 historical daily samples (2026-10-02, 2026-10-23, 2026-11-03); the final chart panel classifies positions using the actual stored gate and marks their exposure with accrued debt. It uses the **actual historical Vat `spot`**, including the last oracle update and configured ratio, rather than assuming the oracle has just been refreshed. The [Dog source](https://github.com/sky-ecosystem/dss/blob/master/src/dog.sol) defines the stored-state condition; the [Lockstake oracle wrapper](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeCappedOsmWrapper.sol) clamps its feed to the governance cap.

![Price and borrower thresholds](../figures/sky_market_value_price_thresholds_1y.png)

## Historical minima

| Daily sampled statistic | Minimum | Date UTC |
|---|---:|---|
| Outstanding-token market value | 0.998bn USDS | 2025-11-23 |
| Debt-bearing aggregate CR at pool spot | 286.95% | 2026-06-29 |
| Weakest individual CR at pool spot | 157.23% | 2025-11-23 |
| Weakest market-price cushion to contemporaneous required CR | 7.78% | 2025-11-23 |
| Market-price cushion to first principal deficit | 36.40% | 2025-11-23 |

The required ratio was 145% at the beginning of this window and later became 120%; the charts and actual historical buffers use each block's parameter rather than applying today's 120% retroactively. The position CSV additionally includes a constant-120% comparison. No daily sample contains a principal shortfall or a position below its required ratio **at the selected pool mark**. This does not establish the intraday minimum or sale recovery during a liquidation wave. Capped-feed unsafe debt grows even while the market-price series remains above these thresholds.

## What historical liquidations were observed?

The archive scan checks explicit event signatures over each relevant deployment's complete lifetime through the pinned snapshot, then separately counts events in the requested year.

| Scope | First scanned block | Deployment-lifetime counts | One-year counts |
|---|---:|---|---|
| active_clipper | 23219025 | Kick: 0, Take: 0, Redo: 0, Yank: 0 | Kick: 0, Take: 0, Redo: 0, Yank: 0 |
| current_sky_engine | 22370185 | OnKick: 0, OnTake: 0, OnRemove: 0 | OnKick: 0, OnTake: 0, OnRemove: 0 |
| dog_lsev2_sky_a | 22370185 | Bark: 0, Digs: 0 | Bark: 0, Digs: 0 |
| stusds_cuts | 23219535 | Cut: 0 | Cut: 0 |

The current SKY engine first has code at block **22,370,185**, 2025-04-28T21:16:47+00:00. The active Clipper first has code at block **23,219,025**, 2025-08-25T15:29:35+00:00. The scan finds **no auction starts, purchases, resets, removals or liquidation callbacks for these scoped deployments, no Dog Bark for LSEV2-SKY-A since the current engine's deployment, and no stUSDS Cut since its deployment**. The active Clipper's lifetime `kicks()` counter independently matches the zero starts, and it has no active auctions or auction principal due.

This is not a claim that no liquidation ever occurred anywhere in Maker/Sky. Legacy MKR engines, other collateral ilks, off-chain arrangements and discretionary governance debt extinguishment are outside this event classification. In particular, zero auction events cannot prove the absence of all manual interventions. [Sky's launch disclosure](https://forum.skyeco.com/t/critical-information-about-stusds-before-launch/27315) described manual governance handling while automatic auctions were disabled. The current `stopped=3` state blocks new starts, resets and purchases, consistent with [Sky's circuit-breaker documentation](https://developers.skyeco.com/protocol/vaults/collateral-liquidation/).

**Interpretation for the trade:** marked collateral coverage currently exceeds principal, but the large headline token value does not cure weak secondary liquidity or supply an automatic exit. The important exposed amount is the concentrated debt-bearing collateral book, individual position thresholds, and achievable recovery after price impact. A small stUSDS discount should not be justified using total SKY market value divided by debt alone.

## Reproduction and artifacts

Run `PYTHONPATH=. .venv/bin/python scripts/sky_market_value.py`; use `--reuse` to regenerate CSVs, plots and this report from the saved new responses and established pinned inputs. All work is read-only. The new supply response file and input hashes are in `data/raw/sky_market_value_*`; the liquidation evidence includes every exact RPC log filter and count, with no failed query treated as zero. The daily loan inventory reconciles exactly to Vat normalized debt at all 366 samples. Outputs include the daily valuation CSV, per-urn daily/current CSVs, summary JSON, and PNG/SVG/PDF plots.
