"""Reconcile recent SKY DEX reserve changes to swap and liquidity events."""
import argparse
import csv
import gzip
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.sky_collect import logs
from scripts.sky_depth import POOL as V2_POOL
from scripts import sky_v3_history_20261119 as v3
from scripts.sky_shortage_hourly_depth import DEST, zipped


# The amount returned by a burn in V3 becomes collectible. Only a subsequent collect transfers those tokens out.
TYPES = {
    "v2": [
        ("mint", "Mint(address,uint256,uint256)", ["uint256","uint256"]),
        ("burn", "Burn(address,uint256,uint256,address)", ["uint256","uint256"]),
        ("swap", "Swap(address,uint256,uint256,uint256,uint256,address)", ["uint256"]*4),
    ],
    "v3": [
        ("mint", "Mint(address,address,int24,int24,uint128,uint256,uint256)", ["address","uint128","uint256","uint256"]),
        ("burn", "Burn(address,int24,int24,uint128,uint256,uint256)", ["uint128","uint256","uint256"]),
        ("swap", "Swap(address,address,int256,int256,uint160,uint128,int24)", ["int256","int256","uint160","uint128","int24"]),
        ("collect", "Collect(address,address,int24,int24,uint128,uint128)", ["address","uint128","uint128"]),
        ("flash", "Flash(address,address,uint256,uint256,uint256,uint256)", ["uint256"]*4),
        ("protocol_collect", "CollectProtocol(address,address,uint128,uint128)", ["uint128","uint128"]),
    ],
}


def qty(pool, name, words):
    if name == "swap":
        return words[1]-words[3] if pool == "v2" else words[1]
    if name == "burn" and pool == "v2":
        return -words[1]
    if name in ("collect", "protocol_collect"):
        return -words[-1]
    return words[-1]


def collect(online):
    with gzip.open(v3.GRID, "rt") as f:
        hourly = list(csv.DictReader(f))
    dates = {d:hourly[-1-24*d] for d in (30,7,3,1,0)}
    last = int(dates[0]["block"])
    path = DEST / "recent_sky_pool_events.json.gz"
    DEST.mkdir(exist_ok=True, parents=True)
    maps = {pool:{"0x"+keccak(text=s).hex():(name,types) for name,s,types in entries} for pool,entries in TYPES.items()}
    if not path.exists():
        if not online:
            raise FileNotFoundError("Use --collect to retrieve the pool event evidence.")
        rpc = ResearchRpc()
        assert rpc.verify_chain() == 1
        raw = {"first_block_inclusive":int(dates[30]["block"])+1,"last_block_inclusive":last,
               "v2_pool":V2_POOL,"v3_pool":v3.POOL}
        for name,addr in (("v2",V2_POOL), ("v3",v3.POOL)):
            events = logs(rpc,addr,raw["first_block_inclusive"],last,[list(maps[name])],step=10000)
            raw[name] = sorted(events,key=lambda e:(int(e["blockNumber"],16),int(e["logIndex"],16)))
        raw["endpoint_states"] = {}
        for d,g in dates.items():
            b = int(g["block"])
            [r,lp,weth] = rpc.call_many([(V2_POOL,"getReserves()",[],["uint112","uint112","uint32"]),
                                        (V2_POOL,"totalSupply()",[],["uint256"]),
                                        (v3.WETH,"balanceOf(address)",[v3.POOL],["uint256"])], block=b)
            assert int(Decimal(g["usds_reserve"])*v3.WAD) == r[1]
            raw["endpoint_states"][str(d)] = {"block":b,"hash":g["block_hash"],"usds_v2":r[1],"lp_v2":lp,"weth_v3":weth}
        zipped(path,json.dumps(raw,separators=(",",":")).encode())
    raw = json.loads(gzip.decompress(path.read_bytes()))
    assert raw["last_block_inclusive"] == last and raw["first_block_inclusive"] == int(dates[30]["block"]) + 1
    endpoints = raw["endpoint_states"]
    summary = []
    for name in ("v2","v3"):
        events = []
        for e in raw[name]:
            kind,types = maps[name][e["topics"][0]]
            words = decode(types,bytes.fromhex(e["data"][2:]))
            events.append((int(e["blockNumber"],16),kind,qty(name,kind,words),
                           kind == "burn" and (name=="v2" or words[0]>0)))
        for days in (30,7,3,1):
            start = endpoints[str(days)]
            sums,counts = Counter(),Counter()
            nonzero_burns = 0
            for b,kind,delta,active_burn in events:
                if b > start["block"]:
                    sums[kind] += delta
                    counts[kind] += 1
                    nonzero_burns += active_burn
            unit = "USDS" if name=="v2" else "WETH"
            balance = "usds_v2" if name=="v2" else "weth_v3"
            actual = endpoints["0"][balance]-start[balance]
            ledger = sum(v for k,v in sums.items() if name=="v2" or k!="burn")
            render = lambda x:str(Decimal(x)/v3.WAD)
            summary.append(dict(pool=name, currency=unit, days=days, start_block=start["block"], end_block=last,
                first_utc=dates[days]["block_utc"], last_utc=dates[0]["block_utc"],
                starting_reserve=render(start[balance]), ending_reserve=render(endpoints["0"][balance]),
                reserve_change=render(actual), swaps_net_to_pool=render(sums["swap"]), mints_to_pool=render(sums["mint"]),
                burns_paid_from_v2=render(sums["burn"]) if name=="v2" else None,
                burns_made_collectible_v3=render(sums["burn"]) if name=="v3" else None,
                collects_from_v3=render(sums["collect"]+sums["protocol_collect"]) if name=="v3" else None,
                flash_fee_to_v3=render(sums["flash"]) if name=="v3" else None,
                other_token_movements=render(actual-ledger), mints=counts["mint"], nonzero_burns=nonzero_burns,
                swaps=counts["swap"], collects=counts["collect"]+counts["protocol_collect"],
                v2_lp_supply_change=render(endpoints["0"]["lp_v2"]-start["lp_v2"]) if name=="v2" else None))
    with (DEST/"recent_sky_pool_flows.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=summary[0]);w.writeheader();w.writerows(summary)
    print([(r["pool"],r["days"],r["mints"],r["nonzero_burns"],r["other_token_movements"]) for r in summary])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect",action="store_true")
    collect(parser.parse_args().collect)
