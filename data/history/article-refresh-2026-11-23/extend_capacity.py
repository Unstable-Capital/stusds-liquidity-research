"""Read every new block once using the existing verified four-call payload."""
import concurrent.futures as cf
import csv,gzip,hashlib,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
BASE=(Path(__file__).resolve().parents[3])
sys.path.insert(0,str(BASE))
from scripts import backtest_episodes as b
from common.research_rpc import ResearchRpc

HERE=Path(__file__).resolve().parent
SNAP=json.loads((HERE/'snapshot.json').read_text())
PREVIOUS=json.loads((BASE/'data/history/stusds-drain-lifecycle-2026-11-20/snapshot.json').read_text())


def main():
    r=ResearchRpc(timeout=120);r.verify_chain()
    assert r.req('eth_getBlockByNumber',[hex(SNAP['block']),False])['hash']==SNAP['block_hash']
    out=HERE/'capacities/tail';out.mkdir(parents=True,exist_ok=True)
    first=PREVIOUS['block']+1;last=SNAP['block'];path=out/f'{first}_{last}.csv.gz'
    if not path.exists():
        batches=[list(range(n,min(n+400,last+1))) for n in range(first,last+1,400)]
        with cf.ThreadPoolExecutor(max_workers=8) as pool:
            rows=[row for chunk in pool.map(b.fetch,batches) for row in chunk]
        assert [x[0] for x in rows]==list(range(first,last+1))
        with gzip.open(path,'wt',newline='') as f:
            w=csv.writer(f,lineterminator='\n');w.writerow(['block','timestamp','withdrawable_wei','max_redeem_shares_wei','chi_ray']);w.writerows(rows)
    rows=list(b.read_chunk(path));assert rows[-1][1]==SNAP['timestamp']
    (HERE/'capacities/incremental_manifest.json').write_text(json.dumps(dict(snapshot=SNAP,prior_snapshot=PREVIOUS,first_block=first,last_block=last,
        rows=len(rows),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),path=str(path.relative_to(HERE)),
        call=b.CALL,override=b.OVERRIDE,scope='Only a synthetic owner share balance is overridden. Global historical accounting is unchanged.'),indent=2)+'\n')
    print('Exact new block states',len(rows),'last withdrawable',rows[-1][2]/1e18,flush=True)


if __name__=='__main__':main()
