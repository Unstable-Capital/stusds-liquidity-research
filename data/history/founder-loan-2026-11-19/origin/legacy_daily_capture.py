#!/usr/bin/env python3
"""Daily end-of-UTC-day balances for all eight legacy Safe urns. Read-only."""
import csv
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from decimal import Decimal, getcontext
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.sky_collect import rpow

getcontext().prec = 90
C = json.loads((ROOT / 'data/raw/sky_chainlog.json').read_text())
SNAP = json.loads((OUT.parent / 'snapshot.json').read_text())
OWNER = SNAP['owner'].lower()
OLD = C['LOCKSTAKE_ENGINE_OLD_V1'].lower()
VAT, JUG = C['MCD_VAT'].lower(), C['MCD_JUG'].lower()
RAY, RAD, WAD = 10**27, 10**45, 10**18
START = datetime(2024, 11, 4, tzinfo=timezone.utc)
LAST = datetime(2025, 5, 18, tzinfo=timezone.utc)
RPC = ResearchRpc(timeout=90)
RAW = []
HEADERS = {}


def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def write_csv(name, rows):
    with (OUT / name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def units(value, decimals):
    return format(Decimal(value) / 10**decimals, 'f')


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def headers(blocks):
    needed = sorted(set(blocks) - HEADERS.keys())
    for start in range(0, len(needed), 150):
        part = needed[start:start + 150]
        result = RPC.batch([('eth_getBlockByNumber', [hex(b), False]) for b in part])
        for b, h in zip(part, result):
            assert h and int(h['number'], 16) == b
            HEADERS[b] = {'block': b, 'block_hash': h['hash'], 'timestamp': int(h['timestamp'], 16)}


def date_blocks(targets):
    lo, hi = 20000000, SNAP['block']
    headers([lo, hi])
    t0, t1 = HEADERS[lo]['timestamp'], HEADERS[hi]['timestamp']
    assert all(t0 <= t < t1 for t in targets)
    pending = {t: [lo, hi - 1, lo + (hi - lo) * (t - t0) // (t1 - t0)] for t in targets}
    found = {}
    while pending:
        headers({b for _, _, guess in pending.values() for b in [guess, guess + 1]})
        for t, (l, h, guess) in list(pending.items()):
            ts, next_ts = HEADERS[guess]['timestamp'], HEADERS[guess + 1]['timestamp']
            if ts <= t < next_ts:
                found[t] = guess
                del pending[t]
            elif ts > t:
                h = guess - 1
                pending[t] = [l, h, max(l, min(h, guess + (t - ts) // 12))]
            else:
                l = guess + 1
                pending[t] = [l, h, min(h, max(l, guess + (t - ts) // 12))]
    return found


def call(address, signature, args=(), types=('uint256',), block=None):
    block = SNAP['block'] if block is None else block
    data = calldata(signature, args)
    result = RPC.req('eth_call', [{'to': address, 'data': data}, hex(block)])
    assert result and result != '0x', (address, signature, block)
    d = decode(types, bytes.fromhex(result[2:]))
    RAW.append({'block': block, 'to': address, 'data': data, 'raw': result})
    return d[0] if len(d) == 1 else d


def mapping():
    count = call(OLD, 'ownerUrnsCount(address)', [OWNER])
    assert count == 8
    urns = [call(OLD, 'ownerUrns(address,uint256)', [OWNER, i], ['address']) for i in range(count)]
    assert len(set(urns)) == 8
    assert all(call(OLD, 'urnOwners(address)', [u], ['address']).lower() == OWNER for u in urns)
    logs = json.loads((OUT / 'legacy_owner_logs.json').read_text())['logs']
    open_topic = '0x' + keccak(text='Open(address,uint256,address)').hex()
    opens = {int(l['topics'][2], 16): decode(['address'], bytes.fromhex(l['data'][2:]))[0]
             for l in logs if l['topics'][0] == open_topic}
    assert opens == dict(enumerate(urns))
    ilk = call(OLD, 'ilk()', types=['bytes32'])
    assert ilk.rstrip(b'\0') == b'LSE-MKR-A'
    save('legacy_daily_urn_mapping.json', {'owner': OWNER, 'engine': OLD, 'ilk': '0x' + ilk.hex(),
        'verified_at_block': SNAP['block'], 'urns': [{'index': i, 'urn': u} for i, u in enumerate(urns)],
        'open_event_mapping_matches_current_getters': True})
    return urns, ilk


def daily_states(found, urns, ilk):
    specs = [(VAT, 'ilks(bytes32)', [ilk], ['uint256'] * 5),
             (JUG, 'ilks(bytes32)', [ilk], ['uint256'] * 2),
             (JUG, 'base()', [], ['uint256']),
             (JUG, 'drip(bytes32)', [ilk], ['uint256'])]
    specs += [(VAT, 'urns(bytes32,address)', [ilk, u], ['uint256', 'uint256']) for u in urns]
    encoded = [(a, calldata(s, args), types) for a, s, args, types in specs]
    times = sorted(found)
    rows, per_urn = [], []
    for start in range(0, len(times), 20):
        part = times[start:start + 20]
        requests = [('eth_call', [{'to': a, 'data': data}, hex(found[t])])
                    for t in part for a, data, _ in encoded]
        result = RPC.batch(requests)
        assert all(x and x != '0x' for x in result)
        for i, t in enumerate(part):
            block = found[t]
            raw = result[i * len(encoded):(i + 1) * len(encoded)]
            vals = [decode(types, bytes.fromhex(v[2:])) for v, (_, _, types) in zip(raw, encoded)]
            for v, (a, data, _) in zip(raw, encoded):
                RAW.append({'block': block, 'to': a, 'data': data, 'raw': v})
            market_art, stored_rate, _, _, _ = vals[0]
            duty, rho = vals[1]
            base, accrued = vals[2][0], vals[3][0]
            ts = HEADERS[block]['timestamp']
            assert rho <= ts
            calculated = stored_rate * rpow(base + duty, ts - rho) // RAY
            assert calculated == accrued, (block, calculated, accrued)
            cells = vals[4:]
            total_art = sum(c[1] for c in cells)
            total_ink = sum(c[0] for c in cells)
            assert total_art <= market_art and accrued >= stored_rate
            row = {'date': utc(t)[:10], 'target_utc': utc(t), 'utc': utc(ts), 'block': block,
                'block_hash': HEADERS[block]['block_hash'], 'debt_usds': units(total_art * accrued, 45),
                'stored_debt_usds': units(total_art * stored_rate, 45),
                'normalized_debt_raw': str(total_art), 'collateral_mkr': units(total_ink, 18),
                'stored_rate_ray': str(stored_rate), 'accrued_rate_ray': str(accrued),
                'duty_ray': str(duty), 'base_ray': str(base), 'rho': rho,
                'accrued_minus_stored_usds': units(total_art * (accrued - stored_rate), 45)}
            rows.append(row)
            per_urn.append({'block': block, 'urns': [{'index': j, 'ink_raw': str(c[0]), 'art_raw': str(c[1])}
                                                  for j, c in enumerate(cells)]})
        print('daily states', min(start + len(part), len(times)), '/', len(times), flush=True)
    save('legacy_daily_urn_balances.json', per_urn)
    return rows


def reconcile(rows, urns, ilk):
    receipts = json.loads((OUT / 'origin_receipts.json').read_text())
    flows = json.loads((OUT / 'legacy_draws_wipes.json').read_text())
    selected = [f for f in flows if rows[0]['block'] < f['block'] <= rows[-1]['block']]
    selected_hashes = {f['transaction_hash'] for f in selected}
    frob_sig = keccak(text='frob(bytes32,address,address,address,int256,int256)')[:4]
    frob_topic = '0x' + frob_sig.hex() + '0' * 56
    frobs = []
    for h in sorted(selected_hashes):
        receipt = receipts[h]
        assert receipt['status'] == '0x1'
        b = int(receipt['blockNumber'], 16)
        headers([b])
        assert receipt['blockHash'] == HEADERS[b]['block_hash']
        for log in receipt['logs']:
            if log['address'].lower() != VAT or log['topics'][0] != frob_topic:
                continue
            data = decode(['bytes'], bytes.fromhex(log['data'][2:]))[0]
            assert data[:4] == frob_sig
            token_ilk, urn, _, _, dink, dart = decode(['bytes32', 'address', 'address', 'address', 'int256', 'int256'], data[4:196])
            if token_ilk == ilk and urn in urns and dart:
                frobs.append({'date': utc(HEADERS[b]['timestamp'])[:10], 'block': b,
                    'transaction_hash': h, 'log_index': int(log['logIndex'], 16), 'urn': urn,
                    'urn_index': urns.index(urn), 'dart_raw': str(dart), 'dink_raw': str(dink)})
    deltas, cash = defaultdict(int), defaultdict(lambda: {'draw_raw': 0, 'wipe_raw': 0, 'event_count': 0})
    for f in frobs:
        deltas[f['date']] += int(f['dart_raw'])
    for f in selected:
        day = f['utc'][:10]
        cash[day]['draw_raw' if f['event'] == 'Draw' else 'wipe_raw'] += int(f['amount_wei'])
        cash[day]['event_count'] += 1
    reconciliation = []
    previous = 0
    for r in rows:
        day = r['date']
        art = int(r['normalized_debt_raw'])
        observed = art - previous
        expected = deltas[day]
        assert observed == expected, (day, observed, expected)
        if cash[day]['event_count'] or observed:
            reconciliation.append({'date': day, 'normalized_debt_change_raw': str(observed),
                'receipt_frob_dart_sum_raw': str(expected), 'exact_match': True,
                'draw_usds': units(cash[day]['draw_raw'], 18),
                'wipe_usds': units(cash[day]['wipe_raw'], 18),
                'net_cash_usds': units(cash[day]['draw_raw'] - cash[day]['wipe_raw'], 18),
                'cash_event_count': cash[day]['event_count']})
        previous = art
    assert int(rows[0]['normalized_debt_raw']) == 0
    write_csv('legacy_daily_flow_reconciliation.csv', reconciliation)
    save('legacy_daily_frob_evidence.json', frobs)
    return reconciliation, len(frobs), len(selected)


def main():
    assert RPC.verify_chain() == 1
    headers([SNAP['block']])
    assert HEADERS[SNAP['block']]['block_hash'] == SNAP['hash']
    urns, ilk = mapping()
    targets = list(range(int(START.timestamp()) + 86399, int(LAST.timestamp()) + 86400, 86400))
    found = date_blocks(targets)
    block_evidence = []
    for t, b in sorted(found.items()):
        assert HEADERS[b]['timestamp'] <= t < HEADERS[b + 1]['timestamp']
        block_evidence.append({'target_utc': utc(t), 'block': HEADERS[b], 'next_block': HEADERS[b + 1]})
    save('legacy_daily_blocks.json', block_evidence)
    rows = daily_states(found, urns, ilk)
    write_csv('legacy_daily_debt.csv', rows)
    recon, frob_count, event_count = reconcile(rows, urns, ilk)
    with gzip.open(OUT / 'legacy_daily_rpc.json.gz', 'wt') as f:
        json.dump(RAW, f, allow_nan=False)
    source_paths = ['legacy_owner_logs.json', 'legacy_draws_wipes.json', 'origin_receipts.json',
                    'sources/legacy_engine_verified.sol', 'sources/legacy_engine_metadata.json']
    validation = {'rows': len(rows), 'start_date': rows[0]['date'], 'end_date': rows[-1]['date'],
        'utc_eod_block_and_next_header_checked': True, 'verified_urn_count': len(urns),
        'rpc_calls': len(RAW), 'jug_drip_matches_rpow_all_days': True,
        'normalized_daily_changes_match_receipt_frob_exactly': True,
        'cash_event_count': event_count, 'nonzero_frob_count': frob_count,
        'days_with_cash_flows': [x['date'] for x in recon],
        'no_normalized_debt_changes_on_other_days': True,
        'amount_units': 'Absolute USDS token units. No division by one million.',
        'final_day': rows[-1],
        'source_hashes': {p: hashlib.sha256((OUT / p).read_bytes()).hexdigest() for p in source_paths}}
    save('legacy_daily_validation.json', validation)
    for p in ['legacy_daily_blocks.json', 'legacy_daily_urn_balances.json', 'legacy_daily_frob_evidence.json', 'legacy_daily_validation.json']:
        json.loads((OUT / p).read_text(), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    print(json.dumps(validation, indent=2))


if __name__ == '__main__':
    main()
