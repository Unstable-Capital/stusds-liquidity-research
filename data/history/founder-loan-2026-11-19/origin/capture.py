"""Trace legacy Lockstake debt and migration without broadcasting transactions."""
from __future__ import annotations
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from decimal import Decimal, getcontext
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[3]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.morpho_collect import mc_call,multicall
from scripts.sky_collect import rpow

getcontext().prec=80
OWNER='0xf65475e74c1ed6d004d5240b06e3088724dfda5d'
OWNER_TOPIC='0x'+'0'*24+OWNER[2:]
C=json.loads((ROOT/'data/raw/sky_chainlog.json').read_text())
SNAPSHOT=json.loads((OUT.parent/'snapshot.json').read_text())
END=SNAPSHOT['block']
OLD=C['LOCKSTAKE_ENGINE_OLD_V1'].lower()
NEW=C['LOCKSTAKE_ENGINE'].lower()
MIGRATOR=C['LOCKSTAKE_MIGRATOR'].lower()
USDS=C['USDS'].lower()
VAT=C['MCD_VAT'].lower()
JUG=C['MCD_JUG'].lower()
RAY=10**27
RAD=10**45
WAD=10**18


def topic(sig): return '0x'+keccak(text=sig).hex()
DRAW=topic('Draw(address,uint256,address,uint256)')
WIPE=topic('Wipe(address,uint256,uint256)')
OPEN=topic('Open(address,uint256,address)')
TRANSFER=topic('Transfer(address,address,uint256)')


def save(name,obj):
    (OUT/name).write_text(json.dumps(obj,indent=2)+'\n')


def csv_save(name,rows):
    if rows:
        keys=list(dict.fromkeys(k for row in rows for k in row))
        with (OUT/name).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)


def units(x,decimals=18):
    return format(Decimal(x)/(10**decimals),'f')


def utc(t): return datetime.fromtimestamp(t,timezone.utc).isoformat()


def legacy_logs():
    path=OUT/'legacy_owner_logs.json'
    if path.exists(): return json.loads(path.read_text())['logs']
    rpc=ResearchRpc(timeout=60)
    assert rpc.req('eth_getCode',[OLD,hex(20000000)])=='0x'
    intervals=[(lo,min(END,lo+199999)) for lo in range(20000000,END+1,200000)]
    def fetch(pair):
        lo,hi=pair
        r=ResearchRpc(timeout=60)
        result=r.req('eth_getLogs',[{'address':OLD,'fromBlock':hex(lo),'toBlock':hex(hi),'topics':[None,OWNER_TOPIC]}])
        assert result is not None,pair
        return result
    logs=[]
    with ThreadPoolExecutor(max_workers=4) as ex:
        for i,part in enumerate(ex.map(fetch,intervals)):
            logs.extend(part)
            print('legacy chunks',i+1,'/',len(intervals),flush=True)
    logs.sort(key=lambda e:(int(e['blockNumber'],16),int(e['logIndex'],16)))
    save(path.name,{'owner':OWNER,'engine':OLD,'start_block':20000000,'end_block':END,'start_code_empty':True,'logs':logs})
    return logs


def initial_inputs():
    """Fetch the retained early Draw/deposit windows when raw inputs are absent."""
    def scan(address,start,end,topics):
        def fetch(lo):
            value=ResearchRpc(timeout=60).req('eth_getLogs',[{'address':address,'fromBlock':hex(lo),'toBlock':hex(min(end,lo+199999)),'topics':topics}])
            assert value is not None
            return value
        out=[]
        with ThreadPoolExecutor(max_workers=4) as ex:
            for part in ex.map(fetch,range(start,end+1,200000)):out.extend(part)
        return sorted(out,key=lambda e:(int(e['blockNumber'],16),int(e['logIndex'],16)))
    path=OUT/'pre_stusds_draw_logs.json'
    if not path.exists():
        save(path.name,{'start':20000000,'end':23600000,'owner':OWNER_TOPIC,
             'logs':scan([OLD,NEW],20000000,23600000,[DRAW,OWNER_TOPIC]),
             'window_note':'Early history through block 23600000 includes the October launch period. The filename does not define an exact launch cutoff.'})
    path=OUT/'initial_stusds_deposit_logs.json'
    if not path.exists():
        assert ResearchRpc().req('eth_getCode',[C['STUSDS'],hex(23000000)])=='0x'
        save(path.name,{'from_block':23000000,'to_block':23600000,'start_code_empty':True,
             'logs':scan(C['STUSDS'],23000000,23600000,[topic('Deposit(address,address,uint256,uint256)')])})


def decode_flow(e):
    values=decode(['address','uint256'] if e['topics'][0]==DRAW else ['uint256'],bytes.fromhex(e['data'][2:]))
    amount=values[-1]
    timestamp=int(e['blockTimestamp'],16) if e.get('blockTimestamp') else ResearchRpc().timestamp(int(e['blockNumber'],16))
    return {'block':int(e['blockNumber'],16),'utc':utc(timestamp),'timestamp':timestamp,'engine':e['address'].lower(),
      'event':'Draw' if e['topics'][0]==DRAW else 'Wipe','owner':OWNER,'urn_index':int(e['topics'][2],16),
      'recipient':values[0] if e['topics'][0]==DRAW else None,'amount_wei':str(amount),'amount_usds':units(amount),
      'transaction_hash':e['transactionHash'],'transaction_index':int(e['transactionIndex'],16),'log_index':int(e['logIndex'],16)}


def receipt_data(hashes):
    path=OUT/'origin_receipts.json'
    cache=json.loads(path.read_text()) if path.exists() else {}
    missing=[h for h in hashes if h not in cache]
    rpc=ResearchRpc(timeout=60)
    values=rpc.batch([('eth_getTransactionReceipt',[h]) for h in missing])
    cache.update(zip(missing,values))
    assert all(v and int(v['status'],16)==1 for v in cache.values())
    save(path.name,cache)
    txpath=OUT/'origin_transactions.json'
    txcache=json.loads(txpath.read_text()) if txpath.exists() else {}
    missing=[h for h in hashes if h not in txcache]
    txcache.update(zip(missing,rpc.batch([('eth_getTransactionByHash',[h]) for h in missing])))
    save(txpath.name,txcache)
    return cache


def migrations(receipts):
    out=[]
    for h,receipt in receipts.items():
        ms=[e for e in receipt['logs'] if e['address'].lower()==MIGRATOR and len(e['topics'])==4 and e['topics'][0]==OWNER_TOPIC and e['topics'][2]==OWNER_TOPIC]
        if not ms: continue
        assert len(ms)==1
        e=ms[0];ink,debt=decode(['uint256','uint256'],bytes.fromhex(e['data'][2:]));assert debt%RAY==0
        old_index=int(e['topics'][1],16);new_index=int(e['topics'][3],16)
        draw=[x for x in receipt['logs'] if x['address'].lower()==NEW and x['topics'][0]==DRAW]
        wipe=[x for x in receipt['logs'] if x['address'].lower()==OLD and x['topics'][0]==WIPE]
        assert len(draw)==len(wipe)==1
        draw_to,draw_amount=decode(['address','uint256'],bytes.fromhex(draw[0]['data'][2:]));wipe_amount=decode(['uint256'],bytes.fromhex(wipe[0]['data'][2:]))[0]
        assert draw_to.lower()==MIGRATOR and draw_amount==wipe_amount==debt//RAY
        owner_in=owner_out=0;transfers=[];vat_files=[];flash_moves=[]
        for z in receipt['logs']:
            a=z['address'].lower()
            if a==USDS and z['topics'][0]==TRANSFER:
                src='0x'+z['topics'][1][-40:];dst='0x'+z['topics'][2][-40:];amount=int(z['data'],16)
                owner_in+=amount if dst==OWNER else 0;owner_out+=amount if src==OWNER else 0
                transfers.append({'from':src,'to':dst,'amount_wei':str(amount),'amount_usds':units(amount),'log_index':int(z['logIndex'],16)})
            if a==VAT and z['topics'][0].startswith('0x1a0b287e'):
                vat_files.append({'ilk':bytes.fromhex(z['topics'][1][2:]).rstrip(b'\0').decode(),'what':bytes.fromhex(z['topics'][2][2:]).rstrip(b'\0').decode(),'value_rad':str(int(z['topics'][3],16)),'value_usds':units(int(z['topics'][3],16),45),'log_index':int(z['logIndex'],16)})
            if a==VAT and z['topics'][0].startswith('0xbb35783b') and z['topics'][2][-40:]==C['MCD_FLASH'][2:].lower():
                flash_moves.append({'from':'0x'+z['topics'][1][-40:],'to':'0x'+z['topics'][2][-40:],'amount_rad':str(int(z['topics'][3],16))})
        assert owner_in==owner_out==0
        assert [int(x['value_rad']) for x in vat_files]==[55000000*RAD,0]
        assert len(flash_moves)==1 and int(flash_moves[0]['amount_rad'])==debt
        out.append({'transaction_hash':h,'block':int(receipt['blockNumber'],16),'old_urn_index':old_index,'new_urn_index':new_index,
          'mkr_collateral_wei':str(ink),'mkr_collateral':units(ink),'sky_collateral_wei':str(ink*24000),'debt_rad':str(debt),
          'migrated_debt_wei':str(debt//RAY),'migrated_debt_usds':units(debt//RAY),'modern_draw_recipient':draw_to,
          'old_wipe_matches_new_draw':True,'owner_usds_received_wei':'0','owner_usds_sent_wei':'0',
          'vat_debt_ceiling_changes':vat_files,'flash_repayment_moves':flash_moves,'usds_transfers':transfers})
    out.sort(key=lambda m:m['block'])
    save('migration_proof.json',out)
    csv_save('migration_summary.csv',[{k:v for k,v in row.items() if not isinstance(v,list)} for row in out])
    return out


def snapshots(logs,flows,migration_rows):
    rpc=ResearchRpc(timeout=60)
    opened={int(e['topics'][2],16):decode(['address'],bytes.fromhex(e['data'][2:]))[0] for e in logs if e['topics'][0]==OPEN}
    assert set(opened)==set(range(8))
    ilk=rpc.call(OLD,'ilk()',out_types=['bytes32'],block=END)
    new_ilk=rpc.call(NEW,'ilk()',out_types=['bytes32'],block=END)
    blockset=sorted(set([END]+[f['block'] for f in flows]+[m['block']-1 for m in migration_rows]))
    outputs=[];raws=[]
    for b in blockset:
        calls=[mc_call(VAT,'ilks(bytes32)',['bytes32'],[ilk]),mc_call(JUG,'ilks(bytes32)',['bytes32'],[ilk]),mc_call(JUG,'base()')]
        calls.extend(mc_call(VAT,'urns(bytes32,address)',['bytes32','address'],[ilk,urn]) for _,urn in sorted(opened.items()))
        vals,raw=multicall(rpc,calls,b)
        header=rpc.req('eth_getBlockByNumber',[hex(b),False]);ts=int(header['timestamp'],16)
        _,rate,_,line,_=decode(['uint256']*5,vals[0][1]);duty,rho=decode(['uint256']*2,vals[1][1]);base=decode(['uint256'],vals[2][1])[0]
        accrued=rate*rpow(duty+base,ts-rho)//RAY
        urns=[]
        for i,(ix,urn) in enumerate(sorted(opened.items())):
            ink,art=decode(['uint256','uint256'],vals[3+i][1]);urns.append({'index':ix,'urn':urn,'ink_wei':str(ink),'art_wei':str(art),'stored_debt_rad':str(art*rate),'accrued_debt_rad':str(art*accrued)})
        total_art=sum(int(u['art_wei']) for u in urns);total_ink=sum(int(u['ink_wei']) for u in urns)
        outputs.append({'block':b,'utc':utc(ts),'block_hash':header['hash'],'mkr_collateral':units(total_ink),'mkr_collateral_wei':str(total_ink),
          'normalized_debt_wei':str(total_art),'stored_debt_usds':units(total_art*rate,45),'stored_debt_rad':str(total_art*rate),
          'accrued_debt_usds':units(total_art*accrued,45),'accrued_debt_rad':str(total_art*accrued),'vat_rate_ray':str(rate),'accrued_rate_ray':str(accrued),
          'duty_ray':str(duty),'rho':rho,'vat_line_usds':units(line,45),'urns':urns})
        raws.append({'block':b,'raw_multicall':raw})
    save('legacy_balance_snapshots.json',outputs);save('legacy_balance_multicalls.json',raws)
    csv_save('legacy_balance_milestones.csv',[{k:v for k,v in o.items() if k!='urns'} for o in outputs])
    assert outputs[-1]['normalized_debt_wei']=='0'
    getter={'old_engine':OLD,'new_engine':NEW,'migrator':MIGRATOR,'old_ilk':ilk.hex(),'new_ilk':new_ilk.hex(),'migrator_mkrSkyRate':rpc.call(MIGRATOR,'mkrSkyRate()',block=END)}
    assert getter['migrator_mkrSkyRate']==24000
    rights=[]
    for b in [migration_rows[0]['block']-1,migration_rows[-1]['block'],END]:
        rights.append({'block':b,'vat_migrator_ward':rpc.call(VAT,'wards(address)',[MIGRATOR],block=b),'vat_owner_ward':rpc.call(VAT,'wards(address)',[OWNER],block=b),
          'old_engine_migrator_ward':rpc.call(OLD,'wards(address)',[MIGRATOR],block=b),'old_engine_owner_ward':rpc.call(OLD,'wards(address)',[OWNER],block=b),
          'new_engine_owner_ward':rpc.call(NEW,'wards(address)',[OWNER],block=b),'old_engine_migrator_urn4_auth':rpc.call(OLD,'isUrnAuth(address,uint256,address)',[OWNER,4,MIGRATOR],['bool'],block=b),
          'new_engine_migrator_urn0_auth':rpc.call(NEW,'isUrnAuth(address,uint256,address)',[OWNER,0,MIGRATOR],['bool'],block=b)})
    save('migration_contracts_and_permissions.json',{'immutable_reads':getter,'permissions':rights})
    return outputs


def main():
    initial_inputs()
    logs=legacy_logs();flows=[decode_flow(e) for e in logs if e['topics'][0] in [DRAW,WIPE]]
    modern=[decode_flow(e) for e in json.loads((OUT/'pre_stusds_draw_logs.json').read_text())['logs'] if e['address'].lower()==NEW]
    receipts=receipt_data(sorted({f['transaction_hash'] for f in flows+modern}))
    migrated=migrations(receipts);migrated_hashes={m['transaction_hash'] for m in migrated}
    for f in flows:
        f['migration_repayment']=f['transaction_hash'] in migrated_hashes and f['event']=='Wipe'
    for f in modern:
        f['migration_refinance']=f['transaction_hash'] in migrated_hashes
    csv_save('legacy_draws_wipes.csv',flows);save('legacy_draws_wipes.json',flows);csv_save('modern_early_draws.csv',modern)
    balances=snapshots(logs,flows,migrated)
    draws=[f for f in flows if f['event']=='Draw'];ordinary_wipes=[f for f in flows if f['event']=='Wipe' and not f['migration_repayment']]
    draw_sum=sum(int(f['amount_wei']) for f in draws);wipe_sum=sum(int(f['amount_wei']) for f in ordinary_wipes);migration_sum=sum(int(m['migrated_debt_wei']) for m in migrated)
    daily={}
    for f in flows:
        day=f['utc'][:10];d=daily.setdefault(day,{'date':day,'draw_count':0,'draw_wei':0,'ordinary_wipe_count':0,'ordinary_wipe_wei':0,'migration_wipe_count':0,'migration_wipe_wei':0})
        key='draw' if f['event']=='Draw' else 'migration_wipe' if f['migration_repayment'] else 'ordinary_wipe';d[key+'_count']+=1;d[key+'_wei']+=int(f['amount_wei'])
    for d in daily.values():
        for k in ['draw','ordinary_wipe','migration_wipe']:d[k+'_usds']=units(d[k+'_wei']);d[k+'_wei']=str(d[k+'_wei'])
    csv_save('legacy_daily_flows.csv',list(daily.values()))
    # Preserve all owner USDS movements in each event transaction, without
    # attributing unrelated transfers as loan proceeds or repayments.
    transfers=[]
    for h,receipt in receipts.items():
        for e in receipt['logs']:
            if e['address'].lower()==USDS and e['topics'][0]==TRANSFER:
                src='0x'+e['topics'][1][-40:];dst='0x'+e['topics'][2][-40:]
                if OWNER in [src,dst]:transfers.append({'tx_hash':h,'block':int(e['blockNumber'],16),'from':src,'to':dst,'amount_wei':str(int(e['data'],16)),'amount_usds':units(int(e['data'],16)),'log_index':int(e['logIndex'],16)})
    csv_save('owner_usds_transfer_evidence.csv',transfers)
    summary={'owner':OWNER,'snapshot':SNAPSHOT,'legacy_event_scan_start':20000000,'legacy_start_before_contract_deployment':True,'legacy_owner_event_count':len(logs),
      'legacy_draw_count':len(draws),'legacy_gross_cash_draw_wei':str(draw_sum),'legacy_gross_cash_draw_usds':units(draw_sum),
      'legacy_ordinary_wipe_count':len(ordinary_wipes),'legacy_ordinary_repayment_wei':str(wipe_sum),'legacy_ordinary_repayment_usds':units(wipe_sum),
      'legacy_net_cash_draw_before_migration_wei':str(draw_sum-wipe_sum),'legacy_net_cash_draw_before_migration_usds':units(draw_sum-wipe_sum),
      'migration_count':len(migrated),'migrated_debt_wei':str(migration_sum),'migrated_debt_usds':units(migration_sum),
      'migration_owner_usds_received_wei':'0','legacy_total_repayments_including_refinance_usds':units(wipe_sum+migration_sum),
      'legacy_repayments_plus_migration_minus_draws_usds':units(wipe_sum+migration_sum-draw_sum),
      'legacy_latest_debt_usds':balances[-1]['accrued_debt_usds'],'largest_legacy_draws':sorted(draws,key=lambda f:int(f['amount_wei']),reverse=True)[:5],
      'first_legacy_draw':draws[0],'first_modern_draw':modern[0],'first_modern_cash_draw':next(f for f in modern if not f['migration_refinance']),
      'warning':'Gross draws are cash generated by loans. Repayments include interest. Migration Draw/Wipe pairs refinance existing obligations and must be eliminated when aggregating cash borrowed across engines. Snapshots are end-of-block states.'}
    save('summary.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k not in ['snapshot','largest_legacy_draws','first_legacy_draw','first_modern_draw','first_modern_cash_draw']},indent=2),flush=True)


if __name__=='__main__':main()
