"""Render standalone publication figures from the retained on-chain CSVs."""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
COLORS = {"USDC": "#1864ab", "USDS": "#2b8a3e", "USDT": "#e67700"}


def save(fig, name):
    fig.savefig(ROOT / "figures" / (name + ".png"), dpi=180, bbox_inches="tight")
    fig.savefig(ROOT / "figures" / (name + ".svg"), bbox_inches="tight")
    plt.close(fig)


def main():
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.titleweight": "bold", "axes.grid": True, "grid.alpha": .18})
    data = pd.read_csv(ROOT / "data/processed/morpho_hourly.csv")
    data = data[data.listed].copy()
    data["time"] = pd.to_datetime(data.datetime_utc)
    snap = json.loads((ROOT / "data/snapshot.json").read_text())
    fig, axes = plt.subplots(3, 2, figsize=(13, 10), sharex=True)
    for i, sym in enumerate(COLORS):
        d = data[data.loan_symbol == sym]
        c = COLORS[sym]
        axes[i, 0].plot(d.time, d.supply / 1e6, color=c, label="Lender supply")
        axes[i, 0].plot(d.time, d.borrow / 1e6, color=c, linestyle="--", label="Borrowed")
        axes[i, 0].fill_between(d.time, d.borrow / 1e6, d.supply / 1e6, color=c, alpha=.17)
        axes[i, 0].set(title=f"{sym}: supply and debt", ylabel=f"Million {sym}")
        axes[i, 0].legend(loc="best", frameon=False)
        axes[i, 1].plot(d.time, d.available_liquidity / 1e3, color=c)
        axes[i, 1].set(title=f"{sym}: available to borrow or withdraw", ylabel=f"Thousand {sym}")
        for ax in axes[i]:
            ax.xaxis.set_major_locator(mdates.DayLocator(interval=7))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    fig.suptitle("stUSDS collateral markets: liquidity over 30 days", fontsize=16)
    fig.text(.02, .01, f"Hourly Ethereum archive observations; final block {snap['block']:,}. Debt includes simulated accrued interest.", fontsize=9)
    fig.tight_layout(rect=[0, .025, 1, .96])
    save(fig, "morpho_liquidity_30d")

    fig, axes = plt.subplots(2, 1, figsize=(12, 7.5), sharex=True)
    for sym, c in COLORS.items():
        d = data[data.loan_symbol == sym]
        axes[0].plot(d.time, d.borrow_apy * 100, label=sym, color=c)
        axes[1].plot(d.time, d.utilization * 100, label=sym, color=c)
    axes[0].set(title="Current instantaneous borrowing APY", ylabel="APY (%)")
    axes[1].set(title="Market utilization", ylabel="Borrow / supply (%)")
    axes[1].axhline(90, color="#777777", linestyle=":", label="IRM target 90%")
    for ax in axes:
        ax.legend(frameon=False, ncol=4)
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=5))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    fig.suptitle("Borrowing cost can rise as liquidity leaves", fontsize=16)
    fig.text(.02, .01, "Rates use exact deployed IRM target after read-only simulated interest accrual; no rewards or fees added.", fontsize=9)
    fig.tight_layout(rect=[0, .025, 1, .96])
    save(fig, "morpho_rates_30d")

    scenarios = pd.read_csv(ROOT / "data/processed/morpho_borrow_scenarios.csv")
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.8))
    for ax, (sym, c) in zip(axes, COLORS.items()):
        d = scenarios[(scenarios.loan_symbol == sym) & scenarios.feasible_from_snapshot_cash]
        ax.plot(d.additional_borrow / 1000, d.instant_borrow_apy * 100, "o-", color=c, label="Immediately")
        ax.plot(d.additional_borrow / 1000, d.day7_apy_if_utilization_held_fixed * 100,
                "o--", color=c, alpha=.7, label="Day 7 at fixed utilization")
        ax.set(title=f"{sym} borrowing", xlabel=f"Additional debt (thousand {sym})", ylabel="Borrow APY (%)")
        ax.legend(frameon=False, fontsize=8)
    fig.suptitle("Your trade changes the financing rate", fontsize=16)
    fig.text(.02, .01, "Fixed lender supply. Day-7 curves are rate sensitivities, not forecasts; repayments, deposits and rate changes can alter them.", fontsize=9)
    fig.tight_layout(rect=[0, .035, 1, .94])
    save(fig, "morpho_borrow_size")
    print("Wrote three Morpho figure sets (PNG/SVG).")


if __name__ == "__main__":
    main()
