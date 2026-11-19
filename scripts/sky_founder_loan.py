"""Reconstruct one public Safe's SKY-backed loans using read-only Ethereum archive data."""
import csv
import json
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata

getcontext().prec = 80
DIR = ROOT / "data/history/founder-loan-2026-11-19"
OUT = DIR / "ledger"
C = json.loads((ROOT / "data/raw/sky_chainlog.json").read_text())
SNAP = json.loads((DIR / "snapshot.json").read_text())
OWNER = SNAP["owner"]
BLOCK = SNAP["block"]
ENGINE = C["LOCKSTAKE_ENGINE"]
FIRST_CODE = 22370185
ILK = b"LSEV2-SKY-A".ljust(32, b"\0")
RAD = 10**45
WAD = 10**18
RAY = 10**27
EVENTS = {
    "Open(address,uint256,address)": ("Open", ["address"]),
    "Lock(address,uint256,uint256,uint16)": ("Lock", ["uint256", "uint16"]),
    "Free(address,uint256,address,uint256,uint256)": ("Free", ["address", "uint256", "uint256"]),
    "FreeNoFee(address,uint256,address,uint256)": ("FreeNoFee", ["address", "uint256"]),
    "Draw(address,uint256,address,uint256)": ("Draw", ["address", "uint256"]),
    "Wipe(address,uint256,uint256)": ("Wipe", ["uint256"]),
}
BY_TOPIC = {"0x"+keccak(text=sig).hex(): v for sig, v in EVENTS.items()}


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=2) + "\n")


def csv_save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)


def read_headers(rpc, blocks):
    result = {}
    ordered = sorted(set(blocks))
    for i in range(0, len(ordered), 150):
        group = ordered[i:i+150]
        values = rpc.batch([("eth_getBlockByNumber", [hex(b), False]) for b in group])
        for b, h in zip(group, values):
            assert h and int(h["number"], 16) == b
            result[b] = {"block": b, "hash": h["hash"], "timestamp": int(h["timestamp"], 16)}
    return result


def events(refresh=False):
    OUT.mkdir(parents=True, exist_ok=True)
    rpc = ResearchRpc(timeout=120)
    rpc.verify_chain()
    assert rpc.req("eth_getCode", [ENGINE, hex(FIRST_CODE-1)]) == "0x"
    assert len(rpc.req("eth_getCode", [ENGINE, hex(FIRST_CODE)])) > 20
    path = OUT / "owner_logs.json"
    if refresh or not path.exists():
        step = 80000
        spans = [(lo, min(lo+step-1, BLOCK)) for lo in range(FIRST_CODE, BLOCK+1, step)]
        def run(span):
            f = {"address": ENGINE, "fromBlock": hex(span[0]), "toBlock": hex(span[1]),
                 "topics": [list(BY_TOPIC), "0x"+OWNER[2:].rjust(64, "0")]}
            v = ResearchRpc(timeout=160).req("eth_getLogs", [f])
            if v is None:
                raise ValueError(f"Missing logs for {span}")
            return v
        with ThreadPoolExecutor(max_workers=6) as pool:
            chunks = list(pool.map(run, spans))
        logs = [log for part in chunks for log in part]
        save(path.name, {"snapshot": SNAP, "first_code": FIRST_CODE, "engine": ENGINE,
                         "owner": OWNER, "event_signatures": list(EVENTS), "spans": spans, "logs": logs})
    raw = json.loads(path.read_text())
    assert raw["snapshot"]["hash"] == SNAP["hash"]
    logs = sorted(raw["logs"], key=lambda l: (int(l["blockNumber"], 16), int(l["logIndex"], 16)))
    assert len(logs) == len({(l["transactionHash"], l["logIndex"]) for l in logs})
    headers = read_headers(rpc, [int(l["blockNumber"], 16) for l in logs] + [BLOCK])
    assert headers[BLOCK]["hash"] == SNAP["hash"]
    rows = []
    for l in logs:
        b = int(l["blockNumber"], 16)
        assert l["blockHash"] == headers[b]["hash"] and not l.get("removed")
        assert "0x"+l["topics"][1][-40:] == OWNER
        name, types = BY_TOPIC[l["topics"][0]]
        values = decode(types, bytes.fromhex(l["data"][2:]))
        idx = int(l["topics"][2], 16)
        row = {"block": b, "utc": utc(headers[b]["timestamp"]), "transaction": l["transactionHash"],
               "log_index": int(l["logIndex"], 16), "urn_index": idx, "event": name,
               "amount_raw": "", "amount": "", "token": "", "recipient_or_urn": ""}
        if name == "Open":
            row["recipient_or_urn"] = values[0]
        else:
            amount = values[1] if name in {"Free", "FreeNoFee", "Draw"} else values[0]
            row.update(amount_raw=str(amount), amount=str(Decimal(amount)/WAD),
                       token="USDS" if name in {"Draw", "Wipe"} else "SKY")
            if name in {"Free", "FreeNoFee", "Draw"}:
                row["recipient_or_urn"] = values[0]
        rows.append(row)
    csv_save("owner_events.csv", rows)
    verify_cash_transfers(rpc, rows)
    return rows



def verify_cash_transfers(rpc, entries):
    """Match each fresh modern draw to the USDS mint received in its receipt."""
    draws = defaultdict(list)
    for row in entries:
        if row["event"] == "Draw" and row["recipient_or_urn"] != C["LOCKSTAKE_MIGRATOR"].lower():
            assert row["recipient_or_urn"] == OWNER
            draws[row["transaction"]].append(row)
    receipts = rpc.batch([("eth_getTransactionReceipt", [tx]) for tx in draws])
    transfer_topic = "0x" + keccak(text="Transfer(address,address,uint256)").hex()
    matched = []
    for (tx, rows), receipt in zip(draws.items(), receipts):
        assert receipt["transactionHash"] == tx and int(receipt["status"], 16) == 1
        transfers = [log for log in receipt["logs"] if log["address"] == C["USDS"].lower()
                     and log["topics"][0] == transfer_topic and int(log["topics"][1], 16) == 0
                     and log["topics"][2][-40:] == OWNER[2:]]
        assert len(rows) == len(transfers)
        for row, log in zip(rows, transfers):
            assert int(log["data"], 16) == int(row["amount_raw"])
            assert int(log["blockNumber"], 16) == row["block"]
            assert int(log["logIndex"], 16) < row["log_index"]
            matched.append({"block":row["block"], "transaction":tx, "urn_index":row["urn_index"],
                            "draw_log_index":row["log_index"], "mint_log":log})
    save("modern_cash_transfers.json", {"token":C["USDS"], "recipient":OWNER,
         "transaction_count":len(draws), "draw_events":len(matched), "matches":matched})


def date_blocks(rpc, timestamps):
    """Last block at or before each UTC timestamp, checked against its next header."""
    targets = sorted(set(timestamps))
    ends = read_headers(rpc, [FIRST_CODE, BLOCK])
    cache = dict(ends)
    t0, t1 = ends[FIRST_CODE]["timestamp"], ends[BLOCK]["timestamp"]
    assert all(t0 <= t <= t1 for t in targets)
    pending = {t: [FIRST_CODE, BLOCK-1,
                   min(BLOCK-1, FIRST_CODE+(BLOCK-FIRST_CODE)*(t-t0)//(t1-t0))]
               for t in targets if t < t1}
    found = {t1: BLOCK} if t1 in targets else {}
    while pending:
        needed = {b for _, _, guess in pending.values() for b in (guess, guess+1)} - set(cache)
        cache.update(read_headers(rpc, needed))
        for t, (lo, hi, guess) in list(pending.items()):
            ts = cache[guess]["timestamp"]
            if ts <= t < cache[guess+1]["timestamp"]:
                found[t] = guess
                del pending[t]
            elif ts > t:
                hi = guess-1
                pending[t] = [lo, hi, max(lo, min(hi, guess+(t-ts)//12))]
            else:
                lo = guess+1
                pending[t] = [lo, hi, min(hi, max(lo, guess+(t-ts)//12))]
    return found


def state_rows(blocks, urns):
    """The same Jug.drip as the Engine uses on draw, simulated with eth_call at each block."""
    rpc = ResearchRpc(timeout=100)
    header = read_headers(rpc, blocks)
    specification = [(C["MCD_VAT"], "ilks(bytes32)", [ILK], ["uint256"]*5),
                     (C["MCD_JUG"], "drip(bytes32)", [ILK], ["uint256"])]
    specification += [(C["MCD_VAT"], "urns(bytes32,address)", [ILK, a], ["uint256"]*2) for a in urns]
    data = [(addr, calldata(sig, args), types) for addr, sig, args, types in specification]
    values = []
    ordered = sorted(set(blocks))
    for start in range(0, len(ordered), 25):
        group = ordered[start:start+25]
        calls = [("eth_call", [{"to": addr, "data": cd}, hex(b)]) for b in group for addr, cd, _ in data]
        raw = rpc.batch(calls)
        assert None not in raw
        for j, b in enumerate(group):
            chunk = raw[len(data)*j:len(data)*(j+1)]
            decoded = [decode(types, bytes.fromhex(x[2:])) for x, (_, _, types) in zip(chunk, data)]
            total_art, stored_rate, _, _, _ = decoded[0]
            rate = decoded[1][0]
            cells = decoded[2:]
            owner_art = sum(v[1] for v in cells)
            assert owner_art <= total_art and rate >= stored_rate
            owner_debt = Decimal(owner_art*rate)/RAD
            total_debt = Decimal(total_art*rate)/RAD
            h = header[b]
            row = {"block": b, "utc": utc(h["timestamp"]), "block_hash": h["hash"],
                   "debt_usds": str(owner_debt), "market_debt_usds": str(total_debt),
                   "other_debt_usds": str(total_debt-owner_debt),
                   "collateral_sky": str(Decimal(sum(v[0] for v in cells))/WAD),
                   "owner_art_raw": str(owner_art), "market_art_raw": str(total_art),
                   "accrued_rate_ray": str(rate), "stored_rate_ray": str(stored_rate)}
            for idx, (ink, art) in enumerate(cells):
                row[f"urn_{idx}_ink_raw"] = str(ink)
                row[f"urn_{idx}_art_raw"] = str(art)
            values.append(row)
    return {r["block"]: r for r in values}


def latest_urns(rpc):
    count = rpc.call(ENGINE, "ownerUrnsCount(address)", [OWNER], block=BLOCK)
    urns = rpc.call_many([(ENGINE, "ownerUrns(address,uint256)", [OWNER,i], ["address"])
                          for i in range(count)], block=BLOCK)
    owners = rpc.call_many([(ENGINE, "urnOwners(address)", [u], ["address"]) for u in urns], block=BLOCK)
    assert len(set(urns)) == count and all(v == OWNER for v in owners)
    return urns


def timeline(entries):
    rpc = ResearchRpc(timeout=100)
    urns = latest_urns(rpc)
    openings = [r for r in entries if r["event"] == "Open"]
    assert {r["urn_index"]:r["recipient_or_urn"] for r in openings} == dict(enumerate(urns))
    start = min(r["block"] for r in openings)-1
    hstart = read_headers(rpc,[start])[start]
    end_day = SNAP["timestamp"]//86400*86400
    targets = list(range((hstart["timestamp"]//86400+1)*86400-1, end_day, 86400))
    targets += [SNAP["timestamp"]]
    days = date_blocks(rpc, targets)
    money = [r for r in entries if r["event"] in {"Draw","Wipe"} and int(r["amount_raw"])>0]
    money_blocks = sorted({r["block"] for r in money})
    blocks = {start, BLOCK, *days.values(), *money_blocks, *(n-1 for n in money_blocks)}
    states = state_rows(blocks,urns)
    assert states[start]["owner_art_raw"] == "0" and states[BLOCK]["block_hash"] == SNAP["hash"]
    by_block = defaultdict(list)
    for r in money:
        by_block[r["block"]].append(r)
    migration = C["LOCKSTAKE_MIGRATOR"].lower()
    last_art = 0
    by_month = defaultdict(lambda: {"positive_draws": 0, "positive_wipes": 0, "fresh_draw_usds": Decimal(0),
        "migration_draw_usds": Decimal(0), "repayment_usds": Decimal(0)})
    cum_fresh = cum_carried = cum_repaid = Decimal(0)
    daily_blocks = set(days.values())
    series, bridges = [], []
    for b, r in states.items():
        if b in by_block:
            prior = states[b-1]
            assert int(prior["owner_art_raw"]) == last_art
            # All principal changes are at observed cash events. Allow integer rounding of debt shares.
            rate = int(r["accrued_rate_ray"])
            cash = sum((1 if e["event"]=="Draw" else -1)*int(e["amount_raw"]) for e in by_block[b])
            normalized_delta = int(r["owner_art_raw"]) - last_art
            assert abs(normalized_delta*rate-cash*RAY) <= (len(by_block[b])+1)*rate
            for e in by_block[b]:
                month = e["utc"][:7]; m = by_month[month]
                n = Decimal(e["amount"])
                if e["event"] == "Draw":
                    m["positive_draws"] += 1
                    if e["recipient_or_urn"].lower() == migration:
                        cum_carried += n; m["migration_draw_usds"] += n
                    else:
                        cum_fresh += n; m["fresh_draw_usds"] += n
                else:
                    cum_repaid += n; m["positive_wipes"] += 1; m["repayment_usds"] += n
            bridges.append({"block":b, "utc": r["utc"], "cash_events": len(by_block[b]),
                            "owner_debt_before_usds":prior["debt_usds"], "owner_debt_after_usds":r["debt_usds"],
                            "market_debt_before_usds":prior["market_debt_usds"], "market_debt_after_usds":r["market_debt_usds"],
                            "net_draw_usds":str(Decimal(cash)/WAD)})
            last_art = int(r["owner_art_raw"])
        assert int(r["owner_art_raw"]) == last_art, ("unexplained normalized debt change",b)
        if b in daily_blocks or b in by_block or b==start:
            principal = cum_carried+cum_fresh-cum_repaid
            series.append({"block":b,"utc":r["utc"],"day_end_or_snapshot":b in daily_blocks,
                           "debt_usds":r["debt_usds"],"market_debt_usds":r["market_debt_usds"],
                           "other_debt_usds":r["other_debt_usds"],"collateral_sky":r["collateral_sky"],
                           "cumulative_migration_draw_usds":str(cum_carried),"cumulative_fresh_draw_usds":str(cum_fresh),
                           "cumulative_repayments_usds":str(cum_repaid),"net_draw_including_carry_usds":str(principal),
                           "net_interest_since_migration_usds":str(Decimal(r["debt_usds"])-principal)})
    csv_save("block_states.csv",list(states.values()))
    csv_save("debt_history.csv",series)
    csv_save("event_block_changes.csv",bridges)
    csv_save("cash_by_month.csv",[dict(month=k,**v) for k,v in sorted(by_month.items())])
    current = series[-1]
    aggregate = {"snapshot": SNAP, "owner":OWNER, "urns":urns, "engine":ENGINE, "vat":C["MCD_VAT"],"jug":C["MCD_JUG"],
                 "ilk":"LSEV2-SKY-A", "migrator":migration,"sample_count":len(states),"daily_samples":len(days),
                 "positive_draw_events":sum(r["event"]=="Draw" for r in money),
                 "positive_repayment_events":sum(r["event"]=="Wipe" for r in money),
                 "migration_draw_events":sum(r["event"]=="Draw" and r["recipient_or_urn"].lower()==migration for r in money),
                 "last_cash_event":money[-1],"current":current,
                 "owner_fraction_of_market":str(Decimal(current["debt_usds"])/Decimal(current["market_debt_usds"])),
                 "owner_debt_by_vault":[{"index":i,"urn":u,"debt_usds":str(Decimal(int(states[BLOCK][f"urn_{i}_art_raw"])*int(states[BLOCK]["accrued_rate_ray"]))/RAD)}
                                         for i,u in enumerate(urns)],
                 "normalized_debt_reconciled_at_all_observations":True, "event_debt_changes_reconciled_with_rounding":True}
    save("summary.json",aggregate)
    return aggregate


if __name__ == "__main__":
    entries = events("--refresh" in sys.argv)
    summary = timeline(entries)
    print(f"{summary['positive_draw_events']} draw events including {summary['migration_draw_events']} refinance draws. "
          f"{summary['daily_samples']} daily observations through {SNAP['utc']}.", flush=True)
