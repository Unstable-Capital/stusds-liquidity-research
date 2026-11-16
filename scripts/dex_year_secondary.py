"""Price the second, historically large Curve pool in underlying USDS units.

Buy: USDS notional converted to the exact corresponding sUSDS shares, then a
get_dy quote into stUSDS. Sell: stUSDS -> sUSDS, marked at sUSDS ERC4626 NAV.
This normalizes the quote; no actual sUSDS deposit/redeem transaction is simulated.
"""
import gzip
import json
import sys
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.dex_collect import SMALL_POOL,WAD,write_csv

def main():
    rpc=ResearchRpc(timeout=90)
    frame=pd.read_csv(ROOT/'data/processed/dex_hourly_1y.csv')
    raw_nav={}
    with gzip.open(ROOT/'data/raw/dex_hourly_rpc_1y.jsonl.gz','rt') as handle:
        for line in handle:
            item=json.loads(line)
            decoded={spec[0]:value for spec,value in zip(item['specs'],item['results'])}
            if 'small_counterasset_nav' in decoded:
                raw_nav[item['block']]=(int(decoded['nav'],16),int(decoded['small_counterasset_nav'],16))
    rows=[]
    with gzip.open(ROOT/'data/raw/dex_secondary_quotes_rpc_1y.jsonl.gz','wt') as handle:
        for idx,row in frame.iterrows():
            block=int(row.block)
            result={'block':block,'timestamp':int(row.timestamp),'datetime_utc':row.datetime_utc,
                    'small_pool_deployed':bool(row.small_pool_deployed),
                    'nav_usds_per_stusds':row.nav_usds_per_stusds,
                    'counterasset_nav_usds':row.small_pool_counterasset_nav_usds,
                    'pool_tvl_usds_at_nav':row.small_pool_tvl_usds_at_nav}
            specs=[]
            if row.small_pool_deployed:
                nav,cnav=raw_nav[block]
                for size in [1,10000,100000]:
                    specs.append({'side':'buy','size_usds':size,'i':0,'j':1,'input_raw':size*WAD*WAD//cnav})
                    specs.append({'side':'sell','size_shares':size,'i':1,'j':0,'input_raw':size*WAD})
                calls=[('eth_call',[{'to':SMALL_POOL,'data':calldata('get_dy(int128,int128,uint256)',
                                            [spec['i'],spec['j'],spec['input_raw']])},hex(block)]) for spec in specs]
                raw=rpc.batch(calls)
                handle.write(json.dumps({'block':block,'pool':SMALL_POOL,'nav_raw':str(nav),'counterasset_nav_raw':str(cnav),
                                         'specs':specs,'results':raw})+'\n')
                for spec,value in zip(specs,raw):
                    units=int(value,16)/WAD if value and value!='0x' else None
                    side=spec['side'];size=spec.get('size_usds',spec.get('size_shares'))
                    if side=='buy':
                        price=(spec['input_raw']/WAD*(cnav/WAD)/units) if units else None
                    else:price=units*(cnav/WAD)/(spec['input_raw']/WAD) if units is not None else None
                    result[f'{side}_{size}_price_usds']=price
                    result[f'{side}_{size}_discount_bps']=None if price is None else (1-price/(nav/WAD))*10000
            else:
                for size in [1,10000,100000]:
                    for side in ['buy','sell']:
                        result[f'{side}_{size}_price_usds']=None
                        result[f'{side}_{size}_discount_bps']=None
            rows.append(result)
            if idx%1000==0:print('Second Curve pool quotes',idx,len(frame),flush=True)
    write_csv(ROOT/'data/processed/dex_secondary_hourly_1y.csv',rows)
    print('Secondary quote year complete',len(rows))

if __name__=='__main__':main()
