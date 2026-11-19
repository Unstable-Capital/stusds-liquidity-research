#!/usr/bin/env python3
"""Pinned read-only reconstruction of stUSDS Morpho oracle inputs and health.

Registry coverage continues the retained complete deployment-to-cutoff scan.
Sourcify source/runtime evidence is checked against the local pinned bytecode.
"""
import csv
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

import requests
from eth_abi import decode, encode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.morpho_collect import MORPHO, STUSDS, ZERO, PARAM_TYPE

OUT = ROOT / "data/live/stusds-exit-floor-2026-11-19/oracles"
SNAPSHOT = OUT.parent / "snapshot.json"
D = Decimal
getcontext().prec = 65


def dump(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, default=str) + "\n")


def csv_dump(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        w.writeheader();w.writerows(rows)


class EvidenceRpc(ResearchRpc):
    def __init__(self):
        super().__init__(timeout=45)
        self.evidence=[]

    def batch(self, reqs):
        values=super().batch(reqs)
        self.evidence.extend(dict(method=m,params=p,result=v) for (m,p),v in zip(reqs,values))
        return values


def verified_source(address):
    path=OUT/"sources"/(address.lower()+".json")
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        return json.loads(path.read_text())
    url=f"https://sourcify.dev/server/v2/contract/1/{address}?fields=compilation,runtimeBytecode,sources"
    response=requests.get(url,timeout=30)
    envelope=dict(url=url,retrieved_utc=datetime.now(timezone.utc).isoformat(),http_status=response.status_code,
                  response_sha256=hashlib.sha256(response.content).hexdigest(),response=response.json())
    path.write_text(json.dumps(envelope,indent=2)+"\n")
    return envelope


def runtime_source_match(address, code, source_map):
    """Prove deployed logic while recording whether this address is verified."""
    direct=source_map[address]
    witnesses=[]
    for witness_address,envelope in source_map.items():
        if envelope["http_status"]!=200:
            continue
        source=envelope["response"]
        if source.get("runtimeMatch")!="exact_match":
            continue
        runtime=source["runtimeBytecode"]
        reference=runtime["onchainBytecode"]
        if len(reference)!=len(code):
            continue
        full=reference.lower()==code.lower()
        slots=[r for refs in runtime["immutableReferences"].values() for r in refs]
        def masked(value):
            raw=bytearray.fromhex(value[2:])
            for slot in slots:
                raw[slot["start"]:slot["start"]+slot["length"]]=bytes(slot["length"])
            return raw
        if full or masked(reference)==masked(code):
            witnesses.append((not full,witness_address,source,slots))
    assert witnesses,"No verified runtime logic witness for "+address
    _,witness,source,slots=min(witnesses,key=lambda w:(w[0],w[1]!=address,w[1]))
    full=source["runtimeBytecode"]["onchainBytecode"].lower()==code.lower()
    direct_exact=direct["http_status"]==200 and witness==address and full
    assert source["compilation"]["name"]=="MorphoChainlinkOracleV2"
    return dict(oracle_type=source["compilation"]["name"],
                source_verification_kind=("address_sourcify_exact" if direct_exact else
                                          "identical_verified_runtime" if full else
                                          "identical_verified_runtime_excluding_compiler_immutable_slots"),
                sourcify_address_http_status=direct["http_status"],
                source_compiler=source["compilation"]["compilerVersion"],
                verified_source_witness=witness,local_runtime_equals_verified_runtime=full,
                local_runtime_logic_equals_verified_runtime=True,
                compiler_immutable_slots_masked=[] if full else slots,
                code_hash="0x"+keccak(bytes.fromhex(code[2:])).hex(),
                verified_sources_path=str((OUT/"sources"/(witness.lower()+".json")).relative_to(ROOT)))


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    snap=json.loads(SNAPSHOT.read_text());block=snap["block"]
    rpc=EvidenceRpc();rpc.verify_chain()
    header=rpc.req("eth_getBlockByNumber",[hex(block),False])
    assert header["hash"]==snap["block_hash"]
    timestamp=int(header["timestamp"],16)
    old=json.loads((ROOT/"data/raw/morpho_registry_scan.json").read_text())
    topic="0x"+keccak(text="CreateMarket(bytes32,(address,address,address,address,uint256))").hex()
    params=dict(address=MORPHO,fromBlock=hex(old["to_block"]+1),toBlock=hex(block),topics=[topic])
    logs=rpc.req("eth_getLogs",[params])
    assert logs is not None
    found={m["id"]:m for m in old["stusds_markets"]}
    new=[]
    for log in logs:
        p=decode(["address"]*4+["uint256"],bytes.fromhex(log["data"][2:]))
        if p[1].lower()==STUSDS.lower():
            m=dict(id=log["topics"][1],params=list(p),log=log)
            found[m["id"]]=m;new.append(m)
    registry=dict(previous_full_scan_path="data/raw/morpho_registry_scan.json",
                  previous_full_scan_sha256=hashlib.sha256((ROOT/"data/raw/morpho_registry_scan.json").read_bytes()).hexdigest(),
                  previous_scan_to_block=old["to_block"],delta_filter=params,delta_events=logs,
                  new_stusds_markets=new,markets=list(found),total_stusds_markets=len(found))
    dump("registry_reconciliation.json",registry)
    nav=rpc.call(STUSDS,"convertToAssets(uint256)",[10**18],["uint256"],block)
    collateral_decimals=rpc.call(STUSDS,"decimals()",block=block)
    assert collateral_decimals==18
    markets=[]
    for market_id,original in found.items():
        p=rpc.call(MORPHO,"idToMarketParams(bytes32)",[bytes.fromhex(market_id[2:])],["address"]*4+["uint256"],block)
        assert list(p)==original["params"]
        assert "0x"+keccak(encode([PARAM_TYPE],[p])).hex()==market_id
        dec=rpc.call(p[0],"decimals()",block=block)
        symbol=rpc.call(p[0],"symbol()",out_types=["string"],block=block)
        stored=rpc.call(MORPHO,"market(bytes32)",[bytes.fromhex(market_id[2:])],["uint128"]*6,block)
        markets.append(dict(market_id=market_id,params=list(p),loan_symbol=symbol,loan_decimals=dec,
                            stored_market_state=list(stored),
                            available_cash_raw=stored[0]-stored[2],
                            available_cash=str(D(stored[0]-stored[2])/10**dec),
                            market_link=f"https://app.morpho.org/ethereum/variable/{market_id}/{symbol.lower()}-stusds"))
    addresses=sorted({m["params"][2] for m in markets})
    with ThreadPoolExecutor(max_workers=5) as pool:
        source_map=dict(zip(addresses,pool.map(verified_source,addresses)))
    configs,feeds=[],{}
    address_fields=["BASE_VAULT","QUOTE_VAULT","BASE_FEED_1","BASE_FEED_2","QUOTE_FEED_1","QUOTE_FEED_2"]
    number_fields=["BASE_VAULT_CONVERSION_SAMPLE","QUOTE_VAULT_CONVERSION_SAMPLE","SCALE_FACTOR","price"]
    for address in addresses:
        cfg=dict(oracle=address)
        for field in address_fields:
            cfg[field]=rpc.call(address,field+"()",out_types=["address"],block=block)
        for field in number_fields:
            cfg[field]=rpc.call(address,field+"()",block=block)
        code=rpc.req("eth_getCode",[address,hex(block)])
        cfg.update(runtime_source_match(address,code,source_map))
        for field in ["BASE_VAULT","QUOTE_VAULT"]:
            sample=cfg[field+"_CONVERSION_SAMPLE"]
            cfg[field+"_ASSETS"]=1 if cfg[field]==ZERO else rpc.call(cfg[field],"convertToAssets(uint256)",[sample],["uint256"],block)
        for field in ["BASE_FEED_1","BASE_FEED_2","QUOTE_FEED_1","QUOTE_FEED_2"]:
            feed=cfg[field]
            if feed!=ZERO and feed not in feeds:
                round_data=rpc.call(feed,"latestRoundData()",out_types=["uint80","int256","uint256","uint256","uint80"],block=block)
                decimals=rpc.call(feed,"decimals()",block=block)
                feeds[feed]=dict(address=feed,description=rpc.call(feed,"description()",out_types=["string"],block=block),
                                 decimals=decimals,round_data=list(round_data),answer=str(D(round_data[1])/10**decimals),
                                 updated_at_utc=datetime.fromtimestamp(round_data[3],timezone.utc).isoformat(),
                                 age_seconds_at_snapshot=timestamp-round_data[3],
                                 aggregator=rpc.call(feed,"aggregator()",out_types=["address"],block=block),
                                 phase_id=rpc.call(feed,"phaseId()",out_types=["uint16"],block=block),
                                 etherscan=f"https://etherscan.io/address/{feed}#readContract")
            cfg[field+"_ANSWER"]=1 if feed==ZERO else feeds[feed]["round_data"][1]
            cfg[field+"_DECIMALS"]=0 if feed==ZERO else feeds[feed]["decimals"]
        numerator=cfg["BASE_VAULT_ASSETS"]*cfg["BASE_FEED_1_ANSWER"]*cfg["BASE_FEED_2_ANSWER"]
        denominator=cfg["QUOTE_VAULT_ASSETS"]*cfg["QUOTE_FEED_1_ANSWER"]*cfg["QUOTE_FEED_2_ANSWER"]
        cfg["reconstructed_price_raw"]=cfg["SCALE_FACTOR"]*numerator//denominator
        assert cfg["reconstructed_price_raw"]==cfg["price"]
        cfg["exact_integer_price_match"]=True
        configs.append(cfg)
    config_map={c["oracle"]:c for c in configs}
    rows,sensitivity,health=[],[],[]
    for m in markets:
        cfg=config_map[m["params"][2]]
        price=D(cfg["price"])/10**(36+m["loan_decimals"]-collateral_decimals)
        exponent=36+m["loan_decimals"]+cfg["QUOTE_FEED_1_DECIMALS"]+cfg["QUOTE_FEED_2_DECIMALS"]-collateral_decimals-cfg["BASE_FEED_1_DECIMALS"]-cfg["BASE_FEED_2_DECIMALS"]
        expected_scale=10**exponent*cfg["QUOTE_VAULT_CONVERSION_SAMPLE"]//cfg["BASE_VAULT_CONVERSION_SAMPLE"]
        assert expected_scale==cfg["SCALE_FACTOR"]
        lltv=D(m["params"][4])/10**18
        lif=min(D("1.15"),1/(D(1)-D("0.3")*(1-lltv)))
        row=dict(market_id=m["market_id"],loan_symbol=m["loan_symbol"],loan_token=m["params"][0],
                 loan_decimals=m["loan_decimals"],collateral_token=m["params"][1],oracle=m["params"][2],
                 irm=m["params"][3],lltv=lltv,oracle_type=cfg["oracle_type"],oracle_price_raw=str(cfg["price"]),
                 normalized_loan_tokens_per_stusds=price,nav_usds_per_stusds=D(nav)/10**18,
                 price_vs_nav_pct=(price/(D(nav)/10**18)-1)*100,
                 base_vault=cfg["BASE_VAULT"],quote_vault=cfg["QUOTE_VAULT"],
                 base_feed_1=cfg["BASE_FEED_1"],base_feed_2=cfg["BASE_FEED_2"],
                 quote_feed_1=cfg["QUOTE_FEED_1"],quote_feed_2=cfg["QUOTE_FEED_2"],
                 base_conversion_sample=str(cfg["BASE_VAULT_CONVERSION_SAMPLE"]),
                 quote_conversion_sample=str(cfg["QUOTE_VAULT_CONVERSION_SAMPLE"]),scale_factor=str(cfg["SCALE_FACTOR"]),
                 available_cash=m["available_cash"],stored_borrow_assets=str(m["stored_market_state"][2]),
                 market_link=m["market_link"],oracle_link=f"https://etherscan.io/address/{m['params'][2]}#code",
                 verified_runtime_logic=True,source_verification_kind=cfg["source_verification_kind"],
                 exact_formula_match=True,
                 liquidation_incentive_factor=lif,
                 liquidator_break_even_exit_discount_to_oracle_before_costs=(1-1/lif)*100)
        rows.append(row)
        for scenario, nav_mult, usds_mult, loan_mult in [
            ("DEX stUSDS price falls20pct with vault/feeds unchanged",D(1),D(1),D(1)),
            ("SKY spot falls20pct with vault/feeds unchanged",D(1),D(1),D(1)),
            ("convertToAssets falls5pct",D(".95"),D(1),D(1)),
            ("convertToAssets falls10pct",D(".9"),D(1),D(1)),
            ("USDS/USD feed falls10pct",D(1),D(".9"),D(1)),
            ("loan/USD feed falls10pct",D(1),D(1),D(".9")),
            ("loan/USD feed rises10pct",D(1),D(1),D("1.1")),
        ]:
            ratio=nav_mult
            if cfg["BASE_FEED_1"]!=ZERO:ratio*=usds_mult
            if cfg["QUOTE_FEED_1"]!=ZERO:ratio/=loan_mult
            sensitivity.append(dict(market_id=m["market_id"],loan_symbol=m["loan_symbol"],scenario=scenario,
                                    normalized_oracle_price=price*ratio,oracle_change_pct=(ratio-1)*100,
                                    health_factor_multiplier_at_fixed_debt_and_collateral=ratio,
                                    interpretation="conditional input sensitivity, not a projected policy change or realized price path"))
        for ltv in map(D,[".5",".6",".7",".75",".8",".85",".86"]):
            if ltv>lltv:continue
            health.append(dict(market_id=m["market_id"],loan_symbol=m["loan_symbol"],initial_ltv=ltv,
                               health_factor=lltv/ltv,
                               oracle_price_drop_to_health_factor_one_pct=(1-ltv/lltv)*100,
                               oracle_loan_price_at_health_factor_one=price*ltv/lltv,
                               warning="Debt interest and feed changes can cross LLTV; equality is the boundary, not a safety buffer"))
    dump("snapshot_used.json",{**snap,"timestamp":timestamp})
    dump("market_params.json",markets)
    dump("oracle_configs.json",configs)
    dump("feeds.json",list(feeds.values()))
    dump("rpc_evidence.json",rpc.evidence)
    csv_dump("markets.csv",rows);csv_dump("input_sensitivity.csv",sensitivity);csv_dump("health_sensitivity.csv",health)
    dump("summary.json",dict(snapshot=snap,registry_previous_end=old["to_block"],registry_new_events=len(logs),
                             registry_new_stusds_markets=len(new),total_stusds_markets=len(markets),
                             all_runtime_logic_source_matches=True,
                             source_verification_kinds={c["oracle"]:c["source_verification_kind"] for c in configs},
                             all_prices_reconstruct_exactly=True,
                             nav_usds_per_stusds=str(D(nav)/10**18),markets=rows,
                             oracle_semantics="Vault assets from convertToAssets; numerator/denominator Chainlink answers; no SKY or stUSDS DEX price input",
                             staleness_semantics="Verified ChainlinkDataFeedLib checks answer >=0 but does not enforce updatedAt staleness or min/max bounds",
                             loss_sensitivity_scope="NAV haircut is conditional on the vault conversion value falling; this does not assert current vault code can automatically realize a credit haircut"))
    print(json.dumps(dict(markets=rows,feeds=list(feeds.values()),new_stusds_markets=len(new)),indent=2,default=str))


if __name__=="__main__":
    main()
