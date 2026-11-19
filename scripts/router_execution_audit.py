"""Build unsigned aggregator calldata and measure read-only eth_call execution.

Only a synthetic wallet's input-token balance and its research helper code are
overridden. Approvals are simulated normally inside the ephemeral call. No
protocol cash, vault limits, oracle data, or pool reserves are overridden.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from eth_abi import encode, decode
from eth_utils import keccak, to_checksum_address

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc

OUT = ROOT / "data/live/router-audit-2026-11-19/execution"
WALLET = "0x00000000000000000000000000000000a70a1c19"
ORIGIN = "0x000000000000000000000000000000000000babe"
PARA_WALLET = "0x3d3eB0d658a73c3C537e5669a66D60783c040B8a"
PARA_ORIGIN = "0x63d3A6E74557b1C57A81894A608cb39Ca271718F"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
USDS = "0xdc035d45d973e3ec169d2276ddab16f1e407384f"
STUSDS = "0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9"
BALANCE_SLOTS = {USDC: 9, USDS: 2, STUSDS: 2}
SOLC = os.environ.get("SOLC_MODULE_DIR", str(ROOT / "node_modules" / "solc"))

SOURCE = '''// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
interface Token { function balanceOf(address) external view returns(uint256); }
contract RouterExecutionProbe {
    receive() external payable {}
    function execute(address input,address output,address spender,address target,
                     uint256 amount,uint256 value,bytes calldata callData)
        external returns(bool success,bytes memory response,uint256[5] memory balances) {
        balances[0]=Token(input).balanceOf(address(this));
        balances[2]=Token(output).balanceOf(address(this));
        (bool approved,bytes memory ret)=input.call(abi.encodeWithSignature("approve(address,uint256)",spender,amount));
        require(approved && (ret.length==0 || abi.decode(ret,(bool))),"approval failed");
        uint256 g=gasleft();
        (success,response)=target.call{value:value}(callData);
        balances[4]=g-gasleft();
        balances[1]=Token(input).balanceOf(address(this));
        balances[3]=Token(output).balanceOf(address(this));
    }
}
'''


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def compile_probe():
    OUT.mkdir(parents=True, exist_ok=True)
    source_path = OUT / "RouterExecutionProbe.sol"
    source_path.write_text(SOURCE)
    source_hash = hashlib.sha256(SOURCE.encode()).hexdigest()
    path = OUT / "compiler.json"
    if path.exists():
        result = json.loads(path.read_text())
        if result["source_sha256"] == source_hash:
            result["runtime_keccak256"]="0x"+keccak(bytes.fromhex(result["runtime"][2:])).hex()
            save(path,result)
            return result
    config = {"language":"Solidity", "sources":{"RouterExecutionProbe.sol":{"content":SOURCE}},
              "settings":{"optimizer":{"enabled":True,"runs":200},"viaIR":True,"evmVersion":"cancun",
                          "outputSelection":{"*":{"*":["abi","evm.deployedBytecode.object"]}}}}
    js = "const fs=require('fs');const s=require(process.argv[1]);process.stdout.write(JSON.stringify({version:s.version(),output:JSON.parse(s.compile(fs.readFileSync(0,'utf8')))}));"
    process = subprocess.run(["node","-e",js,SOLC],input=json.dumps(config),text=True,capture_output=True,check=True)
    result=json.loads(process.stdout)
    errors=[e for e in result["output"].get("errors",[]) if e["severity"]=="error"]
    assert not errors,errors
    contract=result["output"]["contracts"]["RouterExecutionProbe.sol"]["RouterExecutionProbe"]
    obj={"version":result["version"],"settings":config["settings"],"source_sha256":source_hash,
         "compiler_sha256":hashlib.sha256(Path(SOLC,"soljson.js").read_bytes()).hexdigest(),
         "abi":contract["abi"],"runtime":"0x"+contract["evm"]["deployedBytecode"]["object"]}
    obj["runtime_keccak256"]="0x"+keccak(bytes.fromhex(obj["runtime"][2:])).hex()
    save(path,obj)
    return obj


def post(label, url, body, params=None, headers=None):
    artifact={"label":label,"url":url,"body":body,"params":params,"headers":headers,
              "started_at_utc":now()}
    try:
        response=requests.post(url,json=body,params=params,headers=headers,timeout=45)
        artifact.update(http_status=response.status_code,received_at_utc=now(),
                        response_sha256=hashlib.sha256(response.content).hexdigest(),
                        response_headers={k:v for k,v in response.headers.items() if k.lower() in ["date","content-type","retry-after"]})
        try: artifact["response"]=response.json()
        except ValueError: artifact["response_text"]=response.text
    except requests.RequestException as error:
        artifact.update(error=type(error).__name__,received_at_utc=now())
    save(OUT/(label+"_build.json"),artifact)
    return artifact


def build(provider, quote, label, slippage_bps=100):
    """quote is the unmodified provider response, not our observation wrapper."""
    if provider.lower().startswith("kyber"):
        wallet,origin=WALLET,ORIGIN
        route=quote["data"]["routeSummary"]
        body={"routeSummary":route,"sender":WALLET,"recipient":WALLET,"origin":ORIGIN,
              "slippageTolerance":slippage_bps,"deadline":int(time.time())+3600,
              "enableGasEstimation":False,"source":"unstable-capital-research"}
        artifact=post(label,"https://aggregator-api.kyberswap.com/ethereum/api/v1/route/build",body,
                      headers={"x-client-id":"unstable-capital-research"})
        response=artifact.get("response",{}).get("data",{})
        if not response.get("data"): return artifact,None
        target=response.get("routerAddress",quote["data"]["routerAddress"])
        tx={"to":target,"from":WALLET,"value":"0","data":response["data"]}
        meta={"input":route["tokenIn"],"output":route["tokenOut"],"amount":int(route["amountIn"]),
              "quoted_output":int(route["amountOut"]),"built_output":int(response.get("amountOut",route["amountOut"])),
              "spender":target,"fees":route.get("extraFee"),"route_id":route.get("routeID")}
    else:
        # Some public builders reject low numerical addresses despite valid
        # EVM syntax. These deterministic synthetic accounts have no known key.
        wallet,origin=PARA_WALLET,PARA_ORIGIN
        route=quote["priceRoute"]
        body={"srcToken":route["srcToken"],"destToken":route["destToken"],"srcAmount":route["srcAmount"],
              "srcDecimals":route["srcDecimals"],"destDecimals":route["destDecimals"],
              "priceRoute":route,"userAddress":wallet,"txOrigin":origin,"receiver":wallet,
              "slippage":slippage_bps,"deadline":int(time.time())+3600}
        artifact=post(label,"https://api.paraswap.io/transactions/1",body,
                      params={"ignoreChecks":"true","ignoreGasEstimate":"true"})
        tx=artifact.get("response",{})
        if not tx.get("data") or not tx.get("to"): return artifact,None
        meta={"input":route["srcToken"],"output":route["destToken"],"amount":int(route["srcAmount"]),
              "quoted_output":int(route.get("destAmountAfterFee",route["destAmount"])),
              "before_fee_output":int(route["destAmount"]),"built_output":None,
              "spender":route["tokenTransferProxy"],"fees":{"partner":route.get("partner"),"partnerFee":route.get("partnerFee")},
              "quote_block":route.get("blockNumber")}
    meta.update(provider=provider,slippage_bps=slippage_bps,tx=tx,wallet=wallet,origin=origin)
    save(OUT/(label+"_transaction.json"),meta)
    return artifact,meta


def calldata(signature,types,values):
    return "0x"+(keccak(text=signature)[:4]+encode(types,values)).hex()


def decode_revert(raw):
    if not raw: return None
    raw=raw if isinstance(raw,str) else "0x"+raw.hex()
    if raw.startswith("0x08c379a0"):
        try:return decode(["string"],bytes.fromhex(raw[10:]))[0]
        except Exception:pass
    if raw.startswith("0x4e487b71"):
        try:return "Panic("+str(int(raw[10:],16))+")"
        except Exception:pass
    return raw


def simulate(meta,label,block=None):
    rpc=ResearchRpc(timeout=120);assert rpc.verify_chain()==1
    block=rpc.head() if block is None else int(block)
    header=rpc.req("eth_getBlockByNumber",[hex(block),False]);assert header
    token_in,token_out=meta["input"].lower(),meta["output"].lower()
    wallet,origin=meta.get("wallet",WALLET),meta.get("origin",ORIGIN)
    assert token_in in BALANCE_SLOTS
    amount=meta["amount"]
    slot="0x"+keccak(encode(["address","uint256"],[wallet,BALANCE_SLOTS[token_in]])).hex()
    compiled=compile_probe()
    value=int(meta["tx"].get("value",0))
    assert value==0,"ERC20-only audit must not send native value"
    override={token_in:{"stateDiff":{slot:"0x"+amount.to_bytes(32,"big").hex()}},wallet:{"code":compiled["runtime"]}}
    raw_balance=rpc.req("eth_call",[{"to":token_in,"data":calldata("balanceOf(address)",["address"],[wallet])},hex(block),override])
    assert raw_balance and int(raw_balance,16)==amount,"Synthetic wallet funding must be validated"
    data=calldata("execute(address,address,address,address,uint256,uint256,bytes)",
                  ["address"]*4+["uint256","uint256","bytes"],
                  [token_in,token_out,meta["spender"],meta["tx"]["to"],amount,value,bytes.fromhex(meta["tx"]["data"][2:])])
    request={"jsonrpc":"2.0","id":1,"method":"eth_call", "params":[{"from":origin,"to":wallet,"data":data,"gas":hex(20_000_000)},hex(block),override]}
    # The RPC endpoint is deliberately omitted from saved provenance and output.
    response=rpc.s.post(rpc.url,json=request,timeout=120).json()
    decoded=None
    if response.get("result"):
        ok,ret,balances=decode(["bool","bytes","uint256[5]"],bytes.fromhex(response["result"][2:]))
        decoded={"router_success":ok,"router_return":"0x"+ret.hex(),"revert_reason":None if ok else decode_revert(ret),
                 "input_before":balances[0],"input_after":balances[1],"output_before":balances[2],"output_after":balances[3],
                 "input_consumed":balances[0]-balances[1],"output_received":balances[3]-balances[2],"router_internal_gas":balances[4]}
        decoded["output_vs_quote_bps"]=(decoded["output_received"]/meta["quoted_output"]-1)*10000 if ok and meta["quoted_output"] else None
        if ok: assert 0 <= decoded["input_consumed"] <= amount and decoded["output_received"] > 0
        else: assert decoded["input_consumed"] == decoded["output_received"] == 0
    result={"label":label,"created_at_utc":now(),"block":block,"block_hash":header["hash"],"timestamp":int(header["timestamp"],16),
            "metadata":meta,"balance_slot":BALANCE_SLOTS[token_in],"balance_validation_raw":raw_balance,
            "source_sha256":compiled["source_sha256"],"request":request,"response":response,"decoded":decoded,
            "scope":"Actual built router calldata; only synthetic wallet balance/helper code overrides. No signing, transactions, protocol liquidity overrides or limits bypasses."}
    save(OUT/(label+"_simulation.json"),result)
    print(label,json.dumps({"block":block,"decoded":decoded,"outer_error":response.get("error")}),flush=True)
    return result


def summarize():
    rows=[]
    for path in sorted(OUT.glob("*_simulation.json")):
        obj=json.loads(path.read_text());m=obj["metadata"];d=obj.get("decoded")
        decimals=18 if m["output"].lower()==STUSDS else 6
        rows.append({"label":obj["label"],"provider":m["provider"],
                     "side":"buy" if m["output"].lower()==STUSDS else "sell",
                     "block":obj["block"],"block_utc":datetime.fromtimestamp(obj["timestamp"],timezone.utc).isoformat(),
                     "input_token":m["input"],"input_raw":str(m["amount"]),"output_token":m["output"],
                     "quoted_output_raw":str(m["quoted_output"]),
                     "router_success":None if d is None else d["router_success"],
                     "input_consumed_raw":None if d is None else str(d["input_consumed"]),
                     "output_received_raw":None if d is None else str(d["output_received"]),
                     "output_received_units":None if d is None else d["output_received"]/10**decimals,
                     "output_vs_quote_bps":None if d is None else d["output_vs_quote_bps"],
                     "revert_reason":obj["response"].get("error") if d is None else d["revert_reason"],
                     "internal_gas":None if d is None else d["router_internal_gas"],
                     "quote_http_status":m.get("quote_http_status"),
                     "controlled_wider_impact_guard":m.get("controlled_wider_impact_guard",False),
                     "final_comparison":m.get("final_comparison",False),"artifact":str(path.relative_to(ROOT))})
    save(OUT/"execution_results.json",rows)
    if rows:
        with (OUT/"execution_results.csv").open("w",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print("Summarized",len(rows),"simulations",flush=True)
    return rows


def main():
    p=argparse.ArgumentParser();p.add_argument("--quote",type=Path);p.add_argument("--provider",choices=["KyberSwap","ParaSwap"])
    p.add_argument("--label");p.add_argument("--block",type=int);p.add_argument("--slippage",type=int,default=100)
    p.add_argument("--transaction",type=Path)
    p.add_argument("--summarize",action="store_true")
    args=p.parse_args()
    if args.summarize:
        summarize()
    elif args.transaction:
        simulate(json.loads(args.transaction.read_text()),args.label or args.transaction.stem,args.block)
    elif args.quote:
        saved=json.loads(args.quote.read_text());quote=saved.get("response",saved)
        label=args.label or args.quote.stem
        artifact,meta=build(args.provider,quote,label,args.slippage)
        artifact["source_quote"]={"path":str(args.quote.relative_to(ROOT)) if args.quote.is_absolute() else str(args.quote),"sha256":hashlib.sha256(args.quote.read_bytes()).hexdigest()}
        save(OUT/(label+"_build.json"),artifact)
        if meta:
            meta["quote_http_status"]=saved.get("http_status",saved.get("status"))
            meta["diagnostic_rejected_quote"]=meta["quote_http_status"] not in [None,200]
            meta["source_quote"]=artifact["source_quote"]
            save(OUT/(label+"_transaction.json"),meta)
            simulate(meta,label,args.block)
        else:print(label,"build unavailable",artifact.get("http_status"),artifact.get("response",artifact.get("error")),flush=True)
    else:
        compile_probe();print("Compiled read-only probe",flush=True)


if __name__=="__main__": main()
