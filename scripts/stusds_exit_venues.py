"""Refresh Ethereum stUSDS exit venues without submitting swaps or orders.

New evidence is isolated under stusds_exit_venues*. Core RPC reads share one
finalized block; public aggregator responses are live and separately timestamped.
Run with --reuse to regenerate processed outputs without refreshing observations.
"""
import argparse
import csv
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import POOL, SMALL_POOL, STUSDS, USDS, WAD
from scripts.dex_v4 import STATE_VIEW

RAW = ROOT / 'data/raw'
OUT = ROOT / 'data/processed'
USDC = '0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'
SYNTHETIC_QUOTE_ADDRESS = '0x000000000000000000000000000000000000dead'
TOKENS = {'USDS': USDS, 'USDC': USDC,
          'USDT': '0xdac17f958d2ee523a2206206994597c13d831ec7',
          'DAI': '0x6b175474e89094c44da98b954eedeac495271d0f',
          'WETH': '0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2',
          'sUSDS': '0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'}


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def http(label, url, params=None, body=None):
    result = {'label': label, 'url': url, 'params': params, 'body': body,
              'retrieved_at_utc': utc(), 'prior_attempts': []}
    try:
        for attempt in range(3):
            response = requests.post(url, json=body, timeout=45) if body is not None else requests.get(url, params=params, timeout=45)
            if response.status_code != 429 or attempt == 2:
                break
            result['prior_attempts'].append({'http_status': 429, 'retrieved_at_utc': utc()})
            time.sleep(8 * (attempt + 1))
        result['http_status'] = response.status_code
        result['response_sha256'] = hashlib.sha256(response.content).hexdigest()
        try:
            result['response'] = response.json()
        except ValueError:
            result['response_excerpt'] = response.text[:1000]
    except requests.RequestException as error:
        result['error'] = type(error).__name__
    return result


def discover():
    specs = [('curve', 'https://api.curve.finance/v1/getPools/all/ethereum'),
             ('dexscreener', f'https://api.dexscreener.com/token-pairs/v1/ethereum/{STUSDS}'),
             ('gecko_page1', f'https://api.geckoterminal.com/api/v2/networks/eth/tokens/{STUSDS}/pools?page=1'),
             ('gecko_page2', f'https://api.geckoterminal.com/api/v2/networks/eth/tokens/{STUSDS}/pools?page=2'),
             ('coingecko_contract', f'https://api.coingecko.com/api/v3/coins/ethereum/contract/{STUSDS}')]
    with ThreadPoolExecutor(max_workers=4) as pool:
        result = list(pool.map(lambda x: http(*x), specs))
    save(RAW / 'stusds_exit_venues_discovery.json', result)
    return result


def chain_state(discovery, pinned_block=None):
    rpc = ResearchRpc(); rpc.verify_chain()
    header = rpc.req('eth_getBlockByNumber', ['finalized' if pinned_block is None else hex(pinned_block), False])
    block = int(header['number'], 16)
    snap = {'block': block, 'block_hash': header['hash'], 'timestamp': int(header['timestamp'], 16),
            'as_of_utc': datetime.fromtimestamp(int(header['timestamp'], 16), timezone.utc).isoformat(),
            'retrieved_at_utc': utc(), 'chain_id': 1, 'provider': 'local_private_ethereum_archive'}
    nav = rpc.call(STUSDS, 'convertToAssets(uint256)', [WAD], ['uint256'], block)
    old = json.loads((RAW / 'dex_uniswap_v4_state.json').read_text())
    v4 = {p['pool_id']: {'pool_id': p['pool_id'], 'name': p['name']} for p in old['pools']}
    curve_addresses = {POOL, SMALL_POOL}
    directory_rows = []
    for response in discovery:
        data = response.get('response', {})
        if response['label'].startswith('gecko') and isinstance(data, dict):
            for p in data.get('data', []):
                if not isinstance(p, dict): continue
                a = p['attributes']; address = a['address'].lower()
                directory_rows.append({'directory': response['label'], 'address': address, 'name': a['name']})
                if len(address) == 66:
                    v4.setdefault(address, {'pool_id': address, 'name': a['name']})
        if response['label'] == 'curve' and isinstance(data, dict):
            for p in data.get('data', {}).get('poolData', []):
                if STUSDS in [x.lower() for x in p.get('coinsAddresses', [])]:
                    curve_addresses.add(p['address'].lower())
                    directory_rows.append({'directory': 'curve', 'address': p['address'].lower(), 'name': p['name']})
        if response['label'] == 'dexscreener' and isinstance(data, list):
            for p in data:
                directory_rows.append({'directory': 'dexscreener', 'address': p.get('pairAddress'),
                                       'name': p.get('dexId')})
    v4_rows = []
    for p in v4.values():
        pid = bytes.fromhex(p['pool_id'][2:])
        slot, liquidity = rpc.call_many([(STATE_VIEW, 'getSlot0(bytes32)', [pid], ['uint160','int24','uint24','uint24']),
                                        (STATE_VIEW, 'getLiquidity(bytes32)', [pid], ['uint128'])], block=block)
        if slot is None or liquidity is None: raise RuntimeError('Missing v4 state')
        v4_rows.append({**p, 'sqrtPriceX96': str(slot[0]), 'tick': slot[1],
                        'protocol_fee_packed': slot[2], 'lp_fee_millionths': slot[3],
                        'lp_fee_percent': slot[3] / 10000, 'active_liquidity': str(liquidity)})
    curve = []
    for address in sorted(curve_addresses):
        spec = [('coin0','coins(uint256)',[0],['address']), ('coin1','coins(uint256)',[1],['address']),
                ('balance0','balances(uint256)',[0],['uint256']), ('balance1','balances(uint256)',[1],['uint256']),
                ('rates','stored_rates()',[],['uint256[]']), ('fee','fee()',[],['uint256'])]
        values = rpc.call_many([(address,s,a,t) for _,s,a,t in spec],block=block)
        if any(v is None for v in values): raise RuntimeError('Missing Curve state')
        p = {'address': address, **dict(zip([s[0] for s in spec], values))}
        assert STUSDS in [p['coin0'].lower(), p['coin1'].lower()]
        # The dust pool has identity internal rates, so value its vault tokens
        # with each ERC4626 convertToAssets rather than its invariant rates.
        p['coin_nav_usds_raw'] = [WAD if p[f'coin{i}'].lower()==USDS else rpc.call(
            p[f'coin{i}'],'convertToAssets(uint256)',[WAD],['uint256'],block) for i in [0,1]]
        if any(v is None for v in p['coin_nav_usds_raw']): raise RuntimeError('Missing token NAV')
        p['tvl_usds_at_nav'] = sum(p[f'balance{i}'] * p['coin_nav_usds_raw'][i] / WAD**2 for i in [0,1])
        j = 1 if p['coin0'].lower() == STUSDS else 0
        p['counterasset'] = p[f'coin{j}']
        p['counterasset_value_usds_at_nav'] = p[f'balance{j}'] * p['coin_nav_usds_raw'][j] / WAD**2
        curve.append(p)
    quotes = []
    for size in [10000, 100000, 1000000]:
        amount = size * WAD**2 // nav
        out = rpc.call(POOL, 'get_dy(int128,int128,uint256)', [1,0,amount], ['uint256'], block)
        if out is None: raise RuntimeError('Missing Curve quote')
        quotes.append({'notional_usds': size, 'input_stusds_raw': str(amount), 'output_usds_raw': str(out),
                       'output_usds': out / WAD, 'discount_to_nav_pct': (1 - out * WAD / (amount * nav)) * 100})
    original = json.loads((RAW / 'dex_factory_checks.json').read_text())
    factory_specs = []
    for row in original['pools']:
        token = TOKENS[row['counterasset']]
        sig, args = ('getPool(address,address,uint24)', [STUSDS,token,row['fee_millionths']]) if row['dex']=='Uniswap v3' else ('getPair(address,address)', [STUSDS,token])
        factory_specs.append((row['factory'],sig,args,['address']))
    values = rpc.call_many(factory_specs,block=block)
    if any(x is None for x in values): raise RuntimeError('Missing factory response')
    factory_rows = [{**row,'pool':value} for row,value in zip(original['pools'],values)]
    result = {'snapshot': snap, 'nav_raw': str(nav), 'state_view': STATE_VIEW, 'v4_pools': v4_rows,
              'curve_pools': curve, 'curve_sell_quotes': quotes, 'directory_entries': directory_rows,
              'factory_checks': factory_rows, 'factory_scope': original['scope']}
    save(RAW / 'stusds_exit_venues_chain.json', result)
    print('Finalized venue state', block, 'v4 pools', len(v4_rows), flush=True)
    return result


def live_quote(provider, size):
    rpc = ResearchRpc(); block = rpc.head()
    nav = rpc.call(STUSDS, 'convertToAssets(uint256)', [WAD], ['uint256'], block)
    amount = size * WAD**2 // nav
    if provider == 'KyberSwap':
        raw = http(provider, 'https://aggregator-api.kyberswap.com/ethereum/api/v1/routes',
                   {'tokenIn':STUSDS,'tokenOut':USDC,'amountIn':str(amount)})
    elif provider == 'Velora':
        raw = http(provider, 'https://api.paraswap.io/prices',
                   {'srcToken':STUSDS,'destToken':USDC,'srcDecimals':18,'destDecimals':6,
                    'amount':str(amount),'side':'SELL','network':1,'version':'6.2'})
    elif provider == 'CoW':
        raw = http(provider, 'https://api.cow.fi/mainnet/api/v1/quote', body={
                   'sellToken':STUSDS,'buyToken':USDC,'sellAmountBeforeFee':str(amount),
                   'kind':'sell','from':SYNTHETIC_QUOTE_ADDRESS,'priceQuality':'fast'})
        raw['synthetic_from_note'] = 'Public quote only; address is not a user wallet; no order or signature submitted.'
    else:
        raw = http(provider, 'https://api.1inch.com/swap/v6.1/1/quote',
                   {'src':STUSDS,'dst':USDC,'amount':str(amount)})
    raw.update(provider=provider, notional_usds=size, nav_block=block, nav_raw=str(nav), input_stusds_raw=str(amount))
    save(RAW / f'stusds_exit_venues_quote_{provider.lower()}_{size}.json', raw)
    print('Live quote', provider, size, raw.get('http_status'), flush=True)
    return raw


def summarize(chain, quotes):
    rows = []
    for raw in quotes:
        data = raw.get('response', {}); data = data if isinstance(data,dict) else {}
        provider = raw['provider']; output = None; route = ''; first_hops = []
        if provider == 'KyberSwap':
            r = data.get('data',{}).get('routeSummary',{})
            output = r.get('amountOut')
            route = '; '.join(' → '.join(h.get('exchange','') for h in leg) for leg in r.get('route',[]))
            for leg in r.get('route',[]):
                if leg and leg[0].get('tokenIn','').lower() == STUSDS:
                    h = leg[0]
                    first_hops.append({'exchange':h['exchange'],'pool':h['pool'],'input_raw':h['swapAmount'],
                                       'input_fraction':int(h['swapAmount'])/int(raw['input_stusds_raw']),
                                       'counterasset':h['tokenOut'],'counterasset_out_raw':h['amountOut'],
                                       'leg_final_token':leg[-1]['tokenOut'],'leg_final_output_raw':leg[-1]['amountOut'],
                                       'provider_pool_block':h.get('poolExtra',{}).get('blockNumber')})
        elif provider == 'Velora':
            r = data.get('priceRoute',{}); output = r.get('destAmountAfterFee',r.get('destAmount'))
            route = '; '.join(' → '.join('+'.join(e['exchange'] for e in swap['swapExchanges']) for swap in leg['swaps']) for leg in r.get('bestRoute',[]))
        elif provider == 'CoW':
            r = data.get('quote',{}); output = r.get('buyAmount')
            route = 'Solver quote; underlying route not exposed' if output else ''
        else:
            output = data.get('dstAmount'); route = '1inch response' if output else ''
        status = 'no_usable_quote'
        if output is not None:
            status = 'indicative_quote_not_transaction_simulated' if raw.get('http_status')==200 else 'error_response_indicative_route_only'
        if provider=='CoW' and output is not None and not data.get('verified',False):
            status='unverified_fast_quote_no_order_id'
        rows.append({'provider':provider,'notional_usds':raw['notional_usds'],'retrieved_at_utc':raw['retrieved_at_utc'],
                     'nav_block':raw['nav_block'],'http_status':raw.get('http_status'),
                     'output_usdc':int(output)/10**6 if output is not None else None,
                     'discount_to_nav_pct_assuming_usdc_usds_par':(1-int(output)*10**12*WAD/(int(raw['input_stusds_raw'])*int(raw['nav_raw'])))*100 if output is not None else None,
                     'status':status,'provider_error':data.get('error',data.get('errorType')),
                     'provider_verified':data.get('verified'),
                     'route':route,'stusds_first_hops':first_hops})
    summary = {'snapshot':chain['snapshot'],'curve_pools':chain['curve_pools'],
               'v4_pools':chain['v4_pools'],'direct_curve_quotes':chain['curve_sell_quotes'],
               'factory_checks':len(chain['factory_checks']),
               'factory_nonzero':sum(int(x['pool'],16)>0 for x in chain['factory_checks']),
               'live_quotes':rows,
               'limitations':'Ethereum exact canonical token; bounded directory and factory search. API quotes are live, not fixed-block execution simulations. HTTP failure is not proof of absent liquidity. No order/signature/swap submitted.'}
    save(OUT / 'stusds_exit_venues_summary.json', summary)
    with (OUT/'stusds_exit_venues_quotes.csv').open('w',newline='') as f:
        fields=[k for k in rows[0] if k!='stusds_first_hops']; w=csv.DictWriter(f,fields);w.writeheader()
        w.writerows({k:v for k,v in row.items() if k in fields} for row in rows)
    return summary


def main():
    p=argparse.ArgumentParser();p.add_argument('--reuse',action='store_true');args=p.parse_args()
    if args.reuse:
        chain=json.loads((RAW/'stusds_exit_venues_chain.json').read_text())
        quotes=[json.loads(p.read_text()) for p in sorted(RAW.glob('stusds_exit_venues_quote_*.json'))]
    else:
        chain=chain_state(discover())
        specs=[('KyberSwap',10000),('KyberSwap',100000),('KyberSwap',1000000),('Velora',1000000),('CoW',100000),('1inch',100000)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            quotes=list(pool.map(lambda spec:live_quote(*spec),specs))
    summary=summarize(chain,quotes)
    for q in summary['live_quotes']:
        print(q['provider'],q['notional_usds'],q['output_usdc'],q['status'],q['route'],flush=True)


if __name__=='__main__':main()
