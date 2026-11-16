"""Complete end-of-block stUSDS liquidity episodes and position-size exits.

Read-only Ethereum archive calls. A single Multicall per block returns global
maxWithdraw/maxRedeem, exact accrued chi, and timestamp. Only one synthetic
holder's share-balance slot is overridden; no transaction is sent or state stored.

Run: PYTHONPATH=. .venv/bin/python scripts/backtest_episodes.py
Callable: first_redemption_exit(entry_block, shares_wei, anchor_end=26424638)
"""
import argparse
import csv
import gzip
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from eth_abi import decode, encode
from eth_utils import keccak

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'scripts'))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from sky_zero_scan import STUSDS, OWNER, OVERRIDE, SLOT, VALUE

OUT=ROOT/'data/backtest/episodes'
CHUNKS=OUT/'state_chunks'
CACHE=OUT/'cache'
SNAP=json.loads((ROOT/'data/snapshot_1y.json').read_text())
FIRST=23808806;LAST=SNAP['block'];WAD=10**18;RAY=10**27
MASK=(1<<64)-1
MC='0xca11bde05977b3631167028862be2a173976ca11'
SPECS=[(STUSDS,'maxWithdraw(address)',[OWNER]),
       (STUSDS,'maxRedeem(address)',[OWNER]),
       (STUSDS,'convertToAssets(uint256)',[RAY]),
       (MC,'getCurrentBlockTimestamp()',[])]
PAYLOAD='0x'+(keccak(text='aggregate3((address,bool,bytes)[])')[:4]+encode(
    ['(address,bool,bytes)[]'],[[(a,False,bytes.fromhex(calldata(s,p)[2:])) for a,s,p in SPECS]])).hex()
CALL={'to':MC,'data':PAYLOAD}
_INDEX=None


def utc(ts):return datetime.fromtimestamp(int(ts),timezone.utc).isoformat()
def save(path,x):path.write_text(json.dumps(x,indent=2,allow_nan=False)+'\n')


def fetch(blocks):
    rpc=ResearchRpc(timeout=120)
    result=rpc.batch([('eth_call',[CALL,hex(b),OVERRIDE]) for b in blocks])
    rows=[]
    for b,r in zip(blocks,result):
        if r is None or r=='0x':raise RuntimeError(f'Missing archive state at block {b}')
        vals=decode(['(bool,bytes)[]'],bytes.fromhex(r[2:]))[0]
        assert len(vals)==4 and all(ok and len(value)==32 for ok,value in vals)
        cap,redeem,chi,ts=[int.from_bytes(value,'big') for _,value in vals]
        assert 0<chi<2**128 and 0<=cap<2**128 and 0<=redeem<2**128
        rows.append((b,ts,cap,redeem,chi))
    return rows


def read_chunk(path):
    with gzip.open(path,'rt') as f:
        next(f)
        for line in f:yield tuple(map(int,line.strip().split(',')))


def scan(workers=8,chunk_size=20000):
    OUT.mkdir(parents=True,exist_ok=True);CHUNKS.mkdir(exist_ok=True)
    rpc=ResearchRpc();rpc.verify_chain()
    assert rpc.req('eth_getBlockByNumber',[hex(LAST),False])['hash']==SNAP['block_hash']
    started=time.monotonic();new=0
    save(OUT/'rpc_method.json',{'snapshot':SNAP,'first_block':FIRST,'last_block':LAST,
        'multicall':MC,'specs':SPECS,'calldata':PAYLOAD,'synthetic_owner':OWNER,
        'override':OVERRIDE,'balance_mapping_slot':2,'notes':[
            'Only synthetic holder balance is overridden, preserving historical total supply and all global states.',
            'convertToAssets(10^27) returns exact accrued chi in ray units, avoiding one-share NAV rounding.',
            'All states are final end-of-block states; temporary intrablock openings are not captured.']})
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for number,lo in enumerate(range(FIRST,LAST+1,chunk_size)):
            hi=min(LAST,lo+chunk_size-1);path=CHUNKS/f'{lo}_{hi}.csv.gz'
            if path.exists():
                rows=list(read_chunk(path))
                assert len(rows)==hi-lo+1 and rows[0][0]==lo and rows[-1][0]==hi
            else:
                batches=[list(range(a,min(hi+1,a+300))) for a in range(lo,hi+1,300)]
                rows=[]
                for part in pool.map(fetch,batches):rows.extend(part)
                assert [x[0] for x in rows]==list(range(lo,hi+1))
                temporary=path.with_suffix('.gz.tmp')
                with gzip.open(temporary,'wt',compresslevel=3) as f:
                    f.write('block,timestamp,withdrawable_wei,max_redeem_shares_wei,chi_ray\n')
                    f.writelines(','.join(map(str,row))+'\n' for row in rows)
                temporary.replace(path);new+=len(rows)
            elapsed=time.monotonic()-started
            save(OUT/'scan_progress.json',{'covered_through_block':hi,'target_end_block':LAST,
                 'processed_blocks':hi-FIRST+1,'total_blocks':LAST-FIRST+1,'new_reads':new,
                 'elapsed_seconds':elapsed,'complete':hi==LAST})
            if number%5==0 or hi==LAST:
                print(f'capacity+maxRedeem+chi+timestamp {hi-FIRST+1:,}/{LAST-FIRST+1:,}; new {new:,}; {elapsed:.1f}s',flush=True)


class StateIndex:
    """Exact unsigned128 arrays, indexed by contiguous Ethereum block number."""
    def __init__(self):
        CACHE.mkdir(exist_ok=True)
        path=CACHE/'state_index.npz'
        legacy=OUT/'state_index.npz'
        if not path.exists() and legacy.exists():legacy.replace(path)
        if path.exists():
            x=np.load(path,allow_pickle=False)
            self.timestamps=x['timestamps'];self.cap_lo=x['cap_lo'];self.cap_hi=x['cap_hi']
            self.redeem_lo=x['redeem_lo'];self.redeem_hi=x['redeem_hi'];self.chi_lo=x['chi_lo'];self.chi_hi=x['chi_hi']
            assert int(x['first_block'])==FIRST and int(x['last_block'])==LAST
        else:
            n=LAST-FIRST+1
            self.timestamps=np.empty(n,dtype=np.uint32)
            for key in ['cap_lo','cap_hi','redeem_lo','redeem_hi','chi_lo','chi_hi']:setattr(self,key,np.empty(n,dtype=np.uint64))
            next_block=FIRST
            for path in sorted(CHUNKS.glob('*.csv.gz')):
                for b,ts,cap,redeem,chi in read_chunk(path):
                    assert b==next_block,f'Missing/overlapping block before {b}'
                    i=b-FIRST;self.timestamps[i]=ts
                    for key,v in [('cap',cap),('redeem',redeem),('chi',chi)]:
                        getattr(self,key+'_lo')[i]=v&MASK;getattr(self,key+'_hi')[i]=v>>64
                    next_block+=1
            assert next_block==LAST+1,'Full year scan must finish before building index'
            temporary=CACHE/'state_index.tmp.npz'
            np.savez_compressed(temporary,first_block=FIRST,last_block=LAST,
                **{key:getattr(self,key) for key in ['timestamps','cap_lo','cap_hi','redeem_lo','redeem_hi','chi_lo','chi_hi']})
            temporary.replace(path)
        assert len(self.timestamps)==LAST-FIRST+1 and (np.diff(self.timestamps.astype(np.int64))>0).all()

    def number(self,key,b):
        i=b-FIRST;return (int(getattr(self,key+'_hi')[i])<<64)+int(getattr(self,key+'_lo')[i])

    def at(self,b):
        assert FIRST<=b<=LAST
        return {'block':int(b),'timestamp':int(self.timestamps[b-FIRST]),
                'datetime_utc':utc(self.timestamps[b-FIRST]),'withdrawable_wei':self.number('cap',b),
                'max_redeem_shares_wei':self.number('redeem',b),'chi_ray':self.number('chi',b)}

    def compare(self,key,value,lo=FIRST,hi=LAST):
        low=getattr(self,key+'_lo')[lo-FIRST:hi-FIRST+1];high=getattr(self,key+'_hi')[lo-FIRST:hi-FIRST+1]
        vh,vl=value>>64,value&MASK
        if value>=2**128:return np.zeros(len(low),dtype=bool)
        return (high>vh)|((high==vh)&(low>=vl))


def get_index():
    global _INDEX
    if _INDEX is None:_INDEX=StateIndex()
    return _INDEX


def episodes(index,threshold):
    mask=(index.cap_hi==0)&(index.cap_lo==0) if threshold==0 else ~index.compare('cap',threshold*WAD)
    d=np.diff(np.r_[False,mask,False].astype(np.int8))
    starts=np.flatnonzero(d==1)+FIRST;ends=np.flatnonzero(d==-1)+FIRST-1
    rows=[]
    for first,last in zip(starts,ends):
        first,last=int(first),int(last);nxt=last+1 if last<LAST else None
        ts=int(index.timestamps[first-FIRST]);last_ts=int(index.timestamps[last-FIRST]);next_ts=int(index.timestamps[nxt-FIRST]) if nxt else None
        rows.append({'episode_id':f"{'zero' if threshold==0 else 'lt100k'}_b{first}",
            'threshold_usds':threshold,'first_block':first,'last_block':last,'next_sufficient_block':nxt,
            'start_timestamp':ts,'last_timestamp':last_ts,'next_sufficient_timestamp':next_ts,
            'start_utc':utc(ts),'last_utc':utc(last_ts),'next_sufficient_utc':utc(next_ts) if nxt else None,
            'observed_span_hours':(last_ts-ts)/3600,
            'duration_until_sufficient_hours':(next_ts-ts)/3600 if nxt else None,
            'left_censored':first==FIRST,'right_censored':last==LAST,'block_count':last-first+1,
            'coverage':'complete_year_every_block_end_state'})
    path=OUT/('episodes_zero.csv' if threshold==0 else 'episodes_lt100k.csv')
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    save(path.with_suffix('.json'),rows)
    return rows


def validate(index):
    evidence=[];count=0
    for path in sorted((ROOT/'data/processed/sky_capacity_scan').glob('*.csv.gz')):
        with gzip.open(path,'rt') as f:
            next(f)
            for line in f:
                b,value=map(int,line.strip().split(','));assert index.number('cap',b)==value,(b,'prior capacity mismatch');count+=1
    rpc=ResearchRpc(timeout=120)
    points=sorted(set([FIRST,LAST]+list(range(FIRST,LAST+1,50000))))
    for b in points:
        state=index.at(b)
        header=rpc.req('eth_getBlockByNumber',[hex(b),False]);assert int(header['timestamp'],16)==state['timestamp']
        calls=[('eth_call',[{'to':a,'data':calldata(s,p)},hex(b),OVERRIDE]) for a,s,p in SPECS[:3]]
        vals=rpc.batch(calls);assert all(v is not None for v in vals)
        assert [int(v,16) for v in vals]==[state['withdrawable_wei'],state['max_redeem_shares_wei'],state['chi_ray']]
        assert state['max_redeem_shares_wei']*state['chi_ray']//RAY<=state['withdrawable_wei']
        evidence.append({'block':b,'block_hash':header['hash'],'timestamp':state['timestamp'],'passed':True})
    save(OUT/'validation.json',{'prior_capacity_rows_reconciled':count,'direct_calls_and_header_checks':evidence,
        'original_override_storage_validation':'data/raw/sky_zero_override_validation.json'})
    return count


def clusters(rows,gap_seconds=3600):
    groups=[]
    for row in rows:
        if groups and groups[-1]['next_sufficient_timestamp'] is not None and row['start_timestamp']-groups[-1]['next_sufficient_timestamp']<=gap_seconds:
            group=groups[-1];group['last_block']=row['last_block'];group['next_sufficient_block']=row['next_sufficient_block']
            group['next_sufficient_timestamp']=row['next_sufficient_timestamp'];group['last_utc']=row['last_utc'];group['right_censored']=row['right_censored']
            group['episode_ids'].append(row['episode_id']);group['episodes']+=1
        else:
            groups.append({'cluster_id':f"lt100k_cluster_b{row['first_block']}",'first_block':row['first_block'],
                'last_block':row['last_block'],'next_sufficient_block':row['next_sufficient_block'],
                'next_sufficient_timestamp':row['next_sufficient_timestamp'],'start_utc':row['start_utc'],
                'last_utc':row['last_utc'],'right_censored':row['right_censored'],'episodes':1,'episode_ids':[row['episode_id']]})
    save(OUT/'episode_clusters_gap_1h.json',{'maximum_reopening_gap_seconds':gap_seconds,
        'purpose':'Descriptive grouping of brief reopenings, not independent portfolio trades. Individual block-level episodes remain the primary manifest.',
        'clusters':groups})
    return groups


def method_report(summary,low,zero):
    root=ROOT/'reports/backtest_episode_method.md'
    longest=max(low,key=lambda x:x['observed_span_hours']);zlong=max(zero,key=lambda x:x['observed_span_hours'])
    text=f'''# Backtest liquidity episodes and size-specific redemption exits

The new backtest panel observes **every one of the {summary['end_of_block_states']:,} Ethereum blocks** from {FIRST:,} through {LAST:,}, covering 2025-11-16 02:37:11 through 2026-11-16 02:37:11 UTC. It finds **{len(low)} episodes with global stUSDS withdrawal capacity strictly below 100,000 USDS**, and **{len(zero)} strict-zero episodes**. This supersedes the earlier candidate-only episode count for the backtest; the original research files remain unchanged.

The earlier scan knew {summary['provisional_under100k_episodes']} under-100k episodes inside hourly low-liquidity candidate intervals. The complete scan adds **{summary['new_under100k_episodes']} shorter episodes** that hourly discovery missed. All earlier episode identifiers and boundaries reconcile. Identifiers use the first block (`lt100k_b<block>` or `zero_b<block>`), so adding missed episodes does not renumber existing work.

## What is measured

Each archive request runs a read-only Multicall at a numbered block and returns:

1. `maxWithdraw(syntheticOwner)`: global available USDS, in exact token wei.
2. `maxRedeem(syntheticOwner)`: the maximum number of shares the contract advertises as redeemable.
3. `convertToAssets(10^27)`: exact accrued `chi` in ray units, since `floor(10^27 × chi / 10^27) = chi`.
4. Multicall's block timestamp.

Only the synthetic owner's stUSDS balance mapping entry is increased in temporary `eth_call` state. Total supply, rates, debt, collateral, auction state, and all other account balances remain historical. The mapping slot was independently validated in the original [override evidence](../data/raw/sky_zero_override_validation.json). These are simulations, with no signed transaction or persistent blockchain mutation.

The contract's withdrawal cap is `floor(max(totalSupply × accruedChi − normalizedDebt × accruedDebtRate − auctionDue, 0) / RAY)`, capped by the holder's assets. Giving the synthetic holder ample shares removes the holder cap. Direct state reads therefore automatically include deposits, withdrawals, repayments, borrowing, rate changes, accrual, auction changes and governance effects, without assuming an exhaustive list of event signatures or monotonic liquidity. The implementation is retained in [StUsds.sol](../data/raw/sky_sources/StUsds.sol).

## Episode boundaries

`first_block` and `last_block` are inclusive end-of-block states satisfying the episode condition. `next_sufficient_block` is the first following state with at least 100,000 USDS capacity, or strictly positive capacity for the zero sensitivity. A null next block means right-censoring at the research anchor, not a future recovery. Left-censoring is separately flagged if an episode begins at the first observed block.

The longest observed under-100k episode begins {longest['start_utc']} and reaches the last observed state {longest['last_utc']}, spanning {longest['observed_span_hours']:.6f} hours. Its right-censored flag is `{longest['right_censored']}`. The longest strict-zero episode begins {zlong['start_utc']} and has {zlong['observed_span_hours']:.6f} hours between its first and last zero state; its first following positive state is {zlong['next_sufficient_utc']}.

The optional `episode_clusters_gap_1h.json` groups episodes separated by reopenings no longer than one hour, making repeated short replenishments easier to describe. It does not replace the exact episode manifest or make overlapping hypothetical trades independent.

## Actual position-size exit lookup

`from scripts.backtest_episodes import first_redemption_exit`

`first_redemption_exit(entry_block, shares_wei, anchor_end=26424638, include_entry=False)` searches **every later block** for the first global `maxRedeem` that covers the position's entire share count. `include_entry=True` provides a separate same-state exit sensitivity. Crossing the episode's 100k threshold is insufficient when the position needs more. A position smaller than 100k may conversely become redeemable before its episode ends.

The exit share test uses exact integers and the contemporaneous contract view, without assuming a monotonic NAV or extrapolating rates. Redemption assets are `floor(shares × chi / RAY)`. At a returned exit, the helper independently re-reads `maxRedeem`, verifies `previewRedeem(shares)`, and simulates the actual `redeem(shares, receiver, owner)` call with the temporary holder balance. It checks the returned assets and records the block hash. A position that never becomes fully redeemable is returned as `right_censored`, with no invented exit or realized return.

The convention prices entry at its end-of-block state and begins exit eligibility at the next block. An observed state is not a guaranteed fill: a real transaction observing block B normally lands in B+1 or later, liquidity can be consumed before inclusion, and brief liquidity between transactions inside a block is not measured. The research therefore identifies the first observed full-capacity state, not the earliest transaction an actual holder could have executed. A next-block delay or priority assumption belongs in the execution sensitivity.

The per-entry exports retain both conventions. If the entry state already supports the entire redemption, classify the same-state case as an **immediate redemption opportunity**, with zero holding time and undefined annualized return. Do not turn the next block's timestamp into an artificial 12-second investment period and report its inflated annualized return. Immediate eligibility also requires the recorded same-state `redeem` simulation to succeed.

The helper uses the historical path. It does not add counterfactual primary deposits, alter subsequent borrowers, reserve liquidity for the strategy, or model its effect on other users. Entry trades, financing, liquidation survival, fees and competing uses of capital are handled by the other backtest components.

## Evidence and reproduction

- `data/backtest/episodes/episodes_lt100k.csv` and `.json`: primary complete episode manifest.
- `episodes_zero.csv` and `.json`: strict-zero sensitivity.
- `state_chunks/*.csv.gz`: resumable exact block states, with columns `block,timestamp,withdrawable_wei,max_redeem_shares_wei,chi_ray`.
- `cache/state_index.npz`: rebuildable integer index for rapid repeated searches; `StateIndex.at(block)` exposes exact state. Compressed raw chunks are the retained source; the duplicate cache can be excluded from Git.
- `exit_queries/*.json`: individual successful/censored exit lookups and direct-call validation.
- `exits_best_1`, `exits_best_1000`, and `exits_best_dollar` CSV/JSON files: both exit conventions for all DEX entry objectives, with input-file hashes in `entry_exits_summary.json`.
- `rpc_method.json`, `validation.json`, and `manifest.json`: snapshot, exact call/override, coverage and checks.

The complete scan reconciles {summary['prior_capacity_rows_reconciled']:,} previously saved capacity observations. Independent direct calls and block headers validate timestamp, capacity, maxRedeem and chi at 54 points including both endpoints. Missing RPC responses are fatal; they are never converted to zero capacity.

Run `PYTHONPATH=. .venv/bin/python scripts/backtest_episodes.py` to resume collection and rebuild manifests, or add `--index-only` once collection is complete. Existing complete chunks are reused. Once DEX entry files exist, `--entry-exits-only` exports all three position-specific exit panels and their on-chain simulation evidence.
'''
    root.write_text(text)


def first_redemption_exit(entry_block,shares_wei,anchor_end=LAST,include_entry=False):
    """First later block where global maxRedeem supports all shares.

    Entry is priced at its end-of-block state; exit eligibility begins at the
    next block. Returned block is an observed state, not guaranteed inclusion or
    priority. Uses observed historical liquidity, without adding counterfactual
    deposits/swaps or altering other participants' flows.
    """
    entry_block=int(entry_block);shares_wei=int(shares_wei);anchor_end=int(anchor_end)
    assert FIRST<=entry_block<=anchor_end<=LAST and shares_wei>0
    index=get_index();start=entry_block if include_entry else entry_block+1
    good=index.compare('redeem',shares_wei,start,anchor_end) if start<=anchor_end else np.array([],dtype=bool)
    candidates=np.flatnonzero(good)
    common={'entry_block':entry_block,'shares_wei':str(shares_wei),'anchor_end_block':anchor_end,
            'include_entry_block':bool(include_entry),'search_start_block':start,
            'entry_state_has_full_capacity':index.number('redeem',entry_block)>=shares_wei,
            'execution_convention':'entry end-of-block quote; same-state exit sensitivity' if include_entry else 'entry end-of-block quote; exit eligibility starts next block; first observed full maxRedeem capacity, not guaranteed transaction priority'}
    if not len(candidates):
        result={**common,'status':'right_censored','exit_block':None,'exit_timestamp':None,
                'exit_utc':None,'redemption_assets_wei':None,'last_observation':index.at(anchor_end)}
    else:
        b=start+int(candidates[0]);state=index.at(b);assets=shares_wei*state['chi_ray']//RAY
        assert assets<=state['withdrawable_wei']
        assert b==start or index.number('redeem',b-1)<shares_wei
        rpc=ResearchRpc(timeout=120)
        max_out,preview,redeem_result=rpc.batch([
            ('eth_call',[{'to':STUSDS,'data':calldata('maxRedeem(address)',[OWNER])},hex(b),OVERRIDE]),
            ('eth_call',[{'to':STUSDS,'data':calldata('previewRedeem(uint256)',[shares_wei])},hex(b)]),
            ('eth_call',[{'from':OWNER,'to':STUSDS,'data':calldata('redeem(uint256,address,address)',[shares_wei,OWNER,OWNER])},hex(b),OVERRIDE])])
        assert max_out is not None and preview is not None and redeem_result is not None,'Candidate redemption simulation failed'
        assert int(max_out,16)==state['max_redeem_shares_wei'] and int(preview,16)==assets
        assert int(redeem_result,16)==assets,'Historical redemption simulation disagrees with preview'
        header=rpc.req('eth_getBlockByNumber',[hex(b),False]);assert int(header['timestamp'],16)==state['timestamp']
        result={**common,'status':'fully_redeemable','exit_block':b,'exit_timestamp':state['timestamp'],
                'exit_utc':state['datetime_utc'],'exit_block_hash':header['hash'],
                'redemption_assets_wei':str(assets),'redemption_assets_usds':assets/WAD,
                'holding_seconds':state['timestamp']-int(index.timestamps[entry_block-FIRST]),
                'exit_state':state,'previous_max_redeem_shares_wei':str(index.number('redeem',b-1)),
                'validation':{'maxRedeem_raw':max_out,'previewRedeem_raw':preview,'redeem_simulation_raw':redeem_result,
                    'method':'read-only eth_call redeem with one synthetic holder balance override; no transaction submitted','passed':True}}
    path=OUT/'exit_queries';path.mkdir(exist_ok=True)
    save(path/f'{entry_block}_{shares_wei}_{anchor_end}_{"same" if include_entry else "next"}.json',result)
    return result


def export_entry_exits():
    """Read all three DEX entry objectives and export position-specific exits."""
    index=get_index();summaries={};memo={};inputs=[]
    for name in ['1','1000','dollar']:
        source=ROOT/f'data/backtest/entries/entries_best_{name}.csv'
        rows=list(csv.DictReader(source.open()));out=[]
        inputs.append({'path':str(source.relative_to(ROOT)),'sha256':hashlib.sha256(source.read_bytes()).hexdigest()})
        for entry in rows:
            common={'episode_id':entry['episode_id'],'selection_objective':entry['selection_objective'],
                    'entry_validity':entry['validity'],'entry_block':int(entry['entry_block']) if entry['entry_block'] else None,
                    'entry_utc':entry['entry_utc'] or None,'entry_venue':entry['venue'] or None,
                    'input_usds_wei':entry['input_usds_wei'] or None,'stusdsout_wei':entry['stusdsout_wei'] or None}
            if not entry['entry_block'] or not entry['stusdsout_wei'] or int(entry['stusdsout_wei'])<=0:
                out.append({**common,'status':'no_entry','exit_block':None,'same_state_exit_block':None,
                            'reason':entry['validity']});continue
            b=int(entry['entry_block']);shares=int(entry['stusdsout_wei'])
            key=(b,shares,False)
            if key not in memo:memo[key]=first_redemption_exit(b,shares)
            result=memo[key]
            if result['entry_state_has_full_capacity']:
                key=(b,shares,True)
                if key not in memo:memo[key]=first_redemption_exit(b,shares,include_entry=True)
                same=memo[key]
            else:same=result
            query_name=f'{b}_{shares}_{LAST}_next.json'
            out.append({**common,'status':result['status'],'exit_block':result['exit_block'],
                'exit_utc':result['exit_utc'],'exit_timestamp':result['exit_timestamp'],
                'exit_block_hash':result.get('exit_block_hash'),'redemption_assets_wei':result['redemption_assets_wei'],
                'redemption_assets_usds':result.get('redemption_assets_usds'),
                'holding_seconds':result.get('holding_seconds'),'holding_hours':result['holding_seconds']/3600 if result.get('holding_seconds') is not None else None,
                'entry_state_has_full_capacity':result['entry_state_has_full_capacity'],
                'same_state_exit_block':same['exit_block'],'same_state_exit_utc':same['exit_utc'],
                'same_state_redemption_assets_wei':same['redemption_assets_wei'],
                'same_state_status':same['status'],'same_state_holding_seconds':same.get('holding_seconds'),
                'immediate_redemption':bool(result['entry_state_has_full_capacity']),
                'same_state_query_evidence':f'data/backtest/episodes/exit_queries/{b}_{shares}_{LAST}_{"same" if result["entry_state_has_full_capacity"] else "next"}.json',
                'censored_at_block':LAST if result['status']=='right_censored' else None,
                'exit_query_evidence':f'data/backtest/episodes/exit_queries/{query_name}'})
        save(OUT/f'exits_best_{name}.json',out)
        fields=list(dict.fromkeys(k for row in out for k in row))
        with (OUT/f'exits_best_{name}.csv').open('w',newline='') as f:
            w=csv.DictWriter(f,fields);w.writeheader();w.writerows(out)
        summaries[name]={key:sum(r['status']==key for r in out) for key in ['fully_redeemable','right_censored','no_entry']}
        summaries[name]['same_state_capacity_entries']=sum(r.get('entry_state_has_full_capacity',False) for r in out)
        print('Entry exits',name,summaries[name],flush=True)
    save(OUT/'entry_exits_summary.json',{'snapshot':SNAP,'entry_files':inputs,'objectives':summaries,
        'execution_convention':'Both conventions retained: next-state eligible exit, and same-state redemption when entry already has full capacity. Same-state holding time is zero; its annualized return is undefined.',
        'scope':'Historical unfinanced gross-share redemption eligibility. Morpho repayment, liquidation survival and trade costs are separate financing analysis.',
        'unique_direct_exit_queries':len(memo)})


def build():
    index=get_index();low=episodes(index,100000);zero=episodes(index,0);checked=validate(index)
    old=list(csv.DictReader((OUT/'episodes_lt100k_provisional.csv').open())) if (OUT/'episodes_lt100k_provisional.csv').exists() else []
    new={r['episode_id']:r for r in low}
    for r in old:
        assert r['episode_id'] in new and new[r['episode_id']]['last_block']==int(r['last_block'])
    summary={'status':'complete_year_every_block','snapshot':SNAP,'first_block':FIRST,'last_block':LAST,
             'end_of_block_states':LAST-FIRST+1,'under100k_episodes':len(low),'zero_episodes':len(zero),
             'provisional_under100k_episodes':len(old),'new_under100k_episodes':len(low)-len(old),
             'provisional_ids_and_boundaries_preserved':True,'prior_capacity_rows_reconciled':checked,
             'main_manifest':'episodes_lt100k.csv','zero_manifest':'episodes_zero.csv',
             'state_schema':'block,timestamp,withdrawable_wei,max_redeem_shares_wei,chi_ray',
             'coverage':'Every Ethereum block in the exact 365-day window, inclusive. Intrablock transient capacity and transaction priority are not modeled.'}
    groups=clusters(low);summary['clusters_with_max_one_hour_reopening']=len(groups)
    save(OUT/'manifest.json',summary);method_report(summary,low,zero);print(json.dumps(summary,indent=2),flush=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('--index-only',action='store_true');p.add_argument('--entry-exits-only',action='store_true');p.add_argument('--workers',type=int,default=8)
    args=p.parse_args()
    if args.entry_exits_only:export_entry_exits();return
    if not args.index_only:scan(args.workers)
    build()


if __name__=='__main__':main()
