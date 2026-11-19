#!/usr/bin/env python3
"""Offline shortage patterns and figures from the retained exact block ledger."""
import csv
import json
import sys
from decimal import Decimal as D
from statistics import median
from pathlib import Path

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import capture as c
import numpy as np


def interval(panel,start,end):
    ts=panel["timestamps"].astype(np.int64)
    a=max(0,int(np.searchsorted(ts,start,side="right")-1))
    z=int(np.searchsorted(ts,end,side="right"))
    indices=np.arange(a,z)
    nxt=np.r_[ts[1:],c.END_TS][indices]
    weights=np.maximum(0,np.minimum(nxt,end)-np.maximum(ts[indices],start))
    assert int(weights.sum())==end-start
    return indices,weights


def main():
    panel=c.load_panel()
    ts=panel["timestamps"].astype(np.int64)
    masks={label:c.mask_below(panel,threshold) for label,threshold in [("zero",0),("lt100k",100000),("lt1m",1000000)]}
    groups={label:json.loads((c.OUT/f"episodes_{label}.json").read_text()) for label in masks}
    summary=json.loads((c.OUT/"summary.json").read_text())
    distributions=[]
    for label,episodes in groups.items():
        closed=[r for r in episodes if not r["right_censored"] and not r["left_censored"]]
        distributions.append(dict(condition=label,episodes=len(episodes),completed_episodes=len(closed),
             median_completed_duration_seconds=median(r["duration_until_sufficient_seconds"] for r in closed),
             maximum_completed_duration_seconds=max(r["duration_until_sufficient_seconds"] for r in closed),
             episodes_at_most_one_minute=sum(r["duration_in_window_seconds"]<=60 for r in episodes),
             episodes_at_most_one_hour=sum(r["duration_in_window_seconds"]<=3600 for r in episodes),
             episodes_at_least_24hours=sum(r["duration_in_window_seconds"]>=86400 for r in episodes)))
    c.csvsave("episode_duration_distribution.csv",distributions)

    periods=[]
    for days in [1,7,30,365]:
        start=c.END_TS-days*86400
        idx,weights=interval(panel,start,c.END_TS)
        for label,mask in masks.items():
            secs=int(weights[mask[idx]].sum())
            periods.append(dict(lookback_days=days,period_start_utc=c.utc(start),period_end_utc=c.utc(c.END_TS),condition=label,
                                observed_state_seconds=secs,period_seconds=days*86400,time_percent=str(D(secs)/(days*86400)*100),
                                overlapping_episodes=sum(r["start_timestamp"]<=c.END_TS and (r["next_sufficient_timestamp"] is None or r["next_sufficient_timestamp"]>start) for r in groups[label])))
    c.csvsave("lookback_prevalence.csv",periods)

    daily=[]
    for start in range(c.START_TS,c.END_TS,86400):
        end=start+86400
        idx,weights=interval(panel,start,end)
        row=dict(period_start_timestamp=start,period_start_utc=c.utc(start),period_end_timestamp=end,period_end_utc=c.utc(end),period_seconds=86400)
        for label,mask in masks.items():
            row[label+"_seconds"]=int(weights[mask[idx]].sum())
            row[label+"_percent"]=str(D(row[label+"_seconds"])/86400*100)
        daily.append(row)
    c.csvsave("daily_prevalence.csv",daily)

    current=next(r for r in summary["thresholds"] if r["condition"]=="lt100k")["current_episode"]
    begin=current["first_block"]-panel["first_block"]
    positive=(~masks["zero"])[begin:]
    changes=np.diff(np.r_[False,positive,False].astype(np.int8))
    starts=np.flatnonzero(changes==1)+begin
    lasts=np.flatnonzero(changes==-1)+begin-1
    reopenings=[]
    for a,z in zip(starts,lasts):
        a,z=int(a),int(z)
        local=np.lexsort((panel["cap_lo"][a:z+1],panel["cap_hi"][a:z+1]))
        peak=a+int(local[-1])
        nxt=z+1 if z+1<len(ts) else None
        duration=(int(ts[nxt]) if nxt is not None else c.END_TS)-int(ts[a])
        reopenings.append(dict(first_positive_block=panel["first_block"]+a,last_positive_block=panel["first_block"]+z,
                              start_utc=c.utc(ts[a]),last_utc=c.utc(ts[z]),next_zero_block=panel["first_block"]+nxt if nxt is not None else None,
                              next_zero_utc=c.utc(ts[nxt]) if nxt is not None else None,positive_block_count=z-a+1,
                              duration_until_zero_seconds=duration,
                              initial_positive_window_at_low_episode_start=a==begin,
                              previous_end_state_was_zero=bool(masks["zero"][a-1]) if a else None,
                              first_capacity_usds=c.at(panel,a)["capacity_usds"],peak_capacity_usds=c.at(panel,peak)["capacity_usds"],
                              peak_block=panel["first_block"]+peak,last_capacity_usds=c.at(panel,z)["capacity_usds"]))
    c.csvsave("current_low_episode_positive_windows.csv",reopenings)
    actual=[r for r in reopenings if r["previous_end_state_was_zero"]]
    pattern=dict(current_under100k_episode=current,positive_windows_including_initial=len(reopenings),
                 actual_reopenings_from_zero=len(actual),single_positive_block_reopenings=sum(r["positive_block_count"]==1 for r in actual),
                 total_positive_window_seconds=sum(r["duration_until_zero_seconds"] for r in reopenings),
                 peak_capacity_during_current_low_episode=max((D(r["peak_capacity_usds"]) for r in reopenings),default=D(0)),
                 last_positive_window=reopenings[-1] if reopenings else None,
                 interpretation="Reopenings refer to positive end-of-block states. Intrablock cash can appear and be consumed without any positive end state.")
    c.save("recent_pattern.json",pattern)
    make_plot(panel)
    report(summary,distributions,periods,pattern)
    print(json.dumps(dict(distributions=distributions,lookback=periods,recent_pattern=pattern),indent=2,default=str))


def make_plot(panel):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd
    h=pd.read_csv(c.OUT/"hourly_capacity.csv",dtype={"withdrawable_wei":str})
    times=pd.to_datetime(h.target_timestamp,unit="s",utc=True)
    values=h.withdrawable_wei.map(lambda s:float(D(s)/c.WAD))
    fig,axes=plt.subplots(2,1,figsize=(12,8))
    axes[0].plot(times,values,linewidth=.8,color="#235b78")
    axes[0].set_title("One-year hourly withdrawal-capacity snapshots")
    begin=int(np.searchsorted(panel["timestamps"],c.END_TS-7*86400,side="right")-1)
    idx=range(begin,len(panel["timestamps"]))
    recent=[float(D(c.number(panel,"cap",i))/c.WAD) for i in idx]
    axes[1].plot(pd.to_datetime(panel["timestamps"][begin:],unit="s",utc=True),recent,linewidth=.8,color="#235b78")
    axes[1].set_title("Last seven days, every block end state")
    for ax in axes:
        ax.set_yscale("symlog",linthresh=1)
        ax.axhline(100000,color="#b86d12",linestyle="--",linewidth=.9,label="100,000 USDS")
        ax.axhline(1000000,color="#8b2941",linestyle="--",linewidth=.9,label="1 million USDS")
        ax.set_ylabel("Global withdrawal capacity (USDS)")
        ax.grid(alpha=.2)
        ax.legend(loc="upper right",fontsize=8)
    fig.suptitle("stUSDS primary redemption capacity through 2026-11-19 03:37:11 UTC")
    fig.text(.02,.015,"Exact integer views. Zero is distinct from positive dust. Intrablock openings are outside this observation grid.",fontsize=9)
    fig.tight_layout(rect=(0,.04,1,.95))
    fig.savefig(c.OUT/"capacity_history.png",dpi=180)
    plt.close(fig)


def report(summary,distributions,periods,pattern):
    text=f'''# stUSDS withdrawal shortages through November 19\n\nThe panel covers **2025-11-19 03:37:11 through 2026-11-19 03:37:11 UTC**, ending at block **26,446,481**. It contains **{summary['exact_end_of_block_states_in_window']:,} end-of-block states** and an aligned **8,761-row hourly grid**. The existing validated full-year ledger was reused. Only **21,843 additional blocks** after November 16 were queried.\n\nThe current shortage is unusually persistent in this observation window. Capacity has remained below **100,000 USDS for 144.2267 hours**, since November 13 at 03:23:35 UTC. This is the year's longest such episode and the only one that lasts at least 24 hours. Capacity has remained below **1 million USDS for 166.57 hours**, since November 12 at 05:02:59 UTC. Both episodes remain open at the cutoff.\n\nStrict zero is a separate condition. The latest exact-zero spell starts November 18 at 22:05:59 UTC and lasts **5.52 hours** to the cutoff. The last positive end state, twelve seconds earlier, had only **0.070001621489078737 USDS** available. The longest exact-zero spell in the year lasted **32.94 hours**, beginning November 14 at 10:26:47 UTC.\n\n| Condition | Episodes | Fraction of carried-forward block time | Longest observed episode |\n|---|---:|---:|---:|\n'''
    for r in summary["thresholds"]:
        text+=f"| {r['condition']} | {r['episodes']} | {D(r['time_fraction'])*100:.5f}% | {r['longest_episode']['duration_in_window_hours']:.5f} hours |\n"
    text+='''\n| Lookback | Exact zero | Below 100,000 USDS | Below 1 million USDS |\n|---|---:|---:|---:|\n'''
    for days in [1,7,30,365]:
        vals={r["condition"]:D(r["time_percent"]) for r in periods if r["lookback_days"]==days}
        text+=f"| {days} days | {vals['zero']:.5f}% | {vals['lt100k']:.5f}% | {vals['lt1m']:.5f}% |\n"
    text+=f'''\nWithin the ongoing below-100k episode, there are **{pattern['actual_reopenings_from_zero']} reopenings from exact zero**. **{pattern['single_positive_block_reopenings']} last only one positive block**. The largest positive capacity inside this episode is **{D(pattern['peak_capacity_during_current_low_episode']):,.6f} USDS**. A small positive reading therefore should not be described as recovery of large-size redemption liquidity. The [positive-window table](current_low_episode_positive_windows.csv) preserves every opening, size and duration.\n\nThe last end state supporting at least 100,000 USDS was block 26,403,325 on November 13 at 03:23:23 UTC, with **999,352.710647508888604633 USDS**. The last state supporting at least 1 million USDS was block 26,396,642 on November 12 at 05:02:47 UTC, with **2,109,880.442732588051642558 USDS**. These are contract-wide upper bounds at observed states. A particular holder also needs sufficient shares and must compete with other users.\n\n![Withdrawal capacity across the year and the last week](capacity_history.png)\n\nThe collector uses the previously validated Multicall containing `maxWithdraw`, `maxRedeem`, exact accrued `chi` and block timestamp. It increases only a synthetic holder's share-balance mapping entry in an ephemeral `eth_call` override. Total supply, debt, rates, auction amounts and all actual liquidity remain historical. This removes the individual holder cap and exposes global redemption capacity. Forty-five direct view/header checks verify the old/new seam, incremental samples and new episode boundaries. The original ledger's independent arithmetic and storage checks are retained by reference.\n\nAn exact-zero state means `maxWithdraw == 0` in integer USDS wei. Positive dust is retained separately. Each episode starts at the first qualifying block end and ends when a later block end no longer satisfies the condition. Its endpoints are inclusive. Open episodes are right-censored at the common cutoff. Duration statistics carry each observation forward to the next block timestamp and clip the interval to the requested year. The final point contributes no duration. These percentages describe that explicit observation convention.\n\nThe yearly count does not treat hourly samples as exhaustive. Every block is inspected, so brief reopenings can split episodes even when the hourly chart never shows them. Separate one-hour-gap clusters group nearby episodes for description. Clusters do not replace strict episodes or assert uninterrupted unavailability.\n\nEnd-of-block zero also does not prove zero availability between transactions or inside a transaction. Deposits, repayments, borrowing and withdrawals can pass funds through the system and leave zero capacity when the block finishes. The panel does not identify transaction priority or establish that an outside holder could capture those temporary funds. Flow events and transaction ordering require separate evidence.\n\n[hourly_capacity.csv](hourly_capacity.csv) is the canonical join for other components. It uses the last block at or before each exact hourly UTC target, with target and actual block timestamps and lag recorded. Read `withdrawable_wei`, `max_redeem_shares_wei` and `chi_ray` as exact integers or strings. `regime_100k` separates `zero`, `positive_below_100k` and `at_least_100k`. [Threshold episodes](episodes_lt100k.csv), [zero episodes](episodes_zero.csv), [million-size episodes](episodes_lt1m.csv), [lookback prevalence](lookback_prevalence.csv), [daily prevalence](daily_prevalence.csv), [summary](summary.json) and [validation](validation.json) provide the derived results.\n\nRun `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python data/history/stusds-shortages-2026-11-19/capacity/capture.py` from the repository root. Run `analyze.py` from the same folder path to regenerate this note and figure offline. The compressed incremental ledger is retained locally. Original [block-state chunks](../../../../data/backtest/episodes/state_chunks) and their [method](../../../../reports/backtest_episode_method.md) remain the historical source. If the optional original index cache is absent, the script rebuilds an index inside this output directory from those chunks without re-querying the chain.\n'''
    (c.OUT/"METHOD.md").write_text(text)


if __name__=="__main__":
    main()
