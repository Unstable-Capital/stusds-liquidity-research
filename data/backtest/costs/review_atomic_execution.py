"""Read-only callback execution audit; no transactions, keys, or signing.

Run from the repository root with .venv/bin/python. The only entry overrides are
the helper runtime code and its prefunded USDS equity. Exit route proofs inject
wallet stUSDS shares, not any protocol's liquidity or configuration.
"""
import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from eth_abi import encode, decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.backtest_financing import FinancingEngine, MarketState
from scripts.backtest_costs import CostEngine, USDS, USDC, USDT, PSM

OUT = Path(__file__).resolve().parent
PROBE = "0x00000000000000000000000000000000a70a1c01"
STUSDS = "0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9"
WRAPPER = "0xa188eec8f81263234da3622a406892f3d630f98c"
PARAM = "(address,address,address,address,uint256)"
SOLC = os.environ.get("SOLC_MODULE_DIR", str(ROOT / "node_modules" / "solc"))


def compilation():
    path = OUT / "review_atomic_compilation.json"
    source = (OUT / "AtomicExecutionProbe.sol").read_text()
    source_hash = hashlib.sha256(source.encode()).hexdigest()
    if path.exists():
        cached = json.loads(path.read_text())
        if cached["source_sha256"] == source_hash:
            return cached
    inp = {"language": "Solidity", "sources": {"AtomicExecutionProbe.sol": {"content": source}},
           "settings": {"optimizer": {"enabled": True, "runs": 200}, "viaIR": True,
                        "evmVersion": "cancun", "outputSelection": {"*": {"*": ["abi", "evm.deployedBytecode.object"]}}}}
    code = "const fs=require('fs');const solc=require(process.argv[1]);const input=fs.readFileSync(0,'utf8');process.stdout.write(JSON.stringify({version:solc.version(),output:JSON.parse(solc.compile(input))}));"
    p = subprocess.run(["node", "-e", code, SOLC], input=json.dumps(inp), capture_output=True, text=True, check=True)
    compiled = json.loads(p.stdout)
    errors = [e for e in compiled["output"].get("errors", []) if e["severity"] == "error"]
    if errors:
        raise RuntimeError(errors)
    contract = compiled["output"]["contracts"]["AtomicExecutionProbe.sol"]["AtomicExecutionProbe"]
    result = {"source_sha256": source_hash, "compiler_version": compiled["version"],
              "compiler_module_sha256": hashlib.sha256(Path(SOLC, "soljson.js").read_bytes()).hexdigest(),
              "settings": inp["settings"], "abi": contract["abi"],
              "runtime": "0x" + contract["evm"]["deployedBytecode"]["object"]}
    path.write_text(json.dumps(result, indent=2) + "\n")
    return result


def payload(signature, types=(), values=()):
    return "0x" + (keccak(text=signature)[:4] + encode(types, values)).hex()


def balance_override(token, amount):
    slot = "0x" + keccak(encode(["address", "uint256"], [PROBE, 2])).hex()
    return {token: {"stateDiff": {slot: "0x" + int(amount).to_bytes(32, "big").hex()}}}


def perform(rpc, name, block, method, types, values, token, funding, metadata):
    comp = compilation()
    overrides = balance_override(token, funding)
    overrides[PROBE] = {"code": comp["runtime"]}
    check = rpc.req("eth_call", [{"to": token, "data": payload("balanceOf(address)", ["address"], [PROBE])}, hex(block), overrides])
    assert int(check, 16) == funding, "Token balance mapping override must be validated"
    call = {"from": "0x000000000000000000000000000000000000babe", "to": PROBE,
            "data": payload(method, types, values), "gas": hex(8_000_000)}
    params = [call, hex(block), overrides]
    # Save the raw JSON-RPC error/return for independent audit without provider URL.
    request = {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": params}
    response = rpc.s.post(rpc.url, json=request, timeout=120).json()
    decoded = None
    if response.get("result"):
        return_type = "uint256[9]" if method.startswith("proveExit(") else "uint256[8]"
        decoded = list(decode([return_type], bytes.fromhex(response["result"][2:]))[0])
    header = rpc.req("eth_getBlockByNumber", [hex(block), False])
    result = {"name": name, "block": block, "block_hash": header["hash"], "timestamp": int(header["timestamp"],16),
              "scope": "Ephemeral eth_call only; no state persisted and no transaction sent",
              "metadata": metadata, "balance_slot_validation": {"token": token, "slot": 2, "expected": funding, "raw": check},
              "request": request, "response": response, "decoded": decoded,
              "compiler_source_sha256": comp["source_sha256"]}
    (OUT / ("review_atomic_" + name + ".json")).write_text(json.dumps(result, indent=2) + "\n")
    print(name, json.dumps({"decoded": decoded, "error": response.get("error")}), flush=True)
    return result


def main():
    engine, costs, rpc = FinancingEngine(), CostEngine(), ResearchRpc(timeout=120)
    assert rpc.verify_chain() == 1
    results = []
    entries = [(24915124, 1021043650663956479532092, 977359741976543054825877, "USDT", None),
               (24915124, 1021043650663956479532092, 977359741976543054825877, "USDC", None),
               (26415209, 667430546980405685175440, 619142783052178704184908, "USDC", None),
               (26415209, 667430546980405685175440, 619142783052178704184908, "USDC", 266681952472)]
    for b, purchase, shares, symbol, override_debt in entries:
        candidate = next(c for c in engine.entry_candidates(b, shares) if c["loan_symbol"] == symbol and c["debt_initial_raw"] > 10**6)
        debt = override_debt or candidate["debt_initial_raw"]
        conversion = costs.loan_to_usds(b, symbol, debt)
        assert conversion["feasible"]
        actual_conversion = conversion["usds_raw"]
        if symbol == "USDT" and "3pool" in conversion["route"]:
            # Legacy 3pool's exchange and get_dy differ by one output unit for
            # this measured swap. Do not double-apply the model's later fix.
            quote = rpc.call("0xbebc44782c7db0a1a60cb6fe97d0b483032ff1c7", "get_dy(int128,int128,uint256)", [2, 1, debt], block=b)
            actual_conversion = (quote-1)*10**12
        fee = 0 if "3pool" in conversion["route"] else 100 if "0.01%" in conversion["route"] else 500 if "0.05%" in conversion["route"] else 0
        equity = purchase - actual_conversion
        m = engine.by_id[candidate["market_id"]]["params"]
        if symbol == "USDT" and "3pool" in conversion["route"]:
            diagnostic = perform(rpc, "entry_april_usdt_unbuffered_failure", b,
                                 "enter(" + PARAM + ",uint256,uint256,uint256,uint24)",
                                 [PARAM,"uint256","uint256","uint256","uint24"], [m,shares,debt,purchase,fee],
                                 USDS,equity-10**12,{"scope":"Negative control: one micro-USDS less equity, reproducing the legacy unbuffered quote.","expected_error":"FundingShortfall","expected_shortfall_usds_wei":10**12})
            err=diagnostic["response"]["error"]["data"]
            assert err[:10] == "0x"+keccak(text="FundingShortfall(uint256,uint256,uint256)")[:4].hex()
            available, required, converted = decode(["uint256"]*3,bytes.fromhex(err[10:]))
            assert required-available == 10**12 and converted == actual_conversion
        row = perform(rpc, f"entry_{b}_{symbol}_{debt}", b,
                      "enter(" + PARAM + ",uint256,uint256,uint256,uint24)",
                      [PARAM, "uint256", "uint256", "uint256", "uint24"], [m, shares, debt, purchase, fee],
                      USDS, equity, {"candidate": candidate, "actual_debt_raw": debt,
                                     "purchase_usds_wei": purchase, "equity_usds_wei": equity, "conversion": conversion,
                                     "execution_converted_usds_wei": actual_conversion,
                                     "return_fields": ["starting_equity", "final_collateral", "borrow_shares", "remaining_usds", "remaining_loan", "purchased_shares", "converted_loan_usds", "measured_internal_gas"]})
        if row["decoded"]:
            z = row["decoded"]
            assert z[0] == equity and z[1] == shares and z[3] == 0 and z[4] == 0 and z[5] == shares and z[6] == actual_conversion
        assert row["decoded"] is not None, "Expected complete entry execution to succeed"
        results.append({"name": row["name"], "passed": row["decoded"] is not None})
    exit_results = []
    model = json.loads((OUT / "review_april_exit_model.json").read_text())
    desired_repayment, shares, mid = model["debt_exit_raw"], model["shares_wei"], model["market_id"]
    for b, force_threepool in [(24915543, False), (24915544, False), (24915544, True)]:
        state = MarketState(**next(x for x in engine.snapshot(b)["markets"] if x["market_id"] == mid)["state"])
        principal = desired_repayment
        while True:
            test = copy.copy(state)
            bs = test.borrow_assets(principal)
            repayment = test.debt(bs)
            if repayment <= desired_repayment:
                break
            principal -= 1
        assert repayment == desired_repayment
        conversion = costs.usds_for_repay(b, "USDT", repayment)
        usdc_required, route = costs.usdc_for_usdt(b, repayment)
        if force_threepool:
            low, high = 0, repayment*2
            while low+1 < high:
                middle=(low+high)//2
                output=costs.call(b,"0xbebc44782c7db0a1a60cb6fe97d0b483032ff1c7","get_dy(int128,int128,uint256)",[1,2,middle])-1
                if output >= repayment:
                    high=middle
                else:
                    low=middle
            usdc_required=high
            route="Curve 3pool inverse quote with one output-atomic-unit buffer"
            psm_state=costs.psm(b)
            gross=usdc_required*10**12
            conversion={"usds_raw":gross+gross*psm_state["tout"]//10**18,"route":route,"feasible":usdc_required<=psm_state["cash_usdc_raw"]}
        fee = 0 if "3pool" in route else 100 if "0.01%" in route else 500
        m = engine.by_id[mid]["params"]
        name=f"exit_route_{b}_USDT_{repayment}" + ("_3pool" if force_threepool else "")
        row = perform(rpc, name, b,
                      "proveExit(" + PARAM + ",uint256,uint256,uint256,uint24)",
                      [PARAM, "uint256", "uint256", "uint256", "uint24"],
                      [m, shares, principal, usdc_required, fee], STUSDS, shares,
                      {"counterfactual_financing_model": "review_april_exit_model.json", "target_repayment_raw": repayment,
                       "temporary_new_borrow_raw": principal, "temporary_new_borrow_shares": bs, "conversion": conversion,
                       "scope": "Exit route at real historical state, using synthetic wallet shares and a temporary fresh loan sized to the modeled repayment; borrowed proceeds quarantined before callback. Does not inject the modeled held position or modify protocol liquidity.",
                       "return_fields": ["starting_shares", "final_collateral", "final_borrow_shares", "remaining_usds", "repaid_loan", "redeemed_usds", "usds_used_for_conversion", "measured_entire_probe_gas", "measured_repay_leg_gas_after_preparatory_calls"]})
        if row["decoded"]:
            z = row["decoded"]
            assert z[0] == shares and z[1] == z[2] == 0 and z[4] == repayment and z[6] == conversion["usds_raw"]
            assert z[3] == z[5] - z[6]
        if b == 24915544:
            assert row["decoded"] is not None, "Expected full redemption/repayment to succeed"
        else:
            assert row["decoded"] is None and "StUsds/insufficient-unused-funds" in row["response"]["error"]["message"]
        exit_results.append({"name": row["name"], "passed": row["decoded"] is not None,
                             "expected_success": b == 24915544})
    (OUT / "review_atomic_summary.json").write_text(json.dumps({"entry_tests": results, "exit_tests": exit_results,
         "all_outcomes_match_expectation": True, "additional_negative_control": "entry_april_usdt_unbuffered_failure",
         "scope": "Protocol state, liquidity, oracle and rates untouched; only synthetic helper runtime and its prefunded wallet balance overridden."}, indent=2) + "\n")


if __name__ == "__main__":
    main()
