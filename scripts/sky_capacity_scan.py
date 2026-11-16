"""Every-block, size-dependent global redemption shortages over one year.

Scans every hourly <1m-USDS candidate plus adjacent hours. All <10k and <100k
episodes are a subset. Retains exact raw wei capacities; no funds are moved.
"""
import gzip
import json
import math
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from sky_zero_scan import fetch_chunk, utc
from sky_collect import ROOT,OUT,ResearchRpc,WAD


def clean(value):
    if isinstance(value,float) and math.isnan(value):return None
    if isinstance(value,dict):return {k:clean(v) for k,v in value.items()}
    if isinstance(value,list):return [clean(v) for v in value]
    return value


def main():
    h=pd.read_csv(OUT/'sky_hourly_1y.csv');ep=pd.read_csv(OUT/'sky_liquidity_episodes_1y.csv')
    ep=ep[ep.threshold_usds==1000000].sort_values('sampled_span_hours',ascending=False)
    cache=OUT/'sky_capacity_scan';cache.mkdir(exist_ok=True)
    r=ResearchRpc(timeout=120);all_runs=[];scanned=0;recent=[]
    recent_start=int(h.iloc[-95].block)
    for n,row in enumerate(ep.itertuples()):
        lo,hi=int(row.enclosing_start_block),int(row.enclosing_end_block)
        path=cache/f'{lo}_{hi}.csv.gz'
        if path.exists():
            with gzip.open(path,'rt') as f:values=[tuple(map(int,line.strip().split(','))) for line in f if not line.startswith('block')]
            assert len(values)==hi-lo+1
        else:
            values=[];chunks=[list(range(a,min(hi+1,a+300))) for a in range(lo,hi+1,300)]
            with ThreadPoolExecutor(max_workers=8) as pool:
                for v in pool.map(fetch_chunk,chunks):values.extend(v)
            with gzip.open(path,'wt') as f:
                f.write('block,withdrawable_wei\n');f.writelines(f'{b},{v}\n' for b,v in values)
        scanned+=len(values)
        recent.extend((b,v) for b,v in values if b>=recent_start)
        for threshold in [10000,100000,1000000]:
            first=None
            for i,(b,cap) in enumerate(values+[(hi+1,10**40)]):
                if cap<threshold*WAD and first is None:first=b
                if cap>=threshold*WAD and first is not None:
                    last=b-1;start_ts=r.timestamp(first);end_ts=r.timestamp(last)
                    next_ts=r.timestamp(b) if b<=hi else None
                    all_runs.append({'threshold_usds':threshold,'first_block':first,'last_block':last,
                        'next_sufficient_block':b if b<=hi else None,'start_utc':utc(start_ts),
                        'last_utc':utc(end_ts),'next_sufficient_utc':utc(next_ts) if next_ts is not None else None,
                        'observed_span_hours':(end_ts-start_ts)/3600,
                        'duration_until_sufficient_hours':(next_ts-start_ts)/3600 if next_ts is not None else None,
                        'left_censored':first==int(h.iloc[0].block),'right_censored':last==int(h.iloc[-1].block),
                        'block_count':last-first+1})
                    first=None
        print(f'size episode {n+1}/{len(ep)} blocks={len(values)} total={scanned}',flush=True)
        pd.DataFrame(all_runs).drop_duplicates(['threshold_usds','first_block','last_block']).to_csv(OUT/'sky_exact_size_runs_1y.csv',index=False)
    runs=pd.DataFrame(all_runs).drop_duplicates(['threshold_usds','first_block','last_block'])
    longest={str(th):runs[runs.threshold_usds==th].sort_values('observed_span_hours',ascending=False).iloc[0].to_dict() for th in [10000,100000,1000000]}
    summary={'scanned_end_of_block_states':scanned,'hourly_under_1m_candidate_episodes':len(ep),
        'longest_runs':longest,'max_hourly_grid_gap_hours':float(h.timestamp.diff().max()/3600),
        'coverage_method':'Every block in each hourly <1m run plus neighbors; any unscanned below-threshold run cannot exceed one grid gap.',
        'limitation':'Global end-of-block capacity, not a guarantee of priority or a specific holder execution. Intrablock openings are not measured.'}
    if recent:
        last93=[(b,v) for b,v in recent if b>=int(h.iloc[-94].block)]
        summary['latest_93_hours']={'start_block':int(h.iloc[-94].block),'end_block':int(h.iloc[-1].block),
            'blocks_observed':len(set(b for b,v in last93)),
            'max_capacity_usds':max(v for b,v in last93)/WAD,
            'positive_capacity_blocks':sum(v>0 for b,v in last93)}
    summary=clean(summary)
    (OUT/'sky_exact_size_summary_1y.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    print(json.dumps(summary,indent=2,allow_nan=False),flush=True)


if __name__=='__main__':main()
