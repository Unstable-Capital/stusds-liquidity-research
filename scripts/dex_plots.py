"""Standalone figures from measured on-chain observations, not interpolated prices."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,
                     'axes.spines.right':False,'axes.titleweight':'bold','figure.facecolor':'white',
                     'axes.grid':True,'grid.alpha':.18,'savefig.dpi':180})
BLUE='#245a81';GREEN='#187f69';RED='#b94d4d';AMBER='#b77c20'

def save(fig,name):
    fig.savefig(ROOT/f'figures/{name}.png',bbox_inches='tight')
    fig.savefig(ROOT/f'figures/{name}.svg',bbox_inches='tight')
    plt.close(fig)

def main():
    x=pd.read_csv(ROOT/'data/processed/dex_hourly.csv')
    x['time']=pd.to_datetime(x.datetime_utc)
    current=pd.read_csv(ROOT/'data/processed/dex_quote_ladder.csv')
    snapshot=json.loads((ROOT/'data/snapshot.json').read_text())
    fig,ax=plt.subplots(2,2,figsize=(13.4,8.2),layout='constrained')
    fig.suptitle('stUSDS: on-chain NAV, secondary prices and liquidity over 30 days',fontsize=16,fontweight='bold')
    a=ax[0,0]
    a.plot(x.time,x.nav_usds_per_stusds,label='ERC4626 NAV',color=BLUE,lw=2)
    a.plot(x.time,x.buy_10000_price_usds,label='Buy: 10,000 USDS input',color=GREEN,lw=1.5)
    a.plot(x.time,x.sell_10000_shares_price_usds,label='Sell: 10,000 stUSDS input',color=RED,lw=1.3)
    a.set_title('Pool fee and imbalance create a bid–ask spread');a.set_ylabel('USDS per stUSDS');a.legend(fontsize=8)
    a=ax[0,1]
    a.plot(x.time,x.buy_10000_discount_bps/100,label='Buy discount',color=GREEN,lw=1.5)
    a.plot(x.time,x.sell_10000_shares_discount_bps/100,label='Sell discount',color=RED,lw=1.3)
    a.axhline(0,color='#666',lw=.8)
    a.set_title('Discount = 1 − executable price / NAV');a.set_ylabel('% of NAV');a.legend(fontsize=8)
    a=ax[1,0]
    a.fill_between(x.time,x.pool_tvl_usds_at_nav/1e6,color=BLUE,alpha=.14,label='Pool value at NAV')
    a.plot(x.time,x.usds_balance/1e6,label='USDS cash reserve',color=BLUE,lw=2)
    a.set_title('Only the cash side can fund immediate sales');a.set_ylabel('Million USDS');a.legend(fontsize=8)
    a=ax[1,1]
    swaps=pd.read_csv(ROOT/'data/processed/dex_swaps.csv')
    swaps['day']=pd.to_datetime(swaps.datetime_utc).dt.floor('D')
    pivot=swaps.groupby(['day','side']).usds_volume.sum().unstack(fill_value=0)
    a.bar(pivot.index,pivot.get('buy_stusds',0)/1e6,width=.75,color=GREEN,label='stUSDS buys: cash enters pool')
    a.bar(pivot.index,-pivot.get('sell_stusds',0)/1e6,width=.75,color=RED,label='stUSDS sells: cash leaves pool')
    a.axhline(0,color='#666',lw=.8)
    a.set_xlim(x.time.iloc[0],x.time.iloc[-1]);a.set_title('Actual swaps; LP liquidity changes excluded')
    a.set_ylabel('Daily volume, million USDS');a.legend(fontsize=8)
    for a in ax.flat:
        a.xaxis.set_major_locator(mdates.WeekdayLocator(interval=1));a.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'))
    fig.supxlabel(f'UTC | 721 hourly archive reads | through block {snapshot["block"]:,} ({snapshot["as_of_utc"]})\nPrices include Curve fees and impact; exclude gas/MEV. USDS units avoid a fabricated USD peg.',fontsize=9)
    save(fig,'dex_history')
    fig,ax=plt.subplots(1,2,figsize=(13.4,5.1),layout='constrained')
    fig.suptitle('stUSDS trade capacity: entry discounts fade and cash exits saturate',fontsize=15,fontweight='bold')
    for side,color in [('buy',GREEN),('sell',RED)]:
        p=current[(current.side==side)&(current.notional_usds>=10000)&(current.notional_usds<=1000000)]
        ax[0].plot(p.notional_usds/1000,p.discount_to_nav_bps/100,'o-',color=color,label=side.capitalize())
    ax[0].set_xscale('log');ax[0].axhline(0,color='#777',lw=.8)
    ax[0].set_xlabel('Independent quote notional (thousand USDS, log scale)')
    ax[0].set_ylabel('Discount to NAV, %');ax[0].set_title('Direct Curve: 10k to 1m');ax[0].legend()
    sell=current[(current.side=='sell')&(current.notional_usds>=10000)]
    ax[1].plot(sell.notional_usds/1e6,sell.output_units/1e6,'o-',color=RED,label='USDS from selling stUSDS')
    ax[1].plot([0,5],[0,5],color='#999',ls='--',label='NAV proceeds')
    cash=x.usds_balance.iloc[-1]/1e6
    ax[1].axhline(cash,color=BLUE,ls=':',label=f'Pool cash: {cash:.3f}m')
    ax[1].set_xlabel('stUSDS sold at NAV (million USDS)');ax[1].set_ylabel('USDS proceeds (millions)')
    ax[1].set_title('Existing pool cannot fund a large exit');ax[1].legend(fontsize=8)
    fig.supxlabel('Same initial state for every quote: these are not sequential fills. A buy adds cash, so its later unwind has different depth.\nLarger aggregator buys may mint new stUSDS at NAV; they do not acquire all shares at the visible marginal discount.',fontsize=9)
    save(fig,'dex_depth')

if __name__=='__main__':main()
