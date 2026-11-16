"""Pinned, read-only Sky credit accounting, hourly history, flows and urn stress.

Run from repository root: PYTHONPATH=. .venv/bin/python scripts/sky_collect.py
Uses only local Ethereum archive via common.research_rpc. No transaction submission.
"""
import json
import gzip
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime, timezone

import pandas as pd
from eth_abi import decode
from eth_utils import keccak
from common.research_rpc import ResearchRpc
from common.rpc import calldata

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data/raw'
OUT = ROOT / 'data/processed'
RAY, WAD, RAD, YEAR = 10**27, 10**18, 10**45, 365*86400
MORPHO = '0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb'
M = json.loads((ROOT/'data/snapshot.json').read_text())
C = json.loads((RAW/'sky_chainlog.json').read_text())
ILK = b'LSEV2-SKY-A'.ljust(32,b'\0')


def rpow(x, n):
    """Maker integer fixed-point exponentiation; half-up at each multiplication."""
    z = x if n % 2 else RAY
    n //= 2
    while n:
        x = (x*x + RAY//2)//RAY
        if n % 2:
            z = (z*x + RAY//2)//RAY
        n //= 2
    return z


def topic(sig):
    return '0x'+keccak(text=sig).hex()


def convert(v):
    if isinstance(v,bytes): return '0x'+v.hex()
    if isinstance(v,(list,tuple)): return [convert(i) for i in v]
    if isinstance(v,dict): return {k:convert(i) for k,i in v.items()}
    return v


def read_log_json(path):
    path=Path(path)
    if path.exists():return json.loads(path.read_text())
    with gzip.open(str(path)+'.gz','rt') as f:return json.load(f)


def call_spec():
    def s(k,a,f,args=(),outs=('uint256',)):
        return (k,C.get(a,a),f,args,outs)
    return [
        s('total_assets','STUSDS','totalAssets()'),
        s('total_supply','STUSDS','totalSupply()'),
        s('nav','STUSDS','convertToAssets(uint256)',[WAD]),
        s('str','STUSDS','str()'),s('chi','STUSDS','chi()'),s('rho','STUSDS','rho()'),
        s('cap','STUSDS','cap()'),s('max_line','STUSDS','line()'),
        s('usds_balance','USDS','balanceOf(address)',[C['STUSDS']]),
        s('vat_ilk','MCD_VAT','ilks(bytes32)',[ILK],['uint256']*5),
        s('jug_ilk','MCD_JUG','ilks(bytes32)',[ILK],['uint256']*2),
        s('jug_base','MCD_JUG','base()'),
        s('spot_ilk','MCD_SPOT','ilks(bytes32)',[ILK],['address','uint256']),
        s('par','MCD_SPOT','par()'),
        s('sky_locked','LOCKSTAKE_SKY','totalSupply()'),
        s('auction_due','LOCKSTAKE_CLIP','Due()'),
        s('auction_kicks','LOCKSTAKE_CLIP','kicks()'),
        s('auction_stopped','LOCKSTAKE_CLIP','stopped()'),
        s('oracle_cap','LOCKSTAKE_ORACLE','cap()'),
        s('dog_ilk','MCD_DOG','ilks(bytes32)',[ILK],['address','uint256','uint256','uint256']),
        s('keeper_enabled','STUSDS_VALUE_REGISTRY','getValue(bytes32)',[b'STUSDS_KEEPER_ENABLED'.ljust(32,b'\0')],['int256']),
        s('check_holder_balance','STUSDS','balanceOf(address)',[MORPHO]),
        s('check_holder_max_withdraw','STUSDS','maxWithdraw(address)',[MORPHO]),
    ]


def state(row):
    r=ResearchRpc(timeout=120)
    spec=call_spec()
    b,ts=int(row['block']),int(row['timestamp'])
    vals=r.call_many([(a,sig,args,outs) for _,a,sig,args,outs in spec],block=b)
    x={s[0]:v for s,v in zip(spec,vals)}
    missing=[k for k,v in x.items() if v is None and k!='keeper_enabled']
    if missing:
        raise ValueError(f'Missing Sky state at {b}: {missing}')
    art,stored_rate,spot,line,dust=x['vat_ilk']
    duty,jug_rho=x['jug_ilk']
    rate=rpow(duty+x['jug_base'],ts-jug_rho)*stored_rate//RAY
    debt_rad=art*rate
    assets_rad=x['total_supply']*(rpow(x['str'],ts-x['rho'])*x['chi']//RAY)
    free=max(0,assets_rad-debt_rad-x['auction_due'])//RAY
    chi_accrued=rpow(x['str'],ts-x['rho'])*x['chi']//RAY
    assert x['check_holder_max_withdraw']==min(free,x['check_holder_balance']*chi_accrued//RAY), f'Withdrawal check failed {b}'
    d={k:row[k] for k in ['block','timestamp','datetime_utc','block_hash']}
    d.update(total_assets_usds=x['total_assets']/WAD,total_supply_stusds=x['total_supply']/WAD,
        nav_usds=x['nav']/WAD,withdrawable_usds=free/WAD,
        debt_usds=debt_rad/RAD,normalized_debt=art/WAD,
        utilization=debt_rad/assets_rad,auction_due_usds=x['auction_due']/RAD,
        usds_token_balance=x['usds_balance']/WAD,sky_locked=x['sky_locked']/WAD,
        supply_apy=math.expm1(math.log1p((x['str']-RAY)/RAY)*YEAR),
        borrow_apy=math.expm1(math.log1p((duty+x['jug_base']-RAY)/RAY)*YEAR),
        supply_cap_usds=x['cap']/WAD,max_debt_ceiling_usds=x['max_line']/RAD,
        vat_debt_ceiling_usds=line/RAD,borrow_headroom_usds=max(0,line-debt_rad)/RAD,
        collateral_oracle_usd=spot*x['spot_ilk'][1]*x['par']/RAY**3,
        liquidation_ratio=x['spot_ilk'][1]/RAY,oracle_cap_usd=x['oracle_cap']/WAD,
        auction_stopped=x['auction_stopped'],auction_kicks=x['auction_kicks'],
        auction_debt_limit_usds=x['dog_ilk'][2]/RAD,keeper_enabled=x['keeper_enabled'],
        jug_base=x['jug_base'])
    return d,{'block':b,'timestamp':ts,'reads':convert(x)}


def logs(r,address,start,end,topics=None,step=50000):
    def chunk(lo):
        q={'address':address,'fromBlock':hex(lo),'toBlock':hex(min(end,lo+step-1))}
        if topics:q['topics']=topics
        z=ResearchRpc(timeout=120).req('eth_getLogs',[q])
        if z is None: raise ValueError(f'Log query failed {address} {lo}')
        return z
    ans=[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for z in pool.map(chunk,range(start,end+1,step)):
            ans.extend(z)
    return ans


def collect_events(r,start,end,suffix='',reuse_raw=False):
    groups={
        'stusds':('STUSDS',[
            ('Deposit','Deposit(address,address,uint256,uint256)',['uint256','uint256']),
            ('Withdraw','Withdraw(address,address,address,uint256,uint256)',['uint256','uint256']),
            ('Cut','Cut(uint256,uint256,uint256)',['uint256']*3)]),
        'engine':('LOCKSTAKE_ENGINE',[
            ('Draw','Draw(address,uint256,address,uint256)',['address','uint256']),
            ('Wipe','Wipe(address,uint256,uint256)',['uint256']),
            ('Lock','Lock(address,uint256,uint256,uint16)',['uint256','uint16']),
            ('Free','Free(address,uint256,address,uint256,uint256)',['address','uint256','uint256']),
            ('FreeNoFee','FreeNoFee(address,uint256,address,uint256)',['address','uint256']),
            ('OnKick','OnKick(address,uint256)',['uint256'])]),
        'setter':('STUSDS_RATE_SETTER',[
            ('Set','Set(uint256,uint256,uint256,uint256)',['uint256']*4)])}
    rows=[]
    for name,(key,specs) in groups.items():
        mapping={topic(sig):(name,types) for name,sig,types in specs}
        raw_path=RAW/f'sky_{name}_logs{suffix}.json'
        if reuse_raw and (raw_path.exists() or Path(str(raw_path)+'.gz').exists()):
            evs=read_log_json(raw_path)
            assert all(start<=int(e['blockNumber'],16)<=end for e in evs)
        else:
            evs=logs(r,C[key],start,end,[list(mapping)])
            if suffix=='_1y':
                Path(str(raw_path)+'.gz').write_bytes(gzip.compress(json.dumps(evs,separators=(',',':')).encode(),mtime=0))
                if raw_path.exists():raw_path.unlink()
            else:raw_path.write_text(json.dumps(evs,indent=2))
        for e in evs:
            name,types=mapping[e['topics'][0]]
            vals=decode(types,bytes.fromhex(e['data'][2:]))
            b=int(e['blockNumber'],16)
            ts=int(e['blockTimestamp'],16) if e.get('blockTimestamp') else r.timestamp(b)
            d={'block':b,'timestamp':ts,'datetime_utc':datetime.fromtimestamp(ts,timezone.utc).isoformat(),
                'event':name,'transaction_hash':e['transactionHash'],'log_index':int(e['logIndex'],16),
                'owner':'0x'+e['topics'][2 if name=='Deposit' else 3 if name=='Withdraw' else 1][-40:] if len(e['topics'])>1 else None}
            if name in ['Deposit','Withdraw','Wipe','Lock','OnKick']:d['amount']=vals[0]/WAD
            if name in ['Draw','Free','FreeNoFee']:d['amount']=vals[1]/WAD
            if name=='Cut':d.update(amount=vals[0]/WAD,old_chi=str(vals[1]),new_chi=str(vals[2]))
            if name=='Set':d.update(str_bps=vals[0],duty_bps=vals[1],max_line_usds=vals[2]/RAD,cap_usds=vals[3]/WAD)
            rows.append(d)
    df=pd.DataFrame(rows).sort_values(['block','log_index'])
    df.to_csv(OUT/f'sky_events{suffix}.csv',index=False)
    df['day']=df.datetime_utc.str[:10]
    df.groupby(['day','event']).agg(count=('event','size'),amount=('amount','sum')).reset_index().to_csv(OUT/f'sky_daily_flows{suffix}.csv',index=False)
    return df


def collect_urns(r,end,last):
    # Lifetime Open events enumerate every current engine urn, including debtless ones.
    evs=logs(r,C['LOCKSTAKE_ENGINE'],22000000,end,[topic('Open(address,uint256,address)')],200000)
    (RAW/'sky_engine_open_logs.json').write_text(json.dumps(evs,indent=2))
    assert r.req('eth_getCode',[C['LOCKSTAKE_ENGINE'],hex(22000000)])=='0x', 'Inventory start after engine deployment'
    urns=[]
    for e in evs:
        urn=decode(['address'],bytes.fromhex(e['data'][2:]))[0]
        urns.append({'owner':'0x'+e['topics'][1][-40:],'urn_index':int(e['topics'][2],16),'urn':urn,'opened_block':int(e['blockNumber'],16)})
    vals=r.call_many([(C['MCD_VAT'],'urns(bytes32,address)',[ILK,u['urn']],['uint256','uint256']) for u in urns],block=end)
    art,rate,spot,_,_=r.call(C['MCD_VAT'],'ilks(bytes32)',[ILK],['uint256']*5,block=end)
    duty,rho=r.call(C['MCD_JUG'],'ilks(bytes32)',[ILK],['uint256']*2,block=end)
    base=r.call(C['MCD_JUG'],'base()',block=end)
    rate=rpow(duty+base,M['timestamp']-rho)*rate//RAY
    for u,v in zip(urns,vals):
        if v is None: raise ValueError('Missing urn')
        ink,art_u=v;debt=art_u*rate/RAD;sky=ink/WAD
        u.update(sky_collateral=sky,debt_usds=debt,ink_raw=str(ink),art_raw=str(art_u),
            capped_oracle_health=ink*spot/(art_u*rate) if art_u else None,
            principal_parity_price=debt/sky if sky else None,
            liquidation_threshold=debt*last['liquidation_ratio']/sky if sky else None)
    df=pd.DataFrame(urns).sort_values('debt_usds',ascending=False)
    assert abs(df.debt_usds.sum()-last['debt_usds'])<1e-6
    assert abs(df.sky_collateral.sum()-last['sky_locked'])<1e-4
    df.to_csv(OUT/'sky_urns.csv',index=False)
    owners=df.groupby('owner').agg(debt_usds=('debt_usds','sum'),sky_collateral=('sky_collateral','sum'),urns=('urn','size')).sort_values('debt_usds',ascending=False)
    owners=owners[owners.debt_usds>0]
    owners['debt_share']=owners.debt_usds/owners.debt_usds.sum()
    owners.to_csv(OUT/'sky_borrower_owners.csv')
    # No depth assumption: static per-urn deficits at hypothetical uniform clearing prices.
    stress=[]
    for price in [0.06,0.055,0.05,0.04,0.035,0.03,0.025,0.0225,0.02,0.0175,0.015,0.01]:
        feed=min(price,last['oracle_cap_usd'])
        unsafe=(df.sky_collateral*feed < df.debt_usds*last['liquidation_ratio']) & (df.debt_usds>0)
        loss=(df.debt_usds-df.sky_collateral*price).clip(lower=0).sum()
        stress.append({'sky_market_clearing_price':price,'capped_feed':feed,'unsafe_urns':int(unsafe.sum()),
            'unsafe_debt_usds':df.loc[unsafe,'debt_usds'].sum(),'principal_shortfall_usds':loss,
            'stusds_nav_loss_if_all_shortfall_cut':loss/last['total_assets_usds']})
    pd.DataFrame(stress).to_csv(OUT/'sky_credit_stress.csv',index=False)
    return df


def main():
    r=ResearchRpc(timeout=120);r.verify_chain()
    blocks=pd.read_csv(ROOT/'data/blocks.csv')
    states=[];raw=[]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for i,(d,x) in enumerate(pool.map(state,blocks.to_dict('records'))):
            states.append(d);raw.append(x)
            if i%100==0:print('hourly',i,flush=True)
    hist=pd.DataFrame(states)
    hist.to_csv(OUT/'sky_hourly.csv',index=False)
    (RAW/'sky_hourly_reads.json').write_text(json.dumps(raw,indent=2))
    ev=collect_events(r,int(blocks.block.iloc[0])+1,M['block'])
    urns=collect_urns(r,M['block'],states[-1])
    clip_files=logs(r,C['LOCKSTAKE_CLIP'],22000000,M['block'],[topic('File(bytes32,uint256)'), '0x'+b'stopped'.ljust(32,b'\0').hex()],200000)
    (RAW/'sky_clipper_breaker_history.json').write_text(json.dumps(clip_files,indent=2))
    meta={'snapshot':M,'current':states[-1],'start':states[0],
        'events_count':ev.event.value_counts().to_dict(),
        'flow_totals':ev.groupby('event').amount.sum().to_dict(),
        'opened_urns':len(urns),'debt_bearing_urns':int((urns.debt_usds>0).sum()),
        'unsafe_urns_capped_feed':int((urns.capped_oracle_health<1).sum()),
        'unsafe_debt_capped_feed_usds':urns.loc[urns.capped_oracle_health<1,'debt_usds'].sum(),
        'top1_debt_share':urns.debt_usds.iloc[0]/urns.debt_usds.sum(),
        'top5_debt_share':urns.debt_usds.head(5).sum()/urns.debt_usds.sum(),
        'min_capped_oracle_health':urns.capped_oracle_health.min(),
        'clipper_breaker_changes':[{'block':int(e['blockNumber'],16),'timestamp':r.timestamp(int(e['blockNumber'],16)),
             'stopped':int(e['data'],16),'transaction_hash':e['transactionHash']} for e in clip_files]}
    (OUT/'sky_summary.json').write_text(json.dumps(meta,indent=2))
    print(json.dumps(meta,indent=2),flush=True)


if __name__=='__main__': main()
