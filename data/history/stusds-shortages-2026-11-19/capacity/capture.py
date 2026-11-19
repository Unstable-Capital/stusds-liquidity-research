#!/usr/bin/env python3
"""Extend the verified stUSDS block ledger, then export a common annual grid.

Only post-November16 blocks are queried. Original source files remain unchanged.
"""
import csv
import gzip
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import numpy as np
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts import backtest_episodes as previous

D=Decimal
getcontext().prec=65
WAD=10**18
RAY=10**27
MASK=(1<<64)-1
END_BLOCK=26446481
START_TS=int(datetime(2025,11,19,3,37,11,tzinfo=timezone.utc).timestamp())
END_TS=int(datetime(2026,11,19,3,37,11,tzinfo=timezone.utc).timestamp())
OLD_INDEX=ROOT/"data/backtest/episodes/cache/state_index.npz"
KEYS=["timestamps","cap_lo","cap_hi","redeem_lo","redeem_hi","chi_lo","chi_hi"]


def utc(ts):
    return datetime.fromtimestamp(int(ts),timezone.utc).isoformat()


def save(name,value):
    (OUT/name).write_text(json.dumps(value,indent=2,default=str)+"\n")


def csvsave(name,rows):
    if not rows:
        (OUT/name).write_text("")
        return
    with (OUT/name).open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def extend():
    path=OUT/"incremental_states.csv.gz"
    lo=previous.LAST+1
    if path.exists():
        with gzip.open(path,"rt") as f:
            next(f)
            rows=[tuple(map(int,line.strip().split(","))) for line in f]
    else:
        rows=[]
        batches=[list(range(a,min(a+300,END_BLOCK+1))) for a in range(lo,END_BLOCK+1,300)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            for part in pool.map(previous.fetch,batches):
                rows.extend(part)
        temp=OUT/"incremental_states.csv.gz.tmp"
        with gzip.open(temp,"wt",compresslevel=3) as f:
            f.write("block,timestamp,withdrawable_wei,max_redeem_shares_wei,chi_ray\n")
            f.writelines(",".join(map(str,r))+"\n" for r in rows)
        temp.replace(path)
    assert [r[0] for r in rows]==list(range(lo,END_BLOCK+1))
    assert rows[-1][1]==END_TS
    save("incremental_manifest.json",dict(first_block=lo,last_block=END_BLOCK,states=len(rows),
         first_timestamp=rows[0][1],last_timestamp=rows[-1][1],compressed_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
         prior_ledger_last_block=previous.LAST,call=previous.CALL,override=previous.OVERRIDE,
         method="Existing independently validated four-view Multicall, with only a synthetic holder share balance overridden"))
    return rows


def load_panel():
    """Return exact arrays for the old ledger plus the isolated incremental file."""
    index_path=OLD_INDEX
    if not index_path.exists():
        old_cache=previous.CACHE
        try:
            previous.CACHE=OUT/"cache"
            rebuilt=previous.StateIndex()
            del rebuilt
            index_path=previous.CACHE/"state_index.npz"
        finally:
            previous.CACHE=old_cache
    with np.load(index_path,allow_pickle=False) as archive:
        first=int(archive["first_block"])
        last=int(archive["last_block"])
        assert first==previous.FIRST and last==previous.LAST
        old={k:archive[k] for k in KEYS}
    path=OUT/"incremental_states.csv.gz"
    with gzip.open(path,"rt") as f:
        next(f)
        rows=[tuple(map(int,line.strip().split(","))) for line in f]
    assert [r[0] for r in rows]==list(range(last+1,END_BLOCK+1))
    new={"timestamps":np.array([r[1] for r in rows],dtype=np.uint32)}
    for name,col in [("cap",2),("redeem",3),("chi",4)]:
        new[name+"_lo"]=np.array([r[col]&MASK for r in rows],dtype=np.uint64)
        new[name+"_hi"]=np.array([r[col]>>64 for r in rows],dtype=np.uint64)
    panel={k:np.concatenate([old[k],new[k]]) for k in KEYS}
    panel.update(first_block=first,last_block=END_BLOCK,index_source_path=str(index_path))
    assert len(panel["timestamps"])==END_BLOCK-first+1
    assert np.all(np.diff(panel["timestamps"].astype(np.int64))>0)
    return panel


def number(panel,key,index):
    return (int(panel[key+"_hi"][index])<<64)+int(panel[key+"_lo"][index])


def at(panel,index):
    ts=int(panel["timestamps"][index])
    cap=number(panel,"cap",index)
    chi=number(panel,"chi",index)
    return dict(block=panel["first_block"]+int(index),block_timestamp=ts,block_utc=utc(ts),
                withdrawable_wei=str(cap),max_redeem_shares_wei=str(number(panel,"redeem",index)),chi_ray=str(chi),
                capacity_usds=str(D(cap)/WAD),nav_usds_per_stusds=str(D(chi)/RAY),
                is_zero=cap==0,below_100k=cap<100000*WAD,below_1m=cap<1000000*WAD,
                regime_100k="zero" if cap==0 else "positive_below_100k" if cap<100000*WAD else "at_least_100k")


def mask_below(panel,threshold):
    if threshold==0:
        return (panel["cap_hi"]==0)&(panel["cap_lo"]==0)
    value=threshold*WAD
    hi,lo=value>>64,value&MASK
    return (panel["cap_hi"]<hi)|((panel["cap_hi"]==hi)&(panel["cap_lo"]<lo))


def hourly(panel):
    targets=np.arange(START_TS,END_TS+1,3600,dtype=np.int64)
    idx=np.searchsorted(panel["timestamps"],targets,side="right")-1
    assert len(targets)==8761 and idx.min()>=0
    rows=[dict(target_timestamp=int(t),target_utc=utc(t),**at(panel,int(i)),lag_seconds=int(t)-int(panel["timestamps"][i])) for t,i in zip(targets,idx)]
    assert rows[-1]["block"]==END_BLOCK
    csvsave("hourly_capacity.csv",rows)
    save("hourly_manifest.json",dict(start_utc=utc(START_TS),end_utc=utc(END_TS),rows=len(rows),
         first_block=rows[0]["block"],last_block=rows[-1]["block"],maximum_lag_seconds=max(r["lag_seconds"] for r in rows),
         timestamp_rule="Last observed Ethereum block at or before each exact hourly UTC target",integer_columns=["withdrawable_wei","max_redeem_shares_wei","chi_ray"],
         original_index=str(Path(panel["index_source_path"]).relative_to(ROOT)),original_index_sha256=hashlib.sha256(Path(panel["index_source_path"]).read_bytes()).hexdigest(),
         original_validation="data/backtest/episodes/validation.json",original_override_validation="data/raw/sky_zero_override_validation.json"))
    print("HOURLY_READY",len(rows),rows[0]["block"],rows[-1]["block"],flush=True)
    return rows


def episode_rows(panel,threshold,label):
    mask=mask_below(panel,threshold)
    transitions=np.diff(np.r_[False,mask,False].astype(np.int8))
    starts=np.flatnonzero(transitions==1)
    ends=np.flatnonzero(transitions==-1)-1
    timestamps=panel["timestamps"]
    rows=[]
    for a,z in zip(starts,ends):
        a,z=int(a),int(z)
        next_index=z+1 if z+1<len(timestamps) else None
        ts,last_ts=int(timestamps[a]),int(timestamps[z])
        next_ts=int(timestamps[next_index]) if next_index is not None else None
        if (next_ts is not None and next_ts<=START_TS) or ts>END_TS:
            continue
        window_start=max(ts,START_TS)
        window_end=min(next_ts,END_TS) if next_ts is not None else END_TS
        row=dict(episode_id=f"{label}_b{panel['first_block']+a}",condition="capacity_exactly_zero" if threshold==0 else f"capacity_strictly_below_{threshold}_USDS",
                 threshold_usds=threshold,first_block=panel["first_block"]+a,last_block=panel["first_block"]+z,
                 next_sufficient_block=panel["first_block"]+next_index if next_index is not None else None,
                 start_timestamp=ts,last_timestamp=last_ts,next_sufficient_timestamp=next_ts,
                 start_utc=utc(ts),last_utc=utc(last_ts),next_sufficient_utc=utc(next_ts) if next_ts is not None else None,
                 first_capacity_usds=at(panel,a)["capacity_usds"],last_capacity_usds=at(panel,z)["capacity_usds"],
                 next_sufficient_capacity_usds=at(panel,next_index)["capacity_usds"] if next_index is not None else None,
                 observed_span_seconds=last_ts-ts,observed_span_hours=(last_ts-ts)/3600,
                 duration_until_sufficient_seconds=next_ts-ts if next_ts is not None else None,
                 duration_in_window_seconds=max(0,window_end-window_start),duration_in_window_hours=max(0,window_end-window_start)/3600,
                 left_censored=ts<START_TS or a==0,right_censored=next_index is None,
                 block_count=z-a+1,measurement="Exact integer contract view at every block end")
        rows.append(row)
    csvsave(f"episodes_{label}.csv",rows)
    save(f"episodes_{label}.json",rows)
    return rows


def clusters(rows,label,gap=3600):
    out=[]
    for row in rows:
        if out and out[-1]["next_sufficient_timestamp"] is not None and row["start_timestamp"]-out[-1]["next_sufficient_timestamp"]<=gap:
            g=out[-1]
            g.update(last_block=row["last_block"],last_utc=row["last_utc"],last_timestamp=row["last_timestamp"],
                     next_sufficient_timestamp=row["next_sufficient_timestamp"],right_censored=row["right_censored"])
            g["episodes"]+=1
            g["episode_ids"].append(row["episode_id"])
            g["strict_episode_seconds_in_window"]+=row["duration_in_window_seconds"]
        else:
            out.append(dict(cluster_id=f"{label}_cluster_b{row['first_block']}",first_block=row["first_block"],last_block=row["last_block"],
                            start_timestamp=row["start_timestamp"],start_utc=row["start_utc"],last_timestamp=row["last_timestamp"],last_utc=row["last_utc"],
                            next_sufficient_timestamp=row["next_sufficient_timestamp"],right_censored=row["right_censored"],episodes=1,
                            strict_episode_seconds_in_window=row["duration_in_window_seconds"],episode_ids=[row["episode_id"]]))
    for g in out:
        end=min(END_TS,g["next_sufficient_timestamp"]) if g["next_sufficient_timestamp"] is not None else END_TS
        g["cluster_span_in_window_seconds"]=end-max(START_TS,g["start_timestamp"])
        g["reopening_gap_seconds_in_window"]=g["cluster_span_in_window_seconds"]-g["strict_episode_seconds_in_window"]
    save(f"clusters_{label}_gap_1h.json",dict(maximum_reopening_gap_seconds=gap,clusters=out,
         meaning="Descriptive grouping of brief end-of-block reopenings. Distinct from strict shortage episodes and intrablock liquidity."))
    return out


def summarize(panel,groups):
    ts=panel["timestamps"].astype(np.int64)
    next_ts=np.r_[ts[1:],END_TS]
    weights=np.maximum(0,np.minimum(next_ts,END_TS)-np.maximum(ts,START_TS))
    assert int(weights.sum())==END_TS-START_TS
    in_window=(ts>=START_TS)&(ts<=END_TS)
    summary=[]
    for threshold,label in [(0,"zero"),(100000,"lt100k"),(1000000,"lt1m")]:
        mask=mask_below(panel,threshold)
        rows=groups[label]
        positives=np.flatnonzero((~mask)&(ts<=END_TS))
        last_sufficient=int(positives[-1]) if len(positives) else None
        seconds=int(weights[mask].sum())
        summary.append(dict(condition=label,threshold_usds=threshold,episodes=len(rows),
             below_condition_block_count=int((mask&in_window).sum()),observed_block_count=int(in_window.sum()),
             block_fraction=str(D(int((mask&in_window).sum()))/int(in_window.sum())),
             step_duration_seconds=seconds,step_duration_hours=str(D(seconds)/3600),
             time_fraction=str(D(seconds)/(END_TS-START_TS)),longest_episode=max(rows,key=lambda r:r["duration_in_window_seconds"]) if rows else None,
             current_episode=rows[-1] if rows and rows[-1]["right_censored"] else None,
             last_sufficient_state=at(panel,last_sufficient) if last_sufficient is not None else None))
    zero=mask_below(panel,0)
    under100k=mask_below(panel,100000)
    under1m=mask_below(panel,1000000)
    regimes=[("zero",zero),("positive_below100k",under100k&~zero),("100k_to_below1m",under1m&~under100k),("at_least1m",~under1m)]
    regime_rows=[dict(regime=name,block_count=int((mask&in_window).sum()),step_seconds=int(weights[mask].sum()),
                      time_fraction=str(D(int(weights[mask].sum()))/(END_TS-START_TS))) for name,mask in regimes]
    assert sum(r["step_seconds"] for r in regime_rows)==END_TS-START_TS
    dust=mask_below(panel,1)&~zero
    result=dict(window_start_utc=utc(START_TS),window_end_utc=utc(END_TS),window_seconds=END_TS-START_TS,
                exact_end_of_block_states_in_window=int(in_window.sum()),ledger_first_block=panel["first_block"],ledger_last_block=END_BLOCK,
                hourly_rows=8761,thresholds=summary,exclusive_regimes=regime_rows,
                positive_capacity_below_one_usds_block_count=int((dust&in_window).sum()),
                positive_capacity_below_one_usds_step_seconds=int(weights[dust].sum()),
                final_state=at(panel,len(ts)-1),
                duration_convention="Each observed end-of-block state is carried forward over [block timestamp, next block timestamp), clipped to the exact requested year. Final endpoint has zero duration.",
                intrablock_scope="Transaction-internal and between-transaction openings are not observed by end-of-block calls. Zero endpoint capacity can coexist with deposits and withdrawals inside that block.")
    save("summary.json",result)
    csvsave("regime_prevalence.csv",regime_rows)
    return result


def validate(panel,groups):
    rpc=ResearchRpc(timeout=45)
    points={previous.LAST,previous.LAST+1,END_BLOCK}
    points.update(range(previous.LAST+1,END_BLOCK+1,1000))
    for rows in groups.values():
        for row in rows:
            if row["first_block"]>previous.LAST:
                points.update([row["first_block"]-1,row["first_block"]])
            if row["next_sufficient_block"] and row["next_sufficient_block"]>previous.LAST:
                points.update([row["last_block"],row["next_sufficient_block"]])
    checks=[]
    for block in sorted(points):
        i=block-panel["first_block"]
        state=at(panel,i)
        header=rpc.req("eth_getBlockByNumber",[hex(block),False])
        assert int(header["timestamp"],16)==state["block_timestamp"]
        reads=rpc.batch([("eth_call",[{"to":a,"data":calldata(sig,args)},hex(block),previous.OVERRIDE]) for a,sig,args in previous.SPECS[:3]])
        expected=[int(state[k]) for k in ["withdrawable_wei","max_redeem_shares_wei","chi_ray"]]
        assert all(v is not None for v in reads) and list(map(lambda v:int(v,16),reads))==expected
        assert expected[1]*expected[2]//RAY<=expected[0]
        checks.append(dict(block=block,block_hash=header["hash"],timestamp=state["block_timestamp"],values_match=True))
    save("validation.json",dict(old_ledger_validation="data/backtest/episodes/validation.json",new_direct_view_and_header_checks=checks,
         gap_free_integer_block_sequence=True,strictly_increasing_timestamps=True,interval_weights_sum_to_exact_year=True,
         no_missing_read_treated_as_zero=True,original_ledger_unchanged=True))


def main():
    rpc=ResearchRpc()
    assert rpc.verify_chain()==1
    snap=json.loads((OUT/"snapshot.json").read_text())
    assert rpc.req("eth_getBlockByNumber",[hex(END_BLOCK),False])["hash"]==snap["block_hash"]
    extend()
    panel=load_panel()
    hourly(panel)
    groups={label:episode_rows(panel,threshold,label) for threshold,label in [(0,"zero"),(100000,"lt100k"),(1000000,"lt1m")]}
    for label,rows in groups.items():
        clusters(rows,label)
    summary=summarize(panel,groups)
    validate(panel,groups)
    print("COMPLETE",json.dumps({r["condition"]:{"episodes":r["episodes"],"time_fraction":r["time_fraction"],"current_episode":r["current_episode"]} for r in summary["thresholds"]}),flush=True)


if __name__=="__main__":
    main()
