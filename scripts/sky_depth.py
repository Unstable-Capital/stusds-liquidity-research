"""SKY liquidation-depth evidence: archive Uniswap V2 + live Kyber indicative routes."""
import argparse,csv,json,sys,time
from pathlib import Path
from datetime import datetime,timezone
import requests
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from eth_abi import decode
POOL='0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c'
SKY='0x56072C95FAA701256059aa122697B133aDEd9279'
USDS='0xdC035D45d973E3EC169d2276DDab16f1e407384F'
USDC='0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48'
FACTORY='0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f'
SIZES=[10000,25000,50000,100000,250000,500000,1000000,2000000,5000000,10000000,50000000]

def v2_out(amount,reserve_in,reserve_out):
    amount_fee=amount*997
    return amount_fee*reserve_out//(reserve_in*1000+amount_fee)

def main():
    p=argparse.ArgumentParser();p.add_argument('--suffix',default='');p.add_argument('--skip-live',action='store_true');args=p.parse_args();suffix=args.suffix
    r=ResearchRpc();r.verify_chain();snap=json.loads((ROOT/f'data/snapshot{suffix}.json').read_text())
    grid=list(csv.DictReader((ROOT/f'data/blocks{suffix}.csv').open()))
    identity=r.call_many([(POOL,'token0()',[],['address']),(POOL,'token1()',[],['address']),(POOL,'factory()',[],['address'])],block=snap['block'])
    assert [x.lower() for x in identity]==[SKY.lower(),USDS.lower(),FACTORY]
    queries=[('eth_call',[{'to':POOL,'data':calldata('getReserves()')},hex(int(row['block']))]) for row in grid]
    raw=[]
    for i in range(0,len(queries),100):raw.extend(r.batch(queries[i:i+100]))
    rows=[]
    for b,v in zip(grid,raw):
        if v is None:raise RuntimeError('Missing reserves')
        sky,usds,last=decode(['uint112','uint112','uint32'],bytes.fromhex(v[2:]))
        row=dict(b);row.update(sky_reserve=sky/1e18,usds_reserve=usds/1e18,sky_spot_usds=usds/sky,pool_tvl_usds=2*usds/1e18,pool_last_update=last)
        rows.append(row)
    (ROOT/f'data/raw/sky_depth_v2{suffix}.json').write_text(json.dumps(dict(snapshot=snap,pool=POOL,identity=identity,signature='getReserves()',results=raw),indent=2)+'\n')
    with (ROOT/f'data/processed/sky_depth_hourly{suffix}.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    sr,ur,_=decode(['uint112','uint112','uint32'],bytes.fromhex(raw[-1][2:]));spot=ur/sr
    quotes=[]
    for size in SIZES:
        amount=int(size*1e18/spot);out=v2_out(amount,sr,ur)/1e18
        quotes.append(dict(source='Uniswap V2 SKY-USDS pool only',block=snap['block'],reference_notional_usds=size,sky_tokens=amount/1e18,stable_out=out,stable_symbol='USDS',execution_shortfall_pct=100*(1-out/size),reference_price_usds=spot,status='formula_from_verified_reserves',retrieved_at_utc=snap['retrieved_at_utc']))
    api_raw=[]
    url='https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'
    for size in ([] if args.skip_live else SIZES):
        amount=int(size*1e18/spot);params=dict(tokenIn=SKY,tokenOut=USDC,amountIn=str(amount))
        meta=dict(url=url,params=params,retrieved_at_utc=datetime.now(timezone.utc).isoformat())
        try:
            res=requests.get(url,params=params,timeout=20);meta['http_status']=res.status_code
            data=res.json();meta['response']=data
            route=data.get('data',{}).get('routeSummary')
            if not route:raise ValueError('No route')
            out=int(route['amountOut'])/1e6
            quotes.append(dict(source='Kyber live multi-venue indicative',block='',reference_notional_usds=size,sky_tokens=amount/1e18,stable_out=out,stable_symbol='USDC',execution_shortfall_pct=100*(1-out/size),reference_price_usds=spot,status='live_quote_not_transaction_simulation',retrieved_at_utc=meta['retrieved_at_utc']))
        except Exception as e:
            meta['error_type']=type(e).__name__
            quotes.append(dict(source='Kyber live multi-venue indicative',block='',reference_notional_usds=size,sky_tokens=amount/1e18,stable_out='',stable_symbol='USDC',execution_shortfall_pct='',reference_price_usds=spot,status='unavailable',retrieved_at_utc=meta['retrieved_at_utc']))
        api_raw.append(meta)
        print(size,quotes[-1]['status'],quotes[-1]['stable_out'],flush=True)
    if not args.skip_live:
        (ROOT/f'data/raw/sky_depth_kyber{suffix}.json').write_text(json.dumps(api_raw,indent=2)+'\n')
    quote_file=f'sky_depth_v2_quotes{suffix}.csv' if args.skip_live else f'sky_depth_quotes{suffix}.csv'
    with (ROOT/'data/processed'/quote_file).open('w') as f:
        w=csv.DictWriter(f,fieldnames=quotes[0]);w.writeheader();w.writerows(quotes)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    x=[datetime.fromtimestamp(int(row['timestamp']),timezone.utc) for row in rows]
    fig,ax=plt.subplots(2,1,figsize=(11,6),sharex=True,layout='constrained')
    ax[0].plot(x,[row['sky_spot_usds'] for row in rows],label='SKY/USDS V2 reserve spot',color='#176b87')
    ax[0].axhline(.025,ls='--',color='#b85c38',label='Current lending-oracle cap (reference)')
    ax[0].set_ylabel('USDS per SKY');ax[0].legend()
    ax[1].plot(x,[row['usds_reserve']/1e6 for row in rows],color='#176b87')
    ax[1].set_ylabel('USDS reserve (millions)');ax[1].set_title('Reserve of the largest discovered SKY pool; other venues excluded',loc='left')
    for a in ax:a.grid(alpha=.2)
    ax[1].xaxis.set_major_formatter(mdates.DateFormatter('%b %Y' if suffix else '%b %d',tz=timezone.utc))
    fig.suptitle('SKY collateral price and on-chain exit inventory',fontweight='bold')
    fig.savefig(ROOT/f'figures/sky_depth{suffix}.png',dpi=180);fig.savefig(ROOT/f'figures/sky_depth{suffix}.svg')
    print('Spot',spot,'USDS reserve',ur/1e18)

if __name__=='__main__':main()
