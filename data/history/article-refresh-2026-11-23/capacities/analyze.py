"""Append exact post-Nov20 states to the pinned inception-to-Nov20 panel."""
import importlib.util
import json
import sys
import hashlib
from pathlib import Path
import numpy as np

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
ORIGINAL=(Path(__file__).resolve().parents[4] / 'data/history/stusds-drain-lifecycle-2026-11-20/capacities/analyze.py')
SNAP=json.loads((HERE.parent/'snapshot.json').read_text())


def module(name):
    spec=importlib.util.spec_from_file_location(name,ORIGINAL)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


BASE=module('prior_capacity_panel')
FIRST=BASE.FIRST
LAST=SNAP['block']
number=BASE.number
at=BASE.at
block_at=BASE.block_at
condition_mask=BASE.condition_mask
utc=BASE.utc


def save(name,value):
    (HERE/name).write_text(json.dumps(value,indent=2,default=str)+'\n')


def load_panel():
    panel=BASE.load_panel()
    next_block=panel['last_block']+1
    parts=[panel]
    sources=list(panel['sources'])
    for path in sorted((HERE/'tail').glob('*.csv.gz')):
        rows=list(BASE.previous.read_chunk(path))
        assert [r[0] for r in rows]==list(range(next_block,next_block+len(rows)))
        next_block+=len(rows);parts.append(BASE.row_arrays(rows))
        sources.append(dict(path=str(path),first_block=rows[0][0],last_block=rows[-1][0],rows=len(rows),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    assert next_block==LAST+1
    result={k:np.concatenate([part[k] for part in parts]) for k in BASE.KEYS}
    assert len(result['timestamps'])==LAST-FIRST+1
    assert np.all(np.diff(result['timestamps'].astype(np.int64))>0)
    assert int(result['timestamps'][-1])==SNAP['timestamp']
    result.update(first_block=FIRST,last_block=LAST,sources=sources)
    return result


def main():
    processor=module('refreshed_capacity_metrics')
    processor.HERE=HERE;processor.SNAP=SNAP;processor.LAST=LAST;processor.load_panel=load_panel
    processor.main()


if __name__=='__main__':main()
