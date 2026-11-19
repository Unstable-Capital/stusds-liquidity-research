# Legacy daily debt series

`legacy_daily_debt.csv` contains **196 daily observations**, from **2024-11-04 through 2025-05-18**, for the Safe `0xf65475e74c1ed6d004d5240b06e3088724dfda5d`. Each row selects the last Ethereum block at or before that UTC day's 23:59:59. The selected and following block timestamps bracket the target exactly. `utc` is the selected block's actual timestamp. `target_utc` identifies the requested day-end.

All eight legacy MKR urns are included. Their current forward and reverse ownership getters agree with the archived `Open` event mapping. Future urn addresses have zero Vat balances before they are opened. The mapping is preserved in `legacy_daily_urn_mapping.json`, and individual urn balances are in `legacy_daily_urn_balances.json`.

Amounts are **absolute USDS units**. The CSV does not divide values by one million. `normalized_debt_raw` is the sum of the eight urns' `art` integers. `stored_debt_usds` multiplies that sum by the contemporaneous stored Vat rate and divides by `10^45`. `debt_usds` uses the rate returned by a read-only `Jug.drip` call at the same historical block. These independent virtual calls do not change Ethereum state or affect subsequent observations. Every returned rate exactly matched integer `rpow(base + duty, timestamp - rho) * stored_rate / 10^27`.

At **2025-05-18 23:59:59 UTC**, block **22,513,304**, the values were as follows.

| Measure | USDS |
|---|---:|
| Stored Vat debt | 44,809,928.619836101838199342646764758814892901532907808 |
| Debt after a hypothetical `Jug.drip` | 46,805,210.318568538969466851286834458692482114459273219 |
| Difference | 1,995,281.698732437131267508640069699877589212926365411 |

The stored rate's `rho` remained at timestamp `1740077435`, on February 20. The difference therefore represents interest a `Jug.drip` call would add to the ledger at the observation time. It is not an additional observed cash draw or an amount shown to have been paid during migration. The verified legacy Engine's `wipe` and `wipeAll` use the stored Vat rate without calling `Jug.drip`. The reviewed migrator likewise calculates the refinanced amount from the old stored rate. A chart spanning migration should retain a consistent convention and label any hypothetical accrual series separately.

Daily normalized changes reconcile **exactly, with zero residual**, to 17 nonzero Vat `frob` debt deltas decoded from the receipts underlying the archived Draw/Wipe events. Those cash-flow dates are November 5 and November 30, 2024, December 1, 2024, and February 20, 2025. No other daily observation changes normalized debt. `legacy_daily_flow_reconciliation.csv` retains both the normalized-debt comparison and the separate USDS cash totals. Interest changes nominal debt without changing normalized debt.

The reproducible collector is `legacy_daily_capture.py`. Run it from the repository root with `PYTHONPATH=. .venv/bin/python data/history/founder-loan-2026-11-19/origin/legacy_daily_capture.py`. It uses the local Ethereum archive, checks chain ID and the shared snapshot hash, and reads 2,370 contract-call results. The compressed raw responses, bracketed block evidence, receipt-derived deltas and input hashes are preserved in the adjacent `legacy_daily_*` files. `legacy_daily_validation.json` records the reconciliations. The modern series takes over at May 19 day-end.
