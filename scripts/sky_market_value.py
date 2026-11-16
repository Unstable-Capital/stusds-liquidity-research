"""One-year SKY outstanding value, collateral ratios, buffers and liquidation evidence.

Run: PYTHONPATH=. .venv/bin/python scripts/sky_market_value.py
--reuse keeps saved token-supply and lifetime event responses, then rebuilds outputs.
Only read-only local Ethereum archive calls; no signed transactions or state writes.
"""
import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
from eth_utils import keccak

from common.research_rpc import ResearchRpc
from common.rpc import calldata

ROOT=Path(__file__).resolve().parents[1]
RAW=ROOT/'data/raw'; OUT=ROOT/'data/processed'; FIG=ROOT/'figures'
C=json.loads((RAW/'sky_chainlog.json').read_text())
SNAP=json.loads((ROOT/'data/snapshot_1y.json').read_text())
WAD,RAY,RAD=10**18,10**27,10**45
ILK=b'LSEV2-SKY-A'.ljust(32,b'\0')


def rpow(x,n):
    z=x if n%2 else RAY;n//=2
    while n:
        x=(x*x+RAY//2)//RAY
        if n%2:z=(z*x+RAY//2)//RAY
        n//=2
    return z


def utc(ts):return datetime.fromtimestamp(ts,timezone.utc).isoformat()
def topic(sig):return '0x'+keccak(text=sig).hex()
def write_json(path,obj):path.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n')


def daily_values(reuse):
    inventory=json.loads((RAW/'sky_credit_health_daily_1y.json').read_text())
    accounting={v['block']:v for v in json.loads((RAW/'sky_hourly_reads_1y.json').read_text())}
    grid=pd.read_csv(ROOT/'data/blocks_1y.csv').set_index('block')
    pool=pd.read_csv(OUT/'sky_depth_hourly_1y.csv').set_index('block')
    samples=inventory['samples'];path=RAW/'sky_market_value_total_supply.json'
    if reuse and path.exists():
        supply=json.loads(path.read_text())
        assert [int(v['block']) for v in supply['reads']]==[v['block'] for v in samples]
    else:
        r=ResearchRpc(timeout=120);r.verify_chain();queries=[('eth_call',[{'to':C['SKY'],'data':calldata('totalSupply()')},hex(v['block'])]) for v in samples]
        results=[]
        for i in range(0,len(queries),200):results.extend(r.batch(queries[i:i+200]))
        assert all(v is not None and v!='0x' for v in results)
        supply={'snapshot':SNAP,'contract':C['SKY'],'signature':'totalSupply()',
                'reads':[{'block':s['block'],'result':v} for s,v in zip(samples,results)]}
        write_json(path,supply)
    totals={v['block']:int(v['result'],16) for v in supply['reads']}
    rows=[];positions=[]
    for sample in samples:
        b=sample['block'];g=grid.loc[b];p=pool.loc[b];x=accounting[b]['reads'];ts=int(g.timestamp)
        art,stored_rate,vat_spot,*_=x['vat_ilk'];duty,rho=x['jug_ilk']
        rate=rpow(duty+x['jug_base'],ts-rho)*stored_rate//RAY
        assert x['par']==RAY, 'USDS-dollar reference assumption must be revisited'
        debt=art*rate/RAD;mat=x['spot_ilk'][1]/RAY
        capped=vat_spot*x['spot_ilk'][1]/RAY**2
        market=float(p.sky_spot_usds)
        osm=int(sample['uncapped_osm_raw'][2:66],16)/WAD
        assert int(sample['uncapped_osm_raw'][66:130],16)==1
        raw_positions={a:(int(ink),int(ar)) for a,(ink,ar) in sample['positions'].items()}
        assert sum(ar for ink,ar in raw_positions.values())==art, f'Debt inventory mismatch {b}'
        active=[]
        for a,(ink,ar) in raw_positions.items():
            if not ar:continue
            assert ink>0, 'Zero-collateral debt needs explicit infinite-threshold treatment'
            sky=ink/WAD;loan=ar*rate/RAD
            parity=loan/sky;threshold=parity*mat
            h_accrued=ink*vat_spot/(ar*rate)
            h_stored=ink*vat_spot/(ar*stored_rate)
            q={'block':b,'datetime_utc':g.datetime_utc,'urn':a,'sky_collateral':sky,'debt_usds':loan,
               'cr_at_pool_spot':sky*market/loan,'cr_at_uncapped_osm':sky*osm/loan,
               'cr_at_configured_feed':h_accrued*mat,'required_ratio':mat,
               'health_at_configured_feed_accrued':h_accrued,'health_at_configured_feed_stored':h_stored,
               'principal_parity_price_usds':parity,'required_ratio_price_usds':threshold,
               'market_decline_to_required_pct':100*(1-threshold/market),
               'market_decline_to_principal_parity_pct':100*(1-parity/market),
               'market_decline_to_constant_120pct_cr_pct':100*(1-parity*1.2/market),
               'configured_feed_buffer_pct':100*(1-1/h_accrued),
               'unsafe_configured_feed_accrued':vat_spot>0 and ink*vat_spot<ar*rate,
               'unsafe_configured_feed_stored':vat_spot>0 and ink*vat_spot<ar*stored_rate,
               'unsafe_at_pool_spot':sky*market<loan*mat,
               'principal_deficit_at_pool_spot_usds':max(0,loan-sky*market)}
            active.append(q);positions.append(q)
        locked=x['sky_locked']/WAD;backing=sum(q['sky_collateral'] for q in active)
        assert backing<=locked+1e-4
        assert abs(sum(q['debt_usds'] for q in active)-debt)<1e-6
        weakest=min(active,key=lambda q:q['cr_at_pool_spot'])
        total_sky=totals[b]/WAD
        d={'block':b,'timestamp':ts,'datetime_utc':g.datetime_utc,'block_hash':g.block_hash,
           'sky_total_supply':total_sky,'sky_pool_spot_usds':market,'sky_uncapped_osm_usd':osm,
           'sky_configured_feed_usd':capped,'sky_oracle_cap_usd':x['oracle_cap']/WAD,
           'pool_usds_reserve':float(p.usds_reserve),'pool_price_age_seconds':ts-int(p.pool_last_update),
           'sky_outstanding_market_value_usds':total_sky*market,
           'sky_outstanding_value_at_osm_usd':total_sky*osm,
           'all_locked_sky':locked,'all_locked_market_value_usds':locked*market,
           'debt_bearing_sky':backing,'debt_bearing_market_value_usds':backing*market,
           'debt_bearing_value_at_osm_usd':backing*osm,'debt_bearing_value_at_configured_feed_usds':backing*capped,
           'sky_debt_usds':debt,'debt_bearing_urns':len(active),'required_collateral_ratio':mat,
           'total_market_value_to_debt':total_sky*market/debt,
           'all_locked_value_to_debt_includes_debt_free':locked*market/debt,
           'debt_bearing_aggregate_cr_market':backing*market/debt,
           'debt_bearing_aggregate_cr_osm':backing*osm/debt,
           'debt_bearing_aggregate_cr_configured_feed':backing*capped/debt,
           'weakest_urn':weakest['urn'],'weakest_cr_market':weakest['cr_at_pool_spot'],
           'weakest_cr_osm':weakest['cr_at_uncapped_osm'],
           'weakest_cr_configured_feed':weakest['cr_at_configured_feed'],
           'highest_required_ratio_price_usds':weakest['required_ratio_price_usds'],
           'highest_principal_parity_price_usds':weakest['principal_parity_price_usds'],
           'weakest_market_decline_to_required_pct':weakest['market_decline_to_required_pct'],
           'weakest_market_decline_to_principal_parity_pct':weakest['market_decline_to_principal_parity_pct'],
           'weakest_market_decline_to_constant_120pct_cr_pct':weakest['market_decline_to_constant_120pct_cr_pct'],
           'weakest_configured_feed_buffer_pct':weakest['configured_feed_buffer_pct'],
           'unsafe_urns_configured_feed_accrued':sum(q['unsafe_configured_feed_accrued'] for q in active),
           'unsafe_debt_configured_feed_accrued_usds':sum(q['debt_usds'] for q in active if q['unsafe_configured_feed_accrued']),
           'unsafe_urns_configured_feed_stored':sum(q['unsafe_configured_feed_stored'] for q in active),
           'unsafe_debt_configured_feed_stored_usds':sum(q['debt_usds'] for q in active if q['unsafe_configured_feed_stored']),
           'unsafe_debt_at_market_usds':sum(q['debt_usds'] for q in active if q['unsafe_at_pool_spot']),
           'principal_shortfall_at_market_usds':sum(q['principal_deficit_at_pool_spot_usds'] for q in active),
           'clipper_stopped':x['auction_stopped'],'clipper_kicks':x['auction_kicks'],
           'auction_due_usds':x['auction_due']/RAD,'debt_inventory_reconciled':True}
        rows.append(d)
    df=pd.DataFrame(rows);pf=pd.DataFrame(positions)
    df.to_csv(OUT/'sky_market_value_daily_1y.csv',index=False)
    pf.to_csv(OUT/'sky_market_value_positions_daily_1y.csv',index=False)
    pf[pf.block==SNAP['block']].sort_values('cr_at_pool_spot').to_csv(OUT/'sky_market_value_positions_current.csv',index=False)
    write_json(RAW/'sky_market_value_inputs.json',{'snapshot':SNAP,'sample_count':len(df),
        'inputs':[{ 'path':str(p.relative_to(ROOT)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in [
            RAW/'sky_credit_health_daily_1y.json',RAW/'sky_hourly_reads_1y.json',OUT/'sky_depth_hourly_1y.csv',RAW/'sky_market_value_total_supply.json']],
        'pool':'0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c',
        'valuation_note':'totalSupply times pool reserve spot; outstanding Ethereum token value, not verified circulating capitalization or realizable proceeds'})
    metrics=['sky_outstanding_market_value_usds','sky_debt_usds','debt_bearing_market_value_usds',
             'debt_bearing_aggregate_cr_market','weakest_cr_market','weakest_market_decline_to_required_pct',
             'weakest_market_decline_to_principal_parity_pct','unsafe_debt_configured_feed_accrued_usds',
             'unsafe_debt_configured_feed_stored_usds']
    extrema={}
    for key in metrics:
        extrema[key]={}
        for kind,idx in [('min',df[key].idxmin()),('max',df[key].idxmax())]:
            extrema[key][kind]={'value':float(df.loc[idx,key]),'datetime_utc':df.loc[idx,'datetime_utc'],'block':int(df.loc[idx,'block'])}
    summary={'snapshot':SNAP,'daily_samples':len(df),'current':df.iloc[-1].to_dict(),'historical_daily_extrema':extrema,
             'all_daily_debt_reconciliations_passed':bool(df.debt_inventory_reconciled.all()),
             'daily_market_principal_shortfall_max_usds':float(df.principal_shortfall_at_market_usds.max()),
             'daily_market_unsafe_debt_max_usds':float(df.unsafe_debt_at_market_usds.max())}
    write_json(OUT/'sky_market_value_summary.json',summary)
    print('Market-value daily dataset and per-urn reconciliation complete',len(df),'samples',flush=True)
    return df,summary


def deployment(r,address):
    hi=SNAP['block'];lo=0
    assert r.req('eth_getCode',[address,hex(hi)])!='0x'
    while lo+1<hi:
        mid=(lo+hi)//2
        value=r.req('eth_getCode',[address,hex(mid)])
        if value is None:raise RuntimeError('Missing historical code')
        if value=='0x':lo=mid
        else:hi=mid
    code=r.req('eth_getCode',[address,hex(hi)])
    return {'address':address,'first_code_block':hi,'previous_block_empty':r.req('eth_getCode',[address,hex(hi-1)])=='0x',
            'first_code_timestamp':r.timestamp(hi),'first_code_utc':utc(r.timestamp(hi)),
            'first_runtime_keccak':'0x'+keccak(bytes.fromhex(code[2:])).hex()}


def liquidation_history(reuse):
    path=RAW/'sky_market_value_liquidation_evidence.json'
    if reuse and path.exists():return json.loads(path.read_text())
    r=ResearchRpc(timeout=120);end=SNAP['block'];start=int(pd.read_csv(ROOT/'data/blocks_1y.csv').block.iloc[0])
    deployments={k:deployment(r,C[k]) for k in ['LOCKSTAKE_ENGINE','LOCKSTAKE_CLIP','STUSDS']}
    clip_sigs=['Kick(uint256,uint256,uint256,uint256,address,address,uint256)',
               'Take(uint256,uint256,uint256,uint256,uint256,uint256,address)',
               'Redo(uint256,uint256,uint256,uint256,address,address,uint256)','Yank(uint256)']
    engine_sigs=['OnKick(address,uint256)','OnTake(address,address,uint256)','OnRemove(address,uint256,uint256,uint256)']
    dog_sigs=['Bark(bytes32,address,uint256,uint256,uint256,address,uint256)','Digs(bytes32,uint256)']
    groups={
        'active_clipper':{'address':C['LOCKSTAKE_CLIP'],'from_block':deployments['LOCKSTAKE_CLIP']['first_code_block'],'signatures':clip_sigs,'topics':[[topic(s) for s in clip_sigs]]},
        'current_sky_engine':{'address':C['LOCKSTAKE_ENGINE'],'from_block':deployments['LOCKSTAKE_ENGINE']['first_code_block'],'signatures':engine_sigs,'topics':[[topic(s) for s in engine_sigs]]},
        'dog_lsev2_sky_a':{'address':C['MCD_DOG'],'from_block':deployments['LOCKSTAKE_ENGINE']['first_code_block'],'signatures':dog_sigs,'topics':[[topic(s) for s in dog_sigs],'0x'+ILK.hex()]},
        'stusds_cuts':{'address':C['STUSDS'],'from_block':deployments['STUSDS']['first_code_block'],'signatures':['Cut(uint256,uint256,uint256)'],'topics':[topic('Cut(uint256,uint256,uint256)')]}}
    jobs=[]
    for name,g in groups.items():
        for lo in range(g['from_block'],end+1,200000):jobs.append((name,{'address':g['address'],'fromBlock':hex(lo),'toBlock':hex(min(end,lo+199999)),'topics':g['topics']}))
    def get(job):
        name,q=job;v=ResearchRpc(timeout=120).req('eth_getLogs',[q])
        if v is None:raise RuntimeError('Missing log result; cannot assert zero events')
        return name,q,v
    all_logs={k:[] for k in groups};query_evidence=[]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for name,q,ev in pool.map(get,jobs):
            all_logs[name].extend(ev);query_evidence.append({'group':name,'filter':q,'returned_count':len(ev)})
    for name,g in groups.items():
        names={topic(s):s.split('(')[0] for s in g['signatures']}
        g['through_block']=end;g['lifetime_counts']={v:0 for v in names.values()};g['year_counts']={v:0 for v in names.values()}
        for e in all_logs[name]:
            key=names[e['topics'][0]];g['lifetime_counts'][key]+=1
            if int(e['blockNumber'],16)>start:g['year_counts'][key]+=1
        g['events']=all_logs[name]
    live=r.call_many([(C['LOCKSTAKE_CLIP'],'stopped()',[],['uint256']),
                     (C['LOCKSTAKE_CLIP'],'kicks()',[],['uint256']),
                     (C['LOCKSTAKE_CLIP'],'Due()',[],['uint256']),
                     (C['LOCKSTAKE_CLIP'],'count()',[],['uint256']),
                     (C['MCD_DOG'],'live()',[],['uint256']),
                     (C['MCD_DOG'],'ilks(bytes32)',[ILK],['address','uint256','uint256','uint256'])],block=end)
    assert all(v is not None for v in live)
    assert live[-1][0].lower()==C['LOCKSTAKE_CLIP'].lower()
    assert groups['active_clipper']['lifetime_counts']['Kick']==live[1]
    evidence={'snapshot':SNAP,'scope':'Current SKY engine LSEV2-SKY-A since its deployment; active Clipper and stUSDS token each since own deployment; not all Maker/Sky collateral types.',
        'deployments':deployments,'groups':groups,'queries':query_evidence,
        'current':{'clip_stopped':live[0],'clip_kicks':live[1],'clip_due_raw':str(live[2]),'clip_active_count':live[3],'dog_live':live[4],'dog_ilk':list(live[5])},
        'manual_operations_limit':'No comprehensive classification of discretionary governance transfers, OTC arrangements, non-auction debt extinguishment or legacy MKR-engine history is claimed.',
        'sources':['https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeClipper.sol',
                   'https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeEngine.sol',
                   'https://github.com/sky-ecosystem/dss/blob/master/src/dog.sol',
                   'https://developers.skyeco.com/protocol/vaults/collateral-liquidation/']}
    write_json(path,evidence)
    write_json(OUT/'sky_market_value_liquidation_summary.json',{'snapshot':SNAP,'deployments':deployments,
        'counts':{k:{a:g[a] for a in ['from_block','through_block','lifetime_counts','year_counts']} for k,g in groups.items()},
        'current':evidence['current'],'manual_operations_limit':evidence['manual_operations_limit']})
    print('Lifetime liquidation log scan complete',len(jobs),'queries',flush=True)
    return evidence


def plots(df):
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.grid':True,'grid.alpha':.2,'savefig.bbox':'tight'})
    t=pd.to_datetime(df.datetime_utc)
    fig,axs=plt.subplots(4,1,figsize=(13,13),sharex=True,layout='constrained')
    axs[0].plot(t,df.sky_outstanding_market_value_usds/1e9,label='All outstanding SKY tokens',color='#526A91')
    axs[0].plot(t,df.all_locked_market_value_usds/1e9,label='All locked SKY, includes debt-free positions',color='#A7A7A7',linestyle='--')
    axs[0].plot(t,df.debt_bearing_market_value_usds/1e9,label='SKY pledged in indebted positions',color='#087F8C')
    axs[0].plot(t,df.sky_debt_usds/1e9,label='SKY-backed USDS debt',color='#DC602E')
    axs[0].set_ylabel('Billion USDS\nmarket-price marks');axs[0].legend(loc='upper left',ncol=2)
    axs[0].set_title('SKY market value, loan collateral and distance to required coverage',loc='left',fontweight='bold',fontsize=15)
    axs[1].plot(t,df.debt_bearing_aggregate_cr_market*100,label='Debt-bearing aggregate CR at pool spot',color='#087F8C')
    axs[1].plot(t,df.weakest_cr_market*100,label='Weakest individual CR at pool spot',color='#6C4AB6')
    axs[1].plot(t,df.debt_bearing_aggregate_cr_configured_feed*100,label='Debt-bearing aggregate CR at capped feed',color='#E49D39',linestyle='--')
    axs[1].plot(t,df.weakest_cr_configured_feed*100,label='Weakest individual CR at capped feed',color='#DC602E')
    axs[1].plot(t,df.required_collateral_ratio*100,label='Configured minimum CR',color='#333333',linestyle=':')
    axs[1].set_ylabel('Collateral / debt (%)');axs[1].legend(ncol=2,loc='upper left')
    axs[2].plot(t,df.weakest_market_decline_to_required_pct,label='Pool-price drop to weakest required-CR threshold',color='#6C4AB6')
    axs[2].plot(t,df.weakest_market_decline_to_principal_parity_pct,label='Pool-price drop to first principal deficit',color='#087F8C')
    axs[2].plot(t,df.weakest_configured_feed_buffer_pct,label='Capped-feed buffer; negative means already unsafe',color='#DC602E')
    axs[2].axhline(0,color='#333333',linewidth=.8)
    axs[2].set_ylabel('Price buffer (%)');axs[2].legend(ncol=1,loc='lower left')
    axs[3].fill_between(t,df.unsafe_debt_configured_feed_stored_usds/1e6,color='#DC602E',alpha=.4,label='Accrued debt of positions failing actual stored Vat safety gate')
    axs[3].plot(t,df.unsafe_debt_at_market_usds/1e6,color='#087F8C',label='Debt below required ratio at pool spot')
    axs[3].set_ylabel('Million USDS debt');axs[3].legend(loc='upper left')
    axs[3].set_xlabel('366 daily Ethereum archive samples; 16 Nov 2025–16 Nov 2026 UTC')
    axs[3].xaxis.set_major_locator(mdates.MonthLocator());axs[3].xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    axs[3].tick_params(axis='x',rotation=35);axs[3].set_xlim(t.iloc[0],t.iloc[-1])
    fig.text(.02,-.017,'Market values use one SKY/USDS pool spot and are not realizable sale proceeds. Whole-token value is not collateral. Automatic auctions remained disabled.',fontsize=9)
    for ext in ['png','svg','pdf']:fig.savefig(FIG/f'sky_market_value_1y.{ext}',dpi=170)
    plt.close(fig)
    fig,ax=plt.subplots(figsize=(12,5.5),layout='constrained')
    ax.plot(t,df.sky_pool_spot_usds,label='SKY/USDS pool spot',color='#087F8C')
    ax.plot(t,df.sky_uncapped_osm_usd,label='Uncapped OSM (USD; USDS=$1 reference)',color='#526A91',alpha=.7)
    ax.plot(t,df.sky_configured_feed_usd,label='Configured capped lending feed',color='#DC602E')
    ax.plot(t,df.highest_required_ratio_price_usds,label='Highest individual required-CR price threshold',color='#6C4AB6',linestyle='--')
    ax.plot(t,df.highest_principal_parity_price_usds,label='Highest individual principal-parity price',color='#E49D39',linestyle=':')
    ax.set_ylabel('USDS or dollar reference per SKY');ax.set_title('Market price, capped oracle and the weakest borrower thresholds',loc='left',fontweight='bold')
    ax.xaxis.set_major_locator(mdates.MonthLocator());ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'));ax.tick_params(axis='x',rotation=35)
    ax.set_xlim(t.iloc[0],t.iloc[-1]);ax.legend(ncol=2)
    fig.text(.02,-.04,'Thresholds hold each day’s borrower balances and rate fixed. A higher market-price cushion does not override an already-unsafe capped-feed position or enable auctions.',fontsize=9)
    for ext in ['png','svg','pdf']:fig.savefig(FIG/f'sky_market_value_price_thresholds_1y.{ext}',dpi=170)
    plt.close(fig)


def report(df,s,evidence):
    c=s['current'];e=s['historical_daily_extrema'];dep=evidence['deployments']
    assert all(v==0 for g in evidence['groups'].values() for v in g['lifetime_counts'].values()), 'Nonzero liquidations need explicit report interpretation'
    classification_differences=df[df.unsafe_urns_configured_feed_accrued!=df.unsafe_urns_configured_feed_stored]
    rows=[]
    for group,g in evidence['groups'].items():
        rows.append('| '+group+' | '+str(g['from_block'])+' | '+', '.join(f'{k}: {v}' for k,v in g['lifetime_counts'].items())+' | '+', '.join(f'{k}: {v}' for k,v in g['year_counts'].items())+' |')
    text=f'''# SKY market value, collateral ratios and liquidation distance

**Pinned snapshot:** block {SNAP['block']:,}, {SNAP['as_of_utc']}. **Window:** 2025-11-16–2026-11-16, 366 daily samples. The underlying price/accounting histories are hourly; per-borrower positions and SKY total supply here are daily.

At the snapshot, debt-bearing SKY collateral is marked at **{c['debt_bearing_market_value_usds']/1e6:,.2f}m USDS** against **{c['sky_debt_usds']/1e6:,.2f}m debt**, an aggregate **{c['debt_bearing_aggregate_cr_market']*100:.2f}% collateralization ratio**. The weakest individual position is **{c['weakest_cr_market']*100:.2f}% collateralized at the selected pool spot**. Those market marks are above the 120% requirement, but **{c['unsafe_urns_configured_feed_stored']} positions already fail the actual capped-feed safety test**, and automatic auctions remain disabled. These are different facts, not conflicting measurements.

![One-year market values, ratios and buffers](../figures/sky_market_value_1y.png)

## What “total SKY market value” means

We read Ethereum SKY `totalSupply()` at every daily block and multiply by the SKY/USDS reserve spot of the verified [Uniswap V2 pair](https://etherscan.io/address/0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c). This is **outstanding-token market value**, not a verified circulating-market-cap series: treasury holdings, escrow and other noncirculating supply have not been classified. It is also not fully diluted value or cash available to creditors. Token market value does not collateralize a specific loan unless that loan actually pledges the tokens.

| Snapshot measure | Value |
|---|---:|
| SKY outstanding ERC-20 supply | {c['sky_total_supply']/1e9:.9f}bn SKY |
| Selected pool spot | {c['sky_pool_spot_usds']:.8f} USDS/SKY |
| Outstanding-token market value | {c['sky_outstanding_market_value_usds']/1e9:.6f}bn USDS |
| All locked SKY value, including debt-free stakers | {c['all_locked_market_value_usds']/1e6:,.2f}m USDS |
| Debt-bearing SKY value only | {c['debt_bearing_market_value_usds']/1e6:,.2f}m USDS |
| SKY-backed accrued debt | {c['sky_debt_usds']/1e6:,.2f}m USDS |
| Outstanding-token value / loan debt (not a collateral ratio) | {c['total_market_value_to_debt']:.2f}× |
| Actual debt-bearing collateral / debt at market | {c['debt_bearing_aggregate_cr_market']*100:.2f}% |
| Actual debt-bearing collateral / debt at uncapped OSM | {c['debt_bearing_aggregate_cr_osm']*100:.2f}% |
| Actual debt-bearing collateral / debt at capped feed | {c['debt_bearing_aggregate_cr_configured_feed']*100:.2f}% |

There are {c['all_locked_sky']/1e9:.3f}bn locked SKY in total, but only {c['debt_bearing_sky']/1e9:.3f}bn are in the {c['debt_bearing_urns']} indebted positions. Counting debt-free stakers would inflate the apparent backing ratio to {c['all_locked_value_to_debt_includes_debt_free']*100:.2f}%. Their excess collateral is not automatically available to pay another borrower's debt. Even among indebted positions, excess collateral in a safe urn does not automatically cover a deficit in a different urn.

The price is a marginal pool reference, not an executable quote for selling the collateral book. The pool currently contains only **{c['pool_usds_reserve']/1e6:.3f}m USDS**. Its reserves were last updated {c['pool_price_age_seconds']:,} seconds before the snapshot; the oldest reserve observation in this daily series was {int(df.pool_price_age_seconds.max()):,} seconds before its sample. The existing [depth analysis](psm_and_collateral_depth.md) quantifies large-sale price impact. USDS and dollar references are compared assuming USDS=$1; token-denominated fields are retained in the CSV.

## Distance to liquidation is not one number

For a borrower with collateral `Q`, debt `D` and required collateral ratio `m`, its requirement price is `D × m / Q`; its principal-parity price is `D / Q`. The hypothetical market-price decline is `1 − threshold / market_price`. It holds positions and debt fixed; accrued interest raises these thresholds over time.

At the snapshot:

- Highest borrower requirement price: **{c['highest_required_ratio_price_usds']:.8f} USDS/SKY**, a **{c['weakest_market_decline_to_required_pct']:.2f}%** decline from the selected pool spot to the weakest position's 120% coverage threshold.
- Highest principal-parity price: **{c['highest_principal_parity_price_usds']:.8f} USDS/SKY**, a **{c['weakest_market_decline_to_principal_parity_pct']:.2f}%** decline before the first position develops a principal deficit at a uniform clearing price.
- Uncapped OSM: **${c['sky_uncapped_osm_usd']:.5f}**; configured lending feed: **${c['sky_configured_feed_usd']:.5f}**, constrained by the **${c['sky_oracle_cap_usd']:.5f} cap**.
- Weakest CR at that configured feed: **{c['weakest_cr_configured_feed']*100:.2f}%**, already below 120%. Its signed feed buffer is **{c['weakest_configured_feed_buffer_pct']:.2f}%**; a negative value means already below the requirement, not a further fall needed.

Thus the {c['weakest_market_decline_to_required_pct']:.2f}% market-price cushion is **not** a promise that auctions cannot start until SKY falls that far. Under the configured feed, {c['unsafe_urns_configured_feed_stored']} positions with **{c['unsafe_debt_configured_feed_stored_usds']/1e6:.3f}m USDS of accrued debt** already satisfy the price-safety condition for liquidation. The auction circuit breaker prevents the automatic process from operating. Were governance to enable it, the actual outcome would also depend on debt limits, minimum-auction size, and any simultaneous parameter changes.

The code separately records the safety test with **stored Vat rate**, which `Dog.bark` actually reads, and fully accrued debt, which is the economic exposure. Both classify the same {c['unsafe_urns_configured_feed_stored']} positions as unsafe at this snapshot. They differ on {len(classification_differences)} historical daily samples ({', '.join(classification_differences.datetime_utc.str[:10])}); the final chart panel classifies positions using the actual stored gate and marks their exposure with accrued debt. It uses the **actual historical Vat `spot`**, including the last oracle update and configured ratio, rather than assuming the oracle has just been refreshed. The [Dog source](https://github.com/sky-ecosystem/dss/blob/master/src/dog.sol) defines the stored-state condition; the [Lockstake oracle wrapper](https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeCappedOsmWrapper.sol) clamps its feed to the governance cap.

![Price and borrower thresholds](../figures/sky_market_value_price_thresholds_1y.png)

## Historical minima

| Daily sampled statistic | Minimum | Date UTC |
|---|---:|---|
| Outstanding-token market value | {e['sky_outstanding_market_value_usds']['min']['value']/1e9:.3f}bn USDS | {e['sky_outstanding_market_value_usds']['min']['datetime_utc'][:10]} |
| Debt-bearing aggregate CR at pool spot | {e['debt_bearing_aggregate_cr_market']['min']['value']*100:.2f}% | {e['debt_bearing_aggregate_cr_market']['min']['datetime_utc'][:10]} |
| Weakest individual CR at pool spot | {e['weakest_cr_market']['min']['value']*100:.2f}% | {e['weakest_cr_market']['min']['datetime_utc'][:10]} |
| Weakest market-price cushion to contemporaneous required CR | {e['weakest_market_decline_to_required_pct']['min']['value']:.2f}% | {e['weakest_market_decline_to_required_pct']['min']['datetime_utc'][:10]} |
| Market-price cushion to first principal deficit | {e['weakest_market_decline_to_principal_parity_pct']['min']['value']:.2f}% | {e['weakest_market_decline_to_principal_parity_pct']['min']['datetime_utc'][:10]} |

The required ratio was 145% at the beginning of this window and later became 120%; the charts and actual historical buffers use each block's parameter rather than applying today's 120% retroactively. The position CSV additionally includes a constant-120% comparison. No daily sample contains a principal shortfall or a position below its required ratio **at the selected pool mark**. This does not establish the intraday minimum or sale recovery during a liquidation wave. Capped-feed unsafe debt grows even while the market-price series remains above these thresholds.

## What historical liquidations were observed?

The archive scan checks explicit event signatures over each relevant deployment's complete lifetime through the pinned snapshot, then separately counts events in the requested year.

| Scope | First scanned block | Deployment-lifetime counts | One-year counts |
|---|---:|---|---|
{chr(10).join(rows)}

The current SKY engine first has code at block **{dep['LOCKSTAKE_ENGINE']['first_code_block']:,}**, {dep['LOCKSTAKE_ENGINE']['first_code_utc']}. The active Clipper first has code at block **{dep['LOCKSTAKE_CLIP']['first_code_block']:,}**, {dep['LOCKSTAKE_CLIP']['first_code_utc']}. The scan finds **no auction starts, purchases, resets, removals or liquidation callbacks for these scoped deployments, no Dog Bark for LSEV2-SKY-A since the current engine's deployment, and no stUSDS Cut since its deployment**. The active Clipper's lifetime `kicks()` counter independently matches the zero starts, and it has no active auctions or auction principal due.

This is not a claim that no liquidation ever occurred anywhere in Maker/Sky. Legacy MKR engines, other collateral ilks, off-chain arrangements and discretionary governance debt extinguishment are outside this event classification. In particular, zero auction events cannot prove the absence of all manual interventions. [Sky's launch disclosure](https://forum.skyeco.com/t/critical-information-about-stusds-before-launch/27315) described manual governance handling while automatic auctions were disabled. The current `stopped=3` state blocks new starts, resets and purchases, consistent with [Sky's circuit-breaker documentation](https://developers.skyeco.com/protocol/vaults/collateral-liquidation/).

**Interpretation for the trade:** marked collateral coverage currently exceeds principal, but the large headline token value does not cure weak secondary liquidity or supply an automatic exit. The important exposed amount is the concentrated debt-bearing collateral book, individual position thresholds, and achievable recovery after price impact. A small stUSDS discount should not be justified using total SKY market value divided by debt alone.

## Reproduction and artifacts

Run `PYTHONPATH=. .venv/bin/python scripts/sky_market_value.py`; use `--reuse` to regenerate CSVs, plots and this report from the saved new responses and established pinned inputs. All work is read-only. The new supply response file and input hashes are in `data/raw/sky_market_value_*`; the liquidation evidence includes every exact RPC log filter and count, with no failed query treated as zero. The daily loan inventory reconciles exactly to Vat normalized debt at all 366 samples. Outputs include the daily valuation CSV, per-urn daily/current CSVs, summary JSON, and PNG/SVG/PDF plots.
'''
    (ROOT/'reports/sky_market_value.md').write_text(text)


def main():
    p=argparse.ArgumentParser();p.add_argument('--reuse',action='store_true');args=p.parse_args()
    df,s=daily_values(args.reuse);plots(df);e=liquidation_history(args.reuse);report(df,s,e)
    print(json.dumps(s['current'],indent=2,allow_nan=False),flush=True)


if __name__=='__main__':main()
