"""Capture lifetime stUSDS cash-flow and configuration evidence, read-only.

Run from the repository root with .venv/bin/python followed by this path.
All files written by this module are confined to its own directory.
"""
import csv
import gzip
import hashlib
import json
import sys
sys.dont_write_bytecode = True
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
from eth_abi import decode
from eth_utils import keccak
from common.research_rpc import ResearchRpc

getcontext().prec = 90
FIRST = 23517637
SNAPSHOT = json.loads((HERE.parent / 'snapshot.json').read_text())
LAST = SNAPSHOT['block']
PRIOR = (Path(__file__).resolve().parents[4] / 'data/history/stusds-drain-lifecycle-2026-11-20/attribution/raw')
C = json.loads((ROOT / 'data/raw/sky_chainlog.json').read_text())
ILK = b'LSEV2-SKY-A'.ljust(32, b'\0')
WAD, RAY, RAD = 10**18, 10**27, 10**45


def topic(signature): return '0x' + keccak(text=signature).hex()
def note_topic(signature): return '0x' + keccak(text=signature)[:4].hex() + '00' * 28
def utc(timestamp): return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()
def decimal(value, scale=18): return str(Decimal(value) / 10**scale)
def text32(value): return value.rstrip(b'\0').decode(errors='replace')
def address(value): return '0x' + value[-40:].lower()


def dump(name, value):
    (HERE / name).write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def csvwrite(name, rows):
    if not rows:
        (HERE / name).write_text('block,timestamp,utc,event,transaction_hash,transaction_index,log_index\n')
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    path=HERE/name
    temporary=path.with_suffix('.csv.tmp')
    with temporary.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


# Each event retains exact raw values. USDS flows are never mixed with SKY units.
EVENTS = {
    'Deposit(address,address,uint256,uint256)': ('Deposit', ['uint256', 'uint256'], 'USDS', 0),
    'Withdraw(address,address,address,uint256,uint256)': ('Withdraw', ['uint256', 'uint256'], 'USDS', 0),
    'Cut(uint256,uint256,uint256)': ('Cut', ['uint256'] * 3, 'USDS', 0),
    'Drip(uint256,uint256)': ('Drip', ['uint256'] * 2, 'USDS', 1),
    'Draw(address,uint256,address,uint256)': ('Draw', ['address', 'uint256'], 'USDS', 1),
    'Wipe(address,uint256,uint256)': ('Wipe', ['uint256'], 'USDS', 0),
    'OnKick(address,uint256)': ('OnKick', ['uint256'], 'SKY', 0),
    'OnTake(address,address,uint256)': ('OnTake', ['uint256'], 'SKY', 0),
    'OnRemove(address,uint256,uint256,uint256)': ('OnRemove', ['uint256'] * 3, 'SKY', 0),
}
EVENT_MAP = {topic(sig): (sig, *spec) for sig, spec in EVENTS.items()}
GOV = {
    'File(bytes32,uint256)': ('FileUint', ['uint256']),
    'File(bytes32,address)': ('FileAddress', ['address']),
    'Rely(address)': ('Rely', []),
    'Deny(address)': ('Deny', []),
    'Upgraded(address)': ('Upgraded', []),
    'Set(uint256,uint256,uint256,uint256)': ('Set', ['uint256'] * 4),
}
GOV_MAP = {topic(sig): (sig, *spec) for sig, spec in GOV.items()}
CLIP = {
    'Kick(uint256,uint256,uint256,uint256,address,address,uint256)': ('Kick', ['uint256'] * 4),
    'Take(uint256,uint256,uint256,uint256,uint256,uint256,address)': ('Take', ['uint256'] * 5),
    'Redo(uint256,uint256,uint256,uint256,address,address,uint256)': ('Redo', ['uint256'] * 4),
    'Yank(uint256)': ('Yank', ['uint256']),
}
CLIP_MAP = {topic(sig): (sig, *spec) for sig, spec in CLIP.items()}
NOTES = {
    'frob(bytes32,address,address,address,int256,int256)': ('Frob', ['bytes32', 'address', 'address', 'address', 'int256', 'int256']),
    'grab(bytes32,address,address,address,int256,int256)': ('Grab', ['bytes32', 'address', 'address', 'address', 'int256', 'int256']),
    'fold(bytes32,address,int256)': ('Fold', ['bytes32', 'address', 'int256']),
    'file(bytes32,bytes32,uint256)': ('FileIlk', ['bytes32', 'bytes32', 'uint256']),
    'file(bytes32,uint256)': ('FileGlobal', ['bytes32', 'uint256']),
}
NOTE_MAP = {note_topic(sig): (sig, *spec) for sig, spec in NOTES.items()}


def requests():
    gov = list(GOV_MAP)
    return [
        ('stusds', C['STUSDS'], [list(EVENT_MAP)[:4] + gov]),
        ('engine', C['LOCKSTAKE_ENGINE'], [list(EVENT_MAP)[4:] + gov]),
        ('clip', C['LOCKSTAKE_CLIP'], [list(CLIP_MAP) + gov]),
        ('setter', C['STUSDS_RATE_SETTER'], [gov]),
        ('vat_ilk', C['MCD_VAT'], [list(NOTE_MAP)[:-1], '0x' + ILK.hex()]),
        ('jug_ilk', C['MCD_JUG'], [[note_topic('file(bytes32,bytes32,uint256)')], None, '0x' + ILK.hex()]),
        ('jug_global', C['MCD_JUG'], [[note_topic('file(bytes32,uint256)')]]),
    ]


def fetch_logs():
    jobs = []
    groups = {}
    bases = {}
    (HERE / 'raw').mkdir(exist_ok=True)
    for name, contract, topics in requests():
        path = HERE / 'raw' / f'{name}_logs.json.gz'
        prior_path = PRIOR / f'{name}_logs.json.gz'
        prior = json.loads(gzip.decompress(prior_path.read_bytes()))
        assert prior['first_block'] == FIRST and prior['last_block'] < LAST and prior['topics'] == topics
        bases[name] = dict(path=str(prior_path),sha256=hashlib.sha256(prior_path.read_bytes()).hexdigest(),last_block=prior['last_block'])
        if path.exists():
            value = json.loads(gzip.decompress(path.read_bytes()))
            assert value['first_block'] == FIRST and value['last_block'] == LAST
            if value['topics']==topics:
                assert value['prior_source'] == bases[name]
                groups[name] = prior['logs'] + value['logs']
                continue
            path.unlink()
        groups[name] = list(prior['logs'])
        for lo in range(prior['last_block']+1, LAST + 1, 100000):
            jobs.append((name, contract, topics, lo, min(lo + 99999, LAST)))

    def get(job):
        name, contract, topics, lo, hi = job
        rpc = ResearchRpc(timeout=120)
        query = dict(address=contract, topics=topics, fromBlock=hex(lo), toBlock=hex(hi))
        result = rpc.req('eth_getLogs', [query])
        assert result is not None, (name, lo, hi)
        return name, result

    with ThreadPoolExecutor(max_workers=8) as pool:
        for n, (name, events) in enumerate(pool.map(get, jobs), 1):
            groups[name].extend(events)
            if n % 25 == 0:
                print('log batches', n, '/', len(jobs), flush=True)
    for name, contract, topics in requests():
        path = HERE / 'raw' / f'{name}_logs.json.gz'
        groups[name].sort(key=lambda e: (int(e['blockNumber'], 16), int(e['logIndex'], 16)))
        if not path.exists():
            value = dict(first_block=FIRST, last_block=LAST, address=contract, topics=topics,
                         prior_source=bases[name],logs=[e for e in groups[name] if int(e['blockNumber'],16)>bases[name]['last_block']])
            path.write_bytes(gzip.compress(json.dumps(value, separators=(',', ':')).encode(), mtime=0))
    return groups


def headers_for(blocks):
    path = HERE / 'headers.json.gz'
    initial = path if path.exists() else PRIOR.parent / 'headers.json.gz'
    headers = json.loads(gzip.decompress(initial.read_bytes())) if initial.exists() else {}
    missing = sorted(set(blocks) - {int(b) for b in headers})

    def get(batch):
        rpc = ResearchRpc(timeout=120)
        values = rpc.batch([('eth_getBlockByNumber', [hex(b), False]) for b in batch])
        assert all(values)
        return {str(b): dict(timestamp=int(v['timestamp'], 16), hash=v['hash']) for b, v in zip(batch, values)}

    with ThreadPoolExecutor(max_workers=8) as pool:
        for result in pool.map(get, [missing[p:p+200] for p in range(0, len(missing), 200)]):
            headers.update(result)
    path.write_bytes(gzip.compress(json.dumps(headers, separators=(',', ':')).encode(), mtime=0))
    return headers


def decode_logs(groups):
    blocks = {int(e['blockNumber'], 16) for events in groups.values() for e in events}
    headers = headers_for(blocks | {FIRST-1, FIRST, LAST})
    assert headers[str(LAST)]['hash'] == SNAPSHOT['block_hash']
    flows, governance, vat, auctions = [], [], [], []
    for group, raw in groups.items():
        for e in raw:
            block, t0 = int(e['blockNumber'], 16), e['topics'][0]
            h = headers[str(block)]
            assert e['blockHash'] == h['hash']
            row = dict(block=block, timestamp=h['timestamp'], utc=utc(h['timestamp']), contract=e['address'],
                       source_group=group, transaction_hash=e['transactionHash'],
                       transaction_index=int(e['transactionIndex'], 16), log_index=int(e['logIndex'], 16),
                       transaction_url='https://etherscan.io/tx/' + e['transactionHash'])
            data = bytes.fromhex(e['data'][2:])
            if t0 in EVENT_MAP:
                sig, kind, types, token, index = EVENT_MAP[t0]
                vals = decode(types, data)
                row.update(event=kind, token=token, amount_raw=str(vals[index]),
                           amount_usds=decimal(vals[index]) if token == 'USDS' else '',
                           amount_sky=decimal(vals[index]) if token == 'SKY' else '')
                if kind in ['Deposit', 'Withdraw']:
                    row.update(caller=address(e['topics'][1]),
                               owner=address(e['topics'][2 if kind == 'Deposit' else 3]),
                               receiver=address(e['topics'][2]), shares_raw=str(vals[1]))
                elif kind in ['Draw', 'Wipe']:
                    row.update(owner=address(e['topics'][1]), urn_index=int(e['topics'][2], 16))
                    if kind == 'Draw': row['receiver'] = vals[0]
                elif kind in ['OnKick', 'OnTake', 'OnRemove']:
                    row['urn'] = address(e['topics'][1])
                    if kind == 'OnTake': row['receiver'] = address(e['topics'][2])
                    if kind == 'OnRemove': row.update(burn_sky_raw=str(vals[1]), refund_sky_raw=str(vals[2]))
                elif kind == 'Drip': row['chi_ray'] = str(vals[0])
                elif kind == 'Cut': row.update(old_chi_ray=str(vals[1]), new_chi_ray=str(vals[2]))
                flows.append(row)
            elif t0 in GOV_MAP:
                sig, kind, types = GOV_MAP[t0]
                vals = decode(types, data) if types else []
                row.update(event=kind, signature=sig)
                if kind.startswith('File'):
                    row.update(parameter=text32(bytes.fromhex(e['topics'][1][2:])), value_raw=str(vals[0]))
                elif kind == 'Set':
                    row.update(str_bps=str(vals[0]), duty_bps=str(vals[1]), line_rad=str(vals[2]), cap_wei=str(vals[3]))
                else: row['address_value'] = address(e['topics'][1])
                governance.append(row)
            elif t0 in CLIP_MAP:
                sig, kind, types = CLIP_MAP[t0]
                vals = decode(types, data)
                row.update(event=kind, signature=sig, values_raw=json.dumps(list(map(str, vals))))
                if kind != 'Yank': row['auction_id'] = int(e['topics'][1], 16)
                auctions.append(row)
            elif t0 in NOTE_MAP:
                sig, kind, types = NOTE_MAP[t0]
                calldata = decode(['bytes'], data)[0]
                vals = decode(types, calldata[4:4+32*len(types)])
                row.update(event=kind, signature=sig,
                           caller='' if group=='vat_ilk' else address(e['topics'][1]))
                if kind == 'FileGlobal':
                    row.update(parameter=text32(vals[0]), value_raw=str(vals[1]))
                    governance.append(row)
                elif kind == 'FileIlk':
                    assert vals[0] == ILK
                    row.update(parameter=text32(vals[1]), value_raw=str(vals[2]))
                    governance.append(row)
                elif kind in ['Frob', 'Grab']:
                    assert vals[0] == ILK
                    row.update(urn=vals[1], collateral_counterparty=vals[2], debt_counterparty=vals[3],
                               dink_raw=str(vals[4]), dart_raw=str(vals[5]))
                    vat.append(row)
                elif kind == 'Fold':
                    assert vals[0] == ILK
                    row.update(receiver=vals[1], rate_delta_raw=str(vals[2]))
                    vat.append(row)
            else: raise AssertionError((group, t0))
    for name, rows in [('events.csv', flows), ('governance_events.csv', governance),
                       ('vat_events.csv', vat), ('auction_events.csv', auctions)]:
        rows.sort(key=lambda r: (r['block'], r['log_index']))
        csvwrite(name, rows)
    dump('event_manifest.json', dict(first_block=FIRST, last_block=LAST, snapshot=SNAPSHOT,
         event_counts=dict(Counter(r['event'] for r in flows)), governance_counts=dict(Counter(r['event'] for r in governance)),
         vat_counts=dict(Counter(r['event'] for r in vat)), auction_counts=dict(Counter(r['event'] for r in auctions)),
         raw_files=[dict(path=str(p.relative_to(ROOT)), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                    for p in sorted((HERE / 'raw').glob('*.gz'))],
         schema_notes=['amount_raw is an exact integer in USDS wei when token=USDS and SKY wei when token=SKY',
                       'Drip is realized supplier yield and must not be added to virtual asset accrual a second time',
                       'OnKick is pledged SKY, not USDS principal. Auction principal is read from Clipper Due and Vat state',
                       'All timestamps and hashes are verified against canonical archive headers']))
    print('event ledger ready', len(flows), 'flows', len(governance), 'configuration logs', len(vat), 'Vat logs', len(auctions), 'auction logs', flush=True)


if __name__ == '__main__':
    ResearchRpc().verify_chain()
    decode_logs(fetch_logs())
