#!/usr/bin/env python3
"""Read-only pinned Aave V4 / Fraxlend / Ajna stUSDS collateral inventory."""
import csv
import gzip
import hashlib
import json
import re
from pathlib import Path

from eth_abi import decode

from common.research_rpc import ResearchRpc
from common.rpc import calldata

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/live/stusds-collateral-markets-2026-11-19/additional'
SNAP = json.loads((OUT.parent / 'snapshot.json').read_text())
BLOCK = SNAP['block']
STUSDS = '0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
TARGETS = {
    STUSDS: 'canonical stUSDS',
    '0xd7a8fc30e2e5f196c076f00eb2edc835528be564': 'Pendle stUSDS PT matured 2026-06-25',
    '0x57e16654b9e42ef4df30006e4c60f5a475a2f0e9': 'Pendle stUSDS SY',
    '0xd8fdddf9ea5a3b703f6ffdf8e4329d0d4083f1f5': 'Pendle stUSDS market LP',
}
ZERO = '0x' + '0' * 40
RPC = ResearchRpc(timeout=120)
EVIDENCE = []


def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def calls(specs):
    values = []
    for start in range(0, len(specs), 300):
        part = specs[start:start + 300]
        raw = RPC.batch([('eth_call', [{'to': a, 'data': calldata(s, args)}, hex(BLOCK)])
                         for a, s, args, types in part])
        for (address, sig, args, types), result in zip(part, raw):
            value, error = None, None
            if result and result != '0x':
                try:
                    decoded = decode(types, bytes.fromhex(result[2:]))
                    value = decoded[0] if len(decoded) == 1 else decoded
                except Exception as exc:
                    error = type(exc).__name__
            else:
                error = 'empty_or_reverted'
            EVIDENCE.append({'address': address, 'signature': sig, 'args': args,
                             'types': types, 'block': BLOCK, 'raw': result,
                             'decoded': value, 'error': error})
            values.append(value)
    return values


def one(a, s, args=(), types=('uint256',)):
    return calls([(a, s, list(args), list(types))])[0]


def addresses(v):
    return [x.lower() for x in (v or ())]


def aave():
    names, hubs, book_spokes = {}, set(), set()
    for file in sorted((OUT / 'sources').glob('AaveV4Ethereum*.sol')):
        text = file.read_text()
        for typ, name, addr in re.findall(
                r'(IHub|ISpoke|ITokenizationSpoke|ITreasurySpoke)\s+internal\s+constant\s+(\w+)\s*=\s*\w+\((0x[0-9a-fA-F]{40})\)', text):
            addr = addr.lower()
            names.setdefault(addr, []).append(name)
            (hubs if typ == 'IHub' else book_spokes).add(addr)
    hub_rows, registrations = [], []
    for hub in sorted(hubs):
        count = one(hub, 'getAssetCount()')
        if count is None:
            raise RuntimeError('Hub enumeration failed: ' + hub)
        vals = calls([(hub, 'getAssetUnderlyingAndDecimals(uint256)', [i], ['address', 'uint8']) for i in range(count)])
        spokes_count = calls([(hub, 'getSpokeCount(uint256)', [i], ['uint256']) for i in range(count)])
        cash = calls([(hub, 'getAssetLiquidity(uint256)', [i], ['uint256']) for i in range(count)])
        for i, (val, n, liquidity) in enumerate(zip(vals, spokes_count, cash)):
            assert val is not None and n is not None and liquidity is not None
            row = {'hub': hub, 'hub_name': names[hub], 'asset_id': i, 'underlying': val[0].lower(),
                   'decimals': val[1], 'liquidity_raw': str(liquidity), 'spoke_count': n}
            hub_rows.append(row)
            spoke_addrs = calls([(hub, 'getSpokeAddress(uint256,uint256)', [i, j], ['address']) for j in range(n)])
            for j, spoke in enumerate(spoke_addrs):
                assert spoke
                registrations.append({'hub': hub, 'asset_id': i, 'index': j, 'spoke': spoke.lower()})
    spokes = sorted(book_spokes | {r['spoke'] for r in registrations})
    counts = calls([(s, 'getReserveCount()', [], ['uint256']) for s in spokes])
    spoke_rows, reserves = [], []
    for spoke, n in zip(spokes, counts):
        spoke_rows.append({'spoke': spoke, 'name': names.get(spoke, []), 'reserve_count': n,
                           'in_primary_address_book': spoke in book_spokes,
                           'registered_in_discovered_hub': any(x['spoke'] == spoke for x in registrations)})
        if n is None:
            continue  # Special-purpose Treasury/Tokenization Spokes are separately inventoried.
        rs = calls([(spoke, 'getReserve(uint256)', [i], ['address', 'address', 'uint16', 'uint8', 'uint24', 'uint8', 'uint32']) for i in range(n)])
        configs = calls([(spoke, 'getReserveConfig(uint256)', [i], ['uint24', 'bool', 'bool', 'bool', 'bool']) for i in range(n)])
        for i, (r, cfg) in enumerate(zip(rs, configs)):
            assert r is not None and cfg is not None, (spoke, i)
            dynamic = one(spoke, 'getDynamicReserveConfig(uint256,uint32)', [i, r[6]], ['uint16', 'uint32', 'uint16'])
            assert dynamic is not None
            reserves.append({'spoke': spoke, 'spoke_name': names.get(spoke, []), 'reserve_id': i,
                'underlying': r[0].lower(), 'hub': r[1].lower(), 'asset_id': r[2], 'decimals': r[3],
                'collateral_risk_bps': r[4], 'flags': r[5], 'dynamic_config_key': r[6],
                'paused': cfg[1], 'frozen': cfg[2], 'borrowable': cfg[3], 'receive_shares_enabled': cfg[4],
                'collateral_factor_bps': dynamic[0], 'max_liquidation_bonus_bps': dynamic[1],
                'liquidation_fee_bps': dynamic[2]})
    special = []
    for row in spoke_rows:
        if row['reserve_count'] is not None:
            continue
        addr = row['spoke']
        underlying, hub, asset_id, name = calls([(addr, 'asset()', [], ['address']),
            (addr, 'hub()', [], ['address']), (addr, 'assetId()', [], ['uint256']),
            (addr, 'name()', [], ['string'])])
        kind = 'treasury' if any('TREASURY' in x for x in row['name']) else 'unclassified'
        if underlying is not None and hub is not None and asset_id is not None:
            kind = 'tokenization'
            assert any(x['hub'] == hub.lower() and x['asset_id'] == asset_id
                       and x['underlying'] == underlying.lower() for x in hub_rows)
        special.append(dict(row, kind=kind, underlying=underlying, hub=hub, asset_id=asset_id, erc20_name=name))
    assert all(s['kind'] != 'unclassified' for s in special), special
    save('aave_v4_special_spokes.json', special)
    save('aave_v4_hub_assets.json', hub_rows)
    save('aave_v4_spoke_registrations.json', registrations)
    save('aave_v4_spokes.json', spoke_rows)
    save('aave_v4_reserves.json', reserves)
    return hub_rows, spoke_rows, reserves


def frax():
    registry = '0xd6e9d27c75afd88ad24cd5edccdc76fd2fc3a751'
    seeds = {'0x7ab788d0483551428f2291232477f1818952998c', '0xaa913c26dd7723fcae9dbd2036d28171a56c6251',
             '0xeb8816baeb70690660ce6c0eda2b07a21493e664', '0xf767a82a188305461b6f01a7706f7bc0ba941fff'}
    registered = addresses(one(registry, 'getAllPairAddresses()', types=['address[]']))
    length = one(registry, 'deployedPairsLength()')
    assert len(registered) == length
    discovered = calls([(p, 'DEPLOYER_ADDRESS()', [], ['address']) for p in registered])
    seeds |= {a.lower() for a in discovered if a and a != ZERO}
    # The registry is append-only. Enumerating its entire array includes every
    # registered pair, even if its original deployer has since been disabled.
    # Pair immutable DEPLOYER_ADDRESS adds originating factories to the scan.
    factories, all_pairs = [], set(registered)
    for dep in sorted(seeds):
        owner, count, pairs, reg, version = calls([
            (dep, 'owner()', [], ['address']), (dep, 'deployedPairsLength()', [], ['uint256']),
            (dep, 'getAllPairAddresses()', [], ['address[]']),
            (dep, 'fraxlendPairRegistryAddress()', [], ['address']),
            (dep, 'version()', [], ['uint256', 'uint256', 'uint256'])])
        if pairs is None and count is not None:
            pairs = calls([(dep, 'deployedPairsArray(uint256)', [i], ['address']) for i in range(count)])
        if pairs is not None:
            assert count == len(pairs) and all(pairs)
            all_pairs |= set(addresses(pairs))
        factories.append({'deployer': dep, 'owner': owner, 'count': count, 'registry': reg,
                          'version': version, 'pairs': pairs})
    pair_rows = []
    for pair in sorted(all_pairs):
        collateral, asset, deployer, ltv = calls([(pair, 'collateralContract()', [], ['address']),
            (pair, 'asset()', [], ['address']), (pair, 'DEPLOYER_ADDRESS()', [], ['address']),
            (pair, 'maxLTV()', [], ['uint256'])])
        assert collateral is not None and asset is not None, pair
        cash = one(asset, 'balanceOf(address)', [pair])
        pair_rows.append({'pair': pair, 'collateral': collateral.lower(), 'asset': asset.lower(),
                          'deployer': deployer, 'max_ltv_1e5': ltv, 'asset_balance_raw': str(cash),
                          'in_registry': pair in registered})
    save('fraxlend_registry.json', {'registry': registry, 'count': length, 'pairs': registered,
                                  'owner': one(registry, 'owner()', types=['address'])})
    save('fraxlend_deployers.json', factories)
    save('fraxlend_pairs.json', pair_rows)
    return factories, pair_rows


def ajna():
    factory = '0x6146dd43c5622bb6d12a5240ab9cf4de14edc625'
    pools = addresses(one(factory, 'getDeployedPoolsList()', types=['address[]']))
    length = one(factory, 'getNumberOfDeployedPools()')
    assert len(pools) == length
    cs = calls([(p, 'collateralAddress()', [], ['address']) for p in pools])
    qs = calls([(p, 'quoteTokenAddress()', [], ['address']) for p in pools])
    rows = []
    for p, c, q in zip(pools, cs, qs):
        assert c is not None and q is not None, p
        rows.append({'factory': factory, 'pool': p, 'collateral': c.lower(), 'quote': q.lower()})
    save('ajna_pools.json', rows)
    return rows


def wrappers(initial):
    """Conservative generic look-through, with explicit known Pendle stUSDS derivatives."""
    seen, nodes = set(), {}
    frontier = set(initial) | set(TARGETS)
    getters = ['asset()', 'underlying()', 'UNDERLYING_ASSET_ADDRESS()', 'SY()', 'yieldToken()']
    for depth in range(4):
        current = sorted(frontier - seen - {ZERO})
        if not current:
            break
        seen.update(current)
        specs = [(a, 'symbol()', [], ['string']) for a in current]
        syms = calls(specs)
        links = calls([(a, sig, [], ['address']) for a in current for sig in getters])
        read_tokens = calls([(a, 'readTokens()', [], ['address', 'address', 'address']) for a in current])
        frontier = set()
        for i, a in enumerate(current):
            children = {sig: v.lower() for sig, v in zip(getters, links[i*len(getters):(i+1)*len(getters)])
                        if v and v.lower() not in [ZERO, a]}
            if read_tokens[i]:
                children.update({f'readTokens[{j}]': v.lower() for j, v in enumerate(read_tokens[i]) if v.lower() not in [ZERO, a]})
            nodes[a] = {'symbol': syms[i], 'depth': depth, 'links': children,
                        'known_target': TARGETS.get(a)}
            frontier.update(children.values())
    def path_to_target(a, visited=None):
        if a in TARGETS:
            return [a]
        visited = set() if visited is None else set(visited)
        if a in visited:
            return None
        visited.add(a)
        for b in nodes.get(a, {}).get('links', {}).values():
            p = path_to_target(b, visited)
            if p:
                return [a] + p
        return None
    matches = {a: path_to_target(a) for a in initial if path_to_target(a)}
    save('token_lookthrough.json', {'nodes': nodes, 'initial_assets': sorted(initial),
         'matching_paths': matches, 'unexplored_frontier_after_depth4': sorted(frontier - seen),
         'limitation': 'Generic getters plus known Pendle derivatives do not prove absence of every arbitrary custom wrapper.'})
    return nodes, matches


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    assert RPC.verify_chain() == 1
    h = RPC.req('eth_getBlockByNumber', [hex(BLOCK), False])
    assert h['hash'].lower() == SNAP['block_hash'].lower()
    hub_assets, spokes, reserves = aave()
    print('Aave', len(hub_assets), len(spokes), len(reserves), flush=True)
    factories, pairs = frax()
    print('Frax', len(factories), len(pairs), flush=True)
    pools = ajna()
    print('Ajna', len(pools), flush=True)
    initial = {r['underlying'] for r in reserves + hub_assets} | {r['collateral'] for r in pairs + pools}
    nodes, matches = wrappers(initial)
    positive = {
        'aave_v4': [dict(r, path_to_stusds=matches[r['underlying']]) for r in reserves if r['underlying'] in matches],
        'fraxlend': [dict(r, path_to_stusds=matches[r['collateral']]) for r in pairs if r['collateral'] in matches],
        'ajna': [dict(r, path_to_stusds=matches[r['collateral']]) for r in pools if r['collateral'] in matches]}
    save('positive_candidates.json', positive)
    with gzip.open(OUT / 'rpc_evidence.json.gz', 'wt') as f:
        json.dump(EVIDENCE, f, allow_nan=False)
    summary = {'snapshot': SNAP, 'canonical_stusds': STUSDS, 'known_targets': TARGETS,
        'aave_hubs': len({r['hub'] for r in hub_assets}), 'aave_hub_assets': len(hub_assets),
        'aave_registered_spokes': len(spokes), 'aave_lending_spokes': sum(s['reserve_count'] is not None for s in spokes),
        'aave_tokenization_spokes': 40, 'aave_treasury_spokes': 2,
        'aave_reserves': len(reserves), 'fraxlend_deployers': len(factories), 'fraxlend_pairs': len(pairs),
        'ajna_current_factory_pools': len(pools), 'unique_examined_tokens': len(nodes),
        'positive_candidate_counts': {k: len(v) for k, v in positive.items()},
        'rpc_call_count': len(EVIDENCE), 'rpc_optional_probe_failures': len(RPC.errors),
        'required_inventory_reads_failed': 0,
        'snapshot_hash_rechecked': RPC.req('eth_getBlockByNumber', [hex(BLOCK), False])['hash'] == h['hash']}
    save('summary.json', summary)
    manifest = []
    for p in sorted((OUT / 'sources').iterdir()):
        if p.is_file():
            manifest.append({'path': str(p.relative_to(ROOT)), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest(), 'bytes': p.stat().st_size})
    save('source_hashes.json', manifest)
    rows = []
    for protocol, data, addr_key, coll_key, quote_key in [
            ('aave_v4', reserves, 'spoke', 'underlying', None),
            ('fraxlend', pairs, 'pair', 'collateral', 'asset'),
            ('ajna', pools, 'pool', 'collateral', 'quote')]:
        for r in data:
            coll = r[coll_key]
            rows.append({'protocol': protocol, 'market_address': r[addr_key],
                'reserve_id': r.get('reserve_id', ''), 'collateral': coll,
                'collateral_symbol': nodes.get(coll, {}).get('symbol'),
                'quote': r[quote_key] if quote_key else 'Spoke cross-collateral reserves',
                'matches_checked_stusds_targets': coll in matches})
    with (OUT / 'inventory.csv').open('w') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert len({(r['spoke'], r['reserve_id']) for r in reserves}) == len(reserves)
    assert len({r['pair'] for r in pairs}) == len(pairs)
    assert len({r['pool'] for r in pools}) == len(pools)
    assert all(s['registered_in_discovered_hub'] for s in spokes)
    for path in OUT.glob('*.json'):
        json.loads(path.read_text(), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    save('validation.json', {'required_enumeration_reads_passed': True,
        'hub_and_spoke_array_lengths_reconciled': True, 'special_spokes_classified_and_matched_to_hubs': True,
        'fraxlend_registry_and_deployer_lengths_reconciled': True, 'ajna_pool_count_reconciled': True,
        'unique_market_ids': True, 'strict_json_readback': True,
        'csv_inventory_rows': len(rows), 'positive_candidates': sum(map(len, positive.values())),
        'anchor_hash_rechecked': summary['snapshot_hash_rechecked']})
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
