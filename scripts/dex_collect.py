"""Pinned-block Curve quotes and hourly historical NAV/discounts from Ethereum.

All notional sizes are in USDS units. A 1 USDS = 1 USD assumption is used only
for display, not for calculating the share discount to USDS-denominated NAV.
Quotes include pool fees and impact, exclude gas/MEV, and are independent calls
at the original state (not a simulation of sequential trades).
"""
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata

STUSDS='0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
USDS='0xdc035d45d973e3ec169d2276ddab16f1e407384f'
POOL='0x2c7c98a3b1582d83c43987202aeff638312478ae'
SMALL_POOL='0xb0cefac820228827a3f40deedbca88d5de44bca9'
SIZES=[1,100,1000,10000,25000,50000,100000,250000,500000,1000000,2000000,5000000]
WAD=10**18

def write_csv(path,rows):
    with path.open('w',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader();writer.writerows(rows)

def calls_for_block(block, include_ladder=False):
    specs=[('nav',STUSDS,'convertToAssets(uint256)',[WAD]),
           ('usds_balance',POOL,'balances(uint256)',[0]),
           ('stusds_balance',POOL,'balances(uint256)',[1]),
           ('fee',POOL,'fee()',[]),('amplification',POOL,'A()',[]),
           ('offpeg_fee_multiplier',POOL,'offpeg_fee_multiplier()',[])]
    for n in ([1,10000,100000,500000,1000000] if not include_ladder else SIZES):
        specs.append((f'buy_{n}',POOL,'get_dy(int128,int128,uint256)',[0,1,n*WAD]))
    # Fixed share sizes permit one batch; true equal-NAV-notional sells added below.
    for n in [1,10000,100000,500000,1000000]:
        specs.append((f'sell_shares_{n}',POOL,'get_dy(int128,int128,uint256)',[1,0,n*WAD]))
    requests=[('eth_call',[{'to':to,'data':calldata(sig,args)},hex(block)])
              for _,to,sig,args in specs]
    return specs,requests

def decode_row(block,timestamp,specs,raw):
    decoded={key:int(result,16) if result and result!='0x' else None
             for (key,*_),result in zip(specs,raw)}
    if any(decoded[key] is None for key in ['nav','usds_balance','stusds_balance']):
        raise RuntimeError(f'Missing core Curve state at block {block}')
    nav=decoded['nav']/WAD
    row={'block':block,'timestamp':timestamp,'datetime_utc':datetime.fromtimestamp(timestamp,timezone.utc).isoformat(),
         'nav_usds_per_stusds':nav,'usds_balance':decoded['usds_balance']/WAD,
         'stusds_balance':decoded['stusds_balance']/WAD,
         'pool_tvl_usds_at_nav':(decoded['usds_balance']+decoded['stusds_balance']*nav)/WAD,
         'fee_base_bps':decoded['fee']/1e6,'amplification':decoded['amplification'],
         'offpeg_multiplier':decoded['offpeg_fee_multiplier']/1e10}
    row['cash_fraction']=(row['usds_balance']/row['pool_tvl_usds_at_nav']
                          if row['pool_tvl_usds_at_nav']>0 else None)
    for n in [1,10000,100000,500000,1000000]:
        output=decoded.get(f'buy_{n}')
        row[f'buy_{n}_stusds_out']=None if output is None else output/WAD
        price=None if not output else n/(output/WAD)
        row[f'buy_{n}_price_usds']=price
        row[f'buy_{n}_discount_bps']=None if price is None else (1-price/nav)*10000
    for n in [1,10000,100000,500000,1000000]:
        output=decoded.get(f'sell_shares_{n}')
        price=None if output is None else output/WAD/n
        row[f'sell_{n}_shares_usds_out']=None if output is None else output/WAD
        row[f'sell_{n}_shares_price_usds']=price
        row[f'sell_{n}_shares_discount_bps']=None if price is None else (1-price/nav)*10000
    return row

def collect():
    rpc=ResearchRpc(timeout=90);rpc.verify_chain()
    snapshot=json.loads((ROOT/'data/snapshot.json').read_text())
    blocks=list(csv.DictReader((ROOT/'data/blocks.csv').open()))
    rows=[]
    raw_handle=(ROOT/'data/raw/dex_hourly_rpc.jsonl').open('w')
    for idx,point in enumerate(blocks):
        block=int(point['block']);timestamp=int(point['timestamp'])
        specs,requests=calls_for_block(block)
        raw=rpc.batch(requests)
        raw_handle.write(json.dumps({'block':block,'timestamp':timestamp,'specs':specs,'results':raw})+'\n')
        rows.append(decode_row(block,timestamp,specs,raw))
        if idx%120==0: print('Curve hourly',idx,len(blocks),flush=True)
    raw_handle.close()
    write_csv(ROOT/'data/processed/dex_hourly.csv',rows)
    block=snapshot['block'];timestamp=snapshot['timestamp']
    nav=rpc.call(STUSDS,'convertToAssets(uint256)',[WAD],['uint256'],block)
    specs=[];requests=[]
    for size in SIZES:
        sell_shares=size*WAD*WAD//nav
        for side,amount,i,j in [('buy',size*WAD,0,1),('sell',sell_shares,1,0)]:
            specs.append({'notional_usds':size,'side':side,'amount_in':str(amount),'i':i,'j':j})
            requests.append(('eth_call',[{'to':POOL,'data':calldata('get_dy(int128,int128,uint256)',[i,j,amount])},hex(block)]))
    results=rpc.batch(requests)
    (ROOT/'data/raw/dex_quote_ladder_rpc.json').write_text(json.dumps({'block':block,'timestamp':timestamp,'pool':POOL,'nav_raw':str(nav),'specs':specs,'results':results},indent=2)+'\n')
    ladder=[]
    for spec,result in zip(specs,results):
        output=int(result,16) if result and result!='0x' else None
        size=spec['notional_usds'];side=spec['side'];input_units=int(spec['amount_in'])/WAD
        if side=='buy': price=size/(output/WAD) if output else None
        else:price=output/WAD/input_units if output is not None else None
        ladder.append({'block':block,'datetime_utc':snapshot['as_of_utc'],'side':side,'notional_usds':size,
                       'input_units':input_units,'output_units':None if output is None else output/WAD,
                       'nav_usds_per_stusds':nav/WAD,'price_usds_per_stusds':price,
                       'discount_to_nav_bps':None if price is None else (1-price/(nav/WAD))*10000,
                       'status':'quoted' if output is not None else 'reverted_or_missing'})
    write_csv(ROOT/'data/processed/dex_quote_ladder.csv',ladder)
    # Confirm the dust Curve pool state at the same block. No price inference.
    states={}
    for pool in [POOL,SMALL_POOL]:
        states[pool]={key:rpc.call(pool,sig,args,types,block) for key,sig,args,types in [
            ('coin0','coins(uint256)',[0],['address']),('coin1','coins(uint256)',[1],['address']),
            ('balance0_raw','balances(uint256)',[0],['uint256']),('balance1_raw','balances(uint256)',[1],['uint256']),
            ('stored_rates_raw','stored_rates()',[],['uint256[]']),('fee','fee()',[],['uint256'])]}
        if pool==SMALL_POOL:
            state=states[pool]
            for i in [0,1]:
                state[f'coin{i}_nav_usds']=rpc.call(state[f'coin{i}'],'convertToAssets(uint256)',[WAD],['uint256'],block)/WAD
            state['pool_tvl_usds_at_nav']=sum(state[f'balance{i}_raw']*state[f'coin{i}_nav_usds']/WAD for i in [0,1])
    (ROOT/'data/raw/dex_pool_state.json').write_text(json.dumps({'block':block,'pools':states},indent=2)+'\n')
    print(json.dumps(ladder,indent=2))

if __name__=='__main__':collect()
