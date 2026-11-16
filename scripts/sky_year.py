"""One-year hourly credit/withdrawal history and duration bounds.

Preserves the original 30-day artifacts. Run after parent builds blocks_1y.csv.
"""
import json
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from sky_collect import ROOT, RAW, OUT, state, ResearchRpc, collect_events


def episodes(h,threshold):
    z=(h.withdrawable_usds<=0) if threshold==0 else (h.withdrawable_usds<threshold)
    runs=[];begin=None
    for i,val in enumerate(z.tolist()+[False]):
        if val and begin is None:begin=i
        if not val and begin is not None:
            end=i-1;before=max(0,begin-1);after=min(len(h)-1,end+1)
            runs.append({'threshold_usds':threshold,'first_sample':h.iloc[begin].datetime_utc,
                'last_sample':h.iloc[end].datetime_utc,'first_block':int(h.iloc[begin].block),
                'last_block':int(h.iloc[end].block),'first_index':begin,'last_index':end,
                'sample_count':end-begin+1,'sampled_span_hours':(h.iloc[end].timestamp-h.iloc[begin].timestamp)/3600,
                'enclosing_start_block':int(h.iloc[before].block),'enclosing_end_block':int(h.iloc[after].block),
                'enclosing_upper_bound_hours':(h.iloc[after].timestamp-h.iloc[before].timestamp)/3600,
                'left_censored':begin==0,'right_censored':end==len(h)-1})
            begin=None
    return runs


def main():
    blocks=pd.read_csv(ROOT/'data/blocks_1y.csv');states=[];raw=[]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for i,(d,x) in enumerate(pool.map(state,blocks.to_dict('records'))):
            states.append(d);raw.append(x)
            if i%1000==0:print('annual hourly',i,flush=True)
    h=pd.DataFrame(states);h.to_csv(OUT/'sky_hourly_1y.csv',index=False)
    (RAW/'sky_hourly_reads_1y.json').write_text(json.dumps(raw,separators=(',',':')))
    runs=[r for threshold in [0,10000,100000,1000000] for r in episodes(h,threshold)]
    pd.DataFrame(runs).to_csv(OUT/'sky_liquidity_episodes_1y.csv',index=False)
    longest={str(t):max([r for r in runs if r['threshold_usds']==t],key=lambda r:r['sampled_span_hours']) for t in [0,10000,100000,1000000]}
    (OUT/'sky_year_summary.json').write_text(json.dumps({'longest_hourly_sampled_episodes':longest,
        'zero_sample_count':int((h.withdrawable_usds==0).sum()),'hourly_samples':len(h),
        'zero_episode_count':sum(r['threshold_usds']==0 for r in runs),
        'minimum_liquidity_usds':h.withdrawable_usds.min(),'maximum_liquidity_usds':h.withdrawable_usds.max(),
        'liquidation_stopped_values':sorted(h.auction_stopped.unique().tolist())},indent=2))
    print(json.dumps(longest,indent=2),flush=True)
    ev=collect_events(ResearchRpc(timeout=120),int(blocks.block.iloc[0])+1,int(blocks.block.iloc[-1]),'_1y')
    summary_path=OUT/'sky_year_summary.json';summary=json.loads(summary_path.read_text())
    summary['annual_event_counts']=ev.event.value_counts().to_dict()
    summary['annual_flow_totals']=ev.groupby('event').amount.sum().to_dict()
    summary_path.write_text(json.dumps(summary,indent=2,allow_nan=False))
    print('annual events',len(ev),flush=True)


if __name__=='__main__':main()
