"""Size discounted Curve inventory; solve cumulative, not summed, quotes."""
import json
import sys
from functools import lru_cache
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import POOL,STUSDS,WAD

def main():
    rpc=ResearchRpc();snapshot=json.loads((ROOT/'data/snapshot.json').read_text());block=snapshot['block']
    nav_raw=rpc.call(STUSDS,'convertToAssets(uint256)',[WAD],['uint256'],block)
    nav=nav_raw/WAD
    raw_quotes=[]
    @lru_cache(maxsize=None)
    def out(units):
        raw=rpc.call(POOL,'get_dy(int128,int128,uint256)',[0,1,int(units*WAD)],['uint256'],block)
        if raw is None:raise RuntimeError('Curve get_dy failed')
        raw_quotes.append({'amount_in_raw':str(int(units*WAD)),'amount_out_raw':str(raw)})
        return raw/WAD
    def discount(units):return (1-units/(out(units)*nav))*10000
    thresholds=[]
    for target in [0,10,20,30,50]:
        if discount(1)<target:
            thresholds.append({'minimum_average_discount_bps':target,'max_input_usds':0,
                               'status':'unavailable_even_at_1_USDS'})
            continue
        lo=1.;hi=1000000.
        for _ in range(45):
            mid=(lo+hi)/2
            if discount(mid)>=target:lo=mid
            else:hi=mid
        thresholds.append({'minimum_average_discount_bps':target,'max_input_usds':lo,
                           'quoted_stusds_out':out(lo),'discount_bps':discount(lo),
                           'nav_surplus_usds':out(lo)*nav-lo,'status':'quoted'})
    # Equal 1-USDS finite differences of cumulative quote output estimate the
    # last unit's value. Direct minting dominates purchases after this point.
    lo=1.;hi=1000000.
    for _ in range(45):
        mid=(lo+hi)/2
        marginal_value=(out(mid+1)-out(mid))*nav
        if marginal_value>1:lo=mid
        else:hi=mid
    optimal=(lo+hi)/2
    supply=rpc.call(STUSDS,'totalAssets()',[],['uint256'],block)
    cap=rpc.call(STUSDS,'cap()',[],['uint256'],block)
    max_deposit=rpc.call(STUSDS,'maxDeposit(address)',['0x0000000000000000000000000000000000000000'],['uint256'],block)
    result={'block':block,'as_of_utc':snapshot['as_of_utc'],'nav_usds_per_stusds':nav,
            'one_usds_buy_discount_bps':discount(1),'thresholds':thresholds,
            'marginal_discount_zero_input_usds':optimal,
            'maximum_nav_surplus_usds_before_gas':out(optimal)*nav-optimal,
            'maximum_surplus_stusds_out':out(optimal),
            'stusds_total_assets_usds':supply/WAD,'stusds_cap_usds':cap/WAD,
            'stusds_max_deposit_usds':max_deposit/WAD,
            'method':'Bisection of original-state cumulative get_dy; marginal using 1-USDS output difference. Independent quotes are not summed.'}
    (ROOT/'data/processed/dex_capacity.json').write_text(json.dumps(result,indent=2)+'\n')
    (ROOT/'data/raw/dex_capacity_rpc.json').write_text(json.dumps({'block':block,'pool':POOL,
        'signature':'get_dy(int128,int128,uint256)','indices':[0,1],
        'nav_raw':str(nav_raw),'quotes':raw_quotes},indent=2)+'\n')
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
