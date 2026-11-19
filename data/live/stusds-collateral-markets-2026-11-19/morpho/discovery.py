"""Reproduce timestamped public registry/books and pinned Midnight reads.

Existing captures are reused unless --refresh is supplied. Public books are live
API observations, independently dated, and are not historical block snapshots.
"""
import argparse
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from eth_abi import decode, encode
from eth_utils import keccak

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[3]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.morpho_collect import STUSDS, mc_call, multicall, csv_write

API=OUT/'api'
MIDNIGHT='0x471686c42792f93528b000bef54bc10e3aa2045f'
MARKET_TYPE='(uint256,address,address,(address,uint256,uint256,address)[],uint256,uint256,address,address)'
REFRESH=False


def now():
    return datetime.now(timezone.utc).isoformat()


def get(name,path,params=None):
    dst=API/(name+'.json')
    if dst.exists() and not REFRESH:
        return json.loads(dst.read_text())
    start=now()
    response=requests.get('https://api.morpho.org'+path,params=params,timeout=45)
    try:
        body=response.json()
    except ValueError:
        body={'text':response.text[:5000]}
    obj={'url':'https://api.morpho.org'+path,'params':params,'requested_at_utc':start,'received_at_utc':now(),'status':response.status_code,'response':body}
    dst.write_text(json.dumps(obj,indent=2)+'\n')
    return obj


def main():
    API.mkdir(exist_ok=True)
    snapshot=json.loads((OUT.parent/'snapshot.json').read_text())
    chains=get('chains','/v0/chains')['response']['data']
    markets=get('midnight_canonical','/v0/midnight/markets',{'chain_ids':'1','collateral_assets':STUSDS,'limit':1000})['response']
    assert markets['cursor'] is None
    markets=markets['data']
    query='query { assets(first:1000,where:{search:"stUSDS"}) { items { address symbol name decimals chain { id network } } } }'
    path=API/'asset_search_allchain.json'
    if REFRESH or not path.exists():
        start=now();r=requests.post('https://api.morpho.org/graphql',json={'query':query},timeout=45)
        path.write_text(json.dumps({'url':'https://api.morpho.org/graphql','query':query,'requested_at_utc':start,'received_at_utc':now(),'status':r.status_code,'response':r.json()},indent=2)+'\n')
    query='query { markets(first:100,where:{collateralAssetAddress_in:["'+STUSDS+'"]}) { items { marketId listed chain { id } loanAsset { address symbol decimals } collateralAsset { address symbol decimals } creationBlockNumber } } }'
    path=API/'blue_graphql_discovery.json'
    if REFRESH or not path.exists():
        start=now();r=requests.post('https://api.morpho.org/graphql',json={'query':query},timeout=45)
        path.write_text(json.dumps({'url':'https://api.morpho.org/graphql','query':query,'requested_at_utc':start,'received_at_utc':now(),'status':r.status_code,'response':r.json()},indent=2)+'\n')
    def chaincheck(c):
        cid=c['chain_id']
        response=get('blue_canonical_chain' if cid==1 else 'blue_canonical_chain_'+str(cid),'/v0/blue/markets',{'chain_id':cid,'collateral_token':STUSDS,'limit':1000})
        return {'chain_id':cid,'protocol':'blue','status':response['status'],'entries':len(response['response'].get('data',[])),'cursor':response['response'].get('cursor')}
    with ThreadPoolExecutor(max_workers=4) as ex:
        crosschain=list(ex.map(chaincheck,chains))
    mids=','.join(str(c['chain_id']) for c in chains if 'midnight' in c['supported_protocols'])
    allmid=get('midnight_canonical_allindexedchains','/v0/midnight/markets',{'chain_ids':mids,'collateral_assets':STUSDS,'limit':1000})
    crosschain.append({'chain_ids':mids,'protocol':'midnight','status':allmid['status'],'entries':len(allmid['response'].get('data',[])),'cursor':allmid['response'].get('cursor')})
    get('vaults_v2_canonical','/v0/vaults-v2',{'asset_addresses':STUSDS,'limit':1000})
    def book(m):
        return get('book_'+m['market_id'],'/v0/midnight/books/'+m['market_id'],{'depth':6745})
    with ThreadPoolExecutor(max_workers=4) as ex:
        books=list(ex.map(book,markets))
    # Borrowers sell credit/debt units into lenders' BID offers.
    active=[m for m,b in zip(markets,books) if b['status']==200]
    def quote(m):
        return get('borrow_quote_10000_'+m['market_id'],'/v0/midnight/books/'+m['market_id']+'/bids/quote',{'assets':'10000000000','taker':'0x00000000000000000000000000000000a70a1c19'})
    with ThreadPoolExecutor(max_workers=4) as ex:
        quotes=list(ex.map(quote,active))
    qmap={m['market_id']:q for m,q in zip(active,quotes)}
    calls=[]
    for m in markets:
        mid=bytes.fromhex(m['market_id'][2:])
        calls.extend([mc_call(MIDNIGHT,'toMarket(bytes32)',['bytes32'],[mid],True),mc_call(MIDNIGHT,'marketState(bytes32)',['bytes32'],[mid],True)])
    rpc=ResearchRpc(timeout=60)
    values,raw=multicall(rpc,calls,snapshot['block'])
    out=[]
    for i,(m,b) in enumerate(zip(markets,books)):
        param=(1,MIDNIGHT,m['loan_token'],[(c['token'],int(c['lltv']),int(c['liquidation_cursor']),c['oracle']) for c in m['collaterals']],m['maturity'],int(m['rcf_threshold']),m['enter_gate'],m['liquidator_gate'])
        ident='0x'+keccak(b'\xff'+bytes.fromhex(MIDNIGHT[2:])+bytes(32)+keccak(bytes.fromhex('600b380380600b5f395ff3')+encode([MARKET_TYPE],[param]))).hex()
        assert ident==m['market_id']
        ok,data=values[2*i];stateok,statedata=values[2*i+1]
        state=decode(['uint128']*4+['uint16']*7+['uint32','uint8'],statedata) if stateok else None
        if ok:
            chainparam=decode([MARKET_TYPE],data)[0]
            assert encode([MARKET_TYPE],[chainparam])==encode([MARKET_TYPE],[param])
        st=[c for c in m['collaterals'] if c['token'].lower()==STUSDS.lower()][0]
        quote_response=qmap.get(m['market_id'],{})
        item={'market_id':m['market_id'],'loan_symbol':'USDC' if m['loan_token'].lower().startswith('0xa0b869') else 'USDT','loan_token':m['loan_token'],
          'maturity':m['maturity'],'maturity_utc':datetime.fromtimestamp(m['maturity'],timezone.utc).isoformat() if m['maturity'] else None,
          'classification':'family_template' if m['maturity']==0 else 'expired' if m['maturity']<=snapshot['timestamp'] else 'future_term',
          'lltv':int(st['lltv'])/1e18,'stusds_oracle':st['oracle'],'enter_gate':m['enter_gate'],'liquidator_gate':m['liquidator_gate'],
          'listed':m['listed'],'canonical_id_hash_verified':True,'toMarket_success':ok,'total_credit_units_raw':str(state[0]) if state else None,
          'withdrawable_raw':str(state[2]) if state else None,'book_status':b['status'],
          'bid_levels':len(b['response']['data']['bids']) if b['status']==200 else None,
          'ask_levels':len(b['response']['data']['asks']) if b['status']==200 else None,
          'borrow_10000_quote_status':quote_response.get('status'),'quote_error':quote_response.get('response',{}).get('error'),
          'params':param,'market_state':state,'toMarket_raw':'0x'+data.hex(),'marketState_raw':'0x'+statedata.hex()}
        out.append(item)
    (OUT/'midnight_onchain.json').write_text(json.dumps({'snapshot':snapshot,'midnight':MIDNIGHT,'market_tuple':MARKET_TYPE,'rows':out,'raw_multicall':raw},indent=2)+'\n')
    csv_write(OUT/'midnight_markets.csv',[{k:v for k,v in m.items() if k not in ['params','market_state','toMarket_raw','marketState_raw','quote_error']} for m in out])
    (OUT/'crosschain_registry_coverage.json').write_text(json.dumps({'checks':crosschain,'limitations':'Address and name queries cover the indexed registry. Different-address bridged wrappers without a matching name need independent bridge discovery. REST API supports fewer chains than deployed protocol contracts. Books are live observations with request times, not historical RPC state.'},indent=2)+'\n')
    assert rpc.req('eth_getBlockByNumber',[hex(snapshot['block']),False])['hash']==snapshot['block_hash']
    print('Midnight',len(out),'created',sum(m['toMarket_success'] for m in out),'visible books',len(active),'quote statuses',[q['status'] for q in quotes],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--refresh',action='store_true');args=parser.parse_args();REFRESH=args.refresh
    main()
