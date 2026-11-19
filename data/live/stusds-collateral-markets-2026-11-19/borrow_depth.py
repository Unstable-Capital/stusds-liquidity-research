"""Chart hypothetical new loans using each market's deployed rate model at the snapshot."""
import csv
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from eth_abi import decode

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts import morpho_collect as mc

snapshot = json.loads((OUT / "snapshot.json").read_text())
markets = json.loads((OUT / "morpho/verified_blue_markets.json").read_text())
base = json.loads((OUT / "morpho/current_virtual_accrual.json").read_text())
raw = bytes.fromhex(base["raw"]["aggregate3_return"][2:])
decoded = decode(["(bool,bytes)[]"], raw)[0]
rpc = ResearchRpc()
rpc.verify_chain()
assert rpc.req("eth_getBlockByNumber", [hex(snapshot["block"]), False])["hash"] == snapshot["block_hash"]
probes = json.loads((OUT / "morpho/blue_borrow_simulations.json").read_text())
rows = []
evidence = {}
crossing = {}
for i, (m, r) in enumerate(zip(markets, base["rows"])):
    symbol = m["loanAsset"]["symbol"]
    if symbol not in {"USDS", "USDT"}:
        continue
    assert m["marketId"] == r["market_id"]
    state = decode(["uint128"]*6, decoded[2+i*5+2][1])
    supply, _, debt, shares, _, _ = state
    cash = supply - debt
    unit = 10**m["loanAsset"]["decimals"]
    cent = unit//100
    target = r["rate_at_target_per_second_wad"]
    st_apy = r["stusds_supply_apy"]
    # Largest whole-cent draw below or equal to Sky's instantaneous share yield.
    lo, hi = 0, cash//cent
    while lo < hi:
        mid = (lo+hi+1)//2
        rate = mc.instantaneous_rate(target, supply, debt+mid*cent)
        if mc.annual_rates(rate)[1] <= st_apy:
            lo = mid
        else:
            hi = mid-1
    sizes = {0, 10_000*unit, cash, *range(0, cash, 2_000*unit)}
    if lo < cash//cent:
        crossing[symbol] = lo/100
        sizes.update([lo*cent, (lo+1)*cent])
    sizes = sorted(sizes)
    calls = [mc.mc_call(mc.MORPHO, "accrueInterest("+mc.PARAM_TYPE+")", [mc.PARAM_TYPE], [m["params"]])]
    for size in sizes:
        after = list(state)
        after[2] += size
        after[3] += (size*(shares+10**6) + debt)//(debt+1)  # Morpho toSharesUp
        calls.append(mc.mc_call(m["params"][3], "borrowRateView("+mc.PARAM_TYPE+","+mc.MARKET_TYPE+")",
                                [mc.PARAM_TYPE, mc.MARKET_TYPE], [m["params"], after]))
    values, archive = mc.multicall(rpc, calls, snapshot["block"])
    evidence[symbol] = {"market_id": m["marketId"], "borrow_raw": [str(x) for x in sizes],
                        "block": snapshot["block"], "aggregate3_return": archive}
    for size, (_, value) in zip(sizes, values[1:]):
        actual = decode(["uint256"], value)[0]
        assert actual == mc.instantaneous_rate(target, supply, debt+size)
        apy = mc.annual_rates(actual)[1]
        if size in (10_000*unit, cash):
            simulated = next(p for p in probes if p["market_id"] == m["marketId"] and int(p["borrow_raw"]) == size)
            assert simulated["success"] and simulated["new_instantaneous_borrow_apy"] == apy
        rows.append({"loan_token": symbol, "additional_borrow": size/unit, "additional_borrow_raw": str(size),
                     "borrow_rate_per_second_wad": actual, "borrow_apy": apy, "stusds_apy": st_apy})
with (OUT / "borrow_depth.csv").open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
(OUT / "borrow_depth_checks.json").write_text(json.dumps({"block_hash": snapshot["block_hash"],
    "largest_whole_cent_draw_before_apy_crossing": crossing, "onchain": evidence}, indent=2)+"\n")
fig, ax = plt.subplots(figsize=(8.8, 4.5), layout="constrained")
for symbol, color in [("USDS", "#2369a5"), ("USDT", "#00806f")]:
    subset = [r for r in rows if r["loan_token"] == symbol]
    xs = [r["additional_borrow"]/1000 for r in subset]
    ys = [100*r["borrow_apy"] for r in subset]
    ax.plot(xs, ys, color=color, linewidth=2.6, label=f"{symbol} borrowing rate")
    ax.scatter(xs[-1], ys[-1], color=color, s=38)
    offset = (-6, 9) if symbol == "USDS" else (8, 0)
    ax.annotate(f"{xs[-1]:.1f}k available", (xs[-1], ys[-1]), xytext=offset,
                ha="right" if symbol == "USDS" else "left", textcoords="offset points", color=color, fontsize=9)
ax.axhline(100*st_apy, color="#8f531a", linestyle="--", linewidth=1.6, label=f"stUSDS yield ({100*st_apy:.2f}%)")
ax.set(xlim=(0, 96), ylim=(0, 25.5), xlabel="Additional borrowing (thousand loan-token units)",
       ylabel="Instantaneous APY (%)")
ax.set_title("Cost of borrowing against stUSDS on Ethereum", loc="left", fontweight="bold")
ax.grid(axis="y", color="#e4e7eb")
ax.spines[["top","right"]].set_visible(False)
ax.legend(loc="upper left", ncol=2, frameon=False, fontsize=9)
ax.text(1, 0.015, "Morpho Blue · 19 Nov 2026, 06:37 UTC", transform=ax.transAxes,
        ha="right", va="bottom", fontsize=8, color="#5c6771")
fig.savefig(ROOT/"figures/stusds_borrow_depth_2026-11-19.png", dpi=165, bbox_inches="tight")
print(crossing, len(rows), "on-chain curve points verified")
