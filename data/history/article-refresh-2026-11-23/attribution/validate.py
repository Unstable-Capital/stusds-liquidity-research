"""Independent consistency checks over the exported causal accounting tables."""
import csv
import json
import sys
from collections import Counter
from decimal import Decimal as D, getcontext
from pathlib import Path

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
getcontext().prec=90


def read(path):
    with Path(path).open() as f:return list(csv.DictReader(f)) if Path(path).stat().st_size else []


def run():
    events=read(HERE/'events.csv');boundaries=read(HERE/'boundaries.csv');episodes=read(HERE/'episodes.csv')
    keys=[(r['transaction_hash'],r['log_index']) for r in events]
    assert len(keys)==len(set(keys))
    columns=['deposits_usds','redemptions_usds','new_loans_usds','repayments_usds','cuts_usds']
    entry={r['episode_id']:r for r in boundaries if r['boundary']=='entry'}
    for row in boundaries:
        reconstructed=(D(row['deposits_usds'])-D(row['redemptions_usds'])-D(row['new_loans_usds'])+
            D(row['repayments_usds'])-D(row['cuts_usds'])+D(row['supplier_accrual_usds'])-
            D(row['borrower_accrual_usds'])+D(row['accounting_adjustment_usds'])-D(row['auction_due_change_usds']))
        assert reconstructed==D(row['post_signed_gap_usds'])-D(row['pre_signed_gap_usds'])
        for side in ['pre','post']:
            gap=D(row[side+'_assets_usds'])-D(row[side+'_debt_usds'])-D(row[side+'_auction_due_usds'])
            assert gap==D(row[side+'_signed_gap_usds'])
            cap=max(0,int(gap*10**18))/D(10**18)
            assert cap==D(row[side+'_capacity_usds'])
    for row in episodes:
        for column in columns:
            assert D(row['low_'+column])==D(row['continuation_'+column])+D(entry[row['episode_id']][column])
        if row['right_censored']=='True':assert row['recovery_block']=='' and row['recovery_cause']=='still open at cutoff'
    previous=read(ROOT/'data/history/stusds-shortages-2026-11-19/mechanics/events.csv')
    relevant={'Deposit','Withdraw','Draw','Wipe','Cut','Drip','OnKick'}
    previous={ (r['transaction_hash'],r['log_index']):r for r in previous if r['event'] in relevant }
    current={ (r['transaction_hash'],r['log_index']):r for r in events }
    for key,row in previous.items():
        assert key in current
        assert current[key]['event']==row['event']
        assert current[key]['amount_raw']==row['amount_wei']
        assert current[key]['block']==row['block']
    result=dict(passed=True,unique_lifetime_flow_logs=len(events),
        matched_previous_independent_30day_flow_logs=len(previous),
        exact_boundary_reconciliations=len(boundaries),episode_flow_partition_checks=len(episodes)*len(columns),
        episode_counts=dict(Counter(r['threshold'] for r in episodes)),
        boundary_physical_cash_residual_count=sum(D(r['physical_cash_ledger_residual_usds'])!=0 for r in boundaries),
        maximum_abs_boundary_physical_cash_residual_usds=str(max(abs(D(r['physical_cash_ledger_residual_usds'])) for r in boundaries)),
        maximum_abs_low_spell_physical_cash_residual_usds=str(max(abs(D(r['low_physical_cash_ledger_residual_usds'])) for r in episodes)))
    (HERE/'validation.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':run()
