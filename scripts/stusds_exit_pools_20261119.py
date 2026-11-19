"""Pinned Ethereum direct-pool stUSDS exit evidence, including microscopic trades."""
import argparse,csv,json,sys
from decimal import Decimal,getcontext
from pathlib import Path
from eth_abi import encode,decode
from eth_utils import keccak
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
getcontext().prec=70
OUT=ROOT/'data/live/stusds-exit-floor-2026-11-19/pools'
BLOCK=26446582;WAD=10**18
ST='0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
USDS='0xdc035d45d973e3ec169d2276ddab16f1e407384f'
SUS='0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'
USDC='0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'
USDT='0xdac17f958d2ee523a2206206994597c13d831ec7'
WETH='0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2'
MAIN='0x2c7c98a3b1582d83c43987202aeff638312478ae'
SMALL='0xb0cefac820228827a3f40deedbca88d5de44bca9'
PSM='0xa188eec8f81263234da3622a406892f3d630f98c'
STATE='0x7ffe42c4a5deea5b0fec41c94c136cf115597227'
QUOTER='0x99bd42b2b22e531f283b7f8a86dff631eb16a9d1'

def save(name,obj):
    OUT.mkdir(parents=True,exist_ok=True);(OUT/name).write_text(json.dumps(obj,indent=2)+'\n')
def csvwrite(name,rows):
    if rows:
        with (OUT/name).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def curve():
    r=ResearchRpc();n=r.call(ST,'convertToAssets(uint256)',[WAD],['uint256'],BLOCK)
    st_chi=r.call(ST,'convertToAssets(uint256)',[10**27],['uint256'],BLOCK)
    chi=r.call(SUS,'convertToAssets(uint256)',[10**27],['uint256'],BLOCK)
    fees=r.call_many([('0xf6e72db5454dd049d0788e411b06cfaf16853042',sig,[],['uint256']) for sig in ['tin()','tout()']],BLOCK)
    assert fees==[0,0]
    evidence=[]
    def calc(pool,q):
        out=r.call(pool,'get_dy(int128,int128,uint256)',[1,0,q],['uint256'],BLOCK)
        assets=out if pool==MAIN else out*chi//10**27
        usdc=assets//10**12
        nav=r.call(ST,'previewRedeem(uint256)',[q],['uint256'],BLOCK)
        assert nav==q*st_chi//10**27
        return {'pool':pool,'input_stusds_raw':str(q),'input_stusds':str(Decimal(q)/WAD),
                'input_nav_usds':str(Decimal(nav)/WAD),'input_nav_usds_raw':str(nav),'pool_output_raw':str(out),
                'redeemed_usds_raw':str(assets),'usdc_out_raw':str(usdc),'usdc_out':str(Decimal(usdc)/10**6),
                'gross_shortfall_percent':str((1-Decimal(usdc)*10**12/nav)*100) if nav else None,
                'within_one_percent_gross':usdc*10**12*100>=nav*99,'gas_included':False}
    for usd in map(Decimal,['0.000001','0.00001','0.0001','0.001','0.01','0.1','0.5','1','2','3','4','5','10','25','100','1000','10000','100000','1000000']):
        q=int(usd*WAD*WAD/n)
        for pool in [MAIN,SMALL]:evidence.append(calc(pool,q))
    lo,hi=1,10*WAD
    for _ in range(70):
        if hi-lo<=1:break
        m=(lo+hi)//2;row=calc(SMALL,m)
        if row['within_one_percent_gross']:lo=m
        else:hi=m
    lower,upper=calc(SMALL,lo),calc(SMALL,hi)
    # Bound rounding oscillations through an unrounded-USDS continuous threshold.
    a,b=1,10*WAD
    for _ in range(70):
        if b-a<=1:break
        m=(a+b)//2;x=calc(SMALL,m)
        if int(x['redeemed_usds_raw'])*100 >= int(x['input_nav_usds_raw'])*99:a=m
        else:b=m
    bound=calc(SMALL,a)
    max_output_micro=int(bound['usdc_out_raw']);candidate=None
    for dollars_micro in range(max_output_micro,max(0,max_output_micro-1000),-1):
        max_nav=dollars_micro*10**12*100//99
        # floor(q*chi/RAY) <= max_nav. This exact inversion accounts for
        # per-input NAV rounding, unlike scaling the NAV of one whole share.
        q=((max_nav+1)*10**27-1)//st_chi
        row=calc(SMALL,q)
        if row['within_one_percent_gross']:
            candidate=row;break
    capacity={'block':BLOCK,'nav_raw':str(n),'stusds_chi_ray':str(st_chi),'susds_chi_ray':str(chi),'psm_tin':0,'psm_tout':0,
              'largest_passing_output_tier_candidate':candidate,'binary_lower':lower,'binary_upper':upper,
              'continuous_usds_upper_bound':bound,
              'scope':'Gross Curve swap, sUSDS redemption, zero-fee PSM and six-decimal USDC rounding. Input NAV is actual previewRedeem(input), cross-checked against exact accrued ray.'}
    caps=r.call_many([(SUS,sig,[SMALL],['uint256']) for sig in ['balanceOf(address)','maxRedeem(address)','maxWithdraw(address)']],BLOCK)
    capacity['susds_holder']=SMALL;capacity['susds_holder_balance_raw']=str(caps[0]);capacity['susds_max_redeem_holder_raw']=str(caps[1]);capacity['susds_max_withdraw_holder_raw']=str(caps[2])
    qmax=int(candidate['input_stusds_raw'])
    capacity['candidate_neighbor_checks']=[calc(SMALL,qmax+d) for d in [-2,-1,0,1,2]]
    assert capacity['candidate_neighbor_checks'][2]['within_one_percent_gross']
    assert not capacity['candidate_neighbor_checks'][3]['within_one_percent_gross']
    evidence.extend([candidate,bound]);save('curve_ladder.json',evidence);csvwrite('curve_ladder.csv',evidence);save('curve_capacity.json',capacity)
    for row in evidence+capacity['candidate_neighbor_checks']:
        expected=int(row['usdc_out_raw'])*10**12*100 >= int(row['input_nav_usds_raw'])*99
        assert row['within_one_percent_gross']==expected
    save('curve_validation.json',{'block':BLOCK,'rows_checked':len(evidence)+len(capacity['candidate_neighbor_checks']),
         'checks':['Every per-input NAV read from actual previewRedeem and reconciled to exact accrued ray',
                   'Every pass flag uses integer USDC*1e12*100 >= NAV_raw*99',
                   'Candidate passes and candidate plus one share wei fails',
                   'USDC output-tier maximum uses exact inverse of floor(shares*chi/RAY)'],
         'candidate_raw':str(qmax),'candidate_plus_one_passes':False})
    print('Small pool capacity',candidate,flush=True)
    return capacity

def v4():
    r=ResearchRpc(timeout=45);pools=json.loads((OUT/'v4_pools_discovered.json').read_text())
    assert r.req('eth_getCode',[QUOTER,hex(BLOCK)]) not in [None,'0x']
    nav=r.call(ST,'convertToAssets(uint256)',[WAD],['uint256'],BLOCK)
    states=[];specs=[];calls=[]
    for p in pools:
        pid=bytes.fromhex(p['pool_id'][2:]);slot=r.call(STATE,'getSlot0(bytes32)',[pid],['uint160','int24','uint24','uint24'],BLOCK)
        liq=r.call(STATE,'getLiquidity(bytes32)',[pid],['uint128'],BLOCK)
        other=p['currency1'] if p['currency0']==ST else p['currency0']
        dec=18 if int(other,16)==0 else r.call(other,'decimals()',[],['uint256'],BLOCK)
        symbol='ETH' if int(other,16)==0 else r.call(other,'symbol()',[],['string'],BLOCK)
        key=(p['currency0'],p['currency1'],p['fee'],p['tick_spacing'],p['hooks'])
        state={**p,'other_token':other,'other_symbol':symbol,'other_decimals':dec,'sqrtPriceX96':str(slot[0]),'tick':slot[1],
               'protocol_fee_packed':slot[2],'lp_fee_millionths':slot[3],'active_liquidity':str(liq)}
        states.append(state)
        for usd in map(Decimal,['0.0001','0.001','0.01','0.1','1','10','100','1000','10000','100000']):
            q=int(usd*WAD*WAD/nav);signature='quoteExactInputSingle(((address,address,uint24,int24,address),bool,uint128,bytes))'
            data='0x'+(keccak(text=signature)[:4]+encode(['((address,address,uint24,int24,address),bool,uint128,bytes)'],[(key,p['currency0']==ST,q,b'')])).hex()
            calls.append(('eth_call',[{'to':QUOTER,'data':data,'gas':hex(12000000)},hex(BLOCK)]))
            specs.append({'pool_id':p['pool_id'],'nav_input_usds':str(usd),'input_stusds_raw':str(q),'other_token':other,'other_symbol':symbol,'other_decimals':dec,'calldata':data})
    results=[]
    for i in range(0,len(calls),20):results.extend(r.batch(calls[i:i+20]))
    raw=[];rows=[]
    for spec,result in zip(specs,results):
        out=None;gas=None
        if result and result!='0x':
            try:out,gas=decode(['uint256','uint256'],bytes.fromhex(result[2:]))
            except Exception:pass
        row={k:v for k,v in spec.items() if k!='calldata'}
        row.update(output_raw=str(out) if out is not None else None,quote_internal_gas=gas,quote_success=out is not None,
                   output_units=str(Decimal(out)/10**spec['other_decimals']) if out is not None and spec['other_decimals'] is not None else None,
                   usdc_out_raw=None,usdc_shortfall_percent=None)
        if out is not None:
            other=spec['other_token']
            usdc=out if other==USDC else None
            if other==USDS:usdc=out//10**12
            if other==SUS:usdc=r.call(SUS,'previewRedeem(uint256)',[out],['uint256'],BLOCK)//10**12
            if other in [USDT,'0x6b175474e89094c44da98b954eedeac495271d0f']:
                i=2 if other==USDT else 0
                usdc=r.call('0xbebc44782c7db0a1a60cb6fe97d0b483032ff1c7','get_dy(int128,int128,uint256)',[i,1,out],['uint256'],BLOCK)
            if other in [WETH,'0x0000000000000000000000000000000000000000'] and out:
                sig='quoteExactInputSingle((address,address,uint256,uint24,uint160))'
                cd='0x'+(keccak(text=sig)[:4]+encode(['(address,address,uint256,uint24,uint160)'],[(WETH,USDC,out,500,0)])).hex()
                rr=r.req('eth_call',[{'to':'0x61ffe014ba17989e743c5f6cb21bf9697530b21e','data':cd},hex(BLOCK)])
                if rr:usdc=decode(['uint256','uint160','uint32','uint256'],bytes.fromhex(rr[2:]))[0]
            if usdc is not None:
                row['usdc_out_raw']=str(usdc);row['usdc_shortfall_percent']=str((1-Decimal(usdc)/10**6/Decimal(spec['nav_input_usds']))*100)
        raw.append({'spec':spec,'result':result});rows.append(row)
    save('v4_states.json',states);save('v4_quote_rpc.json',{'block':BLOCK,'quoter':QUOTER,'results':raw});save('v4_quotes.json',rows);csvwrite('v4_quotes.csv',rows)
    print('v4pools',len(pools),'quotes',len(rows),'bestUSDC',[x for x in rows if x['usdc_shortfall_percent'] is not None and Decimal(x['usdc_shortfall_percent'])<=1],flush=True)


EXIT_SOURCE='''// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
interface Token{function balanceOf(address) external view returns(uint256);function approve(address,uint256) external returns(bool);}
interface Vault{function redeem(uint256,address,address) external returns(uint256);}
interface Psm{function buyGem(address,uint256) external returns(uint256);}
contract RouterExecutionProbe{
 function execute(address input,address output,address spender,address target,uint256 amount,uint256,bytes calldata callData)
 external returns(bool success,bytes memory response,uint256[5] memory balances){
 uint256 g=gasleft();balances[0]=Token(input).balanceOf(address(this));balances[2]=Token(output).balanceOf(address(this));
 require(Token(input).approve(spender,amount));(success,response)=target.call(callData);require(success,"curve swap");
 address sus=0xa3931d71877C0E7a3148CB7Eb4463524FEc27fbD;
 uint256 shares=Token(sus).balanceOf(address(this));if(shares>0)Vault(sus).redeem(shares,address(this),address(this));
 address usds=0xdC035D45d973E3EC169d2276DDab16f1e407384F;address psm=0xA188EEC8F81263234dA3622A406892F3D630f98c;
 uint256 cash=Token(usds).balanceOf(address(this))/1e12;require(Token(usds).approve(psm,type(uint256).max));Psm(psm).buyGem(address(this),cash);
 balances[1]=Token(input).balanceOf(address(this));balances[3]=Token(output).balanceOf(address(this));balances[4]=g-gasleft();
 }
}
'''

def simulate_curve():
    from scripts import router_execution_audit as probe
    probe.OUT=OUT/'execution';probe.SOURCE=EXIT_SOURCE
    c=json.loads((OUT/'curve_capacity.json').read_text());nav=int(c['nav_raw']);r=ResearchRpc()
    ethusd=r.call('0x5f4ec3df9cbd43714fe2740f5e3616155c5b8419','latestRoundData()',[],['uint80','int256','uint256','uint256','uint80'],BLOCK)
    header=r.req('eth_getBlockByNumber',[hex(BLOCK),False]);base=int(header['baseFeePerGas'],16)
    cases=[('one_usd',WAD*WAD//nav),('gross_capacity',int(c['largest_passing_output_tier_candidate']['input_stusds_raw']))]
    rows=[]
    for label,q in cases:
        out=r.call(SMALL,'get_dy(int128,int128,uint256)',[1,0,q],['uint256'],BLOCK);usdc=r.call(SUS,'previewRedeem(uint256)',[out],['uint256'],BLOCK)//10**12
        txdata=calldata('exchange(int128,int128,uint256,uint256)',[1,0,q,0])
        meta={'provider':'direct_Curve_sUSDS_redeem_PSM','input':ST,'output':USDC,'amount':q,'quoted_output':usdc,
              'spender':SMALL,'tx':{'to':SMALL,'data':txdata,'value':'0'},'wallet':probe.WALLET,'origin':probe.ORIGIN}
        result=probe.simulate(meta,label,BLOCK);d=result['decoded'];assert d and d['router_success'] and d['input_consumed']==q
        # Approximate EOA transaction overhead in addition to all measured helper
        # execution gas. Priority fee is an explicit zero assumption.
        request_bytes=bytes.fromhex(result['request']['params'][0]['data'][2:]);intrinsic=21000+sum(4 if x==0 else 16 for x in request_bytes)
        gas=d['router_internal_gas']+intrinsic;gas_usd=Decimal(gas)*base/WAD*Decimal(ethusd[1])/10**8
        nav_value=Decimal(r.call(ST,'previewRedeem(uint256)',[q],['uint256'],BLOCK))/WAD;cash=Decimal(d['output_received'])/10**6
        rows.append({'label':label,'input_stusds_raw':str(q),'nav_usds':str(nav_value),'usdc_received':str(cash),
                     'measured_helper_gas':d['router_internal_gas'],'intrinsic_gas':intrinsic,'approx_total_gas':gas,
                     'base_fee_wei':str(base),'priority_fee_wei_assumed':'0','eth_usd_chainlink':str(Decimal(ethusd[1])/10**8),
                     'gas_usd_base_fee_only':str(gas_usd),'gross_shortfall_percent':str((1-cash/nav_value)*100),
                     'net_shortfall_percent_assuming_usdc_usds_usd_par':str((1-(cash-gas_usd)/nav_value)*100)})
    save('curve_execution_costs.json',rows);csvwrite('curve_execution_costs.csv',rows)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--curve',action='store_true');p.add_argument('--v4',action='store_true');p.add_argument('--simulate',action='store_true');a=p.parse_args()
    if a.curve:curve()
    if a.v4:v4()
    if a.simulate:simulate_curve()
