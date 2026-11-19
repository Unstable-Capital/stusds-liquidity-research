"""Pinned stUSDS balance sheet and recent physical-token/credit flows.

Read-only archive calls, without state overrides, transactions, or external APIs.
Run .venv/bin/python data/history/stusds-shortages-2026-11-19/mechanics/collect.py.
"""
import csv
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D, getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from eth_abi import decode
from eth_utils import keccak
from common.research_rpc import ResearchRpc
from scripts.sky_collect import rpow, logs

getcontext().prec = 80
OUT = Path(__file__).resolve().parent
END = 26446481
PRIOR = 26424638
WAD, RAY, RAD = 10**18, 10**27, 10**45
ILK = b'LSEV2-SKY-A'.ljust(32, b'\0')
MORPHO = '0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb'
C = json.loads((ROOT / 'data/raw/sky_chainlog.json').read_text())


def serial(value):
    if isinstance(value, bytes): return '0x' + value.hex()
    if isinstance(value, D): return str(value)
    if isinstance(value, (list, tuple)): return [serial(v) for v in value]
    if isinstance(value, dict): return {k: serial(v) for k, v in value.items()}
    return value


def save(name, value):
    (OUT / name).write_text(json.dumps(serial(value), indent=2, allow_nan=False) + '\n')


def write_csv(name, rows):
    if not rows: return
    with (OUT / name).open('w', newline='') as stream:
        fields = list(dict.fromkeys(k for row in rows for k in row))
        writer = csv.DictWriter(stream, fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def topic(signature): return '0x' + keccak(text=signature).hex()
def address_topic(address): return '0x' + address[2:].lower().zfill(64)
def units(raw, decimals=18): return D(raw) / 10**decimals
def utc(timestamp): return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def state(rpc, block):
    def q(name, key, signature, args=(), types=('uint256',)):
        return name, C.get(key, key), signature, args, types
    queries = [
        q('asset', 'STUSDS', 'asset()', types=['address']),
        q('engine_usds', 'LOCKSTAKE_ENGINE', 'usds()', types=['address']),
        q('engine_sky', 'LOCKSTAKE_ENGINE', 'sky()', types=['address']),
        q('engine_usds_join', 'LOCKSTAKE_ENGINE', 'usdsJoin()', types=['address']),
        q('engine_ilk', 'LOCKSTAKE_ENGINE', 'ilk()', types=['bytes32']),
        q('stusds_ilk', 'STUSDS', 'ilk()', types=['bytes32']),
        q('stusds_clip', 'STUSDS', 'clip()', types=['address']),
        q('stusds_usds_join', 'STUSDS', 'usdsJoin()', types=['address']),
        q('stusds_vow', 'STUSDS', 'vow()', types=['address']),
        q('stusds_implementation', 'STUSDS', 'getImplementation()', types=['address']),
        q('stusds_shares', 'STUSDS', 'totalSupply()'),
        q('stusds_assets', 'STUSDS', 'totalAssets()'),
        q('stusds_chi', 'STUSDS', 'chi()'), q('stusds_rho', 'STUSDS', 'rho()'), q('stusds_str', 'STUSDS', 'str()'),
        q('stusds_cap', 'STUSDS', 'cap()'), q('stusds_max_line', 'STUSDS', 'line()'),
        q('stusds_usds_balance', 'USDS', 'balanceOf(address)', [C['STUSDS']]),
        q('stusds_sky_balance', 'SKY', 'balanceOf(address)', [C['STUSDS']]),
        q('stusds_nav', 'STUSDS', 'convertToAssets(uint256)', [WAD]),
        q('holder_balance', 'STUSDS', 'balanceOf(address)', [MORPHO]),
        q('holder_max_withdraw', 'STUSDS', 'maxWithdraw(address)', [MORPHO]),
        q('holder_max_redeem', 'STUSDS', 'maxRedeem(address)', [MORPHO]),
        q('stusds_max_deposit', 'STUSDS', 'maxDeposit(address)', [MORPHO]),
        q('vat_ilk', 'MCD_VAT', 'ilks(bytes32)', [ILK], ['uint256'] * 5),
        q('jug_ilk', 'MCD_JUG', 'ilks(bytes32)', [ILK], ['uint256'] * 2), q('jug_base', 'MCD_JUG', 'base()'),
        q('vat_live', 'MCD_VAT', 'live()'), q('vat_global_line', 'MCD_VAT', 'Line()'), q('vat_total_debt', 'MCD_VAT', 'debt()'),
        q('spot_ilk', 'MCD_SPOT', 'ilks(bytes32)', [ILK], ['address', 'uint256']), q('spot_par', 'MCD_SPOT', 'par()'),
        q('clip_due', 'LOCKSTAKE_CLIP', 'Due()'), q('clip_stopped', 'LOCKSTAKE_CLIP', 'stopped()'),
        q('clip_kicks', 'LOCKSTAKE_CLIP', 'kicks()'), q('clip_count', 'LOCKSTAKE_CLIP', 'count()'),
        q('clip_cuttee', 'LOCKSTAKE_CLIP', 'cuttee()', types=['address']),
        q('dog_live', 'MCD_DOG', 'live()'), q('dog_ilk', 'MCD_DOG', 'ilks(bytes32)', [ILK], ['address', 'uint256', 'uint256', 'uint256']),
        q('lssky_supply', 'LOCKSTAKE_SKY', 'totalSupply()'), q('engine_sky_balance', 'SKY', 'balanceOf(address)', [C['LOCKSTAKE_ENGINE']]),
        q('oracle_cap', 'LOCKSTAKE_ORACLE', 'cap()'),
        q('usds_total_supply', 'USDS', 'totalSupply()'),
        q('usds_join_token', 'USDS_JOIN', 'usds()', types=['address']), q('usds_join_vat', 'USDS_JOIN', 'vat()', types=['address']),
        q('psm_pocket', 'MCD_LITE_PSM_USDC_A', 'pocket()', types=['address']),
        q('psm_gem', 'MCD_LITE_PSM_USDC_A', 'gem()', types=['address']),
        q('psm_tin', 'MCD_LITE_PSM_USDC_A', 'tin()'), q('psm_tout', 'MCD_LITE_PSM_USDC_A', 'tout()'),
        q('psm_usdc', 'USDC', 'balanceOf(address)', [C['MCD_LITE_PSM_USDC_A_POCKET']]),
        q('psm_usdc_allowance', 'USDC', 'allowance(address,address)', [C['MCD_LITE_PSM_USDC_A_POCKET'], C['MCD_LITE_PSM_USDC_A']]),
        q('psm_dai_buffer', 'MCD_DAI', 'balanceOf(address)', [C['MCD_LITE_PSM_USDC_A']]),
        q('psm_buf', 'MCD_LITE_PSM_USDC_A', 'buf()'),
        q('auth_clipper', 'STUSDS', 'wards(address)', [C['LOCKSTAKE_CLIP']]),
        q('auth_pause_proxy', 'STUSDS', 'wards(address)', [C['MCD_PAUSE_PROXY']]),
    ]
    values = rpc.call_many([(a, signature, args, types) for _, a, signature, args, types in queries], block=block)
    assert all(v is not None for v in values), [queries[i][0] for i, v in enumerate(values) if v is None]
    x = dict(zip([q[0] for q in queries], values))
    header = rpc.req('eth_getBlockByNumber', [hex(block), False])
    timestamp = int(header['timestamp'], 16)
    assert x['asset'].lower() == x['engine_usds'].lower() == x['usds_join_token'].lower() == C['USDS'].lower()
    assert x['engine_sky'].lower() == C['SKY'].lower()
    assert x['engine_usds_join'].lower() == x['stusds_usds_join'].lower() == C['USDS_JOIN'].lower()
    assert x['engine_ilk'] == x['stusds_ilk'] == ILK
    assert x['stusds_clip'].lower() == C['LOCKSTAKE_CLIP'].lower()
    assert x['clip_cuttee'].lower() == C['STUSDS'].lower()
    assert x['usds_join_vat'].lower() == C['MCD_VAT'].lower()
    assert x['stusds_implementation'].lower() == C['STUSDS_IMP'].lower()
    assert x['psm_gem'].lower() == C['USDC'].lower()
    assert x['jug_base'] == 0, 'stUSDS preview math assumes this production configuration'
    art, stored_rate, spot, line, dust = x['vat_ilk']
    duty, rho = x['jug_ilk']
    rate = rpow(duty, timestamp - rho) * stored_rate // RAY
    chi = rpow(x['stusds_str'], timestamp - x['stusds_rho']) * x['stusds_chi'] // RAY
    assets_rad = x['stusds_shares'] * chi
    debt_rad = art * rate
    free = max(0, assets_rad - debt_rad - x['clip_due']) // RAY
    assert x['stusds_assets'] == assets_rad // RAY
    assert x['holder_max_withdraw'] == min(x['holder_balance'] * chi // RAY, free)
    summary = dict(block=block, timestamp=timestamp, datetime_utc=utc(timestamp), block_hash=header['hash'],
                   assets_usds=units(x['stusds_assets']), physical_usds_balance=units(x['stusds_usds_balance']),
                   debt_usds=units(debt_rad, 45), debt_stored_usds=units(art * stored_rate, 45),
                   unbooked_supplier_yield_usds=units((assets_rad // RAY) - x['stusds_shares'] * x['stusds_chi'] // RAY),
                   assets_minus_debt_usds=units(assets_rad - debt_rad, 45),
                   withdrawable_usds=units(free), nav_usds=units(x['stusds_nav']),
                   supply_apy_percent=(D(x['stusds_str']) / RAY)**(365 * 86400) * 100 - 100,
                   borrow_apy_percent=(D(duty) / RAY)**(365 * 86400) * 100 - 100,
                   total_staked_sky=units(x['lssky_supply']),
                   physical_sky_in_stusds=units(x['stusds_sky_balance']),
                   configured_deposit_cap_usds=units(x['stusds_cap']), max_deposit_usds=units(x['stusds_max_deposit']),
                   configured_max_debt_ceiling_usds=units(x['stusds_max_line'], 45),
                   stored_effective_debt_ceiling_usds=units(line, 45),
                   debt_ceiling_after_stusds_drip_usds=units(min(x['stusds_max_line'], max(0, assets_rad - x['clip_due'])), 45),
                   new_borrow_headroom_after_drip_usds=units(max(0, min(x['stusds_max_line'], max(0, assets_rad - x['clip_due'])) - debt_rad), 45),
                   clip_stopped=x['clip_stopped'], clip_kicks=x['clip_kicks'], clip_active=x['clip_count'], auction_principal_usds=units(x['clip_due'], 45),
                   oracle_cap_usd=units(x['oracle_cap']), required_collateral_ratio=units(x['spot_ilk'][1], 27),
                   psm_usdc=units(x['psm_usdc'], 6), psm_usdc_allowance_raw=str(x['psm_usdc_allowance']),
                   psm_dai_buffer=units(x['psm_dai_buffer']), psm_tin=units(x['psm_tin']), psm_tout=units(x['psm_tout']),
                   psm_usdc_available_by_balance_and_allowance=units(min(x['psm_usdc'], x['psm_usdc_allowance']), 6) if x['psm_tout'] != 2**256-1 else D(0),
                   raw=dict(assets_rad=str(assets_rad), debt_rad=str(debt_rad), free_wei=str(free), chi_ray=str(chi), rate_ray=str(rate)),
                   source='Pinned archive calls. Primary capacity independently reconciled with a funded real Morpho holder.')
    save(f'contract_reads_{block}.json', dict(block=block, header=header,
         reads=[dict(key=name, address=a, signature=signature, args=args, output_types=types, value=v)
                for (name, a, signature, args, types), v in zip(queries, values)]))
    return x, summary


SPECS = {
    'stusds': ('STUSDS', [
        ('Deposit', 'Deposit(address,address,uint256,uint256)', ['uint256', 'uint256'], 0),
        ('Withdraw', 'Withdraw(address,address,address,uint256,uint256)', ['uint256', 'uint256'], 0),
        ('Cut', 'Cut(uint256,uint256,uint256)', ['uint256'] * 3, 0),
        ('Drip', 'Drip(uint256,uint256)', ['uint256', 'uint256'], 1),
    ]),
    'engine': ('LOCKSTAKE_ENGINE', [
        ('Draw', 'Draw(address,uint256,address,uint256)', ['address', 'uint256'], 1),
        ('Wipe', 'Wipe(address,uint256,uint256)', ['uint256'], 0),
        ('Lock', 'Lock(address,uint256,uint256,uint16)', ['uint256', 'uint16'], 0),
        ('Free', 'Free(address,uint256,address,uint256,uint256)', ['address', 'uint256', 'uint256'], 1),
        ('FreeNoFee', 'FreeNoFee(address,uint256,address,uint256)', ['address', 'uint256'], 1),
        ('OnKick', 'OnKick(address,uint256)', ['uint256'], 0),
    ]),
}


def cached_logs(rpc, name, address, start, topics):
    path = OUT / (name + '.json.gz')
    if path.exists():
        x = json.loads(gzip.decompress(path.read_bytes()))
        assert x['start_exclusive'] == start and x['end_inclusive'] == END
        return x['logs']
    events = logs(rpc, address, start + 1, END, topics=topics)
    value = dict(start_exclusive=start, end_inclusive=END, address=address, topics=topics, logs=events)
    path.write_bytes(gzip.compress(json.dumps(value, separators=(',', ':')).encode(), mtime=0))
    return events


def collect_events(rpc, start):
    groups, pending = {}, []
    for name, (key, specs) in SPECS.items():
        mapping = {topic(sig): (event, types, amount_index) for event, sig, types, amount_index in specs}
        raw = cached_logs(rpc, name + '_logs', C[key], start, [list(mapping)])
        groups[name] = raw
        for event in raw:
            kind, types, amount_index = mapping[event['topics'][0]]
            values = decode(types, bytes.fromhex(event['data'][2:]))
            row = dict(block=int(event['blockNumber'], 16), event=kind, amount_wei=str(values[amount_index]),
                       amount=units(values[amount_index]), token='SKY' if kind in ['Lock', 'Free', 'FreeNoFee', 'OnKick'] else 'USDS',
                       transaction_hash=event['transactionHash'], transaction_index=int(event['transactionIndex'], 16),
                       log_index=int(event['logIndex'], 16))
            if name == 'engine' and kind != 'OnKick':
                row.update(owner='0x' + event['topics'][1][-40:], urn_index=int(event['topics'][2], 16))
            if kind == 'Draw': row['receiver'] = values[0]
            if kind in ['Deposit', 'Withdraw']:
                row.update(owner='0x' + event['topics'][2 if kind == 'Deposit' else 3][-40:], shares_wei=str(values[1]))
            pending.append(row)
    t = topic('Transfer(address,address,uint256)')
    a = address_topic(C['STUSDS'])
    incoming = cached_logs(rpc, 'usds_incoming_logs', C['USDS'], start, [t, None, a])
    outgoing = cached_logs(rpc, 'usds_outgoing_logs', C['USDS'], start, [t, a])
    for kind, raw in [('USDSIn', incoming), ('USDSOut', outgoing)]:
        for event in raw:
            amount = int(event['data'], 16)
            pending.append(dict(block=int(event['blockNumber'], 16), event=kind, amount_wei=str(amount), amount=units(amount), token='USDS',
                                sender='0x' + event['topics'][1][-40:], receiver='0x' + event['topics'][2][-40:],
                                transaction_hash=event['transactionHash'], transaction_index=int(event['transactionIndex'], 16), log_index=int(event['logIndex'], 16)))
    blocks = sorted({r['block'] for r in pending})
    headers = []
    for pos in range(0, len(blocks), 250):
        headers.extend(rpc.batch([('eth_getBlockByNumber', [hex(b), False]) for b in blocks[pos:pos+250]]))
    assert all(headers)
    times = {b: int(h['timestamp'], 16) for b, h in zip(blocks, headers)}
    save('event_block_headers.json', {str(b): dict(timestamp=times[b], hash=h['hash']) for b, h in zip(blocks, headers)})
    for row in pending:
        row.update(timestamp=times[row['block']], datetime_utc=utc(times[row['block']]))
    pending.sort(key=lambda x: (x['block'], x['log_index']))
    write_csv('events.csv', pending)
    return pending


def inventory(rpc, current, events):
    prior_path = ROOT / 'data/live/sky-exit-2026-11-19/credit/positions.csv'
    previous = list(csv.DictReader(prior_path.open()))
    candidates = {row['urn']: dict(owner=row['owner'], urn_index=int(row['urn_index'])) for row in previous if int(row['art_raw'])}
    new_draws = {(row['owner'], row['urn_index']) for row in events if row['event'] == 'Draw'}
    if new_draws:
        keys = sorted(new_draws)
        urns = rpc.call_many([(C['LOCKSTAKE_ENGINE'], 'ownerUrns(address,uint256)', [owner, index], ['address']) for owner, index in keys], block=END)
        assert all(urns)
        for urn, (owner, index) in zip(urns, keys): candidates[urn] = dict(owner=owner, urn_index=index)
    keys = list(candidates)
    values = rpc.call_many([(C['MCD_VAT'], 'urns(bytes32,address)', [ILK, urn], ['uint256', 'uint256']) for urn in keys], block=END)
    assert all(v is not None for v in values)
    art, rate, spot, *_ = current['vat_ilk']
    assert sum(v[1] for v in values) == art, 'Current indebted inventory does not reconcile to Vat Art'
    accrued_rate = rpow(current['jug_ilk'][0], rpc.timestamp(END) - current['jug_ilk'][1]) * rate // RAY
    rows = [dict(urn=urn, **candidates[urn], ink_raw=str(ink), art_raw=str(urn_art), sky=units(ink),
                 debt_usds=units(urn_art * accrued_rate, 45),
                 unsafe_at_stored_vat_rate=bool(urn_art * rate > ink * spot),
                 unsafe_at_accrued_vat_rate=bool(urn_art * accrued_rate > ink * spot))
            for urn, (ink, urn_art) in zip(keys, values) if urn_art]
    write_csv('indebted_positions.csv', rows)
    delegates = rpc.call_many([(C['LOCKSTAKE_ENGINE'], 'urnVoteDelegates(address)', [r['urn']], ['address']) for r in rows], block=END)
    groups = defaultdict(int)
    for row, delegate in zip(rows, delegates):
        assert delegate is not None
        groups[delegate] += int(row['ink_raw'])
    custody = []
    for delegate, pledged in groups.items():
        stake = current['engine_sky_balance'] if int(delegate, 16) == 0 else rpc.call(delegate, 'stake(address)', [C['LOCKSTAKE_ENGINE']], block=END)
        assert stake is not None and stake >= pledged
        custody.append(dict(delegate=delegate, pledged_sky_raw=str(pledged), engine_balance_or_delegate_stake_raw=str(stake), covered=True))
    save('custody.json', dict(prior_candidate_source=str(prior_path.relative_to(ROOT)), prior_source_sha256=hashlib.sha256(prior_path.read_bytes()).hexdigest(),
                              supplemental_candidates='All Draw recipients in the past 30 days', candidate_count=len(candidates),
                              sum_current_art_equals_vat_art=True, groups=custody))
    return dict(indebted_positions=len(rows), indebted_owner_addresses=len({r['owner'] for r in rows}),
                pledged_sky_raw=str(sum(int(r['ink_raw']) for r in rows)),
                pledged_sky=sum(r['sky'] for r in rows), total_locked_sky=units(current['lssky_supply']),
                debtfree_locked_sky=units(current['lssky_supply'] - sum(int(r['ink_raw']) for r in rows)),
                unsafe_at_stored_vat_rate_count=sum(r['unsafe_at_stored_vat_rate'] for r in rows),
                unsafe_at_stored_vat_rate_debt_usds=sum(r['debt_usds'] for r in rows if r['unsafe_at_stored_vat_rate']),
                unsafe_at_accrued_vat_rate_count=sum(r['unsafe_at_accrued_vat_rate'] for r in rows),
                note='All candidate normalized debts reconcile exactly to Vat Art, proving coverage of current positive debts. Debt-free locked SKY is excluded from borrower backing.')


def main():
    rpc = ResearchRpc(timeout=120)
    assert rpc.verify_chain() == 1
    timestamp = rpc.timestamp(END)
    assert timestamp == 1795059431
    starts = {'last_30_days': rpc.block_at(timestamp-30*86400), 'last_7_days': rpc.block_at(timestamp-7*86400),
              'last_3_days': rpc.block_at(timestamp-3*86400), 'since_prior_Nov16_snapshot': PRIOR}
    states, summaries = {}, {}
    for block in sorted(set(starts.values()) | {END}):
        states[block], summaries[block] = state(rpc, block)
    save('balance_sheets.json', {str(b): s for b, s in summaries.items()})
    print('CURRENT', json.dumps(serial(summaries[END]), indent=2), flush=True)
    events = collect_events(rpc, min(starts.values()))
    windows = []
    for name, start in starts.items():
        rows = [r for r in events if start < r['block'] <= END]
        totals = {kind: sum(int(r['amount_wei']) for r in rows if r['event'] == kind) for kind in ['Deposit', 'Withdraw', 'Cut', 'Drip', 'Draw', 'Wipe', 'USDSIn', 'USDSOut']}
        counts = {kind: sum(r['event'] == kind for r in rows) for kind in totals}
        physical_change = states[END]['stusds_usds_balance'] - states[start]['stusds_usds_balance']
        assert physical_change == totals['USDSIn'] - totals['USDSOut']
        accounted = totals['Deposit'] - totals['Withdraw'] + totals['Drip'] - totals['Cut']
        before, after = summaries[start], summaries[END]
        window = dict(window=name, start_block_exclusive=start, end_block_inclusive=END,
                      start_utc=before['datetime_utc'], end_utc=after['datetime_utc'],
                      deposits_usds=units(totals['Deposit']), withdrawals_usds=units(totals['Withdraw']),
                      net_deposits_usds=units(totals['Deposit'] - totals['Withdraw']),
                      realized_supplier_yield_usds=units(totals['Drip']), cut_usds=units(totals['Cut']),
                      draws_usds=units(totals['Draw']), repayments_usds=units(totals['Wipe']),
                      net_draws_usds=units(totals['Draw'] - totals['Wipe']),
                      physical_token_balance_change_usds=units(physical_change),
                      physical_balance_unexplained_by_deposit_withdraw_yield_cut_usds=units(physical_change-accounted),
                      total_asset_change_usds=after['assets_usds']-before['assets_usds'],
                      accrued_debt_change_usds=after['debt_usds']-before['debt_usds'],
                      debt_change_less_net_draws_usds=after['debt_usds']-before['debt_usds']-units(totals['Draw']-totals['Wipe']),
                      global_capacity_start_usds=before['withdrawable_usds'], global_capacity_end_usds=after['withdrawable_usds'], counts=counts,
                      interpretation='Token balance delta reconciles exactly. Debt residual includes accrued interest and fixed-point bookkeeping. Gross flow totals can recycle the same funds.')
        windows.append(window)
    save('flow_windows.json', windows)
    write_csv('flow_windows.csv', [{**row, 'counts': json.dumps(row['counts'])} for row in windows])
    daily = defaultdict(lambda: defaultdict(int))
    for row in events:
        daily[row['datetime_utc'][:10]][row['event']] += int(row['amount_wei'])
    write_csv('daily_flows.csv', [dict(day_utc=d, **{k: units(v) for k, v in totals.items()}) for d, totals in sorted(daily.items())])
    current_inventory = inventory(rpc, states[END], events)
    save('credit_inventory_summary.json', current_inventory)
    examples = {}
    for kind in ['Draw', 'Wipe', 'Deposit', 'Withdraw']:
        choices = [r for r in events if r['event'] == kind]
        if choices:
            chosen = max(choices, key=lambda r: int(r['amount_wei']))
            receipt = rpc.req('eth_getTransactionReceipt', [chosen['transaction_hash']])
            assert receipt and int(receipt['status'], 16) == 1
            examples[kind] = dict(event=chosen, receipt=receipt)
    save('representative_transaction_receipts.json', examples)
    keys = ['STUSDS', 'STUSDS_IMP', 'USDS', 'USDS_JOIN', 'SKY', 'LOCKSTAKE_SKY', 'LOCKSTAKE_ENGINE', 'LOCKSTAKE_CLIP',
            'MCD_VAT', 'MCD_JUG', 'MCD_DOG', 'MCD_VOW', 'MCD_PAUSE_PROXY', 'MCD_SPOT', 'LOCKSTAKE_ORACLE',
            'MCD_LITE_PSM_USDC_A', 'MCD_LITE_PSM_USDC_A_POCKET', 'WRAPPER_USDS_LITE_PSM_USDC_A', 'DAI_USDS', 'USDC', 'MCD_DAI']
    actual = rpc.call_many([(C['CHANGELOG'], 'getAddress(bytes32)', [key.encode().ljust(32, b'\0')], ['address']) for key in keys], block=END)
    assert all(value and value.lower() == C[key].lower() for key, value in zip(keys, actual))
    code = rpc.batch([('eth_getCode', [C[key], hex(END)]) for key in keys])
    save('addresses.json', dict(block=END, chainlog=C['CHANGELOG'], ilk=ILK.decode().rstrip('\0'),
         contracts={key: dict(address=C[key], code_bytes=(len(value)-2)//2, code_keccak='0x'+keccak(bytes.fromhex(value[2:])).hex()) for key, value in zip(keys, code)}, morpho=MORPHO))
    market_ids = {
        'USDC': '0xd570c19c0dc0fbe4ab7faf4a37c4150e1c141c8aada8ca3e1b4b6c1b712af93d',
        'USDT': '0x710f02caee4555b8ff75b7d48e5b52adc48898dc0c670b977fb1ea83bf4e7d8a',
        'USDS': '0x77e624dd9dd980810c2b804249e88f3598d9c7ec91f16aa5fbf6e3fdf6087f82',
    }
    params = rpc.call_many([(MORPHO, 'idToMarketParams(bytes32)', [bytes.fromhex(value[2:])], ['address'] * 4 + ['uint256'])
                            for value in market_ids.values()], block=END)
    markets = []
    for (symbol, market_id), values in zip(market_ids.items(), params):
        assert values and values[1].lower() == C['STUSDS'].lower()
        markets.append(dict(loan_symbol=symbol, market_id=market_id, loan_token=values[0], collateral_token=values[1],
                            oracle=values[2], irm=values[3], lltv_raw=str(values[4])))
    save('morpho_market_relationships.json', dict(block=END, morpho=MORPHO, markets=markets,
         scope='Parameter and token identity only. No duplicate financing liquidity or rate scan.'))
    save('summary.json', dict(snapshot=dict(block=END, timestamp=timestamp, datetime_utc=utc(timestamp)),
                             current=summaries[END], credit=current_inventory, flow_windows=windows,
                             validations=dict(canonical_chainlog_addresses_match=True, debt_inventory_reconciled=True,
                                              physical_token_delta_reconciled_in_all_windows=True, actual_holder_withdrawal_limits_match=True,
                                              read_only_no_overrides=True)))
    print('FLOWS', json.dumps(serial(windows), indent=2), flush=True)
    print('INVENTORY', json.dumps(serial(current_inventory), indent=2), flush=True)


if __name__ == '__main__': main()
