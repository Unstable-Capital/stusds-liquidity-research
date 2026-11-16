"""Decode actual Curve swaps over the exact snapshot interval."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
from eth_abi import decode
from eth_utils import keccak
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import POOL

def collect():
    rpc=ResearchRpc(timeout=90)
    snapshot=json.loads((ROOT/'data/snapshot.json').read_text())
    grid=pd.read_csv(ROOT/'data/blocks.csv')
    topic='0x'+keccak(text='TokenExchange(address,int128,uint256,int128,uint256)').hex()
    query={'address':POOL,'fromBlock':hex(int(grid.iloc[0].block)+1),
           'toBlock':hex(snapshot['block']),'topics':[topic]}
    path=ROOT/'data/raw/dex_swap_logs.json'
    cached=json.loads(path.read_text()) if path.exists() else {}
    if cached.get('filter')==query and isinstance(cached.get('logs'),list):
        logs=cached['logs']
    else:
        logs=rpc.req('eth_getLogs',[query])
        if logs is None:raise RuntimeError('Swap event query failed')
        path.write_text(json.dumps({'filter':query,'logs':logs},indent=2)+'\n')
    rows=[]
    for log in logs:
        i,dx,j,dy=decode(['int128','uint256','int128','uint256'],bytes.fromhex(log['data'][2:]))
        block=int(log['blockNumber'],16);timestamp=rpc.timestamp(block)
        rows.append({'block':block,'timestamp':timestamp,
                     'datetime_utc':datetime.fromtimestamp(timestamp,timezone.utc).isoformat(),
                     'tx_hash':log['transactionHash'],'log_index':int(log['logIndex'],16),
                     'buyer':'0x'+log['topics'][1][-40:],'sold_id':i,'tokens_sold':dx/1e18,
                     'bought_id':j,'tokens_bought':dy/1e18,'side':'buy_stusds' if i==0 else 'sell_stusds',
                     'usds_volume':dx/1e18 if i==0 else dy/1e18,
                     'net_usds_into_pool':dx/1e18 if i==0 else -dy/1e18})
    frame=pd.DataFrame(rows)
    frame.to_csv(ROOT/'data/processed/dex_swaps.csv',index=False)
    frame['day']=frame.datetime_utc.str[:10]
    daily=frame.groupby('day').agg(swap_count=('tx_hash','count'),usds_volume=('usds_volume','sum'),
                                  net_usds_into_pool=('net_usds_into_pool','sum')).reset_index()
    daily.to_csv(ROOT/'data/processed/dex_swap_daily.csv',index=False)
    print(frame.groupby('side').agg({'usds_volume':'sum','tx_hash':'count'}).to_string())
    print(daily.tail(8).to_string(index=False))

if __name__=='__main__':collect()
