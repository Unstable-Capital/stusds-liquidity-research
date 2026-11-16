"""Separate Curve invariant pricing, dynamic output fees and NAV discounts.

Integer calculations follow the retained Curve StableSwap-NG source, with every
calculated net output checked against the deployed get_dy at the same block.
No balances or contract state are overridden and no transactions are submitted.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import POOL, STUSDS

WAD = 10**18
FEE_DENOMINATOR = 10**10
A_PRECISION = 100
SIZES = [1, 1000, 10000, 50000, 100000, 200000, 250000, 286000, 500000, 1000000]


def invariant(xp, amp):
    n = len(xp)
    total = sum(xp)
    d = total
    ann = amp * n
    for _ in range(255):
        product = d
        for balance in xp:
            product = product * d // balance
        product //= n**n
        old = d
        d = (ann * total // A_PRECISION + product * n) * d // (
            (ann - A_PRECISION) * d // A_PRECISION + (n + 1) * product)
        if abs(d - old) <= 1:
            return d
    raise RuntimeError('Invariant failed to converge')


def solve_y(i, j, x, xp, amp, d):
    n = len(xp)
    ann = amp * n
    c = d
    subtotal = 0
    for index, balance in enumerate(xp):
        if index == j:
            continue
        value = x if index == i else balance
        subtotal += value
        c = c * d // (value * n)
    c = c * d * A_PRECISION // (ann * n)
    b = subtotal + d * A_PRECISION // ann
    y = d
    for _ in range(255):
        old = y
        y = (y * y + c) // (2 * y + b - d)
        if abs(y - old) <= 1:
            return y
    raise RuntimeError('Output balance failed to converge')


def dynamic_fee(x, y, fee, multiplier):
    if multiplier <= FEE_DENOMINATOR:
        return fee
    return multiplier * fee // (
        (multiplier - FEE_DENOMINATOR) * 4 * x * y // (x + y)**2 + FEE_DENOMINATOR)


def quote(i, j, dx, rates, balances, amp, fee, multiplier):
    xp = [rate * balance // WAD for rate, balance in zip(rates, balances)]
    x = xp[i] + dx * rates[i] // WAD
    y = solve_y(i, j, x, xp, amp, invariant(xp, amp))
    gross = xp[j] - y - 1
    charged_rate = dynamic_fee((xp[i] + x) // 2, (xp[j] + y) // 2, fee, multiplier)
    fee_xp = gross * charged_rate // FEE_DENOMINATOR
    return dict(output_before_fee=gross * WAD // rates[j],
                output_after_fee=(gross - fee_xp) * WAD // rates[j],
                dynamic_fee_raw=charged_rate)


def main():
    rpc = ResearchRpc()
    rpc.verify_chain()
    snapshots = [('original', json.loads((ROOT / 'data/snapshot.json').read_text())),
                 ('refreshed', json.loads((ROOT / 'data/followups/2026-11-16-sizing/snapshot.json').read_text()))]
    rows = []
    evidence = []
    for label, snap in snapshots:
        block = snap['block']
        spec = [('rates', POOL, 'stored_rates()', [], ['uint256[]']),
                ('balances', POOL, 'get_balances()', [], ['uint256[]']),
                ('amp_precise', POOL, 'A_precise()', [], ['uint256']),
                ('base_fee', POOL, 'fee()', [], ['uint256']),
                ('multiplier', POOL, 'offpeg_fee_multiplier()', [], ['uint256']),
                ('dynamic_buy', POOL, 'dynamic_fee(int128,int128)', [0, 1], ['uint256']),
                ('dynamic_sell', POOL, 'dynamic_fee(int128,int128)', [1, 0], ['uint256']),
                ('admin_fee', POOL, 'admin_fee()', [], ['uint256']),
                ('nav', STUSDS, 'convertToAssets(uint256)', [WAD], ['uint256'])]
        vals = rpc.call_many([(a, s, p, o) for _, a, s, p, o in spec], block=block)
        if any(v is None for v in vals):
            raise RuntimeError('Missing Curve fee state')
        state = dict(zip([s[0] for s in spec], vals))
        xp = [x * y // WAD for x, y in zip(state['rates'], state['balances'])]
        assert dynamic_fee(*xp, state['base_fee'], state['multiplier']) == state['dynamic_buy'] == state['dynamic_sell']
        calls = []
        metadata = []
        for size in SIZES:
            for side, i, j in [('buy', 0, 1), ('sell', 1, 0)]:
                dx = size * WAD if side == 'buy' else size * WAD * WAD // state['nav']
                calls.append((POOL, 'get_dy(int128,int128,uint256)', [i, j, dx], ['uint256']))
                metadata.append((size, side, i, j, dx))
        outputs = rpc.call_many(calls, block=block)
        saved_quotes = []
        for (size, side, i, j, dx), onchain in zip(metadata, outputs):
            result = quote(i, j, dx, state['rates'], state['balances'], state['amp_precise'], state['base_fee'], state['multiplier'])
            assert onchain == result['output_after_fee'], (label, size, side, onchain, result)
            before, after = result['output_before_fee'], result['output_after_fee']
            if side == 'buy':
                no_fee_discount = 1 - dx * WAD / (before * state['nav'])
                discount = 1 - dx * WAD / (after * state['nav'])
                fee_value = (before - after) * state['nav'] / WAD**2
            else:
                no_fee_discount = 1 - before * WAD / (dx * state['nav'])
                discount = 1 - after * WAD / (dx * state['nav'])
                fee_value = (before - after) / WAD
            rows.append(dict(snapshot=label, block=block, as_of_utc=snap['as_of_utc'], side=side,
                             notional_usds=size, input_tokens=dx / WAD, output_tokens=after / WAD,
                             output_without_fee_tokens=before / WAD,
                             effective_fee_pct=result['dynamic_fee_raw'] / FEE_DENOMINATOR * 100,
                             fee_value_at_nav_usds=fee_value, discount_before_fee_pct=no_fee_discount * 100,
                             discount_after_fee_pct=discount * 100, exact_get_dy_match=True))
            saved_quotes.append(dict(side=side, notional_usds=size, input_raw=str(dx),
                                     onchain_output_raw=str(onchain), calculation={k: str(v) for k, v in result.items()}))
        evidence.append(dict(snapshot=snap, state=state, quotes=saved_quotes))
    (ROOT / 'data/raw/curve_fee_analysis.json').write_text(json.dumps(evidence, indent=2) + '\n')
    with (ROOT / 'data/processed/curve_fee_analysis.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    current = evidence[-1]['state']
    summary = dict(snapshot=snap, base_fee_pct=current['base_fee'] / 1e8,
                   current_marginal_fee_pct=current['dynamic_buy'] / 1e8,
                   maximum_fee_under_current_configuration_pct=current['base_fee'] * current['multiplier'] / 1e18,
                   admin_share_of_charged_fee_pct=current['admin_fee'] / 1e8,
                   exact_quote_matches=len(rows),
                   sources=['https://docs.curve.finance/developer/amm/stableswap-ng/utility-contracts/views/',
                            'https://docs.curve.finance/developer/integration/stableswap-ng/',
                            'data/raw/dex_CurveStableSwapNG.vy'])
    (ROOT / 'data/processed/curve_fee_summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 1, figsize=(10, 8), sharex=True, layout='constrained')
    for side, color in [('buy', '#176b87'), ('sell', '#dc602e')]:
        data = [r for r in rows if r['snapshot'] == 'refreshed' and r['side'] == side]
        axes[0].semilogx([r['notional_usds'] for r in data], [r['effective_fee_pct'] for r in data], '-o', label=side.title(), color=color)
        data = [r for r in data if r['notional_usds'] <= 100000]
        axes[1].semilogx([r['notional_usds'] for r in data], [r['discount_after_fee_pct'] for r in data], '-o', label=side.title() + ', after fee', color=color)
        axes[1].semilogx([r['notional_usds'] for r in data], [r['discount_before_fee_pct'] for r in data], '--', label=side.title() + ', before fee', color=color)
    axes[0].axhline(current['base_fee'] / 1e8, color='grey', linestyle=':', label='Base fee')
    axes[0].set_ylabel('Fee deducted from gross output (%)')
    axes[1].set_ylabel('Discount to stUSDS NAV (%)')
    axes[1].set_xlabel('Independent trade size (USDS input for buys; NAV notional for sells)')
    for ax in axes:
        ax.legend(fontsize=8)
        ax.grid(alpha=.2)
    fig.suptitle('Curve: dynamic fees versus the buy/sell discount gap', fontweight='bold')
    fig.savefig(ROOT / 'figures/curve_fee_analysis.png', dpi=180)
    fig.savefig(ROOT / 'figures/curve_fee_analysis.svg')
    print(json.dumps(summary, indent=2))
    for row in rows:
        if row['snapshot'] == 'refreshed':
            print(row['side'], row['notional_usds'], row['effective_fee_pct'], row['discount_before_fee_pct'], row['discount_after_fee_pct'])


if __name__ == '__main__':
    main()
