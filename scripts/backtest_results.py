"""Join archive entry/exit evidence with counterfactual financing and costs.

All scenarios are independent hindsight experiments, not a portfolio equity
curve. No transaction is signed or broadcast. Integer debt/quote amounts are
preserved; floating point is used only for display and return attribution.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.backtest_costs import CostEngine, WAD
from scripts.backtest_episodes import get_index, LAST
from scripts.backtest_financing import FinancingEngine

OUT = ROOT / 'data/backtest/results'
YEAR = 365 * 86400
RAY = 10**27
ALLOCATION_QUOTE_VERSION = '3pool_execution_buffer_v1_all_subsets'


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj, indent=2, allow_nan=False) + '\n')
    temp.replace(path)


def write_csv(path, rows):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def returns(profit, capital, seconds, eligible):
    out = dict(net_return_on_equity=None, simple_annualized_apr=None,
               compounded_apy=None, compounded_apy_log10_growth=None,
               annualization_status='not_a_completed_valid_trade')
    if not eligible or capital <= 0:
        return out
    roe = profit / capital
    out['net_return_on_equity'] = roe
    if seconds == 0:
        out['annualization_status'] = 'immediate_same_state_opportunity_duration_zero'
        return out
    out['simple_annualized_apr'] = roe * YEAR / seconds
    if roe <= -1:
        out['annualization_status'] = 'equity_exhausted'
        return out
    exponent = math.log1p(roe) * YEAR / seconds
    out['compounded_apy_log10_growth'] = exponent / math.log(10)
    if exponent < 700:
        out['compounded_apy'] = math.expm1(exponent)
        out['annualization_status'] = 'mechanical_compounding_not_repeatable_forecast'
    else:
        out['annualization_status'] = 'extreme_annualization_use_log10_growth'
    return out


class Results:
    def __init__(self, portfolio=False):
        OUT.mkdir(parents=True, exist_ok=True)
        self.engine = FinancingEngine()
        self.cost = CostEngine()
        self.index = get_index()
        self.portfolio = portfolio
        self.all_rows = []
        self.details = {}

    def financing(self, entry, shares, end):
        key = f'{entry}_{shares}_{end}'
        path = OUT / 'financing_cases' / (key + '.json')
        if path.exists():
            data = json.loads(path.read_text())
        else:
            data = {'entry_block': entry, 'shares_wei': str(shares), 'end_block': end,
                    'single_protocol': [], 'single_hindsight': []}
            for cap in self.engine.entry_candidates(entry, shares):
                if not cap['debt_initial_raw']:
                    continue
                mid = cap['market_id']
                maximum = self.engine.simulate(entry, shares, end, mid)
                data['single_protocol'].append(maximum)
                safe = maximum if maximum['counterfactual_feasible'] else self.engine.max_safe(entry, shares, end, mid)
                if safe['debt_initial_raw']:
                    data['single_hindsight'].append(safe)
            save(path, data)
        if self.portfolio and data.get('allocation_quote_version') != ALLOCATION_QUOTE_VERSION:
            from scripts.backtest_portfolio import allocate_portfolio
            def conversion(symbol, debt, block):
                quote = self.cost.loan_to_usds(block, symbol, debt)
                return quote['usds_raw'] if quote['feasible'] else 0
            for mode in ['protocol', 'hindsight']:
                data['portfolio_' + mode] = allocate_portfolio(
                    self.engine, entry, shares, end, mode=mode, debt_to_usds=conversion)
            funded = [x['market_id'] for x in self.engine.entry_candidates(entry, shares) if x['debt_initial_raw']]
            data['subset_portfolios'] = []
            # One-market cases are already replayed above. The full subset is
            # already available in portfolio_*. Enumerate every proper multi-
            # market subset so fixed entry gas does not reward dust loans.
            for size in range(2, len(funded)):
                for ids in combinations(funded, size):
                    subset = {'market_ids': list(ids)}
                    for mode in ['protocol', 'hindsight']:
                        subset[mode] = allocate_portfolio(self.engine, entry, shares, end,
                            mode=mode, debt_to_usds=conversion, market_ids=ids)
                    data['subset_portfolios'].append(subset)
            data['allocation_quote_version'] = ALLOCATION_QUOTE_VERSION
            save(path, data)
        return data, str(path.relative_to(ROOT))

    def summarize(self, base, legs, kind, entry, exit_row, end, financing_path):
        block = int(entry['entry_block'])
        shares = int(entry['stusdsout_wei'])
        quantity = int(entry['input_usds_wei'])
        a0 = shares * self.index.number('chi', block) // RAY
        at = shares * self.index.number('chi', end) // RAY
        seconds = self.index.at(end)['timestamp'] - int(entry['entry_timestamp'])
        censored = exit_row['status'] == 'right_censored'
        immediate = bool(exit_row.get('immediate_redemption'))
        secondary = entry['venue'] == 'susds_stusds'
        loans = [x for x in legs if x['debt_initial_raw']]
        cashflow = all(x['counterfactual_external_flow_consistent'] for x in loans)
        health = all(x['liquidation_path_clear'] for x in loans)
        proceeds = 0
        repay = 0
        interest = 0.0
        conversion_cost = 0.0
        conversion_ok = True
        conversion_records = []
        for leg in loans:
            symbol = leg['loan_symbol']
            principal = leg['debt_initial_raw']
            q0 = self.cost.loan_to_usds(block, symbol, principal)
            proceeds += q0['usds_raw']
            conversion_ok &= q0['feasible']
            debt = leg['debt_exit_raw']
            q1 = None if debt is None else self.cost.usds_for_repay(end, symbol, debt)
            if q1 is not None:
                repay += q1['usds_raw']
                conversion_ok &= q1['feasible']
                interest += (debt - principal) / 10**leg['debt_decimals']
                conversion_cost += q0['conversion_cost_usds'] + q1['conversion_cost_usds']
            conversion_records.append({'market_id': leg['market_id'], 'entry': q0, 'exit_or_mark': q1})
        p0, p1 = self.cost.psm(block), self.cost.psm(end)
        # Starting/ending equity is USDC. USDS borrowing bypasses the entry
        # PSM. All other stablecoins and equity pass through its measured tolls.
        equity_usds = quantity - proceeds
        if equity_usds <= 0:
            raise AssertionError('Unexpected nonpositive equity; profit/collateral model requires review')
        denominator = WAD - p0['tin']
        eq_usdc_raw = ((equity_usds * WAD + denominator - 1) // denominator + 10**12 - 1) // 10**12
        entry_equity_cost = eq_usdc_raw / 10**6 - equity_usds / WAD
        usds_borrow = sum(x['debt_initial_raw'] for x in loans if x['loan_symbol'] == 'USDS')
        conversion_ok &= quantity - usds_borrow <= p0['dai_buffer_raw']
        exit_equity_usds = at - repay if cashflow else None
        exit_equity_cost = 0.0
        final_usdc_raw = None
        if exit_equity_usds is not None:
            final_usdc_raw = (max(0, exit_equity_usds) * WAD // (WAD + p1['tout'])) // 10**12
            exit_equity_cost = exit_equity_usds / WAD - final_usdc_raw / 10**6
            usds_debt = sum(x['debt_exit_raw'] for x in loans if x['loan_symbol'] == 'USDS')
            # At zero toll, this equals all USDC needed for debts and equity;
            # with a toll it conservatively overstates reserve consumption.
            conversion_ok &= (at - usds_debt) // 10**12 <= p1['cash_usdc_raw']
        conversion_cost += entry_equity_cost + exit_equity_cost
        gas0 = self.cost.gas_cost(block, 'entry', leveraged=bool(loans), secondary_pool=secondary,
                                  usdt=any(x['loan_symbol'] == 'USDT' for x in loans))
        gas1 = self.cost.gas_cost(end, 'exit', leveraged=bool(loans),
                                  usdt=any(x['loan_symbol'] == 'USDT' for x in loans))
        # Additional markets in an atomic callback portfolio require more
        # operations. This is a disclosed budget, not measured bundle gas.
        extra_markets = max(0, len(loans) - 1)
        extra_units = {'entry': 150000, 'exit': 130000}
        for leg_name, gas in [('entry', gas0), ('exit', gas1)]:
            add = extra_markets * extra_units[leg_name]
            gas['extra_market_gas_unit_budget'] = add
            gas['gas_units'] += add
            gas['gas_eth'] = gas['gas_units'] * gas['gas_price_wei'] / WAD
            gas['gas_usds'] = gas['gas_eth'] * gas['eth_price_usds']
        gas = gas0['gas_usds'] + gas1['gas_usds']
        fee = float(entry['pool_fee_nav_usds'])
        discount = (a0 - quantity) / WAD
        yield_gain = (at - a0) / WAD
        net = discount + yield_gain - interest - conversion_cost - gas if cashflow else None
        equity = eq_usdc_raw / 10**6 + gas0['gas_usds']
        status = ('external_flow_diverged' if not cashflow else
                  'liquidatable_before_exit' if not health else
                  'conversion_capacity_failed' if not conversion_ok else
                  'right_censored' if censored else
                  'immediate' if immediate else 'completed')
        eligible = status in ['completed', 'immediate']
        row = {**base, 'financing': kind, 'status': status, 'entry_block': block,
               'entry_utc': entry['entry_utc'], 'end_block': end,
               'exit_utc': None if censored else self.index.at(end)['datetime_utc'],
               'mark_utc': self.index.at(end)['datetime_utc'] if censored else None,
               'holding_seconds': seconds, 'holding_hours': seconds / 3600,
               'immediate_redemption': immediate, 'right_censored': censored,
               'venue': entry['venue'], 'purchase_usds': quantity / WAD,
               'stusds_shares': shares / WAD, 'entry_nav_assets_usds': a0 / WAD,
               'exit_or_mark_nav_assets_usds': at / WAD,
               'peak_1000_usds_discount_pct': float(entry['discount_1000_usds_bps']) / 100,
               'peak_1_usds_discount_pct': float(entry['discount_1_usds_bps']) / 100,
               'average_entry_discount_pct': 100 * discount / (a0 / WAD),
               'loan_markets': ';'.join(x['market_id'] for x in loans),
               'loan_assets': '+'.join(x['loan_symbol'] for x in loans) or 'none',
               'number_of_loan_markets': len(loans),
               'debt_proceeds_usds': proceeds / WAD,
               'loan_repayment_usds': repay / WAD if cashflow else None,
               'initial_equity_including_entry_gas': equity,
               'gross_purchase_to_equity_leverage': quantity / WAD / equity,
               'nav_to_equity_leverage': a0 / WAD / equity,
               'debt_proceeds_to_nav': proceeds / a0,
               'gross_nav_gap_before_curve_fee': discount + fee,
               'curve_fee_usds_at_entry_nav': fee,
               'discount_profit_after_curve_fee': discount,
               'stusds_yield_usds': yield_gain,
               'interest_cost_at_stablecoin_par': interest if cashflow else None,
               'stablecoin_basis_tolls_rounding_cost': conversion_cost if cashflow else None,
               'estimated_gas_cost_usds': gas,
               'net_profit_usds': net if eligible else None,
               'unrealized_nav_mark_profit_usds': net if status == 'right_censored' else None,
               'counterfactual_external_flow_consistent': cashflow,
               'liquidation_path_clear': health,
               'conversion_capacity_passed': conversion_ok,
               'first_liquidatable_block': min((x['first_liquidatable_block'] for x in loans if x['first_liquidatable_block']), default=None),
               'first_external_flow_divergence_block': min((x['first_cashflow_infeasible_block'] for x in loans if x['first_cashflow_infeasible_block']), default=None),
               'maximum_entry_borrow_apy': max((x['entry_borrow_apy'] for x in loans), default=None),
               'health_observations': sum(x['health_observations'] for x in loans),
               'net_profit_half_gas': net + gas * 0.5 if eligible else None,
               'net_profit_double_gas': net - gas if eligible else None,
               'financing_evidence': financing_path,
               'redemption_evidence': exit_row.get('same_state_query_evidence') if immediate else exit_row.get('exit_query_evidence')}
        row.update(returns(net, equity, seconds, eligible))
        detail = {'summary': row, 'financing_legs': loans, 'conversion_quotes': conversion_records,
                  'gas_entry': gas0, 'gas_exit_or_mark': gas1,
                  'psm_entry': p0, 'psm_exit_or_mark': p1,
                  'equity_entry_usdc_raw': eq_usdc_raw, 'equity_exit_usdc_raw': final_usdc_raw,
                  'round_trip_identity_error_usds': None if net is None else
                      net - (final_usdc_raw / 10**6 - eq_usdc_raw / 10**6 - gas),
                  'entry_source': entry, 'exit_source': exit_row}
        return row, detail

    def run(self):
        for objective in ['1000', '1', 'dollar']:
            entries = list(csv.DictReader((ROOT / f'data/backtest/entries/entries_best_{objective}.csv').open()))
            exits = {x['episode_id']: x for x in json.loads((ROOT / f'data/backtest/episodes/exits_best_{objective}.json').read_text())}
            rows = []
            for n, entry in enumerate(entries):
                eid = entry['episode_id']
                base = {'objective': objective, 'episode_id': eid, 'episode_number': n + 1,
                        'episode_start_utc': entry['start_utc'], 'episode_last_low_utc': entry['last_utc'],
                        'entry_validity': entry['validity']}
                if entry['validity'] != 'positive_curve_fee_included_uplift':
                    rows.append({**base, 'financing': 'not_applicable', 'status': 'no_verified_entry'})
                    continue
                ex = exits[eid]
                block, shares = int(entry['entry_block']), int(entry['stusdsout_wei'])
                end = block if ex.get('immediate_redemption') else ex.get('exit_block') or LAST
                finance, path = self.financing(block, shares, end)
                variants = [('unleveraged', [])]
                for mode in ['protocol', 'hindsight']:
                    options = finance['single_' + mode]
                    if options:
                        # Highest net funding is the leverage objective, not
                        # the lowest displayed borrow rate or maximum profit.
                        def score(x):
                            q = self.cost.loan_to_usds(block, x['loan_symbol'], x['debt_initial_raw'])
                            return q['usds_raw'] if q['feasible'] else -1
                        best = max(options, key=score)
                        variants.append(('single_' + mode, [best]))
                    else:
                        variants.append(('single_' + mode, []))
                    if self.portfolio:
                        p = finance['portfolio_' + mode]
                        variants.append(('portfolio_' + mode, p['legs']))
                for name, legs in variants:
                    row, detail = self.summarize(base, legs, name, entry, ex, end, path)
                    rows.append(row)
                    save(OUT / 'cases' / f'{objective}_{eid}_{name}.json', detail)
                if self.portfolio:
                    for mode in ['protocol', 'hindsight']:
                        options = [('unleveraged', [])]
                        options += [('single_' + leg['market_id'], [leg]) for leg in finance['single_' + mode]]
                        options += [('all_markets', finance['portfolio_' + mode]['legs'])]
                        options += [('subset_' + str(i), p[mode]['legs']) for i, p in enumerate(finance['subset_portfolios'])]
                        comparisons = []
                        best = None
                        name = 'cost_max_' + mode
                        for label, legs in options:
                            candidate, detail = self.summarize(base, legs, name, entry, ex, end, path)
                            if mode == 'hindsight' and candidate['status'] not in ['completed', 'immediate', 'right_censored']:
                                continue
                            comparisons.append({'source': label,
                                'loan_markets': candidate['loan_markets'],
                                'debt_proceeds_usds': candidate['debt_proceeds_usds'],
                                'initial_equity_including_entry_gas': candidate['initial_equity_including_entry_gas'],
                                'gross_purchase_to_equity_leverage': candidate['gross_purchase_to_equity_leverage'],
                                'net_profit_usds': candidate['net_profit_usds'],
                                'status': candidate['status']})
                            score = candidate['initial_equity_including_entry_gas']
                            if best is None or score < best[0]:
                                best = (score, candidate, detail, label)
                        _, row, detail, label = best
                        row['selected_financing_source'] = label
                        row['financing_subset_candidates'] = len(comparisons)
                        detail['financing_subset_comparison'] = comparisons
                        rows.append(row)
                        save(OUT / 'cases' / f'{objective}_{eid}_{name}.json', detail)
                if n % 10 == 0 or n == len(entries) - 1:
                    print(f'{objective}: {n+1}/{len(entries)} episodes', flush=True)
                self.cost.flush()
            write_csv(OUT / f'episodes_best_{objective}.csv', rows)
            save(OUT / f'episodes_best_{objective}.json', rows)
            self.all_rows.extend(rows)
        save(OUT / 'all_scenarios.json', self.all_rows)
        counts = {}
        for objective in ['1000', '1', 'dollar']:
            counts[objective] = {}
            for mode in ['unleveraged', 'single_protocol', 'single_hindsight', 'portfolio_protocol', 'portfolio_hindsight', 'cost_max_protocol', 'cost_max_hindsight']:
                rs = [r for r in self.all_rows if r['objective'] == objective and r['financing'] == mode]
                counts[objective][mode] = {'status_counts': dict(Counter(r['status'] for r in rs)),
                    'positive_completed_profit_count': sum(r.get('net_profit_usds') is not None and r['net_profit_usds'] > 0 for r in rs),
                    'completed_profit_above_100_count': sum(r.get('net_profit_usds') is not None and r['net_profit_usds'] > 100 for r in rs)}
        save(OUT / 'summary.json', {'objective_and_financing_counts': counts,
             'cutoff_block': LAST, 'portfolio_included': self.portfolio,
             'scope': 'Independent hindsight single-Curve-venue entry; observed first full-position primary exit; fixed external Morpho asset flows; actual archive quotes and rates; estimated gas units'})
        print(json.dumps(counts, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--portfolio', action='store_true')
    args = parser.parse_args()
    Results(portfolio=args.portfolio).run()
