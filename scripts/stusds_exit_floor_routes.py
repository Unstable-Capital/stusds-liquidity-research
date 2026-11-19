"""Capture and replay Ethereum stUSDS sales relative to an absolute Sky NAV floor."""
import csv
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts import router_execution_audit as probe

DATA = ROOT / "data/live/stusds-exit-floor-2026-11-19"
OUT = DATA / "routers"
WAD = 10**18
D = Decimal
SIZES = ["0.1", "1", "2", "2.75", "2.80", "2.84", "2.85", "2.86", "2.90", "3", "5", "10",
         "100", "1000", "10000", "50000", "100000", "175000", "500000", "1000000"]
USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"


def capture(provider, units, symbol):
    asset = probe.USDC if symbol == "USDC" else USDT
    amount = int(D(units) * WAD)
    name = f"{provider}_{symbol}_{units.replace('.', 'p')}"
    path = OUT / "quotes" / (name + ".json")
    if path.exists():
        return name, json.loads(path.read_text())
    if provider == "kyber":
        url = "https://aggregator-api.kyberswap.com/ethereum/api/v1/routes"
        params = dict(tokenIn=probe.STUSDS, tokenOut=asset, amountIn=str(amount))
    else:
        url = "https://api.paraswap.io/prices"
        params = dict(srcToken=probe.STUSDS, destToken=asset, srcDecimals=18, destDecimals=6,
                      amount=str(amount), side="SELL", network=1, version="6.2",
                      userAddress=probe.PARA_WALLET, txOrigin=probe.PARA_ORIGIN)
    started = probe.now()
    for attempt in range(3):
        response = requests.get(url, params=params, timeout=22)
        if response.status_code != 429 or attempt == 2:
            break
        time.sleep(3 * (attempt + 1))
    data = dict(provider=provider, symbol=symbol, shares=units, amount_raw=str(amount),
                url=url, params=params, started_utc=started, received_utc=probe.now(),
                http_status=response.status_code, response=response.json())
    probe.save(path, data)
    return name, data


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    block = json.loads((DATA / "snapshot.json").read_text())["block"]
    rpc = ResearchRpc()
    assert rpc.verify_chain() == 1
    sizes = [(p, n, "USDC") for n in SIZES for p in ("kyber", "velora")]
    sizes += [(p, n, "USDT") for n in ("1", "1000", "10000", "100000") for p in ("kyber", "velora")]
    with ThreadPoolExecutor(max_workers=2) as workers:
        observations = list(workers.map(lambda args: capture(*args), sizes))
    probe.OUT = OUT / "execution"
    rows = []
    for name, quote in observations:
        provider, units, symbol = quote["provider"], quote["shares"], quote["symbol"]
        amount = int(quote["amount_raw"])
        nav_raw = rpc.call(probe.STUSDS, "previewRedeem(uint256)", [amount], block=block)
        # Both output tokens use six decimals. Upward rounding is required for an enforceable USD-par floor.
        minimum = (99 * nav_raw + 100 * 10**12 - 1) // (100 * 10**12)
        body = quote["response"]
        if provider == "kyber":
            route = body.get("data", {}).get("routeSummary", {})
            result = route.get("amountOut")
        else:
            route = body.get("priceRoute", {})
            result = route.get("destAmountAfterFee", route.get("destAmount"))
        accepted = quote["http_status"] == 200 and bool(result)
        sim = None
        if accepted and symbol == "USDC" and (units in {"1", "3", "10000", "100000", "175000"} or int(result) >= minimum):
            sim_path = probe.OUT / (name + "_simulation.json")
            if sim_path.is_file():
                sim = json.loads(sim_path.read_text())
            else:
                _, meta = probe.build(provider, body, name, 50)
                if meta:
                    sim = probe.simulate(meta, name, block)
        fill = (sim or {}).get("decoded") or {}
        if fill.get("router_success"):
            assert fill["input_consumed"] == amount
        received = fill.get("output_received") if fill.get("router_success") else None
        raw = received if received is not None else int(result) if accepted else None
        nav = D(nav_raw) / WAD
        rows.append(dict(provider=provider, token_out=symbol, stusds_shares=units, nav_usds=str(nav),
                         min_output_at_par_raw=minimum, quoted_output_raw=result, accepted=accepted,
                         actual_output_raw=received, router_pass=fill.get("router_success"),
                         discount_percent_at_token_par=str(100 * (1 - D(raw) / 10**6 / nav)) if raw else None,
                         clears_99pct_nav_at_par=raw >= minimum if raw is not None else None,
                         received_utc=quote["received_utc"], artifact=f"quotes/{name}.json"))
    with (OUT / "router_summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print("Captured", len(rows), "comparisons at block", block)


if __name__ == "__main__":
    main()
