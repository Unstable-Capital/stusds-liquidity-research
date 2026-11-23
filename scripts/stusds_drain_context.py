"""Place each sub-100k episode in its preceding day and its broader sub-1m spell."""
import csv
import gzip
import json
from bisect import bisect_right
from collections import defaultdict
from decimal import Decimal as D, getcontext
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.stusds_utilization_spikes import read_state

getcontext().prec = 85
DATA = ROOT / "data/history/stusds-drain-lifecycle-2026-11-20"
OUT = DATA / "economic_windows"
CAP = DATA / "capacities"
SNAP = json.loads((DATA / "snapshot.json").read_text())
ZERO = D(0)


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def write_csv(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def save_compressed(name, value):
    (OUT / name).write_bytes(gzip.compress(json.dumps(value, default=str, separators=(",", ":")).encode(), mtime=0))


def make_ranges(rpc, low, wide):
    genesis = int(wide[0]["first_block"])
    genesis_time = rpc.timestamp(genesis)
    wide_start = [int(r["first_block"]) for r in wide]
    ranges = []
    for episode in low:
        b = int(episode["first_block"])
        parent = wide[bisect_right(wide_start,b)-1]
        assert int(parent["first_block"]) <= b <= int(parent["last_block"])
        target = max(genesis_time, int(episode["start_timestamp"])-86400)
        day_before = rpc.block_at(target)
        assert rpc.timestamp(day_before) <= target < rpc.timestamp(day_before+1)
        spans = [
            ("previous_24h", day_before, b, "observed" if target>genesis_time else "since first funding"),
            ("last_capacity_at_least_1m_to_entry", max(genesis,int(parent["first_block"])-1), b,
             "observed" if int(parent["first_block"])>genesis else "since first funding"),
            ("entry_to_first_1m", b, int(parent["next_sufficient_block"] or SNAP["block"]),
             "recovered" if parent["next_sufficient_block"] else "open at cutoff")
        ]
        for name,a,z,status in spans:
            ranges.append(dict(episode_id=episode["episode_id"],parent_1m_id=parent["episode_id"],
                               window=name,status=status,start_block=a,end_block=z))
    return ranges


def get_states(rpc, blocks):
    cache = OUT / "block_states.csv"
    if cache.exists() and (OUT / "block_reads.json.gz").exists() and "--refresh" not in sys.argv:
        prior = read_csv(cache)
        if {int(row["block"]) for row in prior} == blocks:
            numbers = {"auction_kicks","normalized_debt_raw","shares_raw","block"}
            return {int(row["block"]): {
                k:(int(v) if k in numbers else v if k in {"hash","utc"} else D(v))
                for k,v in row.items()} for row in prior}
    values = {}
    evidence = {}
    for b in sorted(blocks):
        row, raw = read_state(rpc,b)
        for key in ("assets_usds","debt_usds","auction_due_usds","signed_gap_usds","capacity_usds","unposted_vault_yield_usds"):
            assert isinstance(row[key],D)
        values[b] = row
        evidence[b] = {"block_hash":row["hash"],"utc":row["utc"],"reads":raw}
    save_compressed("block_reads.json.gz",evidence)
    write_csv("block_states.csv",list(values.values()))
    return values


def load_flows_and_balance_changes(data_dir=DATA):
    events = []
    for r in read_csv(data_dir / "attribution/events.csv"):
        if r["event"] in {"Draw","Wipe","Deposit","Withdraw","Cut","OnKick"}:
            events.append((int(r["block"]),r["event"],D(r["amount_usds"] or "0")))
    for r in read_csv(data_dir / "attribution/balance_sheet_event_effects.csv"):
        for field in ("asset_effect_usds","debt_effect_usds"):
            change = D(r[field])
            if change:
                events.append((int(r["block"]),field,change))
    events.sort(key=lambda item:item[0])
    return events


def cash_bridge(span, states, cash, event_blocks):
    a,z = span["start_block"],span["end_block"]
    initial,final = states[a],states[z]
    totals = defaultdict(lambda: ZERO)
    counts = defaultdict(int)
    for _,kind,amount in cash[bisect_right(event_blocks,a):bisect_right(event_blocks,z)]:
        totals[kind] += amount
        counts[kind] += 1
    assert counts["OnKick"]==0 and not totals["Cut"] and initial["auction_kicks"]==final["auction_kicks"]
    assert initial["auction_due_usds"]==final["auction_due_usds"]==0
    deposits, redeemed, drawn, repaid = (totals[k] for k in ("Deposit","Withdraw","Draw","Wipe"))
    asset_delta = final["assets_usds"]-initial["assets_usds"]
    debt_delta = final["debt_usds"]-initial["debt_usds"]
    yield_earned = asset_delta-totals["asset_effect_usds"]
    interest = debt_delta-totals["debt_effect_usds"]
    share_rounding = totals["asset_effect_usds"]-(deposits-redeemed)
    debt_timing = totals["debt_effect_usds"]-(drawn-repaid)
    net_adjustment = share_rounding-debt_timing
    net_drag = interest-yield_earned-net_adjustment
    if not drawn and not repaid:
        assert initial["normalized_debt_raw"]==final["normalized_debt_raw"]
    gap_delta = final["signed_gap_usds"]-initial["signed_gap_usds"]
    components = {"supplier withdrawals net of deposits":redeemed-deposits,
                  "loan draws net of repayments":drawn-repaid,"relative interest and debt bookkeeping":net_drag}
    assert gap_delta+sum(components.values(),ZERO)==0
    # When the net window gained liquidity, do not label the biggest outflow as a net cause.
    if a==z:
        biggest="initial funding"
    elif gap_delta<0:
        biggest=max(components,key=components.get)
    elif gap_delta==0:
        biggest="unchanged"
    else:
        biggest="headroom increased over this window"
    return dict(**span,start_utc=initial["utc"],end_utc=final["utc"],start_capacity_usds=initial["capacity_usds"],
                end_capacity_usds=final["capacity_usds"],start_signed_gap_usds=initial["signed_gap_usds"],
                end_signed_gap_usds=final["signed_gap_usds"],signed_gap_change_usds=gap_delta,deposit_usds=deposits,
                redemption_usds=redeemed,draw_usds=drawn,repayment_usds=repaid,net_redemptions_usds=redeemed-deposits,
                net_new_loans_usds=drawn-repaid,borrower_accrual_usds=interest,supplier_yield_usds=yield_earned,
                share_rounding_usds=share_rounding,debt_timing_and_rounding_usds=debt_timing,
                net_accounting_adjustment_usds=net_adjustment,net_accrual_and_bookkeeping_drag_usds=net_drag,
                largest_contributor_to_net_depletion=biggest)


def main():
    OUT.mkdir(exist_ok=True)
    rpc = ResearchRpc(timeout=100)
    assert rpc.verify_chain()==1
    assert rpc.req("eth_getBlockByNumber",[hex(SNAP["block"]),False])["hash"]==SNAP["block_hash"]
    low,wide=(read_csv(CAP / n) for n in ("episodes_lt100k.csv","episodes_lt1m.csv"))
    ranges=make_ranges(rpc,low,wide)
    states=get_states(rpc,{b for r in ranges for b in (r["start_block"],r["end_block"])})
    if "--states-only" in sys.argv:
        print("Read",len(states),"unique block states.")
        return
    cash=load_flows_and_balance_changes()
    event_blocks=[r[0] for r in cash]
    rows=[cash_bridge(r,states,cash,event_blocks) for r in ranges]
    write_csv("episode_context.csv",rows)
    print(len(low),"low spells;",len(wide),"broader spells;",len(rows),"windows;",len(states),"archive states",flush=True)


if __name__=="__main__":
    main()
