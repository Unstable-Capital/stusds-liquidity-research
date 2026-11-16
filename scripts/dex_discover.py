"""Discover venues and check CEX instruments; discovery prices are not used as NAV."""
import concurrent.futures
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data/raw'
STUSDS = '0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'

def fetch(label, url, params=None):
    stamp = datetime.now(timezone.utc).isoformat()
    try:
        response = requests.get(url, params=params, timeout=40)
        result = {'source': label, 'url': url, 'params': params, 'retrieved_at_utc': stamp,
                  'http_status': response.status_code,
                  'response_sha256': hashlib.sha256(response.content).hexdigest()}
        if response.ok:
            result['data'] = response.json()
        else:
            result['error'] = 'HTTP failure; no listing inference'
        return result
    except Exception as error:
        return {'source': label, 'url': url, 'retrieved_at_utc': stamp,
                'error': type(error).__name__}

def discover():
    specs = [
        ('curve', 'https://api.curve.finance/v1/getPools/all/ethereum'),
        ('dexscreener', f'https://api.dexscreener.com/token-pairs/v1/ethereum/{STUSDS}'),
        ('gecko', f'https://api.geckoterminal.com/api/v2/networks/eth/tokens/{STUSDS}/pools?page=1'),
        ('coingecko', f'https://api.coingecko.com/api/v3/coins/ethereum/contract/{STUSDS}'),
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda item: fetch(*item), specs))
    for result in results:
        (RAW / f"dex_discovery_{result['source']}.json").write_text(json.dumps(result, indent=2)+'\n')
    curve = next(r for r in results if r['source'] == 'curve')
    matches = [p for p in curve.get('data', {}).get('data', {}).get('poolData', [])
               if STUSDS in json.dumps(p).lower()]
    (RAW/'dex_curve_pools.json').write_text(json.dumps(matches, indent=2)+'\n')
    return results

def cex():
    specs = [
        ('Binance', 'https://api.binance.com/api/v3/exchangeInfo'),
        ('Coinbase', 'https://api.exchange.coinbase.com/products'),
        ('Kraken', 'https://api.kraken.com/0/public/AssetPairs'),
        ('OKX', 'https://www.okx.com/api/v5/public/instruments?instType=SPOT'),
        ('Bybit', 'https://api.bybit.com/v5/market/instruments-info?category=spot'),
        ('Bitget', 'https://api.bitget.com/api/v2/spot/public/symbols'),
        ('Gate', 'https://api.gateio.ws/api/v4/spot/currency_pairs'),
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(lambda item: fetch(*item), specs))
    results=[]
    for response in responses:
        data=response.pop('data', None)
        entries=[]
        if isinstance(data,list): entries=data
        elif isinstance(data,dict):
            source=response['source']
            if source=='Binance': entries=data.get('symbols',[])
            elif source=='Kraken': entries=list(data.get('result',{}).values())
            elif source=='Bybit': entries=data.get('result',{}).get('list',[])
            else: entries=data.get('data',[])
        matches=[entry for entry in entries if 'STUSDS' in json.dumps(entry).upper()]
        response['instrument_count']=len(entries)
        response['stusds_matches']=matches
        response['conclusion']='no stUSDS instruments found' if entries and not matches else 'matches found' if matches else 'unverified; endpoint failed or empty'
        results.append(response)
    (RAW/'dex_cex_checks.json').write_text(json.dumps(results,indent=2)+'\n')
    for result in results: print(result['source'], result['conclusion'], result.get('http_status'))
    return results

if __name__=='__main__':
    RAW.mkdir(parents=True, exist_ok=True)
    discover()
    cex()
