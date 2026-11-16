"""Current borrow-size and conditional rate-adaptation scenarios, not forecasts."""
import csv,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.morpho_collect import instantaneous_rate,annual_rates,WAD,YEAR
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def main():
    markets=[x for x in csv.DictReader((ROOT/'data/processed/morpho_snapshot.csv').open()) if x['listed']=='True']
    sky=list(csv.DictReader((ROOT/'data/processed/sky_hourly.csv').open()))[-1]
    sy=float(sky['supply_apy']);colors={'USDC':'#176b87','USDS':'#b85c38','USDT':'#648b51'}
    fig,axs=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for m in markets:
        s=int(m['supply_raw']);b=int(m['borrow_raw']);target=int(m['rate_at_target_per_second_wad']);dec=18 if m['loan_symbol']=='USDS' else 6
        adds=np.linspace(0,(s-b)/10**dec,200)
        rates=[annual_rates(instantaneous_rate(target,s,b+int(a*10**dec)))[1]*100 for a in adds]
        axs[0].plot(adds/1000,rates,label=m['loan_symbol'],color=colors[m['loan_symbol']])
    axs[0].axhline(sy*100,ls='--',color='#333333',label='Current stUSDS supply APY')
    axs[0].set_xlabel('Additional borrowing (thousands of stablecoins)');axs[0].set_ylabel('Immediate borrow APY (%)');axs[0].set_title('Finite cash; supply held fixed',loc='left');axs[0].legend(fontsize=8)
    m=next(x for x in markets if x['loan_symbol']=='USDC');s=int(m['supply_raw']);b=int(m['borrow_raw']);target=int(m['rate_at_target_per_second_wad'])
    rows=[]
    for add in [0,50000,100000,250000,500000]:
        u=(b+add*10**6)/s;err=(u-.9)/(.1 if u>.9 else .9)
        days=np.linspace(0,30,121);rates=[]
        for day in days:
            newtarget=min(2*WAD/YEAR,max(.001*WAD/YEAR,target*math.exp(50*err*day/365)))
            apy=annual_rates(instantaneous_rate(int(newtarget),s,b+add*10**6))[1]
            rates.append(apy*100);rows.append(dict(extra_borrow_usdc=add,days=day,borrow_apy=apy,utilization_fixed=u,stusds_supply_apy_held_constant=sy,assumption='No utilization response; end-rate sensitivity, not forecast or realized borrowing cost'))
        axs[1].plot(days,rates,label=f'+${add/1000:,.0f}k')
    axs[1].axhline(sy*100,ls='--',color='#333333',label='stUSDS supply held at 13.59%')
    axs[1].set_yscale('log');axs[1].set_xlabel('Days with post-trade utilization held fixed');axs[1].set_ylabel('USDC borrow APY (%) — log scale');axs[1].set_title('Adaptive rate can exceed supplier yield',loc='left');axs[1].legend(fontsize=8)
    for ax in axs:ax.grid(alpha=.2)
    fig.suptitle('Morpho rate scenarios — 2026-11-16 snapshot',fontweight='bold')
    fig.savefig(ROOT/'figures/strategy_borrow_risk.png',dpi=180);fig.savefig(ROOT/'figures/strategy_borrow_risk.svg')
    with (ROOT/'data/processed/strategy_rate_paths.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    positions=list(csv.DictReader((ROOT/'data/processed/strategy_positions.csv').open()));carry=[]
    for p in positions:
        if p['feasible_from_usdc_market_cash']!='True':continue
        a=float(p['nav_assets_usds']);b=float(p['borrowing_usdc']);e=float(p['equity_usdc']);borrow=float(p['post_trade_borrow_apy'])
        for supply in [.05,.07,sy]:
            for borrow_scenario,rb in [('current_post_trade',borrow),('day7_terminal_fixed_util',float(p['day7_terminal_borrow_apy_fixed_util']))]:
                carry.append(dict(equity_usdc=e,target_ltv=p['target_oracle_ltv'],supply_apy=supply,borrow_apy=rb,borrow_scenario=borrow_scenario,
                                  initial_annualized_carry_pct_equity=100*(a*math.log1p(supply)-b*math.log1p(rb))/e,
                                  assumption='Instantaneous annualized carry at these rates; no convergence, gas, exit cost or credit losses'))
    with (ROOT/'data/processed/strategy_carry_sensitivity.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=carry[0]);w.writeheader();w.writerows(carry)

if __name__=='__main__':main()
