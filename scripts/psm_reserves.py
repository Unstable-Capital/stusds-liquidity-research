"""Read-only hourly LitePSM inventory, fees, allowance and token route checks."""
import csv
import argparse
import json
import sys
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata

PSM='0xf6e72Db5454dd049d0788e411b06CfAF16853042'
WRAPPER='0xA188EEC8F81263234dA3622A406892F3D630f98c'
USDC='0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48'
DAI='0x6B175474E89094C44Da98b954EedeAC495271d0F'

def main():
    p=argparse.ArgumentParser();p.add_argument('--suffix',default='');args=p.parse_args();suffix=args.suffix
    r=ResearchRpc();r.verify_chain()
    snap=json.loads((ROOT/f'data/snapshot{suffix}.json').read_text())
    grid=list(csv.DictReader((ROOT/f'data/blocks{suffix}.csv').open()))
    pocket=r.call(PSM,'pocket()',[],['address'],block=snap['block'])
    specs=[('pocket_usdc',USDC,'balanceOf(address)',[pocket],6),
           ('psm_dai',DAI,'balanceOf(address)',[PSM],18),
           ('tin',PSM,'tin()',[],18),('tout',PSM,'tout()',[],18),
           ('buf_dai',PSM,'buf()',[],18),
           ('pocket_allowance',USDC,'allowance(address,address)',[pocket,PSM],6)]
    queries=[('eth_call',[{'to':a,'data':calldata(sig,args)},hex(int(row['block']))])
             for row in grid for name,a,sig,args,dec in specs]
    raw=[]
    for i in range(0,len(queries),100):raw.extend(r.batch(queries[i:i+100]))
    if any(v is None for v in raw):raise RuntimeError('Incomplete PSM history')
    rows=[]
    for i,b in enumerate(grid):
        vals=raw[i*len(specs):(i+1)*len(specs)]
        row=dict(b)
        row.update({name:int(v,16)/10**dec for (name,a,sig,args,dec),v in zip(specs,vals)})
        row['buy_usdc_enabled']=int(vals[3],16)!=2**256-1
        row['sell_usdc_enabled']=int(vals[2],16)!=2**256-1
        row['usdc_redemption_capacity']=min(row['pocket_usdc'],row['pocket_allowance']) if row['buy_usdc_enabled'] else 0
        rows.append(row)
    meta=dict(snapshot=snap,pocket=pocket,psm=PSM,wrapper=WRAPPER,
              calls=[dict(name=n,to=a,signature=s,args=args,decimals=d) for n,a,s,args,d in specs],
              note=f'Rows ordered by data/blocks{suffix}.csv; raw eth_call results, no state overrides.',results=raw)
    (ROOT/f'data/raw/psm_history{suffix}.json').write_text(json.dumps(meta,indent=2)+'\n')
    with (ROOT/f'data/processed/psm_hourly{suffix}.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    summary=dict(snapshot=snap,pocket=pocket,psm=PSM,wrapper=WRAPPER,current=rows[-1],
                 window_start=rows[0],minimum_usdc_reserve=min(x['pocket_usdc'] for x in rows),
                 maximum_usdc_reserve=max(x['pocket_usdc'] for x in rows),
                 hours_buy_disabled=sum(not x['buy_usdc_enabled'] for x in rows),
                 hours_sell_disabled=sum(not x['sell_usdc_enabled'] for x in rows))
    (ROOT/f'data/processed/psm_summary{suffix}.json').write_text(json.dumps(summary,indent=2)+'\n')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    x=[datetime.fromtimestamp(int(row['timestamp']),timezone.utc) for row in rows]
    fig,axs=plt.subplots(2,1,figsize=(11,6),sharex=True,layout='constrained')
    for ax,key,title in zip(axs,['pocket_usdc','psm_dai'],['USDC available for USDS/DAI conversion','DAI buffer available for USDC conversion']):
        ax.plot(x,[row[key]/1e6 for row in rows],color='#176b87',lw=1.4)
        ax.set_title(title,loc='left');ax.set_ylabel('Million tokens');ax.grid(alpha=.2)
    axs[-1].xaxis.set_major_formatter(mdates.DateFormatter('%b %Y' if suffix else '%b %d',tz=timezone.utc))
    fig.suptitle('Sky LitePSM reserves — hourly archive-node observations',fontweight='bold')
    fig.savefig(ROOT/f'figures/psm_reserves{suffix}.png',dpi=180);fig.savefig(ROOT/f'figures/psm_reserves{suffix}.svg')
    print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
