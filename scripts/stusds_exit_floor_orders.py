"""Read public maker books and CoW quotes for a 99%-of-NAV stUSDS exit.

Only GET order-book requests, POST price quotes, and read-only Ethereum calls.
No order creation, signing, cancellation, transaction submission, or approvals.
"""
import json
import csv
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from decimal import Decimal, getcontext

getcontext().prec=70

from common.research_rpc import ResearchRpc

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data/live/stusds-exit-floor-2026-11-19/orders'
ST='0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
USDC='0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'
SCRV='0x0655977feb2f289a4ab78af67bab0d17aab84367'
LO='0xcab2fa2eeab7065b45cbcf6e3936dde2506b4f6c'
SENDER='0x3d3eb0d658a73c3c537e5669a66d60783c040b8a'
WAD=10**18


def save(name,x):
    (OUT/name).write_text(json.dumps(x,indent=2,allow_nan=False)+'\n')


def http(name,url,params=None,body=None,timeout=50):
    x={'name':name,'url':url,'params':params,'body':body,'started_utc':datetime.now(timezone.utc).isoformat()}
    try:
        r=requests.get(url,params=params,timeout=timeout) if body is None else requests.post(url,json=body,timeout=timeout)
        x['http_status']=r.status_code
        x['headers']={k:v for k,v in r.headers.items() if k.lower() in ['date','x-request-id','content-type']}
        try:x['response']=r.json()
        except ValueError:x['text']=r.text
    except requests.RequestException as e:
        x['error']=type(e).__name__
    x['completed_utc']=datetime.now(timezone.utc).isoformat()
    save(name+'.json',x)
    print(name,x.get('http_status',x.get('error')),flush=True)
    return x


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    snap=json.loads((OUT.parent/'snapshot.json').read_text());r=ResearchRpc(timeout=120)
    header=r.req('eth_getBlockByNumber',[hex(snap['block']),False]);assert header['hash']==snap['block_hash']
    nav=r.call(ST,'convertToAssets(uint256)',[WAD],['uint256'],snap['block'])
    save('anchor.json',{**snap,'nav_raw':str(nav),'nav_usds_per_stusds':nav/WAD,
      '99pct_nav_usdc_per_stusds':nav/WAD*.99,'note':'USDC and USDS parity assumed. Public API quotes have separately retained live timestamps.'})
    jobs=[]
    base='https://limit-order.kyberswap.com'
    jobs.append(('kyber_pairs',base+'/read-partner/api/v1/orders/pairs',{'chainId':1},None))
    for symbol,maker in [('usdc',USDC),('scrvusd',SCRV)]:
        jobs.append(('kyber_book_'+symbol,base+'/read-partner/api/v1/orders',{'chainId':1,'makerAsset':maker,'takerAsset':ST,'page':1,'pageSize':100},None))
    for quality in ['fast','optimal']:
        for size in [10000,100000]:
            amount=size*WAD*WAD//nav
            body={'sellToken':ST,'buyToken':USDC,'sellAmountBeforeFee':str(amount),'kind':'sell','from':SENDER,'priceQuality':quality}
            jobs.append((f'cow_{quality}_{size}','https://api.cow.fi/mainnet/api/v1/quote',None,body))
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda args:http(*args),jobs))


def other_books():
    pairs=json.loads((OUT/'kyber_pairs.json').read_text())['response']['data']['pairs']
    exitpairs=[p for p in pairs if p['takerAsset'].lower()==ST]
    save('exit_pairs.json',{'pair_count_returned':len(pairs),'exit_pairs':exitpairs})
    jobs=[('kyber_book_'+p['makerAsset'][-8:],'https://limit-order.kyberswap.com/read-partner/api/v1/orders',
        {'chainId':1,'makerAsset':p['makerAsset'],'takerAsset':ST,'page':1,'pageSize':100},None)
        for p in exitpairs if p['makerAsset'].lower() not in [USDC,SCRV]]
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(lambda args:http(*args),jobs))


def maker_checks():
    orders=[]
    for f in OUT.glob('kyber_book_*.json'):
        orders+=json.loads(f.read_text()).get('response',{}).get('data',{}).get('orders',[])
    r=ResearchRpc(timeout=120);b=json.loads((OUT/'anchor.json').read_text())['block'];out=[]
    for q in orders:
        a=q['makerAsset'];m=q['maker'];contract=q['contractAddress'];h=bytes.fromhex(q['orderHash'].removeprefix('0x'))
        specs=[(a,'symbol()',[],['string']),(a,'decimals()',[],['uint8']),
          (a,'balanceOf(address)',[m],['uint256']),(a,'allowance(address,address)',[m,contract],['uint256']),
          (contract,'remainingRaw(bytes32)',[h],['uint256']),(contract,'remaining(bytes32)',[h],['uint256'])]
        v=r.call_many(specs,block=b)
        pred=r.req('eth_call',[{'to':contract,'data':'0x'+q['predicate'].removeprefix('0x')},hex(b)])
        out.append({'order_id':q['id'],'maker_asset':a,'maker':m,'symbol':v[0],'decimals':v[1],
          'balance_raw':str(v[2]),'allowance_raw':str(v[3]),
          'remaining_raw':str(v[4]) if v[4] is not None else None,'remaining':str(v[5]) if v[5] is not None else None,
          'predicate_return':pred})
    save('maker_chain_checks.json',{'block':b,'checks':out})


def followups():
    nav=int(json.loads((OUT/'anchor.json').read_text())['nav_raw'])
    jobs=[]
    for size in [10000,100000]:
        jobs.append((f'cow_stream_{size}','https://api.cow.fi/mainnet/api/v1/quote/stream',None,
          {'sellToken':ST,'buyToken':USDC,'sellAmountBeforeFee':str(size*WAD*WAD//nav),
           'kind':'sell','from':SENDER,'timeout':15000}))
    base='https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'
    analysis=json.loads((OUT/'maker_order_analysis.json').read_text())['orders']
    for symbol in ['WETH','C1USD','USDT','scrvUSD']:
        candidates=[o for o in analysis if o['counterasset_symbol']==symbol]
        best=max(candidates,key=lambda o:Decimal(o['counterasset_per_stusds_after_order_fee']))
        name='scrvusd_conversion' if symbol=='scrvUSD' else 'counterasset_conversion_'+symbol.lower()
        jobs.append((name,base,{'tokenIn':best['maker_asset'],'tokenOut':USDC,
          'amountIn':best['net_counterasset_raw']},None))
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(lambda q:http(*q),jobs))


def analyze():
    anchor=json.loads((OUT/'anchor.json').read_text());b=anchor['block'];nav=int(anchor['nav_raw'])
    checks=json.loads((OUT/'maker_chain_checks.json').read_text());by_id={c['order_id']:c for c in checks['checks']}
    orders=[]
    for f in OUT.glob('kyber_book_*.json'):
        x=json.loads(f.read_text())
        for o in x.get('response',{}).get('data',{}).get('orders',[]):
            assert o['takerAsset'].lower()==ST
            c=by_id[o['id']];decimal=c['decimals'];assert decimal==o['makerAssetDecimals']
            residual=int(o['makingAmount'])-int(o['filledMakingAmount'])
            available=min(residual,int(o['availableMakingAmount']),int(c['balance_raw']),int(c['allowance_raw']))
            taking=available*int(o['takingAmount'])//int(o['makingAmount'])
            fee_bps=int(o['makerTokenFeePercent'])
            if o['isTakerAssetFee']:
                net_making=available
                taker_fee=(taking*fee_bps+9999)//10000
                total_taking=taking+taker_fee
            else:
                net_making=available-(available*fee_bps+9999)//10000
                taker_fee=0
                total_taking=taking
            rate=Decimal(net_making)*WAD/(Decimal(10)**decimal*total_taking) if total_taking else None
            d={'order_id':o['id'],'maker':o['maker'],'maker_asset':o['makerAsset'],'counterasset_symbol':c['symbol'],
              'raw_source_file':f.name,'full_making_raw':o['makingAmount'],'full_taking_raw':o['takingAmount'],
              'api_residual_making_raw':str(residual),'available_making_raw':str(available),
              'net_counterasset_raw':str(net_making),'stusds_taking_raw':str(total_taking),
              'fee_bps':fee_bps,'fee_on_taker_input':o['isTakerAssetFee'],'fee_rounding':'ceil, consistent with saved route fills',
              'counterasset_per_stusds_after_order_fee':str(rate) if rate else None,
              'capacity_stusds':total_taking/WAD,'capacity_usds_nav':total_taking*nav/WAD**2,
              'predicate_true_at_anchor':c['predicate_return']=='0x'+'0'*63+'1',
              'remaining_raw_chain':c['remaining_raw'],'remaining_chain':c['remaining'],
              'expires_utc':datetime.fromtimestamp(o['expiredAt'],timezone.utc).isoformat(),
              'signature_present':bool(o.get('signature')),'execution_status':'Maker signature supplied by public API. Predicate, balance, allowance and residual state checked. Full fill validation is separate.'}
            if c['symbol'] in ['USDC','USDT','USDS']:
                d['discount_to_nav_percent_at_counterasset_parity']=float((1-rate/(Decimal(nav)/WAD))*100)
                d['meets_99pct_nav_at_parity']=rate>=Decimal(nav)*Decimal('.99')/WAD
            orders.append(d)
    save('maker_order_analysis.json',{'anchor':anchor,'order_count':len(orders),'orders':orders})
    r=ResearchRpc(timeout=120)
    scrv_order=next(o for o in orders if o['counterasset_symbol']=='scrvUSD')
    maker=scrv_order['maker'];full=int(scrv_order['net_counterasset_raw']);one=942165*10**12
    crv='0xf939e0a03fb07f59a73314e73794be0e57ac1b4e';pool='0x4dece678ceceb27446b35c672dc7d61f30bad69e'
    v=r.call_many([(SCRV,'asset()',[],['address']),(SCRV,'convertToAssets(uint256)',[WAD],['uint256']),
      (SCRV,'maxRedeem(address)',[maker],['uint256']),(SCRV,'previewRedeem(uint256)',[one],['uint256']),
      (SCRV,'previewRedeem(uint256)',[full],['uint256']),
      (pool,'coins(uint256)',[0],['address']),(pool,'coins(uint256)',[1],['address'])],block=b)
    assert all(x is not None for x in v) and v[0].lower()==crv
    assert v[5].lower()==USDC and v[6].lower()==crv
    q=r.call_many([(pool,'get_dy(int128,int128,uint256)',[1,0,v[3]],['uint256']),
                  (pool,'get_dy(int128,int128,uint256)',[1,0,v[4]],['uint256'])],block=b)
    save('scrvusd_conversion_onchain.json',{'block':b,'scrvusd':SCRV,'asset':crv,
      'asset_per_scrvusd_raw':str(v[1]),'max_redeem_maker_raw':str(v[2]),
      'counterasset_pool':pool,'tiny_input_stusds':1,'tiny_net_scrvusd_raw':str(one),
      'tiny_crvusd_raw':str(v[3]),'tiny_usdc_raw':str(q[0]),'tiny_usdc_per_stusds':q[0]/10**6,
      'tiny_discount_to_nav_percent':(1-q[0]*10**12/nav)*100,
      'residual_stusds_input_raw':scrv_order['stusds_taking_raw'],'full_scrvusd_input_raw':str(full),
      'full_crvusd_raw':str(v[4]),'full_usdc_raw':str(q[1]),'full_usdc':q[1]/10**6,
      'full_discount_to_nav_percent':(1-q[1]*10**30/(int(scrv_order['stusds_taking_raw'])*nav))*100,
      'scope':'Exact ERC4626 previews and downstream Curve get_dy at common block. Full callback execution is separate.'})
    cows=[]
    for f in OUT.glob('cow_*.json'):
        x=json.loads(f.read_text());z=x.get('response',{})
        if x.get('text','').startswith('data: '):
            events=[json.loads(line[6:]) for line in x['text'].splitlines() if line.startswith('data: ')]
            save(f.stem+'_events.json',{'events':events})
            z=events[-1] if events else {}
        q=z.get('quote')
        if not q:continue
        amount=int(x['body']['sellAmountBeforeFee']);total=int(q['sellAmount'])+int(q['feeAmount'])
        assert total==amount
        output=int(q['buyAmount'])
        cows.append({'file':f.name,'size_usds_nav':amount*nav/WAD**2,'stusds_input_raw':str(amount),
          'output_usdc':output/10**6,'discount_to_nav_percent':(1-output*10**30/(amount*nav))*100,
          'fee_stusds':int(q['feeAmount'])/WAD,'provider_verified':z.get('verified'),'quote_id':z.get('id'),
          'expiration':z.get('expiration'),'protocol_fee_bps_reported':z.get('protocolFeeBps'),
          'meets_99pct_nav_before_any_extra_protocol_fee':output*10**30*100>=amount*nav*99,
          'status':'Unverified indicative quote, no order submitted' if not z.get('verified') else 'Provider verified quote, no order submitted'})
    save('cow_analysis.json',{'anchor':anchor,'quotes':cows,
      'fee_note':'Input includes the quoted feeAmount. The API also reports protocolFeeBps=2. Even the unadjusted buyAmount misses the99%NAVfloor, so fee-field interpretation cannot reverse the conclusion.'})
    print('analyzed',len(orders),'orders',len(cows),'CoW quotes',flush=True)


if __name__=='__main__':
    import sys
    if '--analyze' in sys.argv:analyze()
    elif '--chain-checks' in sys.argv:maker_checks()
    elif '--followups' in sys.argv:followups()
    elif '--other-books' in sys.argv:other_books()
    else:main()
