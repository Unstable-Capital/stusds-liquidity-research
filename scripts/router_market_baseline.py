"""Pinned Ethereum market and primary-capacity controls for router comparison."""
import csv
import json
import sys
from pathlib import Path
from eth_abi import encode
from eth_utils import keccak

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.dex_collect import POOL,SMALL_POOL,STUSDS,USDS,WAD
from scripts.sky_collect import state
from scripts import followup_sizing as sizing

DEST=ROOT/'data/live/router-audit-2026-11-19/baseline'
SIZES=[1000,10000,50000,100000,250000,500000,1000000,2000000,5000000]
OWNER='0x000000000000000000000000000000000000dead'
USDC='0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'
PSM='0xf6e72db5454dd049d0788e411b06cfaf16853042'


def save(name,obj):
    (DEST/name).write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n')


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    snap=json.loads((DEST.parent/'snapshot.json').read_text())
    block=int(snap['block']);r=ResearchRpc(timeout=60);r.verify_chain()
    header=r.req('eth_getBlockByNumber',[hex(block),False]);ts=int(header['timestamp'],16)
    from datetime import datetime,timezone
    when=datetime.fromtimestamp(ts,timezone.utc).isoformat()
    credit,raw=state(dict(block=block,timestamp=ts,datetime_utc=when,block_hash=header['hash']))
    save('sky_credit.json',credit);save('sky_credit_raw.json',raw)
    nav=r.call(STUSDS,'convertToAssets(uint256)',[WAD],block=block)
    slot='0x'+keccak(encode(['address','uint256'],[OWNER,2])).hex()
    override={STUSDS:{'stateDiff':{slot:'0x'+(10**35).to_bytes(32,'big').hex()}}}
    cap_specs=[('synthetic_balance','balanceOf(address)'),('max_withdraw','maxWithdraw(address)'),('max_redeem','maxRedeem(address)')]
    calls=[('eth_call',[{'to':STUSDS,'data':calldata(sig,[OWNER])},hex(block),override]) for _,sig in cap_specs]
    capraw=r.batch(calls);assert all(v for v in capraw)
    cap={key:int(v,16) for (key,_),v in zip(cap_specs,capraw)}
    assert cap['synthetic_balance']==10**35
    assert abs(cap['max_withdraw']/WAD-credit['withdrawable_usds'])<1e-8
    maxdeposit=r.call(STUSDS,'maxDeposit(address)',[OWNER],block=block)
    psm_pocket=r.call(PSM,'pocket()',out_types=['address'],block=block)
    psmvalues=r.call_many([(PSM,'tin()',[],['uint256']),(PSM,'tout()',[],['uint256']),
        (USDC,'balanceOf(address)',[psm_pocket],['uint256']),
        (USDC,'allowance(address,address)',[psm_pocket,PSM],['uint256']),
        ('0x6b175474e89094c44da98b954eedeac495271d0f','balanceOf(address)',[PSM],['uint256'])],block=block)
    assert all(x is not None for x in psmvalues)
    controls=dict(snapshot=snap,nav_raw=str(nav),nav_usds_per_stusds=nav/WAD,
        stusds_max_deposit_usds=maxdeposit/WAD,stusds_max_withdraw_usds=cap['max_withdraw']/WAD,
        stusds_max_redeem_shares=cap['max_redeem']/WAD,
        psm_tin=psmvalues[0]/WAD,psm_tout=psmvalues[1]/WAD,
        psm_usdc_cash=psmvalues[2]/1e6,psm_usdc_allowance_raw=str(psmvalues[3]),
        psm_dai_buffer=psmvalues[4]/WAD,
        capacity_evidence=dict(requests=calls,responses=capraw,
            scope='Temporary owner balance only; no global assets, debt, pool or primary-capacity override'))
    poolstates=[]
    for address in [POOL,SMALL_POOL]:
        values=r.call_many([(address,'coins(uint256)',[i],['address']) for i in [0,1]]+
             [(address,'balances(uint256)',[i],['uint256']) for i in [0,1]]+
             [(address,'fee()',[],['uint256']),(address,'offpeg_fee_multiplier()',[],['uint256'])],block=block)
        assert all(v is not None for v in values)
        coin0,coin1,b0,b1,fee,offpeg=values
        nav0=WAD if coin0.lower()==USDS else r.call(coin0,'convertToAssets(uint256)',[WAD],block=block)
        poolstates.append(dict(address=address,coin0=coin0,coin1=coin1,balance0_raw=str(b0),balance1_raw=str(b1),
            counterasset_nav_usds=nav0/WAD,counterasset_value_usds=b0*nav0/WAD**2,
            stusds_inventory=b1/WAD,tvl_usds=(b0*nav0+b1*nav)/WAD**2,
            base_fee_pct=fee/1e8,offpeg_multiplier=offpeg/1e10))
    controls['pools']=poolstates;save('controls.json',controls)
    rows=[];evidence=[]
    for q in SIZES:
        shares=q*WAD*WAD//nav
        calls=[('eth_call',[{'to':POOL,'data':calldata('get_dy(int128,int128,uint256)',[0,1,q*WAD])},hex(block)]),
               ('eth_call',[{'to':POOL,'data':calldata('get_dy(int128,int128,uint256)',[1,0,shares])},hex(block)]),
               ('eth_call',[{'to':STUSDS,'data':calldata('previewDeposit(uint256)',[q*WAD])},hex(block)]),
               ('eth_call',[{'to':STUSDS,'data':calldata('previewRedeem(uint256)',[shares])},hex(block)])]
        values=r.batch(calls);assert all(v for v in values)
        buy,sell,mint,redeem=map(lambda v:int(v,16),values)
        row=dict(block=block,utc=when,stable_notional=q,sell_input_stusds_raw=str(shares),
                 nav_usds_per_stusds=nav/WAD,curve_buy_stusds=buy/WAD,curve_buy_price_usds=q*WAD/buy,
                 curve_buy_discount_pct=(1-q*WAD**2/(buy*nav))*100,
                 curve_buy_nav_uplift_usds=(buy*nav//WAD-q*WAD)/WAD,
                 curve_sell_usds=sell/WAD,curve_sell_price_usds=sell/shares,
                 curve_sell_discount_pct=(1-sell*WAD/(shares*nav))*100,
                 direct_mint_stusds=mint/WAD,mint_within_capacity=q*WAD<=maxdeposit,
                 preview_redemption_usds=redeem/WAD,redemption_within_capacity=shares<=cap['max_redeem'])
        rows.append(row);evidence.append(dict(notional=q,requests=calls,responses=values))
    with (DEST/'direct_quotes.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    save('direct_quote_raw.json',evidence)
    sizing.DEST=DEST
    meta=dict(block=block,block_hash=header['hash'],timestamp=ts,as_of_utc=when)
    sizing.curve(r,meta,'nov19')
    print(json.dumps({k:v for k,v in controls.items() if k!='capacity_evidence'},indent=2),flush=True)


if __name__=='__main__':main()
