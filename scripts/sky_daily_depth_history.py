"""Match three SKY/USDT spot books to the Ethereum SKY/USDS V2 pool at midnight UTC."""
import argparse
import csv
import gzip
import json
import math
import statistics
import sys
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D, getcontext
from itertools import accumulate
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.sky_depth import POOL, v2_out
from scripts.sky_spot_archive_depth import bands, write_csv

getcontext().prec = 65
DATA = ROOT / "data/history/sky-depth-2026-11-19"
DEST = DATA / "matched"
FIG = ROOT / "figures/sky-depth-history-2026-11-19"
BANDS = (1, 2, 5, 10, 20)
FEEDS = {"USDS":"0xff30586cd0f29ed462364c7e81375fc0c71219b1",
         "USDT":"0x3e7d1eab13ad0104d2750b8863b489d65364e32d"}
WAD = 10**18


def midnight_chain():
    path = DEST / "midnight_chain.json"
    if path.exists():
        return
    rpc = ResearchRpc()
    assert rpc.verify_chain() == 1
    rows = {}
    for i in range(366):
        target = datetime(2025,11,19,tzinfo=timezone.utc) + timedelta(days=i)
        target_ts = int(target.timestamp())
        b = rpc.block_at(target_ts)
        head = rpc.req("eth_getBlockByNumber", [hex(b), False])
        ts = int(head["timestamp"], 16)
        assert ts <= target_ts < rpc.timestamp(b+1)
        specs = [(POOL,"getReserves()",[],["uint112","uint112","uint32"])]
        for addr in FEEDS.values():
            specs += [(addr,"latestRoundData()",[],["uint80","int256","uint256","uint256","uint80"]),
                      (addr,"decimals()",[],["uint8"])]
        reserves, usds, d_usds, usdt, d_usdt = rpc.call_many(specs, block=b)
        rows[str(target.date())] = dict(block=b, block_hash=head["hash"], block_timestamp=ts, target_timestamp=target_ts,
                                        reserves=reserves, USDS=usds, USDS_decimals=d_usds, USDT=usdt, USDT_decimals=d_usdt)
    assert len(rows) == 366
    path.write_text(json.dumps(dict(pool=POOL, feeds=FEEDS, days=rows),indent=2)+"\n")


def desk_books():
    source = DATA / "spot-archives/midnight_books.jsonl.gz"
    groups = {}
    with gzip.open(source,"rt") as f:
        for line in f:
            r = json.loads(line)
            if r["status"] == "observed":
                groups.setdefault(r["requested_utc"],{})[r["venue"]] = r
    for path in sorted((DATA / "okx/snapshots").glob("*.json")):
        j = json.loads(path.read_text())
        if j["action"] != "snapshot" or j["instId"] != "SKY-USDT":
            raise ValueError(f"Unexpected OKX instrument in {path.name}")
        stamp = datetime.fromtimestamp(int(j["ts"])/1000,timezone.utc)
        assert str(stamp.date()) == path.stem
        groups.setdefault(path.stem,{})["okx"] = dict(timestamp=stamp.isoformat(),bids=[level[:2] for level in j["bids"]],
                                                       asks=[level[:2] for level in j["asks"]])
    return groups


def pool_at_usd_floor(sky, usds, usd_per_usds, floor_usd):
    # Both reserves are in 18-decimal token wei. Solve F'(q)*FX >= common USD floor with integer rounding.
    fx_num, fx_den = usd_per_usds.as_integer_ratio()
    floor_num, floor_den = floor_usd.as_integer_ratio()
    target = 997_000 * sky * usds * fx_num * floor_den
    divisor = fx_den * floor_num
    q = max(0, (math.isqrt(target // divisor) - 1000*sky) // 997)
    if q:
        assert divisor*(1000*sky+997*q)**2 <= target < divisor*(1000*sky+997*(q+1))**2
    return q, v2_out(q, sky, usds)


def archive_table():
    states = json.loads((DEST/"midnight_chain.json").read_text())["days"]
    groups = desk_books()
    detail, coverage = [], []
    for day,s in sorted(states.items()):
        books = groups.get(day,{})
        note = dict(day_utc=day, venues_available=",".join(sorted(books)), block=s["block"], included=False,
                    max_distance_to_midnight_s=None, usds_feed_age_s=None, usdt_feed_age_s=None, reason="")
        spots = {}
        for sym in ("USDS","USDT"):
            rnd = s.get(sym)
            if rnd and rnd[1]>0 and 0<rnd[3]<=s["block_timestamp"] and rnd[4]>=rnd[0]:
                spots[sym] = D(rnd[1])/(10**s[sym+"_decimals"])
                note[sym.lower()+"_feed_age_s"] = s["block_timestamp"]-rnd[3]
        if set(books) != {"gate","bybit","okx"}:
            note["reason"] = "Missing CEX book"
        elif not all(0 < b for b in [s["reserves"][0],s["reserves"][1]]) or len(spots) != 2:
            note["reason"] = "Missing pool or valid stablecoin feed"
        else:
            times = [datetime.fromisoformat(v["timestamp"]).timestamp() for v in books.values()]
            lag = max(abs(t-s["target_timestamp"]) for t in times + [s["block_timestamp"]])
            note["max_distance_to_midnight_s"] = round(lag,3)
            if lag > 60:
                note["reason"] = "Outside the 60-second UTC-midnight window"
        if note["reason"]:
            coverage.append(note)
            continue
        note["included"] = True
        coverage.append(note)
        for b in books.values():
            b["bids"] = sorted(b["bids"], key=lambda pair:D(pair[0]),reverse=True)
            b["asks"] = sorted(b["asks"], key=lambda pair:D(pair[0]))
            assert D(b["bids"][0][0]) < D(b["asks"][0][0])
        mids = [(D(b["bids"][0][0])+D(b["asks"][0][0]))/2 for b in books.values()]
        common_usdt = statistics.median(mids)
        common_usd = spots["USDT"] * common_usdt
        sectors = {name:bands(b,common_usdt) for name,b in books.items()}
        for pct in BANDS:
            floor = common_usd*(100-pct)/100
            pq, pc = pool_at_usd_floor(*s["reserves"][:2], spots["USDS"], floor)
            q = sum(v[pct][0] for v in sectors.values())
            cash = sum(v[pct][1] for v in sectors.values())
            detail.append(dict(date_utc=day, drop_pct=pct, eth_block=s["block"], common_mid_usdt=common_usdt,
                               usdt_usd=spots["USDT"],usds_usd=spots["USDS"],floor_usd=floor,
                               gate_usdt=sectors["gate"][pct][1], bybit_usdt=sectors["bybit"][pct][1], okx_usdt=sectors["okx"][pct][1],
                               cex_sky=q, cex_proceeds_usdt=cash, cex_proceeds_usd=cash*spots["USDT"],
                               cex_books_reaching_floor=sum(v[pct][2] for v in sectors.values()),
                               v2_sky=D(pq)/WAD, v2_proceeds_usds=D(pc)/WAD, v2_proceeds_usd=D(pc)/WAD*spots["USDS"],
                               combined_sky=q + D(pq)/WAD, combined_proceeds_usd=cash*spots["USDT"] + D(pc)/WAD*spots["USDS"]))
    assert detail
    write_csv(DEST/"coverage.csv",coverage)
    write_csv(DEST/"daily.csv",detail)
    stats = []
    for pct in BANDS:
        rows = [r for r in detail if r["drop_pct"]==pct]
        sums = [r["combined_proceeds_usd"] for r in rows]
        stats.append(dict(drop_pct=pct, matched_days=len(rows), first_utc=rows[0]["date_utc"], last_utc=rows[-1]["date_utc"],
                          min_combined_usd=min(sums), min_day=rows[sums.index(min(sums))]["date_utc"],
                          median_combined_usd=statistics.median(sums), max_combined_usd=max(sums),
                          max_day=rows[sums.index(max(sums))]["date_utc"], last_combined_usd=sums[-1],
                          median_cex_usd=statistics.median(r["cex_proceeds_usd"] for r in rows),
                          median_v2_usd=statistics.median(r["v2_proceeds_usd"] for r in rows),
                          median_combined_sky=statistics.median(r["combined_sky"] for r in rows),
                          days_with_all_three_cex_books_reaching_floor=sum(r["cex_books_reaching_floor"]==3 for r in rows)))
    write_csv(DEST/"summary.csv",stats)
    return detail


def plot(rows):
    fig, axes = plt.subplots(2,1,figsize=(10.3,7.1),sharex=True)
    fig.subplots_adjust(left=.105,right=.96,top=.84,bottom=.15,hspace=.38)
    fig.text(.065,.965,"SKY cash bids at midnight UTC",fontsize=18,weight="bold")
    fig.text(.065,.911,"Gate, Bybit and OKX spot books plus the Ethereum Uniswap V2 SKY/USDS pool",color="#42556b")
    start = date(2025,11,19)
    days = [start+timedelta(days=i) for i in range(366)]
    lookup={(r["date_utc"],r["drop_pct"]):r for r in rows}
    for ax, pct in zip(axes,(2,20)):
        def values(column):
            return [float(lookup[(str(d),pct)][column])/1e6 if (str(d),pct) in lookup else float("nan") for d in days]
        ax.plot(days,values("combined_proceeds_usd"),color="#244e72",lw=1.15,label="All four venues")
        ax.plot(days,values("cex_proceeds_usd"),color="#ce8448",lw=.9,label="Three spot exchanges")
        ax.plot(days,values("v2_proceeds_usd"),color="#39866e",lw=1.1,label="Uniswap V2")
        ax.set_title(f"Cash proceeds down to the {pct}% price floor",loc="left",fontsize=11,pad=5)
        ax.set_ylabel("USD millions")
        ax.set_ylim(bottom=0)
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="y",color="#e5e8ea")
    axes[0].legend(loc="upper right",ncol=3,fontsize=8,frameon=False)
    axes[1].xaxis.set_major_locator(mdates.MonthLocator(interval=2,tz=timezone.utc))
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y",tz=timezone.utc))
    axes[1].set_xlim(days[0],days[-1])
    widest = [r for r in rows if r["drop_pct"] == 20]
    truncated = sum(r["cex_books_reaching_floor"] < 3 for r in widest)
    fig.text(.065,.035,"Gaps mark dates without a matched observation. All included sources are within 60 seconds of midnight.\n"
             f"At 20%, a book ended above the floor on {truncated} of {len(widest)} dates. Those observed totals are lower bounds.",
             color="#42556b",fontsize=9)
    FIG.mkdir(parents=True,exist_ok=True)
    plt.rcParams["svg.hashsalt"]="sky-daily-20261119"
    for ext in ("png","svg"):
        fig.savefig(FIG/f"matched_daily_depth.{ext}",bbox_inches="tight",dpi=165,metadata={"Date":None} if ext=="svg" else {})
    plt.close(fig)


def validate(rows):
    states = json.loads((DEST / "midnight_chain.json").read_text())["days"]
    books = desk_books()
    indexed = {}
    for row in rows:
        day = row["date_utc"]
        if day not in indexed:
            indexed[day] = {}
            for venue, book in books[day].items():
                bids = sorted(((D(p), D(q)) for p, q in book["bids"]), reverse=True)
                indexed[day][venue] = ([-p for p, _ in bids], list(accumulate((p*q for p, q in bids), initial=D(0))),
                                       list(accumulate((q for _, q in bids), initial=D(0))))
        # Negative bid prices are ascending. Prefix sums independently reproduce a full walk down the bids.
        cutoff = row["floor_usd"] / row["usdt_usd"]
        total_sky, total_usdt, reached = D(0), D(0), 0
        for venue, (prices, cash, quantity) in indexed[day].items():
            count = bisect_right(prices, -cutoff)
            assert cash[count] == row[venue + "_usdt"]
            total_usdt += cash[count]
            total_sky += quantity[count]
            reached += -prices[-1] <= cutoff
        assert (total_sky, reached) == (row["cex_sky"], row["cex_books_reaching_floor"])
        sky, usds = states[day]["reserves"][:2]
        q = int(row["v2_sky"] * WAD)
        after_fee = 997 * q
        raw_cash = usds * after_fee // (1000 * sky + after_fee)
        assert raw_cash == int(row["v2_proceeds_usds"] * WAD)
        assert total_usdt * row["usdt_usd"] + D(raw_cash) / WAD * row["usds_usd"] == row["combined_proceeds_usd"]
    checks = dict(
        dates=len(indexed), bands=len(rows), cex_bid_walks=3*len(rows), pool_swaps=len(rows),
        checks=["CEX terminal price boundaries independently reproduced with binary search and cumulative bid sums",
                "SKY sold, native USDT, USD proceeds and depth-coverage flags reconciled",
                "V2 native output independently reproduced from integer reserves, fee and input",
                "Native proceeds converted using the corresponding archived USD feed values"],
    )
    (DEST / "validation.json").write_text(json.dumps(checks, indent=2) + "\n")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect-chain",action="store_true",help="Read historical midnight reserves and FX through the local archive")
    parser.add_argument("--chain-only",action="store_true")
    args=parser.parse_args()
    DEST.mkdir(parents=True,exist_ok=True)
    if args.collect_chain:
        midnight_chain()
    if not args.chain_only:
        rows = archive_table()
        validate(rows)
        plot(rows)
