#!/usr/bin/env python3
"""All-block, two-Curve-pool hindsight entry search inside canonical episodes.

All per-block $1/$1,000-equivalent quotes are checked against historical get_dy.
Size optimization uses the exact integer Curve implementation and historical
state. Only read-only local Ethereum archive calls are used.
"""
import argparse
import concurrent.futures
import csv
import gzip
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from eth_abi import decode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.curve_fee_analysis import quote, WAD
from scripts.dex_collect import POOL, SMALL_POOL, STUSDS

RAY = 10**27
SUSDS = '0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'
OUT = ROOT / 'data/backtest/entries'
POOLS = {'usds_stusds': (POOL, 23906029), 'susds_stusds': (SMALL_POOL, 23899524)}
EPISODES = ROOT / 'data/backtest/episodes/episodes_lt100k.csv'


def cost(dx, key, chi):
    return dx if key == 'usds_stusds' else (dx * chi + RAY - 1) // RAY


def pool_input(assets, key, chi):
    return assets if key == 'usds_stusds' else assets * RAY // chi


def local_quote(state, key, dx):
    p = state['pools'][key]
    return quote(0, 1, dx, p['rates'], p['balances'], p['amp'], p['fee'], p['multiplier'])


def optimize(state, key, refinement=False):
    """Bounded numerical maximum, including fee-step integer rounding.

    Cost >= output inventory at NAV cannot have positive profit, giving the
    upper search bound. Coarse global probes and golden search are supplemented
    by a local grid; final entries use a finer search than per-block ranking.
    """
    p, nav, chi = state['pools'][key], state['nav'], state['chi']
    if min(p['balances']) <= 0:
        return None
    upper_cost = p['balances'][1] * nav // WAD
    upper = max(1, pool_input(upper_cost, key, chi) + 1)
    cache = {}
    def objective(dx):
        dx = max(0, min(upper, int(dx)))
        if dx not in cache:
            if dx == 0:
                cache[dx] = (0, 0)
            else:
                output = local_quote(state, key, dx)['output_after_fee']
                cache[dx] = (output * nav // WAD - cost(dx, key, chi), output)
        return cache[dx][0]
    # Inspect the full inventory-bounded domain and tiny trades. This also
    # retains zero as the optimal decision if no positive uplift exists.
    probes = sorted({0, upper, *[upper * i // 16 for i in range(1, 16)],
                     *[min(upper, pool_input(n * WAD, key, chi))
                       for n in [1, 10, 100, 1000, 10000, 100000, 1000000]]})
    for dx in probes:
        objective(dx)
    best_probe = max(range(len(probes)), key=lambda i: objective(probes[i]))
    # Golden search on full bound; additional positive coarse local maxima get
    # their own bracket, so fee changes are not silently assumed irrelevant.
    brackets = [(0, upper)]
    for i in range(1, len(probes) - 1):
        if objective(probes[i]) > 0 and objective(probes[i]) >= max(objective(probes[i-1]), objective(probes[i+1])):
            brackets.append((probes[i-1], probes[i+1]))
    for lo, hi in brackets:
        a = lo + (hi-lo) * 381966011250105 // 10**15
        b = lo + (hi-lo) * 618033988749895 // 10**15
        fa, fb = objective(a), objective(b)
        for _ in range(64 if refinement else 46):
            if hi - lo <= 2:
                break
            if fa < fb:
                lo, a, fa = a, b, fb
                b = lo + (hi-lo) * 618033988749895 // 10**15
                fb = objective(b)
            else:
                hi, b, fb = b, a, fa
                a = lo + (hi-lo) * 381966011250105 // 10**15
                fa = objective(a)
        for i in range(9):
            objective(lo + (hi-lo) * i // 8)
    dx = max(cache, key=lambda x: (cache[x][0], -x))
    if refinement and dx:
        # Fee precision makes tiny jumps: retain all prior candidates and probe
        # multiple local scales rather than claim an exact continuous maximizer.
        for width_usds, count in [(100, 101), (1, 101), (.01, 101)]:
            width = pool_input(int(width_usds * WAD), key, chi)
            lo, hi = max(0, dx-width), min(upper, dx+width)
            for i in range(count):
                objective(lo + (hi-lo) * i // (count-1))
            dx = max(cache, key=lambda x: (cache[x][0], -x))
    profit, output = cache[dx]
    result = local_quote(state, key, dx) if dx else {'output_after_fee': 0, 'output_before_fee': 0, 'dynamic_fee_raw': 0}
    return {'input_raw': dx, 'cost_raw': cost(dx, key, chi), 'output_raw': output,
            'profit_raw': profit, 'upper_bound_cost_raw': upper_cost,
            'evaluation_count': len(cache), 'dynamic_fee_raw': result['dynamic_fee_raw'],
            'output_before_fee_raw': result['output_before_fee'],
            'size_method': 'inventory-bound global probes plus golden/local grids; numerical, not exhaustive wei-size proof'}


def read_states(blocks):
    rpc = ResearchRpc(timeout=120)
    specs, reqs = [], []
    states = {b: {'block': b, 'pools': {}} for b in blocks}
    def add(b, key, pool, sig, args, types):
        specs.append((b, key, types))
        reqs.append(('eth_call', [{'to': pool, 'data': calldata(sig, args)}, hex(b)]))
    for b in blocks:
        add(b, 'nav', STUSDS, 'convertToAssets(uint256)', [WAD], ['uint256'])
        add(b, 'chi', SUSDS, 'convertToAssets(uint256)', [RAY], ['uint256'])
        for key, (pool, deployed) in POOLS.items():
            if b < deployed:
                continue
            states[b]['pools'][key] = {}
            for field, sig, types in [('rates', 'stored_rates()', ['uint256[]']),
                                      ('balances', 'get_balances()', ['uint256[]']),
                                      ('amp', 'A_precise()', ['uint256']), ('fee', 'fee()', ['uint256']),
                                      ('multiplier', 'offpeg_fee_multiplier()', ['uint256'])]:
                add(b, f'{key}.{field}', pool, sig, [], types)
    raw = rpc.batch(reqs)
    for (b, key, types), value in zip(specs, raw):
        if value is None or value == '0x':
            raise RuntimeError(f'Missing state {b} {key}')
        val = decode(types, bytes.fromhex(value[2:]))[0]
        if isinstance(val, tuple):
            val = list(val)
        if '.' in key:
            p, f = key.split('.')
            states[b]['pools'][p][f] = val
        else:
            states[b][key] = val
    specs, reqs = [], []
    for b, state in states.items():
        for key in state['pools']:
            pool = POOLS[key][0]
            for size in [1, 1000]:
                dx = pool_input(size * WAD, key, state['chi'])
                specs.append((b, key, size, dx))
                reqs.append(('eth_call', [{'to': pool, 'data': calldata('get_dy(int128,int128,uint256)', [0, 1, dx])}, hex(b)]))
    raw = rpc.batch(reqs)
    for (b, key, size, dx), value in zip(specs, raw):
        p = states[b]['pools'][key]
        p.setdefault('quotes', {})
        if value is None or value == '0x':
            if min(p['balances']) > 0:
                raise RuntimeError(f'Missing quote in funded pool at {b} {key} {size}')
            p['quotes'][str(size)] = {'input_raw': dx, 'output_raw': None, 'status': 'revert_or_missing'}
            continue
        output = int(value, 16)
        calc = local_quote(states[b], key, dx)
        assert output == calc['output_after_fee'], (b, key, size, output, calc)
        p['quotes'][str(size)] = {'input_raw': dx, 'output_raw': output,
                                 'cost_raw': cost(dx, key, states[b]['chi']),
                                 'status': 'historical_get_dy_exact_integer_match'}
    return list(states.values())


def score(state, key, size):
    q = state['pools'][key]['quotes'][str(size)]
    output = q.get('output_raw')
    if not output:
        return float('-inf')
    return 1 - q['cost_raw'] * WAD / (output * state['nav'])


def process_episode(ep):
    eid = ep['episode_id']
    file = OUT / f'{eid}_search.json'
    start, end = int(ep['first_block']), int(ep['last_block'])
    if file.exists():
        existing = json.loads(file.read_text())
        if existing['episode']['first_block'] == ep['first_block'] and existing['episode']['last_block'] == ep['last_block']:
            if existing['episode'] != ep:
                existing['episode'] = ep
                file.write_text(json.dumps(existing, indent=2) + '\n')
            return existing
    first = max(start, min(x[1] for x in POOLS.values()))
    best = {'1': None, '1000': None, 'dollar': None}
    count = 0
    matches = 0
    best_by_venue = {key: {'1': None, '1000': None, 'dollar': None} for key in POOLS}
    raw_path = OUT / f'{eid}_states.jsonl.gz'
    with gzip.open(raw_path, 'wt') as handle:
        for lo in range(first, end+1, 200):
            states = read_states(list(range(lo, min(lo+200, end+1))))
            for state in states:
                handle.write(json.dumps(state, separators=(',', ':')) + '\n')
                count += 1
                for key, p in state['pools'].items():
                    if min(p['balances']) <= 0:
                        continue
                    matches += sum(q.get('output_raw') is not None for q in p['quotes'].values())
                    opt = optimize(state, key)
                    candidate = {'state': state, 'venue': key, 'optimization': opt}
                    for objective in ['1', '1000', 'dollar']:
                        value = opt['profit_raw'] if objective == 'dollar' else score(state, key, int(objective))
                        candidate_score = {'score': value, **candidate}
                        if best[objective] is None or value > best[objective]['score']:
                            best[objective] = candidate_score
                        if best_by_venue[key][objective] is None or value > best_by_venue[key][objective]['score']:
                            best_by_venue[key][objective] = candidate_score
    # Refine every retained candidate once, including alternative venues.
    candidates = {}
    for candidate in [*best.values(), *[v for d in best_by_venue.values() for v in d.values()]]:
        if candidate is None:
            continue
        key = (candidate['state']['block'], candidate['venue'])
        if key not in candidates:
            candidates[key] = finalize(candidate)
    result = {'episode': ep, 'blocks_scanned': count, 'onchain_quote_matches': matches,
              'pool_scope': 'two identified Curve venues only; every end-of-block state in episode after deployment',
              'best': {o: None if c is None else candidates[(c['state']['block'], c['venue'])] for o, c in best.items()},
              'venue_best': {k: {o: None if c is None else candidates[(c['state']['block'], c['venue'])]
                                 for o, c in d.items()} for k, d in best_by_venue.items()}}
    file.write_text(json.dumps(result, indent=2) + '\n')
    return result


def finalize(candidate):
    state, key = candidate['state'], candidate['venue']
    block, nav = state['block'], state['nav']
    opt = optimize(state, key, refinement=True)
    rpc = ResearchRpc(timeout=120)
    header = rpc.req('eth_getBlockByNumber', [hex(block), False])
    pool = POOLS[key][0]
    onchain = rpc.call(pool, 'get_dy(int128,int128,uint256)', [0, 1, opt['input_raw']], ['uint256'], block) if opt['input_raw'] else 0
    assert onchain == opt['output_raw'], (block, key, 'optimized quote mismatch')
    mint_check, max_deposit = None, None
    if key == 'susds_stusds':
        mint_check = rpc.call(SUSDS, 'previewMint(uint256)', [opt['input_raw']], ['uint256'], block)
        max_deposit = rpc.call(SUSDS, 'maxDeposit(address)', ['0x0000000000000000000000000000000000000000'], ['uint256'], block)
        assert mint_check == opt['cost_raw'], (block, mint_check, opt['cost_raw'])
        for size in [1, 1000]:
            shares = rpc.call(SUSDS, 'previewDeposit(uint256)', [size * WAD], ['uint256'], block)
            assert shares == pool_input(size * WAD, key, state['chi'])
    valid = 'positive_curve_fee_included_uplift' if opt['profit_raw'] > 0 else 'no_positive_curve_fee_included_uplift'
    if key == 'susds_stusds' and (max_deposit is None or max_deposit < opt['cost_raw']):
        valid = 'counterasset_mint_capacity_unavailable'
    return {'entry_block': block, 'entry_utc': datetime.fromtimestamp(int(header['timestamp'], 16), timezone.utc).isoformat(),
            'entry_timestamp': int(header['timestamp'], 16), 'entry_block_hash': header['hash'], 'venue': key, 'pool': pool,
            'quantity_usds': opt['cost_raw'] / WAD, 'input_usds_wei': str(opt['cost_raw']),
            'pool_input_wei': str(opt['input_raw']), 'stusdsout_wei': str(opt['output_raw']),
            'nav_wei': str(nav), 'potential_uplift_usds': opt['profit_raw'] / WAD,
            'pct_discount': (1 - opt['cost_raw'] * WAD / (opt['output_raw'] * nav)) * 100 if opt['output_raw'] else 0,
            'discount_1_usds_bps': score(state, key, 1) * 10000,
            'discount_1000_usds_bps': score(state, key, 1000) * 10000,
            'effective_pool_fee_bps': opt['dynamic_fee_raw'] / 1e6,
            'pool_fee_nav_usds': (opt['output_before_fee_raw'] - opt['output_raw']) * nav / WAD**2,
            'inventory_bound_usds': opt['upper_bound_cost_raw'] / WAD,
            'optimized_get_dy_matches': True, 'susds_preview_mint_usds_wei': None if mint_check is None else str(mint_check),
            'susds_max_deposit_usds_wei': None if max_deposit is None else str(max_deposit),
            'validity': valid, 'size_method': opt['size_method'],
            'fees_scope': 'historical Curve fee and exact sUSDS mint cost; gas, PSM, financing and exit costs handled separately',
            'state': state}


def write_manifest(results):
    for objective in ['1', '1000', 'dollar']:
        rows = []
        for result in results:
            ep, selected = result['episode'], result['best'][objective]
            row = {k: ep.get(k) for k in ['episode_id', 'first_block', 'last_block', 'next_sufficient_block',
                                         'start_utc', 'last_utc', 'next_sufficient_utc', 'left_censored', 'right_censored']}
            row.update(selection_objective='maximum_' + objective + ('_usds_discount' if objective != 'dollar' else '_nav_uplift'),
                       blocks_scanned=result['blocks_scanned'], onchain_quote_matches=result['onchain_quote_matches'])
            if selected is None:
                row.update(validity='no_identified_curve_pool_deployed_during_episode')
            else:
                row.update({k: v for k, v in selected.items() if k != 'state'})
            rows.append(row)
        fields = list(dict.fromkeys(k for row in rows for k in row))
        file = OUT / f'entries_best_{objective}.csv'
        temporary = file.with_suffix('.tmp')
        with temporary.open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator='\n')
            writer.writeheader(); writer.writerows(rows)
        temporary.replace(file)
    (OUT / 'progress.json').write_text(json.dumps({'completed_episodes': len(results),
        'blocks_scanned': sum(r['blocks_scanned'] for r in results),
        'onchain_quote_matches': sum(r['onchain_quote_matches'] for r in results),
        'episode_ids': [r['episode']['episode_id'] for r in results]}, indent=2) + '\n')


def summarize(results):
    counts = {}
    unique_candidates = {}
    for objective in ['1', '1000', 'dollar']:
        entries = [r['best'][objective] for r in results if r['best'][objective] is not None]
        counts[objective] = {
            'no_pool': sum(r['best'][objective] is None for r in results),
            'positive_uplift': sum(e['potential_uplift_usds'] > 0 for e in entries),
            'nonpositive_uplift_at_selected_entry': sum(e['potential_uplift_usds'] <= 0 for e in entries),
            'uplift_above_1_usds': sum(e['potential_uplift_usds'] > 1 for e in entries),
            'uplift_above_100_usds': sum(e['potential_uplift_usds'] > 100 for e in entries),
            'uplift_above_1000_usds': sum(e['potential_uplift_usds'] > 1000 for e in entries),
            'total_potential_uplift_usds_not_portfolio_pnl': sum(e['potential_uplift_usds'] for e in entries),
        }
        for e in entries:
            unique_candidates[(e['entry_block'], e['venue'])] = e
    empty_pool_quote_slots = 0
    for result in results:
        with gzip.open(OUT / f"{result['episode']['episode_id']}_states.jsonl.gz", 'rt') as handle:
            for line in handle:
                state = json.loads(line)
                for p in state['pools'].values():
                    for q in p['quotes'].values():
                        if q.get('output_raw') is None:
                            assert min(p['balances']) == 0
                            empty_pool_quote_slots += 1
    max_probe_advantage = 0
    probes = 0
    for e in unique_candidates.values():
        state, key = e['state'], e['venue']
        selected = int(e['stusdsout_wei']) * int(e['nav_wei']) // WAD - int(e['input_usds_wei'])
        assert abs(selected / WAD - e['potential_uplift_usds']) < 1e-9
        assert e['optimized_get_dy_matches']
        if selected <= 0:
            continue
        upper_cost = state['pools'][key]['balances'][1] * state['nav'] // WAD
        upper = pool_input(upper_cost, key, state['chi']) + 1
        for i in range(1, 1025):
            dx = upper * i // 1024
            output = local_quote(state, key, dx)['output_after_fee']
            probe_profit = output * state['nav'] // WAD - cost(dx, key, state['chi'])
            max_probe_advantage = max(max_probe_advantage, probe_profit - selected)
            probes += 1
    assert max_probe_advantage <= int(.01 * WAD), max_probe_advantage / WAD
    for result in results:
        ep = result['episode']
        expected = max(0, int(ep['last_block']) - max(int(ep['first_block']), min(p[1] for p in POOLS.values())) + 1)
        assert result['blocks_scanned'] == expected
        for e in result['best'].values():
            if e:
                assert int(ep['first_block']) <= e['entry_block'] <= int(ep['last_block'])
                assert int(e['input_usds_wei']) <= int(e['state']['pools'][e['venue']]['balances'][1]) * int(e['nav_wei']) // WAD + 1
    comparison = []
    for r in results:
        base = {'episode_id': r['episode']['episode_id']}
        for objective, e in r['best'].items():
            for field in ['entry_block', 'venue', 'quantity_usds', 'potential_uplift_usds', 'discount_1_usds_bps', 'discount_1000_usds_bps']:
                base[f'best_{objective}_{field}'] = None if e is None else e[field]
        comparison.append(base)
    with (OUT / 'objective_comparison.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(comparison[0]), lineterminator='\n')
        writer.writeheader(); writer.writerows(comparison)
    validation = {'all_deployed_blocks_in_input_episodes_scanned': True,
                  'all_entries_inside_episode': True,
                  'all_optimized_selected_quotes_matched_historical_get_dy': True,
                  'both_quote_sizes_integer_matches': sum(r['onchain_quote_matches'] for r in results),
                  'unquotable_empty_pool_quote_slots': empty_pool_quote_slots,
                  'missing_quotes_in_funded_pools': 0,
                  'nav_uplift_accounting_reconciles': True,
                  'inventory_bound_respected': True,
                  'independent_global_size_grid_probes': probes,
                  'largest_global_probe_advantage_usds': max_probe_advantage / WAD,
                  'global_probe_tolerance_usds': .01,
                  'size_search_is_numerical_not_exhaustive_wei_proof': True}
    summary = {'episodes': len(results), 'deployed_pool_blocks_scanned': sum(r['blocks_scanned'] for r in results),
               'exact_historical_small_quote_matches': sum(r['onchain_quote_matches'] for r in results),
               'objective_counts': counts, 'validation': validation,
               'coverage': sorted(set(r['episode'].get('coverage', 'unspecified') for r in results)),
               'scope': 'single-venue Curve entry; every end-of-block state in supplied episodes; perfect hindsight'}
    (OUT / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    (OUT / 'validation.json').write_text(json.dumps(validation, indent=2) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--episodes', type=Path, default=EPISODES)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--limit', type=int)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    episodes = list(csv.DictReader(args.episodes.open()))
    episodes.sort(key=lambda x: int(x['first_block']))
    if args.limit:
        episodes = episodes[:args.limit]
    results = []
    start = time.monotonic()
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(process_episode, ep): ep['episode_id'] for ep in episodes}
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            results.append(result)
            results.sort(key=lambda r: int(r['episode']['first_block']))
            write_manifest(results)
            c = result['best']['1']
            print(json.dumps({'done': len(results), 'total': len(episodes), 'elapsed_seconds': round(time.monotonic()-start, 1),
                              'episode': result['episode']['episode_id'], 'blocks': result['blocks_scanned'],
                              'best_1_bps': None if c is None else c['discount_1_usds_bps'],
                              'quantity_usds': None if c is None else c['quantity_usds']}), flush=True)
    print('Entry search complete', flush=True)
    summarize(results)


if __name__ == '__main__':
    main()
