"""Gap-free stUSDS lifecycle capacity panel and exact recovery metrics.

load_panel() returns first_block, last_block, timestamps and the existing uint128
split fields cap_lo/cap_hi, redeem_lo/redeem_hi, chi_lo/chi_hi. All arrays align
by block-first_block. No new copy of the old 66 MB compressed cache is written.
"""
import csv
import gzip
import hashlib
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal as D, getcontext
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import numpy as np
from common.research_rpc import ResearchRpc
from scripts import backtest_episodes as previous

getcontext().prec = 80
FIRST = 23517637
SNAP = json.loads((HERE.parent / "snapshot.json").read_text())
LAST = SNAP["block"]
WAD = 10**18
MASK = (1 << 64) - 1
KEYS = ["timestamps", "cap_lo", "cap_hi", "redeem_lo", "redeem_hi", "chi_lo", "chi_hi"]
OLD_INDEX = ROOT / "data/backtest/episodes/cache/state_index.npz"
EXTENSIONS = [
    ROOT / "data/history/stusds-shortages-2026-11-19/capacity/incremental_states.csv.gz",
    ROOT / "data/history/stusds-utilization-2026-11-19/capacity/incremental_states.csv.gz",
]


def utc(t):
    return datetime.fromtimestamp(int(t), timezone.utc).isoformat()


def save(name, value):
    path=HERE/name
    temporary=path.with_name(path.name+".tmp")
    temporary.write_text(json.dumps(value, indent=2, default=str) + "\n")
    temporary.replace(path)


def savecsv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary=path.with_name(path.name+".tmp")
    with temporary.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def row_arrays(rows):
    data = {"timestamps": np.array([r[1] for r in rows], dtype=np.uint32)}
    for name, col in [("cap", 2), ("redeem", 3), ("chi", 4)]:
        data[name+"_lo"] = np.array([r[col] & MASK for r in rows], dtype=np.uint64)
        data[name+"_hi"] = np.array([r[col] >> 64 for r in rows], dtype=np.uint64)
    return data


def load_panel():
    """Load all inception-to-anchor integer states, preserving prior files."""
    segments = []
    next_block = FIRST
    sources = []
    paths = sorted((HERE / "prefix").glob("*.csv.gz"))
    assert paths, "Run scan_missing.py first"
    for path in paths:
        rows = list(previous.read_chunk(path))
        assert [r[0] for r in rows] == list(range(next_block, next_block+len(rows)))
        next_block += len(rows)
        segments.append(row_arrays(rows))
        sources.append(dict(path=str(path.relative_to(ROOT)), first_block=rows[0][0], last_block=rows[-1][0],
                            rows=len(rows), sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    assert next_block == previous.FIRST
    if not OLD_INDEX.exists():
        # Fresh clones retain the tracked compressed state chunks, while the
        # derived NPZ cache is ignored. Rebuild it with the original reader.
        rebuilt = previous.StateIndex()
        del rebuilt
    with np.load(OLD_INDEX, allow_pickle=False) as old:
        assert int(old["first_block"]) == previous.FIRST and int(old["last_block"]) == previous.LAST
        segments.append({k: old[k] for k in KEYS})
    sources.append(dict(path=str(OLD_INDEX.relative_to(ROOT)), first_block=previous.FIRST,
        last_block=previous.LAST, rows=previous.LAST-previous.FIRST+1,
        sha256=hashlib.sha256(OLD_INDEX.read_bytes()).hexdigest(),
        rebuild_source="data/backtest/episodes/state_chunks/*.csv.gz via scripts/backtest_episodes.py StateIndex"))
    next_block = previous.LAST + 1
    for path in EXTENSIONS + sorted((HERE / "tail").glob("*.csv.gz")):
        rows = list(previous.read_chunk(path))
        assert [r[0] for r in rows] == list(range(next_block, next_block+len(rows)))
        next_block += len(rows)
        segments.append(row_arrays(rows))
        sources.append(dict(path=str(path.relative_to(ROOT)), first_block=rows[0][0], last_block=rows[-1][0],
                            rows=len(rows), sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    assert next_block == LAST + 1, "Prefix or tail scan incomplete"
    panel = {k: np.concatenate([part[k] for part in segments]) for k in KEYS}
    assert len(panel["timestamps"]) == LAST-FIRST+1
    assert np.all(np.diff(panel["timestamps"].astype(np.int64)) > 0)
    assert int(panel["timestamps"][-1]) == SNAP["timestamp"]
    panel.update(first_block=FIRST, last_block=LAST, sources=sources)
    return panel


def number(panel, field, block):
    i = int(block)-FIRST
    return (int(panel[field+"_hi"][i]) << 64) + int(panel[field+"_lo"][i])


def at(panel, block):
    t = int(panel["timestamps"][block-FIRST])
    cap = number(panel, "cap", block)
    return dict(block=block, timestamp=t, utc=utc(t), capacity_wei=str(cap), capacity_usds=str(D(cap)/WAD),
                max_redeem_shares_wei=str(number(panel,"redeem",block)), chi_ray=str(number(panel,"chi",block)))


def block_at(panel, timestamp):
    i = int(np.searchsorted(panel["timestamps"], int(timestamp), side="right"))-1
    assert 0 <= i < len(panel["timestamps"])
    return FIRST+i


def condition_mask(panel, threshold):
    high, low = panel["cap_hi"], panel["cap_lo"]
    if threshold == 0:
        return (high == 0) & (low == 0)
    value = threshold*WAD
    return (high < value >> 64) | ((high == value >> 64) & (low < value & MASK))


def runs(mask):
    transitions = np.diff(np.r_[False, mask, False].astype(np.int8))
    return list(zip(np.flatnonzero(transitions == 1), np.flatnonzero(transitions == -1)-1))


def episodes(panel, threshold, label, previous_state):
    output = []
    for start_i, last_i in runs(condition_mask(panel, threshold)):
        first, last = FIRST+int(start_i), FIRST+int(last_i)
        start, finish = at(panel,first), at(panel,last)
        before = at(panel,first-1) if first > FIRST else previous_state
        reopen = at(panel,last+1) if last < LAST else None
        duration_end = reopen["timestamp"] if reopen else SNAP["timestamp"]
        output.append(dict(episode_id=f"{label}_b{first}", condition="capacity_exactly_zero" if threshold == 0 else f"capacity_strictly_below_{threshold}_USDS",
            threshold_usds=threshold, first_block=first, last_block=last,
            previous_block=first-1, next_sufficient_block=last+1 if reopen else None,
            start_timestamp=start["timestamp"], last_timestamp=finish["timestamp"],
            previous_timestamp=before["timestamp"], next_sufficient_timestamp=reopen["timestamp"] if reopen else None,
            start_utc=start["utc"], last_utc=finish["utc"], previous_utc=before["utc"],
            next_sufficient_utc=reopen["utc"] if reopen else None,
            previous_capacity_wei=before["capacity_wei"], first_capacity_wei=start["capacity_wei"],
            last_capacity_wei=finish["capacity_wei"], next_sufficient_capacity_wei=reopen["capacity_wei"] if reopen else None,
            previous_capacity_usds=before["capacity_usds"], first_capacity_usds=start["capacity_usds"],
            last_capacity_usds=finish["capacity_usds"], next_sufficient_capacity_usds=reopen["capacity_usds"] if reopen else None,
            observed_span_seconds=finish["timestamp"]-start["timestamp"],
            duration_seconds=duration_end-start["timestamp"], duration_hours=str(D(duration_end-start["timestamp"])/3600),
            duration_until_sufficient_seconds=(reopen["timestamp"]-start["timestamp"]) if reopen else None,
            block_count=last-first+1, right_censored=reopen is None, left_censored=first == FIRST,
            open_status="open at anchor" if reopen is None else "reopened",
            starts_at_first_funded_share=first == FIRST,
            bootstrap=first == FIRST,
            bootstrap_note="Initial dust-funded capital formation. The low-capacity condition also held before funding." if first == FIRST else "",
            measurement="Every Ethereum block-end state, exact integer withdrawal limit"))
    return output


def recovery_metrics(panel, low, zeros):
    high1m = runs(~condition_mask(panel, 1000000))
    high1m_firsts = np.array([FIRST+int(a) for a,_ in high1m],dtype=np.int64)
    for index, row in enumerate(low):
        first, last, reopen = row["first_block"], row["last_block"], row["next_sufficient_block"]
        zero_runs = [z for z in zeros if first <= z["first_block"] <= last]
        row.update(exact_zero_subruns=len(zero_runs), exact_zero_episode_ids="|".join(z["episode_id"] for z in zero_runs),
            exact_zero_seconds=sum(z["duration_seconds"] for z in zero_runs),
            first_zero_block=zero_runs[0]["first_block"] if zero_runs else None,
            first_zero_utc=zero_runs[0]["start_utc"] if zero_runs else None)
        later_low = low[index+1] if index+1<len(low) else None
        end_reopen_ts = later_low["start_timestamp"] if later_low else SNAP["timestamp"]
        row.update(first_reopening_stayed_ge100k_seconds=end_reopen_ts-row["next_sufficient_timestamp"] if reopen else None,
            first_reopening_stayed_ge100k_hours=str(D(end_reopen_ts-row["next_sufficient_timestamp"])/3600) if reopen else None,
            first_reopening_next_below100k_block=later_low["first_block"] if reopen and later_low else None,
            first_reopening_next_below100k_utc=later_low["start_utc"] if reopen and later_low else None,
            first_reopening_duration_right_censored=bool(reopen and not later_low),
            first_ge1m_block=None, first_ge1m_utc=None, seconds_from_entry_to_ge1m=None,
            seconds_from_first_reopening_to_ge1m=None, sustained_ge1m_24h_start_block=None,
            sustained_ge1m_24h_start_utc=None, sustained_ge1m_24h_confirmation_utc=None,
            seconds_from_entry_to_sustained_ge1m_24h_start=None,
            seconds_from_entry_to_sustained_ge1m_24h_confirmation=None,
            first_ge1m_observation_right_censored=True, sustained_ge1m_24h_observation_right_censored=True)
        if not reopen:
            continue
        first_high = int(np.searchsorted(high1m_firsts, reopen))
        for j in range(first_high,len(high1m)):
            a,z = high1m[j]
            start = at(panel,FIRST+int(a))
            end_ts = int(panel["timestamps"][int(z)+1]) if int(z)+1<len(panel["timestamps"]) else SNAP["timestamp"]
            if row["first_ge1m_block"] is None:
                row.update(first_ge1m_block=start["block"], first_ge1m_utc=start["utc"],
                    seconds_from_entry_to_ge1m=start["timestamp"]-row["start_timestamp"],
                    seconds_from_first_reopening_to_ge1m=start["timestamp"]-row["next_sufficient_timestamp"],
                    first_ge1m_observation_right_censored=False)
            if end_ts-start["timestamp"] >= 86400:
                confirmation=start["timestamp"]+86400
                row.update(sustained_ge1m_24h_start_block=start["block"], sustained_ge1m_24h_start_utc=start["utc"],
                    sustained_ge1m_24h_confirmation_utc=utc(confirmation),
                    seconds_from_entry_to_sustained_ge1m_24h_start=start["timestamp"]-row["start_timestamp"],
                    seconds_from_entry_to_sustained_ge1m_24h_confirmation=confirmation-row["start_timestamp"],
                    sustained_ge1m_24h_observation_right_censored=False)
                break


def main():
    panel = load_panel()
    prev_path = HERE / "previous_unfunded_state.json"
    if prev_path.exists():
        prior = json.loads(prev_path.read_text())
    else:
        b,t,cap,red,chi = previous.fetch([FIRST-1])[0]
        prior = dict(block=b,timestamp=t,utc=utc(t),capacity_wei=str(cap),capacity_usds=str(D(cap)/WAD),
                     max_redeem_shares_wei=str(red),chi_ray=str(chi))
        save(prev_path.name,prior)
    groups = {label: episodes(panel,th,label,prior) for th,label in [(100000,"lt100k"),(0,"zero"),(1000000,"lt1m")]}
    # Publish canonical boundaries before computing recovery metrics for other agents.
    for label, rows in groups.items():
        savecsv(HERE/f"episodes_{label}.csv",rows)
    print("EPISODES_READY",{k:len(v) for k,v in groups.items()},flush=True)
    recovery_metrics(panel,groups["lt100k"],groups["zero"])
    year_start=SNAP["timestamp"]-365*86400
    window_stats=[]
    for label, rows in groups.items():
        savecsv(HERE/f"episodes_{label}.csv",rows)
        clipped=[]
        for row in rows:
            end=row["next_sufficient_timestamp"] if row["next_sufficient_timestamp"] is not None else SNAP["timestamp"]
            if end>year_start:
                clipped.append(dict(row,window_start_utc=utc(year_start),window_end_utc=SNAP["utc"],
                    window_left_censored=row["start_timestamp"]<year_start,
                    duration_in_trailing_year_seconds=end-max(year_start,row["start_timestamp"])))
        savecsv(HERE/"trailing_year"/f"episodes_{label}.csv",clipped)
        for window,start in [("since_first_funded_share",int(panel["timestamps"][0])),("trailing_365_days",year_start)]:
            selected=[r for r in rows if (r["next_sufficient_timestamp"] if r["next_sufficient_timestamp"] is not None else SNAP["timestamp"])>start]
            duration=sum((r["next_sufficient_timestamp"] if r["next_sufficient_timestamp"] is not None else SNAP["timestamp"])-max(start,r["start_timestamp"]) for r in selected)
            window_stats.append(dict(window=window,condition=label,start_utc=utc(start),end_utc=SNAP["utc"],
                window_seconds=SNAP["timestamp"]-start,episodes=len(selected),
                bootstrap_episodes=sum(r["bootstrap"] for r in selected),open_episodes=sum(r["right_censored"] for r in selected),
                condition_seconds=duration,condition_hours=str(D(duration)/3600),
                condition_time_fraction=str(D(duration)/(SNAP["timestamp"]-start))))
    savecsv(HERE/"window_statistics.csv",window_stats)
    save("panel_manifest.json",dict(snapshot=SNAP, first_funded_block=FIRST, first_funded_utc=utc(panel["timestamps"][0]),
        first_block=FIRST,last_block=LAST,states=LAST-FIRST+1,all_adjacent_blocks_present=True,
        timestamps_strictly_increasing=True,trailing_year_start_utc=utc(year_start),
        trailing_year_start_block=block_at(panel,year_start),sources=panel["sources"],
        load_api="Import analyze.py and call load_panel(). Arrays align at block-first_block. Helpers at(panel, block), number(panel, field, block), block_at(panel, timestamp)."))
    closed=[r for r in groups["lt100k"] if not r["bootstrap"] and not r["right_censored"]]
    opening_durations=sorted(r["first_reopening_stayed_ge100k_seconds"] for r in closed)
    n=len(opening_durations)
    median=(D(opening_durations[(n-1)//2])+D(opening_durations[n//2]))/2
    summary=dict(snapshot=SNAP,first_funded_state=at(panel,FIRST),last_state=at(panel,LAST),
        since_inception_counts={k:len(v) for k,v in groups.items()},
        trailing_year_counts={r["condition"]:r["episodes"] for r in window_stats if r["window"]=="trailing_365_days"},
        window_statistics=window_stats,
        completed_post_bootstrap_first_reopening_statistics=dict(episodes=n,median_seconds=str(median),
            at_most_60_seconds=sum(s<=60 for s in opening_durations),at_most_3600_seconds=sum(s<=3600 for s in opening_durations),
            at_least_86400_seconds=sum(s>=86400 for s in opening_durations),
            limitation="Several strict episodes can belong to one liquidity wave. These observations are dependent and are not a forecast probability."),
        current_episodes={k:v[-1] if v[-1]["right_censored"] else None for k,v in groups.items()},
        bootstrap_episodes={k:v[0] for k,v in groups.items()},
        recovery_definition="First reopening is the first state at or above 100,000 USDS. Its duration ends at the next state strictly below 100,000 or the observation anchor. A sustained 1 million USDS recovery holds at least that amount over a continuous 24-hour half-open interval [start,start+86400).",
        limitations=["Bootstrapping begins with 0.37 funded shares and pre-existing credit debt. Its initial zero interval is labeled separately from later liquidity drains.",
            "All episode durations measure end-of-block step states. Intrablock openings can be consumed before a positive closing state.",
            "Future recovery times are unknown for right-censored entries. The full since-inception and trailing-year windows are separate."])
    save("summary.json",summary)
    print("RECOVERIES_READY",groups["lt100k"][-1]["episode_id"],flush=True)


if __name__ == "__main__":
    main()
