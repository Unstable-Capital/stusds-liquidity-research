"""Read-only evidence for Sky rate-setting policy, permissions and executed updates.

The public setter enforces operator bounds. The off-chain interest-rate algorithm
is not implemented here: its authors explicitly do not publish the full formula.
The additional snapshot does not overwrite the original research cutoff.
"""
import argparse
import csv
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata

RAW = ROOT / "data/raw"
OUT = ROOT / "data/processed"
RAY = 10**27
YEAR = 365 * 86400
KEEPER = "0x068F9c8F33E13c18B852877A5D8Ec61504971376"
REGISTRY_OPERATOR = "0xeB297173377507640A34cab2dD1B7C212087f9B8"


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def apy(ray):
    return math.expm1(math.log1p((ray - RAY) / RAY) * YEAR)


def dump(name, value, directory=RAW):
    (directory / name).write_text(json.dumps(value, indent=2) + "\n")


def write_csv(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def get_logs(address, topic, first, last):
    def chunk(start):
        r = ResearchRpc(timeout=120)
        f = {"address": address, "fromBlock": hex(start), "toBlock": hex(min(start + 99999, last)), "topics": [topic]}
        vals = r.req("eth_getLogs", [f])
        if vals is None:
            raise RuntimeError("Log query failed")
        return vals
    logs = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for part in pool.map(chunk, range(first, last + 1, 100000)):
            logs.extend(part)
    return sorted(logs, key=lambda x: (int(x["blockNumber"], 16), int(x["logIndex"], 16)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--block", type=int, default=26424862,
                        help="Separate mechanism cutoff; default is 2026-11-16 03:21:59 UTC")
    args = parser.parse_args()
    r = ResearchRpc(timeout=120)
    r.verify_chain()
    c = json.loads((RAW / "sky_chainlog.json").read_text())
    old = json.loads((ROOT / "data/snapshot.json").read_text())
    grid = list(csv.DictReader((ROOT / "data/blocks_1y.csv").open()))
    b = args.block
    header = r.req("eth_getBlockByNumber", [hex(b), False])
    timestamp = int(header["timestamp"], 16)
    setter = c["STUSDS_RATE_SETTER"]
    registry = c["STUSDS_VALUE_REGISTRY"]
    ilk = b"LSEV2-SKY-A".ljust(32, b"\0")
    evidence = {"snapshot": {"block": b, "block_hash": header["hash"], "timestamp": timestamp,
                             "datetime_utc": iso(timestamp), "chain_id": 1,
                             "original_report_block": old["block"]}, "calls": []}

    def call(to, sig, args=(), outs=("uint256",), label=None):
        data = calldata(sig, args)
        raw = r.req("eth_call", [{"to": to, "data": data}, hex(b)])
        if not raw:
            raise RuntimeError(f"Required view failed: {sig}")
        vals = decode(list(outs), bytes.fromhex(raw[2:]))
        val = vals[0] if len(vals) == 1 else list(vals)
        evidence["calls"].append({"label": label or sig, "to": to, "data": data,
                                  "raw_return": raw,
                                  "decoded": [v.hex() if isinstance(v, bytes) else v for v in val] if isinstance(val, list)
                                  else val.hex() if isinstance(val, bytes) else val})
        return val

    cfg = {}
    for sig, outs in [("strCfg()", ["uint16"] * 3), ("dutyCfg()", ["uint16"] * 3),
                      ("tau()", ["uint64"]), ("toc()", ["uint128"]), ("bad()", ["uint8"]),
                      ("maxLine()", ["uint256"]), ("maxCap()", ["uint256"]), ("conv()", ["address"])]:
        cfg[sig[:-2]] = call(setter, sig, outs=outs)
    cfg["keeper_authorized"] = call(setter, "buds(address)", [KEEPER])
    cfg["governance_ward"] = call(setter, "wards(address)", [c["MCD_PAUSE_PROXY"]])
    cfg["registry_operator_authorized"] = call(registry, "buds(address)", [REGISTRY_OPERATOR])
    cfg["setter_authorized_on_stusds"] = call(c["STUSDS"], "wards(address)", [setter])
    cfg["setter_authorized_on_jug"] = call(c["MCD_JUG"], "wards(address)", [setter])
    cfg["registry"] = {}
    for i in range(call(registry, "count()")):
        key, value = call(registry, "get(uint256)", [i], ["bytes32", "int256"])
        cfg["registry"][key.decode().rstrip("\0")] = value
    str_ray = call(c["STUSDS"], "str()")
    duty_ray, rho = call(c["MCD_JUG"], "ilks(bytes32)", [ilk], ["uint256", "uint256"])
    base_ray = call(c["MCD_JUG"], "base()")
    ssr_ray = call(c["SUSDS"], "ssr()")
    current = {"stusds_str_ray": str_ray, "sky_duty_ray": duty_ray, "jug_base_ray": base_ray,
               "stusds_supply_apy": apy(str_ray), "sky_borrow_apy": apy(duty_ray + base_ray),
               "ssr_apy": apy(ssr_ray), "last_rate_update_utc": iso(cfg["toc"]),
               "next_eligible_update_utc": iso(cfg["toc"] + cfg["tau"]),
               "published_base_rate_inputs_sum_apy": apy(ssr_ray)
               + cfg["registry"]["STUSDS_DISTRIBUTION_REWARD_WAD"] / 1e18
               + cfg["registry"]["STUSDS_BASE_SPREAD_WAD"] / 1e18}
    for label, ray in [("supply", str_ray), ("borrow", duty_ray)]:
        bps = call(cfg["conv"], "rtob(uint256)", [ray], label=label + "_bps")
        back = call(cfg["conv"], "btor(uint256)", [bps], label=label + "_bps_to_ray")
        if back != ray:
            raise AssertionError("BPS conversion mismatch")
        current[label + "_bps"] = bps
    dump("sky_rate_mechanism_snapshot.json", {**evidence, "setter": setter, "registry": registry,
                                             "configuration": cfg, "current": current})
    print("Pinned rate mechanism config", current, flush=True)

    first = int(grid[0]["block"])
    topic = "0x" + keccak(text="Set(uint256,uint256,uint256,uint256)").hex()
    logs = get_logs(setter, topic, first, b)
    dump("sky_rate_mechanism_set_events.json", logs)
    rows = []
    for log in logs:
        str_bps, duty_bps, line, cap = decode(["uint256"] * 4, bytes.fromhex(log["data"][2:]))
        block = int(log["blockNumber"], 16)
        ts = r.timestamp(block)
        previous = rows[-1] if rows else None
        tx = r.req("eth_getTransactionByHash", [log["transactionHash"]])
        direct = tx["to"].lower() == setter.lower()
        rows.append({"block": block, "timestamp": ts, "datetime_utc": iso(ts),
                     "supply_bps": str_bps, "borrow_bps": duty_bps,
                     "supply_apy": str_bps / 10000, "borrow_apy": duty_bps / 10000,
                     "supply_change_bps": str_bps - previous["supply_bps"] if previous else None,
                     "borrow_change_bps": duty_bps - previous["borrow_bps"] if previous else None,
                     "hours_since_previous_set": (ts - previous["timestamp"]) / 3600 if previous else None,
                     "line_usds": line / 10**45, "cap_usds": cap / 10**18,
                     "tx_hash": log["transactionHash"], "tx_from": tx["from"], "tx_to": tx["to"],
                     "direct_keeper_submission": direct and tx["from"].lower() == KEEPER.lower(),
                     "direct_setter_call": direct})
    if not rows or rows[-1]["timestamp"] != cfg["toc"]:
        raise AssertionError("Latest Set event does not match setter toc")
    if rows[-1]["supply_bps"] != current["supply_bps"] or rows[-1]["borrow_bps"] != current["borrow_bps"]:
        raise AssertionError("Latest Set rates do not match current values")
    write_csv("sky_rate_mechanism_updates.csv", rows)
    recent = [x for x in rows if x["timestamp"] >= old["start_timestamp"]]
    write_csv("sky_rate_mechanism_updates_30d.csv", recent)

    regtopic = "0x" + keccak(text="SetValue(bytes32,int256)").hex()
    reglogs = get_logs(registry, regtopic, first, b)
    dump("sky_rate_mechanism_registry_events.json", reglogs)
    registry_rows = []
    for log in reglogs:
        block = int(log["blockNumber"], 16)
        registry_rows.append({"block": block, "datetime_utc": iso(r.timestamp(block)),
                              "key": bytes.fromhex(log["topics"][1][2:]).decode().rstrip("\0"),
                              "value": decode(["int256"], bytes.fromhex(log["data"][2:]))[0],
                              "tx_hash": log["transactionHash"]})
    write_csv("sky_rate_mechanism_registry_changes.csv", registry_rows)
    keeper = [x for x in rows if x["direct_keeper_submission"]]
    current_cfg_period = [x for x in recent if x["hours_since_previous_set"] is not None]
    if any(x["hours_since_previous_set"] < cfg["tau"] / 3600 for x in current_cfg_period):
        raise AssertionError("Observed recent update inside current cooldown")
    if any(abs(x["supply_change_bps"]) > cfg["strCfg"][2] or abs(x["borrow_change_bps"]) > cfg["dutyCfg"][2]
           for x in current_cfg_period):
        raise AssertionError("Observed recent rate step exceeded configured limit")
    summary = {"snapshot": evidence["snapshot"], "current": current, "configuration": cfg,
               "set_events_since_original_year_start": len(rows), "set_events_last_30d": len(recent),
               "direct_keeper_submissions": len(keeper), "first_direct_keeper_submission": keeper[0] if keeper else None,
               "last_update": rows[-1], "previous_update": rows[-2],
               "recent_min_interval_hours": min(x["hours_since_previous_set"] for x in current_cfg_period),
               "recent_max_interval_hours": max(x["hours_since_previous_set"] for x in current_cfg_period),
               "registry_submission_switch_changes": [x for x in registry_rows if x["key"] == "STUSDS_KEEPER_ENABLED"],
               "scope": "Executed rates, permissions and bounds are independently reproduced; off-chain rate-selection formula is not public."}
    dump("sky_rate_mechanism_summary.json", summary, OUT)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
