"""One-year publication figures with explicit pre-deployment gaps."""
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

def main():
    frame=pd.read_csv(ROOT/'data/processed/dex_hourly_1y.csv')
    secondary=pd.read_csv(ROOT/'data/processed/dex_secondary_hourly_1y.csv')
    assert frame.block.equals(secondary.block)
    frame['secondary_buy_1_price_usds']=secondary.buy_1_price_usds
    frame['secondary_sell_1_price_usds']=secondary.sell_1_price_usds
    # A one-dollar quote from a $223 pool is not a representative market price.
    # Select the larger measured pool, subject to an explicit 100k-USDS TVL floor.
    choose_secondary=frame.small_pool_tvl_usds_at_nav.fillna(-1)>frame.pool_tvl_usds_at_nav.fillna(-1)
    max_tvl=frame[['pool_tvl_usds_at_nav','small_pool_tvl_usds_at_nav']].max(axis=1)
    frame['reference_pool']='USDS/stUSDS'
    frame.loc[choose_secondary,'reference_pool']='sUSDS/stUSDS'
    frame.loc[max_tvl<100000,'reference_pool']='below_100k_TVL'
    frame.loc[max_tvl.isna(),'reference_pool']='not_deployed'
    frame['reference_buy_price_usds']=frame.buy_1_price_usds.where(~choose_secondary,frame.secondary_buy_1_price_usds).where(max_tvl>=100000)
    frame['reference_sell_price_usds']=frame.sell_1_shares_price_usds.where(~choose_secondary,frame.secondary_sell_1_price_usds).where(max_tvl>=100000)
    frame['reference_buy_discount_pct']=(1-frame.reference_buy_price_usds/frame.nav_usds_per_stusds)*100
    frame['reference_sell_discount_pct']=(1-frame.reference_sell_price_usds/frame.nav_usds_per_stusds)*100
    frame['combined_tvl_usds']=frame[['pool_tvl_usds_at_nav','small_pool_tvl_usds_at_nav']].sum(axis=1,min_count=1)
    reference_cols=['block','timestamp','datetime_utc','nav_usds_per_stusds','reference_pool',
                    'reference_buy_price_usds','reference_sell_price_usds','reference_buy_discount_pct',
                    'reference_sell_discount_pct','combined_tvl_usds']
    frame[reference_cols].to_csv(ROOT/'data/processed/dex_two_pool_reference_1y.csv',index=False)
    frame['month']=frame.datetime_utc.str[:7]
    monthly=frame.groupby('month').agg(nav=('nav_usds_per_stusds','last'),main_tvl_usds=('pool_tvl_usds_at_nav','last'),
        main_usds_cash=('usds_balance','last'),secondary_tvl_usds=('small_pool_tvl_usds_at_nav','last'),
        main_tvl_peak_usds=('pool_tvl_usds_at_nav','max'),secondary_tvl_peak_usds=('small_pool_tvl_usds_at_nav','max'),
        reference_buy_discount_max_pct=('reference_buy_discount_pct','max')).reset_index()
    monthly.to_csv(ROOT/'data/processed/dex_monthly_1y.csv',index=False)
    frame['time']=pd.to_datetime(frame.datetime_utc)
    start,end=frame.time.iloc[0],frame.time.iloc[-1]
    main=frame[frame.main_pool_deployed]
    first=frame[frame.small_pool_deployed].time.iloc[0]
    fig,ax=plt.subplots(2,2,figsize=(14,8.4),layout='constrained')
    fig.suptitle('One year of stUSDS exchange rates and DEX liquidity',fontsize=17,fontweight='bold')
    a=ax[0,0]
    a.plot(frame.time,frame.nav_usds_per_stusds,color=BLUE,lw=2,label='ERC4626 NAV')
    a.plot(frame.time,frame.reference_buy_price_usds,color=GREEN,lw=1.1,label='Buy: 1 USDS value input')
    a.plot(frame.time,frame.reference_sell_price_usds,color=RED,lw=1.1,label='Sell: 1 stUSDS input')
    a.set_title('Largest Curve pool quote vs NAV; TVL ≥100k USDS')
    a.set_ylabel('USDS per stUSDS');a.legend(fontsize=8,loc='best')
    a=ax[0,1]
    a.plot(frame.time,frame.reference_buy_discount_pct,color=GREEN,lw=1.2,label='Reference buy discount to NAV')
    a.plot(frame.time,frame.reference_sell_discount_pct,color=RED,lw=1.1,label='Reference sell discount to NAV')
    a.axhline(0,color='#777',lw=.8);a.set_ylabel('Discount, %');a.set_title('Positive discount = below NAV');a.legend(fontsize=8)
    a=ax[1,0]
    a.plot(frame.time,frame.pool_tvl_usds_at_nav/1e6,color=BLUE,lw=1.5,label='USDS/stUSDS pool')
    a.plot(frame.time,frame.small_pool_tvl_usds_at_nav/1e6,color=AMBER,lw=1.5,label='sUSDS/stUSDS pool')
    a.set_ylabel('Million USDS');a.set_title('Both historically significant Curve pools: TVL');a.legend(fontsize=8)
    a=ax[1,1]
    a.plot(frame.time,frame.usds_balance/1e6,color=BLUE,lw=1.5,label='USDS cash in USDS/stUSDS')
    a.plot(frame.time,frame.small_pool_counterasset_balance*frame.small_pool_counterasset_nav_usds/1e6,
           color=AMBER,lw=1.5,label='sUSDS side, marked at its USDS NAV')
    a.set_ylabel('Million USDS equivalent');a.set_title('Stable-side inventory; excludes stUSDS side');a.legend(fontsize=8)
    for a in ax.flat:
        a.set_xlim(start,end)
        a.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
        a.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
        a.axvspan(start,first,color='#bbbbbb',alpha=.15)
    fig.supxlabel('Hourly archive calls, 2025-11-16 to 2026-11-16 UTC. Gray: neither pool deployed. Price reference excludes TVL below 100k USDS.\nsUSDS quotes normalized through its NAV; redemption not simulated. All measured TVL and both pools’ full quotes retained in CSV.',fontsize=9)
    for extension in ['png','svg']:
        fig.savefig(ROOT/f'figures/dex_history_1y.{extension}',bbox_inches='tight')
    plt.close(fig)
    # Preserve a transparent per-venue view alongside the liquidity-screened
    # reference chart. Dust-pool quotes are shown, with their periods shaded.
    fig,axes=plt.subplots(2,1,figsize=(13.5,7.6),sharex=True,layout='constrained')
    fig.suptitle('Both Curve venues: one-year quotes normalized to USDS per stUSDS',fontsize=15,fontweight='bold')
    venue_specs=[('USDS/stUSDS pool',frame.buy_1_price_usds,frame.sell_1_shares_price_usds,frame.pool_tvl_usds_at_nav),
                 ('sUSDS/stUSDS pool; counterasset converted at sUSDS NAV',secondary.buy_1_price_usds,
                  secondary.sell_1_price_usds,frame.small_pool_tvl_usds_at_nav)]
    for a,(title,buy,sell,tvl) in zip(axes,venue_specs):
        a.plot(frame.time,frame.nav_usds_per_stusds,color=BLUE,lw=1.8,label='stUSDS NAV')
        a.plot(frame.time,buy,color=GREEN,lw=1.1,label='Buy: 1 USDS-equivalent input')
        a.plot(frame.time,sell,color=RED,lw=1.1,label='Sell: 1 stUSDS input')
        a.fill_between(frame.time,0,1,where=tvl.fillna(0)<100000,transform=a.get_xaxis_transform(),
                       color='#aaaaaa',alpha=.14)
        a.set_title(title);a.set_ylabel('USDS per stUSDS');a.legend(fontsize=8,loc='upper left')
        a.set_xlim(start,end);a.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
        a.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    fig.supxlabel('Gray periods: pool undeployed or TVL below 100,000 USDS. Quotes from tiny pools are shown for completeness, not as a size-appropriate benchmark.\nFees and pool impact included; gas, MEV and counterasset deposit/redemption transactions excluded.',fontsize=9)
    for extension in ['png','svg']:
        fig.savefig(ROOT/f'figures/dex_venues_1y.{extension}',bbox_inches='tight')
    plt.close(fig)

if __name__=='__main__':main()
