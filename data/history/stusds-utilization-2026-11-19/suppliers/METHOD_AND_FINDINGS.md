# Supplier-side contributors to the two utilization spikes

Primary stUSDS redemptions exceeded deposits by **21,850,988.520789 USDS on October 29–30** and **17,154,588.316367 USDS on November 9–10, 2026**. These are complete UTC calendar-day windows. Amounts below are USDS assets, not stUSDS share quantities.

| UTC window | Deposits, USDS | Redemptions, USDS | Net outflow, USDS | Positive net-redeemer addresses |
|---|---:|---:|---:|---:|
| October 29–30 | 1,047,733.816267 | 22,898,722.337056 | 21,850,988.520789 | 36 |
| November 9–10 | 1,358,284.366226 | 18,512,872.682593 | 17,154,588.316367 | 24 |

The ranking groups the actual ERC4626 share-owner field. It does not identify independent people or ultimate beneficial owners. Deposits are credited to the address receiving newly minted shares. Redemptions are credited to the address whose shares are burned. Transfers of existing stUSDS between addresses are not deposits into the vault.

## Largest net-redeeming share-owner addresses

| October 29–30 address | Net redemptions, USDS | Observed role |
|---|---:|---|
| `0x9284205bb73efd293e310b12a37788114a7724a9` | 6,422,159.272036 | Verified GnosisSafeProxy. One withdrawal, with owner, vault caller and USDS receiver identical. |
| `0x4fe93ebc4ce6ae4f81601cc7ce7139023919e003` | 2,270,778.306094 | Verified EnsoShortcuts. Twenty-one withdrawals, with shares received within the corresponding transactions. |
| `0x280287c73257be574c69085206ee85b018147d91` | 1,637,522.861874 | Address without contract code at the checked block. |
| `0xed36ab5785a7f702e463df4e1b3a502a8e534c54` | 1,081,216.028185 | Unlabelled contract. Shares received in the withdrawal transaction. |
| `0x8f10b468b06c6fd214b65f87778827f7d113f996` | 978,958.298515 | Unlabelled contract. Ten withdrawals with shares received within the corresponding transactions. |

These five share-owner addresses account for **56.71%** of that window's net outflow. The largest alone accounts for **29.39%**.

| November 9–10 address | Net redemptions, USDS | Observed role |
|---|---:|---|
| `0x31dba9b97faad27cb6ddf86c92815652098afa01` | 5,006,785.000000 | Address without contract code at the checked block. Two withdrawals. |
| `0xee2826453a4fd5afeb7ceffeef3ffa2320081268` | 3,946,052.000000 | Address without contract code at the checked block. |
| `0x9668df5f81e1924b6996e558023b17ad54c11d20` | 2,714,933.663503 | Verified GnosisSafeProxy. One withdrawal, with owner, vault caller and USDS receiver identical. |
| `0x961972a5c91e7237a3b02d2ee173ac3999e49480` | 2,200,000.000000 | Address without contract code at the checked block. |
| `0x9e309ca1b9fe7951cf59b84fe235380ab5d5090a` | 1,501,700.000000 | Address without contract code at the checked block. |

These five addresses account for **89.59%** of the November window's net outflow. The largest alone accounts for **29.19%**. `contributors.csv` contains all owners, exact amounts, transaction hashes, callers, receivers and net-redemption ranks, including addresses with net deposits.

## Largest individual redemption transactions

| UTC time | Redeemed USDS | Transaction |
|---|---:|---|
| October 29, 20:56:47 | 6,422,159.272036 | [`0x1b6af86a…12af1`](https://etherscan.io/tx/0x1b6af86acb8bf31b715a6337cbc0bd5dcd60352c9b2fb1b9c646931dcec12af1) |
| October 30, 20:39:23 | 1,637,522.861874 | [`0x7bbcaed5…7318d`](https://etherscan.io/tx/0x7bbcaed53783c1cba6a2e2f9bb7322df95c93164cd86e517e44db1818317318d) |
| October 30, 00:19:47 | 1,081,216.028185 | [`0x6618d13b…c4815`](https://etherscan.io/tx/0x6618d13ba0ae70fec650ca4b213591a5994b9aa0561e0a2702632f338d9c4815) |
| November 9, 08:36:11 | 3,001,585.000000 | [`0xd5949a35…a0a`](https://etherscan.io/tx/0xd5949a35506a9d3fd5bcbaf916e3e76efa835864a5f36694839e9903550c5a0a) |
| November 10, 17:49:11 | 3,000,000.000000 | [`0x6ecbec1b…a7b9`](https://etherscan.io/tx/0x6ecbec1b0a7159ee56229e0a2364e173b7246e6e40cf1fa47a2cc04216a2a7b9) |
| November 10, 19:02:11 | 2,714,933.663503 | [`0x1f81e4e7…4e46`](https://etherscan.io/tx/0x1f81e4e71453627f2fc77f8cd1d765de065d4d5047de354984ba2fb14e444e46) |

`transactions_ranked.csv` ranks complete transactions within each window and preserves the original transaction sender and destination separately from the vault's caller, share owner and receiver.

## Exact rune.eth Safe check

The address **`0xf65475e74c1ed6d004d5240b06e3088724dfda5d`** occurs **zero times** in either window as a share owner, direct vault caller, USDS withdrawal receiver or USDS deposit payer. The check covers all 85 Deposit/Withdraw events in the October window and all 49 in the November window. `rune_safe_direct_role_check.json` records the empty results. This statement concerns that exact address and those direct roles. It does not make an assertion about other wallets or ultimate control.

## Verification and limits

The source inventory is `data/history/stusds-shortages-2026-11-19/mechanics/events.csv`. The collector redecoded every selected Deposit/Withdraw event from its original Ethereum receipt. All **134 events in 134 transactions** reconcile to actual USDS movements into and out of the vault and to stUSDS mint/burn transfers. Payers, receivers, mint recipients and burn owners reconcile individually by address. Receipt status, block hash and timestamp checks passed.

Contract names come from [Sourcify's verified-contract API](https://sourcify.dev/server/v2/contract/1/0x4fe93ebc4ce6ae4f81601cc7ce7139023919e003?fields=compilation,runtimeBytecode,sources). Verified source runtime was compared byte-for-byte against local-archive runtime at every observed event block for those labelled addresses. Besides EnsoShortcuts and the two Safe proxies, `0xaddc26a3854feabfd20d6bf658254088d83a425a` has verified source name `MainnetSettler`. Other addresses remain unlabelled when source verification was unavailable. A familiar-looking address prefix was not used as a protocol label.

The contract intermediary caveat affects concentration interpretation. For example, EnsoShortcuts receives shares within the same transactions before they are redeemed. Its aggregate can combine multiple routes or clients. `same_transaction_share_sources.csv` retains immediate share senders and log ordering. Those senders can themselves be pools or intermediaries. Neither the router nor the original transaction sender is automatically the ultimate supplier. No person, beneficial-owner grouping, trading motive or destination-of-funds claim is inferred.

Reproduce with `PYTHONPATH=. .venv/bin/python data/history/stusds-utilization-2026-11-19/suppliers/capture.py`, followed by `PYTHONPATH=. .venv/bin/python data/history/stusds-utilization-2026-11-19/suppliers/contract_review.py`. Receipts and transactions are compressed. The saved source bundles support only the reviewed contract names. All RPC operations are read-only and no Git operations were performed.
