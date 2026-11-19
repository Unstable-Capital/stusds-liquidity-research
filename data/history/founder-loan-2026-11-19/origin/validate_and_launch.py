"""Validate debt replay, historical cash settlement and launch-era exposure."""
import json
import sys
from decimal import Decimal
from pathlib import Path
from eth_abi import decode
from eth_utils import keccak

sys.path.insert(0,str(Path(__file__).resolve().parent))
import capture as c


def main():
    rpc=c.ResearchRpc(timeout=60)
    assert rpc.req('eth_getBlockByNumber',[hex(c.END),False])['hash']==c.SNAPSHOT['hash']
    receipts=json.loads((c.OUT/'origin_receipts.json').read_text())
    snapshots=json.loads((c.OUT/'legacy_balance_snapshots.json').read_text())
    flows=json.loads((c.OUT/'legacy_draws_wipes.json').read_text())
    migrations=json.loads((c.OUT/'migration_proof.json').read_text())
    migrations.sort(key=lambda m:m['block'])
    old_ilk=rpc.call(c.OLD,'ilk()',out_types=['bytes32'],block=c.END)
    new_ilk=rpc.call(c.NEW,'ilk()',out_types=['bytes32'],block=c.END)
    urns={u['urn']:u['index'] for u in snapshots[-1]['urns']}
    art={u:0 for u in urns}
    frobs=[]
    for receipt in sorted(receipts.values(),key=lambda r:(int(r['blockNumber'],16),int(r['transactionIndex'],16))):
        for e in receipt['logs']:
            if e['address'].lower()!=c.VAT or e['topics'][0][:10]!='0x76088703':continue
            data=decode(['bytes'],bytes.fromhex(e['data'][2:]))[0]
            ilk,urn,v,w,dink,dart=decode(['bytes32','address','address','address','int256','int256'],data[4:196])
            if ilk!=old_ilk or urn not in urns:continue
            art[urn]+=dart
            assert art[urn]>=0
            frobs.append({'block':int(e['blockNumber'],16),'tx_hash':e['transactionHash'],'log_index':int(e['logIndex'],16),
              'urn':urn,'urn_index':urns[urn],'dart_wei':str(dart),'art_after_wei':str(art[urn]),'all_art_after':{k:str(v) for k,v in art.items()}})
    checks=[]
    for s in snapshots:
        prior=[f for f in frobs if f['block']<=s['block']]
        state=prior[-1]['all_art_after'] if prior else {u:'0' for u in urns}
        for u in s['urns']:
            assert int(state[u['urn']])==int(u['art_wei']),(s['block'],u['index'])
        checks.append({'block':s['block'],'all_eight_normalized_debt_balances_match':True})
    c.save('legacy_normalized_debt_replay.json',{'events':frobs,'checks':checks,'all_final_art_zero':all(a==0 for a in art.values())})
    # Actual USDS token receipts verify every old-engine cash draw and payment.
    settlement=[]
    for flow in flows:
        rec=receipts[flow['transaction_hash']]
        amount=int(flow['amount_wei'])
        desired_src='0x'+'0'*40 if flow['event']=='Draw' else c.MIGRATOR if flow['migration_repayment'] else c.OWNER
        desired_dst=c.OWNER if flow['event']=='Draw' else c.OLD
        matches=[e for e in rec['logs'] if e['address'].lower()==c.USDS and e['topics'][0]==c.TRANSFER and '0x'+e['topics'][1][-40:]==desired_src and '0x'+e['topics'][2][-40:]==desired_dst and int(e['data'],16)==amount]
        assert len(matches)==1,(flow,desired_src,desired_dst)
        settlement.append({'tx_hash':flow['transaction_hash'],'event':flow['event'],'amount_wei':str(amount),'from':desired_src,'to':desired_dst,'matching_usds_transfer_log_index':int(matches[0]['logIndex'],16)})
    c.save('legacy_cash_settlement_validation.json',settlement)

    # A current-Jug annual accrual formula can overstate settled legacy debt.
    # Direct drip calls make this distinction explicit at migration blocks.
    controls=[]
    before_by_block={s['block']:s for s in snapshots}
    for m in migrations:
        b=m['block'];before=before_by_block[b-1]
        old_urn=next(u for u in before['urns'] if u['index']==m['old_urn_index'])
        calls=[c.mc_call(c.JUG,'drip(bytes32)',['bytes32'],[old_ilk]),c.mc_call(c.VAT,'ilks(bytes32)',['bytes32'],[old_ilk]),c.mc_call(c.JUG,'ilks(bytes32)',['bytes32'],[old_ilk])]
        vals,raw=c.multicall(rpc,calls,b)
        _,rate,_,_,_=decode(['uint256']*5,vals[1][1]);duty,rho=decode(['uint256']*2,vals[2][1])
        art_before=int(old_urn['art_wei'])
        pending_debt_wei=(art_before*rate+c.RAY-1)//c.RAY
        paid=int(m['migrated_debt_wei'])
        controls.append({'block':b,'old_urn_index':m['old_urn_index'],'new_urn_index':m['new_urn_index'],'actual_migrated_debt_wei':str(paid),
          'actual_migrated_debt_usds':c.units(paid),'debt_if_old_Jug_dripped_first_wei':str(pending_debt_wei),'debt_if_old_Jug_dripped_first_usds':c.units(pending_debt_wei),
          'uncollected_pending_accrual_wei':str(pending_debt_wei-paid),'uncollected_pending_accrual_usds':c.units(pending_debt_wei-paid),
          'actual_stored_rate_ray':before['vat_rate_ray'],'counterfactual_dripped_rate_ray':str(rate),'old_Jug_rho_before':before['rho'],
          'old_Jug_rho_before_utc':c.utc(before['rho']),'drip_succeeded':True,'raw_multicall':raw})
    gap=sum(int(v['uncollected_pending_accrual_wei']) for v in controls)
    c.save('legacy_pending_accrual_control.json',{'scope':'Read-only counterfactual drip at each actual migration block, multiplied by the migrated urn normalized debt observed in its predecessor block. Actual receipts used the unchanged stored old Vat rate and did not call old-ilk drip. No claim of a legal interest waiver or a user-specific privilege.','rows':controls,'total_uncollected_pending_accrual_wei':str(gap),'total_uncollected_pending_accrual_usds':c.units(gap)})

    deposits=json.loads((c.OUT/'initial_stusds_deposit_logs.json').read_text())['logs']
    first=deposits[0]
    first_large=next(e for e in deposits if decode(['uint256','uint256'],bytes.fromhex(e['data'][2:]))[0]>=10**24)
    checkpoints=[('first_observed_small_deposit',int(first['blockNumber'],16)),('first_single_deposit_at_least_1m_USDS',int(first_large['blockNumber'],16))]
    # Keep the date definition explicit. A prelaunch dust deposit does not
    # establish the public product launch date.
    new_urns=[rpc.call(c.NEW,'ownerUrns(address,uint256)',[c.OWNER,i],['address'],block=c.END) for i in range(4)]
    launch=[]
    for label,b in checkpoints:
        header=rpc.req('eth_getBlockByNumber',[hex(b),False]);ts=int(header['timestamp'],16)
        calls=[c.mc_call(c.VAT,'ilks(bytes32)',['bytes32'],[new_ilk]),c.mc_call(c.JUG,'ilks(bytes32)',['bytes32'],[new_ilk]),c.mc_call(c.JUG,'base()'),
          c.mc_call(c.C['STUSDS'],'totalAssets()'),c.mc_call(c.C['STUSDS'],'totalSupply()')]
        calls.extend(c.mc_call(c.VAT,'urns(bytes32,address)',['bytes32','address'],[new_ilk,urn]) for urn in new_urns)
        values,raw=c.multicall(rpc,calls,b)
        total_art,stored_rate,_,_,_=decode(['uint256']*5,values[0][1]);duty,rho=decode(['uint256']*2,values[1][1]);base=decode(['uint256'],values[2][1])[0]
        rate=stored_rate*c.rpow(duty+base,ts-rho)//c.RAY
        amounts=[decode(['uint256','uint256'],v[1]) for v in values[5:]]
        art=sum(a[1] for a in amounts);sky=sum(a[0] for a in amounts)
        launch.append({'label':label,'block':b,'utc':c.utc(ts),'hash':header['hash'],'owner_debt_usds':c.units(art*rate,45),
          'owner_debt_rad':str(art*rate),'owner_stored_debt_usds':c.units(art*stored_rate,45),'owner_sky_collateral':c.units(sky),
          'entire_sky_engine_debt_usds':c.units(total_art*rate,45),'stusds_assets_usds':c.units(decode(['uint256'],values[3][1])[0]),
          'stusds_total_shares':c.units(decode(['uint256'],values[4][1])[0]),'raw_multicall':raw})
    c.save('stusds_launch_context.json',{'checkpoints':launch,'first_observed_deposit':first,'first_large_deposit':first_large,'definition':'First single >=1m-USDS primary deposit is an explicit on-chain launch-era checkpoint. The first observed dust deposit occurs earlier and is not presented as the public launch.'})
    fee_readings=[{'block':b,'legacy_exit_fee_wad':str(rpc.call(c.OLD,'fee()',block=b)),'new_exit_fee_wad':str(rpc.call(c.NEW,'fee()',block=b)) if b>=22370185 else None} for b in [21123785,22517759,c.END]]
    c.save('exit_fee_readings.json',fee_readings)
    preexistence=[]
    for b in [21123785,22517760,23000000]:
        code=rpc.req('eth_getCode',[c.C['STUSDS'],hex(b)])
        assert code=='0x'
        preexistence.append({'block':b,'stusds_address':c.C['STUSDS'],'code':code})
    c.save('stusds_absent_at_earlier_loans.json',preexistence)
    summary=json.loads((c.OUT/'summary.json').read_text());summary['normalized_debt_replay_matches_all_snapshots']=True;summary['actual_legacy_cash_transfers_verified']=len(settlement);summary['legacy_uncollected_pending_accrual_at_migration_usds']=c.units(gap);summary['stusds_launch_context']=launch
    c.save('summary.json',summary)
    print('NORMALIZED REPLAY AND CASH SETTLEMENT PASS',len(checks),len(settlement))
    print('PENDING ACCRUAL NOT MIGRATED',c.units(gap))
    for item in launch:print('LAUNCH',item['label'],item['block'],item['utc'],item['owner_debt_usds'],'assets',item['stusds_assets_usds'])


if __name__=='__main__':main()
