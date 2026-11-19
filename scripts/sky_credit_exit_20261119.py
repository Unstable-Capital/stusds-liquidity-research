"""Pinned SKY credit inventory for the 2026-11-19 collateral-exit review.

Run: PYTHONPATH=. .venv/bin/python scripts/sky_credit_exit_20261119.py
Only read-only local archive calls. No overrides or signed transactions.
The immutable analysis anchor is the sibling DEX snapshot, not a moving head.
"""
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.sky_collect import rpow

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/live/sky-exit-2026-11-19/credit'
C = json.loads((ROOT/'data/raw/sky_chainlog.json').read_text())
WAD, RAY, RAD = 10**18, 10**27, 10**45
ILK = b'LSEV2-SKY-A'.ljust(32, b'\0')
POOL = '0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c'


def save(name, value):
    (OUT/name).write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')


def serial(value):
    if isinstance(value, bytes): return '0x'+value.hex()
    if isinstance(value, (tuple,list)): return [serial(v) for v in value]
    if isinstance(value, dict): return {k:serial(v) for k,v in value.items()}
    return value


def write_csv(name, rows):
    if not rows: return
    with (OUT/name).open('w') as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    snap=json.loads((ROOT/'data/live/sky-exit-2026-11-19/dex/snapshot.json').read_text())
    block,ts=snap['block'],snap['timestamp']
    r=ResearchRpc(timeout=120);r.verify_chain()
    header=r.req('eth_getBlockByNumber',[hex(block),False])
    assert header['hash']==snap['block_hash'] and int(header['timestamp'],16)==ts
    save('snapshot.json',snap)
    old=json.loads((ROOT/'data/snapshot.json').read_text())
    logpath=ROOT/'data/raw/sky_engine_open_logs.json'
    oldopens=json.loads(logpath.read_text())
    filt={'address':C['LOCKSTAKE_ENGINE'],'fromBlock':hex(old['block']+1),'toBlock':hex(block),
          'topics':['0x'+keccak(text='Open(address,uint256,address)').hex()]}
    newopens=r.req('eth_getLogs',[filt]);assert newopens is not None
    save('new_open_logs.json',{'query':filt,'logs':newopens,'prior_path':str(logpath.relative_to(ROOT)),
         'prior_sha256':hashlib.sha256(logpath.read_bytes()).hexdigest(),'prior_covered_through_block':old['block']})
    inventory={}
    for e in oldopens+newopens:
        urn=decode(['address'],bytes.fromhex(e['data'][2:]))[0]
        inventory[urn]={'owner':'0x'+e['topics'][1][-40:],'urn_index':int(e['topics'][2],16),
                        'urn':urn,'opened_block':int(e['blockNumber'],16)}
    positions=r.call_many([(C['MCD_VAT'],'urns(bytes32,address)',[ILK,u],['uint256','uint256']) for u in inventory],block=block)
    assert all(p is not None for p in positions)
    print('read_urns',len(positions),flush=True)
    def s(k,a,sig,args=(),outs=('uint256',)):
        return k,C.get(a,a),sig,args,outs
    specs=[
      s('vat_ilk','MCD_VAT','ilks(bytes32)',[ILK],['uint256']*5),
      s('jug_ilk','MCD_JUG','ilks(bytes32)',[ILK],['uint256']*2),s('jug_base','MCD_JUG','base()'),
      s('spot_ilk','MCD_SPOT','ilks(bytes32)',[ILK],['address','uint256']),s('par','MCD_SPOT','par()'),
      s('lssky_total_supply','LOCKSTAKE_SKY','totalSupply()'),s('sky_total_supply','SKY','totalSupply()'),
      s('engine_sky','LOCKSTAKE_ENGINE','sky()',outs=['address']),s('engine_lssky','LOCKSTAKE_ENGINE','lssky()',outs=['address']),
      s('engine_usds','LOCKSTAKE_ENGINE','usds()',outs=['address']),s('engine_ilk','LOCKSTAKE_ENGINE','ilk()',outs=['bytes32']),
      s('engine_fee','LOCKSTAKE_ENGINE','fee()'),s('engine_sky_balance','SKY','balanceOf(address)',[C['LOCKSTAKE_ENGINE']]),
      s('clip_stopped','LOCKSTAKE_CLIP','stopped()'),s('clip_kicks','LOCKSTAKE_CLIP','kicks()'),
      s('clip_count','LOCKSTAKE_CLIP','count()'),s('clip_due','LOCKSTAKE_CLIP','Due()'),
      s('clip_cuttee','LOCKSTAKE_CLIP','cuttee()',outs=['address']),
      s('clip_buf','LOCKSTAKE_CLIP','buf()'),s('clip_tail','LOCKSTAKE_CLIP','tail()'),
      s('clip_cusp','LOCKSTAKE_CLIP','cusp()'),s('clip_chip','LOCKSTAKE_CLIP','chip()'),s('clip_tip','LOCKSTAKE_CLIP','tip()'),
      s('dog_ilk','MCD_DOG','ilks(bytes32)',[ILK],['address','uint256','uint256','uint256']),
      s('dog_live','MCD_DOG','live()'),s('dog_Hole','MCD_DOG','Hole()'),s('dog_Dirt','MCD_DOG','Dirt()'),
      s('oracle_cap','LOCKSTAKE_ORACLE','cap()'),
      s('stusds_total_assets','STUSDS','totalAssets()'),s('stusds_total_supply','STUSDS','totalSupply()'),
      s('stusds_usds_token_balance','USDS','balanceOf(address)',[C['STUSDS']]),
      s('stusds_chi','STUSDS','chi()'),s('stusds_rho','STUSDS','rho()'),s('stusds_str','STUSDS','str()'),
      s('stusds_nav','STUSDS','convertToAssets(uint256)',[WAD]),
      s('stusds_maxwithdraw_morpho','STUSDS','maxWithdraw(address)',['0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb']),
      s('pool_reserves',POOL,'getReserves()',outs=['uint112','uint112','uint32']),
      s('pool_token0',POOL,'token0()',outs=['address']),s('pool_token1',POOL,'token1()',outs=['address']),
      s('psm_tin','MCD_LITE_PSM_USDC_A','tin()'),s('psm_tout','MCD_LITE_PSM_USDC_A','tout()'),
      s('psm_usdc','USDC','balanceOf(address)',[C['MCD_LITE_PSM_USDC_A_POCKET']]),
    ]
    values=r.call_many([(a,sig,args,outs) for _,a,sig,args,outs in specs],block=block)
    assert all(v is not None for v in values), [specs[i][0] for i,v in enumerate(values) if v is None]
    x={s[0]:v for s,v in zip(specs,values)}
    requests=[{'key':k,'address':a,'signature':sig,'args':serial(args),'output_types':outs,'value':serial(v)} for (k,a,sig,args,outs),v in zip(specs,values)]
    for k,a,sender in [('osm_peek',C['PIP_SKY'],C['LOCKSTAKE_ORACLE']),('capped_peek',C['LOCKSTAKE_ORACLE'],C['MCD_SPOT'])]:
        tx={'to':a,'from':sender,'data':calldata('peek()')}
        result=r.req('eth_call',[tx,hex(block)]);assert result
        x[k]=decode(['uint256','bool'],bytes.fromhex(result[2:]))
        requests.append({'key':k,'call':tx,'raw':result,'value':serial(x[k])})
    save('contract_reads.json',{'block':block,'reads':requests})
    save('urn_reads.json',{'block':block,'positions':{u:[str(v) for v in vals] for u,vals in zip(inventory,positions)}})
    assert x['engine_sky'].lower()==C['SKY'].lower()
    assert x['engine_lssky'].lower()==C['LOCKSTAKE_SKY'].lower()
    assert x['engine_usds'].lower()==C['USDS'].lower()
    assert x['engine_ilk']==ILK
    assert x['pool_token0'].lower()==C['SKY'].lower() and x['pool_token1'].lower()==C['USDS'].lower()
    art,stored_rate,spot,line,dust=x['vat_ilk']
    duty,rho=x['jug_ilk'];rate=rpow(duty+x['jug_base'],ts-rho)*stored_rate//RAY
    mat=x['spot_ilk'][1]/RAY
    chi=rpow(x['stusds_str'],ts-x['stusds_rho'])*x['stusds_chi']//RAY
    asset_rad=x['stusds_total_supply']*chi
    debt_rad=art*rate
    assert x['stusds_total_assets']==asset_rad//RAY
    assert max(0,asset_rad-debt_rad-x['clip_due'])//RAY==x['stusds_maxwithdraw_morpho']==0
    sky_res,usds_res,pool_ts=x['pool_reserves'];price=usds_res/sky_res
    assert sum(p[1] for p in positions)==art
    assert sum(p[0] for p in positions)==x['lssky_total_supply']
    rows=[]
    for (u,z),(ink,art_u) in zip(inventory.items(),positions):
        d=dict(z);sky=ink/WAD;debt=art_u*rate/RAD
        d.update(ink_raw=str(ink),art_raw=str(art_u),sky=sky,debt_usds=debt,
          stored_debt_usds=art_u*stored_rate/RAD,market_value_usds=sky*price,
          market_collateralization=sky*price/debt if art_u else None,
          uncapped_osm_collateralization=sky*(x['osm_peek'][0]/WAD)/debt if art_u else None,
          stored_vat_gate_unsafe=bool(art_u and spot>0 and ink*spot<art_u*stored_rate),
          accrued_vat_gate_unsafe=bool(art_u and spot>0 and ink*spot<art_u*rate),
          liquidation_price_uncapped=debt*mat/sky if art_u and sky else None,
          price_fall_to_120pct_uncapped=1-debt*mat/(sky*price) if art_u and sky else None,
          principal_price=debt/sky if art_u and sky else None,
          price_fall_to_principal=1-debt/(sky*price) if art_u and sky else None)
        rows.append(d)
    rows.sort(key=lambda z:z['debt_usds'],reverse=True)
    write_csv('positions.csv',rows)
    delegates=r.call_many([(C['LOCKSTAKE_ENGINE'],'urnVoteDelegates(address)',[p['urn']],['address']) for p in rows],block=block)
    assert all(v is not None for v in delegates)
    delegated={}
    for p,delegate in zip(rows,delegates):
        d=delegated.setdefault(delegate,{'vote_delegate':delegate,'ink_raw':0,'indebted_ink_raw':0,'urn_count':0})
        d['ink_raw']+=int(p['ink_raw']);d['urn_count']+=1
        if int(p['art_raw']):d['indebted_ink_raw']+=int(p['ink_raw'])
    nonzero=[a for a in delegated if int(a,16)]
    stakes=r.call_many([(a,'stake(address)',[C['LOCKSTAKE_ENGINE']],['uint256']) for a in nonzero],block=block)
    assert all(v is not None for v in stakes)
    for a,stake in zip(nonzero,stakes):
        delegated[a]['actual_engine_stake_raw']=stake
        delegated[a]['surplus_raw']=stake-delegated[a]['ink_raw']
        assert stake>=delegated[a]['ink_raw']
    zero='0x'+'0'*40
    delegated[zero]['actual_engine_stake_raw']=x['engine_sky_balance']
    delegated[zero]['surplus_raw']=x['engine_sky_balance']-delegated[zero]['ink_raw']
    assert delegated[zero]['surplus_raw']>=0
    save('custody_reconciliation.json',{'block':block,
         'scope':'Undelegated SKY balance at engine plus each delegate stake(engine); this does not assign debtfree collateral to creditors',
         'urn_delegate':{p['urn']:d for p,d in zip(rows,delegates)},
         'groups':[{k:str(v) if k.endswith('_raw') else v for k,v in d.items()} for d in delegated.values()]})
    indebted=[p for p in rows if int(p['art_raw'])>0]
    debtfree=[p for p in rows if int(p['art_raw'])==0]
    owners={}
    for p in indebted:
        o=owners.setdefault(p['owner'],{'owner':p['owner'],'indebted_urns':0,'sky':0,'debt_usds':0})
        o['indebted_urns']+=1;o['sky']+=p['sky'];o['debt_usds']+=p['debt_usds']
    write_csv('borrowing_owners.csv',sorted(owners.values(),key=lambda v:v['debt_usds'],reverse=True))
    pledged=sum(int(p['ink_raw']) for p in indebted)
    allink=sum(int(p['ink_raw']) for p in rows)
    unsafe=[p for p in indebted if p['stored_vat_gate_unsafe']]
    summary={'snapshot':snap,'urn_count':len(rows),'indebted_urn_count':len(indebted),
       'indebted_owner_count':len(owners),
       'new_urns_since_prior_snapshot':len(newopens),
       'all_locked_sky_raw':str(allink),'all_locked_sky':allink/WAD,
       'debt_bearing_sky_raw':str(pledged),'debt_bearing_sky':pledged/WAD,
       'debtfree_locked_sky_raw':str(allink-pledged),'debtfree_locked_sky':(allink-pledged)/WAD,
       'debt_rad':str(debt_rad),'accrued_rate_ray':str(rate),'stored_rate_ray':str(stored_rate),
       'debt_usds':debt_rad/RAD,'stored_debt_usds':art*stored_rate/RAD,
       'stusds_assets_usds':asset_rad/RAD,'stusds_unused_capacity_usds':max(0,asset_rad-debt_rad-x['clip_due'])//RAY/WAD,
       'stusds_usds_token_balance':x['stusds_usds_token_balance']/WAD,
       'lssky_total_supply_equals_all_urn_ink':True,'sum_urn_art_equals_vat_art':True,
       'sky_total_supply':x['sky_total_supply']/WAD,
       'pool_spot_usds_per_sky':price,'pool_usds_reserve':usds_res/WAD,'pool_sky_reserve':sky_res/WAD,
       'pool_spot_age_seconds':ts-pool_ts,
       'debt_bearing_spot_value_usds':pledged/WAD*price,'all_locked_spot_value_usds':allink/WAD*price,
       'aggregate_cr_spot':pledged/WAD*price/(debt_rad/RAD),
       'weakest_cr_spot':min(p['market_collateralization'] for p in indebted),
       'weakest_price_fall_to_120pct_uncapped':min(p['price_fall_to_120pct_uncapped'] for p in indebted),
       'weakest_price_fall_to_principal':min(p['price_fall_to_principal'] for p in indebted),
       'aggregate_principal_price_usds_per_sky':(debt_rad/RAD)/(pledged/WAD),
       'per_urn_principal_deficit_at_spot':sum(max(0,p['debt_usds']-p['market_value_usds']) for p in indebted),
       'uncapped_osm_usd':x['osm_peek'][0]/WAD,'uncapped_osm_valid':x['osm_peek'][1],
       'capped_oracle_usd':x['capped_peek'][0]/WAD,'oracle_cap_usd':x['oracle_cap']/WAD,
       'stored_vat_effective_feed_usd':spot*x['spot_ilk'][1]*x['par']/RAY**3,
       'mat':mat,'par':x['par']/RAY,
       'stored_gate_unsafe_urns':len(unsafe),'stored_gate_unsafe_debt_usds':sum(p['debt_usds'] for p in unsafe),
       'stored_gate_unsafe_sky':sum(p['sky'] for p in unsafe),
       'accrued_gate_unsafe_urns':sum(p['accrued_vat_gate_unsafe'] for p in indebted),
       'accrued_gate_unsafe_debt_usds':sum(p['debt_usds'] for p in indebted if p['accrued_vat_gate_unsafe']),
       'clip_stopped':x['clip_stopped'],'clip_kicks':x['clip_kicks'],'clip_count':x['clip_count'],
       'clip_due_usds':x['clip_due']/RAD,'clip_cuttee':x['clip_cuttee'],'dog_live':x['dog_live'],
       'dog_chop':x['dog_ilk'][1]/WAD,'dog_hole_usds':x['dog_ilk'][2]/RAD,'dog_dirt_usds':x['dog_ilk'][3]/RAD,
       'dog_global_Hole_usds':x['dog_Hole']/RAD,'dog_global_Dirt_usds':x['dog_Dirt']/RAD,
       'engine_exit_burn_fee':x['engine_fee']/WAD,
       'vat_dust_usds':dust/RAD,'usual_max_auction_principal_usds':x['dog_ilk'][2]*WAD//x['dog_ilk'][1]/RAD,
       'psm_tin':x['psm_tin']/WAD,'psm_tout':x['psm_tout']/WAD,'psm_usdc_balance':x['psm_usdc']/10**6,
       'top_1_urn_debt_share':indebted[0]['debt_usds']/(debt_rad/RAD),
       'top_5_urn_debt_share':sum(p['debt_usds'] for p in indebted[:5])/(debt_rad/RAD),
    }
    save('summary.json',summary)
    print(json.dumps({k:summary[k] for k in ['debt_bearing_sky_raw','debt_bearing_sky','all_locked_sky','debtfree_locked_sky','debt_usds','indebted_urn_count','pool_spot_usds_per_sky','aggregate_cr_spot','stored_gate_unsafe_debt_usds']},indent=2),flush=True)
    stress=[]
    for h in [0,.01,.02,.05,.10,.20,.30,.40,.50,.60,.70,.80,.90]:
        p=price*(1-h)
        bad=[z for z in indebted if z['sky']*p<mat*z['debt_usds']]
        loss=sum(max(0,z['debt_usds']-z['sky']*p) for z in indebted)
        stress.append({'uniform_price_haircut':h,'assumed_uniform_price_usds_per_sky':p,
          'all_locked_value_usds':allink/WAD*p,'debt_bearing_value_usds':pledged/WAD*p,
          'aggregate_cr':pledged/WAD*p/(debt_rad/RAD),
          'weakest_cr':min(z['sky']*p/z['debt_usds'] for z in indebted),
          'uncapped_120pct_unsafe_urns':len(bad),'uncapped_120pct_unsafe_debt_usds':sum(z['debt_usds'] for z in bad),
          'sum_per_urn_principal_deficit_usds':loss,'hypothetical_stusds_loss_fraction':loss/(asset_rad/RAD)})
    write_csv('uniform_price_stress.csv',stress)
    priorpath=ROOT/'data/raw/sky_market_value_liquidation_evidence.json'
    prior=json.loads(priorpath.read_text());increment={}
    for name,g in prior['groups'].items():
        q={'address':g['address'],'fromBlock':hex(prior['snapshot']['block']+1),'toBlock':hex(block),'topics':g['topics']}
        events=r.req('eth_getLogs',[q]);assert events is not None
        increment[name]={'query':q,'events':events,'prior_lifetime_counts':g['lifetime_counts'],
                         'new_event_count':len(events)}
    save('liquidation_events_increment.json',{'scope':prior['scope'],'prior_path':str(priorpath.relative_to(ROOT)),
       'prior_sha256':hashlib.sha256(priorpath.read_bytes()).hexdigest(),'prior_through_block':prior['snapshot']['block'],
       'new_through_block':block,'groups':increment})
    print('event_counts', {k:g['new_event_count'] for k,g in increment.items()},flush=True)
    # Retain the error bodies to prove the active gate, unlike the compact RPC helper
    # which intentionally suppresses response errors. This remains eth_call only:
    # no state overrides, token inventory modifications, or submitted transactions.
    caller='0x000000000000000000000000000000000000babe'
    payload=[{'jsonrpc':'2.0','id':i,'method':'eth_call','params':[
        {'from':caller,'to':C['MCD_DOG'],'gas':hex(4_000_000),
         'data':calldata('bark(bytes32,address,address)',[ILK,p['urn'],caller])},hex(block)]}
        for i,p in enumerate(indebted)]
    response=r.s.post(r.url,json=payload,timeout=120)
    assert response.status_code==200
    answers={a['id']:a for a in response.json()}
    checks=[]
    for i,p in enumerate(indebted):
        a=answers[i];error=a.get('error',{});raw=error.get('data')
        reason=None
        if isinstance(raw,str) and raw.startswith('0x08c379a0'):
            reason=decode(['string'],bytes.fromhex(raw[10:]))[0]
        checks.append({'urn':p['urn'],'debt_usds':p['debt_usds'],
          'stored_gate_unsafe':p['stored_vat_gate_unsafe'],'accrued_gate_unsafe':p['accrued_vat_gate_unsafe'],
          'request':payload[i],'response':a,'revert_reason':reason})
        assert reason==('LockstakeClipper/stopped-incorrect' if p['stored_vat_gate_unsafe'] else 'Dog/not-unsafe'), (p['urn'],a)
    save('bark_simulations.json',{'block':block,'scope':'Read-only eth_call, no overrides, no transactions',
         'successes':sum('result' in a for a in answers.values()),'checks':checks})
    sources=json.loads((ROOT/'data/raw/sky_sources/provenance.json').read_text())
    code={key:r.req('eth_getCode',[C[key],hex(block)]) for key in ['LOCKSTAKE_ENGINE','LOCKSTAKE_CLIP','STUSDS','MCD_DOG']}
    save('provenance.json',{'script':'scripts/sky_credit_exit_20261119.py','source_files':sources,
       'contract_runtime':{k:{'address':C[k],'bytes':(len(v)-2)//2,'keccak':'0x'+keccak(bytes.fromhex(v[2:])).hex()} for k,v in code.items()},
       'read_methods':['eth_chainId','eth_getBlockByNumber','eth_call','eth_getLogs','eth_getCode'],
       'token_unit':'SKY has 18 decimals; raw position ink retains exact integers',
       'debt_unit':'USDS-equivalent Vat rad; 1 USDS = 1e45 rad',
       'source_limit':'Pinned public source reviewed; this file does not claim a fresh compiler-level runtime equivalence proof.'})
    print('bark_proofs',len(checks),'unsafe_stopped',len(unsafe),flush=True)


if __name__=='__main__':main()
