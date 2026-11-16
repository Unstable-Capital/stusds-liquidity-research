"""Independent financial checks, oracle details and direct position reconciliation."""
import csv
import gzip
import json
import sys
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from common.research_rpc import ResearchRpc
from morpho_collect import MORPHO, WAD, PARAM_TYPE, MARKET_TYPE, csv_write, mc_call, multicall, instantaneous_rate


def main():
    s = json.loads((ROOT / "data/snapshot.json").read_text())
    block = s["block"]
    rpc = ResearchRpc(timeout=120)
    markets = json.loads((ROOT / "data/raw/morpho_verified_markets.json").read_text())
    state = {r["market_id"]: r for r in csv.DictReader((ROOT / "data/processed/morpho_snapshot.csv").open())}
    checks = []
    for m in markets:
        mid = bytes.fromhex(m["marketId"][2:])
        row = state[m["marketId"]]
        # Read exact state via the same public accrueInterest simulation, then
        # compare the independently implemented curve with the deployed IRM.
        vals, _ = multicall(rpc, [
            mc_call(MORPHO, "accrueInterest(" + PARAM_TYPE + ")", [PARAM_TYPE], [m["params"]]),
            mc_call(MORPHO, "market(bytes32)", ["bytes32"], [mid]),
            mc_call(m["params"][3], "rateAtTarget(bytes32)", ["bytes32"], [mid]),
        ], block)
        market = decode(["uint128"] * 6, vals[1][1])
        target = decode(["int256"], vals[2][1])[0]
        supply, _, borrow, _, _, _ = market
        for extra in [0, min(10000 * 10 ** m["loanAsset"]["decimals"], supply - borrow), supply - borrow]:
            hypothetical = list(market)
            hypothetical[2] += extra
            values, _ = multicall(rpc, [
                mc_call(MORPHO, "accrueInterest(" + PARAM_TYPE + ")", [PARAM_TYPE], [m["params"]]),
                mc_call(m["params"][3], "borrowRateView(" + PARAM_TYPE + "," + MARKET_TYPE + ")",
                        [PARAM_TYPE, MARKET_TYPE], [m["params"], hypothetical]),
            ], block)
            actual = decode(["uint256"], values[1][1])[0]
            model = instantaneous_rate(target, supply, borrow + extra)
            if actual != model:
                raise AssertionError((m["marketId"], actual, model))
            checks.append({"market_id": m["marketId"], "extra_raw": extra, "deployed_irm_rate": actual,
                           "local_model_rate": model, "equal": True})
    candidates = json.loads((ROOT / "data/raw/morpho_positions_discovery.json").read_text())["data"]["marketPositions"]["items"]
    positions = []
    raw_positions = []
    for p in candidates:
        mid = p["market"]["marketId"]
        addr = p["user"]["address"]
        supplyshares, shares, coll = rpc.call(MORPHO, "position(bytes32,address)",
                                            [bytes.fromhex(mid[2:]), addr], ["uint256", "uint128", "uint128"], block=block)
        raw_positions.append({"market_id": mid, "address": addr, "supply_shares": supplyshares, "borrow_shares": shares,
                              "collateral_raw": coll, "block": block})
        row = state[mid]
        dec = 18 if row["loan_symbol"] == "USDS" else 6
        # SharesMathLib: virtual supply/borrow shares=1e6; virtual assets=1.
        numerator = shares * (int(row["borrow_raw"]) + 1)
        denom = int(row["borrow_shares_raw"]) + 10**6
        debt = (numerator + denom - 1) // denom
        value = coll * int(row["oracle_price_raw"]) // 10**36
        lltv = float(row["lltv"])
        ltv = debt / value if value else None
        positions.append({"market_id": mid, "loan_symbol": row["loan_symbol"], "address": addr,
                          "collateral_stusds": coll / WAD, "oracle_collateral_value": value / 10**dec,
                          "borrow_shares_raw": shares, "debt": debt / 10**dec,
                          "ltv": ltv, "health_factor": lltv / ltv if ltv else None,
                          "oracle_drop_to_liquidation": 1 - ltv / lltv if ltv else None})
    reconciliations = []
    for mid, row in state.items():
        total = sum(p["borrow_shares_raw"] for p in positions if p["market_id"] == mid)
        expected = int(row["borrow_shares_raw"])
        if total != expected:
            raise AssertionError(f"Borrower discovery incomplete for {mid}: {total} versus {expected}")
        reconciliations.append({"market_id": mid, "position_borrow_shares_sum": total,
                                "market_total_borrow_shares": expected, "complete_borrow_share_coverage": True})
    # The cash movement inferred from all 30-day loan-token events must exactly
    # explain change in supply less debt. Use integer units from raw logs, not CSV floats.
    events = json.loads((ROOT / "data/raw/morpho_events_30d.json").read_text())
    cash_topics = {
        "0x" + keccak(text="Supply(bytes32,address,address,uint256,uint256)").hex(): (1, ["uint256", "uint256"], 0),
        "0x" + keccak(text="Repay(bytes32,address,address,uint256,uint256)").hex(): (1, ["uint256", "uint256"], 0),
        "0x" + keccak(text="Withdraw(bytes32,address,address,address,uint256,uint256)").hex(): (-1, ["address", "uint256", "uint256"], 1),
        "0x" + keccak(text="Borrow(bytes32,address,address,address,uint256,uint256)").hex(): (-1, ["address", "uint256", "uint256"], 1),
    }
    repay_topic = "0x" + keccak(text="Repay(bytes32,address,address,uint256,uint256)").hex()
    history = list(csv.DictReader((ROOT / "data/processed/morpho_hourly.csv").open()))
    first = {r["market_id"]: r for r in history[:len(markets)]}
    cash_checks = []
    for mid, last in state.items():
        dec = 18 if last["loan_symbol"] == "USDS" else 6
        start = first[mid]
        actual = int(last["supply_raw"]) - int(last["borrow_raw"]) - int(start["supply_raw"]) + int(start["borrow_raw"])
        flow, repay_count = 0, 0
        for e in events:
            if e["topics"][1] != mid or e["topics"][0] not in cash_topics:
                continue
            sign, types, pos = cash_topics[e["topics"][0]]
            flow += sign * decode(types, bytes.fromhex(e["data"][2:]))[pos]
            repay_count += e["topics"][0] == repay_topic
        # Repay can round at most one atomic unit above totalBorrowAssets when
        # clearing the last debt share; retain the exact residual explicitly.
        if abs(actual - flow) > repay_count:
            raise AssertionError((mid, actual, flow))
        cash_checks.append({"market_id": mid, "cash_change": actual / 10**dec, "net_cash_from_events": flow / 10**dec,
                            "cash_change_raw": actual, "net_cash_from_events_raw": flow,
                            "absolute_residual_atomic_units": abs(actual - flow), "repay_rounding_bound_atomic_units": repay_count})
    (ROOT / "data/raw/morpho_positions_onchain.json").write_text(json.dumps(raw_positions, indent=2) + "\n")
    csv_write(ROOT / "data/processed/morpho_positions.csv", positions)
    result = {"block": block, "checks_passed": True, "deployed_irm_comparisons": checks,
              "borrower_coverage": reconciliations, "cash_flow_reconciliations": cash_checks}
    (ROOT / "data/processed/morpho_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    year_path = ROOT / "data/processed/morpho_hourly_1y.csv"
    if year_path.exists():
        annual = list(csv.DictReader(year_path.open()))
        annual_grid = list(csv.DictReader((ROOT / "data/blocks_1y.csv").open()))
        if len(annual) != len(annual_grid) * len(markets):
            raise AssertionError("Incomplete annual grid")
        exact = ["supply_raw", "borrow_raw", "borrow_shares_raw", "oracle_price_raw", "rate_per_second_wad",
                 "rate_at_target_per_second_wad", "stusds_rate_per_second_ray"]
        for a in annual[-len(markets):]:
            for key in exact:
                if a[key] != state[a["market_id"]][key]:
                    raise AssertionError(("Annual final snapshot mismatch", a["market_id"], key))
        if any(x["borrow_apy"] or x["supply"] or x["borrow"] for x in annual if x["market_exists"] == "False"):
            raise AssertionError("Pre-creation values are not missing")
        with gzip.open(ROOT / "data/raw/morpho_hourly_calls_1y.jsonl.gz", "rt") as f:
            raw_count = sum(1 for _ in f)
        if raw_count != len(annual_grid):
            raise AssertionError("Incomplete annual raw evidence")
        annual_result = {"annual_rows": len(annual), "monthly_rows": len(history), "annual_raw_calls": raw_count,
                         "annual_end_matches_monthly_end": True, "pre_creation_values_missing": True,
                         "annual_existing_observations": sum(x["market_exists"] == "True" for x in annual)}
        (ROOT / "data/processed/morpho_year_verification.json").write_text(json.dumps(annual_result, indent=2) + "\n")
    print(json.dumps({"deployed_irm_checks": len(checks), "positions_verified": len(positions),
                      "complete_borrow_share_coverage": True, "cash_flow_checks": len(cash_checks),
                      "annual_checks": year_path.exists()}, indent=2))


if __name__ == "__main__":
    main()
