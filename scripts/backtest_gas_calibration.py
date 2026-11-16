#!/usr/bin/env python3
"""Calibrate four historical transaction gas categories from actual receipts.

Receipt patterns are proxies for strategy legs, not simulated callback bundles.
All reads use the local Ethereum archive; no transactions are submitted.
"""
import argparse
import csv
import gzip
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.dex_collect import POOL, SMALL_POOL, STUSDS

DEST = ROOT / 'data/backtest/costs'
MORPHO = '0xbbbbbbbbbb9cc5e90e3b3af64bdaf62c37eeffcb'
SUSDS = '0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'
PSM = '0xf6e72db5454dd049d0788e411b06cfaf16853042'
USDT = '0xdac17f958d2ee523a2206206994597c13d831ec7'
FIRST, LAST = 23808806, 26424638
SIGS = {
    'buy_or_sell': 'TokenExchange(address,int128,uint256,int128,uint256)',
    'stusds_withdraw': 'Withdraw(address,address,address,uint256,uint256)',
    'deposit': 'Deposit(address,address,uint256,uint256)',
    'borrow': 'Borrow(bytes32,address,address,address,uint256,uint256)',
    'repay': 'Repay(bytes32,address,address,uint256,uint256)',
    'supply_collateral': 'SupplyCollateral(bytes32,address,address,uint256)',
    'withdraw_collateral': 'WithdrawCollateral(bytes32,address,address,address,uint256)',
}
TOPICS = {k: '0x' + keccak(text=v).hex() for k, v in SIGS.items()}
REVERSE = {v: k for k, v in TOPICS.items()}
DEFAULTS = {'unleveraged_entry': 250000, 'unleveraged_exit': 150000,
            'leveraged_entry': 650000, 'leveraged_exit': 350000}


def load_gzip(path):
    with gzip.open(path, 'rt') as handle:
        return json.load(handle)


def write_gzip(path, value):
    with gzip.open(path, 'wt') as handle:
        json.dump(value, handle, separators=(',', ':'))


def log_int(value):
    return int(value, 16) if isinstance(value, str) and value.startswith('0x') else int(value)


def event_groups(logs):
    groups = defaultdict(lambda: defaultdict(set))
    for log in logs:
        if log['address'].lower() != MORPHO:
            continue
        name = REVERSE.get(log['topics'][0])
        if name not in ['borrow', 'repay', 'supply_collateral', 'withdraw_collateral']:
            continue
        assert len(log['topics']) == 4
        # The Morpho event's id and onBehalf are indexed; caller may differ
        # between wrapper/callback steps, so do not require identical caller.
        groups[log['transactionHash']][name].add((log['topics'][1], log['topics'][3]))
    return groups


def buy_logs(logs):
    result = defaultdict(list)
    for log in logs:
        if log['address'].lower() not in [POOL, SMALL_POOL] or log['topics'][0] != TOPICS['buy_or_sell']:
            continue
        i, amount_in, j, amount_out = decode(['int128', 'uint256', 'int128', 'uint256'], bytes.fromhex(log['data'][2:]))
        if i == 0 and j == 1 and amount_in and amount_out:
            result[log['transactionHash']].append(log)
    return result


def collect_curve(rpc):
    path = DEST / 'gas_calibration_curve_logs.json.gz'
    if path.exists():
        return load_gzip(path)['logs']
    # The existing30-day event archive is explicitly permitted for the plain
    # entry category. Annual leveraged buys are discovered receipt-first from
    # every Borrow+SupplyCollateral pair, so they do not inherit this window.
    cached = json.loads((ROOT / 'data/raw/dex_swap_logs.json').read_text())
    logs = cached['logs']
    write_gzip(path, {'filters': [cached['filter']], 'logs': logs,
                      'scope': 'existing30day_main_Curve_pool_event_archive_for_unleveraged_entry',
                      'annual_query_attempt': {'from_block': FIRST, 'to_block': LAST,
                                               'addresses': [POOL, SMALL_POOL],
                                               'outcome': 'broad200kblock_batches_hit120second_ReadTimeout'},
                      'leveraged_entry_source': 'annual_Morpho_pair_candidates_then_actual_receipt_buys_in_either_pool'})
    return logs


def quantile(values, fraction):
    if not values:
        return None
    a = sorted(values)
    where = (len(a) - 1) * fraction
    lo = int(where)
    hi = min(lo + 1, len(a)-1)
    return a[lo] + (a[hi] - a[lo]) * (where - lo)


def metrics(rows):
    values = [r['gas_used'] for r in rows]
    return {'sample_count': len(values), 'median_gas_used': statistics.median(values) if values else None,
            'mean_gas_used': statistics.mean(values) if values else None,
            'p10_gas_used': quantile(values, .1), 'p25_gas_used': quantile(values, .25),
            'p75_gas_used': quantile(values, .75), 'p90_gas_used': quantile(values, .9),
            'min_gas_used': min(values) if values else None, 'max_gas_used': max(values) if values else None}


def ordered_sample(items, n):
    if len(items) <= n:
        return items
    return [items[round(i * (len(items)-1) / (n-1))] for i in range(n)]


def receipt_features(receipt):
    logs = receipt['logs']
    group = event_groups(logs).get(receipt['transactionHash'], {})
    buys = buy_logs(logs).get(receipt['transactionHash'], [])
    withdrawals = [x for x in logs if x['address'].lower() == STUSDS and x['topics'][0] == TOPICS['stusds_withdraw']]
    main = any(x['address'].lower() == POOL for x in buys)
    secondary = any(x['address'].lower() == SMALL_POOL for x in buys)
    same_entry = bool(group.get('borrow', set()) & group.get('supply_collateral', set()))
    same_exit = bool(group.get('repay', set()) & group.get('withdraw_collateral', set()))
    sells = []
    for log in logs:
        if log['address'].lower() in [POOL, SMALL_POOL] and log['topics'][0] == TOPICS['buy_or_sell']:
            i, dx, j, dy = decode(['int128', 'uint256', 'int128', 'uint256'], bytes.fromhex(log['data'][2:]))
            if i == 1 and j == 0 and dx and dy:
                sells.append(log)
    address_set = {x['address'].lower() for x in logs}
    feature = {'has_curve_buy': bool(buys), 'curve_buy_main_pool': main, 'curve_buy_secondary_pool': secondary,
               'has_curve_sell': bool(sells), 'has_stusds_primary_withdraw': bool(withdrawals),
               'has_morpho_borrow': bool(group.get('borrow')), 'has_morpho_repay': bool(group.get('repay')),
               'has_morpho_supply_collateral': bool(group.get('supply_collateral')),
               'has_morpho_withdraw_collateral': bool(group.get('withdraw_collateral')),
               'same_market_account_entry_pair': same_entry, 'same_market_account_exit_pair': same_exit,
               'has_susds_deposit': any(x['address'].lower() == SUSDS and x['topics'][0] == TOPICS['deposit'] for x in logs),
               'has_usdt_log': USDT in address_set, 'has_litepsm_log': PSM in address_set,
               'log_count': len(logs), 'curve_buy_count': len(buys), 'stusds_withdraw_count': len(withdrawals)}
    # Mutually exclusive, deliberately stricter than merely sharing a tx hash.
    no_position_change = not any(feature[k] for k in ['has_morpho_borrow', 'has_morpho_repay',
                                                      'has_morpho_supply_collateral', 'has_morpho_withdraw_collateral'])
    eligible = []
    if buys and no_position_change and not withdrawals and not sells:
        eligible.append('unleveraged_entry')
    if withdrawals and no_position_change and not buys and not sells:
        eligible.append('unleveraged_exit')
    if buys and same_entry and not withdrawals and not sells and not feature['has_morpho_repay'] and not feature['has_morpho_withdraw_collateral']:
        eligible.append('leveraged_entry')
    if withdrawals and same_exit and not buys and not sells and not feature['has_morpho_borrow'] and not feature['has_morpho_supply_collateral']:
        eligible.append('leveraged_exit')
    assert len(eligible) <= 1
    return feature, eligible


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample-size', type=int, default=50)
    args = parser.parse_args()
    if args.sample_size < 3:
        raise ValueError('Sample target must be at least three')
    DEST.mkdir(exist_ok=True, parents=True)
    rpc = ResearchRpc(timeout=120)
    rpc.verify_chain()
    morpho_logs = load_gzip(ROOT / 'data/backtest/financing/market_logs.json.gz')
    stusds_logs = load_gzip(ROOT / 'data/raw/sky_stusds_logs_1y.json.gz')
    curve_logs = collect_curve(rpc)
    group = event_groups(morpho_logs)
    buys = buy_logs(curve_logs)
    withdrawals = {x['transactionHash'] for x in stusds_logs if x['topics'][0] == TOPICS['stusds_withdraw']}
    blocks, timestamps = {}, {}
    for log in [*morpho_logs, *stusds_logs, *curve_logs]:
        h = log['transactionHash']; blocks[h] = log_int(log['blockNumber'])
        if log.get('blockTimestamp'):
            timestamps[h] = log_int(log['blockTimestamp'])
    candidates = {key: [] for key in DEFAULTS}
    for h in set(buys) | withdrawals:
        g = group.get(h, {})
        same_entry = bool(g.get('borrow', set()) & g.get('supply_collateral', set()))
        same_exit = bool(g.get('repay', set()) & g.get('withdraw_collateral', set()))
        if h in buys:
            candidates['leveraged_entry' if same_entry else 'unleveraged_entry'].append(h)
        if h in withdrawals:
            candidates['leveraged_exit' if same_exit else 'unleveraged_exit'].append(h)
    # Inspect every annual matching Morpho position entry, including those not
    # present in the narrower cached Curve event list.
    candidates['leveraged_entry'] = [h for h, g in group.items()
                                    if g.get('borrow', set()) & g.get('supply_collateral', set())]
    for key in candidates:
        candidates[key] = sorted(candidates[key], key=lambda h: (blocks[h], h))
    # Inspect a larger deterministic chronological spread, then select up to50
    # verified clean receipts from that spread. Sparse leveraged groups are all
    # inspected, avoiding a false fallback caused only by a tiny initial sample.
    inspected_candidates = {key: v if key.startswith('leveraged_') else
                            ordered_sample(v, min(len(v), max(args.sample_size * 8, 400)))
                            for key, v in candidates.items()}
    hashes = sorted({h for v in inspected_candidates.values() for h in v}, key=lambda h: (blocks[h], h))
    receipt_path = DEST / 'gas_calibration_receipts.json.gz'
    receipts = load_gzip(receipt_path) if receipt_path.exists() else {}
    missing = [h for h in hashes if h not in receipts]
    for lo in range(0, len(missing), 200):
        part = missing[lo:lo+200]
        values = rpc.batch([('eth_getTransactionReceipt', [h]) for h in part])
        for h, r in zip(part, values):
            if r is None:
                raise RuntimeError('Missing sampled receipt ' + h)
            assert r['transactionHash'] == h
            receipts[h] = r
    write_gzip(receipt_path, receipts)
    rows, matched = [], {key: [] for key in DEFAULTS}
    for h in hashes:
        receipt = receipts[h]
        assert log_int(receipt['blockNumber']) == blocks[h]
        assert log_int(receipt['status']) == 1
        features, eligible = receipt_features(receipt)
        timestamp = timestamps.get(h)
        if timestamp is None:
            timestamp = rpc.timestamp(blocks[h])
        gas = log_int(receipt['gasUsed'])
        price = log_int(receipt.get('effectiveGasPrice', '0x0'))
        assert gas >= 21000 and price > 0
        row = {'tx_hash': h, 'block': blocks[h], 'block_hash': receipt['blockHash'],
               'datetime_utc': datetime.fromtimestamp(timestamp, timezone.utc).isoformat(),
               'gas_used': gas, 'effective_gas_price_wei': price, 'execution_gas_fee_wei': str(gas * price),
               'actual_transaction_gas_fee_eth': gas * price / 1e18,
               'to': receipt.get('to'), 'category': eligible[0] if eligible else 'excluded_mixed_or_unmatched',
               **features}
        rows.append(row)
        for key in eligible:
            # Only contribute to the category for which the transaction was
            # selected from the annual event population.
            if h in inspected_candidates[key]:
                matched[key].append(row)
    categories, selected_rows = {}, []
    for key in DEFAULTS:
        chosen = ordered_sample(sorted(matched[key], key=lambda r: (r['block'], r['tx_hash'])), args.sample_size)
        for row in chosen:
            selected_rows.append({**row, 'selected_category': key})
        stats = metrics(chosen)
        stats.update(candidate_transaction_count=len(candidates[key]), inspected_candidate_count=len(inspected_candidates[key]),
                     discovery_scope='existing30day_main_Curve_pool_buy_logs' if key == 'unleveraged_entry'
                                      else 'complete_annual_cached_Morpho_and_stUSDS_event_intersection',
                     clean_matched_in_inspected_count=len(matched[key]), target_sample_count=args.sample_size,
                     receipt_median_usable=len(chosen) >= 3, fallback_required=len(chosen) < 3,
                     fallback_gas_budget=DEFAULTS[key],
                     applied_method='matched_receipt_median' if len(chosen) >= 3 else 'explicit_budget_fallback_less_than_three_receipts',
                     first_sample_utc=min((r['datetime_utc'] for r in chosen), default=None),
                     last_sample_utc=max((r['datetime_utc'] for r in chosen), default=None),
                     sample_months=dict(sorted(Counter(r['datetime_utc'][:7] for r in chosen).items())),
                     tx_hashes=[r['tx_hash'] for r in chosen],
                     route_flags={f: sum(bool(r[f]) for r in chosen) for f in ['curve_buy_main_pool', 'curve_buy_secondary_pool',
                                'has_susds_deposit', 'has_usdt_log', 'has_litepsm_log']},
                     subgroups={
                         'main_pool_no_usdt_log': metrics([r for r in chosen if r['curve_buy_main_pool'] and not r['curve_buy_secondary_pool'] and not r['has_usdt_log']]),
                         'secondary_pool': metrics([r for r in chosen if r['curve_buy_secondary_pool']]),
                         'no_usdt_log': metrics([r for r in chosen if not r['has_usdt_log']]),
                         'with_usdt_log': metrics([r for r in chosen if r['has_usdt_log']]),
                         'with_litepsm_log': metrics([r for r in chosen if r['has_litepsm_log']]),
                     })
        if key == 'leveraged_entry':
            stats['fallback_basis'] = 'explicit650000gas_budget_informed_by_separate_atomic_entry_simulations_not_matching_receipt_median'
            stats['fallback_evidence'] = 'data/backtest/costs/review_atomic_summary.json'
        categories[key] = stats
    for name, data in [('gas_calibration_inspected.csv', rows), ('gas_calibration_samples.csv', selected_rows)]:
        if data:
            with (DEST / name).open('w', newline='') as handle:
                writer = csv.DictWriter(handle, fieldnames=list(data[0]), lineterminator='\n')
                writer.writeheader(); writer.writerows(data)
    summary = {'chain_id': 1, 'first_block': FIRST, 'last_block': LAST,
               'generated_at_utc': datetime.now(timezone.utc).isoformat(),
               'provider': 'local_private_ethereum_archive',
               'source_log_counts': {'morpho': len(morpho_logs), 'stusds_all': len(stusds_logs),
                                     'stusds_withdraw_transactions': len(withdrawals), 'curve_swap_logs_used': len(curve_logs)},
               'source_files': ['data/backtest/financing/market_logs.json.gz',
                                'data/raw/sky_stusds_logs_1y.json.gz', 'data/raw/dex_swap_logs.json'],
               'morpho_market_ids': sorted({mid for d in group.values() for values in d.values() for mid, owner in values}),
               'annual_leveraged_entry_diagnostic': {
                   'matched_morpho_pair_receipts_inspected': len(inspected_candidates['leveraged_entry']),
                   'with_identified_curve_buy': sum(r['has_curve_buy'] for r in rows if r['tx_hash'] in inspected_candidates['leveraged_entry'])},
               'categories': categories,
               'sampling_method': 'sort candidates by(block,hash); inspect all annual leveraged candidates, up to400 evenly spaced plain candidates; classify receipts; evenly spaced clean ranks up to50 per category',
               'classification': 'successful tx, matched pool buy or primary stUSDS Withdraw; leverage requires Borrow+SupplyCollateral or Repay+WithdrawCollateral for same market/onBehalf; reject mixed entry/exit/rebalance receipts',
               'scope': 'whole-transaction gasUsed proxies; not EVM gas of the hypothetical backtest bundle; approvals, router, batch and callback structure vary',
               'route_caveat': 'Some receipt medians already include secondary mint/USDT/PSM routes. Consult flags/subgroups before adding route surcharges.',
               'evidence': ['gas_calibration_receipts.json.gz', 'gas_calibration_curve_logs.json.gz',
                            'gas_calibration_inspected.csv', 'gas_calibration_samples.csv'],
               'validation': {'all_receipts_successful': True, 'all_receipt_hashes_and_blocks_match_event_candidates': True,
                              'nonzero_effective_gas_price': True, 'categories_mutually_exclusive': True,
                              'no_blob_gas_in_inspected_receipts': all(log_int(receipts[h].get('blobGasUsed', '0x0')) == 0 for h in hashes),
                              'selected_transactions_unique': len({r['tx_hash'] for r in selected_rows}) == len(selected_rows),
                              'sample_count_capped': all(c['sample_count'] <= args.sample_size for c in categories.values()),
                              'fallback_threshold_three_receipts': True}}
    assert all(summary['validation'].values())
    (DEST / 'gas_calibration.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps({key: {k: v[k] for k in ['sample_count', 'median_gas_used', 'candidate_transaction_count',
                       'clean_matched_in_inspected_count', 'fallback_required', 'route_flags']} for key, v in categories.items()}, indent=2))


if __name__ == '__main__':
    main()
