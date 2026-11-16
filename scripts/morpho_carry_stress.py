"""Funding sensitivities: fixed utilization, not a prediction of future rates."""
import csv
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from morpho_collect import instantaneous_rate, annual_rates, YEAR, WAD, csv_write


def main():
    rows = []
    for r in csv.DictReader((ROOT / "data/processed/morpho_snapshot.csv").open()):
        if r["listed"] != "True":
            continue
        dec = 18 if r["loan_symbol"] == "USDS" else 6
        for extra in [0, 10000, 20000, 25000, 50000, 75000, 100000, 250000, 500000]:
            if extra > float(r["available_liquidity"]):
                continue
            supply = int(r["supply_raw"])
            borrow = int(r["borrow_raw"]) + extra * 10**dec
            utilization = borrow / supply
            err = (utilization - .9) / (.1 if utilization > .9 else .9)
            target = int(r["rate_at_target_per_second_wad"])
            for days in [0, 1, 3, 7, 14, 30]:
                future_target = int(min(2 * WAD / YEAR, max(.001 * WAD / YEAR, target * math.exp(50 * err * days / 365))))
                apr, apy = annual_rates(instantaneous_rate(future_target, supply, borrow))
                for supply_apy in [.1359, .07, .05]:
                    supply_apr = math.log1p(supply_apy)
                    for ltv in [.5, .6, .7, .75, .8, .85]:
                        rows.append({
                            "loan_symbol": r["loan_symbol"], "additional_borrow": extra, "utilization": utilization,
                            "day": days, "borrow_apr": apr, "borrow_apy": apy,
                            "stusds_assumed_supply_apy": supply_apy, "stusds_assumed_supply_apr": supply_apr,
                            "position_ltv": ltv, "marginal_spread_apr": supply_apr - apr,
                            "carry_per_nav_apr": supply_apr - ltv * apr,
                            "carry_on_nav_equity_apr": (supply_apr - ltv * apr) / (1 - ltv),
                            "total_carry_negative": supply_apr - ltv * apr < 0,
                            "assumptions": "Constant utilization and supply yield; fixed LTV; no fees/losses; equity measured at NAV; sensitivity not forecast",
                        })
    csv_write(ROOT / "data/processed/morpho_carry_stress.csv", rows)
    print(f"Wrote {len(rows)} funding/position sensitivities.")


if __name__ == "__main__":
    main()
