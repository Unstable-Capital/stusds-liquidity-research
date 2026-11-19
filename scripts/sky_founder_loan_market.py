"""Check market-wide cash activity behind the October dashboard change and the latest week."""
import csv
from decimal import Decimal

from eth_abi import decode
from eth_utils import keccak

from sky_founder_loan import BLOCK, BY_TOPIC, ENGINE, OUT, RAD, WAD, ResearchRpc, csv_save, save


def collect():
    with (OUT / "block_states.csv").open() as archive:
        states = {int(r["block"]): r for r in csv.DictReader(archive)}
    with (OUT / "debt_history.csv").open() as archive:
        daily = {r["utc"][:10]: int(r["block"]) for r in csv.DictReader(archive)
                 if r["day_end_or_snapshot"] == "True"}
    windows = [
        ("October 26 UTC", daily["2026-10-25"], daily["2026-10-26"]),
        ("After the reported draw", 26279287, BLOCK),
        ("November to snapshot", daily["2026-10-31"], BLOCK),
        ("November 13 to snapshot", daily["2026-11-12"], BLOCK),
    ]
    low = min(w[1] for w in windows) + 1
    definitions = {t: d for t, d in BY_TOPIC.items() if d[0] in {"Draw", "Wipe"}}
    definitions["0x" + keccak(text="OnKick(address,uint256)").hex()] = ("OnKick", ["uint256"])
    rpc = ResearchRpc(timeout=120)
    rpc.verify_chain()
    raw = []
    for start in range(low, BLOCK + 1, 65000):
        logs = rpc.req("eth_getLogs", [{"fromBlock": hex(start), "toBlock": hex(min(start+64999, BLOCK)),
                      "address": ENGINE, "topics": [list(definitions)]}])
        assert isinstance(logs, list)
        raw.extend(logs)
    assert len(raw) == len({(r["transactionHash"],r["logIndex"]) for r in raw})
    assert all(r["address"] == ENGINE.lower() and not r.get("removed") for r in raw)
    save("recent_market_logs.json", {"from_block":low, "to_block":BLOCK, "engine":ENGINE,
                                    "topics":list(definitions), "logs":raw})
    events = []
    for r in raw:
        name, types = definitions[r["topics"][0]]
        value = decode(types,bytes.fromhex(r["data"][2:]))[-1]
        events.append((int(r["blockNumber"],16),name,Decimal(value)/WAD))
    rows = []
    for name, start, end in windows:
        chosen = [e for e in events if start < e[0] <= end]
        draws = sum((q for _,typ,q in chosen if typ=="Draw"), Decimal(0))
        repayments = sum((q for _,typ,q in chosen if typ=="Wipe"), Decimal(0))
        kicks = sum(typ=="OnKick" for _,typ,_ in chosen)
        a, b = states[start], states[end]
        stored_change = (Decimal(int(b["market_art_raw"])*int(b["stored_rate_ray"]))
                         -Decimal(int(a["market_art_raw"])*int(a["stored_rate_ray"])))/RAD
        debt_change = Decimal(b["market_debt_usds"])-Decimal(a["market_debt_usds"])
        flat_art = a["market_art_raw"]==b["market_art_raw"]
        if not any(q for _,_,q in chosen):
            assert flat_art
        rows.append({"period":name,"from_block_exclusive":start,"to_block_inclusive":end,
                     "start_utc":a["utc"],"end_utc":b["utc"],
                     "market_draw_events_positive":sum(typ=="Draw" and q>0 for _,typ,q in chosen),
                     "market_draw_usds":draws,"market_repayment_events_positive":sum(typ=="Wipe" and q>0 for _,typ,q in chosen),
                     "market_repayment_usds":repayments,"market_liquidation_kicks":kicks,
                     "market_net_draw_usds":draws-repayments, "market_stored_debt_change_usds":stored_change,
                     "market_accrued_debt_change_usds":debt_change,
                     "stored_debt_change_less_net_cash_usds":stored_change-draws+repayments,
                     "normalized_market_debt_unchanged":flat_art,
                     "founder_safe_accrued_debt_change_usds":Decimal(b["debt_usds"])-Decimal(a["debt_usds"])})
    csv_save("recent_market_flows.csv",rows)
    for r in rows:
        print(r["period"],r["market_draw_usds"],r["market_repayment_usds"],r["stored_debt_change_less_net_cash_usds"])


if __name__ == "__main__":
    collect()
