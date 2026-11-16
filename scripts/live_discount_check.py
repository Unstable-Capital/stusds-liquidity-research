"""Timestamped read-only aggregator purchase check; preserves historical study."""
import argparse
import concurrent.futures
import csv
import json
import math
import sys
import time
from datetime import datetime,timezone
from pathlib import Path

import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import POOL,STUSDS,USDS,WAD
from scripts.sky_collect import state
from scripts import followup_sizing as sizing

USDC='0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'


def stamp():return datetime.now(timezone.utc).isoformat()
def save(path,obj):path.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n')


def fetch(spec):
    provider,size=spec
    if provider=='KyberSwap':
        url='https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'
        params=dict(tokenIn=USDC,tokenOut=STUSDS,amountIn=str(size*10**6))
    else:
        url='https://api.paraswap.io/prices'
        params=dict(srcToken=USDC,destToken=STUSDS,srcDecimals=6,destDecimals=18,
                    amount=str(size*10**6),side='SELL',network=1,version='6.2')
    raw=dict(provider=provider,input_usdc=size,url=url,params=params,retrieved_at_utc=stamp())
    for attempt in range(3):
        try:
            resp=requests.get(url,params=params,timeout=25)
            raw['http_status']=resp.status_code
            raw['response']=resp.json()
            if resp.status_code!=429:break
            time.sleep(2*(attempt+1))
        except requests.RequestException as e:raw['error_type']=type(e).__name__
        except ValueError:raw['error_type']='InvalidJSON'
    raw['completed_at_utc']=stamp()
    return raw


def run():
    parser=argparse.ArgumentParser();parser.add_argument('--output');parser.add_argument('--reuse',action='store_true');args=parser.parse_args()
    tag=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H%M%SZ')
    dest=Path(args.output).resolve() if args.output else ROOT/'data/live'/tag
    dest.mkdir(parents=True,exist_ok=True)
    r=ResearchRpc(timeout=60);r.verify_chain()
    h=r.req('eth_getBlockByNumber',['latest',False]);b=int(h['number'],16);ts=int(h['timestamp'],16)
    meta=dict(block=b,block_hash=h['hash'],timestamp=ts,chain_id=1,
              as_of_utc=datetime.fromtimestamp(ts,timezone.utc).isoformat(),retrieved_at_utc=stamp(),finality='latest')
    if args.reuse and (dest/'snapshot.json').exists():
        meta=json.loads((dest/'snapshot.json').read_text());b=meta['block'];ts=meta['timestamp'];tag=dest.name
    save(dest/'snapshot.json',meta)
    sizing.DEST=dest
    ladder,dense,best=sizing.curve(r,meta,'live')
    peak=best['optimal_curve_input_usds']
    near=[max(1,round(peak*x)) for x in [.75,.9,.95,1,1.05,1.1,1.25]]
    sizes=sorted(set([100,1000,5000,10000,15000,25000,50000,100000,250000,500000,1000000,2000000,5000000]+near))
    specs=[('KyberSwap',q) for q in sizes]+[('Velora',q) for q in [1000,5000,round(peak),10000,25000,100000,250000,1000000]]
    rows=[];nav_cache={}
    def collect(spec):
        provider,size=spec
        path=dest/f'{provider.lower()}_buy_{size}.json'
        return json.loads(path.read_text()) if args.reuse and path.exists() else fetch(spec)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        for raw in ex.map(collect,specs):
            provider=raw['provider'];size=raw['input_usdc'];body=raw.get('response',{})
            row=dict(provider=provider,input_usdc=size,status='unavailable',quote_block=None,quote_utc=None,
                     nav_usds_per_stusds=None,stusds_out=None,nav_uplift_usds=None,
                     average_discount_pct=None,gas_usd_estimate=None,nav_uplift_after_estimated_entry_gas=None,
                     curve_input_usds=None,direct_mint_usds=None,direct_mint_pct=None,
                     quote_valuation_method=None,api_stusds_out=None,
                     quote_curve_output_matches_chain=None,quote_mint_output_matches_chain=None,
                     quote_timestamp=None,retrieved_at_utc=raw['retrieved_at_utc'])
            if raw.get('http_status')==200:
                if provider=='KyberSwap':
                    route=body.get('data',{}).get('routeSummary',{})
                    hops=[hop for branch in route.get('route',[]) for hop in branch]
                    out_hops=[x for x in hops if x['tokenOut'].lower()==STUSDS.lower()]
                    blocks=sorted({int(x['poolExtra']['blockNumber']) for x in out_hops if x.get('poolExtra',{}).get('blockNumber')})
                    qblock=max(blocks) if blocks else None
                    output=route.get('amountOut');gas=route.get('gasUsd')
                    row['api_stusds_out']=int(output)/WAD if output is not None else None
                    row['quote_valuation_method']='API output at common stUSDS-hop block' if len(blocks)==1 else 'Same route repriced on-chain at latest stUSDS-hop block; mixed API block cache'
                    row['quote_timestamp']=route.get('timestamp')
                    curve_in=mint_in=0;curve_matches=[];mint_matches=[];reprice_total=0;reprice_complete=True
                    raw['onchain_branch_checks']=[]
                    for hop in out_hops:
                        if hop['tokenIn'].lower()!=USDS.lower():
                            reprice_complete=False
                            continue
                        amount=int(hop['swapAmount'])
                        onchain=None
                        if hop['exchange']=='curve-stable-ng' and hop['pool'].lower()==POOL.lower():
                            curve_in+=amount
                            if qblock:
                                onchain=r.call(POOL,'get_dy(int128,int128,uint256)',[0,1,amount],block=qblock)
                                curve_matches.append(onchain==int(hop['amountOut']))
                        elif hop['exchange']=='erc4626':
                            mint_in+=amount
                            if qblock:
                                onchain=r.call(STUSDS,'previewDeposit(uint256)',[amount],block=qblock)
                                mint_matches.append(onchain==int(hop['amountOut']))
                        if onchain is not None:
                            reprice_total+=onchain
                            raw['onchain_branch_checks'].append(dict(pool=hop['pool'],block=qblock,
                                input_usds_wei=str(amount),api_stusds_out_wei=hop['amountOut'],
                                onchain_stusds_out_wei=str(onchain)))
                        else:reprice_complete=False
                    row.update(curve_input_usds=curve_in/WAD,direct_mint_usds=mint_in/WAD,
                               direct_mint_pct=mint_in/WAD/size*100,
                               quote_curve_output_matches_chain=all(curve_matches) if curve_matches else None,
                               quote_mint_output_matches_chain=all(mint_matches) if mint_matches else None)
                    raw['stusds_hop_blocks']=blocks
                    if len(blocks)>1:
                        output=str(reprice_total) if reprice_complete else None
                        raw['onchain_repriced_route_output_wei']=output
                else:
                    route=body.get('priceRoute',{})
                    qblock=route.get('blockNumber');output=route.get('destAmountAfterFee',route.get('destAmount'))
                    gas=route.get('gasCostUSD')
                    row['quote_valuation_method']='Velora output after partner fee at provider block'
                if output is not None and qblock:
                    qblock=int(qblock)
                    if qblock not in nav_cache:
                        header=r.req('eth_getBlockByNumber',[hex(qblock),False])
                        nav=r.call(STUSDS,'convertToAssets(uint256)',[WAD],block=qblock)
                        nav_cache[qblock]=(header,nav)
                    header,nav=nav_cache[qblock]
                    if header and nav:
                        value=int(output)*nav//WAD;uplift=(value-size*WAD)/WAD
                        row.update(status='same_route_repriced_not_transaction_simulated' if provider=='KyberSwap' and len(blocks)>1 else 'live_quote_not_transaction_simulated',quote_block=qblock,
                                   quote_utc=datetime.fromtimestamp(int(header['timestamp'],16),timezone.utc).isoformat(),
                                   nav_usds_per_stusds=nav/WAD,stusds_out=int(output)/WAD,
                                   nav_uplift_usds=uplift,average_discount_pct=(1-size*WAD/value)*100,
                                   gas_usd_estimate=float(gas) if gas is not None else None,
                                   nav_uplift_after_estimated_entry_gas=uplift-float(gas) if gas is not None else None)
                        raw['quote_aligned_nav_wei']=str(nav);raw['quote_aligned_block_hash']=header['hash']
            save(dest/f"{provider.lower()}_buy_{size}.json",raw)
            rows.append(row)
            print(provider,size,row['nav_uplift_usds'],row['nav_uplift_after_estimated_entry_gas'],flush=True)
    sizing.save_csv(dest/'aggregator_quotes.csv',rows)
    save(dest/'nav_alignment.json',[dict(block=q,header_hash=h['hash'],timestamp=int(h['timestamp'],16),nav_wei=str(n)) for q,(h,n) in nav_cache.items() if h and n])
    header=r.req('eth_getBlockByNumber',['latest',False]);end=int(header['number'],16);ets=int(header['timestamp'],16)
    credit,raw=state(dict(block=end,timestamp=ets,block_hash=header['hash'],datetime_utc=datetime.fromtimestamp(ets,timezone.utc).isoformat()))
    save(dest/'credit_state.json',credit);save(dest/'credit_raw.json',raw)
    reserve,tin,tout=r.call_many([(USDC,'balanceOf(address)',[r.call(sizing.PSM,'pocket()',out_types=['address'],block=end)],['uint256']),
                                (sizing.PSM,'tin()',[],['uint256']),(sizing.PSM,'tout()',[],['uint256'])],block=end)
    valid=[x for x in rows if x['nav_uplift_usds'] is not None]
    gross=max(valid,key=lambda x:x['nav_uplift_usds'])
    net=max([x for x in valid if x['nav_uplift_after_estimated_entry_gas'] is not None],key=lambda x:x['nav_uplift_after_estimated_entry_gas'])
    summary=dict(snapshot=meta,final_check_block=end,final_check_utc=credit['datetime_utc'],curve_optimum=best,
                 best_aggregator_gross=gross,best_aggregator_after_estimated_entry_gas=net,
                 quote_count=len(rows),successful_quote_count=len(valid),withdrawable_usds=credit['withdrawable_usds'],
                 psm_usdc_reserve=reserve/1e6,psm_tin=tin/WAD,psm_tout=tout/WAD,
                 scope='Indicative live USDC→stUSDS purchases, pool/router fees included, API entry gas estimate subtracted separately. No borrowing, holding/exit costs or transaction simulation. NAV uplift is not realized cash profit. Stablecoins compared through PSM parity; USD gas treated as USDS near par.')
    save(dest/'summary.json',summary)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(10,5),layout='constrained')
    pts=[x for x in dense if x['input_usds']<=max(50000,peak*3)]
    ax.plot([x['input_usds'] for x in pts],[x['nav_uplift_usds'] for x in pts],label='Curve only, fixed block')
    for p,color in [('KyberSwap','#16826a'),('Velora','#c28f27')]:
        rr=[x for x in valid if x['provider']==p and x['input_usdc']<=max(50000,peak*3)]
        ax.scatter([x['input_usdc'] for x in rr],[x['nav_uplift_usds'] for x in rr],label=p,color=color)
    ax.axhline(0,color='gray',lw=.7);ax.set_xlabel('Purchase size (USDC / USDS)');ax.set_ylabel('Potential NAV uplift after swap fees (USDS)')
    ax.set_title('Live stUSDS discount capacity — '+meta['as_of_utc']);ax.grid(alpha=.2);ax.legend()
    fig.savefig(dest/'discount_capacity.png',dpi=160);fig.savefig(dest/'discount_capacity.svg');plt.close(fig)
    report=ROOT/'reports'/f'live_discount_{tag}.md'
    selected=sorted([x for x in valid if x['provider']=='KyberSwap' and x['input_usdc'] in [1000,5000,round(peak),10000,25000,100000,250000,1000000,5000000]],key=lambda x:x['input_usdc'])
    table='| Buy USDC | NAV uplift USDS | Discount % | Estimated gas USD | Uplift less entry gas | Minted at NAV % |\n|---:|---:|---:|---:|---:|---:|\n'
    for x in selected:
        table+='| '+ ' | '.join([f"{x['input_usdc']:,.0f}",f"{x['nav_uplift_usds']:.6f}",f"{x['average_discount_pct']:.7f}",f"{x['gas_usd_estimate']:.6f}",f"{x['nav_uplift_after_estimated_entry_gas']:.6f}",f"{x['direct_mint_pct']:.4f}"])+' |\n'
    rel='../'+str(dest.relative_to(ROOT))
    report.write_text(f'''# Live stUSDS purchase discount check

**Captured:** {meta['as_of_utc']} through {summary['final_check_utc']}, Ethereum blocks {b:,}–{end:,}. This is a new live check; the historical study is unchanged.

The current fixed-block Curve optimum is approximately **{peak:,.2f} USDS input**, yielding only **{best['max_nav_uplift_usds']:.6f} USDS of potential NAV uplift after swap fees**. Its average discount is **{best['optimal_average_discount_pct']:.7f}%**. This is far below the roughly290-USDS opportunity in the earlier snapshot.

Across {len(valid)} successful live quotes from KyberSwap and Velora, the largest quoted uplift was **{gross['nav_uplift_usds']:.6f} USDS** at **{gross['input_usdc']:,.0f} USDC** on **{gross['provider']}**. After the provider's estimated entry gas, the best tested quote was **{net['nav_uplift_after_estimated_entry_gas']:.6f} USDS** at **{net['input_usdc']:,.0f} USDC** on **{net['provider']}**. These are the best observed quotes, not a guarantee of an exact global optimum or successful execution. Each quote is valued at its reported stUSDS route block to avoid treating intervening NAV accrual as a discount.

{table}

Large routes mostly mint new stUSDS at NAV; their discount benefit does not scale with notional. Fixed-block Curve scanning and a dense aggregator ladder around the optimum distinguish the available secondary-market opportunity from that direct-mint allocation. Public API quotes and gas prices can change while this ladder is collected, so tiny differences between the best gross and after-gas sizes are not a stable optimization edge. When Kyber combines Curve and mint cache entries from different blocks, this table reprices both branches at the latest stUSDS-hop block using actual `get_dy` and `previewDeposit`; it does not count stale mint NAV as a discount. These rows are labelled as same-route repricing in the CSV, and the original API amounts are preserved. Common-block quotes use the API output directly.

Current primary withdrawal capacity is **{credit['withdrawable_usds']:,.6f} USDS**. PSM fees are tin={tin/WAD:g}, tout={tout/WAD:g}, with **{reserve/1e6:,.2f} USDC** in its pocket. The PSM does not bypass stUSDS redemption limits. The quoted uplift is an accounting advantage versus NAV, not a realizable cash round-trip profit. Holding cost, loan interest, exit gas, MEV and slippage are not included; the gas subtraction uses the provider's estimate, with USD treated as USDS near par.

![Live size comparison]({rel}/discount_capacity.png)

[All quotes CSV]({rel}/aggregator_quotes.csv) · [Snapshot and best-quote summary]({rel}/summary.json) · [Fixed-block Curve scan]({rel}/curve_optimum_live.json) · [Raw API and archive evidence]({rel})

The [Kyber API documentation](https://docs.kyberswap.com/developer-guide/aggregator-api/how-to-guides/execute-a-swap-with-the-aggregator-api) distinguishes retrieving a route from building and executing a swap. This refresh only obtains quotes and performs read-only chain checks; no transaction is signed or submitted.
''')
    print(json.dumps({'report':str(report),'directory':str(dest),'summary':summary},indent=2),flush=True)


if __name__=='__main__':run()
