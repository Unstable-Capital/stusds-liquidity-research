"""Read-only, contemporaneous KyberSwap/Velora quote and contract-hop audit.

Quotes retain their actual API output, status, timestamps, metadata and fees.
Common-block NAV is a separate normalization, never a replacement quote. This
script cannot sign or submit transactions. Default mode only parses saved data;
--collect explicitly accesses public quote APIs and refuses to overwrite files.
"""
import argparse
import concurrent.futures
import csv
import json
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

import requests
from eth_abi import decode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata

getcontext().prec = 60
OUT = ROOT / 'data/live/router-audit-2026-11-19'
STUSDS = '0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
USDC = '0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'
USDS = '0xdc035d45d973e3ec169d2276ddab16f1e407384f'
SUSDS = '0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'
SENDER = '0x00000000000000000000000000000000a70a1c19'
ORIGIN = '0x000000000000000000000000000000000000babe'
SIZES = [10000, 50000, 100000, 250000, 500000, 1000000, 2000000, 5000000]
WAD = 10 ** 18


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + '\n')


def write_csv(path, rows):
    if not rows:
        return
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def snapshot():
    return json.loads((OUT / 'snapshot.json').read_text())


def spec_for(provider, side, size):
    snap = snapshot()
    amount = size * 10 ** 6 if side == 'buy' else size * WAD * WAD // int(snap['nav_raw'])
    token_in, token_out, dec_in, dec_out = ((USDC, STUSDS, 6, 18) if side == 'buy'
                                           else (STUSDS, USDC, 18, 6))
    if provider == 'kyberswap':
        url = 'https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'
        params = {'tokenIn': token_in, 'tokenOut': token_out, 'amountIn': str(amount)}
    else:
        url = 'https://api.paraswap.io/prices'
        params = {'srcToken': token_in, 'destToken': token_out, 'srcDecimals': dec_in,
                  'destDecimals': dec_out, 'amount': str(amount), 'side': 'SELL',
                  'network': 1, 'version': '6.2', 'userAddress': SENDER, 'txOrigin': ORIGIN}
    return {'provider': provider, 'side': side, 'size_nav_equivalent_usds': size,
            'input_token': token_in, 'output_token': token_out, 'input_decimals': dec_in,
            'output_decimals': dec_out, 'input_raw': str(amount), 'normalization_block': snap['block'],
            'normalization_nav_raw': snap['nav_raw'], 'url': url, 'params': params}


def collect_one(args):
    provider, side, size = args
    path = OUT / 'quotes' / f'{provider}_{side}_{size}.json'
    if path.exists():
        return json.loads(path.read_text())
    raw = spec_for(*args)
    raw.update({'request_started_at_utc': utc_now(), 'attempts': []})
    for attempt in range(3):
        started = utc_now()
        try:
            response = requests.get(raw['url'], params=raw['params'], timeout=45,
                                    headers={'Accept': 'application/json'})
            finished = utc_now()
            try:
                body = response.json()
            except ValueError:
                body = {'non_json_body': response.text}
            evidence = {'started_at_utc': started, 'received_at_utc': finished,
                        'http_status': response.status_code, 'response': body,
                        'response_headers': dict(response.headers)}
            raw['attempts'].append(evidence)
            if response.status_code == 429 and attempt < 2:
                save_json(path.with_suffix('.pending.json'), raw)
                time.sleep([5, 15][attempt])
                continue
            raw.update(evidence)
            break
        except requests.RequestException as exc:
            raw['attempts'].append({'started_at_utc': started, 'received_at_utc': utc_now(),
                                    'transport_error': type(exc).__name__})
            raw['transport_error'] = type(exc).__name__
            break
    raw['request_finished_at_utc'] = utc_now()
    save_json(path, raw)
    pending = path.with_suffix('.pending.json')
    if pending.exists():
        pending.unlink()
    row = parse_quote(raw, path)
    print(provider, side, size, row['http_status'], row['quote_classification'],
          row['output_units_after_fee'], flush=True)
    return raw


def decimal_string(value):
    return None if value is None else format(Decimal(value), 'f')


def parse_quote(raw, path):
    body = raw.get('response', {})
    if raw['provider'] == 'kyberswap':
        route = body.get('data', {}).get('routeSummary', {})
        before, after = route.get('amountOut'), route.get('amountOut')
        gas_usd, gas = route.get('gasUsd'), route.get('gas')
        input_usd, output_usd = route.get('amountInUsd'), route.get('amountOutUsd')
        fee = route.get('extraFee')
        route_block = None
        route_summary = '; '.join(' -> '.join(h.get('exchange', '?') for h in leg)
                                  for leg in route.get('route', []))
        provider_success = body.get('code') == 0
    else:
        route = body.get('priceRoute', {})
        before = route.get('destAmount')
        after = route.get('destAmountAfterFee', before)
        gas_usd, gas = route.get('gasCostUSD'), route.get('gasCost')
        input_usd, output_usd = route.get('srcUSD'), route.get('destUSD')
        fee = {'partner': route.get('partner'), 'partnerFee': route.get('partnerFee')}
        route_block = route.get('blockNumber')
        route_summary = '; '.join(' -> '.join('+'.join(e.get('exchange', '?')
                                          for e in swap.get('swapExchanges', []))
                                 for swap in leg.get('swaps', []))
                                 for leg in route.get('bestRoute', []))
        provider_success = not body.get('error')
    input_raw = int(raw['input_raw'])
    out_raw = int(after) if after is not None else None
    input_units = Decimal(input_raw) / (10 ** raw['input_decimals'])
    output_units = Decimal(out_raw) / (10 ** raw['output_decimals']) if out_raw is not None else None
    nav = Decimal(raw['normalization_nav_raw']) / WAD
    price = ((input_units / output_units if raw['side'] == 'buy' else output_units / input_units)
             if output_units else None)
    accepted = raw.get('http_status') == 200 and provider_success and after is not None
    classification = ('api_success_not_execution_verified' if accepted else
                      'diagnostic_route_api_rejected' if after is not None else 'unavailable')
    return {'provider': raw['provider'], 'side': raw['side'],
            'size_nav_equivalent_usds': raw['size_nav_equivalent_usds'],
            'input_token': raw['input_token'], 'output_token': raw['output_token'],
            'input_raw': raw['input_raw'], 'input_units': decimal_string(input_units),
            'output_raw_before_fee': before, 'output_raw_after_fee': after,
            'output_units_after_fee': decimal_string(output_units),
            'http_status': raw.get('http_status'), 'api_success': accepted,
            'quote_classification': classification,
            'error': body.get('error') or (body.get('message') if not provider_success else None),
            'max_impact_reached': route.get('maxImpactReached'),
            'request_started_at_utc': raw.get('request_started_at_utc'),
            'received_at_utc': raw.get('received_at_utc'),
            'normalization_block': raw['normalization_block'],
            'normalization_nav_raw': raw['normalization_nav_raw'],
            'common_nav_usds_per_stusds': decimal_string(nav),
            'price_usdc_per_stusds_after_fee': decimal_string(price),
            'discount_to_common_nav_bps_assuming_usdc_usds_par':
                decimal_string((1 - price / nav) * 10000) if price else None,
            'gas_units_api_estimate': gas, 'gas_usd_api_estimate': gas_usd,
            'partner_fee_metadata': json.dumps(fee, sort_keys=True),
            'input_usd_api_metadata': input_usd, 'output_usd_api_metadata': output_usd,
            'implied_input_usd_per_token_api_metadata':
                decimal_string(Decimal(input_usd) / input_units) if input_usd and input_units else None,
            'implied_output_usd_per_token_api_metadata':
                decimal_string(Decimal(output_usd) / (Decimal(before) / 10 ** raw['output_decimals']))
                if output_usd and before and int(before) else None,
            'route_block': route_block, 'route_timestamp': route.get('timestamp'),
            'route': route_summary, 'raw_path': str(path.relative_to(ROOT))}


def summarize():
    rows = []
    for path in sorted((OUT / 'quotes').glob('*.json')):
        if path.name.endswith('.pending.json'):
            continue
        rows.append(parse_quote(json.loads(path.read_text()), path))
    write_csv(OUT / 'quote_ladder.csv', rows)
    save_json(OUT / 'quote_ladder.json', rows)
    pairs = []
    indexed = {(r['side'], r['size_nav_equivalent_usds'], r['provider']): r for r in rows}
    for side, size in sorted({(r['side'], r['size_nav_equivalent_usds']) for r in rows}):
        kyber = indexed.get((side, size, 'kyberswap'))
        velora = indexed.get((side, size, 'velora'))
        if not kyber or not velora:
            continue
        k, v = kyber['output_units_after_fee'], velora['output_units_after_fee']
        gap = (Decimal(k) / Decimal(v) - 1) * 100 if k and v and Decimal(v) else None
        before_gap = ((Decimal(kyber['output_raw_before_fee']) /
                       Decimal(velora['output_raw_before_fee']) - 1) * 100
                      if kyber['output_raw_before_fee'] and velora['output_raw_before_fee'] else None)
        assert kyber['input_raw'] == velora['input_raw'], 'Provider inputs must be identical'
        pairs.append({'side': side, 'size_nav_equivalent_usds': size, 'input_raw': kyber['input_raw'],
                      'input_units': kyber['input_units'], 'output_token': kyber['output_token'],
                      'kyber_output_after_fee_units': k, 'velora_output_after_fee_units': v,
                      'kyber_extra_output_percent_after_fees': decimal_string(gap),
                      'kyber_extra_output_percent_before_velora_partner_fee': decimal_string(before_gap),
                      'kyber_http_status': kyber['http_status'], 'velora_http_status': velora['http_status'],
                      'both_api_success': kyber['api_success'] and velora['api_success'],
                      'kyber_price_usdc_per_stusds': kyber['price_usdc_per_stusds_after_fee'],
                      'velora_price_usdc_per_stusds': velora['price_usdc_per_stusds_after_fee'],
                      'kyber_received_at_utc': kyber['received_at_utc'],
                      'velora_received_at_utc': velora['received_at_utc'],
                      'interpretation': ('two API-accepted routes; execution verification separate'
                                         if kyber['api_success'] and velora['api_success']
                                         else 'includes rejected diagnostic route; not two accepted quotes')})
    write_csv(OUT / 'quote_comparisons.csv', pairs)
    save_json(OUT / 'quote_comparisons.json', pairs)
    return rows


def route_hops(raw, path):
    """Flatten selected execution hops and nested alternative hops distinctly."""
    body = raw.get('response', {})
    base = {'provider': raw['provider'], 'side': raw['side'],
            'size_nav_equivalent_usds': raw['size_nav_equivalent_usds'],
            'api_http_status': raw.get('http_status'), 'raw_path': str(path.relative_to(ROOT))}
    result = []
    if raw['provider'] == 'kyberswap':
        route = body.get('data', {}).get('routeSummary', {})

        def walk(hop, location, selected):
            extra = hop.get('poolExtra') or {}
            result.append({**base, 'hop_id': location, 'selected_route_hop': selected,
                           'exchange': hop.get('exchange'), 'pool': hop.get('pool'),
                           'token_in': hop.get('tokenIn'), 'token_out': hop.get('tokenOut'),
                           'input_raw': hop.get('swapAmount'), 'quoted_output_raw': hop.get('amountOut'),
                           'reported_block': extra.get('blockNumber'),
                           'token_in_index': extra.get('tokenInIndex'),
                           'token_out_index': extra.get('tokenOutIndex'),
                           'underlying': extra.get('underlying', False),
                           'vault_is_deposit': extra.get('isDeposit'),
                           'router': route.get('routerAddress'),
                           'pool_extra_json': json.dumps(extra, sort_keys=True)})
            # A replacement/candidate in extra is not an additional executed hop.
            def alternatives(value, suffix):
                if isinstance(value, dict):
                    if all(k in value for k in ['pool', 'exchange', 'swapAmount', 'amountOut']):
                        walk(value, location + suffix, False)
                    else:
                        for k, v in value.items():
                            alternatives(v, suffix + '.' + k)
                elif isinstance(value, list):
                    for i, v in enumerate(value):
                        alternatives(v, suffix + f'[{i}]')
            alternatives(hop.get('extra'), '.extra')

        for i, leg in enumerate(route.get('route', [])):
            for j, hop in enumerate(leg):
                walk(hop, f'route[{i}][{j}]', True)
    else:
        route = body.get('priceRoute', {})
        for i, leg in enumerate(route.get('bestRoute', [])):
            for j, swap in enumerate(leg.get('swaps', [])):
                for k, exchange in enumerate(swap.get('swapExchanges', [])):
                    data = exchange.get('data') or {}
                    pools = exchange.get('poolAddresses', [])
                    path_data = data.get('path') or []
                    # All current Velora Curve routes have a single concrete pool.
                    # Preserve ambiguous multi-pool paths without inventing amounts.
                    pool = data.get('exchange') or (pools[0] if len(pools) == 1 else None)
                    result.append({**base, 'hop_id': f'bestRoute[{i}].swaps[{j}].swapExchanges[{k}]',
                                   'selected_route_hop': True, 'exchange': exchange.get('exchange'),
                                   'pool': pool or exchange.get('targetExchange'),
                                   'token_in': swap.get('srcToken'), 'token_out': swap.get('destToken'),
                                   'input_raw': exchange.get('srcAmount'),
                                   'quoted_output_raw': exchange.get('destAmount'),
                                   'reported_block': data.get('blockNumber', route.get('blockNumber')),
                                   'token_in_index': data.get('i'), 'token_out_index': data.get('j'),
                                   'underlying': (path_data[0].get('underlyingSwap', False)
                                                  if len(path_data) == 1 else False),
                                   'vault_is_deposit': None, 'router': route.get('contractAddress'),
                                   'pool_extra_json': json.dumps(data, sort_keys=True)})
    return result


def check_hops():
    """Requote Curve/vault hops independently; full-router execution is separate.

    maxRedeem/maxWithdraw are owner-balance limited. We retain zero-balance sender
    results AND results for a real holder chosen from quoted makers/pools, with
    that holder's actual balance. A zero sender result alone is not a liquidity
    failure. These are unmodified-state view calls, never protocol overrides.
    """
    snap = snapshot()
    rpc = ResearchRpc(timeout=30)
    rpc.verify_chain()
    hops, owners = [], {SENDER}
    for path in sorted((OUT / 'quotes').glob('*.json')):
        if path.name.endswith('.pending.json'):
            continue
        raw = json.loads(path.read_text())
        hops.extend(route_hops(raw, path))

        def makers(value):
            if isinstance(value, dict):
                if isinstance(value.get('maker'), str):
                    owners.add(value['maker'].lower())
                for v in value.values():
                    makers(v)
            elif isinstance(value, list):
                for v in value:
                    makers(v)
        makers(raw.get('response', {}))
    owners.update(h['pool'].lower() for h in hops
                  if isinstance(h['pool'], str) and len(h['pool']) == 42)
    owners.update(h['router'].lower() for h in hops if h['router'])
    cache, evidence = {}, []

    def call(to, sig, args, block, out_types=('uint256',)):
        key = (to.lower(), sig, tuple(args), block, tuple(out_types))
        if key in cache:
            return cache[key]
        payload = {'to': to, 'data': calldata(sig, args)}
        raw = rpc.req('eth_call', [payload, hex(block)])
        value = None
        if raw and raw != '0x':
            try:
                decoded = decode(list(out_types), bytes.fromhex(raw[2:]))
                value = decoded[0] if len(decoded) == 1 else list(decoded)
            except Exception:
                pass
        evidence.append({'to': to, 'signature': sig, 'args': [str(a) for a in args],
                         'block': block, 'calldata': payload['data'], 'result': raw,
                         'decoded': str(value) if value is not None else None})
        cache[key] = value
        return value

    token_metadata = []
    for token in sorted({token.lower() for hop in hops for token in [hop['token_in'], hop['token_out']]
                         if isinstance(token, str) and len(token) == 42}):
        token_metadata.append({'address': token, 'block': snap['block'],
                               'symbol': call(token, 'symbol()', [], snap['block'], ['string']),
                               'name': call(token, 'name()', [], snap['block'], ['string']),
                               'decimals': call(token, 'decimals()', [], snap['block'])})
    save_json(OUT / 'token_metadata_at_snapshot.json', token_metadata)
    rows = []
    for hop in hops:
        exchange = str(hop['exchange']).lower()
        is_curve, is_vault = 'curve' in exchange, 'erc4626' in exchange
        if not (is_curve or is_vault):
            continue
        if not hop['pool'] or len(hop['pool']) != 42 or hop['input_raw'] is None:
            continue
        amount = int(hop['input_raw'])
        reported = int(hop['reported_block'] or 0)
        scopes = [('common_snapshot', int(snap['block']))]
        if reported > 0:
            scopes.insert(0, ('provider_reported_hop_block', reported))
        for scope, block in scopes:
            pool = hop['pool']
            row = {**hop, 'check_scope': scope, 'check_block': block,
                   'onchain_output_raw': None, 'output_difference_raw': None,
                   'api_minus_onchain_output_bps': None, 'quote_method': None,
                   'status': None, 'vault_asset': None, 'vault_max_deposit_sender_raw': None,
                   'vault_max_mint_sender_raw': None, 'vault_max_redeem_sender_raw': None,
                   'vault_max_withdraw_sender_raw': None, 'real_holder': None,
                   'real_holder_balance_raw': None, 'vault_max_redeem_holder_raw': None,
                   'vault_max_withdraw_holder_raw': None, 'input_within_observed_cap': None,
                   'cap_interpretation': None}
            out = None
            if is_curve:
                if hop['token_in_index'] is None or hop['token_out_index'] is None:
                    row['status'] = 'missing_indices_not_requoted'
                    rows.append(row)
                    continue
                i, j = int(hop['token_in_index']), int(hop['token_out_index'])
                name = 'get_dy_underlying' if hop['underlying'] else 'get_dy'
                for idx_type in ['int128', 'uint256']:
                    sig = f'{name}({idx_type},{idx_type},uint256)'
                    out = call(pool, sig, [i, j, amount], block)
                    if out is not None:
                        row['quote_method'] = sig
                        break
            else:
                asset = call(pool, 'asset()', [], block, ['address'])
                row['vault_asset'] = asset
                is_deposit = hop['token_out'].lower() == pool.lower()
                expected_asset = hop['token_in'] if is_deposit else hop['token_out']
                if asset and asset.lower() != expected_asset.lower():
                    row['status'] = 'vault_asset_mismatch'
                    rows.append(row)
                    continue
                sig = 'previewDeposit(uint256)' if is_deposit else 'previewRedeem(uint256)'
                out = call(pool, sig, [amount], block)
                row['quote_method'] = sig
                for sig_name, field in [('maxDeposit', 'vault_max_deposit_sender_raw'),
                                        ('maxMint', 'vault_max_mint_sender_raw'),
                                        ('maxRedeem', 'vault_max_redeem_sender_raw'),
                                        ('maxWithdraw', 'vault_max_withdraw_sender_raw')]:
                    value = call(pool, sig_name + '(address)', [SENDER], block)
                    row[field] = str(value) if value is not None else None
                # A real holder avoids misreading zero sender shares as no liquidity.
                balances = [(call(pool, 'balanceOf(address)', [owner], block), owner)
                            for owner in sorted(owners)]
                balances = [(balance, owner) for balance, owner in balances if balance is not None]
                if balances:
                    balance, owner = max(balances)
                    row['real_holder'], row['real_holder_balance_raw'] = owner, str(balance)
                    for sig_name, field in [('maxRedeem', 'vault_max_redeem_holder_raw'),
                                            ('maxWithdraw', 'vault_max_withdraw_holder_raw')]:
                        value = call(pool, sig_name + '(address)', [owner], block)
                        row[field] = str(value) if value is not None else None
                cap = row['vault_max_deposit_sender_raw'] if is_deposit else row['vault_max_redeem_holder_raw']
                row['input_within_observed_cap'] = amount <= int(cap) if cap is not None else None
                row['cap_interpretation'] = ('maxDeposit(sender) amount bound; no state overrides' if is_deposit
                    else 'maxRedeem(real holder), balance reported; not a guarantee for router recipient')
            row['status'] = 'view_quote_returned' if out is not None else 'view_quote_failed'
            if out is not None:
                row['onchain_output_raw'] = str(out)
                if hop['quoted_output_raw'] is not None:
                    difference = int(hop['quoted_output_raw']) - out
                    row['output_difference_raw'] = str(difference)
                    row['api_minus_onchain_output_bps'] = decimal_string(
                        Decimal(difference) / out * 10000) if out else None
            rows.append(row)
    write_csv(OUT / 'route_hops.csv', hops)
    save_json(OUT / 'route_hops.json', hops)
    write_csv(OUT / 'onchain_hop_checks.csv', rows)
    save_json(OUT / 'onchain_hop_checks.json', rows)
    save_json(OUT / 'onchain_call_evidence.json', evidence)
    print('Checked', len(rows), 'Curve/ERC4626 block/hop combinations;', len(evidence), 'view calls', flush=True)
    return rows


def validate_saved():
    rows = summarize()
    seen = set()
    checks = []
    for row in rows:
        key = (row['provider'], row['side'], row['size_nav_equivalent_usds'])
        assert key not in seen
        seen.add(key)
        expected_in, expected_out = (USDC, STUSDS) if row['side'] == 'buy' else (STUSDS, USDC)
        assert row['input_token'] == expected_in and row['output_token'] == expected_out
        assert row['normalization_block'] == snapshot()['block']
        assert row['normalization_nav_raw'] == snapshot()['nav_raw']
        if row['api_success']:
            assert row['http_status'] == 200
            assert int(row['output_raw_after_fee']) > 0
        if row['http_status'] != 200 and row['output_raw_after_fee']:
            assert row['quote_classification'] == 'diagnostic_route_api_rejected'
        if row['output_raw_after_fee'] and row['output_raw_before_fee']:
            assert int(row['output_raw_after_fee']) <= int(row['output_raw_before_fee'])
    checks.extend(['unique provider/side/size records', 'exact USDC/stUSDS addresses',
                   'common pinned NAV and block across all quotes',
                   'HTTP-rejected diagnostic routes excluded from API-success classification',
                   'after-fee output does not exceed before-fee output'])
    for size in SIZES:
        for side in ['buy', 'sell']:
            for provider in ['kyberswap', 'velora']:
                assert (provider, side, size) in seen
    checks.append('all 32 required base ladder quotes retained')
    pairs = json.loads((OUT / 'quote_comparisons.json').read_text())
    assert all(len([r for r in rows if r['side'] == p['side'] and
                    r['size_nav_equivalent_usds'] == p['size_nav_equivalent_usds']]) == 2 for p in pairs)
    checks.append('every pair uses exactly equal integer inputs')
    hop_path = OUT / 'onchain_hop_checks.json'
    hop_summary = None
    if hop_path.exists():
        hops = json.loads(hop_path.read_text())
        hop_summary = {'count': len(hops), 'returned': sum(h['status'] == 'view_quote_returned' for h in hops),
                       'cap_failure_count': sum(h['input_within_observed_cap'] is False for h in hops),
                       'max_abs_quote_output_difference_bps': max(abs(Decimal(h['api_minus_onchain_output_bps'] or 0)) for h in hops)}
        hop_summary['max_abs_quote_output_difference_bps'] = decimal_string(hop_summary['max_abs_quote_output_difference_bps'])
        assert hop_summary['returned'] == hop_summary['count']
        checks.append('all saved Curve/ERC4626 hop checks returned an on-chain view quote')
    result = {'validated_at_utc': utc_now(), 'quote_count': len(rows), 'paired_size_count': len(pairs),
              'http_200_count': sum(r['http_status'] == 200 for r in rows),
              'api_rejected_diagnostic_count': sum(r['quote_classification'] == 'diagnostic_route_api_rejected' for r in rows),
              'checks_passed': checks, 'hop_checks': hop_summary,
              'execution_scope': 'This validator checks evidence consistency, not full router execution; execution/ is independently produced.'}
    save_json(OUT / 'validation.json', result)
    print('Validated', len(checks), 'data invariants', flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect', action='store_true')
    parser.add_argument('--extend', action='store_true', help='Collect bracket sizes around the reported 10%% gap')
    parser.add_argument('--check-hops', action='store_true', help='Read-only archive validation of saved hop quotes')
    parser.add_argument('--validate', action='store_true', help='Validate saved evidence without new API requests')
    args = parser.parse_args()
    if args.collect:
        # Important cases first so independent execution verification can start.
        priority = [100000, 1000000, 10000, 50000, 250000, 500000, 2000000, 5000000]
        specs = [(p, side, size) for size in priority for side in ['buy', 'sell']
                 for p in ['kyberswap', 'velora']]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for _ in pool.map(collect_one, specs):
                summarize()
    if args.extend:
        specs = [(p, side, size) for side, sizes in [('sell', [150000, 175000, 200000]),
                                                    ('buy', [2100000, 2200000])]
                 for size in sizes for p in ['kyberswap', 'velora']]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for _ in pool.map(collect_one, specs):
                summarize()
    if args.check_hops:
        check_hops()
    if args.validate:
        validate_saved()
    rows = summarize()
    print('Saved', len(rows), 'quote records', flush=True)


if __name__ == '__main__':
    main()
