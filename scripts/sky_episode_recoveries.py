"""Identify replenishing events in the longest exact zero episodes' first positive block."""
import json
import pandas as pd
from eth_utils import keccak
from eth_abi import decode
from sky_collect import ResearchRpc,C,RAW,OUT,WAD

r=ResearchRpc();z=pd.read_csv(OUT/'sky_exact_zero_runs_1y.csv').sort_values('zero_observed_span_hours',ascending=False).head(5)
mp={'0x'+keccak(text=sig).hex():(name,types,ix) for name,sig,types,ix in [
    ('Deposit','Deposit(address,address,uint256,uint256)',['uint256','uint256'],0),
    ('Withdraw','Withdraw(address,address,address,uint256,uint256)',['uint256','uint256'],0),
    ('Wipe','Wipe(address,uint256,uint256)',['uint256'],0),
    ('Draw','Draw(address,uint256,address,uint256)',['address','uint256'],1)]}
out=[];raw=[]
for row in z.itertuples():
    b=int(row.next_positive_block)
    logs=r.req('eth_getLogs',[{'address':[C['STUSDS'],C['LOCKSTAKE_ENGINE']],
        'fromBlock':hex(b),'toBlock':hex(b),'topics':[list(mp)]}])
    assert logs is not None
    raw.extend(logs)
    for e in logs:
        name,types,ix=mp[e['topics'][0]];values=decode(types,bytes.fromhex(e['data'][2:]))
        out.append({'zero_start_utc':row.start_utc,'recovery_utc':row.next_positive_utc,
            'recovery_block':b,'event':name,'amount_usds':values[ix]/WAD,
            'transaction_hash':e['transactionHash']})
(RAW/'sky_episode_recovery_logs.json').write_text(json.dumps(raw,indent=2))
pd.DataFrame(out).to_csv(OUT/'sky_episode_recoveries.csv',index=False)
print(pd.DataFrame(out).to_string(index=False))
