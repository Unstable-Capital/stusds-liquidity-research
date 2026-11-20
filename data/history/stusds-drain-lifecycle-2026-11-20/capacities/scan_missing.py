"""Read missing inception-prefix and newest-tail states without changing old ledgers."""
import gzip
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from scripts import backtest_episodes as previous
from common.research_rpc import ResearchRpc

FIRST = 23517637
SNAP = json.loads((HERE.parent / "snapshot.json").read_text())
LAST = SNAP["block"]
OLD_EXTENDED_END = 26448189


def scan():
    rpc = ResearchRpc()
    rpc.verify_chain()
    header = rpc.req("eth_getBlockByNumber", [hex(LAST), False])
    assert header["hash"] == SNAP["block_hash"]
    ranges = [("prefix", FIRST, previous.FIRST - 1), ("tail", OLD_EXTENDED_END + 1, LAST)]
    manifests = []
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for label, first, last in ranges:
            folder = HERE / label
            folder.mkdir(exist_ok=True)
            for lo in range(first, last + 1, 20000):
                hi = min(last, lo + 19999)
                path = folder / f"{lo}_{hi}.csv.gz"
                if not path.exists():
                    batches = [list(range(b, min(b+300, hi+1))) for b in range(lo, hi+1, 300)]
                    rows = [r for batch in pool.map(previous.fetch, batches) for r in batch]
                    assert [r[0] for r in rows] == list(range(lo, hi+1))
                    temp = path.with_suffix(".gz.tmp")
                    with gzip.open(temp, "wt", compresslevel=5) as f:
                        f.write("block,timestamp,withdrawable_wei,max_redeem_shares_wei,chi_ray\n")
                        f.writelines(",".join(map(str,r)) + "\n" for r in rows)
                    temp.replace(path)
                else:
                    rows = list(previous.read_chunk(path))
                    assert [r[0] for r in rows] == list(range(lo, hi+1))
                manifests.append(dict(path=str(path.relative_to(ROOT)), first_block=lo, last_block=hi,
                    rows=len(rows), first_timestamp=rows[0][1], last_timestamp=rows[-1][1],
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
                print(label, hi, "elapsed", round(time.monotonic()-started,1), flush=True)
    evidence = dict(snapshot=SNAP, first_funded_block=FIRST, ranges=ranges, chunks=manifests,
                    calls=previous.CALL, specs=previous.SPECS, override=previous.OVERRIDE,
                    method="Read-only archive Multicall. Only one synthetic holder share balance is overridden.")
    (HERE / "new_state_manifest.json").write_text(json.dumps(evidence,indent=2)+"\n")


if __name__ == "__main__":
    scan()
