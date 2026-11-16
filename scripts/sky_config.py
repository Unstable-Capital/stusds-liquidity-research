"""Record pinned rate-setter, keeper and oracle configuration."""
import json
from eth_abi import decode
from common.rpc import calldata
from sky_collect import ResearchRpc, C, M, RAW

r=ResearchRpc(timeout=120);b=M['block'];out={'block':b,'calls':{}}
for key in ['PIP_SKY','LOCKSTAKE_ORACLE']:
    for sig in ['peek()','peep()']:
        value=r.req('eth_call',[{'to':C[key],'from':C['LOCKSTAKE_ORACLE'] if key=='PIP_SKY' else C['MCD_SPOT'],'data':calldata(sig)},hex(b)])
        out['calls'][key+'.'+sig]={'raw':value,'decoded':list(decode(['uint256','bool'],bytes.fromhex(value[2:]))) if value else None}
for key,sigs in {'STUSDS_RATE_SETTER':{'strCfg()':['uint16']*3,'dutyCfg()':['uint16']*3,'tau()':['uint64'],'bad()':['uint8'],'maxLine()':['uint256'],'maxCap()':['uint256']},'STUSDS':{'getImplementation()':['address']},'LOCKSTAKE_ORACLE':{'cap()':['uint256'],'hop()':['uint16']},'MCD_DOG':{'live()':['uint256']}}.items():
    for sig,outs in sigs.items():out['calls'][key+'.'+sig]=r.call(C[key],sig,out_types=outs,block=b)
out['registry']={}
for i in range(r.call(C['STUSDS_VALUE_REGISTRY'],'count()',block=b)):
    k,v=r.call(C['STUSDS_VALUE_REGISTRY'],'get(uint256)',[i],['bytes32','int256'],block=b)
    out['registry'][k.decode().rstrip('\0')]=v
(RAW/'sky_current_config.json').write_text(json.dumps(out,indent=2))
print('Pinned Sky configuration written')
