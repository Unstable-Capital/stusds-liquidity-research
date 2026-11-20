"""Reconcile every inception-to-cutoff liquidity episode in exact integer units.

The cash-event ledger is produced by capture.py. This module reads archived
pre/post balance sheets and computes counterfactual time accrual at boundaries.
No transaction is sent. Only a synthetic holder's share-balance mapping is
overridden for maxWithdraw validation. All global accounting stays historical.
"""
import argparse
import bisect
import csv
import gzip
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from capture import ROOT, C, ILK, FIRST, LAST, SNAPSHOT, WAD, RAY, RAD, decimal, utc, dump, csvwrite, headers_for
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from eth_abi import encode, decode
from eth_utils import keccak
from scripts.sky_collect import rpow

MC = '0xca11bde05977b3631167028862be2a173976ca11'
OWNER = '0x000000000000000000000000000000000000dead'
SLOT = '0x' + keccak(encode(['address', 'uint256'], [OWNER, 2])).hex()
OVERRIDE = {C['STUSDS']: {'stateDiff': {SLOT: '0x' + (10**35).to_bytes(32, 'big').hex()}}}
SPECS = [
    ('supply', 'STUSDS', 'totalSupply()', [], ['uint256']),
    ('chi', 'STUSDS', 'chi()', [], ['uint256']),
    ('rho', 'STUSDS', 'rho()', [], ['uint256']),
    ('str', 'STUSDS', 'str()', [], ['uint256']),
    ('vat_ilk', 'MCD_VAT', 'ilks(bytes32)', [ILK], ['uint256'] * 5),
    ('jug_ilk', 'MCD_JUG', 'ilks(bytes32)', [ILK], ['uint256'] * 2),
    ('jug_base', 'MCD_JUG', 'base()', [], ['uint256']),
    ('due', 'LOCKSTAKE_CLIP', 'Due()', [], ['uint256']),
    ('kicks', 'LOCKSTAKE_CLIP', 'kicks()', [], ['uint256']),
    ('active_auctions', 'LOCKSTAKE_CLIP', 'count()', [], ['uint256']),
    ('stopped', 'LOCKSTAKE_CLIP', 'stopped()', [], ['uint256']),
    ('cap', 'STUSDS', 'cap()', [], ['uint256']),
    ('line', 'STUSDS', 'line()', [], ['uint256']),
    ('physical_usds', 'USDS', 'balanceOf(address)', [C['STUSDS']], ['uint256']),
    ('total_assets', 'STUSDS', 'totalAssets()', [], ['uint256']),
    ('capacity', 'STUSDS', 'maxWithdraw(address)', [OWNER], ['uint256']),
    ('exact_chi', 'STUSDS', 'convertToAssets(uint256)', [RAY], ['uint256']),
]
PAYLOAD = '0x' + (keccak(text='aggregate3((address,bool,bytes)[])')[:4] + encode(
    ['(address,bool,bytes)[]'], [[(C[key], False, bytes.fromhex(calldata(sig, args)[2:]))
                               for _, key, sig, args, _ in SPECS]])).hex()


def readcsv(path):
    with Path(path).open() as f: return list(csv.DictReader(f)) if Path(path).stat().st_size else []


def episode_rows():
    rows = []
    for label in ['lt100k', 'zero', 'lt1m']:
        path = HERE.parent / 'capacities' / f'episodes_{label}.csv'
        rows.extend(dict(row, threshold=label) for row in readcsv(path))
    return rows


def load_states(episodes):
    blocks = {FIRST-1, FIRST, LAST}
    for row in episodes:
        blocks.update([int(row['first_block'])-1, int(row['first_block']), int(row['last_block'])])
        if row['next_sufficient_block']: blocks.add(int(row['next_sufficient_block']))
    path = HERE / 'raw' / 'boundary_states.json.gz'
    states = json.loads(gzip.decompress(path.read_bytes())) if path.exists() else {}
    missing = sorted(blocks - {int(b) for b in states})
    headers = headers_for(blocks)

    def get(batch):
        rpc = ResearchRpc(timeout=120)
        values = rpc.batch([('eth_call', [dict(to=MC, data=PAYLOAD), hex(b), OVERRIDE]) for b in batch])
        assert all(values)
        ans = {}
        for b, value in zip(batch, values):
            result = decode(['(bool,bytes)[]'], bytes.fromhex(value[2:]))[0]
            assert len(result) == len(SPECS) and all(ok for ok, v in result)
            row = {}
            for (name, _, _, _, types), (_, raw) in zip(SPECS, result):
                decoded = decode(types, raw)
                row[name] = list(decoded) if len(decoded) > 1 else decoded[0]
            row.update(block=b, **headers[str(b)])
            ans[str(b)] = row
        return ans

    with ThreadPoolExecutor(max_workers=8) as pool:
        for part in pool.map(get, [missing[i:i+100] for i in range(0, len(missing), 100)]): states.update(part)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(states, separators=(',', ':')).encode(), mtime=0))
    for row in states.values():
        assert row['jug_base'] == 0, 'Capacity preview omits Jug base. Nonzero base needs separate execution treatment.'
        chi, rate = advanced_rates(row, row['timestamp'])
        row['assets_rad'] = row['supply'] * chi
        row['debt_rad'] = row['vat_ilk'][0] * rate
        row['gap_rad'] = row['assets_rad'] - row['debt_rad'] - row['due']
        assert row['capacity'] == max(0, row['gap_rad']) // RAY
        assert row['total_assets'] == row['assets_rad'] // RAY
        assert row['exact_chi'] == chi
        row.update(accrued_chi=chi, accrued_rate=rate)
    assert states[str(LAST)]['hash'] == SNAPSHOT['block_hash']
    dump('boundary_state_method.json', dict(snapshot=SNAPSHOT, first_funded_block=FIRST,
        query_count=len(states), call=dict(to=MC, data=PAYLOAD), override=OVERRIDE,
        method='Only one synthetic holder balance is changed in an eth_call. Historical global assets, debt, rates and auctions are unchanged.',
        fields=[dict(name=name, address=C[key], signature=sig, arguments=[('0x'+a.hex()) if isinstance(a,bytes) else a for a in args], output_types=types)
                for name,key,sig,args,types in SPECS]))
    print('boundary balance sheets ready', len(states), flush=True)
    return {int(b): row for b, row in states.items()}


def advanced_rates(state, timestamp):
    chi = state['chi'] * rpow(state['str'], max(0, timestamp-state['rho'])) // RAY
    duty, rho = state['jug_ilk']
    rate = state['vat_ilk'][1] * rpow(duty+state['jug_base'], max(0, timestamp-rho)) // RAY
    return chi, rate


class Ledger:
    def __init__(self, name):
        self.rows = readcsv(HERE / name)
        self.blocks = [int(r['block']) for r in self.rows]
        assert self.blocks == sorted(self.blocks)

    def between(self, first, last):
        return self.rows[bisect.bisect_left(self.blocks, first):bisect.bisect_right(self.blocks, last)] if first <= last else []


def replay_effects(states):
    """Reconstruct every normalized share/principal mutation from emitted logs.

    Wipe principal is valued at its accrued rate, which can differ from paid
    USDS because the implementation does not drip before Wipe/WipeAll.
    Reconciliation against all independently fetched states catches omitted
    state-changing events or an incorrect event-order model.
    """
    ledgers = [Ledger(name) for name in ['events.csv','governance_events.csv','vat_events.csv','auction_events.csv']]
    rows = sorted([r for ledger in ledgers for r in ledger.rows], key=lambda r:(int(r['block']),int(r['log_index'])))
    assert not ledgers[3].rows, 'Auction flows require additional Due event replay before exact accrual decomposition.'
    initial = states[FIRST-1]
    tracked = dict(supply=initial['supply'], chi=initial['chi'], rho=initial['rho'], str=initial['str'],
                   art=initial['vat_ilk'][0], rate=initial['vat_ilk'][1], duty=initial['jug_ilk'][0],
                   jug_rho=initial['jug_ilk'][1], base=initial['jug_base'])
    effects, checks = [], []
    index = 0
    for block,state in sorted(states.items()):
        while index<len(rows) and int(rows[index]['block'])<=block:
            row=rows[index];index+=1
            ts=int(row['timestamp']);kind=row['event'];contract=row['contract'].lower()
            asset_effect=debt_effect=0
            if contract==C['STUSDS'].lower():
                if kind=='Drip':
                    expected=tracked['chi']*rpow(tracked['str'],max(0,ts-tracked['rho']))//RAY
                    assert expected==int(row['chi_ray']),(row['block'],'Drip',expected,row['chi_ray'])
                    tracked['chi']=int(row['chi_ray']);tracked['rho']=ts
                elif kind in ['Deposit','Withdraw']:
                    sign=1 if kind=='Deposit' else -1
                    shares=int(row['shares_raw'])*sign
                    asset_effect=shares*tracked['chi'];tracked['supply']+=shares
                elif kind=='Cut':
                    assert tracked['chi']==int(row['old_chi_ray'])
                    asset_effect=tracked['supply']*(int(row['new_chi_ray'])-tracked['chi'])
                    tracked['chi']=int(row['new_chi_ray'])
                elif kind=='FileUint' and row['parameter']=='str': tracked['str']=int(row['value_raw'])
            elif contract==C['MCD_VAT'].lower():
                if kind=='Fold':
                    expected=tracked['rate']*rpow(tracked['duty']+tracked['base'],max(0,ts-tracked['jug_rho']))//RAY
                    assert expected-tracked['rate']==int(row['rate_delta_raw']),('Fold differs from Jug accrual',row)
                    tracked['rate']=expected;tracked['jug_rho']=ts
                elif kind in ['Frob','Grab']:
                    dart=int(row['dart_raw']);rate=tracked['rate']*rpow(tracked['duty']+tracked['base'],max(0,ts-tracked['jug_rho']))//RAY
                    debt_effect=dart*rate;tracked['art']+=dart
            elif contract==C['MCD_JUG'].lower():
                if kind=='FileIlk' and row['parameter']=='duty': tracked['duty']=int(row['value_raw'])
                elif kind=='FileGlobal' and row['parameter']=='base':
                    tracked['base']=int(row['value_raw'])
                    assert tracked['base']==0,'Nonzero Jug base changes capacity-preview and execution correspondence'
            if kind in ['Deposit','Withdraw','Cut'] or debt_effect:
                effects.append(dict(block=row['block'],timestamp=row['timestamp'],utc=row['utc'],event=kind,
                    transaction_hash=row['transaction_hash'],transaction_index=row['transaction_index'],log_index=row['log_index'],
                    asset_effect_rad=str(asset_effect),debt_effect_rad=str(debt_effect),
                    asset_effect_usds=decimal(asset_effect,45),debt_effect_usds=decimal(debt_effect,45),
                    cash_amount_raw=row.get('amount_raw',''),cash_amount_usds=row.get('amount_usds',''),
                    owner=row.get('owner',''),urn=row.get('urn','')))
        expected=dict(supply=state['supply'],chi=state['chi'],rho=state['rho'],str=state['str'],
                      art=state['vat_ilk'][0],rate=state['vat_ilk'][1],duty=state['jug_ilk'][0],jug_rho=state['jug_ilk'][1],base=state['jug_base'])
        assert tracked==expected,(block,{k:(tracked[k],expected[k]) for k in tracked if tracked[k]!=expected[k]})
        checks.append(dict(block=block,matched_fields=len(expected),passed=True))
    assert index==len(rows)
    csvwrite('balance_sheet_event_effects.csv',effects)
    dump('event_replay_validation.json',dict(checks=checks,checks_count=len(checks),events_replayed=len(rows),
        exact_share_and_principal_reconstruction=True,all_raw_rate_clocks_match=True,
        method='Chronological Deposit/Withdraw/Cut and Drip/File events reconstruct shares and supplier rates. Vat Frob/Grab/Fold and Jug File events reconstruct normalized principal and stored rates. Every independently read boundary state must match exactly.'))
    print('event replay validated at',len(checks),'states',flush=True)
    return Ledger('balance_sheet_event_effects.csv')


def configuration_changes(states):
    rows=Ledger('governance_events.csv').rows
    initial=states[FIRST-1]
    known={(C['STUSDS'].lower(),'str'):str(initial['str']),
           (C['STUSDS'].lower(),'cap'):str(initial['cap']),
           (C['STUSDS'].lower(),'line'):str(initial['line']),
           (C['MCD_JUG'].lower(),'duty'):str(initial['jug_ilk'][0]),
           (C['MCD_JUG'].lower(),'base'):str(initial['jug_base']),
           (C['MCD_VAT'].lower(),'line'):str(initial['vat_ilk'][3]),
           (C['LOCKSTAKE_CLIP'].lower(),'stopped'):str(initial['stopped'])}
    setter_transactions={r['transaction_hash'] for r in rows if r['event']=='Set'}
    accounting_transactions={r['transaction_hash'] for r in Ledger('events.csv').rows if r['event'] in ['Drip','Deposit','Withdraw','Cut']}
    selected=[]
    for row in rows:
        r=dict(row);parameter=row.get('parameter','');contract=row['contract'].lower()
        automatic=contract==C['MCD_VAT'].lower() and parameter=='line' and row['transaction_hash'] in accounting_transactions
        if parameter:
            key=(contract,parameter);old=known.get(key);new=row['value_raw'];known[key]=new
            r.update(previous_value_raw='' if old is None else old,observed_change=old!=new,previous_value_known=old is not None)
        else:r.update(previous_value_raw='',observed_change=True,previous_value_known=False)
        r['automatic_stusds_debt_ceiling_refresh']=automatic
        r['same_transaction_as_rate_setter_set']=row['transaction_hash'] in setter_transactions
        if automatic:r['interpretation']='Vat debt-ceiling refresh in a stUSDS accounting transaction. Vat LogNote does not itself record the caller.'
        elif row['transaction_hash'] in setter_transactions:r['interpretation']='Rate-setter transaction. It does not by itself establish a new governance vote.'
        else:r['interpretation']='Configuration or authorization log. Initiating authority and motive are not inferred.'
        if r['observed_change'] and not automatic:selected.append(r)
    csvwrite('configuration_changes.csv',selected)
    return selected


def summarize(rows):
    totals = defaultdict(int)
    counts = Counter()
    for row in rows:
        counts[row['event']] += 1
        if row['token'] == 'USDS': totals[row['event']] += int(row['amount_raw'])
    return totals, counts


def signed_components(a, b, rows, pure_boundary=False, effect_rows=()):
    amounts, counts = summarize(rows)
    deposit, withdraw, draw, wipe, cut = [amounts[k] for k in ['Deposit', 'Withdraw', 'Draw', 'Wipe', 'Cut']]
    asset_cash = (deposit-withdraw-cut)*RAY
    debt_cash = (draw-wipe)*RAY
    delta_asset = b['assets_rad'] - a['assets_rad']
    delta_debt = b['debt_rad'] - a['debt_rad']
    delta_due = b['due'] - a['due']
    if pure_boundary:
        assert b['block'] == a['block']+1
        next_chi, next_rate = advanced_rates(a, b['timestamp'])
        supplier_accrual = a['supply'] * (next_chi-a['accrued_chi'])
        borrower_accrual = a['vat_ilk'][0] * (next_rate-a['accrued_rate'])
        asset_adjustment = delta_asset-asset_cash-supplier_accrual
        debt_adjustment = delta_debt-debt_cash-borrower_accrual
        accrual_scope = 'Exact time advance of pre-block shares, principal, stored rate and rate clocks. Separate remainder contains share rounding, rate crystallization rounding and repayment-rate timing.'
    else:
        asset_effect=sum(int(r['asset_effect_rad']) for r in effect_rows)
        debt_effect=sum(int(r['debt_effect_rad']) for r in effect_rows)
        supplier_accrual=delta_asset-asset_effect
        borrower_accrual=delta_debt-debt_effect
        asset_adjustment=asset_effect-asset_cash
        debt_adjustment=debt_effect-debt_cash
        accrual_scope='Exact endpoint changes less all transaction-ordered share/principal changes. Interest includes fixed-point crystallization rounding. Cash-versus-share rounding and repayment-rate timing are separated as accounting adjustments.'
    net_accrual = supplier_accrual-borrower_accrual
    adjustment = asset_adjustment-debt_adjustment
    reconstructed = asset_cash-debt_cash-delta_due+net_accrual+adjustment
    delta_gap = b['gap_rad']-a['gap_rad']
    assert reconstructed == delta_gap
    values = dict(deposits_usds=decimal(deposit), redemptions_usds=decimal(withdraw), new_loans_usds=decimal(draw),
                  repayments_usds=decimal(wipe), cuts_usds=decimal(cut), realized_drip_usds=decimal(amounts['Drip']),
                  supplier_accrual_usds=decimal(supplier_accrual,45), borrower_accrual_usds=decimal(borrower_accrual,45),
                  net_accrual_usds=decimal(net_accrual,45), accounting_adjustment_usds=decimal(adjustment,45),
                  asset_accounting_adjustment_usds=decimal(asset_adjustment,45), debt_accounting_adjustment_usds=decimal(debt_adjustment,45),
                  auction_due_change_usds=decimal(delta_due,45), signed_gap_change_usds=decimal(delta_gap,45),
                  flow_event_count=sum(counts[k] for k in ['Deposit','Withdraw','Draw','Wipe','Cut','OnKick','OnTake','OnRemove']),
                  event_counts_json=json.dumps(dict(counts), separators=(',',':')), accrual_scope=accrual_scope,
                  physical_usds_change=decimal(b['physical_usds']-a['physical_usds']),
                  physical_cash_ledger_residual_usds=decimal(b['physical_usds']-a['physical_usds']-(deposit-withdraw-cut+amounts['Drip'])),
                  reconciliation_error_rad='0')
    raw = dict(deposits=deposit*RAY, redemptions=-withdraw*RAY, new_loans=-draw*RAY, repayments=wipe*RAY,
               cuts=-cut*RAY, net_interest_accrual=net_accrual, accounting_adjustment=adjustment,
               auction_principal_change=-delta_due)
    return values, raw


LABELS = dict(deposits='supplier deposits', redemptions='supplier redemptions', new_loans='new borrowing',
              repayments='loan repayments', cuts='supplier loss cuts', net_interest_accrual='net interest accrual',
              accounting_adjustment='accounting timing or rounding', auction_principal_change='auction principal changes')


def classify(components, boundary, bootstrap):
    if bootstrap and boundary == 'entry': return 'bootstrap with inherited debt', 'bootstrap with inherited debt', '[]'
    sign = -1 if boundary == 'entry' else 1
    candidates = sorted([(k, abs(v)) for k,v in components.items() if v*sign > 0], key=lambda x: x[1], reverse=True)
    if not candidates: return 'no adverse flow at observed boundary', 'no adverse flow at observed boundary', '[]'
    total = sum(v for k,v in candidates)
    major = [(k,v) for k,v in candidates if v*10 >= total]
    dominant = LABELS[candidates[0][0]]
    cause = dominant if len(major) == 1 else 'mixed ' + ' and '.join(LABELS[k] for k,v in major)
    detail = [dict(component=k, signed_effect_usds=decimal(components[k],45), share_of_directional_pressure=str(Decimal(v)/total)) for k,v in candidates]
    return cause, dominant, json.dumps(detail,separators=(',',':'))


def transaction_details(rows):
    material = [r for r in rows if r['event'] in ['Deposit','Withdraw','Draw','Wipe','Cut','OnKick','OnTake','OnRemove']]
    ranked = sorted(material, key=lambda r: int(r['amount_raw']) if r['token']=='USDS' else 0, reverse=True)
    return json.dumps([dict(event=r['event'],amount_usds=r['amount_usds'],amount_sky=r['amount_sky'],
                           transaction_hash=r['transaction_hash'],transaction_url=r['transaction_url'],
                           owner=r.get('owner',''),caller=r.get('caller',''),receiver=r.get('receiver',''),
                           transaction_index=r['transaction_index'],log_index=r['log_index']) for r in ranked[:10]],separators=(',',':'))


def account_episodes(episodes, states, boundaries_only=False):
    ledger, gov, vat, auctions = [Ledger(name) for name in ['events.csv','governance_events.csv','vat_events.csv','auction_events.csv']]
    effects=None if boundaries_only else replay_effects(states)
    config=[] if boundaries_only else configuration_changes(states)
    boundaries, totals, cash_by_block = [], [], []
    all_blocks = sorted(set(ledger.blocks))
    for block in all_blocks:
        rows = ledger.between(block,block)
        sums, counts = summarize(rows)
        cash_by_block.append(dict(block=block,timestamp=rows[0]['timestamp'],utc=rows[0]['utc'],
            **{name.lower()+'_raw':str(sums[name]) for name in ['Deposit','Withdraw','Draw','Wipe','Cut','Drip']},
            **{name.lower()+'_usds':decimal(sums[name]) for name in ['Deposit','Withdraw','Draw','Wipe','Cut','Drip']},
            event_counts_json=json.dumps(dict(counts),separators=(',',':'))))
    csvwrite('cash_flows_by_block.csv',cash_by_block)
    for ep in episodes:
        first,last=int(ep['first_block']),int(ep['last_block'])
        recovery=int(ep['next_sufficient_block']) if ep['next_sufficient_block'] else None
        erows={}
        for kind,block in [('entry',first),('recovery',recovery)]:
            if block is None: continue
            before,after=states[block-1],states[block]
            rows=ledger.between(block,block)
            values,components=signed_components(before,after,rows,pure_boundary=True)
            cause,dominant,detail=classify(components,kind,ep['bootstrap']=='True')
            row=dict(episode_id=ep['episode_id'],threshold=ep['threshold'],boundary=kind,block=block,
                utc=utc(after['timestamp']),pre_block=block-1,pre_utc=utc(before['timestamp']),
                pre_capacity_usds=decimal(before['capacity']),post_capacity_usds=decimal(after['capacity']),
                pre_signed_gap_usds=decimal(before['gap_rad'],45),post_signed_gap_usds=decimal(after['gap_rad'],45),
                pre_assets_usds=decimal(before['assets_rad'],45),post_assets_usds=decimal(after['assets_rad'],45),
                pre_debt_usds=decimal(before['debt_rad'],45),post_debt_usds=decimal(after['debt_rad'],45),
                pre_auction_due_usds=decimal(before['due'],45),post_auction_due_usds=decimal(after['due'],45),
                **values,cause=cause,dominant_cause=dominant,pressure_components_json=detail,
                main_transactions_json=transaction_details(rows),
                governance_events_json=json.dumps(gov.between(block,block),separators=(',',':')),
                auction_events_json=json.dumps(auctions.between(block,block),separators=(',',':')),
                nonzero_grab_count=sum(int(r.get('dart_raw','0') or 0)!=0 for r in vat.between(block,block) if r['event']=='Grab'))
            boundaries.append(row);erows[kind]=row
            expected=ep['first_capacity_wei' if kind=='entry' else 'next_sufficient_capacity_wei']
            assert int(expected)==after['capacity'],(ep['episode_id'],kind)
            assert int(ep['previous_capacity_wei'] if kind=='entry' else ep['last_capacity_wei'])==before['capacity']
        if boundaries_only: continue
        row=dict(episode_id=ep['episode_id'],threshold=ep['threshold'],first_block=first,last_block=last,
            recovery_block=recovery or '',start_utc=ep['start_utc'],last_utc=ep['last_utc'],recovery_utc=ep['next_sufficient_utc'],
            right_censored=ep['right_censored'],bootstrap=ep['bootstrap'],
            entry_cause=erows['entry']['cause'],entry_dominant_cause=erows['entry']['dominant_cause'],
            recovery_cause=erows.get('recovery',{}).get('cause','still open at cutoff'),
            recovery_dominant_cause=erows.get('recovery',{}).get('dominant_cause','still open at cutoff'),
            entry_transactions_json=erows['entry']['main_transactions_json'],
            recovery_transactions_json=erows.get('recovery',{}).get('main_transactions_json','[]'))
        for label,lo,hi,pre in [('low',first,last,first-1),('continuation',first+1,last,first)]:
            flowrows=ledger.between(lo,hi)
            values,components=signed_components(states[pre],states[last],flowrows,effect_rows=effects.between(lo,hi))
            row.update({label+'_'+k:v for k,v in values.items()})
            row[label+'_main_transactions_json']=transaction_details(flowrows)
            row[label+'_governance_event_count']=len(gov.between(lo,hi))
            row[label+'_auction_event_count']=len(auctions.between(lo,hi))
        if recovery:
            row.update({'recovery_'+k:erows['recovery'][k] for k in ['deposits_usds','redemptions_usds','new_loans_usds','repayments_usds',
                       'cuts_usds','net_accrual_usds','accounting_adjustment_usds','auction_due_change_usds','signed_gap_change_usds']})
        totals.append(row)
    csvwrite('boundaries.csv',boundaries)
    if boundaries_only:
        print('boundary attribution ready',len(boundaries),'rows',flush=True)
        return
    csvwrite('episodes.csv',totals)
    dump('attribution_summary.json',dict(snapshot=SNAPSHOT,first_funded_block=FIRST,
        episode_counts=dict(Counter(r['threshold'] for r in totals)),
        boundary_count=len(boundaries),unique_boundary_blocks=len({r['block'] for r in boundaries}),
        entry_causes={label:dict(Counter(r['entry_cause'] for r in totals if r['threshold']==label)) for label in ['lt100k','zero','lt1m']},
        recovery_causes={label:dict(Counter(r['recovery_cause'] for r in totals if r['threshold']==label)) for label in ['lt100k','zero','lt1m']},
        all_reconciliations_exact=True,auction_events=len(auctions.rows),cut_count=sum(r['event']=='Cut' for r in ledger.rows),
        configuration_logs_excluding_automatic_debt_ceiling_refreshes=len(config),
        nonzero_grabs=sum(r['event']=='Grab' and int(r.get('dart_raw','0') or 0)!=0 for r in vat.rows),
        max_abs_boundary_accounting_adjustment_usds=str(max(abs(Decimal(r['accounting_adjustment_usds'])) for r in boundaries)),
        opening_state={name:decimal(states[FIRST][key],45) for name,key in [('assets_usds','assets_rad'),('debt_usds','debt_rad'),('signed_gap_usds','gap_rad')]},
        terminal_state={name:decimal(states[LAST][key],45) for name,key in [('assets_usds','assets_rad'),('debt_usds','debt_rad'),('signed_gap_usds','gap_rad')]},
        terminal_clip=dict(stopped=states[LAST]['stopped'],kicks=states[LAST]['kicks'],active=states[LAST]['active_auctions'],due_rad=str(states[LAST]['due']))))
    print('attribution ready',len(totals),'episodes',len(boundaries),'boundaries',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--states-only',action='store_true');p.add_argument('--boundaries-only',action='store_true');args=p.parse_args()
    episodes=episode_rows()
    states=load_states(episodes)
    if not args.states_only: account_episodes(episodes,states,args.boundaries_only)
