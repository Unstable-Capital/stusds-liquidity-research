"""Bounded factory discovery for alternative stablecoin/WETH stUSDS pools."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import STUSDS

def main():
    rpc=ResearchRpc();block=json.loads((ROOT/'data/snapshot.json').read_text())['block']
    tokens={'USDS':'0xdc035d45d973e3ec169d2276ddab16f1e407384f',
            'USDC':'0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48',
            'USDT':'0xdac17f958d2ee523a2206206994597c13d831ec7',
            'DAI':'0x6b175474e89094c44da98b954eedeac495271d0f',
            'WETH':'0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2',
            'sUSDS':'0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'}
    rows=[]
    for symbol,token in tokens.items():
        for fee in [100,500,3000,10000]:
            factory='0x1f98431c8ad98523631ae4a59f267346ea31f984'
            pool=rpc.call(factory,'getPool(address,address,uint24)',[STUSDS,token,fee],['address'],block)
            if pool is None:raise RuntimeError('Factory call failed')
            rows.append({'dex':'Uniswap v3','factory':factory,'counterasset':symbol,'fee_millionths':fee,'pool':pool})
        for dex,factory in [('Uniswap v2','0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f'),
                            ('Sushi v2','0xc0aee478e3658e2610c5f7a4a2e1777ce9e4f2ac')]:
            pool=rpc.call(factory,'getPair(address,address)',[STUSDS,token],['address'],block)
            if pool is None:raise RuntimeError('Factory call failed')
            rows.append({'dex':dex,'factory':factory,'counterasset':symbol,'pool':pool})
    (ROOT/'data/raw/dex_factory_checks.json').write_text(json.dumps({'block':block,'stusds':STUSDS,
        'scope':'Six counterpart assets; v2 factories and four common v3 fee tiers. Not an exhaustive AMM search.',
        'pools':rows},indent=2)+'\n')
    print('Checked',len(rows),'factory entries;',sum(int(row['pool'],16)>0 for row in rows),'nonzero pools')

if __name__=='__main__':main()
