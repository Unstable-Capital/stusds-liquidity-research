"""Reconcile changes in stUSDS withdrawal capacity from loan and vault events."""
from collections import Counter
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, getcontext
import gzip
import json
from pathlib import Path
import sys

from eth_abi import decode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.sky_collect import C, ILK, MORPHO, RAD, RAY, WAD, YEAR, logs, rpow, topic

getcontext().prec = 80
DATA = ROOT / "data/history/stusds-utilization-2026-11-19"
SNAP = json.loads((DATA / "snapshot.json").read_text())
ZERO = Decimal(0)
FOUNDER = "0xf65475e74c1ed6d004d5240b06e3088724dfda5d"
VAULT_EVENTS = {
    "Deposit(address,address,uint256,uint256)": ("Deposit", ["uint256", "uint256"], 0),
    "Withdraw(address,address,address,uint256,uint256)": ("Withdraw", ["uint256", "uint256"], 0),
    "Drip(uint256,uint256)": ("Drip", ["uint256", "uint256"], 1),
    "Cut(uint256,uint256,uint256)": ("Cut", ["uint256"] * 3, 0),
}
LOAN_EVENTS = {
    "Draw(address,uint256,address,uint256)": ("Draw", ["address", "uint256"], 1),
    "Wipe(address,uint256,uint256)": ("Wipe", ["uint256"], 0),
    "OnKick(address,uint256)": ("OnKick", ["uint256"], 0),
}


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def write_csv(name, rows):
    with (DATA / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def load_events(rpc, start, end):
    raw = []
    rows = []
    for address, specs in [(C["STUSDS"], VAULT_EVENTS), (C["LOCKSTAKE_ENGINE"], LOAN_EVENTS)]:
        definitions = {topic(sig): item for sig, item in specs.items()}
        result = logs(rpc, address, start + 1, end, [list(definitions)])
        raw.extend(result)
        for ev in result:
            kind, types, index = definitions[ev["topics"][0]]
            assert ev["address"] == address.lower() and not ev["removed"]
            values = decode(types, bytes.fromhex(ev["data"][2:]))
            owner_index = {"Deposit": 2, "Withdraw": 3, "Draw": 1, "Wipe": 1}.get(kind)
            owner = "0x" + ev["topics"][owner_index][-40:] if owner_index else ""
            rows.append(dict(block=int(ev["blockNumber"], 16), timestamp=int(ev["blockTimestamp"], 16),
                             tx=ev["transactionHash"], log_index=int(ev["logIndex"], 16), kind=kind,
                             amount=Decimal(values[index]) / WAD, owner=owner))
    assert len(rows) == len({(e["tx"], e["log_index"]) for e in rows})
    payload = dict(start_exclusive=start, end_inclusive=end, contracts=[C["STUSDS"], C["LOCKSTAKE_ENGINE"]],
                   signatures=list(VAULT_EVENTS) + list(LOAN_EVENTS), logs=raw)
    (DATA / "events.json.gz").write_bytes(gzip.compress(json.dumps(payload, separators=(",",":")).encode(), mtime=0))
    return rows


def read_state(rpc, block):
    queries = [
        (C["STUSDS"], "totalAssets()", [], ["uint256"]),
        (C["STUSDS"], "totalSupply()", [], ["uint256"]),
        (C["STUSDS"], "chi()", [], ["uint256"]),
        (C["STUSDS"], "str()", [], ["uint256"]),
        (C["STUSDS"], "rho()", [], ["uint256"]),
        (C["MCD_VAT"], "ilks(bytes32)", [ILK], ["uint256"]*5),
        (C["MCD_JUG"], "drip(bytes32)", [ILK], ["uint256"]),
        (C["MCD_JUG"], "ilks(bytes32)", [ILK], ["uint256"]*2),
        (C["MCD_JUG"], "base()", [], ["uint256"]),
        (C["LOCKSTAKE_CLIP"], "Due()", [], ["uint256"]),
        (C["LOCKSTAKE_CLIP"], "kicks()", [], ["uint256"]),
        (C["USDS"], "balanceOf(address)", [C["STUSDS"]], ["uint256"]),
        (C["STUSDS"], "balanceOf(address)", [MORPHO], ["uint256"]),
        (C["STUSDS"], "maxWithdraw(address)", [MORPHO], ["uint256"]),
    ]
    header = rpc.req("eth_getBlockByNumber", [hex(block), False])
    timestamp = int(header["timestamp"], 16)
    values = rpc.call_many(queries, block=block)
    assert None not in values
    assets_wad, shares, chi, supply_rate, rho, vat, rate, jug, base, due, kicks, cash, holder, holder_limit = values
    asset_rad = shares * (rpow(supply_rate, timestamp - rho) * chi // RAY)
    debt_rad = vat[0] * rate
    signed_gap = asset_rad - debt_rad - due
    free = max(0, signed_gap) // RAY
    assert assets_wad == asset_rad // RAY
    assert holder_limit == min(free, holder * (rpow(supply_rate, timestamp-rho) * chi // RAY) // RAY)
    assert rate == vat[1] * rpow(jug[0]+base, timestamp-jug[1]) // RAY
    raw = {q[1] + "@" + q[0]: v for q, v in zip(queries, values)}
    row = dict(block=block, utc=utc(timestamp), hash=header["hash"], assets_usds=Decimal(asset_rad)/RAD,
               debt_usds=Decimal(debt_rad)/RAD, auction_due_usds=Decimal(due)/RAD,
               signed_gap_usds=Decimal(signed_gap)/RAD, capacity_usds=Decimal(free)/WAD,
               utilization_pct=100*Decimal(debt_rad)/asset_rad, cash_held_usds=Decimal(cash)/WAD,
               supply_apy_pct=100*((Decimal(supply_rate)/RAY)**YEAR-1),
               borrow_apy_pct=100*((Decimal(jug[0]+base)/RAY)**YEAR-1), auction_kicks=kicks,
               unposted_vault_yield_usds=Decimal(asset_rad-shares*chi)/RAD,
               normalized_debt_raw=vat[0], shares_raw=shares)
    return row, raw


def reconcile(label, before, after, events):
    selected = [e for e in events if before["block"] < e["block"] <= after["block"]]
    amounts = Counter()
    for e in selected:
        amounts[e["kind"]] += e["amount"]
    counts = Counter(e["kind"] for e in selected)
    deposits, withdrawals = amounts["Deposit"], amounts["Withdraw"]
    draws, repaid = amounts["Draw"], amounts["Wipe"]
    assert not counts["Cut"] and not counts["OnKick"] and before["auction_kicks"] == after["auction_kicks"]
    assert before["auction_due_usds"] == after["auction_due_usds"] == 0
    if not draws and not repaid:
        assert before["normalized_debt_raw"] == after["normalized_debt_raw"]
    yield_earned = after["assets_usds"] - before["assets_usds"] - deposits + withdrawals
    interest = after["debt_usds"] - before["debt_usds"] - draws + repaid
    posted_and_pending = amounts["Drip"] + after["unposted_vault_yield_usds"] - before["unposted_vault_yield_usds"]
    assert abs(yield_earned - posted_and_pending) < Decimal("0.000000000001")
    gap_change = after["signed_gap_usds"] - before["signed_gap_usds"]
    assert abs(gap_change - (deposits - withdrawals - draws + repaid + yield_earned - interest)) < Decimal("1e-35")
    return dict(window=label, from_block_exclusive=before["block"], to_block_inclusive=after["block"],
                from_utc=before["utc"], to_utc=after["utc"], start_assets_usds=before["assets_usds"],
                end_assets_usds=after["assets_usds"], start_debt_usds=before["debt_usds"], end_debt_usds=after["debt_usds"],
                start_utilization_pct=before["utilization_pct"], end_utilization_pct=after["utilization_pct"],
                start_capacity_usds=before["capacity_usds"], end_capacity_usds=after["capacity_usds"],
                deposits_usds=deposits, withdrawals_usds=withdrawals, net_withdrawals_usds=withdrawals-deposits,
                draws_usds=draws, repayments_usds=repaid, net_new_loans_usds=draws-repaid,
                supplier_yield_usds=yield_earned, borrower_interest_usds=interest, interest_less_yield_usds=interest-yield_earned,
                signed_gap_change_usds=gap_change, withdrawal_events=counts["Withdraw"], deposit_events=counts["Deposit"],
                positive_draws=sum(e["kind"]=="Draw" and e["amount"]>0 for e in selected),
                positive_repayments=sum(e["kind"]=="Wipe" and e["amount"]>0 for e in selected),
                founder_draws_usds=sum((e["amount"] for e in selected if e["kind"]=="Draw" and e["owner"]==FOUNDER),ZERO),
                liquidation_starts=counts["OnKick"], write_downs=counts["Cut"])


def main():
    rpc = ResearchRpc()
    assert rpc.verify_chain() == 1
    last = SNAP["block"]
    dates = {}
    first = date(2026,10,19)
    current = datetime.fromtimestamp(SNAP["timestamp"], timezone.utc).date()
    for offset in range((current-first).days):
        day = first + timedelta(days=offset)
        timestamp = int(datetime.combine(day, datetime.max.time(), tzinfo=timezone.utc).timestamp())
        b = rpc.block_at(timestamp)
        assert rpc.timestamp(b) <= timestamp < rpc.timestamp(b+1)
        dates[day.isoformat()] = b
    dates["snapshot"] = last
    rolling = {n:rpc.block_at(SNAP["timestamp"]-n*86400) for n in (7,30)}
    states = {}
    reads = {}
    for b in sorted(set(dates.values()) | set(rolling.values())):
        states[b], reads[b] = read_state(rpc, b)
    assert states[last]["hash"] == SNAP["block_hash"]
    events = load_events(rpc, min(states), last)
    (DATA / "state_reads.json").write_text(json.dumps(reads, indent=2)+"\n")
    write_csv("states.csv", list(states.values()))
    pairs = list(dates.items())
    daily = [reconcile(after_date, states[a], states[b], events) for (_,a),(after_date,b) in zip(pairs,pairs[1:])]
    write_csv("daily.csv",daily)
    ranges = [
        ("Oct 29–30 withdrawals", dates["2026-10-28"], dates["2026-10-30"]),
        ("Oct 31–Nov 2 recovery", dates["2026-10-30"], dates["2026-11-02"]),
        ("Nov 9–10 withdrawals", dates["2026-11-08"], dates["2026-11-10"]),
        ("After Nov 10 close", dates["2026-11-10"], last),
        ("Trailing seven days", rolling[7], last),
        ("Trailing 30 days", rolling[30], last),
        ("Nov 13 to snapshot", dates["2026-11-12"], last),
    ]
    windows = [reconcile(name, states[a], states[b], events) for name,a,b in ranges]
    write_csv("windows.csv", windows)
    print(SNAP["utc"], len(events), "events validated")
    for row in windows:
        print(row["window"], *(round(row[col], 2) for col in
              ("start_capacity_usds","end_capacity_usds","net_withdrawals_usds","draws_usds","repayments_usds","interest_less_yield_usds")))


if __name__ == "__main__":
    main()
