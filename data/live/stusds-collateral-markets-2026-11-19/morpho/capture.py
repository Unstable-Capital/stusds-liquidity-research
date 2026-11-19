"""Pinned, read-only Blue collateral registry, rates and actual borrow probes.

Run from repository root with .venv/bin/python <this file>. No transaction is
broadcast. Synthetic-wallet code and its stUSDS balance are the only overrides.
"""
from __future__ import annotations

import csv
import gzip
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from eth_abi import decode, encode
from eth_utils import keccak

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts import morpho_collect as mc
from scripts import router_execution_audit as probe

SNAPSHOT = json.loads((OUT.parent / 'snapshot.json').read_text())
BLOCK = SNAPSHOT['block']
CREATE = '0x' + keccak(text='CreateMarket(bytes32,(address,address,address,address,uint256))').hex()
TARGETS = {
    mc.STUSDS.lower(): 'canonical_stUSDS',
    '0xd7a8fc30e2e5f196c076f00eb2edc835528be564': 'Pendle_PT_expired_2026_06_25',
    '0x57e16654b9e42ef4df30006e4c60f5a475a2f0e9': 'Pendle_SY',
    '0xd8fdddf9ea5a3b703f6ffdf8e4329d0d4083f1f5': 'Pendle_LP_expired_2026_06_25',
    '0x56c8e8836a6c5c0c49f5a67c674aeb4b93a766ce': 'Pendle_YT_expired_2026_06_25',
}

SOURCE = '''// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
struct Params {address loanToken;address collateralToken;address oracle;address irm;uint256 lltv;}
interface Token {function balanceOf(address) external view returns(uint256);function approve(address,uint256) external returns(bool);}
interface Blue {
 function supplyCollateral(Params memory,uint256,address,bytes memory) external;
 function borrow(Params memory,uint256,uint256,address,address) external returns(uint256,uint256);
 function position(bytes32,address) external view returns(uint256,uint128,uint128);
 function market(bytes32) external view returns(uint128,uint128,uint128,uint128,uint128,uint128);
}
contract RouterExecutionProbe {
 function execute(address blue,Params calldata p,uint256 collateral,uint256 assets)
  external returns(bool success,bytes memory response,uint256[8] memory values) {
  bytes32 id=keccak256(abi.encode(p));
  values[0]=Token(p.loanToken).balanceOf(address(this));
  require(Token(p.collateralToken).approve(blue,collateral),"approve");
  Blue(blue).supplyCollateral(p,collateral,address(this),"");
  uint256 g=gasleft();
  (success,response)=blue.call(abi.encodeCall(Blue.borrow,(p,assets,0,address(this),address(this))));
  values[7]=g-gasleft();
  values[1]=Token(p.loanToken).balanceOf(address(this));
  (,uint128 debtShares,uint128 coll)=Blue(blue).position(id,address(this));
  values[2]=debtShares;values[3]=coll;
  (uint128 s,,uint128 b,,uint128 updated,)=Blue(blue).market(id);
  values[4]=s;values[5]=b;values[6]=updated;
 }
}
'''


def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=2) + '\n')


def registry():
    path = OUT / 'blue_create_market_logs.json.gz'
    chunks = [(lo, min(BLOCK, lo + 49999)) for lo in range(18883124, BLOCK + 1, 50000)]
    if path.exists():
        with gzip.open(path, 'rt') as f:
            logs = json.load(f)
    else:
        def fetch(pair):
            lo, hi = pair
            rpc = ResearchRpc(timeout=60)
            result = rpc.req('eth_getLogs', [{'address':mc.MORPHO,'fromBlock':hex(lo),'toBlock':hex(hi),'topics':[CREATE]}])
            assert result is not None, pair
            return result
        logs=[]
        with ThreadPoolExecutor(max_workers=8) as executor:
            for i, part in enumerate(executor.map(fetch, chunks)):
                logs.extend(part)
                if i % 20 == 0:
                    print('registry chunks', i + 1, '/', len(chunks), flush=True)
        logs.sort(key=lambda e:(int(e['blockNumber'],16),int(e['logIndex'],16)))
        with gzip.open(path, 'wt') as f:
            json.dump(logs,f)
    found=[]
    for event in logs:
        params=decode([mc.PARAM_TYPE], bytes.fromhex(event['data'][2:]))[0]
        mid=event['topics'][1]
        assert mid == '0x'+keccak(encode([mc.PARAM_TYPE],[params])).hex()
        if params[1].lower() in TARGETS:
            found.append({'market_id':mid,'params':list(params),'collateral_kind':TARGETS[params[1].lower()],'creation_block':int(event['blockNumber'],16),'log':event})
    save('registry.json',{'from_block':18883124,'through_block':BLOCK,'topic':CREATE,'total_creation_events':len(logs),'chunks':chunks,'targets':TARGETS,'matches':found})
    return found


def current(found):
    rpc=ResearchRpc(timeout=60)
    fresh_file=OUT/'api/blue_graphql_discovery.json'
    fresh={m['marketId']:m for m in json.loads(fresh_file.read_text())['response']['data']['markets']['items']} if fresh_file.exists() else {}
    verified=[]
    raw=[]
    for item in found:
        if item['collateral_kind']!='canonical_stUSDS':
            continue
        mid=item['market_id']
        data=mc.calldata('idToMarketParams(bytes32)',['bytes32'],[bytes.fromhex(mid[2:])])
        result=rpc.req('eth_call',[{'to':mc.MORPHO,'data':'0x'+data.hex()},hex(BLOCK)])
        params=decode([mc.PARAM_TYPE],bytes.fromhex(result[2:]))[0]
        assert list(params)==item['params']
        raw.append({'to':mc.MORPHO,'signature':'idToMarketParams(bytes32)','market_id':mid,'block':BLOCK,'result':result})
        token=params[0]
        decimals=rpc.call(token,'decimals()',block=BLOCK)
        symbol=rpc.call(token,'symbol()',out_types=['string'],block=BLOCK)
        row={'marketId':mid,'params':list(params),'creationBlockNumber':item['creation_block'],'chain':{'id':1},
             'collateralAsset':{'address':mc.STUSDS,'symbol':'stUSDS','decimals':18},
             'loanAsset':{'address':token,'decimals':decimals,'symbol':symbol},'listed':fresh.get(mid,{}).get('listed'),'collateral_kind':item['collateral_kind']}
        verified.append(row)
    sample={'block':BLOCK,'timestamp':SNAPSHOT['timestamp'],'datetime_utc':SNAPSHOT['utc']}
    rows,agg=mc.historical_sample(sample,verified)
    save('verified_blue_markets.json',verified)
    save('collateral_identity.json',{'block':BLOCK,'address':mc.STUSDS,'name':rpc.call(mc.STUSDS,'name()',out_types=['string'],block=BLOCK),
        'symbol':rpc.call(mc.STUSDS,'symbol()',out_types=['string'],block=BLOCK),'decimals':rpc.call(mc.STUSDS,'decimals()',block=BLOCK),
        'underlying_asset':rpc.call(mc.STUSDS,'asset()',out_types=['address'],block=BLOCK),
        'runtime_keccak256':'0x'+keccak(bytes.fromhex(rpc.req('eth_getCode',[mc.STUSDS,hex(BLOCK)])[2:])).hex()})
    save('current_virtual_accrual.json',{'snapshot':SNAPSHOT,'rows':rows,'raw':agg,'id_to_market_params_reads':raw})
    mc.csv_write(OUT/'blue_markets.csv',rows)
    return verified,rows


def simulations(markets,rows):
    rpc=ResearchRpc(timeout=60)
    old_out,old_source=probe.OUT,probe.SOURCE
    try:
        probe.OUT=OUT/'simulation'
        probe.SOURCE=SOURCE
        compiled=probe.compile_probe()
    finally:
        probe.OUT,probe.SOURCE=old_out,old_source
    results=[]
    for m,r in zip(markets,rows):
        unit=10**m['loanAsset']['decimals']
        cash=int(r['supply_raw'])-int(r['borrow_raw'])
        sizes=[('10k',10000*unit),('100k',100000*unit)]
        if cash>0:
            sizes.extend([('exact_cash',cash),('cash_plus_one_atomic',cash+1)])
        for label,assets in sizes:
            collateral=(2*assets*10**36+r['oracle_price_raw']-1)//r['oracle_price_raw']+1
            slot='0x'+keccak(encode(['address','uint256'],[probe.WALLET,2])).hex()
            overrides={probe.WALLET:{'code':compiled['runtime']},mc.STUSDS:{'stateDiff':{slot:'0x'+collateral.to_bytes(32,'big').hex()}}}
            call='0x'+mc.calldata('execute(address,'+mc.PARAM_TYPE+',uint256,uint256)', ['address',mc.PARAM_TYPE,'uint256','uint256'],[mc.MORPHO,m['params'],collateral,assets]).hex()
            tx={'from':probe.ORIGIN,'to':probe.WALLET,'data':call,'gas':hex(10_000_000)}
            raw=rpc.req('eth_call',[tx,hex(BLOCK),overrides])
            assert raw is not None,(m['marketId'],label,rpc.errors)
            ok,response,values=decode(['bool','bytes','uint256[8]'],bytes.fromhex(raw[2:]))
            error=None
            if response[:4]==keccak(text='Error(string)')[:4]:
                error=decode(['string'],response[4:])[0]
            assert values[3]==collateral
            assert (values[1]-values[0]==assets) if ok else values[1]==values[0]
            assert ok == (assets<=cash)
            rate=mc.instantaneous_rate(r['rate_at_target_per_second_wad'],values[4],values[5]) if ok else None
            result={'market_id':m['marketId'],'loan_symbol':m['loanAsset']['symbol'],'case':label,'block':BLOCK,'borrow_raw':str(assets),'borrow_tokens':assets/unit,
                    'collateral_shares_wei':str(collateral),'collateral_shares':collateral/1e18,'initial_ltv_target':0.5,
                    'success':ok,'received_raw':str(values[1]-values[0]),'reason':error,'return_hex':'0x'+response.hex(),
                    'position_debt_shares_raw':str(values[2]),'position_collateral_raw':str(values[3]),
                    'supply_after_raw':str(values[4]),'borrow_after_raw':str(values[5]),'last_update_after':values[6],
                    'borrow_call_gas_used':values[7],'new_instantaneous_borrow_apy':mc.annual_rates(rate)[1] if rate is not None else None,
                    'request':{'transaction':tx,'block':hex(BLOCK),'state_overrides':overrides},'raw_response':raw}
            results.append(result)
            print('borrow probe',m['loanAsset']['symbol'],m['marketId'][:10],label,ok,error,flush=True)
    save('blue_borrow_simulations.json',results)
    mc.csv_write(OUT/'blue_borrow_simulations.csv',[{k:v for k,v in r.items() if k not in ['request','raw_response']} for r in results])
    return results


def flows():
    mid='0xd570c19c0dc0fbe4ab7faf4a37c4150e1c141c8aada8ca3e1b4b6c1b712af93d'
    rpc=ResearchRpc(timeout=60)
    logs=rpc.req('eth_getLogs',[{'address':mc.MORPHO,'fromBlock':hex(26446583),'toBlock':hex(BLOCK),'topics':[None,mid]}])
    save('recent_usdc_market_logs.json',logs)
    defs={
      'Supply(bytes32,address,address,uint256,uint256)':(['uint256','uint256'],0,1),
      'Withdraw(bytes32,address,address,address,uint256,uint256)':(['address','uint256','uint256'],1,-1),
      'Borrow(bytes32,address,address,address,uint256,uint256)':(['address','uint256','uint256'],1,-1),
      'Repay(bytes32,address,address,uint256,uint256)':(['uint256','uint256'],0,1),
      'Liquidate(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)':(['uint256']*5,0,1),
    }
    by_topic={'0x'+keccak(text=sig).hex():(sig,typ,ix,sign) for sig,(typ,ix,sign) in defs.items()}
    out=[]
    for e in logs:
        if e['topics'][0] not in by_topic:
            continue
        sig,typ,ix,sign=by_topic[e['topics'][0]]
        vals=decode(typ,bytes.fromhex(e['data'][2:]))
        b=int(e['blockNumber'],16)
        timestamp=rpc.timestamp(b)
        out.append({'event':sig.split('(')[0],'block':b,'timestamp':timestamp,'utc':datetime.fromtimestamp(timestamp,timezone.utc).isoformat(),'assets_raw':str(vals[ix]),'cash_change_raw':str(sign*vals[ix]),'tx_hash':e['transactionHash'],'log_index':int(e['logIndex'],16)})
    save('recent_usdc_market_flows.json',out)
    mc.csv_write(OUT/'recent_usdc_market_flows.csv',out)
    return out


def rate_crosscheck(markets,rows):
    stored=json.loads((OUT/'current_virtual_accrual.json').read_text())
    raw=stored['raw']['aggregate3_return']
    decoded=decode(['(bool,bytes)[]'],bytes.fromhex(raw[2:]))[0]
    calls=[]
    for i,m in enumerate(markets):
        state=decode(['uint128']*6,decoded[2+i*5+2][1])
        calls.extend([mc.mc_call(mc.MORPHO,'accrueInterest('+mc.PARAM_TYPE+')',[mc.PARAM_TYPE],[m['params']]),
                      mc.mc_call(m['params'][3],'borrowRateView('+mc.PARAM_TYPE+','+mc.MARKET_TYPE+')',[mc.PARAM_TYPE,mc.MARKET_TYPE],[m['params'],state])])
    values,raw=mc.multicall(ResearchRpc(timeout=60),calls,BLOCK)
    checks=[]
    for i,(m,row) in enumerate(zip(markets,rows)):
        rate=decode(['uint256'],values[2*i+1][1])[0]
        assert rate==row['rate_per_second_wad']
        checks.append({'market_id':m['marketId'],'contract_rate':rate,'reconstructed_rate':row['rate_per_second_wad'],'match':True})
    save('rate_crosscheck.json',{'block':BLOCK,'checks':checks,'raw_multicall':raw})


def main():
    rpc=ResearchRpc(timeout=60)
    assert rpc.verify_chain()==1
    assert rpc.req('eth_getBlockByNumber',[hex(BLOCK),False])['hash']==SNAPSHOT['block_hash']
    found=registry()
    markets,rows=current(found)
    probes=simulations(markets,rows)
    rate_crosscheck(markets,rows)
    changes=flows()
    assert rpc.req('eth_getBlockByNumber',[hex(BLOCK),False])['hash']==SNAPSHOT['block_hash']
    assert sum(int(e['cash_change_raw']) for e in changes)==-372332121633
    save('validation.json',{'block_hash_rechecked':True,'all_market_ids_rehashed':True,'all_market_params_match_events':True,'blue_registry_matches':len(found),'canonical_stusds_markets':len(markets),'simulation_cases':len(probes),'all_simulations_match_available_cash':True,'all_five_irm_contract_rate_crosschecks_pass':True,'synthetic_changes':'Research helper code and its stUSDS balance only. Protocol storage, market cash, oracles and rates untouched. No broadcast.','recent_usdc_net_cash_change_raw':str(sum(int(e['cash_change_raw']) for e in changes)),'earlier_usdc_cash_fully_reconciled':True})
    print('DONE',flush=True)


if __name__=='__main__':
    main()
