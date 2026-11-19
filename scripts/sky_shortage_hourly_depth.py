"""Match historical SKY collateral depth to each hour on the stUSDS shortage grid."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from eth_abi import decode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts import sky_v3_history_20261119 as v3
from scripts.sky_depth import POOL as V2_POOL


DEST = ROOT / "data/history/stusds-shortages-2026-11-19/sky"
V3_DAILY = ROOT / "data/history/sky-depth-2026-11-19/secondary-dex/daily_bands.csv"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
ONWARD_POOL = "0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640"
BANDS = (2, 20)
LOCAL = threading.local()


def archive():
    if not hasattr(LOCAL, "rpc"):
        LOCAL.rpc = ResearchRpc(timeout=120)
    return LOCAL.rpc


def zipped(path, payload):
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(gzip.compress(payload, compresslevel=6, mtime=0))
    tmp.replace(path)


def calls(name, specs, online):
    """Keep ordered requests and raw responses aligned, and detect changed cache inputs."""
    path = DEST / f"{name}.json.gz"
    inputs = [(s["to"].lower(), s["data"], s["block"]) for s in specs]
    digest = hashlib.sha256(json.dumps(inputs, separators=(",", ":")).encode()).hexdigest()
    if path.exists():
        data = json.loads(gzip.decompress(path.read_bytes()))
        assert data["input_sha256"] == digest and len(data["results"]) == len(inputs)
        return data["results"]
    if not online:
        raise FileNotFoundError(f"Missing {path.name}. Use --collect to query the archive.")

    def fetch(chunk):
        rpc = archive()
        reqs = [("eth_call", [{"to":to, "data":cd, "gas":"0xb71b00"}, hex(b)]) for to, cd, b in chunk]
        for _ in range(3):
            out = rpc.batch(reqs)
            if len(out) == len(reqs) and all(r and r != "0x" for r in out):
                return out
        raise RuntimeError(f"Unresolved {name} archive call in block range {chunk[0][2]}–{chunk[-1][2]}")

    chunks = [inputs[i:i+72] for i in range(0, len(inputs), 72)]
    with ThreadPoolExecutor(max_workers=4) as work:
        results = [value for chunk in work.map(fetch, chunks) for value in chunk]
    zipped(path, json.dumps(dict(chain_id=1, input_sha256=digest, requests=inputs, results=results),
                            separators=(",", ":")).encode())
    print(name, len(results), "archived calls", flush=True)
    return results


def after_fee_limit(sqrt_mid, pct):
    n = sqrt_mid**2 * (100-pct) * 1_000_000
    d = 100 * (1_000_000-v3.FEE)
    s = math.isqrt(n // d)
    return s + (s*s*d < n)


def onward(block, raw_weth):
    return v3.spec(block, v3.QUOTER, "quoteExactInputSingle((address,address,uint256,uint24,uint160))",
                   [(v3.WETH, USDC, raw_weth, 500, 0)], ["(address,address,uint256,uint24,uint160)"])


def run(online):
    DEST.mkdir(parents=True, exist_ok=True)
    with gzip.open(v3.GRID, "rt") as f:
        grid = list(csv.DictReader(f))
    assert len(grid) == 8761
    if online:
        rpc = archive()
        assert rpc.verify_chain() == 1
        p = rpc.call(v3.FACTORY, "getPool(address,address,uint24)", [v3.WETH,USDC,500],
                     ["address"], block=int(grid[-1]["block"]))
        assert p.lower() == ONWARD_POOL
    with V3_DAILY.open() as f:
        existing = {(int(r["block"]), int(r["threshold_terminal_drop_percent"])):r for r in csv.DictReader(f)}

    states = []
    for g in grid:
        b = int(g["block"])
        states.extend([v3.spec(b, v3.POOL, "slot0()", []),
                       v3.spec(b, V2_POOL, "totalSupply()", []),
                       v3.spec(b, v3.POOL, "liquidity()", []),
                       v3.spec(b, v3.WETH, "balanceOf(address)", [v3.POOL])])
    state_results = calls("states", states, online)
    keys, limits = [], []
    for i,g in enumerate(grid):
        s = int(state_results[i*4][:66], 16)
        for pct in BANDS:
            limit = after_fee_limit(s, pct)
            keys.append((int(g["block"]), pct, limit))
            limits.append(v3.quote_spec(int(g["block"]), 10**36, limit))
    limiting = [v3.decode_quote(x) for x in calls("v3_price_limits", limits, online)]
    assert all(q and q[0] > 0 and q[1] == key[2] for key,q in zip(keys, limiting))
    cash = [v3.decode_quote(x) for x in calls("weth_to_usdc",
            [onward(b,q[0]) for (b,_,_),q in zip(keys,limiting)], online)]
    assert all(q and q[0] > 0 for q in cash)

    # Independent historical multihop replay on the existing daily grid for both bands.
    path_bytes = bytes.fromhex(v3.SKY[2:] + f"{v3.FEE:06x}" + v3.WETH[2:] + f"{500:06x}" + USDC[2:])
    checks, references = [], []
    for i, ((b,pct,_),q) in enumerate(zip(keys,limiting)):
        ref = existing.get((b,pct))
        if ref:
            assert ref["status"] == "verified" and q[0] == int(ref["weth_output_raw"])
            checks.append(v3.spec(b,v3.QUOTER,"quoteExactInput(bytes,uint256)",[path_bytes, int(ref["sky_input_raw"])]))
            references.append((i,b,pct))
    direct = calls("two_pool_path_controls", checks, online)
    for (i,_,_),raw in zip(references,direct):
        actual,_,_,_ = decode(["uint256","uint160[]","uint32[]","uint256"], bytes.fromhex(raw[2:]))
        assert actual == cash[i][0]
    assert len(references) == 732
    out = []
    for i,g in enumerate(grid):
        row = {k:g[k] for k in ("target_utc","block_utc","block","block_hash","sky_reserve","usds_reserve")}
        row["v2_lp_supply_raw"] = str(int(state_results[i*4+1],16))
        row["v3_active_liquidity_raw"] = str(int(state_results[i*4+2],16))
        row["v3_weth_inventory"] = str(Decimal(int(state_results[i*4+3],16)) / v3.WAD)
        for j,pct in enumerate(BANDS):
            k = i * len(BANDS) + j
            row[f"v2_usds_{pct}pct"] = g[f"usds_proceeds_{pct}pct"]
            row[f"v3_weth_{pct}pct"] = str(Decimal(limiting[k][0]) / v3.WAD)
            row[f"v3_onward_usdc_{pct}pct"] = str(Decimal(cash[k][0]) / 10**6)
            assert Decimal(row[f"v3_weth_{pct}pct"]) <= Decimal(row["v3_weth_inventory"])
        out.append(row)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=out[0])
    writer.writeheader()
    writer.writerows(out)
    zipped(DEST / "hourly_collateral_depth.csv.gz", stream.getvalue().encode())
    summary = dict(hours=len(out), price_limit_quotes=len(keys), onward_usdc_quotes=len(cash),
                   exact_multihop_controls=len(checks), all_controls_match_to_usdc_micro=True,
                   native_assets={"v2":"USDS","v3":"WETH","v3_onward":"USDC"}, bands_pct=list(BANDS),
                   stable_settlement_pool=ONWARD_POOL, fee_onward_ppm=500, first_block=grid[0]["block"],
                   last_block=grid[-1]["block"], block_grid_sha256=hashlib.sha256(v3.GRID.read_bytes()).hexdigest(),
                   marginal_floors="Each SKY pool uses its own starting midpoint. V3 floor is on its SKY/WETH leg; onward USDC output includes the 0.05% fee and actual price impact.",
                   scope="Independent end-of-block routes. Native receipt amounts exclude gas, MEV, other venues, and execution competition.")
    (DEST / "validation.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true")
    run(parser.parse_args().collect)
