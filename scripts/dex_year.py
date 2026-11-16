"""One year of hourly archive data; pre-deployment observations stay missing.

Both Curve pools discovered by the official factory API are covered. Main-pool
quotes are fee-inclusive. The small pool's TVL uses actual token NAVs, not its
constant stored_rates. This is a scoped DEX panel, not an all-venue index.
"""
import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.dex_collect import POOL,SMALL_POOL,STUSDS,WAD,calls_for_block,decode_row,write_csv

MAIN_CREATION=23906029
SMALL_CREATION=23899524
COUNTERASSET='0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'

def main():
    rpc=ResearchRpc(timeout=90);rpc.verify_chain()
    grid=pd.read_csv(ROOT/'data/blocks_1y.csv')
    snapshot=json.loads((ROOT/'data/snapshot.json').read_text())
    # Confirm that published creation blocks are actual bytecode boundaries.
    boundaries={}
    for pool,block in [(POOL,MAIN_CREATION),(SMALL_POOL,SMALL_CREATION)]:
        prior=rpc.req('eth_getCode',[pool,hex(block-1)])
        after=rpc.req('eth_getCode',[pool,hex(block)])
        if prior!='0x' or not after or after=='0x':raise RuntimeError('Creation boundary failed')
        boundaries[pool]={'creation_block':block,'timestamp':rpc.timestamp(block),
                          'bytecode_before':prior,'bytecode_length_bytes_after':(len(after)-2)//2}
    (ROOT/'data/raw/dex_creation_boundaries.json').write_text(json.dumps(boundaries,indent=2)+'\n')
    specs,reqs=calls_for_block(snapshot['block']);raw=rpc.batch(reqs)
    template=decode_row(snapshot['block'],snapshot['timestamp'],specs,raw)
    rows=[]
    outpath=ROOT/'data/raw/dex_hourly_rpc_1y.jsonl.gz'
    with gzip.open(outpath,'wt') as handle:
        for idx,point in grid.iterrows():
            block=int(point['block']);timestamp=int(point['timestamp'])
            if block>=MAIN_CREATION:
                specs,reqs=calls_for_block(block)
            else:
                specs=[('nav',STUSDS,'convertToAssets(uint256)',[WAD])]
                reqs=[('eth_call',[{'to':STUSDS,'data':calldata('convertToAssets(uint256)',[WAD])},hex(block)])]
            main_count=len(specs)
            if block>=SMALL_CREATION:
                small_specs=[('small_balance0',SMALL_POOL,'balances(uint256)',[0]),
                             ('small_balance1',SMALL_POOL,'balances(uint256)',[1]),
                             ('small_counterasset_nav',COUNTERASSET,'convertToAssets(uint256)',[WAD])]
                specs.extend(small_specs)
                reqs.extend([('eth_call',[{'to':to,'data':calldata(sig,args)},hex(block)])
                             for _,to,sig,args in small_specs])
            raw=rpc.batch(reqs)
            handle.write(json.dumps({'block':block,'timestamp':timestamp,'specs':specs,'results':raw})+'\n')
            if block>=MAIN_CREATION:
                row=decode_row(block,timestamp,specs[:main_count],raw[:main_count])
            else:
                row={key:None for key in template}
                row.update(block=block,timestamp=timestamp,datetime_utc=datetime.fromtimestamp(timestamp,timezone.utc).isoformat(),
                           nav_usds_per_stusds=int(raw[0],16)/WAD)
            row['main_pool_deployed']=block>=MAIN_CREATION
            row['small_pool_deployed']=block>=SMALL_CREATION
            if block>=SMALL_CREATION:
                values=raw[main_count:]
                if any(value is None or value=='0x' for value in values):raise RuntimeError('Missing secondary pool state')
                b0,b1,cnav=[int(value,16)/WAD for value in values]
                row['small_pool_counterasset_balance']=b0
                row['small_pool_stusds_balance']=b1
                row['small_pool_counterasset_nav_usds']=cnav
                row['small_pool_tvl_usds_at_nav']=b0*cnav+b1*row['nav_usds_per_stusds']
            else:
                for key in ['small_pool_counterasset_balance','small_pool_stusds_balance','small_pool_counterasset_nav_usds','small_pool_tvl_usds_at_nav']:
                    row[key]=None
            rows.append(row)
            if idx%1000==0:print('Year Curve',idx,len(grid),flush=True)
    write_csv(ROOT/'data/processed/dex_hourly_1y.csv',rows)
    print('Year complete',len(rows))

if __name__=='__main__':main()
