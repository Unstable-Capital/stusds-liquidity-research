#!/usr/bin/env python3
"""Attribute primary stUSDS capital flows to event-level share owners, read-only."""
import csv
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc

getcontext().prec = 90
SRC = ROOT / 'data/history/stusds-shortages-2026-11-19/mechanics/events.csv'
ST = '0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
USDS = '0xdc035d45d973e3ec169d2276ddab16f1e407384f'
ZERO = '0x' + '0' * 40
WINDOWS = [('2026-10-29_2026-10-30', '2026-10-29', '2026-10-30'),
           ('2026-11-09_2026-11-10', '2026-11-09', '2026-11-10')]
TOPICS = {name: '0x' + keccak(text=sig).hex() for name, sig in [
    ('Deposit', 'Deposit(address,address,uint256,uint256)'),
    ('Withdraw', 'Withdraw(address,address,address,uint256,uint256)'),
    ('Transfer', 'Transfer(address,address,uint256)')]}


def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=2, allow_nan=False) + '\n')


def csv_save(name, rows):
    with (OUT / name).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def units(x):
    return format(Decimal(x) / 10**18, 'f')


def addr(topic):
    return '0x' + topic[-40:].lower()


def get_many(rpc, method, args):
    values = []
    for start in range(0, len(args), 100):
        part = args[start:start + 100]
        result = rpc.batch([(method, a) for a in part])
        assert all(v is not None for v in result)
        values.extend(result)
    return values


def transfers(receipt, token):
    return [{'sender': addr(l['topics'][1]), 'receiver': addr(l['topics'][2]),
             'amount_raw': str(int(l['data'], 16)), 'log_index': int(l['logIndex'], 16)}
            for l in receipt['logs'] if l['address'].lower() == token
            and l['topics'][0] == TOPICS['Transfer']]


def main():
    rpc = ResearchRpc(timeout=90)
    assert rpc.verify_chain() == 1
    original = list(csv.DictReader(SRC.open()))
    selected = []
    for name, lo, hi in WINDOWS:
        for r in original:
            if lo <= r['datetime_utc'][:10] <= hi and r['event'] in ['Deposit', 'Withdraw']:
                selected.append(dict(r, window=name))
    selected.sort(key=lambda r: (int(r['block']), int(r['transaction_index']), int(r['log_index'])))
    hashes = sorted({r['transaction_hash'] for r in selected})
    raw_receipts = get_many(rpc, 'eth_getTransactionReceipt', [[h] for h in hashes])
    raw_txs = get_many(rpc, 'eth_getTransactionByHash', [[h] for h in hashes])
    receipts, txs = dict(zip(hashes, raw_receipts)), dict(zip(hashes, raw_txs))
    for filename, data in [('receipts.json.gz', receipts), ('transactions.json.gz', txs)]:
        with gzip.open(OUT / filename, 'wt') as f:
            json.dump(data, f, allow_nan=False)
    blocks = sorted({int(r['block']) for r in selected})
    raw_headers = get_many(rpc, 'eth_getBlockByNumber', [[hex(b), False] for b in blocks])
    headers = {b: {'timestamp': int(h['timestamp'], 16), 'block_hash': h['hash']} for b, h in zip(blocks, raw_headers)}
    save('headers.json', headers)
    rows = []
    grouped = defaultdict(list)
    for r in selected:
        h, block, ix = r['transaction_hash'], int(r['block']), int(r['log_index'])
        receipt, tx = receipts[h], txs[h]
        assert receipt['status'] == '0x1' and int(receipt['blockNumber'], 16) == block
        assert receipt['blockHash'] == headers[block]['block_hash']
        assert headers[block]['timestamp'] == int(r['timestamp'])
        logs = [l for l in receipt['logs'] if int(l['logIndex'], 16) == ix]
        assert len(logs) == 1
        log = logs[0]
        assert log['address'].lower() == ST and log['topics'][0] == TOPICS[r['event']]
        assets, shares = decode(['uint256', 'uint256'], bytes.fromhex(log['data'][2:]))
        caller = addr(log['topics'][1])
        owner = addr(log['topics'][2 if r['event'] == 'Deposit' else 3])
        receiver = owner if r['event'] == 'Deposit' else addr(log['topics'][2])
        assert owner == r['owner'].lower() and assets == int(r['amount_wei']) and shares == int(r['shares_wei'])
        share_t = transfers(receipt, ST)
        usds_t = transfers(receipt, USDS)
        inp = [x for x in share_t if x['receiver'] == owner and x['sender'] != ZERO]
        payers = sorted({x['sender'] for x in usds_t if x['receiver'] == ST and x['sender'] != ZERO})
        item = {'window': r['window'], 'utc': r['datetime_utc'], 'block': block,
            'block_hash': receipt['blockHash'], 'transaction_hash': h, 'transaction_index': int(r['transaction_index']),
            'log_index': ix, 'event': r['event'], 'assets_usds': units(assets), 'assets_raw': str(assets),
            'shares_raw': str(shares), 'share_owner': owner, 'vault_caller': caller,
            'asset_receiver_or_deposit_share_receiver': receiver,
            'transaction_from': tx['from'].lower(), 'transaction_to': (tx['to'] or '').lower(),
            'usds_deposit_payers_same_transaction': ';'.join(payers),
            'share_owner_nonmint_share_receipts_same_transaction_raw': str(sum(int(x['amount_raw']) for x in inp)),
            'share_owner_nonmint_share_senders_same_transaction': ';'.join(sorted({x['sender'] for x in inp})),
            'owner_equals_vault_caller': owner == caller, 'owner_equals_receiver': owner == receiver}
        rows.append(item)
        grouped[h].append(item)
    tx_evidence = []
    for h, items in grouped.items():
        receipt = receipts[h]
        st_t, us_t = transfers(receipt, ST), transfers(receipt, USDS)
        deposits = sum(int(r['assets_raw']) for r in items if r['event'] == 'Deposit')
        withdrawals = sum(int(r['assets_raw']) for r in items if r['event'] == 'Withdraw')
        nonmint_in = sum(int(x['amount_raw']) for x in us_t if x['receiver'] == ST and x['sender'] != ZERO)
        nonburn_out = sum(int(x['amount_raw']) for x in us_t if x['sender'] == ST and x['receiver'] != ZERO)
        minted = sum(int(x['amount_raw']) for x in st_t if x['sender'] == ZERO)
        burned = sum(int(x['amount_raw']) for x in st_t if x['receiver'] == ZERO)
        assert deposits == nonmint_in and withdrawals == nonburn_out, h
        assert minted == sum(int(r['shares_raw']) for r in items if r['event'] == 'Deposit'), h
        assert burned == sum(int(r['shares_raw']) for r in items if r['event'] == 'Withdraw'), h
        expected_payers, observed_payers = defaultdict(int), defaultdict(int)
        expected_receivers, observed_receivers = defaultdict(int), defaultdict(int)
        expected_mints, observed_mints = defaultdict(int), defaultdict(int)
        expected_burns, observed_burns = defaultdict(int), defaultdict(int)
        for item in items:
            if item['event'] == 'Deposit':
                expected_payers[item['vault_caller']] += int(item['assets_raw'])
                expected_mints[item['share_owner']] += int(item['shares_raw'])
            else:
                expected_receivers[item['asset_receiver_or_deposit_share_receiver']] += int(item['assets_raw'])
                expected_burns[item['share_owner']] += int(item['shares_raw'])
        for transfer in us_t:
            if transfer['receiver'] == ST and transfer['sender'] != ZERO:
                observed_payers[transfer['sender']] += int(transfer['amount_raw'])
            if transfer['sender'] == ST and transfer['receiver'] != ZERO:
                observed_receivers[transfer['receiver']] += int(transfer['amount_raw'])
        for transfer in st_t:
            if transfer['sender'] == ZERO:
                observed_mints[transfer['receiver']] += int(transfer['amount_raw'])
            if transfer['receiver'] == ZERO:
                observed_burns[transfer['sender']] += int(transfer['amount_raw'])
        assert dict(expected_payers) == dict(observed_payers), h
        assert dict(expected_receivers) == dict(observed_receivers), h
        assert dict(expected_mints) == dict(observed_mints), h
        assert dict(expected_burns) == dict(observed_burns), h
        tx_evidence.append({'transaction_hash': h, 'window': items[0]['window'], 'block': items[0]['block'],
            'utc': items[0]['utc'], 'stusds_transfers': st_t, 'usds_transfers': us_t,
            'deposit_assets_raw': str(deposits), 'withdraw_assets_raw': str(withdrawals),
            'actual_usds_in_raw': str(nonmint_in), 'actual_usds_out_raw': str(nonburn_out),
            'share_mint_and_burn_reconciled': True})
    save('transaction_transfer_evidence.json', tx_evidence)
    accounts = defaultdict(lambda: {'deposit_raw': 0, 'withdraw_raw': 0, 'deposit_count': 0, 'withdraw_count': 0, 'hashes': set(), 'callers': set(), 'receivers': set(), 'from': set(), 'same_tx_shares': False})
    for r in rows:
        a = accounts[(r['window'], r['share_owner'])]
        k = 'deposit' if r['event'] == 'Deposit' else 'withdraw'
        a[k + '_raw'] += int(r['assets_raw']); a[k + '_count'] += 1
        a['hashes'].add(r['transaction_hash']);a['callers'].add(r['vault_caller'])
        a['receivers'].add(r['asset_receiver_or_deposit_share_receiver']);a['from'].add(r['transaction_from'])
        a['same_tx_shares'] |= int(r['share_owner_nonmint_share_receipts_same_transaction_raw']) > 0
    # Code is classified at each window's final observed event block, not today's state.
    window_ends = {name: max(r['block'] for r in rows if r['window'] == name) for name, _, _ in WINDOWS}
    code_keys = sorted({(owner, window_ends[w]) for w, owner in accounts})
    codes = get_many(rpc, 'eth_getCode', [[a, hex(b)] for a, b in code_keys])
    code_rows = []
    code_info = {}
    for (a, b), code in zip(code_keys, codes):
        kind = 'no_contract_code' if code == '0x' else 'eip7702_delegation' if code.startswith('0xef0100') else 'contract_code'
        item = {'address': a, 'block': b, 'kind': kind, 'code_bytes': (len(code) - 2) // 2,
                'keccak256': '0x' + keccak(bytes.fromhex(code[2:])).hex(),
                'delegation_target': '0x' + code[8:48] if kind == 'eip7702_delegation' else None}
        code_info[(a, b)] = item;code_rows.append(dict(item, runtime_code=code))
    save('share_owner_runtime_codes.json', code_rows)
    contributors = []
    summaries = []
    for name, lo, hi in WINDOWS:
        group = sorted([(owner, v) for (w, owner), v in accounts.items() if w == name], key=lambda x: x[1]['withdraw_raw'] - x[1]['deposit_raw'], reverse=True)
        d = sum(v['deposit_raw'] for _, v in group);w = sum(v['withdraw_raw'] for _, v in group);net = w - d
        for rank, (owner, v) in enumerate(group, 1):
            amount = v['withdraw_raw'] - v['deposit_raw']
            contributors.append({'window': name, 'rank_by_net_redemptions': rank, 'share_owner': owner,
                'code_kind': code_info[(owner, window_ends[name])]['kind'], 'code_checked_block': window_ends[name],
                'deposits_usds': units(v['deposit_raw']), 'redemptions_usds': units(v['withdraw_raw']),
                'net_redemptions_usds': units(amount), 'net_redemptions_raw': str(amount),
                'share_of_window_net_outflow_pct': format(Decimal(amount) * 100 / net, 'f'),
                'deposit_count': v['deposit_count'], 'withdraw_count': v['withdraw_count'],
                'transaction_count': len(v['hashes']), 'transaction_hashes': ';'.join(sorted(v['hashes'])),
                'vault_callers': ';'.join(sorted(v['callers'])), 'asset_or_share_receivers': ';'.join(sorted(v['receivers'])),
                'transaction_from_addresses': ';'.join(sorted(v['from'])),
                'received_nonmint_shares_in_same_transaction': v['same_tx_shares']})
        summaries.append({'window': name, 'utc_start_inclusive': lo + 'T00:00:00+00:00',
            'utc_end_exclusive': utc_next_day(hi), 'deposits_usds': units(d), 'redemptions_usds': units(w),
            'net_outflow_usds': units(net), 'share_owner_count': len(group),
            'positive_net_redeemer_count': sum(v['withdraw_raw'] > v['deposit_raw'] for _, v in group),
            'event_count': sum(v['deposit_count'] + v['withdraw_count'] for _, v in group),
            'top1_share_of_net_outflow_pct': format(Decimal(group[0][1]['withdraw_raw'] - group[0][1]['deposit_raw']) * 100 / net, 'f'),
            'top5_share_of_net_outflow_pct': format(sum(Decimal(v['withdraw_raw'] - v['deposit_raw']) for _, v in group[:5]) * 100 / net, 'f')})
    transactions = []
    for h, items in grouped.items():
        deposit = sum(int(r['assets_raw']) for r in items if r['event'] == 'Deposit')
        withdrawn = sum(int(r['assets_raw']) for r in items if r['event'] == 'Withdraw')
        transactions.append({'window': items[0]['window'], 'utc': items[0]['utc'], 'block': items[0]['block'],
            'transaction_hash': h, 'deposits_usds': units(deposit), 'redemptions_usds': units(withdrawn),
            'net_redemptions_usds': units(withdrawn - deposit),
            'share_owners': ';'.join(sorted({r['share_owner'] for r in items})),
            'vault_callers': ';'.join(sorted({r['vault_caller'] for r in items})),
            'receivers': ';'.join(sorted({r['asset_receiver_or_deposit_share_receiver'] for r in items})),
            'transaction_from': items[0]['transaction_from'], 'transaction_to': items[0]['transaction_to']})
    transactions.sort(key=lambda r: (r['window'], -Decimal(r['redemptions_usds'])))
    csv_save('events_verified.csv', rows)
    csv_save('contributors.csv', contributors)
    csv_save('transactions_ranked.csv', transactions)
    csv_save('window_totals.csv', summaries)
    safe = '0xf65475e74c1ed6d004d5240b06e3088724dfda5d'
    direct_checks = []
    for name, _, _ in WINDOWS:
        subset = [r for r in rows if r['window'] == name]
        tests = {
            'share_owner': [r for r in subset if r['share_owner'] == safe],
            'vault_caller': [r for r in subset if r['vault_caller'] == safe],
            'usds_withdraw_receiver': [r for r in subset if r['event'] == 'Withdraw' and r['asset_receiver_or_deposit_share_receiver'] == safe],
            'usds_deposit_payer': [r for r in subset if safe in r['usds_deposit_payers_same_transaction'].split(';')],
        }
        direct_checks.append({'window': name, 'events_checked': len(subset),
            'match_counts': {k: len(v) for k, v in tests.items()},
            'matching_transactions': {k: sorted({r['transaction_hash'] for r in v}) for k, v in tests.items()}})
    save('rune_safe_direct_role_check.json', {'address': safe, 'checks': direct_checks,
        'scope': 'Only this exact address and its direct ERC4626 event roles or direct USDS deposits into stUSDS. No assertion about other addresses, beneficial ownership, unrelated activity or motive.'})
    save('validation.json', {'source_csv': str(SRC.relative_to(ROOT)), 'source_sha256': hashlib.sha256(SRC.read_bytes()).hexdigest(),
        'selected_events': len(rows), 'unique_transactions': len(hashes),
        'all_original_event_fields_redecoded_from_receipts': True,
        'receipt_status_and_block_hash_checks_passed': True,
        'all_assets_reconciled_to_actual_usds_transfers': True,
        'all_shares_reconciled_to_actual_mints_and_burns': True,
        'all_payers_receivers_mint_owners_burn_owners_reconciled_per_address': True,
        'aggregation_key': 'ERC4626 share owner, not transaction sender or a natural person',
        'window_totals': summaries})
    print(json.dumps({'summary': summaries, 'verified_event_count': len(rows),
                      'unique_transaction_count': len(hashes)}, indent=2))


def utc_next_day(day):
    return datetime.fromtimestamp(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() + 86400, timezone.utc).isoformat()


if __name__ == '__main__':
    main()
