"""Plot vault utilization, withdrawal capacity, and the flows that changed them."""
from bisect import bisect_right
import csv
import gzip
from datetime import datetime, timedelta, timezone
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MultipleLocator

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/history/stusds-utilization-2026-11-19"
HOURLY = ROOT / "data/history/stusds-shortages-2026-11-19/capacity/hourly_capacity.csv"
INK = "#20384b"
TEAL = "#0b766c"
RUST = "#b04834"
PALE = "#d7eae4"
SLATE = "#536774"


def read(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def plot():
    flows = read(DATA / "daily.csv")
    by_block = {r["block"]:r for r in read(DATA / "states.csv")}
    daily = [by_block[flows[0]["from_block_exclusive"]]] + [by_block[r["to_block_inclusive"]] for r in flows]
    t = [datetime.fromisoformat(r["utc"]) for r in daily]
    hourly = [(datetime.fromisoformat(r["block_utc"]), float(r["capacity_usds"])/1e6) for r in read(HOURLY)]
    history = [(x, v) for x, v in hourly if t[0] < x < t[-1]]
    with gzip.open(DATA / "capacity/incremental_states.csv.gz", "rt") as stream:
        extension = [(int(r["timestamp"]), int(r["withdrawable_wei"])/10**24) for r in csv.DictReader(stream)]
    times = [row[0] for row in extension]
    target = history[-1][0] + timedelta(hours=1)
    while target < t[-1]:
        idx = bisect_right(times, int(target.timestamp())) - 1
        assert idx >= 0
        history.append((target, extension[idx][1]))
        target += timedelta(hours=1)
    capacity = [(t[0], float(daily[0]["capacity_usds"])/1e6), *history, (t[-1], float(daily[-1]["capacity_usds"])/1e6)]
    cap_t, cap = zip(*capacity)
    mids = [datetime.fromisoformat(r["to_utc"]).replace(hour=12,minute=0,second=0) for r in flows]
    mids[-1] = t[-1].replace(hour=4,minute=40,second=0)
    supplier_cash = [-float(r["net_withdrawals_usds"])/1e6 for r in flows]
    borrower_cash = [-float(r["net_new_loans_usds"])/1e6 for r in flows]
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,
                         "axes.spines.right":False,"axes.edgecolor":"#9eacb0","axes.labelcolor":INK,
                         "xtick.color":SLATE,"ytick.color":SLATE,"text.color":INK})
    fig,(top,mid,bot)=plt.subplots(3,1,sharex=True,figsize=(12,8.8),gridspec_kw={"height_ratios":[1,1.05,1.18]})
    fig.subplots_adjust(left=.095,right=.981,bottom=.135,top=.867,hspace=.44)
    fig.suptitle("Two waves of stUSDS redemptions exhausted the lending buffer",x=.095,y=.976,ha="left",fontsize=18.7,fontweight="bold")
    fig.text(.095,.928,"Ethereum mainnet  •  20 October to 19 November 2026  •  UTC",color=SLATE,fontsize=11)
    for axis in (top,mid,bot):
        axis.set_axisbelow(True)
        axis.grid(axis="y",color="#dde5e6",lw=.8)
        axis.tick_params(axis="both",length=0,pad=4)
        axis.spines["left"].set_visible(False)
        for dt in ("2026-10-29","2026-11-09"):
            start=datetime.fromisoformat(dt).replace(tzinfo=timezone.utc)
            axis.axvspan(start,start+timedelta(days=2),color="#f6ece6",alpha=.78,zorder=0)
    top.set_title("Utilization at the daily close",loc="left",fontsize=12.2,fontweight="bold",pad=8)
    top.plot(t,[float(r["utilization_pct"]) for r in daily],color=INK,lw=2.3,marker="o",ms=2.8)
    top.axhline(100,ls="--",color=SLATE,lw=.75,zorder=1)
    top.set_ylim(85,102)
    top.set_yticks([85,90,95,100],labels=["85%","90%","95%","100%"])
    mid.set_title("USDS available for direct redemption, millions",loc="left",fontsize=12.2,fontweight="bold",pad=8)
    mid.fill_between(cap_t,0,cap,color=PALE)
    mid.plot(cap_t,cap,color=TEAL,lw=1.45)
    mid.set_ylim(-.3,29)
    mid.yaxis.set_major_locator(MultipleLocator(10))
    bot.set_title("Cash flows that added or removed withdrawal capacity, millions of USDS",loc="left",fontsize=12.2,fontweight="bold",pad=8)
    bot.axhline(0,color=SLATE,lw=.8)
    bot.bar(mids,supplier_cash,width=.74,color=[TEAL if v>=0 else RUST for v in supplier_cash])
    bot.scatter(mids,borrower_cash,marker="D",s=17,facecolors="white",edgecolors=INK,lw=.85,zorder=4)
    bot.set_yticks([-15,-10,-5,0,5,10]);bot.set_ylim(-16.6,11)
    bot.legend(handles=[Patch(color=TEAL,label="Net deposits"),Patch(color=RUST,label="Net redemptions"),
                        Line2D([],[],marker="D",ls="",markerfacecolor="white",color=INK,label="Repayments less new loans")],
               loc="lower left",bbox_to_anchor=(0,-.43),ncol=3,frameon=False,fontsize=9)
    labeldates=["2026-10-20","2026-10-26","2026-10-30","2026-11-04","2026-11-10","2026-11-15","2026-11-19"]
    bot.set_xticks([datetime.fromisoformat(x).replace(tzinfo=timezone.utc) for x in labeldates])
    bot.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    bot.set_xlim(t[0]-timedelta(hours=6),t[-1]+timedelta(hours=10))
    fig.text(.095,.018,"Shading marks the two redemption waves. Capacity is sampled hourly. The final daily observation and cash flows stop at 09:20 UTC on 19 November.",color=SLATE,fontsize=8.7)
    fig.savefig(ROOT / "figures/stusds_utilization_spikes_2026-11-19.png",dpi=155,bbox_inches="tight",pad_inches=.24)
    plt.close(fig)


if __name__ == "__main__":
    plot()
