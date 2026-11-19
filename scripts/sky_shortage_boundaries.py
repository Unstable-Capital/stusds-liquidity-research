"""Price stUSDS and SKY at the exact block boundaries of every measured withdrawal shortage."""
import argparse
import csv
import gzip
import json
import sys
from decimal import Decimal as D, getcontext
from pathlib import Path

from eth_abi import decode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import sky_v3_history_20261119 as v3
from scripts.sky_shortage_hourly_depth import DEST, V2_POOL, calls, onward, after_fee_limit
from scripts.sky_v2_depth_history import proceeds_at_floor
from scripts.dex_year import MAIN_CREATION
from scripts.stusds_exit_pools_20261119 import ST, MAIN

getcontext().prec = 70
CAP = DEST.parent / "capacity"
WAD = 10**18


def run(online):
    references = []
    first = json.loads((CAP/"hourly_manifest.json").read_text())["first_block"]
    for cutoff in ("zero","lt100k"):
        with (CAP/f"episodes_{cutoff}.csv").open() as f:
            for e in csv.DictReader(f):
                b = int(e["first_block"])
                events = [("start",b),("last_low",int(e["last_block"]))]
                if b>first:
                    events.append(("immediately_before",b-1))
                if e["next_sufficient_block"]:
                    events.append(("first_recovery",int(e["next_sufficient_block"])))
                references.extend((cutoff,e["episode_id"],stage,h) for stage,h in events)
    blocks = sorted({b for _,_,_,b in references})
    requests = []
    for b in blocks:
        requests.extend([v3.spec(b,ST,"convertToShares(uint256)",[100_000*WAD]),
                         v3.spec(b,V2_POOL,"getReserves()",[]),v3.spec(b,v3.POOL,"slot0()",[])])
    stages = calls("boundary_states",requests,online)
    deployed = [b for b in blocks if b >= MAIN_CREATION]
    reserves = dict(zip(deployed,calls("boundary_curve_reserves",
            [v3.spec(b,MAIN,"balances(uint256)",[0]) for b in deployed],online)))
    cash_reqs,states = [],[]
    for i,b in enumerate(blocks):
        shares = int(stages[3*i],16)
        v2 = decode(["uint112","uint112","uint32"],bytes.fromhex(stages[3*i+1][2:]))
        sqrt_mid = int(stages[3*i+2][:66],16)
        states.append(dict(block=b,shares=shares,curve_cash=int(reserves[b],16) if b in reserves else None,
                           v2_sky=v2[0],v2_cash=v2[1]))
        cash_reqs.extend([v3.spec(b,ST,"previewRedeem(uint256)",[shares]),
                          v3.quote_spec(b,10**36,after_fee_limit(sqrt_mid,20))])
    results = calls("boundary_quotes",cash_reqs,online)
    funded = [s for s in states if s["curve_cash"]]
    curve = dict(zip([s["block"] for s in funded],calls("boundary_curve_sales",
              [v3.spec(s["block"],MAIN,"get_dy(int128,int128,uint256)",[1,0,s["shares"]]) for s in funded],online)))
    weth = [v3.decode_quote(results[i*2+1])[0] for i in range(len(blocks))]
    settled = calls("boundary_weth_exit",[onward(b,q) for b,q in zip(blocks,weth)],online)
    details = {}
    for i,(s,raw) in enumerate(zip(states,settled)):
        nav = int(results[2*i],16)
        received = int(curve[s["block"]],16) if s["block"] in curve else None
        assert 0 <= 100_000*WAD-nav <= 3
        v2_input,v2_cash = proceeds_at_floor(s["v2_sky"],s["v2_cash"],20)
        cash = v3.decode_quote(raw)[0]
        details[s["block"]] = dict(block=s["block"], stusds_shares_at_100k_nav=D(s["shares"])/WAD,
                stusds_nav_usds=D(nav)/WAD,curve_pool_deployed=s["block"]>=MAIN_CREATION,
                curve_100k_nav_usds=D(received)/WAD if received is not None else None,
                curve_100k_shortfall_pct=(1-D(received)/nav)*100 if received is not None else None,
                curve_base_reserve_usds=D(s["curve_cash"])/WAD if s["curve_cash"] is not None else None,
                sky_v2_20pct_sky=D(v2_input)/WAD,sky_v2_20pct_usds=D(v2_cash)/WAD,
                sky_v3_20pct_weth=D(weth[i])/WAD,sky_v3_20pct_onward_usdc=D(cash)/10**6)
    rows = [dict(threshold=cut,episode_id=e,stage=stage,**details[b]) for cut,e,stage,b in references]
    path = DEST/"episode_boundary_quotes.csv"
    with path.open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    with gzip.open(DEST/"hourly_collateral_depth.csv.gz","rt") as f:
        controls = {int(r["block"]):r for r in csv.DictReader(f) if int(r["block"]) in details}
    for b,r in controls.items():
        assert D(r["v2_usds_20pct"]) == details[b]["sky_v2_20pct_usds"]
        assert D(r["v3_onward_usdc_20pct"]) == details[b]["sky_v3_20pct_onward_usdc"]
    summary = {"episode_rows":len(rows),"unique_blocks":len(blocks),"matched_hourly_controls":len(controls),
               "valuation":"100,000 USDS of nominal stUSDS NAV. Shares rounded down. Each input's exact previewRedeem is verified.",
               "sky_floor":"20% below each first-hop pool's local midpoint. V3 proceeds include onward WETH to USDC fee and price impact."}
    for key in ("zero","lt100k"):
        pairs = {}
        for r in rows:
            if r["threshold"] == key:
                pairs.setdefault(r["episode_id"],{})[r["stage"]] = r
        comparative = [v for v in pairs.values() if "immediately_before" in v]
        completed = [v for v in pairs.values() if "first_recovery" in v]
        def unchanged(groups,a,b,metric):
            return sum(v[a][metric] is not None and v[a][metric] == v[b][metric] for v in groups)
        key_stats = dict(episodes=len(pairs), starts_with_prior_block=len(comparative), completed=len(completed))
        for n in ("curve_base_reserve_usds","sky_v2_20pct_usds","sky_v3_20pct_onward_usdc"):
            key_stats[n+"_unchanged_at_start"] = unchanged(comparative,"immediately_before","start",n)
            key_stats[n+"_unchanged_at_recovery"] = unchanged(completed,"last_low","first_recovery",n)
        # A basis point of NAV on a 100,000-USDS position is 10 USDS.
        curve_starts = [v for v in comparative if v["start"]["curve_100k_shortfall_pct"] is not None and
                         v["immediately_before"]["curve_100k_shortfall_pct"] is not None]
        key_stats["curve_starts_with_both_prices"] = len(curve_starts)
        key_stats["curve_recoveries_with_both_prices"] = sum(v["last_low"]["curve_100k_shortfall_pct"] is not None and
                          v["first_recovery"]["curve_100k_shortfall_pct"] is not None for v in completed)
        key_stats["curve_100k_change_under_one_bp_at_start"] = sum(abs(v["start"]["curve_100k_shortfall_pct"]-
                            v["immediately_before"]["curve_100k_shortfall_pct"]) < D(".01") for v in curve_starts)
        summary[key] = key_stats
    (DEST/"episode_boundary_summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--collect",action="store_true")
    run(p.parse_args().collect)
