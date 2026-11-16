"""Reproduce pinned, read-only stUSDS Morpho market and leverage measurements.

Multicall3 eth_call simulates public accrueInterest before reading state; it never
broadcasts a transaction. That produces exact integer virtual state and avoids
confusing the stale market storage with current debt or the averaged IRM rate
with the current instantaneous rate. Every raw multicall result is retained.
"""
from __future__ import annotations

import csv
import gzip
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from eth_abi import decode, encode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc

MORPHO = "0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb"
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
STUSDS = "0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9"
YEAR = 365 * 86400
WAD = 10**18
PARAM_TYPE = "(address,address,address,address,uint256)"
MARKET_TYPE = "(uint128,uint128,uint128,uint128,uint128,uint128)"
ZERO = "0x" + "00" * 20
RAW = ROOT / "data/raw"
PROCESSED = ROOT / "data/processed"


def calldata(sig, types=(), args=()):
    return keccak(text=sig)[:4] + encode(types, args)


def mc_call(to, sig, types=(), args=(), allow_failure=False):
    return (to, allow_failure, calldata(sig, types, args))


def multicall(rpc, calls, block):
    data = calldata("aggregate3((address,bool,bytes)[])", ["(address,bool,bytes)[]"], [calls])
    out = rpc.req("eth_call", [{"to": MULTICALL, "data": "0x" + data.hex()}, hex(block)])
    if not out:
        raise RuntimeError(f"Multicall failed at block {block}")
    vals = decode(["(bool,bytes)[]"], bytes.fromhex(out[2:]))[0]
    if not all(ok or call[1] for (ok, _), call in zip(vals, calls)):
        raise RuntimeError(f"Required subcall failed at {block}")
    return vals, out


def div_zero(a, b):
    return (abs(a) // abs(b)) * (-1 if (a < 0) != (b < 0) else 1)


def instantaneous_rate(target, supply, borrow):
    """Exact signed integer curve from deployed AdaptiveCurveIrm constants."""
    util = borrow * WAD // supply if supply else 0
    norm = WAD // 10 if util > 9 * WAD // 10 else 9 * WAD // 10
    err = div_zero((util - 9 * WAD // 10) * WAD, norm)
    coeff = 3 * WAD // 4 if err < 0 else 3 * WAD
    return div_zero((div_zero(coeff * err, WAD) + WAD) * target, WAD)


def annual_rates(rate):
    apr = rate * YEAR / WAD
    return apr, math.expm1(apr)


def discover():
    q = '''query { markets(first:100,where:{collateralAssetAddress_in:["%s"]}) {
      items { marketId chain { id } collateralAsset { address symbol decimals }
      loanAsset { address symbol decimals } irmAddress lltv oracle { address }
      creationBlockNumber listed state { supplyAssets borrowAssets liquidityAssets
      borrowApy utilization timestamp } } } }''' % STUSDS
    response = requests.post("https://api.morpho.org/graphql", json={"query": q}, timeout=45)
    response.raise_for_status()
    payload = response.json()
    if "errors" in payload:
        raise RuntimeError("Morpho API discovery rejected query")
    (RAW / "morpho_api_discovery.json").write_text(json.dumps(payload, indent=2) + "\n")
    return [m for m in payload["data"]["markets"]["items"] if m["chain"]["id"] == 1]


def verified_markets(rpc, block):
    # Discovery metadata is not used for any key financial snapshot number.
    markets = json.loads((RAW / "morpho_api_discovery.json").read_text())["data"]["markets"]["items"]
    verified = []
    for m in markets:
        if m["chain"]["id"] != 1:
            continue
        id_bytes = bytes.fromhex(m["marketId"][2:])
        params = rpc.call(MORPHO, "idToMarketParams(bytes32)", [id_bytes], ["address"] * 4 + ["uint256"], block=block)
        if "0x" + keccak(encode([PARAM_TYPE], [params])).hex() != m["marketId"]:
            raise AssertionError("Market parameter hash mismatch")
        if params[1].lower() != STUSDS.lower():
            raise AssertionError("Wrong collateral")
        if params[0].lower() != m["loanAsset"]["address"].lower():
            raise AssertionError("Wrong loan token")
        dec = rpc.call(params[0], "decimals()", block=block)
        if dec != m["loanAsset"]["decimals"]:
            raise AssertionError("Wrong decimals")
        created = rpc.timestamp(m["creationBlockNumber"])
        verified.append({**m, "params": list(params), "creation_timestamp_onchain": created,
                         "creation_utc_onchain": datetime.fromtimestamp(created, timezone.utc).isoformat()})
    (RAW / "morpho_verified_markets.json").write_text(json.dumps(verified, indent=2) + "\n")
    return verified


def historical_sample(block_row, markets):
    rpc = ResearchRpc(timeout=60)
    block = int(block_row["block"])
    calls = [mc_call(STUSDS, "convertToAssets(uint256)", ["uint256"], [WAD]), mc_call(STUSDS, "str()")]
    existing_markets = [m for m in markets if m["creationBlockNumber"] <= block]
    for m in existing_markets:
        mid = bytes.fromhex(m["marketId"][2:])
        calls.extend([
            mc_call(MORPHO, "market(bytes32)", ["bytes32"], [mid]),
            mc_call(MORPHO, "accrueInterest(" + PARAM_TYPE + ")", [PARAM_TYPE], [m["params"]]),
            mc_call(MORPHO, "market(bytes32)", ["bytes32"], [mid]),
            mc_call(m["params"][3], "rateAtTarget(bytes32)", ["bytes32"], [mid]),
            mc_call(m["params"][2], "price()"),
        ])
    values, raw = multicall(rpc, calls, block)
    nav = decode(["uint256"], values[0][1])[0]
    str_rate = decode(["uint256"], values[1][1])[0]
    supply_apr = math.log1p((str_rate - 10**27) / 10**27) * YEAR
    supply_apy = math.expm1(supply_apr)
    rows = []
    for i, m in enumerate(existing_markets):
        start = 2 + i * 5
        stored = decode(["uint128"] * 6, values[start][1])
        state = decode(["uint128"] * 6, values[start + 2][1])
        target = decode(["int256"], values[start + 3][1])[0]
        oracle = decode(["uint256"], values[start + 4][1])[0]
        sa, ss, ba, bs, updated, fee = state
        if sa - ba != stored[0] - stored[2]:
            raise AssertionError("Accrual changed cash")
        if updated != int(block_row["timestamp"]):
            raise AssertionError("Wrong simulated accrual timestamp")
        rate = instantaneous_rate(target, sa, ba)
        apr, apy = annual_rates(rate)
        scale = 10 ** m["loanAsset"]["decimals"]
        rows.append({
            "datetime_utc": block_row["datetime_utc"], "timestamp": int(block_row["timestamp"]),
            "block": block, "market_id": m["marketId"], "loan_symbol": m["loanAsset"]["symbol"],
            "listed": m["listed"], "market_exists": True, "lltv": m["params"][4] / WAD,
            "supply": sa / scale, "borrow": ba / scale, "available_liquidity": (sa - ba) / scale,
            "utilization": ba / sa if sa else 0,
            "borrow_apr": apr, "borrow_apy": apy,
            "rate_per_second_wad": rate, "rate_at_target_per_second_wad": target,
            "fee": fee / WAD, "stored_last_update": stored[4],
            "accrued_interest": (ba - stored[2]) / scale,
            "stored_supply_raw": stored[0], "stored_borrow_raw": stored[2],
            "supply_raw": sa, "borrow_raw": ba, "borrow_shares_raw": bs,
            "oracle_price_raw": oracle,
            "oracle_loan_per_stusds": oracle / 10**36 * 10**18 / scale,
            "nav_usds_per_stusds": nav / WAD,
            "stusds_rate_per_second_ray": str_rate,
            "stusds_supply_apr": supply_apr, "stusds_supply_apy": supply_apy,
        })
    # Explicit missing observations before creation: never backfill zero debt,
    # zero yield, or liquidity into a time at which a market did not exist.
    by_id = {row["market_id"]: row for row in rows}
    keys = ["datetime_utc", "timestamp", "block", "market_id", "loan_symbol", "listed", "market_exists", "lltv",
            "supply", "borrow", "available_liquidity", "utilization", "borrow_apr", "borrow_apy", "rate_per_second_wad",
            "rate_at_target_per_second_wad", "fee", "stored_last_update", "accrued_interest", "stored_supply_raw",
            "stored_borrow_raw", "supply_raw", "borrow_raw", "borrow_shares_raw", "oracle_price_raw",
            "oracle_loan_per_stusds", "nav_usds_per_stusds", "stusds_rate_per_second_ray",
            "stusds_supply_apr", "stusds_supply_apy"]
    for m in markets:
        if m["marketId"] not in by_id:
            empty = dict.fromkeys(keys)
            empty.update({"datetime_utc": block_row["datetime_utc"], "timestamp": int(block_row["timestamp"]),
                          "block": block, "market_id": m["marketId"], "loan_symbol": m["loanAsset"]["symbol"],
                          "listed": m["listed"], "market_exists": False, "nav_usds_per_stusds": nav / WAD,
                          "stusds_rate_per_second_ray": str_rate, "stusds_supply_apr": supply_apr,
                          "stusds_supply_apy": supply_apy})
            by_id[m["marketId"]] = empty
    rows = [by_id[m["marketId"]] for m in markets]
    return rows, {"block": block, "timestamp": int(block_row["timestamp"]), "aggregate3_return": raw}


def csv_write(path, rows):
    if not rows:
        return
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def oracle_configs(rpc, markets, block):
    configs = []
    for m in markets:
        addr = m["params"][2]
        fields = ["BASE_VAULT", "QUOTE_VAULT", "BASE_FEED_1", "BASE_FEED_2", "QUOTE_FEED_1", "QUOTE_FEED_2"]
        cfg = {"market_id": m["marketId"], "loan_symbol": m["loanAsset"]["symbol"], "oracle": addr, "block": block}
        for field in fields:
            cfg[field] = rpc.call(addr, field + "()", out_types=["address"], block=block)
        for field in ["BASE_VAULT_CONVERSION_SAMPLE", "QUOTE_VAULT_CONVERSION_SAMPLE", "SCALE_FACTOR", "price"]:
            cfg[field] = rpc.call(addr, field + "()", block=block)
        cfg["feeds"] = []
        for feed in sorted({cfg[x] for x in fields if "FEED" in x and cfg[x] and cfg[x] != ZERO}):
            info = {"address": feed,
                    "description": rpc.call(feed, "description()", out_types=["string"], block=block),
                    "decimals": rpc.call(feed, "decimals()", block=block),
                    "latestRoundData": rpc.call(feed, "latestRoundData()", out_types=["uint80", "int256", "uint256", "uint256", "uint80"], block=block)}
            cfg["feeds"].append(info)
        cfg["code_hash"] = "0x" + keccak(bytes.fromhex(rpc.req("eth_getCode", [addr, hex(block)])[2:])).hex()
        configs.append(cfg)
    (RAW / "morpho_oracle_configs.json").write_text(json.dumps(configs, indent=2) + "\n")


def borrow_scenarios(latest):
    results = []
    for row in latest:
        if not row["listed"]:
            continue
        dec = 18 if row["loan_symbol"] == "USDS" else 6
        for amount in [0, 10000, 20000, 25000, 50000, 75000, 100000, 250000, 500000, 1000000, 2000000, 5000000]:
            feasible = amount <= row["available_liquidity"]
            b = int(row["borrow_raw"]) + amount * 10**dec
            s = int(row["supply_raw"])
            util = b / s
            d = {"loan_symbol": row["loan_symbol"], "market_id": row["market_id"], "additional_borrow": amount,
                 "feasible_from_snapshot_cash": feasible, "remaining_liquidity": row["available_liquidity"] - amount,
                 "post_borrow_utilization": util if feasible else None,
                 "instant_borrow_apr": None, "instant_borrow_apy": None,
                 "day7_apy_if_utilization_held_fixed": None, "day30_apy_if_utilization_held_fixed": None}
            if feasible:
                target = int(row["rate_at_target_per_second_wad"])
                rate = instantaneous_rate(target, s, b)
                d["instant_borrow_apr"], d["instant_borrow_apy"] = annual_rates(rate)
                err = (util - .9) / (.1 if util > .9 else .9)
                for days in [7, 30]:
                    future_target = min(2 * WAD / YEAR, max(.001 * WAD / YEAR, target * math.exp(50 * err * days / 365)))
                    future_rate = instantaneous_rate(int(future_target), s, b)
                    d[f"day{days}_apy_if_utilization_held_fixed"] = annual_rates(future_rate)[1]
            results.append(d)
    csv_write(PROCESSED / "morpho_borrow_scenarios.csv", results)


def collect_events(rpc, markets, first, last):
    signatures = {
        "Supply(bytes32,address,address,uint256,uint256)": ("supply", ["uint256", "uint256"], 0),
        "Withdraw(bytes32,address,address,address,uint256,uint256)": ("withdraw", ["address", "uint256", "uint256"], 1),
        "Borrow(bytes32,address,address,address,uint256,uint256)": ("borrow", ["address", "uint256", "uint256"], 1),
        "Repay(bytes32,address,address,uint256,uint256)": ("repay", ["uint256", "uint256"], 0),
        "Liquidate(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)": ("liquidate", ["uint256"] * 5, 0),
        "SupplyCollateral(bytes32,address,address,uint256)": ("supply_collateral", ["uint256"], 0),
        "WithdrawCollateral(bytes32,address,address,address,uint256)": ("withdraw_collateral", ["address", "uint256"], 1),
    }
    topic_map = {"0x" + keccak(text=k).hex(): v for k, v in signatures.items()}
    by_id = {m["marketId"]: m for m in markets}
    logs = []
    for start in range(first + 1, last + 1, 20000):
        f = {"address": MORPHO, "fromBlock": hex(start), "toBlock": hex(min(start + 19999, last)),
             "topics": [list(topic_map), list(by_id)]}
        part = rpc.req("eth_getLogs", [f])
        if part is None:
            raise RuntimeError(f"Log query failed {start}")
        logs.extend(part)
    (RAW / "morpho_events_30d.json").write_text(json.dumps(logs, indent=2) + "\n")
    rows = []
    for log in logs:
        name, types, pos = topic_map[log["topics"][0]]
        vals = decode(types, bytes.fromhex(log["data"][2:]))
        m = by_id[log["topics"][1]]
        block = int(log["blockNumber"], 16)
        scale = WAD if "collateral" in name else 10 ** m["loanAsset"]["decimals"]
        rows.append({"block": block, "timestamp": rpc.timestamp(block), "market_id": m["marketId"],
                     "loan_symbol": m["loanAsset"]["symbol"], "event": name, "amount": vals[pos] / scale,
                     "bad_debt": vals[3] / scale if name == "liquidate" else 0,
                     "tx_hash": log["transactionHash"], "log_index": int(log["logIndex"], 16)})
    csv_write(PROCESSED / "morpho_events_30d.csv", rows)
    return rows


def main():
    year = "--year" in sys.argv
    suffix = "_1y" if year else ""
    snapshot = json.loads((ROOT / f"data/snapshot{suffix}.json").read_text())
    rpc = ResearchRpc(timeout=120)
    rpc.verify_chain()
    blocks = list(csv.DictReader((ROOT / f"data/blocks{suffix}.csv").open()))
    if int(blocks[-1]["block"]) != snapshot["block"]:
        raise AssertionError("Mismatched block grid")
    if "--discover" in sys.argv:
        discover()
    markets = verified_markets(rpc, snapshot["block"])
    rows, raw = [], []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i, (sample, evidence) in enumerate(pool.map(lambda b: historical_sample(b, markets), blocks)):
            rows.extend(sample)
            raw.append(evidence)
            if i % 100 == 0:
                print(f"Morpho hourly {i + 1}/{len(blocks)}", flush=True)
    csv_write(PROCESSED / f"morpho_hourly{suffix}.csv", rows)
    raw_path = RAW / (f"morpho_hourly_calls{suffix}.jsonl.gz" if year else "morpho_hourly_calls.jsonl")
    opener = gzip.open if year else open
    with opener(raw_path, "wt") as f:
        for item in raw:
            f.write(json.dumps(item) + "\n")
    latest = rows[-len(markets):]
    if year:
        print(json.dumps({"hourly_rows": len(rows), "markets": len(markets), "year": True,
                          "existing_market_rows": sum(row["market_exists"] for row in rows)}, indent=2))
        return
    csv_write(PROCESSED / "morpho_snapshot.csv", latest)
    oracle_configs(rpc, markets, snapshot["block"])
    borrow_scenarios(latest)
    events = collect_events(rpc, markets, int(blocks[0]["block"]), snapshot["block"])
    print(json.dumps({"hourly_rows": len(rows), "markets": len(markets), "events": len(events), "snapshot": latest}, indent=2))


if __name__ == "__main__":
    main()
