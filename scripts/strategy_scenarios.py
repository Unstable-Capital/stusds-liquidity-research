"""Solve secondary-only stUSDS acquisition + USDC borrowing at target oracle LTV.

Not an execution plan: one total Curve purchase represents acquisition price impact.
It does not prove that a transaction bundle or a finite sequence of loops succeeds.
All-in carry scenarios hold supply/borrow rates fixed; terminal adaptive rates are
separate sensitivities, not forecasts or realized portfolio returns.
"""
import csv,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.morpho_collect import instantaneous_rate,annual_rates,YEAR,WAD
POOL='0x2C7C98A3b1582D83c43987202aEFf638312478aE'

def pnl(equity,nav_assets,debt,supply_apy,borrow_apy,days,exit_discount,nav_loss=0):
    assets_end=nav_assets*(1+supply_apy)**(days/365)*(1-nav_loss)*(1-exit_discount)
    debt_end=debt*(1+borrow_apy)**(days/365)
    return (assets_end-debt_end-equity)/equity

def main():
    snap=json.loads((ROOT/'data/snapshot.json').read_text());r=ResearchRpc();r.verify_chain()
    market=next(x for x in csv.DictReader((ROOT/'data/processed/morpho_snapshot.csv').open()) if x['loan_symbol']=='USDC' and x['listed']=='True')
    sky=list(csv.DictReader((ROOT/'data/processed/sky_hourly.csv').open()))[-1]
    nav=float(sky['nav_usds']);supply_apy=float(sky['supply_apy'])
    sa=int(market['supply_raw']);ba=int(market['borrow_raw']);target=int(market['rate_at_target_per_second_wad'])
    oracle=int(market['oracle_price_raw']);cash=sa-ba;lltv=float(market['lltv'])
    def buy(raw_usdc):
        value=r.call(POOL,'get_dy(int128,int128,uint256)',[0,1,raw_usdc*10**12],block=snap['block'])
        if value is None:raise RuntimeError('Curve quote unavailable')
        return value
    rows=[];stress=[]
    for equity in [10000,25000,50000,100000,250000,500000,1000000]:
        e=equity*10**6
        for ltv in [.5,.65,.75,.8]:
            # B = target LTV * oracle valuation of shares purchased with E+B.
            ltv_raw=round(ltv*10**18)
            def residual(b):return (buy(e+b)*oracle//10**36)*ltv_raw//10**18-b
            lo=0;hi=int(e*ltv/(1-ltv)*1.25)+10**6
            while residual(hi)>0:hi*=2
            while hi-lo>1:
                mid=(lo+hi)//2
                if residual(mid)>0:lo=mid
                else:hi=mid
            b=lo;debt=b/1e6;gross_cost=equity+debt;shares=buy(e+b)/1e18;assets=shares*nav
            discount=1-gross_cost/assets;feasible=b<=cash
            row=dict(equity_usdc=equity,target_oracle_ltv=ltv,borrowing_usdc=debt,acquisition_cost_usdc=gross_cost,
                     stusds=shares,nav_assets_usds=assets,gross_cost_leverage=gross_cost/equity,
                     entry_discount_bps=discount*1e4,feasible_from_usdc_market_cash=feasible,
                     remaining_usdc_market_cash=(cash-b)/1e6,supply_apy=supply_apy,
                     post_trade_borrow_apy='',day7_terminal_borrow_apy_fixed_util='',
                     initial_annualized_carry_pct_equity='',nav_haircut_to_liquidation_pct=100*(1-ltv/lltv),
                     assumptions='Secondary Curve only; USDS/USDC par via PSM; no gas; oracle constant except stUSDS NAV')
            if feasible:
                rate=instantaneous_rate(target,sa,ba+b);apr,apy=annual_rates(rate);u=(ba+b)/sa
                err=(u-.9)/(.1 if u>.9 else .9)
                t7=min(2*WAD/YEAR,max(.001*WAD/YEAR,target*math.exp(50*err*7/365)))
                row['post_trade_borrow_apy']=apy
                row['day7_terminal_borrow_apy_fixed_util']=annual_rates(instantaneous_rate(int(t7),sa,ba+b))[1]
                row['initial_annualized_carry_pct_equity']=100*(assets*math.log1p(supply_apy)-debt*apr)/equity
                for days in [7,30,90]:
                    for label,exit_d,loss in [('NAV_exit',0,0),('exit_at_entry_average_discount',discount,0),('exit_discount_2pct',.02,0),('NAV_cut_5pct_then_NAV_exit',0,.05)]:
                        stress.append(dict(equity_usdc=equity,target_oracle_ltv=ltv,days=days,scenario=label,
                                           equity_return_pct=100*pnl(equity,assets,debt,supply_apy,apy,days,exit_d,loss),
                                           assumption='Constant post-trade rates; exits valued parametrically, not depth-constrained; excludes gas and liquidations'))
            rows.append(row)
    for file,data in [('strategy_positions.csv',rows),('strategy_return_sensitivities.csv',stress)]:
        with (ROOT/'data/processed'/file).open('w') as f:
            w=csv.DictWriter(f,fieldnames=data[0]);w.writeheader();w.writerows(data)
    print('Solved',len(rows),'positions;',sum(x['feasible_from_usdc_market_cash'] for x in rows),'within current USDC cash.')

if __name__=='__main__':main()
