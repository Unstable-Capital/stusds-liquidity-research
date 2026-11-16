"""Finer stUSDS sizing, refreshed quotes and withdrawal/PSM gate comparison.

Preserves the original one-year study. All pool quotes are independent calls at
one numbered block, including fees but excluding gas. NAV uplift is conditional
accounting value, not cash arbitrage profit. No transactions are submitted.
"""
import argparse,csv,json,sys,time
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))
import requests
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.dex_collect import POOL,STUSDS,USDS,WAD
from scripts.sky_collect import state
from sky_zero_scan import fetch_chunk

DEST=ROOT/'data/followups/2026-11-16-sizing'
SIZES=[1000,5000,10000,25000,50000,75000,100000,125000,150000,175000,200000,225000,250000,275000,280000,285000,286000,290000,300000,325000,350000,400000,500000,600000,650000,750000,1000000,2000000,5000000]
API_SIZES=[100000,200000,250000,275000,285000,300000,500000,1000000,2000000,5000000]
PSM='0xf6e72Db5454dd049d0788e411b06CfAF16853042'
USDC='0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'

def stamp():return datetime.now(timezone.utc).isoformat()
def save_csv(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n');w.writeheader();w.writerows(rows)

def curve(r,meta,label):
    b=meta['block'];nav=r.call(STUSDS,'convertToAssets(uint256)',[WAD],block=b)
    cache={};raw=[]
    # Scan the full contemplated range, then optimize only around the observed
    # maximum. This avoids assuming the first derivative root is a global max.
    grid=sorted(set([1]+list(range(1000,1000001,1000))+list(range(1050000,5000001,50000))+SIZES))
    for i in range(0,len(grid),150):
        part=grid[i:i+150]
        vals=r.batch([('eth_call',[{'to':POOL,'data':calldata('get_dy(int128,int128,uint256)',[0,1,q*WAD])},hex(b)]) for q in part])
        for q,v in zip(part,vals):
            if not v:raise RuntimeError('Incomplete Curve size scan')
            cache[q*WAD]=int(v,16);raw.append(dict(input_usds_wei=str(q*WAD),output_stusds_wei=str(int(v,16))))
    def out(q):
        q=int(q)
        if q not in cache:
            value=r.call(POOL,'get_dy(int128,int128,uint256)',[0,1,q],block=b)
            if value is None:raise RuntimeError('Missing optimization quote')
            cache[q]=value;raw.append(dict(input_usds_wei=str(q),output_stusds_wei=str(value)))
        return cache[q]
    def surplus(q):return out(q)*nav//WAD-q
    peak=max(grid,key=lambda q:surplus(q*WAD))
    lo=max(1,peak-2000)*10**6;hi=(peak+2000)*10**6
    while hi-lo>2:
        left=lo+(hi-lo)//3;right=hi-(hi-lo)//3
        if surplus(left*10**12)<surplus(right*10**12):lo=left+1
        else:hi=right-1
    optimum=max(range(lo,hi+1),key=lambda q:surplus(q*10**12))*10**12
    # Dynamic-fee integer rounding creates tiny local irregularities. Verify
    # the search against successively finer grids; report a near-286k region,
    # not a guaranteed mathematical optimum to six decimal places.
    for radius,step in [(10000*WAD,10*WAD),(10*WAD,WAD//10),(WAD//10,WAD//1000)]:
        trial=range(max(1,optimum-radius),optimum+radius+1,step)
        missing=[q for q in trial if q not in cache]
        for i in range(0,len(missing),150):
            part=missing[i:i+150]
            vals=r.batch([('eth_call',[{'to':POOL,'data':calldata('get_dy(int128,int128,uint256)',[0,1,q])},hex(b)]) for q in part])
            for q,v in zip(part,vals):
                if not v:raise RuntimeError('Incomplete fine Curve size scan')
                cache[q]=int(v,16);raw.append(dict(input_usds_wei=str(q),output_stusds_wei=str(int(v,16))))
        optimum=max(trial,key=surplus)
    def row(q):
        qraw=int(q*WAD);shares=out(qraw);value=shares*nav//WAD
        delta=out(qraw+100*WAD)-shares
        return dict(snapshot=label,block=b,as_of_utc=meta['as_of_utc'],input_usds=qraw/WAD,
                    stusds_out=shares/WAD,nav_usds_per_stusds=nav/WAD,
                    average_discount_pct=(1-qraw/value)*100,nav_uplift_usds=(value-qraw)/WAD,
                    incremental_100_usds_nav_uplift=(delta*nav//WAD-100*WAD)/WAD)
    ladder=[row(q) for q in SIZES];dense=[row(q) for q in grid]
    optimum=max(cache,key=surplus)
    thresholds=[]
    for fraction in [.9,.95,.99]:
        low=1;high=optimum;target=int(surplus(optimum)*fraction)
        while high-low>10**12:
            mid=(low+high)//2
            if surplus(mid)>=target:high=mid
            else:low=mid+1
        thresholds.append(dict(fraction_of_maximum_uplift=fraction,minimum_input_usds=high/WAD,nav_uplift_usds=surplus(high)/WAD))
    best=dict(snapshot=label,block=b,as_of_utc=meta['as_of_utc'],optimal_curve_input_usds=optimum/WAD,
              max_nav_uplift_usds=surplus(optimum)/WAD,optimal_average_discount_pct=(1-optimum/(out(optimum)*nav//WAD))*100,
              capital_efficiency_thresholds=thresholds,method='Coarse scan 1 USDS to 5m USDS; local ternary search and 10-USDS, 0.1-USDS, 0.001-USDS refinement grids. Best observed region, not proof of a unique exact optimum; excludes gas/funding/credit/exit cost')
    (DEST/f'curve_raw_{label}.json').write_text(json.dumps(dict(snapshot=meta,pool=POOL,nav_wei=str(nav),quotes=raw),indent=2)+'\n')
    save_csv(DEST/f'curve_ladder_{label}.csv',ladder);save_csv(DEST/f'curve_dense_{label}.csv',dense)
    (DEST/f'curve_optimum_{label}.json').write_text(json.dumps(best,indent=2)+'\n')
    print(json.dumps(best,indent=2),flush=True)
    return ladder,dense,best

def align_saved_quotes(r):
    """Value API output at the stUSDS hops' own common block when available.

    Retain original API responses and later-NAV calculations for provenance.
    Mixed-block routes remain unaligned rather than implying an atomic quote.
    """
    path=DEST/'kyber_size_ladder.csv'
    if not path.exists():return
    with path.open() as f:rows=list(csv.DictReader(f))
    evidence=[]
    for row in rows:
        saved=json.loads((DEST/f"kyber_buy_{row['input_usdc']}.json").read_text())
        route=saved.get('response',{}).get('data',{}).get('routeSummary',{})
        blocks=sorted({int(hop['poolExtra']['blockNumber']) for leg in route.get('route',[]) for hop in leg
                       if hop.get('tokenOut','').lower()==STUSDS.lower() and hop.get('poolExtra',{}).get('blockNumber')})
        row.update(nav_read_block=saved.get('nav_block'),stusds_quote_blocks='|'.join(map(str,blocks)),
                   quote_aligned_nav_uplift_usds=None,quote_aligned_discount_pct=None,provider_quote_timestamp=route.get('timestamp'))
        if len(blocks)==1 and 'amountOut' in route:
            nav=r.call(STUSDS,'convertToAssets(uint256)',[WAD],block=blocks[0])
            value=int(route['amountOut'])*nav//WAD
            amount=int(row['input_usdc'])*WAD
            row['quote_aligned_nav_uplift_usds']=(value-amount)/WAD
            row['quote_aligned_discount_pct']=(1-amount/value)*100
            evidence.append(dict(input_usdc=int(row['input_usdc']),nav_block=blocks[0],nav_wei=str(nav)))
    save_csv(path,rows)
    (DEST/'kyber_nav_alignment.json').write_text(json.dumps(evidence,indent=2)+'\n')

def main():
    p=argparse.ArgumentParser();p.add_argument('--skip-api',action='store_true');args=p.parse_args()
    DEST.mkdir(parents=True,exist_ok=True);r=ResearchRpc(timeout=60);r.verify_chain()
    base=json.loads((ROOT/'data/snapshot.json').read_text())
    path=DEST/'snapshot.json'
    if path.exists():meta=json.loads(path.read_text())
    else:
        b=r.req('eth_getBlockByNumber',['finalized',False]);ts=int(b['timestamp'],16)
        meta=dict(block=int(b['number'],16),timestamp=ts,block_hash=b['hash'],as_of_utc=datetime.fromtimestamp(ts,timezone.utc).isoformat(),retrieved_at_utc=stamp(),chain_id=1)
        path.write_text(json.dumps(meta,indent=2)+'\n')
    results=[curve(r,m,label) for label,m in [('original',base),('refreshed',meta)]]
    point=dict(block=meta['block'],timestamp=meta['timestamp'],block_hash=meta['block_hash'],datetime_utc=meta['as_of_utc'])
    credit,raw=state(point)
    pocket=r.call(PSM,'pocket()',out_types=['address'],block=meta['block'])
    reserve,tin,tout=r.call_many([(USDC,'balanceOf(address)',[pocket],['uint256']),(PSM,'tin()',[],['uint256']),(PSM,'tout()',[],['uint256'])],block=meta['block'])
    extension=[]
    for lo in range(base['block']+1,meta['block']+1,150):extension.extend(fetch_chunk(list(range(lo,min(lo+150,meta['block']+1)))))
    caprows=[dict(block=b,withdrawable_wei=str(v),withdrawable_usds=v/WAD) for b,v in extension]
    if caprows:save_csv(DEST/'withdrawal_capacity_extension.csv',caprows)
    gates=dict(snapshot=meta,stusds=credit,psm_usdc=reserve/10**6,psm_tin=tin/WAD,psm_tout=tout/WAD,
               blocks_since_original=len(extension),max_capacity_since_original=max([v/WAD for b,v in extension],default=credit['withdrawable_usds']),
               all_blocks_below_100k=all(v<100000*WAD for b,v in extension),all_blocks_below_1m=all(v<1000000*WAD for b,v in extension))
    (DEST/'redemption_gates.json').write_text(json.dumps(gates,indent=2)+'\n')
    (DEST/'credit_raw.json').write_text(json.dumps(raw,indent=2)+'\n')
    if not args.skip_api:
        apirows=[]
        for size in API_SIZES:
            url='https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'
            params=dict(tokenIn=USDC,tokenOut=STUSDS,amountIn=str(size*10**6))
            saved=dict(url=url,params=params,retrieved_at_utc=stamp());response=None
            for attempt in range(3):
                try:
                    response=requests.get(url,params=params,timeout=20)
                    if response.status_code!=429:break
                    time.sleep(5*(attempt+1))
                except requests.RequestException as e:saved['error_type']=type(e).__name__
            row=dict(input_usdc=size,curve_usds=None,mint_usds=None,other_usds=None,mint_pct=None,total_stusds=None,nav_uplift_usds=None,average_discount_pct=None,gas_usd_estimate=None,status='unavailable',retrieved_at_utc=saved['retrieved_at_utc'])
            if response is not None:
                saved['http_status']=response.status_code
                try:
                    body=response.json();saved['response']=body;route=body.get('data',{}).get('routeSummary',{})
                    if 'amountOut' in route:
                        head=r.head();nav=r.call(STUSDS,'convertToAssets(uint256)',[WAD],block=head)
                        saved['nav_block']=head;saved['nav_wei']=str(nav)
                        curve_in=mint_in=other=0
                        for leg in route.get('route',[]):
                            for hop in leg:
                                if hop.get('tokenIn','').lower()==USDS.lower() and hop.get('tokenOut','').lower()==STUSDS.lower():
                                    amount=int(hop['swapAmount'])
                                    if hop['exchange']=='erc4626':mint_in+=amount
                                    elif hop['exchange']=='curve-stable-ng':curve_in+=amount
                                    else:other+=amount
                        output=int(route['amountOut']);value=output*nav//WAD/WAD
                        row.update(curve_usds=curve_in/WAD,mint_usds=mint_in/WAD,other_usds=other/WAD,mint_pct=mint_in/WAD/size*100,
                                   total_stusds=output/WAD,nav_uplift_usds=value-size,average_discount_pct=(1-size/value)*100,
                                   gas_usd_estimate=route.get('gasUsd'),status='indicative_quote_not_transaction_simulated')
                except (ValueError,KeyError,TypeError) as e:saved['error_type']=type(e).__name__
            (DEST/f'kyber_buy_{size}.json').write_text(json.dumps(saved,indent=2)+'\n')
            apirows.append(row);print(size,row['mint_pct'],row['status'],flush=True)
        save_csv(DEST/'kyber_size_ladder.csv',apirows)
    align_saved_quotes(r)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axs=plt.subplots(2,1,figsize=(10,8),sharex=True,layout='constrained')
    for (_,dense,best),color in zip(results,['#a0a0a0','#176b87']):
        pts=[x for x in dense if x['input_usds']<=750000]
        axs[0].plot([x['input_usds']/1000 for x in pts],[x['average_discount_pct'] for x in pts],label=best['as_of_utc'],color=color)
        axs[1].plot([x['input_usds']/1000 for x in pts],[x['nav_uplift_usds'] for x in pts],color=color)
        if best['snapshot']=='refreshed':
            axs[1].plot(best['optimal_curve_input_usds']/1000,best['max_nav_uplift_usds'],'o',color=color)
            axs[1].annotate(f"Peak ~{best['optimal_curve_input_usds']/1000:.1f}k input; {best['max_nav_uplift_usds']:.2f} USDS uplift",(best['optimal_curve_input_usds']/1000,best['max_nav_uplift_usds']),xytext=(340,340),arrowprops=dict(arrowstyle='->'))
    axs[0].set_ylabel('Average buy discount (%)');axs[0].legend(fontsize=8)
    axs[1].set_ylabel('Potential NAV uplift (USDS)');axs[1].set_xlabel('Total Curve purchase (thousands of USDS)')
    for ax in axs:ax.axhline(0,color='#333333',lw=.6);ax.grid(alpha=.2)
    fig.suptitle('stUSDS sizing: percentage discount versus total NAV uplift',fontweight='bold')
    fig.savefig(ROOT/'figures/dex_fine_sizing.png',dpi=180);fig.savefig(ROOT/'figures/dex_fine_sizing.svg')
    print(json.dumps({'current_withdrawal_capacity':credit['withdrawable_usds'],'psm_usdc':reserve/1e6,'block':meta['block'],'utc':meta['as_of_utc']},indent=2))

if __name__=='__main__':main()
