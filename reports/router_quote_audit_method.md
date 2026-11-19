# Ethereum stUSDS router quote audit — 19 November 2026

The saved quotes reproduce an approximately 10% gap without finding a material miscalculation in the Curve or ERC-4626 quote hops. For a 2.1 million USDC purchase, Kyber returns **1,935,434.876322 stUSDS**, compared with Velora's **1,768,498.264200 stUSDS after its quoted partner fee**: 9.439456% more tokens. Both responses were HTTP 200. Kyber combines discounted Curve inventory with a permitted primary stUSDS deposit; Velora's captured route sends the whole amount through Curve. This explains the buy-side gap. Whole-transaction execution, quote expiry, and later-state failures must be read separately in the consolidated execution audit; a correct saved hop quote does not guarantee that a later transaction succeeds.

The common Ethereum state is block **26,446,197**, hash `0xd08aaa28cc8624c85121a8d7218292df845f99d32050b8a4275dc2d03b0cee80`, timestamp **2026-11-19 02:39:59 UTC**, selected as the latest, unfinalized block at retrieval. On-chain `stUSDS.convertToAssets(10^18)` is **1.086648666479684202 USDS**. Quote requests ran from **02:41:47.620 to 02:43:27.552 UTC**. API routes have their own block numbers and timestamps; neither provider's live response was requested at the common block.

The exact strategy token is Ethereum `0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9`, 18 decimals, with USDC `0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48`, 6 decimals. Both buy and sell ladders cover 10,000, 50,000, 100,000, 250,000, 500,000, 1 million, 2 million, and 5 million USDS-equivalent notional. Additional sells at 150,000, 175,000, and 200,000, plus buys at 2.1 million and 2.2 million, bracket the reported gap. There are **42 raw responses / 21 provider pairs**, comprising 36 HTTP 200 routes and 6 HTTP 400 diagnostic routes.

Each buy uses the exact integer USDC amount at the stated dollar size. Each sell uses `floor(size × 10^36 / common_NAV_raw)` stUSDS raw units, identical across providers. The display comparison assumes one USDC equals one USDS; the actual input/output token amounts do not require this assumption. `quote_ladder.csv` preserves the API output before and after fees, input/output decimals, request/receipt times, route block, gas estimates, partner-fee metadata, and separate API USD valuations. It also records the observed token price divided by the common NAV. **Normalizing against NAV never replaces, repairs, or reprices the quoted output.**

Velora was queried through `/prices`, mainnet `network=1`, `version=6.2`, and exact-input `side=SELL` for both trade directions. Its anonymous route reports `partnerFee=0.01`; the after-fee comparison uses `destAmountAfterFee`, retaining `destAmount` separately. Kyber was queried through `/ethereum/api/v1/routes` with no custom extra-fee parameters. Its `amountOut` is retained literally. Both providers' market USD metadata is stored separately from execution units, since multiplying by a vendor token valuation is not a swap quote. Public API requests used at most two concurrent workers. Retries apply only to HTTP 429 and preserve the earlier response. [Kyber API documentation](https://api-docs.kyberswap.com/aggregator-api.html), [Velora Market price endpoint](https://www.velora.xyz/docs/api-reference/market/prices).

HTTP 400 responses containing a `priceRoute` are classified as `diagnostic_route_api_rejected`, not accepted quotes. This applies to Velora's original 250,000–5 million sell responses and its 5 million buy response. The retained diagnostic amounts can explain route coverage and depth, but a comparison involving one is explicitly marked as not two accepted quotes. Separately requesting a larger impact allowance, building calldata, or simulating a diagnostic route does not retrospectively change the original HTTP status.

Every saved selected Curve/ERC-4626 hop, plus nested alternative hops, was independently read at its declared positive block number and the common snapshot block. `route_hops.csv` marks alternatives as `selected_route_hop=false`: replacement candidates embedded in Kyber metadata are not added to the executed path. Curve checks call the indicated `get_dy` or `get_dy_underlying`, with recorded indices and amounts. Vault checks use `asset()`, `previewDeposit` or `previewRedeem`, and all four `maxDeposit`, `maxMint`, `maxRedeem`, and `maxWithdraw` limits. Across **210 hop/block combinations**, every view returned successfully; the largest absolute API-versus-common-block output difference was **0.009598 basis points**, and the largest at a provider-declared hop block was **0.0000122 basis points**. Raw calldata/results for these and token-metadata checks comprise 471 saved view calls.

The vault limits explain why a primary buy route is possible while an existing holder cannot redeem:

| View at common block 26,446,197 | stUSDS value |
|---|---:|
| `asset()` | USDS `0xdc035d45d973e3ec169d2276ddab16f1e407384f` |
| `maxDeposit(sender)` | 57,056,045.652983639505358229 USDS |
| Actual stUSDS balance of main Curve pool | 1,777,168.852538166014928808 stUSDS |
| `maxRedeem(main Curve pool)` | 0 stUSDS |
| `maxWithdraw(main Curve pool)` | 0 USDS |
| Primary deposit included in Kyber's 2.1 million buy | 1,450,868.510952 USDS, 69.088976712% of total input |
| Curve input included in that same buy | 649,131.489048 USDS |

Using a funded owner matters: an empty test wallet normally has zero redeemable shares even when the vault is liquid. The audit retains the sender's limits and separately queries a real holder selected from quoted pools/makers, storing that holder's actual share balance. For stUSDS the large funded owner's zero limit is corroborated by the retained contract source: deposit capacity is governed by the cap minus total assets, whereas redemption capacity is limited by total assets minus accrued SKY-market debt and auction obligations. `previewRedeem` and `convertToAssets` alone do not establish redeemability. [Pinned Sky stUSDS source](https://github.com/sky-ecosystem/stusds/blob/486bfe342c01afab7387a920dfcd7eeaaf91f4b7/src/StUsds.sol), [ERC-4626 limits and previews](https://eips.ethereum.org/EIPS/eip-4626).

Kyber's larger sell routes use signed limit orders as well as Curve. One intermediate is **scrvUSD / Savings crvUSD**, `0x0655977feb2f289a4ab78af67bab0d17aab84367`, whose asset is **crvUSD**, `0xf939e0a03fb07f59a73314e73794be0e57ac1b4e`. This is a different vault from stUSDS. At the common block, the checked real holder has 1,018,177.663047 scrvUSD shares and a maximum redemption of essentially that amount; its maximum withdrawal is 1,134,668.811660 crvUSD. The quoted scrvUSD redemption legs fit these observed limits. No captured Kyber sell route assumes that illiquid stUSDS can be redeemed directly into USDS. Some larger routes also touch the token **Goldi / GOLDENWAY**, `0x2bee9b6e23f00f2111d92b15397d50ae4bb5df6a`; it is not USDe. These identities and decimals were read from the contracts and saved in `token_metadata_at_snapshot.json`.

An old `poolExtra.blockNumber` is not automatically an invalid quote: it can identify a pool's most recent indexed update. The actual chain state, maker balance/allowance, order fill status, expiry, intermediate route behavior, and final recipient output decide whether the whole route works. The hop checks do not validate signatures or all non-Curve venue state, and independent same-state hop calls cannot model aggregate consumption of repeated pools. The separate `execution/` evidence builds unsigned router calldata and measures full-transaction output under wallet-only overrides. Its later-block checks must accompany any execution recommendation; successful execution at the common block is not a promise of future availability.

Reproduction and evidence:

```bash
# Parse and validate saved responses without making new quote requests.
.venv/bin/python scripts/router_quote_audit.py --validate

# Re-read the recorded historical contract states; API artifacts are preserved.
.venv/bin/python scripts/router_quote_audit.py --check-hops --validate

# Only collect missing responses in this dated directory; existing quotes are reused.
.venv/bin/python scripts/router_quote_audit.py --collect --extend
```

All evidence is under `data/live/router-audit-2026-11-19/`: `snapshot.json`; untouched full envelopes in `quotes/`; `quote_ladder.csv/json`; `quote_comparisons.csv/json`; `route_hops.csv/json`; `onchain_hop_checks.csv/json`; `onchain_call_evidence.json`; `token_metadata_at_snapshot.json`; and `validation.json`. Eight data invariants pass, including identical integer inputs, correct token identities, preserved HTTP rejection status, fee ordering, and complete base-ladder coverage. Original November 16 evidence was not overwritten. No transaction was signed or submitted by this collector.
