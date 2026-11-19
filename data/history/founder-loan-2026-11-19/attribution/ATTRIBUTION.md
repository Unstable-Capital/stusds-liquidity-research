# Which wallet the reported $76m–$77m loan refers to

The reporting refers to **one Safe, `0xf65475e74c1ed6d004d5240b06e3088724dfda5d`, and its four Lockstake positions**. The wallet and position links are independently verifiable on-chain. Attribution of that Safe to Rune Christensen is a public-reporting claim, supported here by the cited reporting and the `rune.eth` address record. This research does not independently identify the people controlling its signer addresses.

Checks are pinned to Ethereum block **26,448,036**, dated **2026-11-19 08:49:35 UTC**, with block hash `0x3ef797c78e02c921ab8dcc6e9fc21ee1c462fc8574367aeb297aaec4ee11f21b`.

## Public source chain

| Source | What it identifies |
|---|---|
| [Protos, November 16, 2026](https://protos.com/wallet-tied-to-sky-founder-borrowed-1m-days-before-his-company-collapsed/) | Its link on the $76m figure points directly to the [Safe](https://etherscan.io/address/0xf65475e74C1Ed6d004d5240b06E3088724dFDA5d). Its October 26 borrowing link points to transaction `0xe9613b5b7b564f6bcba047ae1e19dd2403845a7b2dd4072994e6597be05915e9`. It cites Oak Research for the founder association. |
| [Oak Research, November 8, 2024](https://oakresearch.io/en/analyses/investigations/investigation-on-governance-maker-dao-rebranding-influence-founder) | The article expressly identifies `0xf654…da5d` as `rune.eth` and attributes it to Rune Christensen. Its linked DeBank profile resolves to that exact address. |
| [punkquidity, November 14, 2026](https://x.com/punkquidity/status/2121654509210419331) | The post describes a Safe with four positions and $76.9m debt, and expressly relies on Oak's association of `rune.eth` with Christensen. A [readable mirror](https://www.teapaw.org/punkquidity/status/2121654509210419331) was accessible. |
| [kirbycrypto, November 18, 2026](https://x.com/kirbyongeo/status/2123073026443133014) | The $77m post quotes the earlier punkquidity post. It is amplification of that attribution chain rather than a separate wallet identification. A [readable mirror](https://www.teapaw.org/kirbyongeo/status/2123073026443133014) was accessible. |

The X originals returned HTTP 403 through the web reader. Their exact URLs are preserved, and the mirrors identify the original post IDs. Protos, Oak and both mirrors were also fetched directly with HTTP 200. `source_link_extraction.json` retains retrieval times, resolved URLs, selected link targets and response hashes.

Protos's express verification limitation concerns the amount of borrowed funds that **benefitted Raw Power**. It does not say the on-chain aggregate loan cannot be verified. This attribution study does not infer where the proceeds were ultimately spent.

Oak also links `0x06bf1e959edad7e1f7003a9fa122233f1bd22f34` when discussing older Aave and Morpho positions. That is a distinct wallet. At the pinned block it has zero urns in the current Lockstake Engine. It is not included in the four-position Safe total.

## On-chain wallet and vault links

The current [ENS Universal Resolver](https://github.com/ensdomains/go-ens/blob/main/universalresolver.go), `0xeeeeeeee14d718c2b47d9923deab1335e144eeee`, resolves `rune.eth` to the reported Safe. The raw ENSv1 record returns the same address. The Universal Resolver result is retained separately because current [ENS resolution](https://docs.ens.domains/resolution/) can traverse newer registries and resolver arrangements.

The [Lockstake Engine](https://etherscan.io/address/0xCe01C90dE7FD1bcFa39e237FE6D8D9F569e8A6a3) returns `ownerUrnsCount(Safe) = 4`. Every forward `ownerUrns(Safe,index)` mapping and reverse `urnOwners(urn)` mapping agrees.

| Safe's urn index | Vault address |
|---:|---|
| 0 | [`0x6a010b5eae917d9e1d3b21e8129f8846f39c8c41`](https://etherscan.io/address/0x6a010b5eae917d9e1d3b21e8129f8846f39c8c41) |
| 1 | [`0x60ac29917be15ca276ee8e6b168858d688a41b24`](https://etherscan.io/address/0x60ac29917be15ca276ee8e6b168858d688a41b24) |
| 2 | [`0x7ef9c6bd6e749106b131f981cf041f5a61e0ea69`](https://etherscan.io/address/0x7ef9c6bd6e749106b131f981cf041f5a61e0ea69) |
| 3 | [`0xe1040ada443930cf3390f8484385079c3f4c8e05`](https://etherscan.io/address/0xe1040ada443930cf3390f8484385079c3f4c8e05) |

The [Engine source](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeEngine.sol) records these mappings when the owner opens an urn. The four vault contracts therefore represent four positions owned by the same Safe. They should not be counted as four independent borrower counterparties.

Protos's [linked October 26 transaction](https://etherscan.io/tx/0xe9613b5b7b564f6bcba047ae1e19dd2403845a7b2dd4072994e6597be05915e9) succeeded in block **26,279,287** at **2026-10-26 20:34:47 UTC**. Its Engine `Draw` event identifies the Safe as both owner and recipient, selects **urn index 2**, and records exactly **1,000,000 USDS**, or `1000000000000000000000000` raw units. This ties the cited transaction to the same four-position owner without relying on a website label.

## What the Safe confirms

The Safe reports version **1.3.0**, implementation `0xd9db270c1b5e3bd161e8c8503c55ceabee709552`, five owner addresses and a [signature threshold](https://docs.safe.global/reference-smart-account/owners/getThreshold) of **three**. Its complete [enabled-module enumeration](https://docs.safe.global/reference-smart-account/modules/getModulesPaginated) is empty at the pinned block. The five addresses are preserved in `onchain_summary.json`.

Five owner addresses do not establish five independent people, and a threshold of three does not establish that one particular person controls enough keys. ENS records establish an address association, not a legal or independently authenticated natural-person identity. The appropriate wording is **“the `rune.eth` Safe publicly attributed to Rune Christensen”** or **“the Safe linked to the founder in the cited reporting.”**

## Evidence and reproduction

`collect.py` reproduces the pinned ENS, Safe, Engine and transaction checks through the local read-only archive. Run it from the repository root with `PYTHONPATH=. .venv/bin/python data/history/founder-loan-2026-11-19/attribution/collect.py`.

`rpc_evidence.json` contains raw calldata, block numbers, responses and decoded values. `protos_oct26_transaction.json` and `protos_oct26_receipt.json` preserve the linked transaction. `onchain_summary.json` maps all four urns to the Safe and records exact SKY collateral and normalized debt integers. Monetary accrual and principal-flow analysis are handled by the separate loan timeline. `validation.json` records the checks and the hash of the reviewed Engine source. No transactions, signatures, messages to third parties or Git operations were made.
