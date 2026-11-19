"""Rebuild the November 19 depth tables and figures from saved snapshots."""
import csv
import json
from decimal import Decimal, getcontext
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/live/sky-exit-2026-11-19"
FIG = ROOT / "figures/sky-exit-2026-11-19"
WAD = 10**18
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
SKY = "0x56072c95faa701256059aa122697b133aded9279"
D = Decimal
getcontext().prec = 66


def read_json(path):
    return json.loads(path.read_text())


def read_csv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def depth_table(reference, pledged_raw):
    cex = {int(row["downside_pct"]): row for row in read_csv(DATA / "cex/aggregate_bands.csv")
           if row["group"] == "all_measured_selected_books"}
    thresholds = read_csv(DATA / "dex/thresholds.csv")
    marginal = {int(r["threshold_drop_percent_common"]): r for r in thresholds
                if r["definition"] == "marginal_finite_difference"}
    assert set(cex) == set(marginal) == {1, 2, 5, 10, 20}
    combined = []
    for drop, book in sorted(cex.items()):
        q_book, cash_book = D(book["cumulative_sky"]), D(book["gross_proceeds_usd_mark"])
        route = marginal[drop]
        q_route, high = D(route["sky_quantity_low"]), D(route["sky_quantity_high"])
        cash_route = D(route["proceeds_usd_at_low"])
        floor = D(book["cutoff_usd"])
        assert D(book["reference_price_usd"]) == reference
        assert route["status"] == "bracketed" and 0 < q_route < high and cash_book >= q_book * floor
        assert D(route["metric_drop_percent_common_low"]) <= drop <= D(route["metric_drop_percent_common_high"])
        quantity = q_book + q_route
        combined.append(dict(
            drop_percent=drop, marginal_floor_usd=floor, cex_sky=q_book, cex_displayed_gross_usd=cash_book,
            books_reaching_floor=int(book["observed_bands_covered"]), books_captured=int(book["markets"]),
            dex_sky_lower_estimate=q_route, dex_sky_upper_estimate=high, dex_usd_at_lower_estimate=cash_route,
            dex_router=route["best_route_provider"], dex_payout=route["best_output_symbol"],
            combined_sky_at_lower_dex_estimate=quantity, combined_sky_mid_value_usd=quantity * reference,
            combined_proceeds_usd=cash_book + cash_route,
            percent_of_200m_lot=100 * quantity * reference / 200_000_000,
            percent_of_debt_bearing_sky=100 * quantity * WAD / pledged_raw))
    for previous, current in zip(combined, combined[1:]):
        assert all(current[k] >= previous[k] for k in
                   ["cex_sky", "cex_displayed_gross_usd", "dex_sky_lower_estimate", "combined_proceeds_usd"])
    return combined


def full_size_stress(snapshot, reference, debt_usd, bands):
    amounts = {
        "$200m at snapshot midpoint": int(reference["fixed_200m_usd_sky_raw"]),
        "All debt-bearing collateral": int(snapshot["debt_bearing_sky_raw"]),
    }
    usd_per_usdc = D(reference["token_fx_usd"]["USDC"])
    book = bands[-1]
    raw_cex = int(book["cex_sky"] * WAD)
    assert D(raw_cex) == book["cex_sky"] * WAD
    simulations = {}
    for path in sorted((DATA / "dex/execution").glob("*_simulation.json")):
        sim = read_json(path)
        meta, fill = sim["metadata"], sim["decoded"]
        if sim["block"] != reference["block"] or not fill or not fill["router_success"]:
            continue
        if meta["input"].lower() != SKY or meta["output"].lower() != USDC:
            continue
        amount, out = fill["input_consumed"], fill["output_received"]
        if amount == meta["amount"] and out > 0:
            if amount not in simulations or out > simulations[amount][0]:
                simulations[amount] = (out, path)
    rows = []
    for lot, total_raw in amounts.items():
        for name, cex_raw in [("Ethereum DEX", 0), ("27 CEX books to 20% floor, then Ethereum DEX", raw_cex)]:
            onchain_raw = total_raw - cex_raw
            received, source = simulations[onchain_raw]
            usdc_out = D(received) / 10**6
            gross_cex = book["cex_displayed_gross_usd"] if cex_raw else D(0)
            gross = gross_cex + usdc_out * usd_per_usdc
            marked = D(total_raw) / WAD * D(reference["reference_usd_per_sky"])
            rows.append(dict(lot=lot, allocation=name, total_sky=D(total_raw) / WAD,
                             cex_sky=D(cex_raw) / WAD, dex_sky=D(onchain_raw) / WAD,
                             original_midpoint_value_usd=marked, cex_proceeds_usd=gross_cex,
                             dex_received_native_usdc=usdc_out, dex_received_usd=usdc_out * usd_per_usdc,
                             total_gross_usd=gross, percent_of_lot_mark=100 * gross / marked,
                             percent_of_total_debt_usd=100 * gross / debt_usd,
                             simulation=str(source.relative_to(ROOT))))
    return rows


def save_figure(fig, name):
    fig.savefig(FIG / (name + ".png"), dpi=175, bbox_inches="tight")
    fig.savefig(FIG / (name + ".svg"), bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)


def liquidity_figure(bands, stress, debt):
    fig, (market, balance) = plt.subplots(1, 2, figsize=(12.2, 4.95), gridspec_kw={"width_ratios": [1, 1.05]})
    fig.subplots_adjust(left=.075, right=.925, bottom=.18, top=.74, wspace=.57)
    fig.text(.06, .96, "How much SKY could the market absorb?", fontsize=19, weight="bold")
    fig.text(.06, .89, "19 November 2026 UTC   /   Reference price $0.048795 per SKY", color="#465970", fontsize=11)
    x = np.arange(len(bands))
    books = np.array([float(r["cex_displayed_gross_usd"]) / 1e6 for r in bands])
    swaps = np.array([float(r["dex_usd_at_lower_estimate"]) / 1e6 for r in bands])
    market.bar(x, books, .6, color="#276891", label="Displayed CEX bids")
    market.bar(x, swaps, .6, bottom=books, color="#dc9346", label="Estimated Ethereum DEX depth")
    for i, total in enumerate(books + swaps):
        market.text(i, total + .065, f"{total:.2f}", ha="center", fontsize=9)
    market.set_xticks(x, [f"{r['drop_percent']}%" for r in bands])
    market.set_xlabel("Final marginal price below reference")
    market.set_ylabel("Gross proceeds, USD millions")
    market.set_ylim(0, max(books + swaps) * 1.22)
    market.set_title("Proceeds within each price floor", loc="left", fontsize=12, pad=10)
    market.legend(loc="upper left", fontsize=8.2, frameon=False)
    amounts = [float(stress[2]["original_midpoint_value_usd"]) / 1e6, float(debt) / 1e6,
               float(stress[3]["total_gross_usd"]) / 1e6, float(bands[-1]["combined_proceeds_usd"]) / 1e6]
    labels = ["Pledged SKY\nat midpoint", "Borrower debt", "Immediate sale\nof all pledged SKY¹", "Proceeds inside\n20% floor"]
    balance.barh(range(4), amounts, color=["#7692a9", "#383f58", "#a96c35", "#397b72"], height=.55)
    for i, amount in enumerate(amounts):
        balance.text(amount + 6, i, f"{amount:,.2f}", va="center", fontsize=10, weight="bold")
    balance.set_yticks(range(4), labels, fontsize=9)
    balance.invert_yaxis()
    balance.set_xlim(0, 525)
    balance.set_xlabel("USD millions")
    balance.set_title("Collateral scale and immediate proceeds", loc="left", fontsize=12, pad=10)
    market.grid(axis="y", color="#e1e6eb")
    balance.grid(axis="x", color="#e1e6eb")
    for ax in (market, balance):
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    fig.text(.06, .025, "¹ Fill visible exchange bids to the 20% floor, then send the remaining SKY through one simulated DEX route. Before CEX fees, gas and transfers.",
             fontsize=8.6, color="#465970")
    save_figure(fig, "sky_exit_depth")


def stusds_figure():
    rows = read_json(DATA / "stusds/matched.json")
    snap = read_json(DATA / "stusds/snapshot.json")
    nav = float(D(snap["state"]["nav"]) / WAD)
    for r in rows:
        for side in ("buy", "sell"):
            receipt = read_json(DATA / f"stusds/execution/{side}_{r['buy_usdc']}_simulation.json")
            fill = receipt["decoded"]
            assert receipt["block"] == snap["block"] and fill["router_success"]
            assert int(r["share_raw"]) == fill["output_received" if side == "buy" else "input_consumed"]
            assert D(r[side + "_usdc"]) * 10**6 == fill["input_consumed" if side == "buy" else "output_received"]
    x = np.arange(len(rows))
    asks = [float(r["ask_usdc_per_share"]) for r in rows]
    bids = [float(r["bid_usdc_per_share"]) for r in rows]
    fig, ax = plt.subplots(figsize=(9.4, 4.7))
    fig.subplots_adjust(left=.1, right=.95, bottom=.22, top=.78)
    fig.text(.065, .955, "Buy and sell prices for the same stUSDS shares", weight="bold", fontsize=16)
    fig.text(.065, .889, "KyberSwap on Ethereum   /   19 November 2026, 03:34:11 UTC", color="#465970")
    ax.hlines(nav, -.42, 3.42, colors="#575866", linestyles=(0, (3, 3)), label=f"Sky NAV {nav:.5f}")
    ax.vlines(x, bids, asks, color="#b8c4cf", linewidth=4)
    ax.scatter(x - .035, asks, s=60, color="#276891", label="Market buy", zorder=3)
    ax.scatter(x + .035, bids, s=60, color="#bc7334", label="Market sell", zorder=3)
    for i, (ask, bid) in enumerate(zip(asks, bids)):
        ax.annotate(f"{ask:.4f}", (i-.035, ask), xytext=(-13, 12), textcoords="offset points", ha="center", color="#205579", fontsize=9)
        ax.annotate(f"{bid:.4f}", (i+.035, bid), xytext=(13, -15), textcoords="offset points", ha="center", color="#93511a", fontsize=9)
    ax.set_xticks(x, [f"{float(r['shares']):,.0f} shares\n{float(r['buy_usdc']):,.0f} USDC buy" for r in rows])
    ax.set_ylim(.26, 1.22)
    ax.set_ylabel("USDC per stUSDS")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda n, _: f"{n:.2f}"))
    ax.legend(loc="lower left", frameon=False, fontsize=9)
    ax.grid(axis="y", color="#e1e6eb")
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    fig.text(.065, .028, "Each direction starts at the same block. NAV uses USDS at parity with USDC. Quotes include swap fees and exclude gas.",
             fontsize=9, color="#465970")
    save_figure(fig, "stusds_bid_ask")


def validate_combination(bands, stress):
    bids = read_csv(DATA / "cex/bid_levels.csv")
    for row in bands:
        selected = [b for b in bids if D(b["price_usd_mark"]) >= row["marginal_floor_usd"]]
        assert sum(D(b["size_sky"]) for b in selected) == row["cex_sky"]
        proceeds = sum(D(b["proceeds_usd_mark"]) for b in selected)
        assert abs(proceeds - row["cex_displayed_gross_usd"]) < D("1e-38")
    dex_scenarios = {int(r["dex_input_sky_raw"]): r for r in read_csv(DATA / "dex/stress_scenarios.csv")}
    for row in stress:
        assert row["dex_sky"] + row["cex_sky"] == row["total_sky"]
        other = dex_scenarios[int(row["dex_sky"] * WAD)]
        assert row["total_sky"] * WAD == D(other["total_sky_raw"])
        assert abs(row["total_gross_usd"] - D(other["combined_usd_before_cex_taker_fees_and_gas"])) < D("1e-9")
        assert row["simulation"] == other["best_simulation_path"]
    checks = dict(cex_books=len({r["key"] for r in bids}), cex_returned_bid_levels=len(bids),
                  cex_bands_recomputed=len(bands), reconciled_sale_allocations=len(stress),
                  checked_matched_stusds_router_simulations=2 * len(read_json(DATA / "stusds/matched.json")))
    (DATA / "integration_checks.json").write_text(json.dumps(checks, indent=2) + "\n")


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.labelcolor": "#293849", "text.color": "#243342",
                         "xtick.color": "#3e4d59", "ytick.color": "#3e4d59", "svg.hashsalt": "sky-exit-20261119"})
    stusds_figure()
    credit = read_json(DATA / "credit/summary.json")
    reference = read_json(DATA / "dex/reference.json")
    assert credit["snapshot"]["block"] == reference["block"]
    debt_usd = D(credit["debt_rad"]) / 10**45 * D(reference["token_fx_usd"]["USDS"])
    bands = depth_table(D(reference["reference_usd_per_sky"]), int(credit["debt_bearing_sky_raw"]))
    stress = full_size_stress(credit, reference, debt_usd, bands)
    validate_combination(bands, stress)
    write_csv(DATA / "combined_depth.csv", bands)
    write_csv(DATA / "full_sale_stress.csv", stress)
    liquidity_figure(bands, stress, debt_usd)


if __name__ == "__main__":
    main()
