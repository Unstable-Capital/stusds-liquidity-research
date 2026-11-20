"""Plot the duration of each stUSDS shortage and the quality of its recovery."""
import csv
from datetime import datetime, timedelta
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedFormatter, FixedLocator, NullLocator

ROOT = Path(__file__).resolve().parents[1]
CAP = ROOT / "data/history/stusds-drain-lifecycle-2026-11-20/capacities"
NAVY,TEAL,RED,AMBER,GRAY = "#203f59","#007568","#a94333","#97651d","#50646d"


def plot():
    with (CAP / "episodes_lt100k.csv").open() as f:
        episodes = list(csv.DictReader(f))
    launch = next(r for r in episodes if r["bootstrap"]=="True")
    post = [r for r in episodes if r["bootstrap"]!="True"]
    latest = [r for r in post if r["right_censored"]=="True"]
    completed = [r for r in post if r["next_sufficient_block"]]
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":NAVY,
                         "axes.labelcolor":NAVY,"axes.spines.right":False,"axes.spines.top":False,
                         "axes.edgecolor":"#bfcacb","xtick.color":GRAY,"ytick.color":GRAY})
    fig,(a,b) = plt.subplots(2,1,figsize=(12.1,8.4),gridspec_kw={"height_ratios":[1.08,1]})
    fig.subplots_adjust(left=.087,right=.976,top=.855,bottom=.13,hspace=.52)
    fig.suptitle("When stUSDS withdrawal capacity fell below 100,000 USDS",x=.087,y=.972,ha="left",fontsize=20,fontweight="bold")
    fig.text(.087,.919,"Ethereum block-end observations   •   6 October 2025 to 20 November 2026 UTC",color=GRAY,fontsize=11)
    for ax in (a,b):
        ax.set_axisbelow(True)
        ax.grid(axis="y",color="#dce5e6",lw=.75)
        ax.tick_params(axis="both",length=0,pad=5)
        ax.spines["left"].set_visible(False)
    a.set_title("Duration of each continuous shortage",loc="left",fontsize=13,fontweight="bold",pad=10)
    for zero, color, label in [(True,TEAL,"Reached zero"),(False,"white","Stayed above zero")]:
        group=[r for r in completed if (int(r["exact_zero_subruns"])>0)==zero]
        a.scatter([datetime.fromisoformat(r["start_utc"]) for r in group],
                  [int(r["duration_seconds"])/3600 for r in group],s=25,facecolors=color,
                  edgecolors=TEAL if zero else NAVY,label=label,linewidths=.85,alpha=.8)
    for rows,marker,color,fmt in [([launch],"D",AMBER,"Initial funding"),(latest,"^",RED,"Open at cutoff")]:
        for row in rows:
            x=datetime.fromisoformat(row["start_utc"]); y=int(row["duration_seconds"])/3600
            a.scatter(x,y,marker=marker,s=50,color=color,zorder=4)
            a.annotate(f"{fmt}\n{y/24:.1f} days" + (" so far" if row in latest else ""),
                       (x,y),xytext=((8,-14) if row is launch else (-94,-9)),textcoords="offset points",fontsize=9,color=color,
                       ha="left",va="center",arrowprops={"arrowstyle":"-","color":color,"lw":.65})
    a.set_yscale("log")
    a.set_yticks([1/60,.1,1,6,24,168],labels=["1 min","6 min","1 h","6 h","1 d","7 d"])
    a.yaxis.set_minor_locator(NullLocator());a.set_ylim(.0024,365)
    lower=datetime.fromisoformat(launch["start_utc"])-timedelta(days=7)
    upper=datetime.fromisoformat(episodes[-1]["last_utc"])+timedelta(days=5)
    a.set_xlim(lower,upper)
    a.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[10,12,2,4,6,8]))
    a.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    a.legend(loc="lower right",frameon=False,fontsize=9,ncol=2)
    b.set_title(f"Observed recoveries across the {len(post)} post-launch shortages",loc="left",fontsize=13,fontweight="bold",pad=10)
    fields=[("duration_until_sufficient_seconds","First return to 100k",NAVY),
            ("seconds_from_entry_to_ge1m","First return to 1m",TEAL),
            ("seconds_from_entry_to_sustained_ge1m_24h_start","Start of a full day at or above 1m",AMBER)]
    for field,label,color in fields:
        vals=sorted(int(r[field])/3600 for r in post if r[field]!="")
        x=[.0025]+vals+[300]
        y=[0]+[(i+1)*100/len(post) for i in range(len(vals))]+[len(vals)*100/len(post)]
        b.step(x,y,where="post",lw=2.1,color=color,label=f"{label} ({len(vals)}/{len(post)})")
    b.set_xscale("log");b.set_xlim(.0025,300);b.set_ylim(-1,103)
    tick_vals=[1/60,5/60,0.5,1,6,24,72,168]
    b.xaxis.set_major_locator(FixedLocator(tick_vals))
    b.xaxis.set_major_formatter(FixedFormatter(["1 min","5 min","30 min","1 h","6 h","1 d","3 d","7 d"]))
    b.xaxis.set_minor_locator(NullLocator())
    b.set_yticks([0,25,50,75,100],labels=["0%","25%","50%","75%","100%"])
    b.set_xlabel("Elapsed time from the first low-capacity block",labelpad=8)
    b.legend(loc="upper left",frameon=False,fontsize=9)
    fig.text(.087,.037,"Recovery shares use all post-launch episodes. A recovery must be observed before cutoff. The initial funding period is shown separately in the upper panel.",fontsize=9,color=GRAY)
    fig.savefig(ROOT/"figures/stusds_drain_lifecycle_2026-11-20.png",dpi=160,bbox_inches="tight",pad_inches=.23)
    plt.close(fig)


if __name__=="__main__":
    plot()
