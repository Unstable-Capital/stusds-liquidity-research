"""One-year rate comparison and observed negative marginal carry episodes."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
COLORS = {"USDC": "#1864ab", "USDS": "#2b8a3e", "USDT": "#e67700"}


def save(fig, name):
    fig.savefig(ROOT / "figures" / (name + ".png"), dpi=180, bbox_inches="tight")
    fig.savefig(ROOT / "figures" / (name + ".svg"), bbox_inches="tight")
    plt.close(fig)


def main():
    h = pd.read_csv(ROOT / "data/processed/morpho_hourly_1y.csv")
    h["time"] = pd.to_datetime(h.datetime_utc)
    d = h[h.listed].copy()
    if h.groupby("market_id").size().nunique() != 1:
        raise AssertionError("Unequal market grids")
    if h.loc[~h.market_exists, "borrow_apy"].notna().any():
        raise AssertionError("Pre-creation borrowing observations must be missing")
    summary = []
    episodes = []
    for sym, frame in d.groupby("loan_symbol"):
        frame = frame.sort_values("timestamp")
        exists = frame[frame.market_exists]
        # Every interval inherits the left-endpoint sampled rate. Intrahour
        # crossings are unobserved; the final sample contributes zero duration.
        hours = (frame.timestamp.shift(-1) - frame.timestamp).fillna(0) / 3600
        above = frame.market_exists & (frame.borrow_apr > frame.stusds_supply_apr)
        current_start = None
        current_hours = 0
        sym_episodes = []
        for (idx, row), duration in zip(frame.iterrows(), hours):
            if above.loc[idx]:
                if current_start is None:
                    current_start = row.datetime_utc
                current_hours += duration
            elif current_start is not None:
                sym_episodes.append({"loan_symbol": sym, "start_utc": current_start,
                                     "end_utc": row.datetime_utc, "sampled_duration_hours": current_hours})
                current_start, current_hours = None, 0
        if current_start is not None:
            sym_episodes.append({"loan_symbol": sym, "start_utc": current_start,
                                 "end_utc": frame.iloc[-1].datetime_utc, "sampled_duration_hours": current_hours})
        episodes.extend(sym_episodes)
        max_idx = exists.borrow_apy.idxmax()
        peak = exists.loc[max_idx]
        spread_peak = exists.loc[(exists.borrow_apr - exists.stusds_supply_apr).idxmax()]
        total_negative_75 = frame.market_exists & (frame.borrow_apr * .75 > frame.stusds_supply_apr)
        summary.append({
            "loan_symbol": sym, "market_id": exists.iloc[0].market_id,
            "first_existing_sample": exists.iloc[0].datetime_utc,
            "existing_samples": len(exists), "pre_creation_missing_samples": len(frame) - len(exists),
            "max_borrow_apy": peak.borrow_apy, "max_borrow_at": peak.datetime_utc,
            "stusds_supply_apy_at_borrow_peak": peak.stusds_supply_apy,
            "median_borrow_apy": exists.borrow_apy.median(),
            "max_borrow_minus_supply_apr": (exists.borrow_apr - exists.stusds_supply_apr).max(),
            "max_spread_at": spread_peak.datetime_utc,
            "borrow_apy_at_max_spread": spread_peak.borrow_apy,
            "supply_apy_at_max_spread": spread_peak.stusds_supply_apy,
            "debt_at_max_spread": spread_peak.borrow,
            "sampled_hours_borrow_above_supply": hours[above].sum(),
            "sampled_active_hours": hours[frame.market_exists].sum(),
            "fraction_active_hours_borrow_above_supply": hours[above].sum() / hours[frame.market_exists].sum(),
            "longest_sampled_above_supply_hours": max([x["sampled_duration_hours"] for x in sym_episodes] or [0]),
            "sampled_hours_total_carry_negative_at_75pct_ltv": hours[total_negative_75].sum(),
            "min_available_liquidity": exists.available_liquidity.min(),
            "max_available_liquidity": exists.available_liquidity.max(),
        })
    pd.DataFrame(summary).to_csv(ROOT / "data/processed/morpho_year_summary.csv", index=False)
    pd.DataFrame(episodes).to_csv(ROOT / "data/processed/morpho_negative_marginal_carry_episodes.csv", index=False)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.titleweight": "bold", "axes.grid": True, "grid.alpha": .18})
    fig, axes = plt.subplots(3, 1, figsize=(13, 10), sharex=True)
    for ax, (sym, color) in zip(axes, COLORS.items()):
        f = d[d.loan_symbol == sym]
        ax.plot(f.time, f.stusds_supply_apy * 100, color="#343a40", linewidth=1.2, label="stUSDS posted supply APY")
        ax.plot(f.time, f.borrow_apy * 100, color=color, linewidth=1.2, label=f"{sym} borrow APY")
        ax.fill_between(f.time, f.stusds_supply_apy * 100, f.borrow_apy * 100,
                        where=f.borrow_apy > f.stusds_supply_apy, color="#fa5252", alpha=.22,
                        label="Borrowing cost exceeds supply yield")
        if f.borrow_apy.max() > 1:
            ax.set_yscale("symlog", linthresh=20)
            ax.set_ylabel("APY % (symlog above 20%)")
        else:
            ax.set_ylabel("APY (%)")
        ax.set_title(f"stUSDS / {sym} — no borrowing line before market creation")
        ax.legend(frameon=False, ncol=3, fontsize=9)
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator())
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    axes[-1].set_xlim(h.time.min(), h.time.max())
    fig.suptitle("One year: financing rates versus stUSDS supply yield", fontsize=16)
    fig.text(.02, .012, "Hourly same-block archive observations. Red bands show negative marginal carry, not necessarily negative total equity carry.\nPosted yields exclude credit losses, slippage and fees; no historical rates are backfilled before deployment.", fontsize=9)
    fig.tight_layout(rect=[0, .05, 1, .96])
    save(fig, "morpho_vs_stusds_1y")

    fig, axes = plt.subplots(3, 2, figsize=(13, 10), sharex=True)
    for i, (sym, color) in enumerate(COLORS.items()):
        f = d[d.loan_symbol == sym]
        axes[i, 0].plot(f.time, f.supply / 1e6, color=color, label="Supply")
        axes[i, 0].plot(f.time, f.borrow / 1e6, color=color, linestyle="--", label="Debt")
        axes[i, 0].set(title=f"{sym} lender supply and debt", ylabel=f"Million {sym}")
        axes[i, 0].legend(frameon=False)
        axes[i, 1].plot(f.time, f.available_liquidity / 1e6, color=color)
        axes[i, 1].set(title=f"{sym} available borrowing liquidity", ylabel=f"Million {sym}")
        for ax in axes[i]:
            ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 3, 5, 7, 9, 11]))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
            ax.set_xlim(h.time.min(), h.time.max())
    fig.suptitle("One year of stUSDS borrowing markets", fontsize=16)
    fig.text(.02, .012, "Missing data before market creation; debt includes exact simulated interest accrual. Stablecoin amounts are nominal units.", fontsize=9)
    fig.tight_layout(rect=[0, .035, 1, .96])
    save(fig, "morpho_liquidity_1y")
    print(pd.DataFrame(summary).to_string(index=False))


if __name__ == "__main__":
    main()
