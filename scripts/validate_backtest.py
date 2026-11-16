"""Financial and provenance invariants for the complete episode backtest."""
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.backtest_episodes import get_index, FIRST, LAST
from scripts.backtest_financing import ORACLE_SCALE, WAD

OUT = ROOT / 'data/backtest/results'
checks = []


def check(name, condition, evidence=None):
    row = {'check': name, 'passed': bool(condition)}
    if evidence is not None:
        row['evidence'] = evidence
    checks.append(row)
    if not condition:
        raise AssertionError(name)


def main():
    index = get_index()
    episodes = list(csv.DictReader((ROOT / 'data/backtest/episodes/episodes_lt100k.csv').open()))
    zero = list(csv.DictReader((ROOT / 'data/backtest/episodes/episodes_zero.csv').open()))
    rows = json.loads((OUT / 'all_scenarios.json').read_text())
    check('Complete annual capacity grid', len(index.timestamps) == LAST-FIRST+1 == 2615833)
    check('Complete episode manifests', len(episodes) == 107 and len(zero) == 100)
    expected = {x['episode_id'] for x in episodes}
    for objective in ['1', '1000', 'dollar']:
        rs = [x for x in rows if x['objective']==objective]
        check(f'All107episodes represented for objective {objective}', {x['episode_id'] for x in rs} == expected)
        entries = {x['episode_id']:x for x in csv.DictReader((ROOT/f'data/backtest/entries/entries_best_{objective}.csv').open())}
        for x in rs:
            if x['status'] == 'no_verified_entry':
                continue
            ent = entries[x['episode_id']]
            assert int(ent['first_block']) <= x['entry_block'] <= int(ent['last_block'])
            assert x['end_block'] >= x['entry_block']
            shares = int(ent['stusdsout_wei'])
            assert abs(x['entry_nav_assets_usds'] - shares*index.number('chi',x['entry_block'])//10**27/1e18) < 1e-8
            assert abs(x['purchase_usds']-int(ent['input_usds_wei'])/1e18) < 1e-8
            assert x['holding_seconds'] == index.at(x['end_block'])['timestamp']-index.at(x['entry_block'])['timestamp']
            if x['status'] in ['completed','immediate']:
                assert index.number('redeem',x['end_block']) >= shares
                if not x['immediate_redemption']:
                    assert index.number('redeem',x['end_block']-1) < shares
            else:
                assert x['net_profit_usds'] is None and x['net_return_on_equity'] is None and x['compounded_apy'] is None
            if x['immediate_redemption']:
                assert x['holding_seconds']==0 and x['compounded_apy'] is None and x['simple_annualized_apr'] is None
            if x['right_censored']:
                assert x['end_block']==LAST and index.number('redeem',LAST)<shares
        check(f'Entry bounds, exact NAV/input amounts and first full exits: {objective}', True)
    check('No APY for zero-duration, censored or invalid paths', True)
    largest_error = 0
    gas_sensitivity_ok = True
    all_tolls_zero = True
    cost_selection_cases = 0
    cases = list((OUT/'cases').glob('*.json'))
    for path in cases:
        d = json.loads(path.read_text()); x=d['summary']
        error = d['round_trip_identity_error_usds']
        if error is not None:
            largest_error=max(largest_error,abs(error))
        all_tolls_zero &= all(d[p][t]==0 for p in ['psm_entry','psm_exit_or_mark'] for t in ['tin','tout'])
        assert abs(x['gross_nav_gap_before_curve_fee']-x['curve_fee_usds_at_entry_nav']-x['discount_profit_after_curve_fee']) < 1e-7
        if x['net_profit_usds'] is not None:
            identity=x['discount_profit_after_curve_fee']+x['stusds_yield_usds']-x['interest_cost_at_stablecoin_par']-x['stablecoin_basis_tolls_rounding_cost']-x['estimated_gas_cost_usds']
            assert abs(identity-x['net_profit_usds'])<1e-7
            gas_sensitivity_ok &= abs(x['net_profit_half_gas']-x['net_profit_usds']-x['estimated_gas_cost_usds']*.5)<1e-7
            gas_sensitivity_ok &= abs(x['net_profit_double_gas']-x['net_profit_usds']+x['estimated_gas_cost_usds'])<1e-7
            assert abs(x['net_return_on_equity']-x['net_profit_usds']/x['initial_equity_including_entry_gas'])<1e-12
        for leg in d['financing_legs']:
            assert leg['debt_initial_raw'] <= leg['cash_available_raw']
            assert leg['entry_actual_debt_raw'] <= leg['oracle_collateral_value_raw']*leg['protocol_lltv_wad']//WAD
            if 'hindsight' in x['financing']:
                assert leg['counterfactual_feasible'] and leg['first_liquidatable_block'] is None and leg['first_cashflow_infeasible_block'] is None
        if x['financing'].startswith('cost_max_'):
            comparisons = d['financing_subset_comparison']
            assert x['initial_equity_including_entry_gas'] <= min(c['initial_equity_including_entry_gas'] for c in comparisons)+1e-8
            assert any(c['source']=='unleveraged' for c in comparisons)
            cost_selection_cases += 1
    check('Cash round trip reconciles PnL attribution within one millionth USDS',largest_error<1e-6,{'maximum_error_usds':largest_error})
    check('Curve fee subtracted once and total PnL components reconcile',True)
    check('Half/double gas sensitivities and equity returns reconcile',gas_sensitivity_ok)
    check('Measured execution-block PSM tolls all zero',all_tolls_zero)
    check('Entry debt within exact cash and rounded health limits',True)
    check('Every hindsight financing leg has no checked liquidation or external-flow failure',True)
    check('Cost-aware selection minimizes equity among all evaluated subsets and unleveraged purchase',cost_selection_cases>0,{'selection_cases':cost_selection_cases})
    portfolios = 0
    for path in (OUT/'financing_cases').glob('*.json'):
        d=json.loads(path.read_text())
        options=[(mode,d.get('portfolio_'+mode)) for mode in ['protocol','hindsight']]
        options += [(mode,p[mode]) for p in d.get('subset_portfolios',[]) for mode in ['protocol','hindsight']]
        for mode,p in options:
            if p is None: continue
            portfolios+=1
            legs=p['legs']
            assert sum(x['shares_wei'] for x in legs)<=int(d['shares_wei'])
            assert len({x['market_id'] for x in legs})==len(legs)
            assert sum(x['loan_proceeds_usds_wei'] for x in legs)==p['loan_proceeds_usds_wei']
            if mode=='hindsight': assert p['counterfactual_feasible']
    check('Cross-market collateral never reused and leg proceeds reconcile',portfolios>0,{'portfolios':portfolios})
    subset_enumeration=True
    for path in (OUT/'financing_cases').glob('*.json'):
        d=json.loads(path.read_text())
        n=len(d['single_protocol'])
        expected_subsets=sum(math.comb(n,k) for k in range(2,n))
        subset_enumeration &= len(d.get('subset_portfolios',[]))==expected_subsets
    check('Every proper multi-market funded subset is enumerated',subset_enumeration)
    max_difference=0
    for objective in ['1','1000','dollar']:
        grouped={}
        for x in rows:
            if x['objective']==objective:
                grouped.setdefault(x['episode_id'],{})[x['financing']]=x
        for group in grouped.values():
            if 'portfolio_hindsight' not in group: continue
            safe=group['portfolio_hindsight']; maximum=group['portfolio_protocol']
            max_difference=max(max_difference,safe['debt_proceeds_usds']-maximum['debt_proceeds_usds'])
    check('Hindsight-constrained proceeds do not exceed entry maximum beyond numerical tolerance',max_difference<0.10,{'maximum_difference_usds':max_difference})
    summary=json.loads((ROOT/'data/backtest/episodes/entry_exits_summary.json').read_text())
    for source in summary['entry_files']:
        assert hashlib.sha256((ROOT/source['path']).read_bytes()).hexdigest()==source['sha256']
    check('Exit manifests match final entry-file hashes',True)
    ev=json.loads((ROOT/'data/backtest/entries/validation.json').read_text())
    check('All funded historical quotes and selected optimized quotes match deployed Curve',ev['missing_quotes_in_funded_pools']==0 and ev['all_optimized_selected_quotes_matched_historical_get_dy'])
    for name in ['backtest_episodes_1y','backtest_profit_and_leverage','backtest_redemption_windows','backtest_returns_and_holding']:
        assert all((ROOT/'figures'/f'{name}.{ext}').stat().st_size>5000 for ext in ['png','svg'])
    check('Four nonempty PNG/SVG plot pairs',True)
    result={'passed':True,'checks':checks,'check_count':len(checks),'case_count':len(cases),'row_count':len(rows)}
    (OUT/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
