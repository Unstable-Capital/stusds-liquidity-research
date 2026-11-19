"""Plot primary-block stUSDS exit quotes and actual router simulation receipts."""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/live/stusds-exit-floor-2026-11-19/latest_check"
OUT = ROOT / "figures/stusds-exit-floor-2026-11-19"


def main():
    curve = json.loads((DATA / "pools/curve_ladder.json").read_text())
    cap = json.loads((DATA / "pools/curve_capacity.json").read_text())["largest_passing_output_tier_candidate"]
    with (DATA / "router_summary.csv").open() as f:
        fills = [r for r in csv.DictReader(f) if r["execution_success"] == "True"]
    fig, (small, large) = plt.subplots(1, 2, figsize=(10.4, 4.6), gridspec_kw={"width_ratios":[1.18,1]})
    fig.subplots_adjust(left=.085,right=.975,top=.76,bottom=.24,wspace=.27)
    fig.text(.067,.94,"Selling stUSDS with a 1% discount limit",fontsize=18,weight="bold")
    fig.text(.067,.855,"Ethereum block 26,446,686  ·  19 November 2026, 04:18:35 UTC  ·  USDC received before gas",color="#465766",fontsize=10)
    for ax in (small, large):
        ax.axhline(1, ls="--", lw=1.3, color="#ad5144")
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="y", color="#e5e9ec")
        ax.set_axisbelow(True)
        ax.set_ylim(0,4)
    dots = sorted({(float(r["input_stusds"]), float(r["gross_shortfall_percent"])) for r in curve
                   if r["pool"] == cap["pool"] and .08 <= float(r["input_stusds"]) <= 5})
    small.plot(*zip(*dots), color="#247866",marker="o",ms=3.5,lw=1.3,label="Small Curve pool")
    x = float(cap["input_stusds"])
    small.scatter([x],[1],s=45,facecolor="white",edgecolor="#247866",zorder=3)
    small.annotate("2.85-share limit",xy=(x,1),xytext=(1.9,1.75),fontsize=9,color="#195d4f",
                   arrowprops={"arrowstyle":"->","color":"#247866","lw":.9})
    small.set_xlim(0,5)
    small.set_title("Small Curve pool → USDC",loc="left",fontsize=12)
    small.set_ylabel("Discount to Sky NAV (%)")
    small.set_xlabel("stUSDS shares sold")
    for provider, marker, color, offset in (("kyberswap","o","#244e72",-.045),("velora","s","#c18240",.045)):
        f = [r for r in fills if r["provider"] == provider and r["input_shares"] in ("10000","100000")]
        xs = [(0 if r["input_shares"] == "10000" else 1) + offset for r in f]
        large.scatter(xs, [float(r["actual_shortfall_to_nav_percent"]) for r in f], color=color,marker=marker,
                      s=50,label="KyberSwap" if provider == "kyberswap" else "Velora / ParaSwap",zorder=4)
    large.set_xlim(-.47,1.47)
    large.set_xticks([0,1],["10,000 shares","100,000 shares"])
    large.set_title("Router simulations",loc="left",fontsize=12)
    large.text(.50,.79,"1% limit",fontsize=9,color="#953e35")
    large.legend(loc="upper left",frameon=False,fontsize=8,ncol=1,handlelength=1)
    fig.text(.067,.052,"Curve quotes include redemption of the pool’s sUSDS output and PSM conversion. Router points use received token balances.",fontsize=9,color="#465766")
    OUT.mkdir(parents=True,exist_ok=True)
    plt.rcParams["svg.hashsalt"] = "stusds-one-percent-20261119"
    for ext in ("png","svg"):
        fig.savefig(OUT / f"discount_by_size.{ext}",dpi=165,bbox_inches="tight",metadata={"Date":None} if ext=="svg" else {})
    plt.close(fig)


if __name__ == "__main__":
    main()
