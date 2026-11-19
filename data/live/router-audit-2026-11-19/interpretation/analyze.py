"""Reconcile retained raw router amounts, metadata, fees and execution probes.

Offline only: this does not request new quotes or modify another agent's files.
Run from the repository with .venv/bin/python <this-file>.
"""
import csv
import hashlib
import json
from decimal import Decimal, getcontext
from pathlib import Path

getcontext().prec = 75
D = Decimal
HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
ROOT = AUDIT.parents[2]


def read(path):
    return json.loads(path.read_text())


def dump(name, value):
    (HERE / name).write_text(json.dumps(value, indent=2) + "\n")


def csv_dump(name, rows):
    with (HERE / name).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def pct(a, b):
    return (D(a) / D(b) - 1) * 100


def velora_one_bps_net(gross):
    """Observed API output: 1 bp deduction, rounded half up to atomic units."""
    return (gross * 9999 + 5000) // 10000


def main():
    control_rows = []
    for side in ("buy", "sell"):
        raw_k = read(HERE / f"control_kyber_{side}.json")
        raw_v = read(HERE / f"control_velora_{side}.json")
        raw_z = read(HERE / f"control_velora_zero_partner_{side}.json")
        k = raw_k["response"]["data"]["routeSummary"]
        v = raw_v["response"]["priceRoute"]
        z = raw_z["response"]["priceRoute"]
        assert int(k["amountIn"]) == int(v["srcAmount"]) == int(z["srcAmount"])
        gross, net = int(v["destAmount"]), int(v["destAmountAfterFee"])
        assert net == velora_one_bps_net(gross)
        assert z["partnerFee"] == 0
        assert "destAmountAfterFee" not in z
        assert int(z["destAmount"]) == gross
        source_decimals, dest_decimals = (6, 18) if side == "buy" else (18, 6)
        in_units = D(k["amountIn"]) / 10**source_decimals
        ko, vo, vn = [D(n) / 10**dest_decimals for n in (k["amountOut"], gross, net)]
        control_rows.append({
            "side": side,
            "input_units": str(in_units),
            "kyber_output_units": str(ko),
            "velora_output_before_partner_fee_units": str(vo),
            "velora_output_after_partner_fee_units": str(vn),
            "kyber_more_output_than_velora_net_pct": str(pct(ko, vn)),
            "kyber_more_output_than_velora_gross_pct": str(pct(ko, vo)),
            "velora_effective_output_fee_bps": str((1 - vn / vo) * 10000),
            "velora_one_bps_round_half_up_formula_matches": True,
            "explicit_zero_partner_fee_removes_deduction": True,
            "kyber_input_usd_metadata": str(k["amountInUsd"]),
            "kyber_output_usd_metadata": str(k["amountOutUsd"]),
            "velora_input_usd_metadata": str(v["srcUSD"]),
            "velora_output_usd_metadata": str(v["destUSD"]),
            "kyber_implied_stusds_usd_metadata": str(
                D(str(k["amountOutUsd"])) / ko if side == "buy"
                else D(str(k["amountInUsd"])) / in_units),
            "velora_implied_stusds_usd_metadata": str(
                D(str(v["destUSD"])) / vo if side == "buy"
                else D(str(v["srcUSD"])) / in_units),
            "velora_stusds_metadata_price_above_kyber_pct": str(pct(
                D(str(v["destUSD"])) / vo if side == "buy" else D(str(v["srcUSD"])) / in_units,
                D(str(k["amountOutUsd"])) / ko if side == "buy" else D(str(k["amountInUsd"])) / in_units)),
            "kyber_requested_utc": raw_k["requested_utc"],
            "kyber_received_utc": raw_k["received_utc"],
            "velora_requested_utc": raw_v["requested_utc"],
            "velora_received_utc": raw_v["received_utc"],
        })
    csv_dump("control_reconciliation.csv", control_rows)

    ladder = list(csv.DictReader((AUDIT / "quote_ladder.csv").open()))
    velora_rows = [r for r in ladder if r["provider"] == "velora"]
    assert len(velora_rows) == 21
    for r in velora_rows:
        assert int(r["output_raw_after_fee"]) == velora_one_bps_net(int(r["output_raw_before_fee"]))
    rounded_above_floor = sum(int(r["output_raw_after_fee"]) != int(r["output_raw_before_fee"]) * 9999 // 10000
                              for r in velora_rows)
    ladder_pairs = []
    for side in ("buy", "sell"):
        sizes = sorted({int(r["size_nav_equivalent_usds"]) for r in ladder if r["side"] == side})
        for size in sizes:
            pair = {r["provider"]: r for r in ladder
                    if r["side"] == side and int(r["size_nav_equivalent_usds"]) == size}
            k, v = pair["kyberswap"], pair["velora"]
            assert k["input_raw"] == v["input_raw"]
            assert k["input_token"] == v["input_token"]
            assert k["output_token"] == v["output_token"]
            accepted = k["http_status"] == v["http_status"] == "200"
            ladder_pairs.append({
                "side": side, "notional_usds_label": size,
                "input_units": k["input_units"],
                "kyber_output_units": k["output_units_after_fee"],
                "velora_output_units_after_fee": v["output_units_after_fee"],
                "velora_one_bps_round_half_up_formula_matches": True,
                "velora_output_above_floor_atomic_units": int(v["output_raw_after_fee"]) - int(v["output_raw_before_fee"]) * 9999 // 10000,
                "kyber_more_output_pct": str(pct(k["output_units_after_fee"], v["output_units_after_fee"])),
                "both_http_200": accepted,
                "velora_diagnostic_only": v["http_status"] != "200",
                "velora_error": v["error"],
                "kyber_route": k["route"], "velora_route": v["route"],
                "kyber_quote_path": k["raw_path"], "velora_quote_path": v["raw_path"],
            })
    csv_dump("ladder_comparison.csv", ladder_pairs)

    execution = []
    for side, size, decimals in (("buy", 2100000, 18), ("sell", 175000, 6)):
        pair = {}
        for provider in ("kyberswap", "velora"):
            path = AUDIT / "execution" / f"{provider}_{side}_{size}_canonical_simulation.json"
            probe = read(path)
            pair[provider] = probe
            out = probe["decoded"]
            assert out["router_success"]
            assert out["input_consumed"] == probe["metadata"]["amount"]
            assert out["input_after"] == 0
        k, v = pair["kyberswap"], pair["velora"]
        assert k["block"] == v["block"]
        assert k["metadata"]["amount"] == v["metadata"]["amount"]
        ko, vo = [D(p["decoded"]["output_received"]) / 10**decimals for p in (k, v)]
        execution.append({
            "side": side, "notional_usds_label": size,
            "block": k["block"], "block_hash": k["block_hash"],
            "input_raw": str(k["metadata"]["amount"]),
            "kyber_output_units_actual": str(ko),
            "velora_output_units_actual": str(vo),
            "kyber_more_output_pct": str(pct(ko, vo)),
            "both_consumed_exact_input": True,
            "kyber_internal_gas": k["decoded"]["router_internal_gas"],
            "velora_internal_gas": v["decoded"]["router_internal_gas"],
            "scope": k["scope"],
        })
    csv_dump("execution_comparison.csv", execution)

    fee = read(HERE / "curve_fee_controls.json")
    assert all(r["output_after_fee"] == r["onchain_output_raw"] for r in fee["results"])
    anchors = read(HERE / "metadata_anchor.json")
    nav = D(anchors["nav_usds_per_stusds_raw"]) / 10**18
    dump("summary.json", {
        "control_anchor": anchors,
        "nav_usds_per_stusds": str(nav),
        "nav_amount_above_one_usds_pct": str((nav - 1) * 100),
        "controls": control_rows,
        "ladder_pairs": len(ladder_pairs),
        "accepted_quote_pairs": sum(r["both_http_200"] for r in ladder_pairs),
        "exact_velora_ladder_fee_round_half_up_matches": len(velora_rows),
        "velora_ladder_outputs_one_atomic_unit_above_floor": rounded_above_floor,
        "same_block_executions": execution,
        "exact_control_curve_matches": len(fee["results"]),
        "curve_base_fee_bps": str(D(fee["results"][0]["base_fee_raw"]) / 10**6),
        "curve_offpeg_fee_multiplier": str(D(fee["results"][0]["offpeg_multiplier_raw"]) / 10**10),
        "curve_admin_fraction_of_charged_fee_pct": str(D(fee["results"][0]["admin_fee_raw"]) / 10**8),
    })

    evidence_paths = sorted([*HERE.glob("control_*.json"), HERE / "metadata_anchor.json",
                             HERE / "curve_fee_controls.json", AUDIT / "quote_ladder.csv",
                             AUDIT / "route_hops.csv", *AUDIT.glob("quotes/*.json"),
                             *AUDIT.glob("execution/*_canonical_simulation.json")])
    dump("input_manifest.json", [{"path": str(p.relative_to(ROOT)),
                                   "bytes": p.stat().st_size,
                                   "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                                  for p in evidence_paths])
    print(json.dumps({"control_directions": len(control_rows), "ladder_pairs": len(ladder_pairs),
                      "same_block_execution_pairs": len(execution),
                      "exact_velora_round_half_up_fee_checks": len(velora_rows),
                      "exact_curve_control_checks": len(fee["results"])}))


if __name__ == "__main__":
    main()
