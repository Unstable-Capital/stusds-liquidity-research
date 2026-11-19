#!/usr/bin/env python3
"""Pinned public-address attribution evidence. Read-only, no identity inference."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

from common.research_rpc import ResearchRpc
from common.rpc import calldata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SNAP = json.loads((HERE.parent / 'snapshot.json').read_text())
BLOCK = SNAP['block']
SAFE = '0xf65475e74c1ed6d004d5240b06e3088724dfda5d'
OTHER_OAK_WALLET = '0x06bf1e959edad7e1f7003a9fa122233f1bd22f34'
ENGINE = '0xce01c90de7fd1bcfa39e237fe6d8d9f569e8a6a3'
REGISTRY = '0x00000000000c2e074ec69a0dfb2997ba6c7d2e1e'
UNIVERSAL_RESOLVER = '0xeeeeeeee14d718c2b47d9923deab1335e144eeee'
TX = '0xe9613b5b7b564f6bcba047ae1e19dd2403845a7b2dd4072994e6597be05915e9'
R = ResearchRpc()
RAW = []


def save(name, data):
    (HERE / name).write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')


def norm(value):
    if isinstance(value, bytes):
        return '0x' + value.hex()
    if isinstance(value, (tuple, list)):
        return [norm(v) for v in value]
    if isinstance(value, dict):
        return {k: norm(v) for k, v in value.items()}
    return value


def call(address, signature, args=(), types=('uint256',), block=BLOCK):
    data = calldata(signature, args)
    raw = R.req('eth_call', [{'to': address, 'data': data}, hex(block)])
    value = None
    if raw and raw != '0x':
        d = decode(types, bytes.fromhex(raw[2:]))
        value = d[0] if len(d) == 1 else d
    RAW.append({'address': address, 'signature': signature, 'args': norm(args),
                'calldata': data, 'block': block, 'raw': raw, 'decoded': norm(value)})
    return value


def namehash(name):
    node = bytes(32)
    for label in reversed(name.split('.')):
        node = keccak(node + keccak(text=label))
    return node


def ens(name):
    node = namehash(name)
    resolver = call(REGISTRY, 'resolver(bytes32)', [node], ['address'])
    owner = call(REGISTRY, 'owner(bytes32)', [node], ['address'])
    addr = call(resolver, 'addr(bytes32)', [node], ['address'])
    dns = b''.join(bytes([len(label)]) + label.encode() for label in name.split('.')) + b'\x00'
    request = bytes.fromhex(calldata('addr(bytes32)', [node])[2:])
    result, authoritative_resolver = call(UNIVERSAL_RESOLVER, 'resolve(bytes,bytes)',
                                         [dns, request], ['bytes', 'address'])
    authoritative_addr = decode(['address'], result)[0]
    assert authoritative_addr.lower() == addr.lower()
    return {'name': name, 'namehash': '0x' + node.hex(), 'resolver': resolver,
            'registry_owner': owner, 'resolved_address': authoritative_addr,
            'v1_record_address': addr, 'universal_resolver': UNIVERSAL_RESOLVER,
            'authoritative_resolver_returned_by_universal': authoritative_resolver,
            'universal_resolver_record_raw': norm(result)}


def main():
    HERE.mkdir(parents=True, exist_ok=True)
    assert R.verify_chain() == 1
    header = R.req('eth_getBlockByNumber', [hex(BLOCK), False])
    assert header['hash'].lower() == SNAP.get('block_hash', SNAP.get('hash')).lower()
    en = ens('rune.eth')
    assert en['resolved_address'].lower() == SAFE
    owners = call(SAFE, 'getOwners()', types=['address[]'])
    threshold = call(SAFE, 'getThreshold()')
    version = call(SAFE, 'VERSION()', types=['string'])
    master = call(SAFE, 'masterCopy()', types=['address'])
    modules = call(SAFE, 'getModulesPaginated(address,uint256)',
                   ['0x0000000000000000000000000000000000000001', 100], ['address[]', 'address'])
    assert modules is not None and modules[1] == '0x0000000000000000000000000000000000000001'
    assert len(owners) == 5 and threshold == 3
    count = call(ENGINE, 'ownerUrnsCount(address)', [SAFE])
    vat = call(ENGINE, 'vat()', types=['address'])
    ilk = call(ENGINE, 'ilk()', types=['bytes32'])
    urns = []
    for i in range(count):
        urn = call(ENGINE, 'ownerUrns(address,uint256)', [SAFE, i], ['address'])
        reverse = call(ENGINE, 'urnOwners(address)', [urn], ['address'])
        ink, art = call(vat, 'urns(bytes32,address)', [ilk, urn], ['uint256', 'uint256'])
        assert reverse.lower() == SAFE
        urns.append({'index': i, 'urn': urn, 'owner': reverse,
                     'ink_sky_raw': str(ink), 'art_raw': str(art)})
    assert count == 4
    other_count = call(ENGINE, 'ownerUrnsCount(address)', [OTHER_OAK_WALLET])
    other_code = R.req('eth_getCode', [OTHER_OAK_WALLET, hex(BLOCK)])
    receipt = R.req('eth_getTransactionReceipt', [TX])
    transaction = R.req('eth_getTransactionByHash', [TX])
    assert receipt and receipt['status'] == '0x1'
    save('protos_oct26_transaction.json', transaction)
    save('protos_oct26_receipt.json', receipt)
    topic = '0x' + keccak(text='Draw(address,uint256,address,uint256)').hex()
    draws = []
    for log in receipt['logs']:
        if log['address'].lower() == ENGINE and log['topics'][0].lower() == topic:
            owner = '0x' + log['topics'][1][-40:]
            index = int(log['topics'][2], 16)
            to, amount = decode(['address', 'uint256'], bytes.fromhex(log['data'][2:]))
            draws.append({'owner': owner, 'urn_index': index, 'recipient': to,
                          'usds_raw': str(amount), 'log_index': int(log['logIndex'], 16)})
    assert len(draws) == 1 and draws[0]['owner'].lower() == SAFE
    assert int(draws[0]['usds_raw']) == 1000000 * 10**18
    txblock = int(receipt['blockNumber'], 16)
    txheader = R.req('eth_getBlockByNumber', [hex(txblock), False])
    save('onchain_summary.json', {
        'snapshot': SNAP, 'retrieved_utc': datetime.now(timezone.utc).isoformat(),
        'safe': SAFE, 'ens': en, 'safe_version': version, 'safe_implementation': master,
        'safe_threshold': threshold, 'safe_owner_addresses': owners,
        'safe_modules': modules[0], 'engine': ENGINE, 'vat': vat, 'ilk': norm(ilk),
        'urn_count': count, 'urns': urns,
        'other_wallet_explicitly_linked_by_oak': {'address': OTHER_OAK_WALLET,
            'current_engine_urn_count': other_count, 'has_contract_code': other_code != '0x',
            'included_in_reported_safe_loan': False},
        'protos_linked_draw': {'hash': TX, 'block': txblock, 'block_hash': receipt['blockHash'],
            'utc': datetime.fromtimestamp(int(txheader['timestamp'], 16), timezone.utc).isoformat(),
            'transaction_to': transaction['to'], 'transaction_from': transaction['from'], 'draws': draws},
        'interpretation': 'ENS resolution and urn ownership are verified on-chain. A natural-person attribution is an external public-reporting claim. Safe signer addresses are not independently identified people.'})
    save('rpc_evidence.json', RAW)
    source = ROOT / 'data/raw/sky_sources/LockstakeEngine.sol'
    assert source.exists(), ROOT
    save('validation.json', {'chain_id_1': True, 'snapshot_hash_checked': True,
        'rune_eth_resolves_to_reported_safe': True, 'all_four_owner_reverse_mappings_match': True,
        'protos_linked_transaction_success': True, 'protos_linked_draw_owner_matches_safe': True,
        'protos_linked_draw_is_exactly_1m_usds': True, 'read_only': True,
        'engine_source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'engine_source_url': 'https://github.com/sky-ecosystem/lockstake/blob/e389dc18fa21b5ae460714522a9f484d0b1b9f30/src/LockstakeEngine.sol'})
    print(json.dumps({'block': BLOCK, 'ens': en, 'urns': urns, 'threshold': threshold,
                      'module_count': len(modules[0]), 'draws': draws}, indent=2))


if __name__ == '__main__':
    main()
