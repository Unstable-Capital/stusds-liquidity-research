"""Compare the stUSDS share market and underlying SKY pools at identical Ethereum blocks."""
import csv
import json
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/history/stusds-shortages-2026-11-19"
FIG = ROOT / "figures/stusds-shortages-2026-11-19"
FIELDS = ["block","block_utc","target_utc","capacity_usds","nav_usds_per_stusds","main_counterasset_reserve_usds",
          "main_10000_recovery_pct","main_100000_recovery_pct","main_1000000_recovery_pct","main_1000000_usds_out",
          "best_single_100000_recovery_pct"]
DEPTH = ["v2_usds_2pct","v2_usds_20pct","v3_onward_usdc_2pct","v3_onward_usdc_20pct"]
COLORS = {"vault":"#374a69", "stusds":"#b16a2f", "v2":"#247667", "v3":"#527bac", "shade":"#efcfbe"}


def load():
    shares = pd.read_csv(DATA/"secondary/hourly_quotes.csv",usecols=FIELDS)
    sky = pd.read_csv(DATA/"sky/hourly_collateral_depth.csv.gz")
    grid = shares.merge(sky,on=["block","block_utc","target_utc"],validate="one_to_one")
    cap = pd.read_csv(DATA/"capacity/hourly_capacity.csv",usecols=["block","capacity_usds"])
    assert len(grid) == len(cap) == 8761 and (grid.block == cap.block).all()
    assert (grid.capacity_usds == cap.capacity_usds).all()
    grid["time"] = pd.to_datetime(grid.block_utc,utc=True)
    assert grid.time.is_monotonic_increasing
    episodes = pd.read_csv(DATA/"capacity/episodes_lt100k.csv")
    start = pd.Timestamp(episodes.iloc[-1].start_utc)
    return grid,episodes,start


def stats(grid,episodes,start):
    end = grid.time.iloc[-1]
    cap = grid.capacity_usds
    below = cap < 100_000
    conditions = {
        "all_hours":grid.block>0, "zero":cap==0, "positive_below100k":(cap>0)&below,
        "100k_to_below1m":(cap>=100_000)&(cap<1_000_000), "at_least_1m":cap>=1_000_000,
        "any_below100k":below, "earlier_below100k":below&(grid.time<start),
        "latest_below100k_episode":grid.time>=start, "prior_exact_zero":(cap==0)&(grid.time<start),
        "latest_episode_exact_zero":(cap==0)&(grid.time>=start),
        "trailing_7d":grid.time>end-pd.Timedelta(days=7),"trailing_30d":grid.time>end-pd.Timedelta(days=30)
    }
    qcols = ["main_counterasset_reserve_usds","main_10000_recovery_pct","main_100000_recovery_pct",
             "main_1000000_recovery_pct","best_single_100000_recovery_pct"] + DEPTH
    rows = []
    for name, mask in conditions.items():
        selected = grid[mask]
        for metric in qcols:
            values = selected[metric].dropna()
            rows.append(dict(regime=name,metric=metric,total_hours=len(selected),quoted_hours=len(values),
                             min=values.min(),p10=values.quantile(.1),median=values.median(),p90=values.quantile(.9),
                             max=values.max(),hours_at_least_99pct_nav=(values>=99).sum() if "recovery_pct" in metric else None))
    pd.DataFrame(rows).to_csv(DATA/"regime_comparison.csv",index=False)

    monthly=grid.assign(month_utc=grid.time.dt.strftime("%Y-%m")).groupby("month_utc",sort=True)
    medians=monthly[["capacity_usds"]+qcols].median().add_prefix("median_")
    medians.insert(0,"main_curve_quoted_hours",monthly.main_100000_recovery_pct.count())
    medians.insert(0,"total_hours",monthly.size())
    medians.to_csv(DATA/"monthly_medians.csv")
    marks = grid.iloc[[0,-30*24-1,-7*24-1,-3*24-1,-24-1,-1]]
    marks[FIELDS+DEPTH].to_csv(DATA/"dated_comparison.csv",index=False)
    intervals = []
    bounds = pd.read_csv(DATA/"sky/episode_boundary_quotes.csv")
    for cutoff,path in (("lt100k",episodes),("zero",pd.read_csv(DATA/"capacity/episodes_zero.csv"))):
        archive = bounds[bounds.threshold==cutoff].set_index(["episode_id","stage"])
        for e in path.itertuples(index=False):
            h = grid[grid.block.between(e.first_block,e.last_block)]
            old = archive.loc[(e.episode_id,"start")]
            last = archive.loc[(e.episode_id,"last_low")]
            intervals.append(dict(threshold=cutoff,episode_id=e.episode_id,start_utc=e.start_utc,last_low_utc=e.last_utc,
                    recovery_utc=e.next_sufficient_utc,duration_hours=e.duration_in_window_hours,hourly_samples=len(h),
                    hourly_main_100k_quotes=h.main_100000_recovery_pct.count(),
                    hourly_median_main_100k_recovery_pct=h.main_100000_recovery_pct.median(),
                    start_main_100k_recovery_pct=100-old.curve_100k_shortfall_pct,last_main_100k_recovery_pct=100-last.curve_100k_shortfall_pct,
                    start_sky_v2_20pct_usds=old.sky_v2_20pct_usds,last_sky_v2_20pct_usds=last.sky_v2_20pct_usds,
                    start_sky_v3_20pct_usdc=old.sky_v3_20pct_onward_usdc,last_sky_v3_20pct_usdc=last.sky_v3_20pct_onward_usdc))
    pd.DataFrame(intervals).to_csv(DATA/"episode_comparison.csv",index=False)


def validate(start):
    table=pd.read_csv(DATA/"regime_comparison.csv").set_index(["regime","metric"])
    cutoff=int(start.timestamp())
    count=Counter()
    with (DATA/"secondary/hourly_quotes.csv").open() as f:
        for r in csv.DictReader(f):
            capacity=int(r["withdrawable_wei"])
            groups=[]
            if capacity<100_000*10**18:
                groups+=["earlier_below100k" if int(r["block_timestamp"])<cutoff else "latest_below100k_episode",
                         "any_below100k"]
            if capacity==0:
                groups.append("zero")
            if capacity>=1_000_000*10**18:
                groups.append("at_least_1m")
            for size in (10_000,100_000,1_000_000):
                amount=r[f"main_{size}_usds_out_wei"]
                if not amount:
                    continue
                clears=100*int(amount)>=99*int(r[f"input_{size}_actual_nav_usds_wei"])
                for g in groups:
                    count[(g,size,"quotes")]+=1
                    count[(g,size,"passes")]+=int(clears)
    for (g,size,k),n in count.items():
        column="quoted_hours" if k=="quotes" else "hours_at_least_99pct_nav"
        assert n==table.loc[(g,f"main_{size}_recovery_pct"),column]
    boundaries=pd.read_csv(DATA/"episode_comparison.csv")
    for name,p in boundaries.groupby("threshold"):
        expected=pd.read_csv(DATA/f"capacity/episodes_{name}.csv")
        assert list(p.episode_id)==list(expected.episode_id)
        if name=="lt100k":
            assert p.hourly_samples.sum()==table.loc[("any_below100k","main_100000_recovery_pct"),"total_hours"]
        elif name=="zero":
            assert p.hourly_samples.sum()==table.loc[("zero","main_100000_recovery_pct"),"total_hours"]
    (DATA/"comparison_validation.json").write_text(json.dumps({
        "hourly_block_join":8761, "independent_integer_threshold_counts":len(count),
        "episode_rows":len(boundaries),"checks":["Native token wei independently reproduce the 1% pass and quote counts",
        "Every exact episode mapped to its ID and the sum of its hourly observations reconciles to the full-year group"]},
        indent=2)+"\n")


def axes_style(axes):
    for ax in axes:
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="y",color="#e1e5e8",linewidth=.6)
        ax.set_axisbelow(True)


def shade(axes,episodes,first,last):
    for e in episodes.itertuples(index=False):
        a=pd.Timestamp(e.start_utc)
        b=pd.Timestamp(e.next_sufficient_utc) if isinstance(e.next_sufficient_utc,str) else last
        if b<first or a>last:
            continue
        for ax in axes:
            ax.axvspan(max(a,first),min(b,last),color=COLORS["shade"],alpha=.6,linewidth=0,zorder=0)


def savefig(fig, name):
    plt.rcParams["svg.hashsalt"]="stusds-shortage-comparison-20261119"
    for suffix in ("png","svg"):
        fig.savefig(FIG/f"{name}.{suffix}",dpi=170,bbox_inches="tight",
                    metadata={"Date":None} if suffix=="svg" else {})
    plt.close(fig)


def plot(grid,episodes):
    FIG.mkdir(parents=True,exist_ok=True)
    t=grid.time
    fig,axes=plt.subplots(3,1,figsize=(11.6,8.1),sharex=True)
    fig.subplots_adjust(left=.12,right=.985,bottom=.12,top=.84,hspace=.45)
    fig.text(.075,.96,"A year of on-chain liquidity during stUSDS shortages",fontsize=18,weight="bold")
    fig.text(.075,.91,"Shaded periods mark every continuous end-of-block spell below 100,000 USDS of vault withdrawal capacity.",fontsize=10,color="#425267")
    axes_style(axes);shade(axes,episodes,t.iloc[0],t.iloc[-1])
    axes[0].plot(t,grid.capacity_usds/1e6,color=COLORS["vault"],lw=.9)
    axes[0].set_title("USDS available for direct stUSDS redemption",loc="left",fontsize=11)
    axes[0].set_ylabel("USDS millions")
    axes[1].plot(t,grid.main_counterasset_reserve_usds/1e6,color=COLORS["stusds"],lw=.95)
    axes[1].set_title("USDS held on the bid side of the main Curve stUSDS pool",loc="left",fontsize=11)
    axes[1].set_ylabel("USDS millions")
    axes[2].plot(t,grid.v2_usds_20pct/1000,color=COLORS["v2"],lw=1.05,label="SKY → USDS, V2")
    axes[2].plot(t,grid.v3_onward_usdc_20pct/1000,color=COLORS["v3"],lw=.95,label="SKY → WETH → USDC, V3")
    axes[2].set_title("Proceeds from selling SKY down to a 20% marginal price decline in each first pool",loc="left",fontsize=11)
    axes[2].set_ylabel("Stablecoin thousands")
    axes[2].legend(loc="upper left",ncol=2,fontsize=8,frameon=True,framealpha=.9)
    for ax in axes: ax.set_ylim(bottom=0)
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    axes[-1].set_xlim(t.iloc[0],t.iloc[-1])
    fig.text(.075,.027,"Hourly Ethereum quotes include swap fees and exclude gas. Curve observations begin at pool deployment. Each SKY route is quoted independently.",fontsize=8.8,color="#425267")
    savefig(fig,"annual")

    recent = grid[grid.time>=t.iloc[-1]-pd.Timedelta(days=14)]
    t=recent.time
    fig,axes=plt.subplots(3,1,figsize=(11.6,8.1),sharex=True)
    fig.subplots_adjust(left=.12,right=.985,bottom=.13,top=.84,hspace=.46)
    fig.text(.075,.96,"The November stUSDS exit narrowed as Curve’s USDS reserve fell",fontsize=17,weight="bold")
    fig.text(.075,.91,"5–19 November 2026  ·  Hourly Ethereum states  ·  Shading marks primary withdrawal capacity below 100,000 USDS.",fontsize=10,color="#425267")
    axes_style(axes);shade(axes,episodes,t.iloc[0],t.iloc[-1])
    axes[0].plot(t,recent.capacity_usds/1e6,color=COLORS["vault"],lw=1.3,label="Vault withdrawal capacity")
    axes[0].plot(t,recent.main_counterasset_reserve_usds/1e6,color=COLORS["stusds"],lw=1.5,label="Main Curve USDS reserve")
    axes[0].set_ylabel("USDS millions");axes[0].set_ylim(bottom=0)
    axes[0].set_title("Direct redemptions and secondary-market cash",loc="left",fontsize=11)
    axes[0].legend(loc="upper right",fontsize=8,ncol=2,frameon=False)
    for n,color,text in ((10_000,"#497a87","10k NAV"),(100_000,"#904b2e","100k NAV")):
        axes[1].plot(t,recent[f"main_{n}_recovery_pct"],color=color,lw=1.5,label=text)
    axes[1].axhline(99,color="#625d58",lw=.9,ls="--",label="99% of NAV")
    axes[1].set_ylabel("% of NAV received")
    axes[1].set_title("Proceeds from a main Curve stUSDS sale",loc="left",fontsize=11)
    axes[1].legend(loc="lower left",ncol=3,fontsize=8,frameon=False)
    axes[2].plot(t,recent.main_1000000_usds_out/1000,color="#983e56",lw=1.45)
    axes[2].set_ylabel("USDS thousands");axes[2].set_ylim(0,1030)
    axes[2].set_title("Proceeds from a main Curve sale of 1 million USDS of stUSDS NAV",loc="left",fontsize=11)
    axes[-1].xaxis.set_major_locator(mdates.DayLocator(interval=2))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    axes[-1].set_xlim(t.iloc[0],t.iloc[-1])
    fig.text(.075,.031,"Each trade size is an independent fee-inclusive quote before gas. The chart ends at block 26,446,481 on 19 November, 03:37 UTC.",fontsize=8.8,color="#425267")
    savefig(fig,"november")


if __name__ == "__main__":
    frame,events,current = load()
    stats(frame,events,current)
    validate(current)
    plot(frame,events)
