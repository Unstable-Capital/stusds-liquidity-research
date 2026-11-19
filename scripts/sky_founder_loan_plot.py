"""Plot Sky's published total alongside one Safe's recorded debt and recent new draws."""
from datetime import datetime, timezone
from decimal import Decimal
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/history/founder-loan-2026-11-19"
FIGURE = ROOT / "figures/sky_founder_loan_2026-11-19.png"
NAVY = "#26466a"
TEAL = "#08776c"
AMBER = "#9a551c"
TEXT = "#172b3a"
MUTED = "#4f606a"


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def utc(date):
    return datetime.fromisoformat(date).replace(tzinfo=timezone.utc)


def millions(value):
    return float(Decimal(value) / 10**6)


def callout(ax, day, value, caption, offset, color):
    ax.annotate(caption, (day, value), xytext=offset, textcoords="offset points",
                fontsize=9.5, linespacing=1.25, color=TEXT, ha="left", va="center",
                arrowprops=dict(arrowstyle="-", color=color, lw=0.9, shrinkA=3, shrinkB=2),
                bbox=dict(facecolor="white", edgecolor="none", pad=1.3, alpha=0.91))


def generate():
    daily = [r for r in rows(DATA / "ledger/debt_history.csv") if r["day_end_or_snapshot"] == "True"]
    states = {int(r["block"]): r for r in rows(DATA / "ledger/block_states.csv")}
    legacy = rows(DATA / "origin/legacy_daily_debt.csv")
    assert legacy[0]["utc"].startswith("2024-11-04") and legacy[-1]["utc"].startswith("2025-05-18")
    modern = [r for r in daily if r["utc"][:10] >= "2025-05-19"]
    modern_states = [states[int(r["block"])] for r in modern]
    safe_dates = [utc(r["utc"]) for r in legacy + modern]
    stored_safe = [millions(r["stored_debt_usds"]) for r in legacy]
    stored_safe += [millions(Decimal(int(r["owner_art_raw"]) * int(r["stored_rate_ray"])) / 10**45) for r in modern_states]
    assert all(a < b for a, b in zip(safe_dates, safe_dates[1:]))
    dashboard = json.loads((DATA / "dashboard/historic_9999.json").read_text())["historic"]
    dash_dates = [utc(r["datetime"]) for r in dashboard]
    dash_data = [millions(r["borrow"]) for r in dashboard]
    zoom = [r for r in daily if r["utc"][:10] >= "2026-04-30"]
    dates = [utc(r["utc"]) for r in zoom]
    balances = [millions(r["debt_usds"]) for r in zoom]
    balance_by_day = {r["utc"][:10]:millions(r["debt_usds"]) for r in zoom}
    start = Decimal(zoom[0]["debt_usds"]) - Decimal(zoom[0]["cumulative_fresh_draw_usds"])
    assert len({r["cumulative_repayments_usds"] for r in zoom}) == 1
    draw_basis = [millions(start + Decimal(r["cumulative_fresh_draw_usds"])) for r in zoom]
    plt.rcParams.update({"font.family":"DejaVu Sans", "font.size":10.5, "axes.spines.top":False,
                         "axes.spines.right":False, "text.color":TEXT, "axes.labelcolor":TEXT,
                         "xtick.color":MUTED, "ytick.color":MUTED, "axes.edgecolor":"#acb9bc"})
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(12.4, 8.8), gridspec_kw={"height_ratios":[1.03, 1]})
    fig.subplots_adjust(left=.09, right=.965, top=.85, bottom=.12, hspace=.42)
    fig.suptitle("How the rune.eth Safe built its Sky loan balance", x=.09, y=.97,
                 ha="left", fontweight="bold", fontsize=22)
    fig.text(.09,.918,"Ethereum mainnet   •   5 November 2024 to 19 November 2026   •   Millions of USDS",color=MUTED,fontsize=11)
    for axis in (ax,bx):
        axis.set_axisbelow(True)
        axis.grid(axis="y", color="#dde5e6", linewidth=.8)
        axis.tick_params(axis="both",length=0,pad=6)
        axis.spines["left"].set_visible(False)
    ax.set_title("Debt recorded by Sky",loc="left",fontweight="bold",fontsize=14,pad=12)
    ax.plot(dash_dates, dash_data, color=NAVY, lw=2.1, label="All borrowers on the stUSDS dashboard")
    ax.plot(safe_dates, stored_safe, color=TEAL, lw=2.2, label="Safe’s vaults, including legacy loans")
    ax.set_ylim(0,180)
    ax.yaxis.set_major_locator(MultipleLocator(40))
    ax.set_xlim(utc("2024-10-26"),utc("2027-01-05"))
    ax.set_xticks([utc("2024-11-01")] + [utc(f"{year}-{month:02d}-01") for year in (2025,2026) for month in (1,4,7,10)])
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.legend(loc="upper left",frameon=False,fontsize=9.5)
    ax.annotate(f"{dash_data[-1]:.2f}m", (dash_dates[-1],dash_data[-1]),xytext=(5,0),textcoords="offset points",va="center",color=NAVY,fontweight="bold")
    ax.annotate(f"{stored_safe[-1]:.2f}m", (safe_dates[-1],stored_safe[-1]),xytext=(5,0),textcoords="offset points",va="center",color=TEAL,fontweight="bold")
    day_lookup = {d.date().isoformat(): (d,v) for d,v in zip(safe_dates,stored_safe)}
    for day,caption,offset in [
        ("2025-02-20","20 Feb 2025\n+26.61m net cash",(-60,31)),
        ("2025-05-19","19 May 2025\n44.81m refinanced",(8,-26)),
    ]:
        x,y = day_lookup[day]
        ax.scatter(x,y,s=23,color=TEAL,zorder=4)
        callout(ax,x,y,caption,offset,TEAL)
    callout(ax, dash_dates[0], dash_data[0], "Dashboard history begins\n25 Aug 2025 at 49.90m", (-68,29), NAVY)
    bx.set_title("The Safe since 30 April 2026",loc="left",fontweight="bold",fontsize=14,pad=12)
    bx.fill_between(dates,draw_basis,balances,color="#d3ece6",alpha=.85,label="Interest since 30 April")
    bx.plot(dates,balances,color=TEAL,lw=2.3,label="Outstanding debt, including accrued interest")
    bx.step(dates,draw_basis,where="post",color=AMBER,lw=1.7,ls="--",label="30 April balance plus fresh borrowing")
    bx.set_xlim(utc("2026-04-28"),utc("2026-12-04"))
    bx.set_ylim(72.2,78.0)
    bx.yaxis.set_major_locator(MultipleLocator(1))
    bx.set_xticks([utc(f"2026-{month:02d}-01") for month in range(5,12)])
    bx.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    h, lab = bx.get_legend_handles_labels()
    bx.legend([h[i] for i in (1,2,0)],[lab[i] for i in (1,2,0)],loc="upper left",frameon=False,fontsize=9.5)
    for day,caption,offset in [
        ("2026-08-25","25 Aug\n+300k",(-35,34)),
        ("2026-10-10","10 Oct\n+50k",(-30,-29)),
        ("2026-10-26","26 Oct\n+1.00m",(-32,28)),
    ]:
        y=balance_by_day[day]
        x=next(d for d in dates if d.date().isoformat()==day)
        bx.scatter(x,y,s=23,color=TEAL,zorder=4)
        callout(bx,x,y,caption,offset,TEAL)
    bx.annotate(f"{balances[-1]:.2f}m", (dates[-1],balances[-1]),xytext=(5,0),textcoords="offset points",va="center",color=TEAL,fontweight="bold")
    fig.text(.09,.047,"Upper panel uses Sky’s recorded debt multiplier. Lower panel includes accrued interest. Archive snapshot at 08:49 UTC, dashboard at 08:51 UTC.",fontsize=9,color=MUTED)
    fig.savefig(FIGURE,dpi=160,facecolor="white",bbox_inches="tight",pad_inches=.23)
    plt.close(fig)


if __name__ == "__main__":
    generate()
