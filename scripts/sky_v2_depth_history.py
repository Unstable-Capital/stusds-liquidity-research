"""Rebuild a year of hourly SKY/USDS depth at five marginal price floors."""
import argparse
import csv
import gzip
import io
import json
import math
import sys
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from eth_abi import decode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.sky_depth import POOL, SKY, USDS, FACTORY, v2_out

DEST = ROOT / "data/history/sky-depth-2026-11-19/v2"
FIG = ROOT / "figures/sky-depth-history-2026-11-19"
ANCHOR = ROOT / "data/live/stusds-exit-floor-2026-11-19/snapshot.json"
ROUTER = "0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D"
BANDS = (1, 2, 5, 10, 20)
WAD = 10**18
getcontext().prec = 70


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def json_file(name):
    return json.loads(name.read_text())


def save(name, obj):
    name.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")


def proceeds_at_floor(sky, usds, pct):
    # F'(q) / (Y/X) = 997000 X^2 / (1000 X + 997 q)^2.
    bound = 100 * 997_000 * sky**2
    root = math.isqrt(bound // (100 - pct))
    qty = (root - 1000 * sky) // 997
    assert (100-pct) * (1000*sky + 997*qty)**2 <= bound < (100-pct) * (1000*sky + 997*(qty+1))**2
    return qty, v2_out(qty, sky, usds)


def read_grid(online):
    source = json_file(ROOT / "data/raw/sky_depth_v2_1y.json")
    with (ROOT / "data/blocks_1y.csv").open() as stream:
        grid = list(csv.DictReader(stream))
    assert source["pool"].lower() == POOL and len(grid) == len(source["results"])
    assert [x.lower() for x in source["identity"]] == [x.lower() for x in (SKY, USDS, FACTORY)]
    samples = {}
    for b, packed in zip(grid, source["results"]):
        target = int(b["target_timestamp"])
        samples[target] = dict(target=target, block=int(b["block"]), timestamp=int(b["timestamp"]),
                               hash=b["block_hash"], reserves=packed)
    last = max(samples)
    observed = int(datetime.fromisoformat(json_file(ANCHOR)["utc"]).timestamp())
    end = last + ((observed - last) // 3600) * 3600
    extend_path = DEST / "additional_hourly_blocks.json"
    if not extend_path.is_file():
        if not online:
            raise FileNotFoundError("Use --archive to collect the additional mainnet blocks.")
        rpc = ResearchRpc()
        assert rpc.verify_chain() == 1
        ext = []
        for target in range(last + 3600, end + 1, 3600):
            block = rpc.block_at(target)
            header = rpc.req("eth_getBlockByNumber", [hex(block), False])
            packed = rpc.req("eth_call", [{"to": POOL, "data": calldata("getReserves()")}, hex(block)])
            assert int(header["timestamp"], 16) <= target < rpc.timestamp(block+1)
            ext.append(dict(target=target, block=block, hash=header["hash"],
                            timestamp=int(header["timestamp"], 16), reserves=packed))
        save(extend_path, ext)
    for item in json_file(extend_path):
        samples[item["target"]] = item
    series = [samples[t] for t in range(end - 365 * 86400, end + 1, 3600)]
    assert len(series) == 8761 and all(r["timestamp"] <= r["target"] for r in series)
    return series


def validate_router(samples, online):
    path = DEST / "router_controls.json"
    if not path.exists():
        if not online:
            raise FileNotFoundError("Use --archive once for numbered-block router controls.")
        rpc = ResearchRpc()
        assert rpc.verify_chain() == 1
        controls = []
        for sample in (samples[0], samples[len(samples)//2], samples[-1]):
            sky, usds, _ = decode(["uint112", "uint112", "uint32"], bytes.fromhex(sample["reserves"][2:]))
            for pct in BANDS:
                q, cash = proceeds_at_floor(sky, usds, pct)
                amounts = rpc.call(ROUTER, "getAmountsOut(uint256,address[])", [q, [SKY, USDS]],
                                   ["uint256[]"], block=sample["block"])
                assert tuple(amounts) == (q, cash)
                controls.append(dict(block=sample["block"], threshold_pct=pct,
                                     sky_input_wei=str(q), returned_usds_wei=str(cash)))
        save(path, dict(router=ROUTER, call="getAmountsOut(uint256,address[])", path=[SKY, USDS], samples=controls))
    records = json_file(path)["samples"]
    assert len(records) == 15
    states = {r["block"]:r for r in samples}
    for record in records:
        r = states[record["block"]]
        sky, usds, _ = decode(["uint112","uint112","uint32"], bytes.fromhex(r["reserves"][2:]))
        assert proceeds_at_floor(sky, usds, record["threshold_pct"]) == (int(record["sky_input_wei"]), int(record["returned_usds_wei"]))


def tokens(raw):
    return str(Decimal(raw) / WAD)


def render(samples):
    by_band = {band: [] for band in BANDS}
    dates = []
    path = DEST / "hourly_bands.csv.gz"
    with path.open("wb") as output, gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0) as zipped, io.TextIOWrapper(zipped, encoding="utf-8", newline="") as stream:
        fields = ["target_utc", "block_utc", "block", "block_hash", "pool_mid_usds_per_sky", "sky_reserve", "usds_reserve"]
        for p in BANDS:
            fields += [f"sky_sold_{p}pct", f"usds_proceeds_{p}pct"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in samples:
            sky, usds, _ = decode(["uint112","uint112","uint32"], bytes.fromhex(r["reserves"][2:]))
            assert sky > 0 and usds > 0
            date = datetime.fromtimestamp(r["timestamp"], timezone.utc)
            dates.append(date)
            row = dict(target_utc=iso(r["target"]), block_utc=date.isoformat(), block=r["block"], block_hash=r["hash"],
                       pool_mid_usds_per_sky=str(Decimal(usds)/sky), sky_reserve=tokens(sky), usds_reserve=tokens(usds))
            for pct in BANDS:
                q, cash = proceeds_at_floor(sky, usds, pct)
                row[f"sky_sold_{pct}pct"] = tokens(q)
                row[f"usds_proceeds_{pct}pct"] = tokens(cash)
                by_band[pct].append(Decimal(cash)/WAD)
            writer.writerow(row)
    summaries = []
    for pct, values in by_band.items():
        ordered = sorted(values)
        med = ordered[len(ordered)//2]
        summaries.append(dict(drop_pct=pct, hours=len(values), first_block=samples[0]["block"], last_block=samples[-1]["block"],
                              min_usds=str(ordered[0]), min_utc=dates[values.index(ordered[0])].isoformat(),
                              median_usds=str(med), max_usds=str(ordered[-1]), max_utc=dates[values.index(ordered[-1])].isoformat(),
                              latest_usds=str(values[-1])))
    with (DEST / "summary.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=summaries[0])
        writer.writeheader()
        writer.writerows(summaries)
    FIG.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 4.7))
    fig.subplots_adjust(left=.095, right=.96, bottom=.2, top=.78)
    fig.text(.067, .95, "Hourly SKY sell depth on Uniswap V2", fontsize=17, weight="bold")
    fig.text(.067, .88, "Ethereum SKY/USDS pool   /   19 November 2025 through 19 November 2026", color="#42556b")
    for (pct, values), color in zip(by_band.items(), ("#8c6993", "#7c928c", "#b67737", "#268678", "#235c88")):
        ax.plot(dates, [float(v)/1000 for v in values], linewidth=.9, color=color, label=f"{pct}%")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", color="#e3e8ed")
    ax.set_ylabel("USDS proceeds, thousands")
    ax.set_xlim(dates[0], dates[-1])
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2, tz=timezone.utc))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y", tz=timezone.utc))
    ax.spines[["top","right"]].set_visible(False)
    ax.legend(ncol=5, title="Maximum marginal price decline", loc="center right",
              bbox_to_anchor=(1, .57), fontsize=8, frameon=False)
    fig.text(.067,.037, "Each hour uses that block's reserves and its own SKY/USDS midpoint. The 0.30% pool fee is included.", fontsize=9, color="#42556b")
    for ext in ("png","svg"):
        fig.savefig(FIG/f"v2_hourly_depth.{ext}", bbox_inches="tight", dpi=165,
                    metadata={"Date": None} if ext == "svg" else {})
    plt.close(fig)
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true", help="Fetch any missing block data through the local archive")
    args = parser.parse_args()
    DEST.mkdir(parents=True, exist_ok=True)
    series = read_grid(args.archive)
    validate_router(series, args.archive)
    print(json.dumps(render(series), indent=2))
