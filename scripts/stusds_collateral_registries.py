"""Enumerate debt markets and their collateral at a saved Ethereum header.

Run from the repository with .venv/bin/python scripts/stusds_collateral_registries.py
and a snapshot directory containing snapshot.json. Each JSON result includes its
own discovery source and observation time. Off-Ethereum RPC uses private Alchemy.
"""
import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import requests
from eth_utils import event_abi_to_log_topic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import NETWORKS, ResearchRpc
from scripts.lending_crosschain import ASSET_INFO, STUSDS

ST = STUSDS.lower()
ZERO = "0x" + "0" * 40
EULER_URL = "https://v3.euler.finance/v3/evk/vaults"
EULER_SOURCE = "https://raw.githubusercontent.com/euler-xyz/euler-interfaces/master/addresses/1/CoreAddresses.json"
SILO_SOURCE = "https://raw.githubusercontent.com/silo-finance/silo-contracts-v2/master/silo-core/deployments/mainnet/SiloFactory.sol.json"
COMPOUND_SOURCE = "https://api.github.com/repos/compound-finance/comet/git/trees/main"
PENDLE = {
    "SY": "0x57e16654b9e42ef4df30006e4c60f5a475a2f0e9",
    "PT": "0xd7a8fc30e2e5f196c076f00eb2edc835528be564",
    "YT": "0x56c8e8836a6c5c0c49f5a67c674aeb4b93a766ce",
    "LP": "0xd8fdddf9ea5a3b703f6ffdf8e4329d0d4083f1f5",
}
NETWORK_BY_ID = {chain_id: name for name, (_, chain_id) in NETWORKS.items()}
CHAIN_IDS = {**{k: v[1] for k, v in NETWORKS.items()}, "mainnet": 1}
SPARK = {
    1: "0xC13e21B648A5Ee794902342038FF3aDAB66BE987",
    100: "0x2Dae5307c5E3FD1CF5A72Cb6F698f915860607e0",
}


def utc():
    return datetime.now(timezone.utc).isoformat()


def public(url, params=None, body=None):
    for attempt in range(3):
        try:
            response = requests.request("POST" if body else "GET", url, params=params, json=body, timeout=25)
            response.raise_for_status()
            result = response.json()
            if isinstance(result, dict) and result.get("errors"):
                raise ValueError(f"GraphQL query failed at {url}")
            return result
        except requests.RequestException:
            if attempt == 2:
                raise


def parallel(function, items, n=6):
    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(function, items))


def rpc_at(cid, snapshot):
    rpc = ResearchRpc(NETWORK_BY_ID[cid], timeout=35)
    rpc.verify_chain()
    tag = hex(snapshot["block"]) if cid == 1 else "finalized"
    h = rpc.req("eth_getBlockByNumber", [tag, False])
    if not h and cid != 1:
        tag = "latest"
        h = rpc.req("eth_getBlockByNumber", [tag, False])
    if not h or (cid == 1 and h["hash"] != snapshot["block_hash"]):
        raise ValueError(f"Missing or changed header on chain {cid}")
    return rpc, {"chain_id": cid, "block": int(h["number"], 16), "hash": h["hash"], "tag": tag,
                 "utc": datetime.fromtimestamp(int(h["timestamp"], 16), timezone.utc).isoformat()}


def read_many(rpc, block, calls):
    return rpc.call_many(calls, block=block, chunk=100 if rpc.network == "ethereum" else 25)


def view(addr, sig, outputs, args=()):
    return addr, sig, args, outputs


def asset_matches(chain, address, symbol=""):
    return (chain == 1 and str(address).lower() == ST) or "stusds" in str(symbol).lower()


def catalog(records):
    hits = [r for r in records if asset_matches(r["chain"], r["asset"], r.get("symbol", ""))]
    return {"rows": records, "count": len(records), "candidates": hits}


def aave_spark(snapshot):
    url = "https://api.v3.aave.com/graphql"
    chains = public(url, body={"query": "{chains{chainId name}}"})["data"]["chains"]
    ids = [c["chainId"] for c in chains if "sepolia" not in c["name"].lower()]
    query = """query($ids:[ChainId!]!){markets(request:{chainIds:$ids}){name address chain{chainId name}
        reserves{underlyingToken{symbol address} supplyInfo{canBeCollateral maxLTV{value}}}}}"""
    markets = public(url, body={"query": query, "variables": {"ids": ids}})["data"]["markets"]
    api = []
    pools = []
    for market in markets:
        cid = market["chain"]["chainId"]
        for reserve in market["reserves"]:
            asset = reserve["underlyingToken"]
            api.append({"market": market["address"], "chain": cid, "asset": asset["address"],
                        "symbol": asset["symbol"], "collateral": reserve["supplyInfo"]["canBeCollateral"]})
        if cid in NETWORK_BY_ID:
            pools.append((cid, market["address"], "Aave V3"))
    pools.extend((cid, addr, "SparkLend") for cid, addr in SPARK.items())

    def verify(p):
        cid, addr, protocol = p
        rpc, h = rpc_at(cid, snapshot)
        assets = rpc.call(addr, "getReservesList()", (), ["address[]"], h["block"])
        if assets is None:
            raise ValueError(f"Unresolved {protocol} reserve list on chain {cid}")
        syms = read_many(rpc, h["block"], [view(a, "symbol()", ["string"]) for a in assets])
        return {"protocol": protocol, "market": addr, "header": h, **catalog([
            {"chain": cid, "asset": a, "symbol": sym} for a, sym in zip(assets, syms)])}

    return {"source": url, "markets": len(markets), "chains": sorted({m["chain"]["name"] for m in markets}),
            "registry": catalog(api), "onchain": parallel(verify, pools, 4)}


def euler(snapshot):
    visibility = "visible,warning,hidden,pending_review"
    def page(offset):
        return public(EULER_URL, {"offset": offset, "limit": 100, "visibility": visibility})
    first = page(0)
    pages = [first, *parallel(page, range(95, first["meta"]["total"], 95), 4)]
    index = {}
    for p in pages:
        for v in p["data"]:
            index[v["chainId"], v["address"].lower()] = {
                "chain": v["chainId"], "vault": v["address"], "asset": v["asset"]["address"],
                "symbol": v["asset"].get("symbol"), "visibility": v["visibility"]["status"]}
    rpc, h = rpc_at(1, snapshot)
    b = h["block"]
    factory = public(EULER_SOURCE)["eVaultFactory"]
    n = rpc.call(factory, "getProxyListLength()", block=b)
    slices = read_many(rpc, b, [view(factory, "getProxyListSlice(uint256,uint256)", ["address[]"],
                                     [i, min(i+150, n)]) for i in range(0, n, 150)])
    vaults = [v for group in slices for v in group]
    if len(set(vaults)) != n:
        raise ValueError("Incomplete EVK factory list")
    assets = read_many(rpc, b, [view(v, "asset()", ["address"]) for v in vaults])
    if None in assets:
        raise ValueError("Unresolved EVK underlying")
    underlyings = {"stUSDS": ST, **PENDLE}
    wrappers = {v: a for v, a in zip(vaults, assets) if a in underlyings.values()}
    collateral = sorted({*underlyings.values(), *wrappers})
    perms = read_many(rpc, b, [view(v, "LTVBorrow(address)", ["uint16"], [c])
                               for v in vaults for c in collateral])
    if None in perms:
        raise ValueError("Unresolved EVK permission")
    positive = [{"debt_vault": v, "collateral": c, "borrow_ltv_bps": perms[i*len(collateral)+j]}
                for i, v in enumerate(vaults) for j, c in enumerate(collateral)
                if perms[i*len(collateral)+j]]
    verified = []
    for v, a in wrappers.items():
        values = read_many(rpc, b, [view(v, sig, ["uint256"]) for sig in
                                    ["totalAssets()", "totalSupply()", "totalBorrows()"]])
        verified.append(dict(vault=v, underlying=a, total_assets=values[0], total_supply=values[1],
                             total_borrows=values[2]))
    return {"source": EULER_URL, "factory_source": EULER_SOURCE, "header": h,
            "api_reported_total": first["meta"]["total"], "registry": catalog(list(index.values())),
            "factory": factory, "proxy_count": n, "proxy_underlyings": dict(zip(vaults, assets)),
            "tested_collateral": collateral, "wrappers": verified, "checked_permissions": len(perms),
            "positive_borrow_permissions": positive}


def compound(snapshot):
    commit = public("https://api.github.com/repos/compound-finance/comet/commits/main")["sha"]
    # The tree and every deployment file use the same immutable commit.
    tree = public(COMPOUND_SOURCE.replace("/main", "/" + commit), {"recursive": "1"})
    if tree["truncated"]:
        raise ValueError("Truncated pinned deployment source")
    paths = [x["path"] for x in tree["tree"] if x["path"].startswith("deployments/")
             and x["path"].endswith("/roots.json") and len(x["path"].split("/")) == 4
             and "testnet" not in x["path"]]
    def deployment(path):
        addr = public(f"https://raw.githubusercontent.com/compound-finance/comet/{commit}/{path}")["comet"]
        return (path.split("/")[1], path.split("/")[2], addr)
    roots = parallel(deployment, paths)
    def network(name):
        listing = [(market, addr) for net, market, addr in roots if net == name]
        if name not in CHAIN_IDS:
            return {"network": name, "unverified": listing, "reason": "unconfigured chain"}
        cid = CHAIN_IDS[name]
        try:
            rpc, h = rpc_at(cid, snapshot)
        except Exception as e:
            return {"network": name, "unverified": listing, "reason": type(e).__name__}
        b = h["block"]
        counts = read_many(rpc, b, [view(addr, "numAssets()", ["uint8"]) for _, addr in listing])
        if None in counts:
            raise ValueError(f"Unresolved Comet count on {name}")
        targets = [(market, addr, i) for (market, addr), count in zip(listing, counts) for i in range(count)]
        infos = read_many(rpc, b, [view(addr, "getAssetInfo(uint8)", ASSET_INFO, [i]) for _, addr, i in targets])
        if None in infos:
            raise ValueError(f"Unresolved Comet collateral on {name}")
        syms = read_many(rpc, b, [view(info[1], "symbol()", ["string"]) for info in infos])
        return {"network": name, "header": h, "markets": listing, **catalog([
            {"chain": cid, "market": addr, "market_name": market, "asset": info[1], "symbol": sym,
             "borrow_ltv_raw": str(info[4])} for (market, addr, _), info, sym in zip(targets, infos, syms)])}
    return {"source": f"https://github.com/compound-finance/comet/tree/{commit}/deployments",
            "root_count": len(roots), "networks": parallel(network, sorted({net for net, _, _ in roots}), 4)}


def silo(snapshot):
    url = "https://app.silo.finance/api/borrow"
    query = {"siloIds": [], "search": None, "riskProfiles": [], "chainKeys": [], "versions": [],
             "minLiquidityUsd": None, "maxLiquidityUsd": None, "sort": None, "limit": 100, "offset": 0}
    first = public(url, body=query)
    routes = [*first["pools"]]
    for i in range(100, first["total"], 100):
        routes.extend(public(url, body={**query, "offset": i})["pools"])
    api = [{"chain": p["chainKey"], "market": p["marketId"], "asset": p["supplySilo"]["tokenAddress"],
            "symbol": p["supplySilo"]["tokenSymbol"]} for p in routes]
    rpc, h = rpc_at(1, snapshot)
    b = h["block"]
    factory = public(SILO_SOURCE)["address"]
    n = rpc.call(factory, "getNextSiloId()", block=b)
    # Silo V2/V3 deployment identifiers can begin at an offset; check every earlier ID.
    configs = read_many(rpc, b, [view(factory, "idToSiloConfig(uint256)", ["address"], [i]) for i in range(n)])
    if None in configs:
        raise ValueError("Unresolved Silo factory ID")
    valid = [(i, c) for i, c in enumerate(configs) if c != ZERO]
    pairs = read_many(rpc, b, [view(c, "getSilos()", ["address", "address"]) for _, c in valid])
    if None in pairs:
        raise ValueError("Unresolved Silo pair")
    sides = [(i, config, s) for (i, config), pair in zip(valid, pairs) for s in pair]
    assets = read_many(rpc, b, [view(config, "getAssetForSilo(address)", ["address"], [s]) for _, config, s in sides])
    if None in assets:
        raise ValueError("Unresolved Silo asset")
    return {"source": url, "app": catalog(api), "factory_source": SILO_SOURCE, "factory": factory,
            "header": h, "next_id": n, "config_count": len(valid), "onchain": catalog([
                {"chain": 1, "id": i, "config": c, "silo": s, "asset": a}
                for (i, c, s), a in zip(sides, assets)])}


def curve(snapshot):
    rpc, h = rpc_at(1, snapshot)
    result = {}
    for kind in ("lending", "crvusd"):
        url = f"https://prices.curve.finance/v1/{kind}/markets"
        chains = public(url)["chains"]
        rows = {}
        for net, data in chains.items():
            for market in data["data"]:
                addr = market.get("controller") or market["address"]
                token = market["collateral_token"]
                rows[net, addr.lower()] = {"market": addr, "chain": CHAIN_IDS.get(net, net),
                                           "asset": token["address"], "symbol": token["symbol"]}
        eth = [r for r in rows.values() if r["chain"] == 1]
        actual = read_many(rpc, h["block"], [view(r["market"], "collateral_token()", ["address"]) for r in eth])
        if any(a is None or a != r["asset"].lower() for r, a in zip(eth, actual)):
            raise ValueError("Curve controller and API mismatch")
        result[kind] = {"source": url, "onchain_ethereum_count": len(eth), "chains": list(chains),
                        **catalog(list(rows.values()))}
    return {"header": h, **result}


def fluid(_):
    networks = [1, 42161, 8453, 9745, 137, 56]
    def chain(cid):
        url = f"https://api.fluid.instadapp.io/v2/{cid}/vaults"
        vaults = public(url)
        tokens = [{"chain": cid, "market": v["address"], "asset": t["address"], "symbol": t.get("symbol")}
                  for v in vaults for t in v["supplyToken"].values() if t.get("address", ZERO) != ZERO]
        return {"chain": cid, "source": url, "vault_count": len(vaults), **catalog(tokens)}
    return {"networks": parallel(chain, networks)}


def solana(_):
    url = "https://api.kamino.finance/v2/kamino-market"
    markets = public(url)
    def reserves(m):
        market = m["lendingMarket"]
        rs = public(f"https://api.kamino.finance/kamino-market/{market}/reserves/metrics", {"env": "mainnet-beta"})
        return [{"chain": "Solana", "market": market, "asset": x["liquidityTokenMint"],
                 "symbol": x["liquidityToken"]} for x in rs]
    ks = [r for group in parallel(reserves, markets) for r in group]
    su = "https://api.solend.fi/v1/markets/configs?scope=all&deployment=production"
    save = public(su)
    sr = [{"chain": "Solana", "market": m["address"], "asset": r["liquidityToken"]["mint"],
           "symbol": r["liquidityToken"].get("symbol") or r["liquidityToken"].get("name")} for m in save for r in m["reserves"]]
    ju = "https://lite-api.jup.ag/lend/v1/borrow/vaults"
    try:
        jup = public(ju)
    except requests.RequestException:
        ju = "https://api.jup.ag/lend/v1/borrow/vaults"
        jup = public(ju)
    jr = [{"chain": "Solana", "market": v["address"], "asset": v["supplyToken"]["address"],
           "symbol": v["supplyToken"].get("symbol") or v["supplyToken"].get("name")} for v in jup]
    return {"Kamino": {"source": url, "markets": len(markets), **catalog(ks)},
            "Save": {"source": su, "markets": len(save), **catalog(sr)}, "Jupiter": {"source": ju, **catalog(jr)}}


def termmax(snapshot):
    rpc, h = rpc_at(1, snapshot)
    b = h["block"]
    repo = "https://api.github.com/repos/term-structure/termmax-contract-v2"
    commit = public(repo + "/commits/main")["sha"]
    base = f"https://raw.githubusercontent.com/term-structure/termmax-contract-v2/{commit}/deployments/eth-mainnet/"
    records = []
    for filename, key, event_name in [("eth-mainnet-core.json", "factory", "CreateMarket"),
                                      ("eth-mainnet-core-v2.json", "factoryV2", "MarketCreated")]:
        source = base + filename
        factory = public(source)["contracts"][key]
        audit = "https://sourcify.dev/server/v2/contract/1/" + factory
        contract = public(audit, {"fields": "abi,compilation.name"})
        if contract.get("runtimeMatch") != "exact_match":
            raise ValueError("Missing exact verified factory runtime")
        ev = next(e for e in contract["abi"] if e.get("type") == "event" and e["name"] == event_name)
        indexed = [i["name"] for i in ev["inputs"] if i["indexed"]]
        if indexed != ["market", "collateral", "debtToken"]:
            raise ValueError("Unexpected market creation event")
        topic = "0x" + event_abi_to_log_topic(ev).hex()
        lo, hi = 0, b
        while lo < hi:
            mid = (lo+hi)//2
            code = rpc.req("eth_getCode", [factory, hex(mid)])
            if code is None:
                raise ValueError("Missing historical factory bytecode")
            if code == "0x":
                lo = mid + 1
            else:
                hi = mid
        def chunk(start):
            client = ResearchRpc(timeout=100)
            logs = client.req("eth_getLogs", [{"address": factory, "topics": [topic], "fromBlock": hex(start),
                                               "toBlock": hex(min(b, start+99999))}])
            if logs is None:
                raise ValueError(f"Missing {key} logs from block {start}")
            return logs
        logs = [log for group in parallel(chunk, range(lo, b+1, 100000), 5) for log in group]
        markets = [{"market": "0x"+log["topics"][1][-40:], "chain": 1, "asset": "0x"+log["topics"][2][-40:],
                    "debt_token": "0x"+log["topics"][3][-40:], "created_block": int(log["blockNumber"],16),
                    "transaction": log["transactionHash"]} for log in logs]
        assets = sorted({r["asset"] for r in markets})
        underlyings = dict(zip(assets, read_many(rpc, b, [view(a, "asset()", ["address"]) for a in assets])))
        for row in markets:
            row["underlying_if_erc4626"] = underlyings[row["asset"]]
        known = {ST, *PENDLE.values()}
        indirect = [r for r in markets if r["asset"] in PENDLE.values() or r["underlying_if_erc4626"] in known]
        records.append({"source": source, "verified_abi": audit, "factory": factory, "start_block": lo,
                        "event": event_name, "topic": topic, "derivative_candidates": indirect, **catalog(markets)})
    return {"header": h, "factories": records}


def holder_contracts(snapshot):
    url = "https://eth.blockscout.com/api/v2/tokens/" + ST + "/holders"
    cutoff = 10_000 * 10**18
    params = {}
    candidate = {}
    pages = 0
    while True:
        p = public(url, params)
        pages += 1
        items = p["items"]
        for item in items:
            candidate[item["address"]["hash"].lower()] = item["address"].get("name")
        params = p.get("next_page_params")
        if not params or (items and int(items[-1]["value"]) < cutoff):
            break
    rpc, h = rpc_at(1, snapshot)
    b = h["block"]
    addresses = list(candidate)
    balances = read_many(rpc, b, [view(ST, "balanceOf(address)", ["uint256"], [a]) for a in addresses])
    if None in balances:
        raise ValueError("Missing token balance")
    large = [(a, value) for a, value in zip(addresses, balances) if value >= cutoff]
    codes = [raw for i in range(0, len(large), 100) for raw in rpc.batch(
        [("eth_getCode", [a, hex(b)]) for a, _ in large[i:i+100]])]
    if None in codes:
        raise ValueError("Missing holder bytecode")
    kinds = Counter()
    contracts = []
    for (a, value), code in zip(large, codes):
        if code == "0x":
            kinds["ordinary_accounts"] += 1
        elif code.startswith("0xef0100") and len(code) == 48:
            kinds["delegated_accounts"] += 1
        else:
            kinds["contracts"] += 1
            contracts.append({"address": a, "stusds_shares_raw": str(value), "explorer_name": candidate[a]})
    # Resolve the otherwise unlabeled large proxy through its implementation slot.
    slot = "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"
    for held in contracts:
        if held["explorer_name"] != "TransparentUpgradeableProxy":
            continue
        addr = held["address"]
        impl = rpc.req("eth_getStorageAt", [addr, slot, hex(b)])
        if not impl:
            raise ValueError("Missing holder implementation slot")
        impl = "0x" + impl[-40:]
        explorer = "https://api.routescan.io/v2/network/mainnet/evm/1/etherscan/api"
        metadata = public(explorer, {"module": "contract", "action": "getsourcecode", "address": impl})
        verified = metadata["result"][0]
        abi = json.loads(verified["ABI"])
        held.update(implementation=impl, verified_name=verified["ContractName"],
                    verifier=f"{explorer}?module=contract&action=getsourcecode&address={impl}",
                    public_functions=[op["name"] for op in abi if op.get("type") == "function"])
        if "remoteVault" in held["public_functions"]:
            held["remote_vault"] = rpc.call(addr, "remoteVault()", (), ["address"], b)
    return {"source": url, "header": h, "pages": pages, "candidate_count": len(candidate),
            "threshold_stusds_shares": 10000, "counts": dict(kinds), "contracts": contracts,
            "scope": "Current holder ranking sampled through the first page below the cutoff. Balances and code "
                     "were independently re-read at the Ethereum anchor. Wallet balances do not show debt permissions."}


JOBS = dict(aave_spark=aave_spark, euler=euler, compound=compound, silo=silo, curve=curve, fluid=fluid, solana=solana,
            termmax=termmax, holder_contracts=holder_contracts)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("jobs", nargs="*")
    args = cli.parse_args()
    snapshot = json.loads((args.directory / "snapshot.json").read_text())
    out = args.directory / "registries"
    out.mkdir(exist_ok=True)
    failed = []
    with ThreadPoolExecutor(max_workers=7) as pool:
        jobs = {pool.submit(JOBS[name], snapshot): name for name in (args.jobs or JOBS)}
        for job in as_completed(jobs):
            name = jobs[job]
            try:
                data = job.result()
                result = {"retrieved_utc": utc(), **data}
            except Exception as error:
                failed.append(name)
                print(name, type(error).__name__, str(error)[:200], flush=True)
                continue
            (out / (name + ".json")).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
            print(name, "saved", flush=True)
    if failed:
        raise SystemExit(1)
