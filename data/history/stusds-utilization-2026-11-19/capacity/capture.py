"""Exact recent stUSDS capacity milestones and their cash-flow attribution.

Read-only local Ethereum archive. All outputs remain beside this script.
The old every-block ledger is reused unchanged and extended to the shared anchor.
Run from the repository root with .venv/bin/python <this-file>.
"""
import csv
import gzip
import importlib.util
import json
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, getcontext
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import numpy as np
from eth_abi import decode
from eth_utils import keccak
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts import backtest_episodes as old
from scripts.sky_collect import C, ILK, rpow
from scripts.sky_founder_loan import read_headers

getcontext().prec = 100
WAD, RAY, RAD = 10**18, 10**27, 10**45
SNAP = json.loads((HERE.parent / "snapshot.json").read_text())
END = SNAP["block"]
START = int(datetime(2026, 10, 25, tzinfo=timezone.utc).timestamp())
PRIOR = ROOT / "data/history/stusds-shortages-2026-11-19/capacity"


def save(name, data):
    (HERE / name).write_text(json.dumps(data, indent=2, default=str) + "\n")


def savecsv(name, rows):
    with (HERE / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows(rows)


def utc(t):
    return datetime.fromtimestamp(int(t), timezone.utc).isoformat()


def load_panel():
    spec = importlib.util.spec_from_file_location("prior_capacity", PRIOR / "capture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    panel = module.load_panel()
    getcontext().prec = 100
    path = HERE / "incremental_states.csv.gz"
    if path.exists():
        with gzip.open(path, "rt") as f:
            rows = [tuple(int(r[k]) for k in ["block", "timestamp", "withdrawable_wei", "max_redeem_shares_wei", "chi_ray"])
                    for r in csv.DictReader(f)]
    else:
        batches = [list(range(a, min(a + 300, END + 1))) for a in range(panel["last_block"] + 1, END + 1, 300)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = [r for batch in pool.map(old.fetch, batches) for r in batch]
        with gzip.open(path, "wt") as f:
            f.write("block,timestamp,withdrawable_wei,max_redeem_shares_wei,chi_ray\n")
            f.writelines(",".join(map(str, r)) + "\n" for r in rows)
    assert [r[0] for r in rows] == list(range(panel["last_block"] + 1, END + 1))
    panel["timestamps"] = np.r_[panel["timestamps"], np.array([r[1] for r in rows], dtype=np.uint32)]
    for key, col in [("cap", 2), ("redeem", 3), ("chi", 4)]:
        for suffix, shift in [("lo", 0), ("hi", 64)]:
            extra = np.array([(r[col] >> shift) & ((1 << 64) - 1) for r in rows], dtype=np.uint64)
            panel[key + "_" + suffix] = np.r_[panel[key + "_" + suffix], extra]
    panel["last_block"] = END
    assert int(panel["timestamps"][-1]) == SNAP["timestamp"]
    return panel


def cap_at(panel, block):
    i = block - panel["first_block"]
    value = (int(panel["cap_hi"][i]) << 64) + int(panel["cap_lo"][i])
    return dict(block=block, utc=utc(panel["timestamps"][i]), timestamp=int(panel["timestamps"][i]),
                capacity_wei=str(value), capacity_usds=str(D(value) / WAD))


def block_at(panel, t):
    return panel["first_block"] + int(np.searchsorted(panel["timestamps"], t, side="right")) - 1


def episodes(panel, threshold):
    first_index = int(np.searchsorted(panel["timestamps"], START))
    hi, lo = threshold * WAD >> 64, threshold * WAD & ((1 << 64) - 1)
    high, low = panel["cap_hi"][first_index:], panel["cap_lo"][first_index:]
    mask = ((high == 0) & (low == 0)) if threshold == 0 else ((high < hi) | ((high == hi) & (low < lo)))
    edge = np.diff(np.r_[False, mask, False].astype(np.int8))
    starts = np.flatnonzero(edge == 1) + first_index
    lasts = np.flatnonzero(edge == -1) - 1 + first_index
    rows = []
    for a, z in zip(starts, lasts):
        a, z = int(a) + panel["first_block"], int(z) + panel["first_block"]
        nxt = z + 1 if z < END else None
        opening, closing = cap_at(panel, a), cap_at(panel, z)
        recovery = cap_at(panel, nxt) if nxt else None
        rows.append(dict(condition="exact_zero" if threshold == 0 else "strictly_below_" + str(threshold),
            first_block=a, first_utc=opening["utc"], first_capacity_usds=opening["capacity_usds"],
            last_block=z, last_utc=closing["utc"], next_sufficient_block=nxt,
            next_sufficient_utc=recovery["utc"] if recovery else None,
            next_sufficient_capacity_usds=recovery["capacity_usds"] if recovery else None,
            observed_span_hours=D(closing["timestamp"] - opening["timestamp"]) / 3600,
            right_censored=nxt is None, blocks=z-a+1))
    savecsv("episodes_" + ("zero" if threshold == 0 else "lt" + str(threshold)) + ".csv", rows)
    return rows


EVENTS = {
    "Deposit(address,address,uint256,uint256)": ("Deposit", C["STUSDS"], ["uint256", "uint256"]),
    "Withdraw(address,address,address,uint256,uint256)": ("Withdraw", C["STUSDS"], ["uint256", "uint256"]),
    "Draw(address,uint256,address,uint256)": ("Draw", C["LOCKSTAKE_ENGINE"], ["address", "uint256"]),
    "Wipe(address,uint256,uint256)": ("Wipe", C["LOCKSTAKE_ENGINE"], ["uint256"]),
}
TOPICS = {"0x" + keccak(text=s).hex(): (name, addr, types) for s, (name, addr, types) in EVENTS.items()}


def flows(panel):
    path = HERE / "cashflow_logs.json.gz"
    first = block_at(panel, START - 1) + 1
    if path.exists():
        with gzip.open(path, "rt") as f:
            raw = json.load(f)
    else:
        jobs = []
        for address in (C["STUSDS"], C["LOCKSTAKE_ENGINE"]):
            topics = [t for t, (_, a, _) in TOPICS.items() if a == address]
            for b in range(first, END + 1, 40000):
                jobs.append(dict(address=address, fromBlock=hex(b), toBlock=hex(min(END, b + 39999)), topics=[topics]))
        def fetch(q):
            value = ResearchRpc(timeout=120).req("eth_getLogs", [q])
            assert value is not None
            return value
        with ThreadPoolExecutor(max_workers=4) as pool:
            logs = [r for group in pool.map(fetch, jobs) for r in group]
        raw = dict(queries=jobs, logs=logs)
        with gzip.open(path, "wt") as f:
            json.dump(raw, f, separators=(",", ":"))
    rows = []
    for log in raw["logs"]:
        assert not log.get("removed")
        name, addr, types = TOPICS[log["topics"][0]]
        values = decode(types, bytes.fromhex(log["data"][2:]))
        block = int(log["blockNumber"], 16)
        timestamp = int(panel["timestamps"][block-panel["first_block"]])
        amount = values[1] if name == "Draw" else values[0]
        rows.append(dict(block=block, utc=utc(timestamp), day=utc(timestamp)[:10], event=name,
            amount_usds=str(D(amount) / WAD), amount_raw=str(amount), transaction=log["transactionHash"],
            log_index=int(log["logIndex"], 16), actor="0x" + log["topics"][1][-40:],
            share_amount_raw=str(values[1]) if name in {"Deposit", "Withdraw"} else ""))
    rows.sort(key=lambda r: (r["block"], r["log_index"]))
    assert len(rows) == len({(r["transaction"], r["log_index"]) for r in rows})
    savecsv("cashflows.csv", rows)
    return rows


def detailed_states(blocks, panel):
    path = HERE / "milestone_rpc_states.json.gz"
    if path.exists():
        with gzip.open(path, "rt") as f:
            saved = json.load(f)
        assert set(map(int, saved["states"])) == set(blocks)
        return {int(k): v for k, v in saved["states"].items()}
    rpc = ResearchRpc(timeout=100)
    headers = read_headers(rpc, blocks)
    assert headers[END]["hash"] == SNAP["block_hash"]
    spec = [
        ("supply", C["STUSDS"], "totalSupply()", [], ["uint256"]),
        ("chi", C["STUSDS"], "convertToAssets(uint256)", [RAY], ["uint256"]),
        ("str", C["STUSDS"], "str()", [], ["uint256"]),
        ("stored_chi", C["STUSDS"], "chi()", [], ["uint256"]),
        ("rho", C["STUSDS"], "rho()", [], ["uint256"]),
        ("vat", C["MCD_VAT"], "ilks(bytes32)", [ILK], ["uint256"]*5),
        ("jug", C["MCD_JUG"], "ilks(bytes32)", [ILK], ["uint256"]*2),
        ("base", C["MCD_JUG"], "base()", [], ["uint256"]),
        ("due", C["LOCKSTAKE_CLIP"], "Due()", [], ["uint256"]),
    ]
    ordered = sorted(set(blocks))
    queries = [("eth_call", [{"to": addr, "data": calldata(sig, args)}, hex(b)])
               for b in ordered for _, addr, sig, args, _ in spec]
    raw = []
    for start in range(0, len(queries), 400):
        raw += rpc.batch(queries[start:start+400])
    rows = {}
    for j, b in enumerate(ordered):
        x = dict(header=headers[b], capacity=cap_at(panel, b))
        for i, (label, addr, sig, args, types) in enumerate(spec):
            v = decode(types, bytes.fromhex(raw[j*len(spec)+i][2:]))
            x[label] = list(v) if len(v) > 1 else v[0]
        art, stored_rate = x["vat"][:2]
        duty, rho = x["jug"]
        rate = rpow(duty+x["base"], headers[b]["timestamp"]-rho) * stored_rate // RAY
        x.update(accrued_rate=rate, assets_rad=x["supply"]*x["chi"], debt_rad=art*rate)
        x["signed_gap_rad"] = x["assets_rad"] - x["debt_rad"] - x["due"]
        assert max(0, x["signed_gap_rad"]) // RAY == int(x["capacity"]["capacity_wei"])
        rows[b] = x
    with gzip.open(path, "wt") as f:
        json.dump(dict(calls=[dict(label=k, address=a, function=s, args=["0x"+v.hex() if isinstance(v, bytes) else v for v in args], output_types=types)
                             for k,a,s,args,types in spec], states=rows), f, separators=(",", ":"))
    return rows


def attribution(label, a, z, states, cash):
    before, after = states[a], states[z]
    selected = [r for r in cash if a < r["block"] <= z]
    sums = {e: sum(D(r["amount_usds"]) for r in selected if r["event"] == e) for e in ["Deposit", "Withdraw", "Draw", "Wipe"]}
    supply_cash = sums["Deposit"] - sums["Withdraw"]
    borrower_cash = sums["Draw"] - sums["Wipe"]
    supply_growth = D(after["assets_rad"]-before["assets_rad"]) / RAD - supply_cash
    debt_growth = D(after["debt_rad"]-before["debt_rad"]) / RAD - borrower_cash
    due_change = D(after["due"]-before["due"]) / RAD
    gap_change = D(after["signed_gap_rad"]-before["signed_gap_rad"]) / RAD
    residual = gap_change - (supply_cash - borrower_cash + supply_growth - debt_growth - due_change)
    assert abs(residual) < D("1e-40")
    return dict(label=label, from_block=a, to_block=z, from_utc=before["capacity"]["utc"], to_utc=after["capacity"]["utc"],
        before_capacity_usds=before["capacity"]["capacity_usds"], after_capacity_usds=after["capacity"]["capacity_usds"],
        signed_gap_before_usds=D(before["signed_gap_rad"])/RAD, signed_gap_after_usds=D(after["signed_gap_rad"])/RAD,
        deposits_usds=sums["Deposit"], withdrawals_usds=sums["Withdraw"], draws_usds=sums["Draw"], repayments_usds=sums["Wipe"],
        net_supplier_cash_usds=supply_cash, net_borrower_cash_usds=borrower_cash,
        noncash_supplier_asset_growth_usds=supply_growth, noncash_borrower_debt_growth_usds=debt_growth,
        auction_due_change_usds=due_change, signed_gap_change_usds=gap_change, identity_residual_usds=residual,
        cashflow_events=len(selected), transactions="|".join(dict.fromkeys(r["transaction"] for r in selected)),
        unchanged_share_supply=before["supply"]==after["supply"], unchanged_normalized_borrow=before["vat"][0]==after["vat"][0])


def main():
    panel = load_panel()
    groups = {th: episodes(panel, th) for th in (0, 100000, 1000000)}
    cash = flows(panel)
    recovery_first = groups[1000000][0]["next_sufficient_block"]
    recovery_end = groups[1000000][1]["first_block"]
    lo, hi = recovery_first-panel["first_block"], recovery_end-panel["first_block"]
    high, low = panel["cap_hi"][lo:hi], panel["cap_lo"][lo:hi]
    candidates = np.flatnonzero(high == high.max())
    peak_index = lo + int(candidates[np.argmax(low[candidates])])
    peak_block = panel["first_block"] + peak_index
    assert peak_block == 26327523
    milestones = {
        "October first below 100k": 26308965,
        "October first exact zero": 26309610,
        "October recovery above 1m": groups[1000000][0]["next_sufficient_block"],
        "November recovery peak": peak_block,
        "November first below 100k": 26386717,
        "November first exact zero": 26387469,
        "November 12 recovery above 1m": groups[1000000][1]["next_sufficient_block"],
        "November 13 near-million reopening": 26403323,
        "Ongoing below-100k episode starts": 26403326,
        "First zero within ongoing low episode": 26404126,
        "Latest brief positive reopening": 26447843,
        "Latest zero episode starts": 26447844,
        "Shared finalized snapshot": END,
    }
    for name, zero, start in [("October", 26309610, 26308965), ("November 10", 26387469, 26386717), ("November 13", 26404126, 26403326)]:
        withdrawals = [r for r in cash if start <= r["block"] <= zero and r["event"] == "Withdraw"]
        if withdrawals:
            milestones[name + " last redemption before first zero"] = withdrawals[-1]["block"]
    daily = []
    date = datetime(2026, 10, 25, tzinfo=timezone.utc)
    while int(date.timestamp()) <= SNAP["timestamp"]:
        start_ts = int(date.timestamp())
        end_ts = min(start_ts+86400-1, SNAP["timestamp"])
        daily.append((date.date().isoformat(), block_at(panel, start_ts-1), block_at(panel, end_ts)))
        date += timedelta(days=1)
    blocks = {END}
    for b in milestones.values():
        blocks.update([b-1,b])
    for _,a,b in daily:
        blocks.update([a,b])
    states = detailed_states(blocks, panel)
    rows = [attribution(label, b-1,b,states,cash) for label,b in milestones.items()]
    savecsv("milestone_attribution.csv", rows)
    day_rows = [attribution(day,a,b,states,cash) for day,a,b in daily]
    savecsv("daily_attribution.csv", day_rows)
    spans = [attribution(name, start-1, zero,states,cash) for name,start,zero in [
        ("October low-capacity start through first zero",26308965,26309610),
        ("November 10 low-capacity start through first zero",26386717,26387469),
        ("November 13 low-capacity start through first zero",26403326,26404126)]]
    savecsv("depletion_intervals.csv", spans)
    savecsv("milestone_capacity.csv", [dict(label=label,**cap_at(panel,b)) for label,b in milestones.items()])
    current = groups[100000][-1]
    assert current["first_block"] == 26403326 and current["right_censored"]
    assert int(cap_at(panel,END)["capacity_wei"]) == 0
    summary = dict(snapshot=SNAP, current_under100k_episode=current, current_zero_episode=groups[0][-1],
        recovery_peak=cap_at(panel, peak_block),
        recovery_above1m=dict(first_block=recovery_first, first_utc=cap_at(panel,recovery_first)["utc"],
            last_block=recovery_end-1, last_utc=cap_at(panel,recovery_end-1)["utc"],
            next_below1m_block=recovery_end, next_below1m_utc=cap_at(panel,recovery_end)["utc"]),
        milestones=[dict(label=label,**cap_at(panel,b)) for label,b in milestones.items()],
        daily_selected=[r for r in day_rows if r["label"] in ["2026-10-30","2026-10-31","2026-11-01","2026-11-02","2026-11-10"]],
        threshold_attribution=rows, depletion_intervals=spans,
        validation=dict(detailed_states=len(states), all_capacity_views_reconcile_to_accrued_assets_minus_debt_due=True,
            all_cash_flow_identities_reconcile=True, new_every_block_states=END-26446481,
            fixed_anchor_hash_verified=True),
        interpretation="Capacity is a block-end primary redemption limit. Brief positive intervals and intrablock openings are distinct from sustained liquidity. Cash sums use USDS assets, not share counts. Noncash changes include interest accrual and integer rounding.")
    save("summary.json",summary)
    for r in rows:
        if "zero" in r["label"].lower() or "below" in r["label"].lower() or "redemption" in r["label"]:
            print(r["label"],r["to_utc"],r["before_capacity_usds"],"->",r["after_capacity_usds"],
                  "withdraw",r["withdrawals_usds"],"draw",r["draws_usds"],"events",r["cashflow_events"],flush=True)


if __name__ == "__main__":
    main()
