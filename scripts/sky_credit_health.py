"""Daily per-borrower collateral health over the full year.

Candidates include every indebted urn at the beginning/end and every Draw-event
urn in between. At every daily sample, their normalized debt must sum exactly to
the Vat ilk's Art, so an incomplete inventory fails rather than understates risk.
"""
import json
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from eth_abi import decode
from common.rpc import calldata
from sky_collect import ROOT,RAW,OUT,C,ILK,ResearchRpc,RAY,WAD,RAD,rpow,topic,read_log_json

r=ResearchRpc(timeout=120)
h=pd.read_csv(OUT/'sky_hourly_1y.csv');raw=json.loads((RAW/'sky_hourly_reads_1y.json').read_text())
u=pd.read_csv(OUT/'sky_urns.csv');urns=u.to_dict('records');first=int(h.block.iloc[0])
start=r.call_many([(C['MCD_VAT'],'urns(bytes32,address)',[ILK,x['urn']],['uint256','uint256']) for x in urns],block=first)
assert all(x is not None for x in start)
ids={x['urn'] for x,v in zip(urns,start) if v[1]>0}|set(u[u.debt_usds>0].urn)
lookup={(x['owner'].lower(),int(x['urn_index'])):x['urn'] for x in urns}
draw=topic('Draw(address,uint256,address,uint256)')
for e in read_log_json(RAW/'sky_engine_logs_1y.json'):
    if e['topics'][0]==draw:ids.add(lookup[('0x'+e['topics'][1][-40:].lower(),int(e['topics'][2],16))])
candidates=sorted(ids)


def one(i):
    r=ResearchRpc(timeout=120);row=h.iloc[i];b=int(row.block);ts=int(row.timestamp);x=raw[i]['reads']
    vals=r.call_many([(C['MCD_VAT'],'urns(bytes32,address)',[ILK,a],['uint256','uint256']) for a in candidates],block=b)
    assert all(v is not None for v in vals)
    art,rate,spot,*_=x['vat_ilk'];duty,rho=x['jug_ilk'];rate=rpow(duty+x['jug_base'],ts-rho)*rate//RAY
    assert sum(v[1] for v in vals)==art, f'Incomplete borrower inventory at {b}'
    peek=r.req('eth_call',[{'to':C['PIP_SKY'],'from':C['LOCKSTAKE_ORACLE'],'data':calldata('peek()')},hex(b)])
    assert peek
    market,valid=decode(['uint256','bool'],bytes.fromhex(peek[2:]));assert valid
    active=[(a,ink,ar) for a,(ink,ar) in zip(candidates,vals) if ar>0]
    unsafe=[v for v in active if v[1]*spot<v[2]*rate]
    market_shortfall=sum(max(0,ar*rate//RAY-ink*market//WAD) for a,ink,ar in active)/WAD
    d={'block':b,'datetime_utc':row.datetime_utc,'debt_bearing_urns':len(active),
        'debt_usds':sum(ar*rate for a,ink,ar in active)/RAD,
        'debt_bearing_sky':sum(ink for a,ink,ar in active)/WAD,
        'all_locked_sky':row.sky_locked,'capped_oracle_usd':row.collateral_oracle_usd,
        'uncapped_osm_usd':market/WAD,'required_collateral_ratio':row.liquidation_ratio,
        'unsafe_urns_capped_feed':len(unsafe),'unsafe_debt_capped_feed_usds':sum(ar*rate for a,ink,ar in unsafe)/RAD,
        'min_health_capped_feed':min(ink*spot/(ar*rate) for a,ink,ar in active),
        'principal_shortfall_at_uncapped_osm_usds':market_shortfall,
        'inventory_debt_reconciliation_passed':True}
    # CR uses WAD collateral and WAD price against RAD debt: multiply by RAY/WAD.
    d['debt_bearing_cr_at_uncapped_osm']=sum(ink for a,ink,ar in active)*market*RAY/(WAD*sum(ar*rate for a,ink,ar in active))
    return d,{'block':b,'uncapped_osm_raw':peek,'positions':{a:[str(ink),str(ar)] for a,(ink,ar) in zip(candidates,vals)}}


indices=list(range(0,len(h),24))
if indices[-1]!=len(h)-1:indices.append(len(h)-1)
with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(one,indices))
pd.DataFrame([d for d,x in results]).to_csv(OUT/'sky_credit_health_daily_1y.csv',index=False)
(RAW/'sky_credit_health_daily_1y.json').write_text(json.dumps({'candidate_urns':candidates,'samples':[x for d,x in results]},separators=(',',':')))
print('Daily borrower health complete',len(indices),'days',len(candidates),'candidate urns')
