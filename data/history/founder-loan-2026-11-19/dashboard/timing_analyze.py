"""Rebuild the full-history timing comparison from saved read-only RPC evidence."""
import csv
import gzip
import json
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 100
HERE = Path(__file__).resolve().parent
RAD = D(10**45)
TOL = D("1e-18")


def load(name):
    p = HERE / name
    if p.exists():
        return json.loads(p.read_text())
    with gzip.open(str(p) + ".gz", "rt") as f:
        return json.load(f)


def write(name, value):
    (HERE / name).write_text(json.dumps(value, indent=2, default=str) + "\n")


def csv_write(name, rows):
    with (HERE / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def main():
    history = load("historic_9999.json")["historic"]
    eods = {r["date"]: r for r in load("timing_eod_reads.json")["states"]}
    urns = [{r["date"]: r for r in load(f"urn_{i}_historic_9999.json")["historic"]} for i in range(4)]
    boundaries = {r["date"]: r for r in load("timing_match_boundaries.json")["rows"]}
    window = load("timing_window_states.json")["states"]
    comparison = []
    discrepancies = []
    for h in history:
        date = h["date"]
        s = eods[date]
        b, t = s["header"]["block"], s["header"]["timestamp"]
        assert t <= s["comparison_target_timestamp"] < s["next_header"]["timestamp"]
        art, rate = map(D, s["market_ilk"][:2])
        actual_debt = art * rate / RAD
        supplied = D(s["total_supply_raw"]) * D(s["chi_ray"]) / RAD
        debt_diff = D(h["borrow"]) - actual_debt
        founder_api = sum(D(u[date]["debt"]) for u in urns)
        founder_stored = sum(D(s[f"urn_{i}"][1]) for i in range(4)) * rate / RAD
        row = dict(date=date, api_datetime_label=h["datetime"],
            comparison_target_utc=utc(s["comparison_target_timestamp"]),
            observation_scope="partial current day" if date == history[-1]["date"] else "completed day",
            exact_last_block=b, exact_last_block_utc=utc(t),
            following_block_utc=utc(s["next_header"]["timestamp"]), block_hash=s["header"]["hash"],
            api_borrow_usds=h["borrow"], stored_debt_at_label_time_usds=actual_debt,
            api_minus_exact_stored_debt_usds=debt_diff,
            exact_time_debt_matches=abs(debt_diff) <= TOL,
            api_supply_assets_usds=h["total"], stored_supply_assets_at_label_time_usds=supplied,
            api_minus_exact_supply_assets_usds=D(h["total"]) - supplied,
            four_urn_api_debt_usds=founder_api, four_urn_exact_stored_debt_usds=founder_stored,
            four_urn_api_minus_exact_debt_usds=founder_api - founder_stored)
        for i in range(4):
            row[f"urn_{i}_api_minus_exact_debt_usds"] = D(urns[i][date]["debt"]) - D(s[f"urn_{i}"][1]) * rate / RAD
        if abs(debt_diff) > TOL:
            q = boundaries[date]
            prior_art, prior_rate = map(D, window[str(q["last_matching_block"])])
            next_art, next_rate = map(D, window[str(q["first_nonmatching_block_after"])])
            matched = prior_art * prior_rate / RAD
            assert abs(D(h["borrow"]) - matched) <= TOL
            rate_effect = prior_art * (rate - prior_rate) / RAD
            art_effect = (art - prior_art) * rate / RAD
            assert abs((rate_effect + art_effect) - (actual_debt - D(h["borrow"]))) <= TOL
            detail = dict(date=date, api_borrow_usds=h["borrow"],
                exact_eod_borrow_usds=actual_debt, api_minus_eod_usds=debt_diff,
                last_matching_block=q["last_matching_block"], last_matching_utc=q["last_match_utc"],
                first_omitted_state_change_block=q["first_nonmatching_block_after"],
                first_omitted_state_change_utc=q["excluded_change_utc"],
                seconds_from_first_omitted_change_to_midnight=q["excluded_change_seconds_before_midnight"],
                eod_missing_rate_effect_usds=rate_effect,
                eod_missing_normalized_debt_effect_at_eod_rate_usds=art_effect,
                first_omitted_rate_effect_usds=prior_art * (next_rate - prior_rate) / RAD,
                first_omitted_normalized_debt_effect_usds=(next_art - prior_art) * next_rate / RAD,
                classification="late stored-rate update only" if art == prior_art else "late normalized-debt change with any rate update",
                first_matching_block_within_bounded_scan=q["first_matching_block_in_window"],
                first_match_is_scan_start=q["first_matching_block_in_window"] == q["window_first_block"],
                scan_first_block=q["window_first_block"], scan_last_block=b + 1)
            discrepancies.append(detail)
            row.update(last_matching_block=q["last_matching_block"], last_matching_utc=q["last_match_utc"],
                       first_omitted_state_change_utc=q["excluded_change_utc"])
        comparison.append(row)
    csv_write("all_dates_timing_comparison.csv", comparison)
    csv_write("late_day_discrepancy_details.csv", discrepancies)
    checkpoint = load("timing_checkpoint_234423.json")
    fixed_bad = [r for r in checkpoint if abs(D(r["debt_diff_usds"])) > TOL]
    largest = max(discrepancies, key=lambda r: abs(r["api_minus_eod_usds"]))
    summary = dict(
        observations=len(comparison), completed_dates=len(comparison)-1,
        partial_current_dates=1, exact_day_end_or_label_time_matches=sum(r["exact_time_debt_matches"] for r in comparison),
        main_debt_timing_discrepancies=len(discrepancies),
        all_discrepant_main_debts_verified_at_earlier_actual_blocks=True,
        all_exact_comparison_blocks_verified_with_adjacent_block_timestamps=True,
        past_non_eod_api_datetime_labels=[dict(date=r["date"], datetime=r["datetime"]) for r in history[:-1] if not r["datetime"].endswith("23:59:59.999999")],
        largest_absolute_discrepancy=largest,
        discrepancy_types=dict(Counter(r["classification"] for r in discrepancies)),
        first_omitted_changes_clock_range=[min(r["first_omitted_state_change_utc"][11:19] for r in discrepancies),
                                           max(r["first_omitted_state_change_utc"][11:19] for r in discrepancies)],
        four_urn_series_discrepancy_counts=[sum(abs(r[f"urn_{i}_api_minus_exact_debt_usds"]) > TOL for r in comparison) for i in range(4)],
        four_urn_combined_discrepancy_count=sum(abs(r["four_urn_api_minus_exact_debt_usds"]) > TOL for r in comparison),
        supply_asset_discrepancy_count=sum(abs(r["api_minus_exact_supply_assets_usds"]) > TOL for r in comparison),
        fixed_234423_cutoff_control=dict(completed_dates=len(checkpoint), mismatches=len(fixed_bad),
            conclusion="A universal 23:44:23 snapshot cutoff does not fit the full history. Finality-aware ingestion or batch scheduling remains an unverified hypothesis."),
        observed_explanation="The 22 disputed values are valid stored debt states from earlier in the same evening. Their daily labels do not establish exact end-of-day synchronization.",
        backend_schedule="Unknown. No claim of a fixed hourly batch, fixed timezone offset, or fixed finality lag.",
        scope="Checks compare stored Vat debt. Pending interest after the most recent Jug drip is a separate valuation difference.",
        files=dict(all_dates="all_dates_timing_comparison.csv", discrepancies="late_day_discrepancy_details.csv",
                   eod_evidence="timing_eod_reads.json.gz", late_block_evidence="timing_window_states.json.gz"),
    )
    write("timing_summary.json", summary)
    assert len(comparison) == 452 and len(discrepancies) == 22
    print(json.dumps({k:summary[k] for k in ["observations", "exact_day_end_or_label_time_matches", "main_debt_timing_discrepancies", "four_urn_series_discrepancy_counts", "supply_asset_discrepancy_count", "discrepancy_types"]}, indent=2))


if __name__ == "__main__":
    main()
