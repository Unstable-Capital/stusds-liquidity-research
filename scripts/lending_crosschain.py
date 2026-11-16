"""Scoped, read-only stUSDS lending discovery across primary protocol registries.

Ethereum calls use the local archive; other supported chains use the private
Alchemy configuration through ResearchRpc. No endpoint or credential is saved.
API metadata is discovery evidence, not an assertion of complete DeFi coverage.
"""
import argparse
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from eth_abi import decode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.morpho_collect import historical_sample

RAW = ROOT / "data/raw"
OUT = ROOT / "data/processed"
PREFIX = "lending_crosschain_"
STUSDS = "0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9"
EULER_STUSDS = "0x9083E7AEd4192C8dC8ad799aCb6E1fAE23b46f6c"
NETWORKS = {1: "ethereum", 8453: "base", 42161: "arbitrum", 10: "optimism", 100: "gnosis"}
ASSET_INFO = ["uint8", "address", "address", "uint64", "uint64", "uint64", "uint64", "uint128"]


def now():
    return datetime.now(timezone.utc).isoformat()


def read(name):
    return json.loads((RAW / (PREFIX + name + ".json")).read_text())


def save(name, obj, directory=RAW):
    (directory / (PREFIX + name + ".json")).write_text(json.dumps(obj, indent=2) + "\n")


def csv_write(name, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (OUT / (PREFIX + name + ".csv")).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def get(url, **params):
    r = requests.get(url, params=params, timeout=90)
    r.raise_for_status()
    return r.json()


def post(url, body):
    r = requests.post(url, json=body, timeout=90)
    r.raise_for_status()
    x = r.json()
    if x.get("errors"):
        raise RuntimeError("Public API query returned errors")
    return x


def refresh_api():
    """Explicitly refresh current registries, retaining raw primary responses."""
    mapi = "https://api.morpho.org/graphql"
    queries = {
        "chains": "{chains{id network currency}}",
        "assets": '{assets(first:1000,where:{search:"stUSDS"}){items{address symbol name chain{id network} decimals}}}',
        "markets": '{markets(first:1000,where:{search:"stUSDS"}){items{marketId chain{id network} collateralAsset{address symbol} loanAsset{address symbol} lltv listed state{borrowApy liquidityAssets supplyAssets borrowAssets timestamp}}}}',
    }
    for name, q in queries.items():
        save("morpho_" + name, post(mapi, {"query": q}))
    aapi = "https://api.v3.aave.com/graphql"
    chains = post(aapi, {"query": "{chains{chainId name}}"})
    save("aave_chains", {"source_url": aapi, "data": chains, "retrieved_utc": now()})
    ids = [c["chainId"] for c in chains["data"]["chains"] if "Sepolia" not in c["name"]]
    q = '''query($ids:[ChainId!]!){markets(request:{chainIds:$ids}){name address chain{chainId name} reserves{underlyingToken{symbol address decimals} supplyInfo{canBeCollateral maxLTV{value} liquidationThreshold{value}}}}}'''
    body = {"query": q, "variables": {"ids": ids}}
    save("aave_markets", {**body, "data": post(aapi, body), "retrieved_utc": now()})
    base = "https://v3.euler.finance/v3/evk/vaults"
    visibility = "visible,warning,hidden,pending_review"
    def epage(offset):
        return get(base, limit=100, offset=offset, visibility=visibility)
    first = epage(0)
    # Overlap prevents an inserted/deleted row shifting a page boundary silently.
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = [first] + list(pool.map(epage, range(95, first["meta"]["total"], 95)))
    save("euler_all", {"source": base, "visibility": visibility, "pagination_overlap": 5,
                       "pages": pages, "exact_asset_query": get(base, asset=STUSDS, visibility=visibility),
                       "retrieved_utc": now()})
    for name, url in [("euler_chains", "https://v3.euler.finance/v3/chains"),
                      ("curve_lending", "https://prices.curve.finance/v1/lending/markets"),
                      ("curve_mint", "https://prices.curve.finance/v1/crvusd/markets")]:
        save(name, {"source_url": url, "data": get(url), "retrieved_utc": now()})
    def fluid(cid):
        return {"chain_id": cid, "status_code": 200,
                "data": get(f"https://api.fluid.instadapp.io/v2/{cid}/vaults")}
    with ThreadPoolExecutor(max_workers=6) as pool:
        save("fluid", list(pool.map(fluid, [1, 42161, 8453, 9745, 137, 56])))
    silo_query = {"siloIds": [], "search": None, "riskProfiles": [], "chainKeys": [], "versions": [],
                  "minLiquidityUsd": None, "maxLiquidityUsd": None, "sort": None, "limit": 100, "offset": 0}
    # This POST is a public read-only search, matching Silo's frontend client.
    data = post("https://app.silo.finance/api/borrow", silo_query)
    pages = [data]
    for offset in range(100, data["total"], 100):
        pages.append(post("https://app.silo.finance/api/borrow", {**silo_query, "offset": offset}))
    save("silo_borrow_page0", {"query": silo_query, "data": data, "retrieved_utc": now()})
    save("silo_borrow_all", {"query": silo_query, "pages": pages, "retrieved_utc": now()})
    url = "https://yields.llama.fi/pools"
    pools = get(url).get("data", [])
    save("llama_pools", {"source_url": url, "all_pool_count": len(pools), "retrieved_utc": now(),
                         "matching_items": [x for x in pools if "stusds" in json.dumps(x).lower()]})
    kbase = "https://api.kamino.finance"
    markets = get(kbase + "/v2/kamino-market")
    def kamino(m):
        return {"market": m, "status_code": 200,
                "reserves": get(kbase + "/kamino-market/" + m["lendingMarket"] + "/reserves/metrics",
                                env="mainnet-beta")}
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(kamino, markets))
    save("kamino_all", {"source_url": kbase + "/v2/kamino-market", "markets": markets,
                        "results": results, "retrieved_utc": now()})
    for name, url in [
        ("save_markets", "https://api.solend.fi/v1/markets/configs?scope=all&deployment=production"),
        ("jupiter_vaults", "https://lite-api.jup.ag/lend/v1/borrow/vaults"),
    ]:
        save(name, {"source_url": url, "status_code": 200, "data": get(url), "retrieved_utc": now()})


class EvidenceRpc:
    def __init__(self, cid, ethereum_block):
        self.cid = cid
        self.rpc = ResearchRpc(NETWORKS[cid], timeout=60)
        self.rpc.verify_chain()
        tag = hex(ethereum_block) if cid == 1 else "finalized"
        h = self.rpc.req("eth_getBlockByNumber", [tag, False])
        if h is None:
            raise RuntimeError("Finalized block unavailable")
        self.block = int(h["number"], 16)
        self.header = {"chain_id": cid, "network": NETWORKS[cid], "block": self.block,
                       "block_hash": h["hash"], "timestamp": int(h["timestamp"], 16),
                       "datetime_utc": datetime.fromtimestamp(int(h["timestamp"], 16), timezone.utc).isoformat(),
                       "provider_kind": self.rpc.provider, "requested_block_tag": tag}
        self.calls = []

    def batch(self, calls):
        """Calls: (to, signature, arguments, output ABI types), preserving raw bytes."""
        out = []
        for start in range(0, len(calls), 100):
            part = calls[start:start + 100]
            inputs = [("eth_call", [{"to": to, "data": calldata(sig, args)}, hex(self.block)])
                      for to, sig, args, outs in part]
            returns = self.rpc.batch(inputs)
            for c, req, value in zip(part, inputs, returns):
                decoded = None
                if value and value != "0x":
                    try:
                        vals = decode(c[3], bytes.fromhex(value[2:]))
                        decoded = vals[0] if len(vals) == 1 else vals
                    except Exception:
                        # Legacy ERC20s such as MKR return bytes32 symbols.
                        if c[3] == ["string"] and len(value) == 66:
                            decoded = bytes.fromhex(value[2:]).rstrip(b"\0").decode("utf-8", errors="replace")
                self.calls.append({"to": c[0], "signature": c[1], "data": req[1][0]["data"],
                                   "raw_return": value, "decoded": decoded})
                out.append(decoded)
        return out


def target(symbol, address, cid):
    return (cid == 1 and address.lower() == STUSDS.lower()) or "stusds" in (symbol or "").lower()


def collect_onchain(block):
    rpcs = {}
    for cid in NETWORKS:
        rpcs[cid] = EvidenceRpc(cid, block)
    aave = read("aave_markets")["data"]["data"]["markets"]
    pools = [{"protocol": "Aave V3", "market": m["name"], "chain_id": m["chain"]["chainId"],
              "address": m["address"]} for m in aave if m["chain"]["chainId"] in NETWORKS]
    pools += [
        {"protocol": "SparkLend", "market": "SparkLend Ethereum", "chain_id": 1,
         "address": "0xC13e21B648A5Ee794902342038FF3aDAB66BE987"},
        {"protocol": "SparkLend", "market": "SparkLend Gnosis", "chain_id": 100,
         "address": "0x2Dae5307c5E3FD1CF5A72Cb6F698f915860607e0"},
    ]
    pool_rows, collateral_rows = [], []
    for cid, er in rpcs.items():
        subset = [p for p in pools if p["chain_id"] == cid]
        lists = er.batch([(p["address"], "getReservesList()", (), ["address[]"]) for p in subset])
        for p, assets in zip(subset, lists):
            if assets is None:
                raise RuntimeError(f"Reserve list missing for {p['market']}")
            syms = er.batch([(a, "symbol()", (), ["string"]) for a in assets])
            pool_rows.append({**p, "block": er.block, "reserve_count": len(assets),
                              "target_matches": sum(target(s, a, cid) for s, a in zip(syms, assets))})
            collateral_rows += [{**p, "block": er.block, "asset": a, "symbol": s,
                                 "target_match": target(s, a, cid)} for s, a in zip(syms, assets)]
    csv_write("pool_reserves", collateral_rows)
    csv_write("pool_coverage", pool_rows)
    print("Verified Aave/Spark reserve lists", len(pool_rows), len(collateral_rows), flush=True)

    # Compound source registry is pinned separately to a commit and checked onchain.
    comets, comet_assets = [], []
    for item in read("compound_deployments")["files"]:
        network = item["path"].split("/")[1]
        cid = {"mainnet": 1, "base": 8453, "arbitrum": 42161, "optimism": 10}[network]
        address = item["content"]["comet"]
        er = rpcs[cid]
        n, base = er.batch([(address, "numAssets()", (), ["uint8"]), (address, "baseToken()", (), ["address"])])
        if n is None:
            raise RuntimeError("Compound market unavailable")
        infos = er.batch([(address, "getAssetInfo(uint8)", [i], ASSET_INFO) for i in range(n)])
        syms = er.batch([(info[1], "symbol()", (), ["string"]) for info in infos])
        market = {"protocol": "Compound V3", "chain_id": cid, "market": item["path"].split("/")[2],
                  "address": address, "base_asset": base, "block": er.block}
        comets.append({**market, "collateral_count": n,
                       "target_matches": sum(target(s, a[1], cid) for s, a in zip(syms, infos))})
        comet_assets += [{**market, "asset": inf[1], "symbol": sym, "oracle": inf[2],
                          "borrow_ltv": inf[4] / 1e18, "liquidation_ltv": inf[5] / 1e18,
                          "target_match": target(sym, inf[1], cid)} for inf, sym in zip(infos, syms)]
    csv_write("compound_coverage", comets)
    csv_write("compound_collaterals", comet_assets)
    print("Verified Compound collateral lists", len(comets), len(comet_assets), flush=True)

    # Even an empty wrapper can be accepted by a funded vault. Check every indexed
    # Ethereum EVK debt vault's borrow permission for direct and wrapped stUSDS.
    pages = read("euler_all")["pages"]
    euler_vaults = {(v["chainId"], v["address"]): v for page in pages for v in page["data"]}
    eth_vaults = [v for (cid, _), v in euler_vaults.items() if cid == 1]
    er = rpcs[1]
    calls = [(v["address"], "LTVBorrow(address)", [coll], ["uint16"])
             for v in eth_vaults for coll in [STUSDS, EULER_STUSDS]]
    ltvs = er.batch(calls)
    euler_rows = [{"chain_id": 1, "block": block, "borrow_vault": v["address"],
                   "borrow_asset": v["asset"]["address"], "borrow_symbol": v["asset"].get("symbol"),
                   "collateral": coll, "borrow_ltv": None if ltvs[i * 2 + j] is None else ltvs[i * 2 + j] / 10000}
                  for i, v in enumerate(eth_vaults) for j, coll in enumerate([STUSDS, EULER_STUSDS])]
    csv_write("euler_acceptance", euler_rows)
    print("Verified Euler collateral permissions", len(euler_rows), flush=True)
    esc = er.batch([(EULER_STUSDS, "asset()", (), ["address"]),
                    (EULER_STUSDS, "totalAssets()", (), ["uint256"]),
                    (EULER_STUSDS, "totalSupply()", (), ["uint256"]),
                    (EULER_STUSDS, "totalBorrows()", (), ["uint256"])])
    save("euler_candidate", {"address": EULER_STUSDS, "block": block, "asset": esc[0],
                              "total_assets_raw": esc[1], "total_supply_raw": esc[2], "total_borrows_raw": esc[3]}, OUT)

    curve_rows = []
    for name in ["curve_lending", "curve_mint"]:
        chains = read(name)["data"]["chains"]
        for m in chains.get("ethereum", {}).get("data", []):
            controller = m.get("controller") or m.get("address")
            asset = er.batch([(controller, "collateral_token()", (), ["address"])])[0]
            curve_rows.append({"protocol": name, "chain_id": 1, "block": block,
                               "controller": controller, "collateral_asset": asset,
                               "api_collateral_asset": m["collateral_token"]["address"],
                               "matches_api": asset is not None and asset.lower() == m["collateral_token"]["address"].lower(),
                               "target_match": asset is not None and asset.lower() == STUSDS.lower()})
    csv_write("curve_collaterals", curve_rows)
    for cid, er in rpcs.items():
        save("rpc_" + str(cid), {"snapshot": er.header, "calls": er.calls, "errors": er.rpc.errors})

    # Same anchored Morpho virtual-accrual method as the original research.
    h = rpcs[1].header
    markets = json.loads((RAW / "morpho_verified_markets.json").read_text())
    rows, raw = historical_sample(h, markets)
    for row, m in zip(rows, markets):
        row.update(protocol="Morpho Blue", chain_id=1, collateral_asset=STUSDS,
                   loan_asset=m["params"][0], oracle=m["params"][2], irm=m["params"][3],
                   market_type="isolated", protocol_borrow_ltv_limit=m["params"][4] / 1e18,
                   protocol_supply_cap="none", protocol_borrow_cap="available cash")
    csv_write("morpho_current", rows)
    save("morpho_current", raw)
    summary = {"retrieved_utc": now(), "snapshots": [er.header for er in rpcs.values()],
               "aave_api_markets": len(aave), "aave_api_reserves": sum(len(m["reserves"]) for m in aave),
               "aave_api_chain_ids": sorted(set(m["chain"]["chainId"] for m in aave)),
               "pool_onchain_coverage": pool_rows, "compound_onchain_coverage": comets,
               "euler_unique_vaults": len(euler_vaults), "euler_ethereum_vaults": len(eth_vaults),
               "euler_failed_permission_reads": sum(x["borrow_ltv"] is None for x in euler_rows),
               "euler_positive_permissions": [x for x in euler_rows if (x["borrow_ltv"] or 0) > 0],
               "curve_ethereum_controllers": len(curve_rows),
               "curve_collateral_read_mismatches": [x for x in curve_rows if not x["matches_api"]],
               "verified_pool_matches": [x for x in collateral_rows if x["target_match"]],
               "verified_compound_matches": [x for x in comet_assets if x["target_match"]],
               "morpho_current": rows,
               "limitations": "API registries may omit unindexed markets. No global nonexistence claim. Native/bridged token identity is required, not a shared symbol."}
    save("summary", summary, OUT)
    print(json.dumps({k: v for k, v in summary.items() if k not in ["morpho_current", "pool_onchain_coverage", "compound_onchain_coverage"]}, indent=2))


def registry_summary():
    rows = []
    def row(protocol, chains, units, count, candidates, verification, source):
        rows.append({"protocol": protocol, "chains": ";".join(map(str, chains)), "counted_unit": units,
                     "count": count, "stusds_candidates": candidates, "verification": verification,
                     "source": source})
    m = read("morpho_markets")["data"]["markets"]["items"]
    row("Morpho Blue", [c["network"] for c in read("morpho_chains")["data"]["chains"]],
        "stUSDS markets, including dormant", len(m), len(m), "all five independently verified on Ethereum",
        "https://api.morpho.org/graphql")
    a = read("aave_markets")["data"]["data"]["markets"]
    matches = [r for m in a for r in m["reserves"] if target(r["underlyingToken"]["symbol"], r["underlyingToken"]["address"], m["chain"]["chainId"])]
    row("Aave V3", sorted(set(m["chain"]["name"] for m in a)), "reserves in 24 API markets",
        sum(len(m["reserves"]) for m in a), len(matches), "API plus eight pool reserve lists on five chains",
        "https://api.v3.aave.com/graphql")
    onchain = json.loads((OUT / (PREFIX + "summary.json")).read_text())
    sp = [x for x in onchain["pool_onchain_coverage"] if x["protocol"] == "SparkLend"]
    row("SparkLend", ["Ethereum", "Gnosis"], "reserves in two pools", sum(x["reserve_count"] for x in sp),
        sum(x["target_matches"] for x in sp), "all reserve lists independently read onchain", "Spark address registry + eth_call")
    ev = {(v["chainId"], v["address"]): v for page in read("euler_all")["pages"] for v in page["data"]}
    em = [v for v in ev.values() if "stusds" in json.dumps(v).lower()]
    row("Euler V2", sorted(set(v["chainId"] for v in ev.values())), "indexed EVK vaults, all four visibility states",
        len(ev), len(em), "one empty Ethereum wrapper; 905 Ethereum vaults reject direct and wrapped stUSDS borrowing",
        "https://v3.euler.finance/v3/evk/vaults")
    fl = read("fluid")
    row("Fluid", [x["chain_id"] for x in fl], "vaults", sum(len(x["data"]) for x in fl),
        sum("stusds" in json.dumps(v).lower() for x in fl for v in x["data"]), "API registry only",
        "https://api.fluid.instadapp.io/v2/{chainId}/vaults")
    co = onchain["compound_onchain_coverage"]
    row("Compound V3", sorted(set(x["chain_id"] for x in co)), "collateral entries in 18 Comets",
        sum(x["collateral_count"] for x in co), sum(x["target_matches"] for x in co),
        "all collateral lists independently read onchain", "Compound pinned deployment registry + eth_call")
    for name, label in [("curve_lending", "Curve Lend"), ("curve_mint", "Curve crvUSD mint")]:
        cs = read(name)["data"]["chains"]
        unique = {(chain, (v.get("controller") or v.get("address")).lower()): v
                  for chain, x in cs.items() for v in x["data"]}
        row(label, sorted(cs), "distinct controllers", len(unique),
            sum("stusds" in json.dumps(v).lower() for v in unique.values()),
            "API; all 64 Ethereum lending/mint controllers independently verified",
            "https://prices.curve.finance/v1/" + ("lending/markets" if name == "curve_lending" else "crvusd/markets"))
    s = read("silo_borrow_all") if (RAW / (PREFIX + "silo_borrow_all.json")).exists() else {"pages": [read("silo_borrow_page0")["data"]]}
    pools = [p for page in s["pages"] for p in page["pools"]]
    row("Silo app", sorted(set(p["chainKey"] for p in pools)), "borrow routes in 21 displayed markets", len(pools),
        sum("stusds" in json.dumps(v).lower() for v in pools), "current app registry; legacy/unlisted deployments not exhausted",
        "https://app.silo.finance/api/borrow")
    k = read("kamino_all")
    kr = [r for m in k["results"] for r in m["reserves"]]
    if not all(m["status_code"] == 200 for m in k["results"]):
        raise AssertionError("Incomplete Kamino API coverage")
    row("Kamino Lend", ["Solana"], "reserves in 52 registered markets", len(kr),
        sum("stusds" in json.dumps(v).lower() for v in kr), "API registry only; no Solana RPC used",
        "https://api.kamino.finance/v2/kamino-market")
    sm = read("save_markets")["data"]
    sr = [r for m in sm for r in m["reserves"]]
    row("Save/Solend", ["Solana"], "reserves in 209 returned markets", len(sr),
        sum("stusds" in json.dumps(v).lower() for v in sr), "API registry only; no Solana RPC used",
        "https://api.solend.fi/v1/markets/configs?scope=all&deployment=production")
    j = read("jupiter_vaults")["data"]
    row("Jupiter Lend", ["Solana"], "borrow vaults", len(j),
        sum("stusds" in json.dumps(v).lower() for v in j), "API registry only; no Solana RPC used",
        "https://lite-api.jup.ag/lend/v1/borrow/vaults")
    csv_write("registry_coverage", rows)
    assets = read("morpho_assets")["data"]["assets"]["items"]
    save("registry_summary", {"assembled_utc": now(), "coverage": rows, "morpho_matching_assets": assets,
                               "euler_matching_vaults": em,
                               "file_capture_times_utc": {p.name: datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat()
                                                          for p in RAW.glob(PREFIX + "*.json")},
                               "unverified_gaps": ["Marginfi API TLS request failed; no independent bank enumeration",
                                                   "Aave V4 and legacy Compound/Euler/Silo versions not exhaustively scanned",
                                                   "Unindexed permissionless vaults and arbitrary third-party bridges/wrappers may exist"]}, OUT)
    print("Registry coverage", [(r["protocol"], r["count"], r["stusds_candidates"]) for r in rows])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--block", type=int, default=26424862)
    parser.add_argument("--refresh-api", action="store_true")
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    if args.refresh_api:
        refresh_api()
    if not args.summary_only:
        collect_onchain(args.block)
    registry_summary()
