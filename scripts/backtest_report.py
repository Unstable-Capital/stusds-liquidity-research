"""Render episode-backtest tables and standalone figures from saved results."""
from __future__ import annotations
import csv
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.backtest_episodes import get_index, FIRST, LAST

OUT = ROOT / 'data/backtest/results'
FIG = ROOT / 'figures'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'axes.spines.top': False,
                     'axes.spines.right': False, 'axes.titlesize': 12,
                     'axes.labelsize': 10, 'figure.dpi': 130})
COLORS = {'blue': '#2563a6', 'green': '#16826a', 'red': '#bc4b51', 'gold': '#c28f27', 'gray': '#8a919b'}


def utc(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def num(value, decimals=2):
    if value is None or value == '':
        return '—'
    value = float(value)
    if value and abs(value) < 0.005:
        return f'{value:.2g}'
    return f'{value:,.{decimals}f}'


def pct(value):
    if value is None:
        return '—'
    value = float(value) * 100
    return f'{value:.3g}%' if abs(value) > 1e6 else f'{value:,.3f}%'


def apy(row):
    if row.get('compounded_apy') is not None:
        return pct(row['compounded_apy'])
    exponent = row.get('compounded_apy_log10_growth')
    return f'≈10^{exponent+2:.1f}%' if exponent is not None and exponent > 2 else '—'


def duration(seconds):
    if seconds is None:
        return '—'
    if seconds == 0:
        return 'immediate'
    return f'{int(seconds)}s' if seconds < 60 else f'{seconds/60:.1f}m' if seconds < 3600 else f'{seconds/3600:.2f}h'


def table(headers, rows):
    return '\n'.join(['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |'] +
                     ['| ' + ' | '.join(str(c) for c in row) + ' |' for row in rows])


def savefig(fig, name):
    fig.savefig(FIG / (name + '.png'), bbox_inches='tight')
    fig.savefig(FIG / (name + '.svg'), bbox_inches='tight')
    plt.close(fig)


def render():
    rows = json.loads((OUT / 'all_scenarios.json').read_text())
    primary = [x for x in rows if x['objective'] == '1000']
    mode = ('cost_max_hindsight' if any(x['financing'] == 'cost_max_hindsight' for x in primary) else
            'portfolio_hindsight' if any(x['financing'] == 'portfolio_hindsight' for x in primary) else 'single_hindsight')
    protocol = mode.replace('hindsight', 'protocol')
    chosen = {x['episode_id']: x for x in primary if x['financing'] == mode}
    maxes = {x['episode_id']: x for x in primary if x['financing'] == protocol}
    unlev = {x['episode_id']: x for x in primary if x['financing'] == 'unleveraged'}
    episodes = list(csv.DictReader((ROOT / 'data/backtest/episodes/episodes_lt100k.csv').open()))
    entries = {x['episode_id']: x for x in csv.DictReader((ROOT / 'data/backtest/entries/entries_best_1000.csv').open())}
    state = get_index()
    profitable = [x for x in chosen.values() if x.get('net_profit_usds') is not None and x['net_profit_usds'] > 0]
    substantive = [x for x in chosen.values() if x['purchase_usds'] >= 1000 and
                   (x['discount_profit_after_curve_fee'] >= 1 or x['right_censored'])]

    fig, axes = plt.subplots(3, 1, figsize=(13, 9), sharex=True, layout='constrained')
    dates = [utc(e['start_utc']) for e in episodes]
    spans = [float(e['duration_until_sufficient_hours'] or e['observed_span_hours']) for e in episodes]
    axes[0].scatter(dates, spans, s=24, color=COLORS['blue'])
    axes[0].scatter(dates[-1:], spans[-1:], s=80, marker='>', color=COLORS['red'], label='Ongoing at cutoff')
    axes[0].set_ylabel('Episode duration (hours)')
    axes[0].set_title('All 107 periods below 100,000 USDS of primary withdrawal capacity')
    axes[0].legend(loc='upper left')
    for x in chosen.values():
        d = utc(x['entry_utc'])
        color = COLORS['red'] if x['right_censored'] else COLORS['blue']
        axes[1].scatter(d, x['purchase_usds'], color=color, marker='>' if x['right_censored'] else 'o', s=28)
        if x.get('net_profit_usds') is not None:
            axes[2].scatter(d, x['net_profit_usds'], color=COLORS['green'] if x['net_profit_usds'] > 0 else COLORS['red'], s=28)
    axes[1].set_yscale('log'); axes[1].set_ylabel('Optimal purchase (USDS, log)')
    axes[1].set_title('Highest 1,000-USDS percentage discount, then size for maximum dollar NAV uplift')
    axes[2].set_yscale('symlog', linthresh=1); axes[2].axhline(0, color='gray', linewidth=.7)
    axes[2].set_ylabel('Completed net P&L (USDS)')
    axes[2].set_title('Maximum replay-consistent financing; November has no completed P&L')
    for ax in axes:
        ax.grid(alpha=.18); ax.set_xlim(utc('2025-11-16T02:37:11+00:00'), utc('2026-11-16T02:37:11+00:00'))
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=1))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    fig.autofmt_xdate()
    savefig(fig, 'backtest_episodes_1y')

    fig, axes = plt.subplots(2, 1, figsize=(13, 10), layout='constrained')
    labels = [f"#{x['episode_number']} {utc(x['entry_utc']).strftime('%b %d %H:%M')}" + (' (open)' if x['right_censored'] else '') for x in substantive]
    yy = np.arange(len(substantive))
    positive = np.zeros(len(substantive)); negative = np.zeros(len(substantive))
    for field, label, color, sign in [
        ('gross_nav_gap_before_curve_fee', 'NAV gap before Curve fee', COLORS['blue'], 1),
        ('stusds_yield_usds', 'stUSDS NAV accrual', COLORS['green'], 1),
        ('curve_fee_usds_at_entry_nav', 'Curve fee', COLORS['gold'], -1),
        ('interest_cost_at_stablecoin_par', 'Loan interest', COLORS['red'], -1),
        ('stablecoin_basis_tolls_rounding_cost', 'Stablecoin conversion / basis', '#825aa1', -1),
        ('estimated_gas_cost_usds', 'Estimated gas', COLORS['gray'], -1)]:
        values = np.array([x[field] or 0 for x in substantive]) * sign
        left = np.where(values >= 0, positive, negative)
        axes[0].barh(yy, values, left=left, label=label, color=color)
        positive += np.maximum(values, 0); negative += np.minimum(values, 0)
    net = [x['unrealized_nav_mark_profit_usds'] if x['right_censored'] else x['net_profit_usds'] for x in substantive]
    axes[0].scatter(net, yy, marker='D', color='black', s=30, label='Net; open row is only NAV mark', zorder=4)
    axes[0].set_yticks(yy, labels); axes[0].axvline(0, color='black', linewidth=.7)
    axes[0].set_xlabel('USDS; fees are subtracted once')
    axes[0].set_title('Profit attribution: meaningful entry-uplift opportunities')
    axes[0].legend(fontsize=8, ncol=2, loc='lower right')
    xx = np.arange(len(substantive))
    axes[1].bar(xx-.18, [x['gross_purchase_to_equity_leverage'] for x in substantive], width=.36,
                label='Maximum consistent with replay', color=COLORS['green'])
    axes[1].bar(xx+.18, [maxes[x['episode_id']]['gross_purchase_to_equity_leverage'] for x in substantive], width=.36,
                label='Entry-time protocol/cash maximum', color=COLORS['blue'])
    for i,x in enumerate(substantive):
        if maxes[x['episode_id']]['status'] in ['external_flow_diverged', 'liquidatable_before_exit']:
            axes[1].annotate('path fails', (i+.18, maxes[x['episode_id']]['gross_purchase_to_equity_leverage']),
                              xytext=(0,4), textcoords='offset points', ha='center', fontsize=7, color=COLORS['red'])
    axes[1].set_xticks(xx, labels, rotation=35, ha='right'); axes[1].set_ylabel('Purchase / starting equity (×)')
    axes[1].set_title('Debt capacity is not constant; collateral is allocated once across markets')
    axes[1].legend(fontsize=9)
    for ax in axes: ax.grid(axis='x' if ax is axes[0] else 'y', alpha=.2)
    savefig(fig, 'backtest_profit_and_leverage')

    fig, axes = plt.subplots(2, 1, figsize=(13, 8), layout='constrained')
    focuses = [('lt100k_b24915112', 24914500, 24916100, 'April 19: enough capacity for the entire position'),
               ('lt100k_b26403326', 26402000, LAST, 'November: small openings do not permit the full exit')]
    for ax, (eid, lo, hi, title) in zip(axes, focuses):
        row = chosen[eid]
        # Preserve single-block reopenings; regular downsampling can erase the
        # exact liquidity events this figure is intended to explain.
        blocks = np.arange(lo, hi + 1)
        times = [datetime.fromtimestamp(state.at(int(b))['timestamp'], timezone.utc) for b in blocks]
        capacity = [state.number('cap', int(b))/1e18 for b in blocks]
        shares = int(entries[eid]['stusdsout_wei'])
        required = [shares*state.number('chi', int(b))//10**27/1e18 for b in blocks]
        ax.plot(times, capacity, label='Primary withdrawal capacity', color=COLORS['blue'], linewidth=1)
        ax.plot(times, required, label='Entire position at contemporaneous NAV', color=COLORS['red'])
        ax.axhline(100000, linestyle=':', color=COLORS['gray'], label='Episode threshold: 100,000')
        ax.axvline(utc(row['entry_utc']), linestyle='--', color=COLORS['green'], label='Best hindsight entry')
        if row['exit_utc']: ax.axvline(utc(row['exit_utc']), linestyle='--', color=COLORS['gold'], label='First full exit')
        ax.set_yscale('symlog', linthresh=100); ax.set_ylim(0, max(max(required)*3, max(capacity)*1.1))
        ax.set_title(title); ax.set_ylabel('USDS (symlog)'); ax.grid(alpha=.2)
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %d\n%H:%M UTC'))
        ax.legend(fontsize=8, loc='upper right', ncol=2)
    savefig(fig, 'backtest_redemption_windows')

    fig, axes = plt.subplots(1, 2, figsize=(13, 5), layout='constrained')
    for x in chosen.values():
        if x.get('net_profit_usds') is None or x['holding_seconds'] <= 0: continue
        color = COLORS['green'] if x['net_profit_usds'] > 0 else COLORS['red']
        axes[0].scatter(x['holding_seconds']/60, x['net_return_on_equity']*100,
                        s=max(15, min(180, 20+20*math.log10(max(x['purchase_usds'],1)))), color=color, alpha=.7)
        axes[1].scatter(x['net_return_on_equity']*100, x['simple_annualized_apr']*100, color=color, s=30)
    axes[0].set_xscale('log'); axes[0].set_yscale('symlog',linthresh=.1)
    axes[0].set_xlabel('Holding minutes (log)'); axes[0].set_ylabel('Modeled period return on equity (%, symlog)')
    axes[0].set_title('Period returns are the useful comparison')
    axes[1].set_yscale('symlog', linthresh=10); axes[1].set_xscale('symlog',linthresh=.1)
    axes[1].set_xlabel('Period return on equity (%, symlog)')
    axes[1].set_ylabel('Mechanical simple annualization (%)'); axes[1].set_title('Brief holds magnify annualized numbers')
    for ax in axes: ax.axhline(0,color='gray',linewidth=.7); ax.grid(alpha=.2)
    savefig(fig, 'backtest_returns_and_holding')

    headline_rows = []
    for eid in ['lt100k_b24911515','lt100k_b24915112','lt100k_b24915126','lt100k_b24915189','lt100k_b26396644','lt100k_b26403326']:
        x = chosen[eid]
        headline_rows.append([f"#{x['episode_number']} · {utc(x['entry_utc']).strftime('%Y-%m-%d %H:%M:%S')}",
            num(x['purchase_usds']), num(x['debt_proceeds_usds']), num(x['initial_equity_including_entry_gas']),
            num(x['gross_purchase_to_equity_leverage'],3)+'×', ('≥' if x['right_censored'] else '')+duration(x['holding_seconds']),
            'Open; no realized P&L' if x['right_censored'] else num(x['net_profit_usds']),
            pct(x['net_return_on_equity']), apy(x)])
    breakdown_rows = []
    for x in substantive:
        breakdown_rows.append([f"#{x['episode_number']}", num(x['gross_nav_gap_before_curve_fee']),
            num(x['curve_fee_usds_at_entry_nav']), num(x['discount_profit_after_curve_fee']), num(x['stusds_yield_usds']),
            num(x['interest_cost_at_stablecoin_par']), num(x['stablecoin_basis_tolls_rounding_cost']),
            num(x['estimated_gas_cost_usds']), ('Mark only: '+num(x['unrealized_nav_mark_profit_usds'])) if x['right_censored'] else num(x['net_profit_usds'])])
    all_rows = []
    for n,e in enumerate(episodes):
        eid=e['episode_id']; x=chosen.get(eid); en=entries[eid]
        if x:
            status = 'open / censored' if x['right_censored'] else 'immediate' if x['immediate_redemption'] else 'closed'
            if x.get('net_profit_usds') is not None and x['net_profit_usds'] <= 0: status += '; net loss'
            all_rows.append([str(n+1), utc(e['start_utc']).strftime('%Y-%m-%d %H:%M'),
                f"{float(e['duration_until_sufficient_hours'] or e['observed_span_hours']):.3f}" + ('+' if e['right_censored']=='True' else ''),
                utc(x['entry_utc']).strftime('%m-%d %H:%M:%S'), num(x['purchase_usds']), num(x['gross_purchase_to_equity_leverage'],3),
                ('≥' if x['right_censored'] else '')+duration(x['holding_seconds']),num(x['net_profit_usds']),pct(x['net_return_on_equity']),apy(x),status])
        else:
            reason = 'covered pools not deployed' if en['validity']=='no_identified_curve_pool_deployed_during_episode' else 'no positive uplift at selected 1k peak'
            all_rows.append([str(n+1),utc(e['start_utc']).strftime('%Y-%m-%d %H:%M'),
                f"{float(e['duration_until_sufficient_hours'] or e['observed_span_hours']):.3f}", '—','—','—','—','—','—','—',reason])
    sensitivity = []
    for objective,label in [('1','Largest 1-USDS discount'),('1000','Largest 1,000-USDS discount'),('dollar','Largest dollar NAV uplift')]:
        rs = [x for x in rows if x['objective']==objective and x['financing']==mode]
        sensitivity.append([label,len(rs),sum(x['immediate_redemption'] for x in rs),
            sum(x.get('net_profit_usds') is not None and x['net_profit_usds']>0 for x in rs),
            sum(x.get('net_profit_usds') is not None and x['net_profit_usds']>100 for x in rs),
            sum(x['right_censored'] for x in rs)])
    failures = [x for x in maxes.values() if x['status'] in ['external_flow_diverged','liquidatable_before_exit']]
    failure_rows = [[f"#{x['episode_number']}", num(x['debt_proceeds_usds']),num(x['gross_purchase_to_equity_leverage'],3),
                    x['first_external_flow_divergence_block'] or '—',x['first_liquidatable_block'] or '—',
                    num(chosen[x['episode_id']]['debt_proceeds_usds'])] for x in failures]
    nov=chosen['lt100k_b26403326']; april=chosen['lt100k_b24915112']
    financing_comparison = []
    for eid in ['lt100k_b24915112','lt100k_b24915126','lt100k_b26403326']:
        x=chosen[eid]; plain=unlev[eid]
        financing_comparison.append([f"#{x['episode_number']}", num(plain['net_profit_usds']),
            pct(plain['net_return_on_equity']), num(x['net_profit_usds']), pct(x['net_return_on_equity']),
            x['loan_assets']])
    body = f'''# stUSDS episode backtest: maximum hindsight discount, sizing and financing

**Window:** 16 November 2025 02:37:11–16 November 2026 02:37:11 UTC. **Cutoff:** Ethereum block 26,424,638. All strategy purchases are **stUSDS**. This report extends the [complete decision memo](../REPORT.md).

## What the backtest says

**This history does not support a frequently repeatable, million-dollar discount strategy.** The complete block scan finds **107 periods below 100,000 USDS of withdrawal capacity**, containing **100 strict-zero intervals**. Only **three** periods offer more than 100 USDS of entry NAV uplift after Curve fees: two overlapping April 19 entries and the unfinished November episode. Nineteen periods predate both covered Curve pools. Many remaining percentage discounts occur in tiny pools and disappear economically after gas.

The main table uses the **largest discount on a 1,000-USDS quote**, then optimizes the **total purchase size** at that historical state. Financing maximizes purchase-to-equity leverage including estimated entry gas across the verified Morpho market combinations, subject to consistency with observed external flows and no liquidation at any checked block. This is a hindsight constraint. The separate entry-time protocol maximum is also reported, including where its replay breaks.

For the largest completed April entry, the purchase was **{num(april['purchase_usds'])} USDS**. The selected financing supplied **{num(april['debt_proceeds_usds'])} USDS**, requiring **{num(april['initial_equity_including_entry_gas'])}** of initial equity including entry gas. Exit became possible after **{duration(april['holding_seconds'])}**. Modeled net profit is **{num(april['net_profit_usds'])} USDS**, or **{pct(april['net_return_on_equity'])}** on equity. Its very large mechanical APY is not a repeatable annual return.

The November 14 peak supported a **667,430.55-USDS** purchase with **4,294.05 USDS** of entry NAV uplift after Curve fees. The small-quote discount reached **3.926%**; at the optimized size the average discount was only **0.6393%**. **There is no qualifying full-position redemption exit by the cutoff, so there is no realized profit or realized APY for this trade.** The original hourly chart missed the brief intrahour peak. The peak existed for one recorded block state; next-block execution at that price is not established.

![Full-year episode outcomes](../figures/backtest_episodes_1y.png)

## Main results and holding periods

All amounts below are stablecoin units near USD par. “Debt proceeds” includes measured conversion into USDS. Equity starts and ends in USDC through the historical PSM route; the route's measured tolls are zero at the tested execution blocks. Purchase size is the **entire acquisition across the loop**, not equity multiplied again by leverage. Leverage is purchase cost divided by starting equity including gas.

{table(['Entry UTC / episode','Purchase USDS','Debt proceeds USDS','Initial equity','Leverage','Holding period','Net profit USDS','Period ROE','Mechanical compounded APY'],headline_rows)}

These are **independent counterfactuals**. In particular, the two April 19 positions overlap and both first become fully redeemable at **17:50:59 UTC**. Their profits cannot be added to represent sequential reuse of the same capital, pool inventory or redemption capacity. No portfolio total is reported.

At a fixed optimized gross purchase, leverage changes funding rather than multiplying the available discount. In the two large completed trades, financing reduces absolute net profit while increasing return on the smaller equity contribution:

{table(['Episode','Unleveraged net USDS','Unleveraged ROE','Financed net USDS','Financed ROE','Borrow assets'],financing_comparison)}

Repeated USDC in the asset list denotes two distinct Morpho markets, including a tiny second cash pool; it does not reuse collateral. That extra market is selected only when its contribution exceeds its estimated entry-gas cost.

![Full-position redemption windows](../figures/backtest_redemption_windows.png)

## Profit attribution after fees

The Curve fee is valued in USDS at entry NAV. The price gap before that fee minus the fee equals entry discount profit. stUSDS yield is the exact change in the share position's contract NAV. Loan interest is accrued by replaying the deployed integer interest model after adding the hypothetical loan. Stablecoin conversion includes sized on-chain quotes, PSM tolls, basis and rounding; a negative value is a conversion benefit. Gas uses actual block fee data and historical ETH/USDS oracle marks, with estimated gas units calibrated where possible to actual transaction receipts.

{table(['Episode','NAV gap before Curve fee','Curve fee','Discount profit after fee','stUSDS yield','Loan interest','Conversion / basis cost','Estimated gas','Net profit USDS'],breakdown_rows)}

The November row is a **nonredeemable NAV mark**, including a modeled exit cost for comparability; it is not cash profit and does not receive an APY. This mark assumes NAV realization and is not an executable DEX exit valuation.

![Profit attribution and leverage limits](../figures/backtest_profit_and_leverage.png)

The accounting identity is:

```text
net profit = (entry NAV value − purchase cost)
           + (exit NAV value − entry NAV value)
           − loan interest − conversion/basis costs − gas

initial equity = purchase cost − converted loan proceeds + entry costs
period return  = net profit / initial equity
simple APR     = period return × 365 days / holding time
compounded APY = (1 + period return)^(365 days / holding time) − 1
```

Curve fees are already in the purchase output and are not deducted twice. An immediate same-state redemption has **zero holding time**, so its APY is undefined. A 12-second positive return can produce astronomical annualization; negative returns can round to −100% APY. Those mathematical results do not imply an investment can be repeated at that frequency. Use the dollar profit and actual period return first.

![Holding periods and annualization](../figures/backtest_returns_and_holding.png)

## Maximum leverage versus a viable replay

The verified active stUSDS markets share an **86% liquidation LTV**, but available cash, loan-token oracle marks and rounding determine actual debt. The ideal NAV-based 1/(1−0.86) ≈ 7.14× ratio is not a guaranteed borrowing amount. A discounted purchase can make cost-based leverage slightly higher; gas and cash limits can make it much lower.

The cross-market allocator pledges each stUSDS share **once** and may split the position among USDS, USDC and USDT markets. Within a chosen market subset it maximizes converted initial loan proceeds. The final selection compares **every funded-market subset, every individual market and an unleveraged purchase**, then chooses the smallest initial equity **including estimated entry gas**. Thus adding a dust loan that costs more gas than it funds cannot improve the headline leverage. Full-market maximum-borrowing results remain separately available as benchmarks. Selection maximizes leverage rather than final profit or the lowest borrow rate.

Every allocation leg is replayed. If all market caps fit, that subset's allocation bound is direct; otherwise this run uses ordered marginal allocation on a sampled requirement curve followed by integer feasibility repair. SciPy/SLSQP is an optional implementation path and was not used for these results. The large April and November hindsight allocations fit all the relevant per-market caps. Collateral-constrained continuous allocations are numerical optima, not certified global maxima; exhaustive subset enumeration does not remove that within-subset qualification. [Financing method](backtest_financing_method.md) · [Allocation implementation](../scripts/backtest_portfolio.py)

{table(['Episode','Entry-time max debt proceeds','Entry-time leverage','First external-flow divergence block','First liquidatable block','Replay-consistent debt proceeds'],failure_rows) if failure_rows else 'No entry-time maximum broke the checked path in this result set.'}

An **external-flow divergence** means a later historical withdrawal or borrow cannot execute unchanged after our loan consumes cash. It does **not** mean our borrower is automatically liquidated or required to repay. After that point, the actual later utilization and interest path would differ, so the study does not invent a realized debt balance or APY. A **liquidation breach** is separately recorded when hypothetical debt exceeds the contemporaneous oracle-based limit. The smaller “replay-consistent” amount is the hindsight maximum compatible with these assumptions, not a prospective safety guarantee.

Borrowing costs are not copied from the original posted APR: the hypothetical loan changes utilization immediately and changes subsequent adaptive rates. The passive, unchanged-rate benchmark remains in the raw financing records. Every-block health checks use the exact stUSDS NAV and event-complete Chainlink answer history; intrablock liquidation races and other borrowers' behavioral changes are outside scope.

## How entries, exits and zero-balance periods are defined

Every one of the year's **2,615,833 block end states** was inspected for global withdrawal capacity, maximum redeemable shares and NAV. The 107 under-100k episodes are split whenever capacity returns to 100k, even briefly; the 100 strict-zero intervals and 39 descriptive clusters separated by at least one hour are exported separately. This avoids mistaking a short reopening for recovery of large-size liquidity. [Episode method and all-block evidence](backtest_episode_method.md)

Within each under-100k period, both identified Curve pools are examined at every deployed block state: **110,104 states**, with **434,394 successful benchmark quotes** exactly checked against the deployed contract. The initial 69 zero-reserve blocks of the secondary pool are recorded as unquotable. Each optimized selected size is separately verified by historical `get_dy`. Pool fees, stored rate multipliers and the exact mint cost of the secondary pool's sUSDS counterasset are included. The strategy asset remains stUSDS. [Entry method](backtest_entry_method.md)

Exit is the first observed state in which **all acquired shares** can be redeemed, not merely the first positive balance or the first 100k reopening. An actual read-only `redeem()` simulation confirms each eligible exit using an ephemeral holder balance. If entry already has enough capacity for the smaller optimized trade, it is an **immediate opportunity**, not a lockup trade. Both same-state and next-state exit conventions are retained in the raw exit files. The headline uses same-state eligibility where it exists and does not manufacture a holding-period APY.

The below-100k threshold is a discovery rule, not an economic requirement. A 3,000-USDS trade may be redeemable during a below-100k episode, while a million-USDS trade may remain stuck after it ends. The full-position exit rule resolves that mismatch. [Strict-zero manifest](../data/backtest/episodes/episodes_zero.csv) · [Under-100k manifest](../data/backtest/episodes/episodes_lt100k.csv)

## Sensitivity to the definition of “largest discount”

{table(['Entry objective','Positive fee-net entry candidates','Immediate redemption candidates','Positive net completed results','Net completed profit >100 USDS','Still open'],sensitivity)}

The literal 1-USDS percentage peak often selects a sub-dollar pool trade. The 1,000-USDS benchmark avoids much of that effect; the dollar objective instead searches for the greatest total NAV uplift. All three are fully exported. The user-specified sizing objective maximizes **entry NAV uplift**, not net profit after interest and gas; a different size/time optimized for final profit is a different hindsight experiment. The results therefore do not claim a universal maximum attainable profit across every venue, portfolio, gas strategy or execution ordering.

## Complete episode table

The table includes every one of the 107 periods. “No positive uplift” refers to the state and venue selected by the 1,000-USDS objective; the other objective files can still identify a tiny opportunity. Blank APY means unavailable, no qualifying trade, or zero duration. Net losses are retained rather than relabeled as profitable trades. All times are UTC.

{table(['#','Episode start UTC','Below-100k hours','Entry UTC','Purchase USDS','Leverage ×','Hold','Net USDS','Period ROE','Mechanical APY','Status'],all_rows)}

## Execution evidence and limits

The study uses historical contract state and executable quote functions, with a hypothetical purchase and financing overlay. It does not assert that these hypothetical transactions occurred. The historical block is known only after publication; a trader must compete for inclusion in a later block, and MEV can consume the edge. No allowance, signed transaction or fund transfer has been submitted.

Morpho's callback ordering supports a collateral-supply callback that borrows, combines the loan with prefunded equity and buys the shares before the final collateral pull. On exit, a repay callback can release the collateral and redeem it before repayment tokens are pulled. That contract-supported path does not inherently require a fee-bearing third-party flash loan. Four complete historical single-market entry probes passed against actual Morpho, Curve and PSM contracts, with only temporary helper code and prefunded helper equity supplied. The April exit route passes at the first eligible block and fails one block earlier. The exit probe tests plumbing with a temporary same-state loan and quarantined proceeds; the intervening counterfactual debt history is validated by the separate integer replay. It does not constitute an EVM replay of every historical cross-market portfolio. [Official Morpho contract reference](https://docs.morpho.org/developers/contracts/blue/) · [Execution-scope audit and probes](backtest_execution_scope.md)

The execution probe caught a one-atomic-unit discrepancy in legacy Curve 3pool: its quote can exceed actual exchange output by one USDC/USDT unit. Both entry conversion and exact-output repayment now include that verified rounding margin. This is a micro-unit adjustment, not a discretionary slippage allowance; subsequent-block price changes remain outside the assumed fill.

**Gas units are estimated, not asserted as exact for each hypothetical bundle.** Actual receipt calibration, actual entry/exit block gas prices and oracle conversions are retained. The unoptimized callback probes use about 610k execution gas for USDC entries and 776k for the USDT entry, before transaction intrinsic gas. The final budgets are 650k for a leveraged entry plus 175k when it includes USDT conversion; additional markets add 150k entry/130k exit units each. Plain redemption adds a 100k-unit USDS-to-USDC wrapper allowance to its no-USDT receipt median; USDT exits add 100k. Secondary-pool entry adds 65k. Failed transactions, MEV bribes, deployment and one-time authorization costs are not included. Every completed row includes half-gas and double-gas sensitivities. Such costs can erase the very small opportunities. [Receipt calibration and its sample limitations](backtest_gas_calibration.md)

Historical lending coverage is complete for the scanned Ethereum Morpho deployment's stUSDS market creations. The broader current protocol/chain search found no additional usable venue, but current negative registry results cannot prove that no unindexed historical wrapper ever offered more leverage. Historical RFQs and expired limit orders are not reconstructed. Entries select one of the two studied Curve pools; simultaneous optimization across every venue is outside scope. [Broader lending coverage](lending_crosschain.md)

## Files and reproduction

- [Main result CSV](../data/backtest/results/episodes_best_1000.csv), including unleveraged, single-market and cross-market variants.
- [Literal 1-USDS objective results](../data/backtest/results/episodes_best_1.csv) and [maximum-dollar objective results](../data/backtest/results/episodes_best_dollar.csv).
- [All scenario JSON](../data/backtest/results/all_scenarios.json), [summary](../data/backtest/results/summary.json) and [validation](../data/backtest/results/validation.json).
- Per-case records under `data/backtest/results/cases/` contain exact inputs, financing legs, conversion quotes, gas assumptions, PSM states and exit-proof links. Financing files preserve raw integer amounts; avoid importing wei columns as floating point.
- [Gas calibration](../data/backtest/costs/gas_calibration.json), [entry validation](../data/backtest/entries/validation.json) and [financing validation](../data/backtest/financing/validation.json).

```bash
.venv/bin/python scripts/backtest_episodes.py --index-only
.venv/bin/python scripts/backtest_entries.py --workers 4
.venv/bin/python scripts/backtest_episodes.py --entry-exits-only
.venv/bin/python scripts/backtest_gas_calibration.py
.venv/bin/python scripts/backtest_results.py --portfolio
.venv/bin/python scripts/backtest_report.py
.venv/bin/python scripts/validate_backtest.py
```

All figure PNGs have matching standalone SVGs in `figures/`. The fixed cutoff keeps every component comparable; later current-market updates elsewhere in the repository are explicitly timestamped.
'''
    (ROOT / 'reports/episode_backtest.md').write_text(body)
    print('Rendered reports/episode_backtest.md and four PNG/SVG figures')


if __name__ == '__main__':
    render()
