#!/usr/bin/env python3
"""Label only source-verified runtime code and retain intermediary transfer evidence."""
import csv
import gzip
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata


def main():
    contributors = list(csv.DictReader((OUT / 'contributors.csv').open()))
    events = list(csv.DictReader((OUT / 'events_verified.csv').open()))
    code_rows = json.loads((OUT / 'share_owner_runtime_codes.json').read_text())
    addresses = sorted({r['share_owner'] for r in contributors
                        if int(r['rank_by_net_redemptions']) <= 10 and r['code_kind'] == 'contract_code'})
    records, calls = [], []
    rpc = ResearchRpc()
    for addr in addresses:
        path = OUT / f'source_{addr}.json.gz'
        if not path.exists():
            url = f'https://sourcify.dev/server/v2/contract/1/{addr}?fields=compilation,runtimeBytecode,sources'
            r = requests.get(url, timeout=30)
            try:
                response = r.json()
            except ValueError:
                response = {'body_prefix': r.text[:300]}
            with gzip.open(path, 'wt') as f:
                json.dump({'url': url, 'status': r.status_code, 'response': response}, f)
        raw = json.load(gzip.open(path, 'rt'))
        value = raw.get('response', {})
        runtime = value.get('runtimeBytecode', {}).get('onchainBytecode')
        own_codes = [r for r in code_rows if r['address'] == addr]
        verified = raw['status'] == 200 and value.get('runtimeMatch') in ['match', 'exact_match']
        runtime_matches = bool(runtime) and all(r['runtime_code'].lower() == runtime.lower() for r in own_codes)
        if verified:
            assert runtime_matches
        event_blocks = sorted({int(r['block']) for r in events if r['share_owner'] == addr})
        historical_code_results = []
        if verified:
            historical_codes = rpc.batch([('eth_getCode', [addr, hex(b)]) for b in event_blocks])
            assert all(c and c.lower() == runtime.lower() for c in historical_codes)
            historical_code_results = [{'block': b, 'matches_verified_runtime': True} for b in event_blocks]
        record = {'address': addr, 'source_url': raw['url'], 'http_status': raw['status'],
            'source_contract_name': value.get('compilation', {}).get('name') if verified else None,
            'fully_qualified_name': value.get('compilation', {}).get('fullyQualifiedName') if verified else None,
            'source_runtime_verification': value.get('runtimeMatch'),
            'matches_runtime_at_observed_historical_blocks': runtime_matches,
            'runtime_checked_blocks': [r['block'] for r in own_codes],
            'observed_event_block_runtime_checks': historical_code_results,
            'source_verified_at': value.get('verifiedAt'),
            'saved_source_sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        if record['source_contract_name'] == 'GnosisSafeProxy':
            b = event_blocks[0]
            values = rpc.call_many([(addr, 'masterCopy()', [], ['address']),
                                   (addr, 'getThreshold()', [], ['uint256'])], b)
            record.update(safe_implementation=values[0], safe_threshold=values[1])
            for sig, result in zip(['masterCopy()', 'getThreshold()'], values):
                calls.append({'address': addr, 'block': b, 'calldata': calldata(sig), 'decoded': result})
        records.append(record)
    (OUT / 'contract_labels.json').write_text(json.dumps({'reviewed_utc': datetime.now(timezone.utc).isoformat(),
        'records': records, 'additional_getter_calls': calls,
        'policy': 'Names come only from verified source whose on-chain runtime matches historical local-archive code. No person or motive labels.'}, indent=2) + '\n')
    transfers = {r['transaction_hash']: r for r in json.loads((OUT / 'transaction_transfer_evidence.json').read_text())}
    share_sources = []
    for event in events:
        if event['event'] != 'Withdraw':
            continue
        tr = transfers[event['transaction_hash']]['stusds_transfers']
        for t in tr:
            if t['receiver'] == event['share_owner'] and t['sender'] != '0x' + '0' * 40:
                share_sources.append({'window': event['window'], 'utc': event['utc'],
                    'transaction_hash': event['transaction_hash'], 'share_owner': event['share_owner'],
                    'immediate_share_sender': t['sender'], 'shares_raw': t['amount_raw'],
                    'transfer_log_index': t['log_index'], 'withdraw_log_index': int(event['log_index']),
                    'transfer_precedes_withdraw_event': t['log_index'] < int(event['log_index'])})
    with (OUT / 'same_transaction_share_sources.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(share_sources[0]))
        w.writeheader(); w.writerows(share_sources)
    print(json.dumps({'verified_names': [(r['address'], r['source_contract_name']) for r in records],
                      'same_transaction_share_transfer_rows': len(share_sources)}, indent=2))


if __name__ == '__main__':
    main()
