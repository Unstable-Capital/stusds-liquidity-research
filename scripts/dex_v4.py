"""Validate fees of minor discovered v4 pools using the official StateView."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import STUSDS

STATE_VIEW='0x7ffe42c4a5deea5b0fec41c94c136cf115597227'

def main():
    rpc=ResearchRpc();snapshot=json.loads((ROOT/'data/snapshot.json').read_text());block=snapshot['block']
    gecko=json.loads((ROOT/'data/raw/dex_discovery_gecko.json').read_text())['data']['data']
    pools={p['attributes']['address']:p['attributes']['name'] for p in gecko if len(p['attributes']['address'])==66}
    for path in (ROOT/'data/raw').glob('dex_aggregator_kyberswap_*.json'):
        data=json.loads(path.read_text())
        for leg in data.get('response',{}).get('data',{}).get('routeSummary',{}).get('route',[]):
            for hop in leg:
                if hop.get('exchange')=='uniswap-v4' and STUSDS in [hop['tokenIn'].lower(),hop['tokenOut'].lower()]:
                    pools.setdefault(hop['pool'],'Aggregator discovered stUSDS pool')
    rows=[]
    for pool,name in pools.items():
        pool_id=bytes.fromhex(pool[2:])
        state=rpc.call(STATE_VIEW,'getSlot0(bytes32)',[pool_id],['uint160','int24','uint24','uint24'],block)
        liquidity=rpc.call(STATE_VIEW,'getLiquidity(bytes32)',[pool_id],['uint128'],block)
        if state is None:raise RuntimeError('Missing v4 pool state')
        rows.append({'pool_id':pool,'name':name,'sqrtPriceX96':str(state[0]),'tick':state[1],
                     'protocol_fee':state[2],'lp_fee_millionths':state[3],
                     'lp_fee_percent':state[3]/10000,'active_liquidity':str(liquidity)})
    (ROOT/'data/raw/dex_uniswap_v4_state.json').write_text(json.dumps({'block':block,'state_view':STATE_VIEW,
        'source':'https://developers.uniswap.org/docs/protocols/v4/deployments','pools':rows},indent=2)+'\n')
    for row in rows:print(row['name'],row['lp_fee_percent'],row['active_liquidity'])

if __name__=='__main__':main()
