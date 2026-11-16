"""Resolve every hourly-zero candidate to block-by-block end-of-block states.

An eth_call state override gives a synthetic owner a very large stUSDS share
balance. Nothing else changes: global supply, chi, rates, debt and auctions retain
historical chain values. maxWithdraw then exposes the global withdrawal cap.
The mapping slot is checked against a real holder, and sample results are checked
against independently reconstructed exact integer arithmetic from raw hourly reads.
These are read-only simulations, never transactions or persistent state writes.
"""
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
import pandas as pd
from eth_abi import encode
from eth_utils import keccak
from common.rpc import calldata
from sky_collect import ROOT,RAW,OUT,C,ResearchRpc,RAY,WAD,rpow,MORPHO

OWNER='0x000000000000000000000000000000000000dEaD'
SLOT='0x'+keccak(encode(['address','uint256'],[OWNER,2])).hex()
VALUE='0x'+(10**35).to_bytes(32,'big').hex()
STUSDS=C['STUSDS']
CALL={'to':STUSDS,'data':calldata('maxWithdraw(address)',[OWNER])}
OVERRIDE={STUSDS:{'stateDiff':{SLOT:VALUE}}}


def fetch_chunk(blocks):
    r=ResearchRpc(timeout=120)
    out=r.batch([('eth_call',[CALL,hex(b),OVERRIDE]) for b in blocks])
    if any(x is None for x in out):raise ValueError('Missing archive withdrawal observation')
    return [(b,int(x,16)) for b,x in zip(blocks,out)]


def utc(ts):return datetime.fromtimestamp(ts,timezone.utc).isoformat()


def validate(h):
    r=ResearchRpc(timeout=120)
    raw=json.loads((RAW/'sky_hourly_reads_1y.json').read_text())
    samples=sorted(set([0,len(h)-1]+list(range(0,len(h),max(1,len(h)//50)))))
    evidence=[]
    for i in samples:
        b=int(h.iloc[i].block);x=raw[i]['reads'];ts=raw[i]['timestamp']
        # Confirm actual mapping storage layout, not merely assumed source layout.
        holder_slot='0x'+keccak(encode(['address','uint256'],[MORPHO,2])).hex()
        actual=int(r.req('eth_getStorageAt',[STUSDS,holder_slot,hex(b)]),16)
        assert actual==x['check_holder_balance']
        supply_storage=int(r.req('eth_getStorageAt',[STUSDS,'0x1',hex(b)]),16)
        assert supply_storage==x['total_supply']
        chi=rpow(x['str'],ts-x['rho'])*x['chi']//RAY
        art,rate,*_=x['vat_ilk'];duty,rho=x['jug_ilk']
        rate=rpow(duty+x['jug_base'],ts-rho)*rate//RAY
        expected=max(0,x['total_supply']*chi-art*rate-x['auction_due'])//RAY
        observed=fetch_chunk([b])[0][1]
        assert expected==observed,(b,expected,observed)
        assert x['check_holder_max_withdraw']==min(expected,actual*chi//RAY)
        evidence.append({'block':b,'global_capacity_wei':str(observed),'actual_holder_shares_wei':str(actual),'passed':True})
    (RAW/'sky_zero_override_validation.json').write_text(json.dumps({'synthetic_owner':OWNER,
        'balance_mapping_slot':2,'override_storage_key':SLOT,'override_balance_wei':str(10**35),
        'method':'read-only eth_call stateDiff, one owner balance only','checks':evidence},indent=2))


def main():
    h=pd.read_csv(OUT/'sky_hourly_1y.csv');ep=pd.read_csv(OUT/'sky_liquidity_episodes_1y.csv')
    ep=ep[ep.threshold_usds==0].sort_values('sampled_span_hours',ascending=False)
    cache=OUT/'sky_zero_scan';cache.mkdir(exist_ok=True)
    validate(h);r=ResearchRpc(timeout=120);all_runs=[];scanned=0
    for n,row in enumerate(ep.itertuples()):
        lo,hi=int(row.enclosing_start_block),int(row.enclosing_end_block)
        path=cache/f'{lo}_{hi}.csv.gz'
        if path.exists():
            with gzip.open(path,'rt') as f:values=[tuple(map(int,line.strip().split(','))) for line in f if not line.startswith('block')]
            assert len(values)==hi-lo+1
        else:
            values=[]
            chunks=[list(range(a,min(hi+1,a+300))) for a in range(lo,hi+1,300)]
            with ThreadPoolExecutor(max_workers=8) as pool:
                for v in pool.map(fetch_chunk,chunks):values.extend(v)
            with gzip.open(path,'wt') as f:
                f.write('block,withdrawable_wei\n');f.writelines(f'{b},{v}\n' for b,v in values)
        scanned+=len(values);first=None
        for i,(b,cap) in enumerate(values+[(hi+1,1)]):
            if cap==0 and first is None:first=b
            if cap!=0 and first is not None:
                last=b-1;start_ts=r.timestamp(first);end_ts=r.timestamp(last)
                next_ts=r.timestamp(b) if b<=int(h.iloc[-1].block) else None
                all_runs.append({'first_zero_block':first,'last_zero_block':last,
                    'next_positive_block':b if b<=hi else None,'start_utc':utc(start_ts),
                    'last_zero_utc':utc(end_ts),'next_positive_utc':utc(next_ts) if next_ts is not None else None,
                    'zero_observed_span_hours':(end_ts-start_ts)/3600,
                    'duration_until_positive_hours':(next_ts-start_ts)/3600 if next_ts is not None else None,
                    'left_censored':first==int(h.iloc[0].block),'right_censored':last==int(h.iloc[-1].block),
                    'zero_block_count':last-first+1})
                first=None
        print(f'zero episode {n+1}/{len(ep)} blocks={len(values)} total={scanned}',flush=True)
        pd.DataFrame(all_runs).drop_duplicates(['first_zero_block','last_zero_block']).to_csv(OUT/'sky_exact_zero_runs_1y.csv',index=False)
    runs=pd.DataFrame(all_runs).drop_duplicates(['first_zero_block','last_zero_block']).sort_values('zero_observed_span_hours',ascending=False)
    maxgap=float(h.timestamp.diff().max()/3600)
    summary={'scanned_end_of_block_states':scanned,'hourly_zero_candidate_episodes':len(ep),
        'exact_zero_runs':len(runs),'longest_run':runs.iloc[0].to_dict(),
        'maximum_hourly_grid_gap_hours':maxgap,
        'global_longest_proved_within_window':bool(runs.iloc[0].zero_observed_span_hours>maxgap),
        'coverage_method':'Every block in every hourly-zero run plus neighboring hourly samples. Any unscanned zero episode is bounded by the hourly sampling gap.',
        'limitation':'End-of-block capacity only; does not observe transient liquidity between transactions within one block. Window-boundary censoring remains explicit.'}
    (OUT/'sky_exact_zero_summary_1y.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':main()
