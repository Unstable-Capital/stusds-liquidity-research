"""Freeze finalized chain state and create exact historical timestamp/block grid."""
import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--refresh', action='store_true')
    p.add_argument('--days', type=int, default=30)
    p.add_argument('--suffix', default='')
    args = p.parse_args()
    rpc = ResearchRpc()
    rpc.verify_chain()
    path = ROOT/'data/snapshot.json'
    if args.refresh or not path.exists():
        b = rpc.req('eth_getBlockByNumber', ['finalized', False])
        ts = int(b['timestamp'], 16)
        meta = dict(chain_id=1, block=int(b['number'],16), block_hash=b['hash'],
                    timestamp=ts, as_of_utc=datetime.fromtimestamp(ts,timezone.utc).isoformat(),
                    start_timestamp=ts-30*86400, sampling_interval_seconds=3600,
                    provider='local_private_ethereum_archive',
                    retrieved_at_utc=datetime.now(timezone.utc).isoformat())
        path.write_text(json.dumps(meta,indent=2)+'\n')
    meta = json.loads(path.read_text())
    meta['start_timestamp']=meta['timestamp']-args.days*86400
    meta['window_days']=args.days
    if args.suffix:
        (ROOT/f'data/snapshot{args.suffix}.json').write_text(json.dumps(meta,indent=2)+'\n')
    targets = list(range(meta['start_timestamp'], meta['timestamp']+1, 3600))
    first=rpc.block_at(targets[0])
    bounds = [[first,meta['block']+1] for _ in targets]
    cache = {}
    def get_blocks(numbers):
        missing = list(dict.fromkeys(n for n in numbers if n not in cache))
        for i in range(0,len(missing),100):
            chunk = missing[i:i+100]
            result = rpc.batch([('eth_getBlockByNumber',[hex(n),False]) for n in chunk])
            for n,b in zip(chunk,result):
                if not b: raise RuntimeError(f'Missing block {n}')
                cache[n] = {k:b[k] for k in ['number','timestamp','hash']}
    get_blocks([first,meta['block']])
    guesses=[first+int((target-targets[0])*(meta['block']-first)/(targets[-1]-targets[0])) for target in targets]
    done=set()
    while len(done)<len(targets):
        indices = [i for i in range(len(targets)) if i not in done]
        mids = [guesses[i] for i in indices]
        get_blocks(mids)
        for i,mid in zip(indices,mids):
            ts=int(cache[mid]['timestamp'],16)
            if ts<=targets[i]:bounds[i][0]=mid
            else:bounds[i][1]=mid
            lo,hi=bounds[i]
            if ts==targets[i] or hi-lo<=1:
                done.add(i)
                continue
            # Ethereum post-merge blocks are at least 12 seconds apart. Jump
            # close, then clamp to a verified narrowing bracket. Missing slots
            # can never leave a cycle because each next probe is strictly inside.
            guesses[i]=max(lo+1,min(hi-1,mid+(targets[i]-ts)//12))
        print(f'Located {len(done)}/{len(targets)} timestamps',flush=True)
    get_blocks([lo for lo,hi in bounds])
    rows=[]
    for target,(n,_) in zip(targets,bounds):
        b=cache[n];ts=int(b['timestamp'],16)
        rows.append(dict(target_timestamp=target,block=n,timestamp=ts,
                         datetime_utc=datetime.fromtimestamp(ts,timezone.utc).isoformat(),block_hash=b['hash']))
    with (ROOT/f'data/blocks{args.suffix}.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    print(f'{len(rows)} hourly blocks, {rows[0]["block"]}..{rows[-1]["block"]}')

if __name__=='__main__':main()
