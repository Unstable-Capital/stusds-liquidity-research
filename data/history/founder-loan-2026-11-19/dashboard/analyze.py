"""Rebuild the dashboard extracts from the dated, immutable evidence beside this file.

Run from the repository root with .venv/bin/python <this-file>.
Only writes in this dashboard evidence directory. No network access or transactions.
The capture manifest records the exact public requests. The on-chain checks include
contract addresses, selectors, arguments, blocks and decoded results for repetition.
"""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, getcontext
from pathlib import Path

getcontext().prec = 100
D = Decimal
HERE = Path(__file__).resolve().parent
URNS = [
    "0x6a010b5eae917d9e1d3b21e8129f8846f39c8c41",
    "0x60ac29917be15ca276ee8e6b168858d688a41b24",
    "0x7ef9c6bd6e749106b131f981cf041f5a61e0ea69",
    "0xe1040ada443930cf3390f8484385079c3f4c8e05",
]


def read(name):
    path = HERE / name
    if path.exists():
        return json.loads(path.read_text())
    # The short windows repeat rows in the MAX capture. Reconstruct their exact
    # original response bytes and verify against the original capture hash.
    compact = json.loads((HERE / "compact_responses.json").read_text())[name]
    source = read(compact["master_file"])
    rows = [r for r in source["historic"]
            if compact["historic_start_date"] <= r["date"] <= compact["historic_end_date"]]
    result = dict(historic=rows, volume=compact["volume"])
    raw = json.dumps(result, separators=(",", ":")).encode()
    assert len(rows) == compact["historic_row_count"]
    assert len(raw) == compact["raw_response_bytes"]
    assert hashlib.sha256(raw).hexdigest() == compact["raw_response_sha256"]
    return result


def write(name, data):
    (HERE / name).write_text(json.dumps(data, indent=2, default=str) + "\n")


def csv_write(name, rows):
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with (HERE / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def delta_rows(rows, field):
    return [dict(date=b["date"], previous_date=a["date"],
                 previous_value=a[field], value=b[field],
                 change=str(D(b[field]) - D(a[field])))
            for a, b in zip(rows, rows[1:])]


def main():
    current = read("current.json")
    inventories = read("top_cdps.json")
    all_debt = sum(D(x["debt"]) for x in inventories["results"])
    selected = [x for x in inventories["results"] if x["urn"] in URNS]
    founder_debt = sum(D(x["debt"]) for x in selected)
    intervals = {}
    all_windows = {}
    for window in (30, 90, 365, 9999):
        data = read(f"historic_{window}.json")
        all_windows[window] = data
        if window == 9999:
            csv_write(f"historic_{window}.csv", data["historic"])
            csv_write(f"volume_{window}.csv", data["volume"])
        lines = data["historic"]
        volume = data["volume"]
        intervals[str(window)] = dict(
            historic_rows=len(lines), historic_first=lines[0]["date"],
            historic_last=lines[-1]["date"], historic_frequency="daily",
            last_row_is_partial_day=True, volume_rows=len(volume),
            volume_first=volume[0]["date"], volume_last=volume[-1]["date"],
            volume_frequency="daily" if window <= 90 else "weekly, Monday start" if window <= 365 else "calendar month",
            line_date_deltas_days=dict(Counter(
                str((datetime.fromisoformat(b["date"]) - datetime.fromisoformat(a["date"])).days)
                for a, b in zip(lines, lines[1:]))),
        )

    maximal = all_windows[9999]["historic"]
    maximal_map = {x["date"]: x for x in maximal}
    differences = delta_rows(maximal, "borrow")
    csv_write("daily_total_borrow_changes.csv", differences)
    largest = sorted(differences, key=lambda x: D(x["change"]), reverse=True)[:20]
    csv_write("largest_daily_total_borrow_increases.csv", largest)
    oct_window = [x for x in maximal if "2026-10-20" <= x["date"] <= "2026-11-02"]
    csv_write("october_2026_dashboard_window.csv", oct_window)

    founder_by_date = defaultdict(dict)
    all_events = []
    for index, urn in enumerate(URNS):
        for window in (90, 9999):
            data = read(f"urn_{index}_historic_{window}.json")
            if window == 9999:
                for row in data["historic"]:
                    founder_by_date[row["date"]][str(index)] = row
        events = read(f"urn_{index}_events.json")
        assert events["next"] is None and events["count"] == len(events["results"])
        all_events.extend(dict(urn_index=index, **x) for x in events["results"])
    founder_history = []
    for date, rows in sorted(founder_by_date.items()):
        founder_history.append(dict(date=date, urn_count=len(rows),
            debt=sum(D(x["debt"]) for x in rows.values()),
            **{f"urn_{n}_debt": rows[n]["debt"] if n in rows else "" for n in map(str, range(4))}))
    csv_write("founder_four_urn_daily_debt.csv", founder_history)
    all_events.sort(key=lambda x: x["order_index"])
    csv_write("founder_four_urn_events.csv", all_events)
    txs = {}
    for event in all_events:
        if D(event["ddebt"]) == 0:
            continue
        tx = txs.setdefault(event["tx_hash"], dict(
            datetime=event["datetime"], block=event["block_number"],
            transaction=event["tx_hash"], event_count=0,
            dashboard_borrow_debt_delta=D(0), urns=[]))
        tx["event_count"] += 1
        tx["dashboard_borrow_debt_delta"] += D(event["ddebt"])
        tx["urns"].append(event["urn"])
    csv_write("founder_dashboard_borrow_events_by_transaction.csv", [
        dict(x, urns="|".join(x["urns"])) for x in txs.values()])
    csv_write("activity_heatmap.csv", read("activity.json"))

    checks = {}
    checks["all_public_api_requests_succeeded"] = all(x["status"] == 200 for x in read("api_capture_manifest.json"))
    checks["39_current_cdp_rows_complete"] = inventories["count"] == len(inventories["results"]) == 39 and inventories["next"] is None
    checks["four_requested_urns_present"] = len(selected) == 4
    checks["all_cdp_debt_matches_main_borrow_to_one_wei"] = abs(all_debt - D(current["borrow"])) < D("1e-18")
    checks["current_assets_equal_shares_times_stored_chi"] = D(current["total"]) * D(current["chi"]) == D(current["total_assets"])
    checks["daily_histories_match_across_all_windows"] = all(
        x == maximal_map[x["date"]] for data in all_windows.values() for x in data["historic"])
    week_start = "2026-10-26"
    daily_volumes = all_windows[90]["volume"]
    week_days = [x for x in daily_volumes if week_start <= x["date"][:10] <= "2026-11-01"]
    weekly = next(x for x in all_windows[365]["volume"] if x["date"].startswith(week_start))
    checks["oct26_weekly_volume_exact_sum_of_seven_daily_rows"] = len(week_days) == 7 and all(
        sum(D(x[field]) for x in week_days) == D(weekly[field]) for field in ("deposit_volume", "withdraw_volume"))
    for row in read("onchain_definition_checks.json"):
        date = row["date"]
        checks[f"{date}_borrow_equals_stored_vat_art_times_rate"] = abs(D(row["api_minus_stored_debt"])) < D("5e-19")
        checks[f"{date}_total_equals_supply_times_stored_chi"] = D(row["api_minus_stored_supply_assets"]) == 0
        checks[f"{date}_supply_apy_matches_compounded_str"] = abs(D(row["api_supply_apy"]) - D(row["computed_supply_apy"])) < D("1e-15")
    for row in read("onchain_volume_checks.json"):
        checks[f"{row['date']}_deposit_volume_is_stusds_shares"] = row["deposit_matches_shares"]
        checks[f"{row['date']}_withdraw_volume_is_stusds_shares"] = row["withdraw_matches_shares"]
    for row in read("onchain_activity_checks.json"):
        checks[f"{row['date']}_heatmap_counts_wallet_event_rows"] = row["matches"]
    checks["founder_event_debt_delta_equals_dart_times_event_rate"] = all(
        D(x["ddebt"]) == D(x["dart"]) * D(x["rate"]) for x in all_events)

    bundle = HERE / "index-A-BiDafs.js"
    if bundle.exists():
        source = bundle.read_text()
        snippets = {}
        for function in ("hne", "E8e", "$8e", "I8e", "L8e", "N8e", "K7e", "G7e", "Z7e", "nn", "Bye", "le"):
            start = source.find("function " + function + "(")
            stop = source.find("function ", start + 10)
            snippets[function] = dict(start_offset=start, end_offset=stop, source=source[start:stop])
        write("frontend_source_excerpts.json", snippets)
    assert (HERE / "frontend_source_excerpts.json").exists()
    oct25, oct26 = maximal_map["2026-10-25"], maximal_map["2026-10-26"]
    summary = dict(
        generated_utc=datetime.now(timezone.utc).isoformat(),
        page_url="https://info.skyeco.com/stusds",
        public_api_base="https://info-sky.blockanalitica.com",
        api_data_timestamp_without_timezone_suffix=current["datetime"],
        api_timestamp_timezone_assumption="UTC, consistent with block timestamps and daily aggregation",
        chart_scope="All LSEV2-SKY-A borrowing positions, no owner filter on main page",
        main_chart_default_metric="Total supply", chart_default_days_ago=30,
        chart_windows={"30": "1M", "90": "3M", "365": "1Y", "9999": "MAX"},
        chart_fields={
            "total": dict(label="Total supply", verified_unit="USDS asset value", formula="stUSDS totalSupply * stored chi", frontend_icon="stUSDS"),
            "borrow": dict(label="Total Borrow", verified_unit="USDS debt", formula="Vat Art * stored Vat rate", includes_materialized_interest=True),
            "rate": dict(label="Supply APY", unit="fraction displayed as percent", formula="(str / 1e27)^31536000 - 1"),
            "utilization_rate_24h": dict(label="Utilization", unit="fraction displayed as percent", definition="UI explicitly describes 24-hour time-weighted Utilavg"),
        },
        interest_definition="No main-chart series named interest. APY is an annualized rate. Debt includes interest already materialized in stored Vat rate and excludes accrual since the last Jug drip.",
        dashboard_total_borrow=current["borrow"], four_urn_dashboard_debt=founder_debt,
        all_39_debt_sum_minus_dashboard_borrow=all_debt-D(current["borrow"]),
        current_supply_shares=current["total"], current_supply_asset_value=current["total_assets"],
        founder_urns=URNS,
        owner_mapping_provenance="The parent agent independently verified these four urns against owner 0xf65475e74c1ed6d004d5240b06e3088724dfda5d. Dashboard current inventory leaves owner null.",
        oct26=dict(prior_day_borrow=oct25["borrow"], end_day_borrow=oct26["borrow"],
                   net_total_borrow_increase=D(oct26["borrow"])-D(oct25["borrow"]),
                   supplier_apy=oct26["rate"],
                   specific_urn_2_draw=[x for x in all_events if x["datetime"].startswith("2026-10-26") and D(x["ddebt"]) > 0],
                   weekly_supplier_volume=weekly),
        aggregation_by_window=intervals,
        history_limitations=[
            "Historical lines are daily observations with mostly end-of-day labels. A full-history timing audit finds 22 debt observations matching earlier same-evening chain states. The current day is partial. Different cache timestamps and metrics should not be treated as synchronous blocks.",
            "Main chart includes all borrowers. Its daily differences combine gross borrowing, repayments, and updates to accrued interest.",
            "The stUSDS activity volume chart measures supplier share minting and burning. Borrower draws are in separate CDP Borrow/Repay charts.",
            "The activity heatmap counts wallet event rows. Ordinary transfers generate two rows. It is neither token volume nor transaction count.",
            "The events table uses backend classifications. A Borrow label alone cannot establish whether a transaction was a migration or fresh economic borrowing.",
            "The MAX main series starts 2025-08-25 with 49.902m pre-existing debt and zero supplier assets. It is not the inception date of all underlying loans.",
        ],
        validation=dict(passed=sum(checks.values()), total=len(checks), checks=checks),
    )
    if (HERE / "timing_summary.json").exists():
        summary["full_history_timing_audit"] = read("timing_summary.json")
    write("summary.json", summary)
    write("validation.json", summary["validation"])
    assert all(checks.values()), [k for k, v in checks.items() if not v]
    write("file_manifest.json", [dict(path=p.name, bytes=p.stat().st_size,
        sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        for p in sorted(HERE.iterdir()) if p.is_file() and p.name != "file_manifest.json"])
    print(json.dumps({"validation_passed": len(checks), "dashboard_borrow": current["borrow"],
                      "four_urn_debt": str(founder_debt), "output": str(HERE)}, indent=2))


if __name__ == "__main__":
    main()
