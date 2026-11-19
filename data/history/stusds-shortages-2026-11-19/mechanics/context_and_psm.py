"""Ordered recent flow context and isolated read-only primary-route proofs."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts import router_execution_audit as probe
from collect import OUT, C, END, WAD, state, save, topic, units


def main():
    rpc = ResearchRpc(timeout=120)
    assert rpc.verify_chain() == 1
    events = list(csv.DictReader((OUT / 'events.csv').open()))
    cap = OUT.parent / 'capacity'
    episodes = list(csv.DictReader((cap / 'episodes_zero.csv').open()))
    current = next(r for r in episodes if r['right_censored'] == 'True')
    start = int(current['first_block'])
    selected = [r for r in events if int(r['block']) >= start and r['event'] in ['Deposit', 'Withdraw', 'Draw', 'Wipe', 'Cut']]
    block_groups = defaultdict(list)
    for row in events:
        if int(row['block']) >= 26403326 and row['event'] in ['Deposit', 'Withdraw']:
            block_groups[int(row['block'])].append(row)
    paired = [dict(block=block, events=rows, distinct_transactions=len({r['transaction_hash'] for r in rows}),
                   deposits_usds=sum((D(r['amount']) for r in rows if r['event'] == 'Deposit'), D(0)),
                   withdrawals_usds=sum((D(r['amount']) for r in rows if r['event'] == 'Withdraw'), D(0)))
              for block, rows in sorted(block_groups.items()) if {r['event'] for r in rows} == {'Deposit', 'Withdraw'}]
    boundary_states = {}
    for block in [26425748, 26425749, 26425750, 26446232, 26446233]:
        _, boundary_states[str(block)] = state(rpc, block)
    save('episode_flow_context.json', dict(current_zero_episode=current, current_zero_flow_events=selected,
         current_zero_flows={kind: sum((D(r['amount']) for r in selected if r['event'] == kind), D(0)) for kind in ['Deposit', 'Withdraw', 'Draw', 'Wipe', 'Cut']},
         same_block_deposits_and_withdrawals_during_below100k_episode=paired,
         selected_boundary_states=boundary_states,
         scope='Events retain transaction and log ordering. End-of-block thresholds do not rule out larger successful withdrawals inside a block. No claim is made that an outside wallet could obtain transaction ordering or reserve an opening.'))
    receipts = json.loads((OUT / 'representative_transaction_receipts.json').read_text())
    transfer_evidence = {}
    for kind, item in receipts.items():
        transfers = []
        for log in item['receipt']['logs']:
            if log['address'].lower() == C['USDS'].lower() and log['topics'][0] == topic('Transfer(address,address,uint256)'):
                transfers.append(dict(sender='0x'+log['topics'][1][-40:], receiver='0x'+log['topics'][2][-40:],
                                      amount_usds=units(int(log['data'],16)), log_index=int(log['logIndex'],16)))
        transfer_evidence[kind] = dict(event=item['event'], usds_transfers=transfers)
    draw = transfer_evidence['Draw']
    assert any(int(r['sender'],16) == 0 and r['receiver'].lower() == draw['event']['receiver'].lower()
               and r['amount_usds'] == D(draw['event']['amount']) for r in draw['usds_transfers'])
    assert all(r['sender'].lower() != C['STUSDS'].lower() for r in draw['usds_transfers'])
    save('receipt_transfer_evidence.json', transfer_evidence)

    # The generic helper approves normally inside eth_call. Only a synthetic
    # wallet's input balance and helper bytecode are overridden. All protocol
    # balances, allowances, debt, reserves, rates and limits retain pinned state.
    probe.OUT = OUT / 'primary_route_proofs'
    wrapper = C['WRAPPER_USDS_LITE_PSM_USDC_A']
    q = 1_000_000
    cases = [
        ('USDS_to_USDC_1m', C['USDS'], C['USDC'], q * WAD, wrapper, 'buyGem(address,uint256)',
         ['address', 'uint256'], [probe.WALLET, q * 10**6], q * 10**6),
        ('USDC_to_USDS_1m', C['USDC'], C['USDS'], q * 10**6, wrapper, 'sellGem(address,uint256)',
         ['address', 'uint256'], [probe.WALLET, q * 10**6], q * WAD),
        ('stUSDS_redeem_one_share', C['STUSDS'], C['USDS'], WAD, C['STUSDS'], 'redeem(uint256,address,address)',
         ['uint256', 'address', 'address'], [WAD, probe.WALLET, probe.WALLET], 0),
    ]
    results = []
    for label, token_in, token_out, amount, target, signature, types, args, expected in cases:
        meta = dict(provider='Direct primary contract', input=token_in, output=token_out, amount=amount,
                    spender=target, quoted_output=expected,
                    tx=dict(to=target, value=0, data=probe.calldata(signature, types, args)))
        result = probe.simulate(meta, label, block=END)
        decoded = result['decoded']
        assert decoded is not None
        if expected:
            assert decoded['router_success'] and decoded['output_received'] == expected and decoded['input_consumed'] == amount
        else:
            assert not decoded['router_success'] and decoded['revert_reason'] == 'StUsds/insufficient-unused-funds'
        results.append(dict(label=label, block=END, signature=signature, token_in=token_in, token_out=token_out,
                            amount_in_raw=str(amount), success=decoded['router_success'],
                            amount_consumed_raw=str(decoded['input_consumed']), amount_received_raw=str(decoded['output_received']),
                            revert_reason=decoded['revert_reason']))
    save('primary_route_summary.json', dict(results=results,
         scope='Read-only eth_call at the common end block. Only synthetic wallet balance and helper code overrides. No protocol cash or limits are changed and no transaction is submitted. PSM cases fund their wallet with USDS or USDC independently.'))


if __name__ == '__main__': main()
