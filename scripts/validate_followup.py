"""Validate fine-size quotes, independent route allocations and episode extension."""
import csv
import json
import math
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc

DEST = ROOT / 'data/followups/2026-11-16-sizing'
WAD = 10**18
USDS = '0xdc035d45d973e3ec169d2276ddab16f1e407384f'
STUSDS = '0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
checks = []


def check(name, value):
    if not value:
        raise AssertionError(name)
    checks.append(name)


def read_csv(name):
    with (DEST / name).open() as stream:
        return list(csv.DictReader(stream))


def main():
    rpc = ResearchRpc()
    rpc.verify_chain()
    for label in ['original', 'refreshed']:
        evidence = json.loads((DEST / f'curve_raw_{label}.json').read_text())
        snap = evidence['snapshot']
        block = rpc.req('eth_getBlockByNumber', [hex(snap['block']), False])
        check(f'{label}: pinned block hash and timestamp',
              block['hash'] == snap['block_hash'] and int(block['timestamp'], 16) == snap['timestamp'])
        nav = int(evidence['nav_wei'])
        quotes = {int(q['input_usds_wei']): int(q['output_stusds_wei']) for q in evidence['quotes']}
        ladder = read_csv(f'curve_ladder_{label}.csv')
        valid = True
        for row in ladder:
            amount = int(Decimal(row['input_usds']) * WAD)
            value = quotes[amount] * nav // WAD
            valid &= math.isclose(float(row['stusds_out']), quotes[amount] / WAD, abs_tol=1e-9)
            valid &= math.isclose(float(row['nav_uplift_usds']), (value - amount) / WAD, abs_tol=1e-8)
            valid &= math.isclose(float(row['average_discount_pct']), (1 - amount / value) * 100, abs_tol=1e-11)
        check(f'{label}: all 29 size quotes reconcile to integer raw outputs and NAV', valid and len(ladder) == 29)
        best = json.loads((DEST / f'curve_optimum_{label}.json').read_text())
        observed_max = max((shares * nav // WAD - amount) / WAD for amount, shares in quotes.items())
        check(f'{label}: refined maximum agrees with every retained sampled quote within 0.0001 USDS',
              abs(best['max_nav_uplift_usds'] - observed_max) < 0.0001)
        check(f'{label}: 90/95/99 percent thresholds increase with capital and reconcile to target uplift',
              all(math.isclose(t['nav_uplift_usds'], t['fraction_of_maximum_uplift'] * best['max_nav_uplift_usds'], abs_tol=1e-5)
                  for t in best['capital_efficiency_thresholds'])
              and all(a['minimum_input_usds'] < b['minimum_input_usds']
                      for a, b in zip(best['capital_efficiency_thresholds'], best['capital_efficiency_thresholds'][1:])))
    base = json.loads((ROOT / 'data/snapshot.json').read_text())
    snap = json.loads((DEST / 'snapshot.json').read_text())
    extension = read_csv('withdrawal_capacity_extension.csv')
    check('Every block between original and refreshed snapshots was checked',
          [int(row['block']) for row in extension] == list(range(base['block'] + 1, snap['block'] + 1)))
    check('Both size shortage episodes continue: every extension capacity is exactly zero',
          bool(extension) and all(int(row['withdrawable_wei']) == 0 for row in extension))
    gates = json.loads((DEST / 'redemption_gates.json').read_text())
    state = gates['stusds']
    check('Redemption gate equals assets less accrued debt and auction original principal, floored at zero',
          abs(state['withdrawable_usds'] - max(state['total_assets_usds'] - state['debt_usds'] - state['auction_due_usds'], 0)) < 1e-5)
    check('PSM has USDC and zero conversion fees while stUSDS gate is zero',
          gates['psm_usdc'] > 2e9 and gates['psm_tin'] == gates['psm_tout'] == state['withdrawable_usds'] == 0)
    rows = read_csv('kyber_size_ladder.csv')
    valid = True
    for row in rows:
        amount = int(row['input_usdc'])
        evidence = json.loads((DEST / f'kyber_buy_{amount}.json').read_text())
        route = evidence['response']['data']['routeSummary']
        allocations = {'curve': 0, 'mint': 0, 'other': 0}
        for leg in route['route']:
            for hop in leg:
                if hop.get('tokenIn', '').lower() == USDS and hop.get('tokenOut', '').lower() == STUSDS:
                    kind = {'erc4626': 'mint', 'curve-stable-ng': 'curve'}.get(hop['exchange'], 'other')
                    allocations[kind] += int(hop['swapAmount'])
        valid &= int(route['amountIn']) == amount * 10**6
        valid &= sum(allocations.values()) == amount * WAD
        valid &= math.isclose(float(row['mint_pct']), allocations['mint'] / (amount * WAD) * 100, abs_tol=1e-10)
        valid &= all(math.isclose(float(row[f'{key}_usds']), value / WAD, abs_tol=1e-8) for key, value in allocations.items())
    check('All ten aggregator allocations exhaust exact input and reproduce direct-mint percentages', valid and len(rows) == 10)
    result = dict(status='passed', checked_at_utc=datetime.now(timezone.utc).isoformat(),
                  check_count=len(checks), checks=checks,
                  limitations='Checks concern historical read-only quotes, recorded API routes and accounting; no trade bundle was simulated.')
    (DEST / 'validation.json').write_text(json.dumps(result, indent=2) + '\n')
    print(f'{len(checks)} follow-up validation checks passed')


if __name__ == '__main__':
    main()
