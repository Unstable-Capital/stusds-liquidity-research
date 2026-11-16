"""Read-only current Kyber/Velora quotes. Never build/sign/send transactions.

API state is live, not pinned to the research snapshot. For every quote, the
normalizing ERC4626 NAV is read from a numbered Ethereum block near retrieval.
Velora's destAmountAfterFee is preferred over pre-partner-fee destAmount.
"""
import concurrent.futures
import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import STUSDS,WAD,write_csv

USDC='0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'
SIZES=[10000,25000,50000,100000,250000,500000,1000000,2000000,5000000]

def fetch_quote(spec):
    provider,side,size=spec
    rpc=ResearchRpc();block=rpc.head()
    nav=rpc.call(STUSDS,'convertToAssets(uint256)',[WAD],['uint256'],block)
    amount=size*10**6 if side=='buy' else size*WAD*WAD//nav
    token_in,token_out,in_dec,out_dec=(USDC,STUSDS,6,18) if side=='buy' else (STUSDS,USDC,18,6)
    if provider=='KyberSwap':
        url='https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'
        params={'tokenIn':token_in,'tokenOut':token_out,'amountIn':str(amount)}
    else:
        url='https://api.paraswap.io/prices'
        params={'srcToken':token_in,'destToken':token_out,'srcDecimals':in_dec,'destDecimals':out_dec,
                'amount':str(amount),'side':'SELL','network':1,'version':'6.2'}
    stamp=datetime.now(timezone.utc).isoformat()
    base={'provider':provider,'side':side,'notional_stable_units':size,'retrieved_at_utc':stamp,
          'nav_block':block,'nav_usds_per_stusds':nav/WAD,'input_units':amount/10**in_dec,
          'output_units':None,'price_stable_per_stusds':None,'discount_to_nav_bps_assuming_usdc_usds_par':None,
          'gas_usd_estimate':None,'status':'unavailable','route':''}
    raw={'url':url,'params':params,'retrieved_at_utc':stamp,'nav_block':block,'nav_raw':str(nav)}
    try:
        response=requests.get(url,params=params,timeout=40)
        # Respect transient public API limits. Persist prior failures and never
        # interpret rate limiting as lack of market liquidity.
        raw['prior_attempts']=[]
        for delay in [10,20]:
            if response.status_code!=429:break
            raw['prior_attempts'].append({'http_status':429,'time_utc':datetime.now(timezone.utc).isoformat()})
            time.sleep(delay)
            response=requests.get(url,params=params,timeout=40)
        raw['http_status']=response.status_code
        data=response.json();raw['response']=data
        if provider=='KyberSwap':
            route=data.get('data',{}).get('routeSummary',{})
            out=route.get('amountOut');base['gas_usd_estimate']=route.get('gasUsd')
            base['route']='; '.join(' -> '.join(hop['exchange'] for hop in leg) for leg in route.get('route',[]))
        else:
            route=data.get('priceRoute',{})
            out=route.get('destAmountAfterFee',route.get('destAmount'))
            base['gas_usd_estimate']=route.get('gasCostUSD')
            base['route']='; '.join(' -> '.join('+'.join(e['exchange'] for e in swap['swapExchanges'])
                                  for swap in leg['swaps']) for leg in route.get('bestRoute',[]))
        if out is not None:
            base['output_units']=int(out)/10**out_dec
            price=(base['input_units']/base['output_units']) if side=='buy' else (base['output_units']/base['input_units'])
            base['price_stable_per_stusds']=price
            base['discount_to_nav_bps_assuming_usdc_usds_par']=(1-price/(nav/WAD))*10000
            base['status']='quoted_not_transaction_simulated'
        else: raw['error']='API returned no route'
    except Exception as error:raw['error']=type(error).__name__
    (ROOT/f'data/raw/dex_aggregator_{provider.lower()}_{side}_{size}.json').write_text(json.dumps(raw,indent=2)+'\n')
    print(provider,side,size,base['status'],base['discount_to_nav_bps_assuming_usdc_usds_par'],flush=True)
    return base

if __name__=='__main__':
    specs=[(provider,side,size) for provider in ['KyberSwap','Velora'] for side in ['buy','sell'] for size in SIZES]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        rows=list(executor.map(fetch_quote,specs))
    write_csv(ROOT/'data/processed/dex_aggregator_quotes.csv',rows)
