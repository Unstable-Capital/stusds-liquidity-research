"""Render the transaction evidence and the cash bridge for each withdrawal shortage."""
import csv
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/history/stusds-drain-lifecycle-2026-11-20"
DESTINATION = ROOT / "reports/stusds_liquidity_drain_episodes_2026-11-20.md"
REL = "../data/history/stusds-drain-lifecycle-2026-11-20"
GROUPS = (("lt100k", "Below 100,000 USDS"), ("zero", "Exactly zero USDS"), ("lt1m", "Below 1 million USDS"))
FLOWS = (("Withdraw", "redemptions_usds", "redeemed"), ("Draw", "new_loans_usds", "borrowed"),
         ("Deposit", "deposits_usds", "deposited"), ("Wipe", "repayments_usds", "repaid"),
         ("Cut", "cuts_usds", "cut"))


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def dollars(value):
    number = Decimal(value)
    if number == 0:
        return "0"
    if abs(number) < Decimal("0.000001"):
        return f"{number:.2E}"
    if abs(number) < 1:
        return f"{number:.6f}".rstrip("0").rstrip(".")
    return f"{number:,.2f}"


def elapsed(value):
    if value == "":
        return "unobserved"
    days, remainder = divmod(int(value), 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    return " ".join(f"{n}{unit}" for n, unit in ((days, "d"), (hours, "h"), (minutes, "m"), (seconds, "s")) if n) or "0s"


def time_label(value, start=""):
    date, time = value[:10], value[11:19]
    return time if start and date == start[:10] else date + " " + time


def block_link(number):
    return f"[block {int(number):,}](https://etherscan.io/block/{number})"


def arrow(row):
    return f"{dollars(row['pre_capacity_usds'])} → {dollars(row['post_capacity_usds'])}"


def boundary_text(row):
    cause = row["cause"]
    transactions = json.loads(row["main_transactions_json"])
    if cause == "bootstrap with inherited debt":
        proof = next((tx["transaction_url"] for tx in transactions if tx["event"] == "Deposit"), None)
        seed = f"[first deposit]({proof})" if proof else "first deposit"
        return f"{seed} of {dollars(row['deposits_usds'])} against {dollars(row['pre_debt_usds'])} of existing debt"
    actions = []
    for kind, key, verb in FLOWS:
        amount = Decimal(row[key])
        if amount:
            tx = next((t for t in transactions if t["event"] == kind), None)
            explanation = f"{verb} {dollars(amount)}"
            actions.append(f"[{explanation}]({tx['transaction_url']})" if tx else explanation)
    if "net interest accrual" in cause:
        actions.append("net interest " + dollars(row["net_accrual_usds"]))
    if "accounting timing or rounding" in cause:
        actions.append("accounting timing " + dollars(row["accounting_adjustment_usds"]))
    if "auction principal" in cause:
        actions.append("auction principal change " + dollars(row["auction_due_change_usds"]))
    return f"{', '.join(actions) or cause}. {arrow(row)} · {block_link(row['block'])}"


def causes_table(rows, boundaries, group, lows):
    primary = group=="lt100k"
    result = []
    if primary:
        result += ["| # | Start UTC and time below | What tipped capacity below 100k | First reopening UTC and source | Time reopening lasted | First ≥1m after entry | Zero spells |",
                   "|---:|---|---|---|---:|---:|---:|"]
    else:
        result += ["| # | Start UTC and time below | Entry | First reopening UTC and source | Sub-100k # |",
                   "|---:|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        key = r["episode_id"]
        entry = boundary_text(boundaries[key,"entry"])
        open_ended = r["right_censored"] == "True"
        length = ("≥ " if open_ended else "") + elapsed(r["duration_seconds"])
        start = time_label(r["start_utc"]) + f"<br>{length}"
        closing = "Open at cutoff" if open_ended else time_label(r["next_sufficient_utc"],r["start_utc"]) + "<br>" + boundary_text(boundaries[key,"recovery"])
        cells = [f"{i:03}" + (" · launch" if r["bootstrap"]=="True" else ""),start,entry,closing]
        if primary:
            observed = r["first_reopening_stayed_ge100k_seconds"]
            cells.extend([elapsed(observed) if observed else "—",
                          elapsed(r["seconds_from_entry_to_ge1m"]) if r["first_ge1m_block"] else "open at cutoff",
                          r["exact_zero_subruns"]])
        else:
            related = [n for n,low in enumerate(lows,1)
                       if int(low["first_block"]) <= int(r["last_block"]) and int(r["first_block"]) <= int(low["last_block"])]
            if group=="zero":
                assert len(related)==1
            numbers = [f"{n:03}" for n in related]
            cells.append((numbers[0]+"–"+numbers[-1]) if len(numbers)>1 else (numbers[0] if numbers else "—"))
        result.append("| " + " | ".join(cells) + " |")
    return result


def context_table(lows, windows, parent_numbers):
    lines = ["## The day leading into each sub-100k episode", "",
             "The signed amounts below are USDS. Positive net redemptions, net borrowing and relative interest drag consume capacity. Negative values replenish it. Adding the three and reversing the sign gives the change in the **unfloored** buffer. Repeated episodes can share most of their lookback. The wider spell number refers to the table headed “Below 1 million USDS.”", "",
             "| Sub-100k # | Start UTC | Wider spell # | Net redemptions | Net new loans | Interest and accounting drag | Change in unfloored buffer |",
             "|---:|---|---:|---:|---:|---:|---:|"]
    for i,r in enumerate(lows,1):
        w = windows[r["episode_id"]]
        if r["bootstrap"]=="True":
            cells = ["001 · launch", time_label(r["start_utc"]), "001", "—", "—", "—", "First funding"]
        else:
            cells = [f"{i:03}",time_label(r["start_utc"]),f"{parent_numbers[w['parent_1m_id']]:03}"]
            cells += [dollars(w[k]) for k in ("net_redemptions_usds","net_new_loans_usds","net_accrual_and_bookkeeping_drag_usds","signed_gap_change_usds")]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def main():
    group_rows = {group: read_csv(DATA / f"capacities/episodes_{group}.csv") for group,_ in GROUPS}
    source = read_csv(DATA / "attribution/boundaries.csv")
    boundaries = {(r["episode_id"],r["boundary"]):r for r in source}
    assert len(source) == len(boundaries) == 2*sum(map(len,group_rows.values()))-3
    assert Counter(r["threshold"] for r in source if r["boundary"]=="entry") == {key:len(rows) for key,rows in group_rows.items()}
    spans = read_csv(DATA / "economic_windows/episode_context.csv")
    windows = {r["episode_id"]:r for r in spans if r["window"]=="previous_24h"}
    assert len(windows)==len(group_rows["lt100k"])
    snap = json.loads((DATA/"snapshot.json").read_text())
    lines = ["# Every stUSDS withdrawal-capacity episode", "",
             "The [main report](stusds_liquidity_drains_2026-11-20.md) summarizes the causes and exchange coverage. This ledger covers first funding on 6 October 2025 through " + time_label(snap["utc"]) + " UTC. All amounts are USDS.", "",
             "Each row is a continuous sequence of Ethereum block ends satisfying its threshold. The arrow gives capacity before and after the crossing in USDS. A cash amount sums that action across the block. Its link opens the transaction with the largest individual event of that type shown in the ledger. The block link gives the complete block. Net interest is supplier yield minus borrower interest and can move capacity without a transaction. Times without a date are on the entry date. Figures are rounded for display.", "",
             f"The [boundary ledger]({REL}/attribution/boundaries.csv) gives exact cash flows, interest and adjustments. The [episode totals]({REL}/attribution/episodes.csv) cover all intervening blocks. The [economic windows]({REL}/economic_windows/episode_context.csv) include both the preceding day and the path from the last ≥1m balance through the next ≥1m balance. The three threshold tables overlap.", ""]
    for group,title in GROUPS:
        rows = group_rows[group]
        lines.extend([f"## {title}", ""])
        if group=="lt100k":
            lines += ["The reopening is the first block with capacity ≥100,000 USDS. The next columns measure how long that reopening lasted and the elapsed time from entry to the first block at ≥1m. The zero-spell count is the number of distinct interruptions at exactly zero within the row.", ""]
        elif group=="zero":
            lines += ["A reopening in this table is the first block with a positive balance, which can be less than one USDS. Several zero rows can fall within a single sub-100k episode.", ""]
        else:
            lines += ["Each reopening here reached at least 1m USDS. Some of these wider spells never crossed below 100k. Multiple sub-100k episodes can share one wider spell.", ""]
        lines.extend(causes_table(rows,boundaries,group,group_rows["lt100k"]))
        lines.append("")
    parents = {r["episode_id"]:i for i,r in enumerate(group_rows["lt1m"],1)}
    lines.extend(context_table(group_rows["lt100k"],windows,parents))
    DESTINATION.write_text("\n".join(lines)+"\n")


if __name__=="__main__":
    main()
