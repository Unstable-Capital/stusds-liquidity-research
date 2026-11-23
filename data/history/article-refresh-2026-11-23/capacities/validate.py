"""Validate all episode boundaries, recovery metrics, and sampled accounting."""
import csv
import gzip
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0,str(ROOT))
spec = importlib.util.spec_from_file_location("lifecycle_capacity", HERE/"analyze.py")
life = importlib.util.module_from_spec(spec)
spec.loader.exec_module(life)
import numpy as np
from eth_abi import decode
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts import backtest_episodes as previous
from scripts.sky_collect import C, ILK
from scripts.sky_founder_loan import read_headers


def rows(label):
    return list(csv.DictReader((HERE/f"episodes_{label}.csv").open()))


def run():
    panel = life.load_panel()
    groups={k:rows(k) for k in ("lt100k","zero","lt1m")}
    masks={k:life.condition_mask(panel,t) for k,t in [("lt100k",100000),("zero",0),("lt1m",1000000)]}
    blocks={life.FIRST-1,life.FIRST,life.LAST}
    count=0
    for key,data in groups.items():
        expected_count=0
        for row in data:
            a,z=int(row["first_block"]),int(row["last_block"])
            assert masks[key][a-life.FIRST:z-life.FIRST+1].all()
            assert a==life.FIRST or not masks[key][a-life.FIRST-1]
            assert z==life.LAST or not masks[key][z-life.FIRST+1]
            assert row["left_censored"]==str(a==life.FIRST)
            assert row["right_censored"]==str(z==life.LAST)
            assert row["bootstrap"]==str(a==life.FIRST)
            assert int(row["block_count"])==z-a+1
            next_ts=int(panel["timestamps"][z-life.FIRST+1]) if z<life.LAST else life.SNAP["timestamp"]
            assert int(row["duration_seconds"])==next_ts-int(row["start_timestamp"])
            blocks.update([a-1,a,z])
            if z<life.LAST:blocks.add(z+1)
            expected_count+=z-a+1
            count+=1
        assert expected_count==int(masks[key].sum())
    high1m=np.flatnonzero(~masks["lt1m"])
    recovery_checks=[]
    for i,row in enumerate(groups["lt100k"]):
        a,z=int(row["first_block"]),int(row["last_block"])
        subs=[r for r in groups["zero"] if a<=int(r["first_block"])<=z]
        assert all(int(r["last_block"])<=z for r in subs)
        assert int(row["exact_zero_subruns"])==len(subs)
        assert int(row["exact_zero_seconds"])==sum(int(r["duration_seconds"]) for r in subs)
        if row["next_sufficient_block"]:
            reopen=int(row["next_sufficient_block"])
            end=int(groups["lt100k"][i+1]["first_block"]) if i+1<len(groups["lt100k"]) else life.LAST+1
            assert not masks["lt100k"][reopen-life.FIRST:end-life.FIRST].any()
            end_ts=int(panel["timestamps"][end-life.FIRST]) if end<=life.LAST else life.SNAP["timestamp"]
            assert int(row["first_reopening_stayed_ge100k_seconds"])==end_ts-int(row["next_sufficient_timestamp"])
            idx=int(np.searchsorted(high1m,reopen-life.FIRST))
            expected=life.FIRST+int(high1m[idx]) if idx<len(high1m) else None
            actual=int(row["first_ge1m_block"]) if row["first_ge1m_block"] else None
            assert actual==expected
            if actual:blocks.update([actual-1,actual])
        if row["sustained_ge1m_24h_start_block"]:
            b=int(row["sustained_ge1m_24h_start_block"])
            t=int(panel["timestamps"][b-life.FIRST])
            confirmation=t+86400
            assert confirmation<=life.SNAP["timestamp"]
            last_i=int(np.searchsorted(panel["timestamps"],confirmation,side="left"))-1
            assert not masks["lt1m"][b-life.FIRST:last_i+1].any()
            assert b==life.FIRST or masks["lt1m"][b-life.FIRST-1]
            assert row["sustained_ge1m_24h_confirmation_utc"]==life.utc(confirmation)
            assert int(row["seconds_from_entry_to_sustained_ge1m_24h_confirmation"])==confirmation-int(row["start_timestamp"])
            blocks.update([b-1,b,life.FIRST+last_i])
        recovery_checks.append(dict(episode_id=row["episode_id"],passed=True))
    # Direct calls avoid the Multicall collection path. The balance-only override
    # is the same previously validated synthetic-holder input.
    ordered=sorted(blocks)
    rpc=ResearchRpc(timeout=120)
    headers=read_headers(rpc,ordered)
    assert headers[life.LAST]["hash"]==life.SNAP["block_hash"]
    queries=[("eth_call",[{"to":a,"data":calldata(sig,args)},hex(b),previous.OVERRIDE])
             for b in ordered for a,sig,args in previous.SPECS[:3]]
    raw=[]
    for offset in range(0,len(queries),400):raw+=rpc.batch(queries[offset:offset+400])
    direct=[]
    prior=json.loads((HERE/"previous_unfunded_state.json").read_text())
    for j,b in enumerate(ordered):
        expected=life.at(panel,b) if b>=life.FIRST else prior
        actual=[int(v,16) for v in raw[j*3:j*3+3]]
        assert actual==[int(expected["capacity_wei"]),int(expected["max_redeem_shares_wei"]),int(expected["chi_ray"])]
        assert headers[b]["timestamp"]==expected["timestamp"]
        assert actual[1]*actual[2]//10**27<=actual[0]
        direct.append(dict(block=b,header=headers[b],max_withdraw_wei=str(actual[0]),max_redeem_wei=str(actual[1]),chi_ray=str(actual[2])))
    with gzip.open(HERE/"boundary_validation.json.gz","wt") as f:
        json.dump(dict(calls=previous.SPECS[:3],override=previous.OVERRIDE,states=direct),f,separators=(",",":"))
    # Independent, unmodified global-accounting reads at inception, seams, and
    # recovery milestones. Jug.drip is simulated only inside an eth_call.
    samples={life.FIRST-1,life.FIRST,life.LAST,previous.FIRST-1,previous.FIRST,previous.LAST,
             previous.LAST+1,26446481,26446482,26448189,26448190}
    samples.update(range(life.FIRST,previous.FIRST,25000))
    samples.update(int(r["next_sufficient_block"]) for r in groups["lt100k"][:5] if r["next_sufficient_block"])
    checks=[]
    specification=[(C["STUSDS"],"totalSupply()",[],["uint256"]),
        (C["STUSDS"],"convertToAssets(uint256)",[10**27],["uint256"]),
        (C["MCD_VAT"],"ilks(bytes32)",[ILK],["uint256"]*5),
        (C["MCD_JUG"],"drip(bytes32)",[ILK],["uint256"]),
        (C["LOCKSTAKE_CLIP"],"Due()",[],["uint256"])]
    for b in sorted(samples):
        values=rpc.call_many(specification,block=b)
        supply,chi,vat,rate,due=values
        expected=max(0,supply*chi-vat[0]*rate-due)//10**27
        observed=life.number(panel,"cap",b) if b>=life.FIRST else int(prior["capacity_wei"])
        assert expected==observed
        checks.append(dict(block=b,values=values,expected_capacity_wei=str(expected),passed=True))
    life.save("accounting_validation.json",dict(calls=[dict(address=a,function=s,args=["0x"+v.hex() if isinstance(v,bytes) else v for v in args],output_types=t) for a,s,args,t in specification],checks=checks))
    summary=dict(all_states=life.LAST-life.FIRST+1,all_block_numbers_contiguous=True,
        all_timestamps_strictly_increasing=True,episode_boundary_runs_checked=count,
        direct_boundary_and_recovery_blocks=len(direct),independent_global_accounting_blocks=len(checks),
        recovery_rows_checked=len(recovery_checks),current_anchor_hash_matches=True,
        all_checks_passed=True)
    life.save("validation.json",summary)
    print(json.dumps(summary,indent=2))


if __name__=="__main__":run()
