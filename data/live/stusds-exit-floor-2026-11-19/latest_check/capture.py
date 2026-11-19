#!/usr/bin/env python3
"""Fresh public quotes and common-block, read-only stUSDS exit simulations."""
import csv
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import requests
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts import stusds_exit_pools_20261119 as pools
from scripts import router_execution_audit as probe

D=Decimal
getcontext().prec=70
WAD=10**18
ORACLE="0xba3d2dc1670763c6729cc923a922c7513c0f9dd0"
DEFAULT_SOURCE=probe.SOURCE
DEFAULT_SOURCE_SHA=hashlib.sha256(DEFAULT_SOURCE.encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def save(name,value):
    path=OUT/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,default=str)+"\n")


def csvsave(name,rows):
    with (OUT/name).open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def raw_call(rpc,tx,block):
    request=dict(jsonrpc="2.0",id=1,method="eth_call",params=[tx,hex(block)])
    response=rpc.s.post(rpc.url,json=request,timeout=40).json()
    return dict(request=request,response=response)


def quote(provider,shares):
    label=f"{provider}_{shares}_shares"
    path=OUT/"quotes"/(label+".json")
    if path.exists():
        return json.loads(path.read_text())
    amount=shares*WAD
    if provider=="kyberswap":
        url="https://aggregator-api.kyberswap.com/ethereum/api/v1/routes"
        params=dict(tokenIn=pools.ST,tokenOut=pools.USDC,amountIn=str(amount))
    else:
        url="https://api.paraswap.io/prices"
        params=dict(srcToken=pools.ST,destToken=pools.USDC,srcDecimals=18,destDecimals=6,amount=str(amount),
                    side="SELL",network=1,version="6.2",userAddress=probe.PARA_WALLET,txOrigin=probe.PARA_ORIGIN)
    result=dict(provider=provider,shares=shares,input_raw=str(amount),label=label,url=url,params=params,requested_at_utc=now())
    try:
        r=requests.get(url,params=params,timeout=(10,40))
        result.update(received_at_utc=now(),http_status=r.status_code,response_headers=dict(r.headers),response_sha256=hashlib.sha256(r.content).hexdigest())
        try:
            result["response"]=r.json()
        except ValueError:
            result["response_text"]=r.text
    except requests.RequestException as e:
        result.update(received_at_utc=now(),error=type(e).__name__)
    save("quotes/"+label+".json",result)
    return result


def main():
    rpc=ResearchRpc(timeout=45)
    assert rpc.verify_chain()==1
    snapshot_path=OUT/"snapshot.json"
    if snapshot_path.exists():
        snap=json.loads(snapshot_path.read_text())
        block=snap["block"]
    else:
        block=rpc.head()
        header=rpc.req("eth_getBlockByNumber",[hex(block),False])
        snap=dict(chain_id=1,block=block,block_hash=header["hash"],timestamp=int(header["timestamp"],16),
                  utc=datetime.fromtimestamp(int(header["timestamp"],16),timezone.utc).isoformat(),
                  captured_utc=now(),base_fee_wei=int(header["baseFeePerGas"],16),
                  mode="latest observed mainnet head, all contract evaluations fixed to this block")
        save("snapshot.json",snap)
    nav=rpc.call(pools.ST,"previewRedeem(uint256)",[WAD],["uint256"],block)
    chi=rpc.call(pools.ST,"convertToAssets(uint256)",[10**27],["uint256"],block)
    holder=pools.MAIN
    holder_values=rpc.call_many([(pools.ST,sig,[holder],["uint256"]) for sig in ["balanceOf(address)","maxWithdraw(address)","maxRedeem(address)"]],block)
    oracle=rpc.call(ORACLE,"price()",[],["uint256"],block)
    state=dict(snapshot=snap,nav_raw=str(nav),nav_usds_per_stusds=str(D(nav)/WAD),stusds_chi_ray=str(chi),
               funded_holder=holder,holder_balance_stusds_raw=str(holder_values[0]),
               holder_max_withdraw_usds_raw=str(holder_values[1]),holder_max_redeem_shares_raw=str(holder_values[2]),
               active_usdc_oracle=ORACLE,oracle_price_raw=str(oracle),oracle_usdc_per_stusds=str(D(oracle)/10**24))
    assert holder_values[0]>=WAD
    state["withdraw_one_usds_call"]=raw_call(rpc,dict(to=pools.ST,**{"from":holder},data=calldata("withdraw(uint256,address,address)",[WAD,holder,holder])),block)
    state["redeem_one_share_call"]=raw_call(rpc,dict(to=pools.ST,**{"from":holder},data=calldata("redeem(uint256,address,address)",[WAD,holder,holder])),block)
    save("primary_and_oracle.json",state)
    print("PINNED",json.dumps(state),flush=True)

    # Both providers obtain fresh, ordinary public SELL routes with identical
    # actual share amounts. Their API timestamps are separate from the block.
    quotes=[]
    with ThreadPoolExecutor(max_workers=6) as workers:
        futures=[workers.submit(quote,p,q) for q in [2,10000,100000] for p in ["kyberswap","velora"]]
        for future in as_completed(futures):
            quotes.append(future.result())
    probe.SOURCE=DEFAULT_SOURCE
    probe.OUT=OUT/"routers"
    probe.compile_probe()
    assert hashlib.sha256(probe.SOURCE.encode()).hexdigest()==DEFAULT_SOURCE_SHA
    rows=[]
    for observation in sorted(quotes,key=lambda q:(q["shares"],q["provider"])):
        p=observation["provider"]
        label=observation["label"]
        q=observation["shares"]*WAD
        nav_q=rpc.call(pools.ST,"previewRedeem(uint256)",[q],["uint256"],block)
        row=dict(provider=p,input_shares=observation["shares"],input_raw=str(q),block=block,nav_usds=str(D(nav_q)/WAD),
                 quote_requested_at_utc=observation["requested_at_utc"],quote_received_at_utc=observation["received_at_utc"],
                 quote_http_status=observation.get("http_status"),quote_error=observation.get("error"),
                 quote_output_raw=None,actual_usdc_received=None,execution_success=False)
        body=observation.get("response",{})
        route=body.get("data",{}).get("routeSummary",{}) if p=="kyberswap" else body.get("priceRoute",{})
        out=route.get("amountOut") if p=="kyberswap" else route.get("destAmountAfterFee",route.get("destAmount"))
        row["quote_output_raw"]=out
        if out is not None:
            row["quoted_usdc"]=str(D(out)/10**6)
            row["quoted_shortfall_to_nav_percent"]=str((1-D(out)*10**12/nav_q)*100)
        accepted=observation.get("http_status")==200 and bool(route) and not body.get("error")
        row["quote_accepted"]=accepted
        if accepted:
            try:
                artifact,meta=probe.build("KyberSwap" if p=="kyberswap" else "ParaSwap",body,label)
                row.update(build_http_status=artifact.get("http_status"),build_error=artifact.get("error"),build_succeeded=meta is not None)
                if meta:
                    meta["source_quote_path"]=str((OUT/"quotes"/(label+".json")).relative_to(ROOT))
                    result=probe.simulate(meta,label,block)
                    assert result["source_sha256"]==DEFAULT_SOURCE_SHA
                    decoded=result.get("decoded")
                    row.update(execution_success=bool(decoded and decoded["router_success"]),
                               actual_input_consumed_raw=str(decoded["input_consumed"]) if decoded else None,
                               actual_output_raw=str(decoded["output_received"]) if decoded else None,
                               execution_error=result["response"].get("error") if decoded is None else decoded["revert_reason"],
                               internal_router_gas=decoded["router_internal_gas"] if decoded else None)
                    if decoded and decoded["router_success"]:
                        assert decoded["input_consumed"]==q
                        row["actual_usdc_received"]=str(D(decoded["output_received"])/10**6)
                        row["actual_shortfall_to_nav_percent"]=str((1-D(decoded["output_received"])*10**12/nav_q)*100)
            except Exception as e:
                row["build_or_simulation_exception"]=type(e).__name__+": "+str(e)
        else:
            row["rejected_quote_diagnostic"]=body.get("error")
        rows.append(row)
        save("router_summary.json",rows)
        csvsave("router_summary.csv",rows)
        print("ROUTER",json.dumps(row),flush=True)

    # The pools helper intentionally installs a different probe source. Keep
    # that source and its build artifacts isolated from the aggregator probes.
    pools.OUT=OUT/"pools"
    pools.BLOCK=block
    try:
        capacity=pools.curve()
        pools.simulate_curve()
        assert probe.SOURCE==pools.EXIT_SOURCE
        main_rows=[]
        for shares in [1,10000,100000]:
            q=shares*WAD
            nav_q=rpc.call(pools.ST,"previewRedeem(uint256)",[q],["uint256"],block)
            quoted=rpc.call(pools.MAIN,"get_dy(int128,int128,uint256)",[1,0,q],["uint256"],block)
            meta=dict(provider="direct_main_Curve_USDS_PSM",input=pools.ST,output=pools.USDC,amount=q,quoted_output=quoted//10**12,
                      spender=pools.MAIN,tx=dict(to=pools.MAIN,data=calldata("exchange(int128,int128,uint256,uint256)",[1,0,q,0]),value="0"),
                      wallet=probe.WALLET,origin=probe.ORIGIN)
            result=probe.simulate(meta,f"main_curve_{shares}_shares",block)
            decoded=result.get("decoded")
            row=dict(input_shares=shares,input_raw=str(q),nav_usds=str(D(nav_q)/WAD),quoted_usds=str(D(quoted)/WAD),
                     quoted_usdc_after_psm_rounding=str(D(quoted//10**12)/10**6),
                     execution_success=bool(decoded and decoded["router_success"]),
                     actual_usdc_received=str(D(decoded["output_received"])/10**6) if decoded and decoded["router_success"] else None,
                     shortfall_to_nav_percent=str((1-D(decoded["output_received"])*10**12/nav_q)*100) if decoded and decoded["router_success"] else None,
                     execution_error=result["response"].get("error") if decoded is None else decoded["revert_reason"])
            main_rows.append(row)
        save("main_curve.json",main_rows)
        csvsave("main_curve.csv",main_rows)
    finally:
        probe.SOURCE=DEFAULT_SOURCE
        probe.OUT=OUT/"routers"
    assert hashlib.sha256(probe.SOURCE.encode()).hexdigest()==DEFAULT_SOURCE_SHA
    assert rpc.req("eth_getBlockByNumber",[hex(block),False])["hash"]==snap["block_hash"]
    summary=dict(snapshot=snap,primary=state,routers=rows,main_curve=main_rows,
                 tiny_pool_capacity=capacity["largest_passing_output_tier_candidate"],
                 tiny_pool_costs=json.loads((pools.OUT/"curve_execution_costs.json").read_text()),
                 default_router_source_sha256=DEFAULT_SOURCE_SHA,probe_source_isolation_verified=True,
                 scope="Read-only eth_call executions. Synthetic input funding and helper code only for router probes. No protocol balance or liquidity overrides. Primary-holder calls use actual balances without overrides.")
    save("summary.json",summary)
    print("COMPLETE",block,snap["utc"],flush=True)


if __name__=="__main__":
    main()
