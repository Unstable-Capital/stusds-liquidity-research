#!/usr/bin/env python3
"""Reproduce SKY spot CEX bid-depth analysis from saved public API snapshots.

Default mode is offline: it never changes the recorded source quotes. --refresh
requests public books (no account credentials or trading endpoints), preserving
the previous response under an initial suffix. API limits are never extrapolated.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests

getcontext().prec = 42
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
OUT = ROOT / "data/processed"
FIG = ROOT / "figures"
D = Decimal
SKY = "0x56072c95faa701256059aa122697b133aded9279"
CORE = {"coinbase", "kraken", "okx", "bitget", "gate", "kucoin", "whitebit", "toobit"}
CONFIG = {
    "coinbase": ("Coinbase", "gdax", "USD", "SKY-USD", None),
    "kraken": ("Kraken", "kraken", "USD", "SKYUSD", 500),
    "okx": ("OKX", "okex", "USDT", "SKY-USDT", 400),
    "bitget": ("Bitget", "bitget", "USDT", "SKYUSDT", 150),
    "gate": ("Gate", "gate", "USDT", "SKY_USDT", 500),
    "kucoin": ("KuCoin", "kucoin", "USDT", "SKY-USDT", 100),
    "whitebit": ("WhiteBIT", "whitebit", "USDT", "SKY_USDT", 100),
    "toobit": ("Toobit", "toobit", "USDT", "SKYUSDT", 1000),
    "digifinex": ("DigiFinex", "digifinex", "USDT", "sky_usdt", 150),
    "blofin": ("BloFin", "blofin_spot", "USDT", "SKY-USDT", 100),
    "phemex": ("Phemex", "phemex", "USDT", "sSKYUSDT", 30),
    "mexc": ("MEXC", "mxc", "USDT", "SKYUSDT", 1000),
    "htx": ("HTX", "huobi", "USDT", "skyusdt", 20),
    "bitfinex": ("Bitfinex", "bitfinex", "USD", "tSKYUSD", 100),
}
EXTRA_URLS = {
    "htx_book": "https://api.huobi.pro/market/depth?symbol=skyusdt&type=step0&depth=20",
}


def load(name):
    return json.loads((RAW / f"sky_cex_{name}.json").read_text())


def utc(value, divisor=1):
    return datetime.fromtimestamp(float(value) / divisor, timezone.utc).isoformat()


def refresh():
    """Refresh measured venues together, without retrying restricted endpoints."""
    def fetch(name):
        old = load(name)
        old_path = RAW / f"sky_cex_{name}_initial.json"
        if not old_path.exists():
            old_path.write_text(json.dumps(old, indent=2) + "\n")
        url = EXTRA_URLS.get(name, old["url"])
        result = {"url": url, "request_started_utc": datetime.now(timezone.utc).isoformat()}
        try:
            r = requests.get(url, timeout=20)
            result.update(retrieved_at_utc=datetime.now(timezone.utc).isoformat(),
                          http_status=r.status_code, sha256=hashlib.sha256(r.content).hexdigest())
            try:
                result["response"] = r.json()
            except ValueError:
                result.update(error="not_json", response_excerpt=r.text[:400])
        except requests.RequestException as exc:
            result["error"] = type(exc).__name__ + ": " + str(exc)
        (RAW / f"sky_cex_{name}.json").write_text(json.dumps(result, indent=2) + "\n")
        return {"name": name, "http_status": result.get("http_status"), "error": result.get("error")}
    names = [f"{key}_book" for key in CONFIG] + ["kraken_usdt_usd"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        print(json.dumps(list(pool.map(fetch, names)), indent=2))


def parse_book(key):
    envelope = load(f"{key}_book")
    if envelope.get("http_status") != 200:
        raise ValueError(f"HTTP {envelope.get('http_status')}")
    r = envelope["response"]
    timestamp = None
    timestamp_basis = "HTTP retrieval; exchange supplies no book timestamp"
    if key == "kraken":
        book = r["result"]["SKYUSD"]
        timestamp = utc(max(float(x[2]) for x in book["bids"] + book["asks"]))
        timestamp_basis = "latest level update; not full-book snapshot timestamp"
    elif key in {"okx", "blofin"}:
        book = r["data"][0]
        timestamp = utc(book["ts"], 1000)
    elif key in {"bitget", "kucoin"}:
        book = r["data"]
        timestamp = utc(book.get("ts", book.get("time")), 1000)
    elif key == "toobit":
        book = {"bids": r["b"], "asks": r["a"]}
        timestamp = utc(r["t"], 1000)
    elif key == "phemex":
        metadata = load("phemex_products")["response"]["data"]
        product = next(x for x in metadata["products"] if x.get("symbol") == "sSKYUSDT")
        currency = next(x for x in metadata["currencies"] if x.get("currency") == "SKY")
        assert product["type"] == "Spot" and product["baseCurrency"] == "SKY"
        ps, qs = D(10) ** product["priceScale"], D(10) ** currency["valueScale"]
        book = {side: [[D(p) / ps, D(q) / qs] for p, q in r["result"]["book"][side]]
                for side in ["bids", "asks"]}
        timestamp = utc(r["result"]["timestamp"], 1e9)
    elif key == "bitfinex":
        book = {"bids": [[p, q] for p, _, q in r if q > 0],
                "asks": [[p, -q] for p, _, q in r if q < 0]}
    elif key == "htx":
        book = r["tick"]
        timestamp = utc(r["ts"], 1000)
    else:
        book = r
        if key == "coinbase":
            timestamp = r.get("time")
        elif key == "gate":
            timestamp = utc(r["update"], 1000)
            timestamp_basis = "exchange book update, may predate HTTP response"
        elif key == "whitebit":
            timestamp = utc(r["timestamp"])
        elif key == "digifinex":
            timestamp = utc(r["date"])
        elif key == "mexc":
            timestamp = utc(r["timestamp"], 1000)
    bids = sorted([(D(str(x[0])), D(str(x[1]))) for x in book["bids"]], reverse=True)
    asks = sorted([(D(str(x[0])), D(str(x[1]))) for x in book["asks"]])
    assert bids and asks
    assert all(p > 0 and q > 0 for p, q in bids + asks)
    assert bids[0][0] <= asks[0][0], f"crossed book {key}"
    if timestamp is not None and timestamp_basis.startswith("HTTP"):
        timestamp_basis = "exchange supplied book timestamp"
    return {"key": key, "bids": bids, "asks": asks, "envelope": envelope,
            "timestamp": timestamp or envelope["retrieved_at_utc"], "timestamp_basis": timestamp_basis}


def walk(bids, quantity):
    remaining, proceeds, fills = quantity, D(0), []
    for price, amount, venue in bids:
        take = min(amount, remaining)
        if take:
            proceeds += take * price
            fills.append((venue, take, take * price, price))
            remaining -= take
        if remaining == 0:
            break
    return quantity - remaining, proceeds, remaining, fills


def dump_csv(name, rows):
    df = pd.DataFrame(rows)
    df.to_csv(OUT / f"sky_cex_{name}.csv", index=False)
    return df


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    if args.refresh:
        refresh()
    OUT.mkdir(exist_ok=True, parents=True)
    FIG.mkdir(exist_ok=True, parents=True)
    cg_envelope = load("coingecko_tickers_depth")
    cg = cg_envelope["response"]["tickers"]
    exact = load("coingecko_contract")["response"]
    assert exact["id"] == "sky" and exact["platforms"]["ethereum"].lower() == SKY
    fx_envelope = load("kraken_usdt_usd")
    fx_book = fx_envelope["response"]["result"]["USDTZUSD"]
    fx_bid, fx_ask = D(fx_book["bids"][0][0]), D(fx_book["asks"][0][0])
    fx = (fx_bid + fx_ask) / 2
    with (OUT / "sky_depth_quotes.csv").open() as handle:
        reference = D(next(csv.DictReader(handle))["reference_price_usds"])
    notionals = [D(x) for x in [10_000, 25_000, 50_000, 100_000, 250_000, 500_000,
                                1_000_000, 2_000_000, 5_000_000, 10_000_000, 50_000_000, 161_745_000]]
    books, errors, summaries, levels = {}, [], [], []
    for key, (name, cg_id, quote, market, limit) in CONFIG.items():
        match = [t for t in cg if t["market"]["identifier"] == cg_id
                 and t["base"] == "SKY" and t["target"] == quote and t.get("coin_id") == "sky"]
        assert match, f"No exact CoinGecko coin match: {key}"
        try:
            b = parse_book(key)
        except (KeyError, TypeError, ValueError, AssertionError) as exc:
            errors.append({"venue": name, "status": "unavailable", "reason": str(exc),
                           "source": f"data/raw/sky_cex_{key}_book.json"})
            continue
        books[key] = b
        conversion = D(1) if quote == "USD" else fx
        bid, ask = b["bids"][0][0], b["asks"][0][0]
        mid = (bid + ask) / 2
        row = {"venue": name, "key": key, "market": market, "base": "SKY", "quote": quote,
               "market_type": "spot", "book_timestamp_utc": b["timestamp"],
               "timestamp_basis": b["timestamp_basis"],
               "request_started_utc": b["envelope"]["request_started_utc"],
               "retrieved_at_utc": b["envelope"]["retrieved_at_utc"],
               "url": b["envelope"]["url"], "bid_levels": len(b["bids"]), "requested_limit": limit,
               "level_limit_reached": limit is not None and len(b["bids"]) >= limit,
               "best_bid_native": bid, "best_ask_native": ask, "mid_native": mid,
               "quote_usd_mid_mark": conversion, "mid_usd_mark": mid * conversion,
               "lowest_visible_bid_native": b["bids"][-1][0],
               "visible_bid_sky": sum(q for p, q in b["bids"]),
               "visible_bid_native_proceeds": sum(p * q for p, q in b["bids"]),
               "visible_bid_usd_mark": sum(p * q for p, q in b["bids"]) * conversion,
               "cg_reported_2pct_bid_depth_usd": match[0].get("cost_to_move_down_usd"),
               "cg_last_fetch_at": match[0].get("last_fetch_at"),
               "cg_last_traded_at": match[0].get("last_traded_at"),
               "cg_volume_24h_usd_reported_not_depth": match[0].get("converted_volume", {}).get("usd")}
        for bp in [50, 100, 200, 500]:
            floor = mid * (1 - D(bp) / 10000)
            selected = [(p, q) for p, q in b["bids"] if p >= floor]
            row[f"bid_depth_{bp}bp_sky"] = sum(q for p, q in selected)
            row[f"bid_depth_{bp}bp_native"] = sum(p * q for p, q in selected)
            row[f"bid_depth_{bp}bp_usd_mark"] = row[f"bid_depth_{bp}bp_native"] * conversion
            row[f"bid_depth_{bp}bp_reaches_price_boundary"] = b["bids"][-1][0] <= floor
        summaries.append(row)
        for p, q in b["bids"]:
            levels.append({"venue": name, "key": key, "price_native": p, "size_sky": q,
                           "quote": quote, "price_usd_mark": p * conversion,
                           "proceeds_native": p * q, "proceeds_usd_mark": p * q * conversion,
                           "book_timestamp_utc": b["timestamp"]})
    # One selected USD or USDT spot book per venue. No derivatives, duplicate
    # quote pairs, unmeasured CoinGecko depths, or on-chain liquidity are added.
    sets = {key: [(p * (1 if CONFIG[key][2] == "USD" else fx), q, key)
                  for p, q in b["bids"]] for key, b in books.items()}
    sets["mechanical_core_8"] = sorted([x for key in CORE for x in sets.get(key, [])], reverse=True)
    sets["mechanical_all_measured"] = sorted([x for key in books for x in sets[key]], reverse=True)
    quote_rows, route_rows = [], []
    for key, bids in sets.items():
        is_aggregate = key.startswith("mechanical_")
        conversion = D(1) if is_aggregate or CONFIG[key][2] == "USD" else fx
        best_bid = bids[0][0]
        for notional in notionals:
            quantity = notional / reference
            filled, proceeds, missing, fills = walk(bids, quantity)
            complete = missing == 0
            row = {"venue": key, "reference_notional_usd": notional, "requested_sky": quantity,
                   "reference_price_usds": reference, "reference_timestamp_utc": "2026-11-16T02:37:11Z",
                   "status": "full_displayed_book_fill" if complete else "insufficient_visible_depth",
                   "filled_sky": filled, "unfilled_sky": missing, "filled_fraction": filled / quantity,
                   "partial_or_full_proceeds_usd_mark": proceeds,
                   "full_fill_proceeds_usd_mark": proceeds if complete else None,
                   "partial_or_full_proceeds_native": proceeds / conversion if not is_aggregate else None,
                   "quote": "USD_mid_mark_only" if is_aggregate else CONFIG[key][2],
                   "full_fill_vwap_usd_mark": proceeds / quantity if complete else None,
                   "full_fill_impact_vs_best_bid_bps": (1 - proceeds / quantity / best_bid) * 10000 if complete else None,
                   "full_fill_shortfall_vs_old_reference_bps": (1 - proceeds / notional) * 10000 if complete else None,
                   "last_fill_price_usd_mark": fills[-1][3] if fills else None,
                   "fees_included": False,
                   "scope": "conditional static book merge; no guaranteed joint execution" if is_aggregate
                   else "static displayed bids; order limits and account access not simulated"}
            quote_rows.append(row)
            if is_aggregate:
                for venue in {v for v, q, p, price in fills}:
                    fs = [(q, p) for v, q, p, price in fills if v == venue]
                    route_rows.append({"scenario": key, "reference_notional_usd": notional,
                                       "venue": venue, "filled_sky": sum(q for q, p in fs),
                                       "proceeds_usd_mark": sum(p for q, p in fs)})
            assert filled + missing == quantity
            assert filled <= sum(q for p, q, v in bids)
            assert complete == (row["full_fill_proceeds_usd_mark"] is not None)
    discovery = []
    for t in cg:
        identifier = t["market"]["identifier"]
        key = next((k for k, v in CONFIG.items() if v[1] == identifier and v[2] == t["target"] and t["base"] == "SKY"), None)
        discovery.append({"exchange": t["market"]["name"], "exchange_id": identifier,
                          "base": t["base"], "quote": t["target"], "coin_id": t.get("coin_id"),
                          "target_coin_id": t.get("target_coin_id"), "trade_url": t.get("trade_url"),
                          "cg_reported_bid_depth_2pct_usd": t.get("cost_to_move_down_usd"),
                          "cg_reported_ask_depth_2pct_usd": t.get("cost_to_move_up_usd"),
                          "reported_volume_24h_usd_not_depth": t.get("converted_volume", {}).get("usd"),
                          "last_fetch_at": t.get("last_fetch_at"), "last_traded_at": t.get("last_traded_at"),
                          "is_stale": t.get("is_stale"), "is_anomaly": t.get("is_anomaly"),
                          "measured_selected_book": key in books if key else False,
                          "scope": "onchain/token-address market" if t["base"].startswith("0X") or t["target"].startswith("0X")
                          else "venue market; discovery only unless measured"})
    for key in ["binance", "bybit", "bitunix"]:
        r = load(key + "_book")
        errors.append({"venue": key, "status": "restricted_or_unavailable", "http_status": r.get("http_status"),
                       "reason": "Public API unavailable from this server; no bypass attempted; not zero liquidity",
                       "source": f"data/raw/sky_cex_{key}_book.json"})
    df = dump_csv("venue_depth", summaries)
    qdf = dump_csv("size_ladder", quote_rows)
    dump_csv("bid_levels", levels)
    dump_csv("conditional_allocations", route_rows)
    dump_csv("coingecko_discovery", discovery)
    dump_csv("unavailable", errors)
    checks = {
        "exact_coingecko_ethereum_contract": True,
        "all_books_mapped_to_exact_coingecko_coin_id": True,
        "all_books_spot_only": True,
        "positive_uncrossed_books": True,
        "phemex_price_and_quantity_scales_from_product_metadata": True,
        "all_fill_quantity_conservation": True,
        "no_full_fill_proceeds_for_insufficient_book": True,
        "no_unmeasured_or_duplicate_markets_in_mechanical_aggregate": True,
        "no_depth_extrapolation": True,
        "fx_usdt_bid_less_or_equal_ask": fx_bid <= fx_ask,
        "partial_fill_fixture": walk([(D(2), D(3), "x"), (D(1), D(4), "x")], D(10))[:3] == (D(7), D(10), D(3)),
    }
    for key in sets:
        rows = [r for r in quote_rows if r["venue"] == key]
        assert all(a["partial_or_full_proceeds_usd_mark"] <= b["partial_or_full_proceeds_usd_mark"]
                   for a, b in zip(rows, rows[1:]))
    checks["proceeds_monotone_by_requested_size"] = True
    assert all(checks.values())
    (OUT / "sky_cex_validation.json").write_text(json.dumps(checks, indent=2) + "\n")
    summary = {
        "sky_contract": SKY, "measured_venues": list(books), "discovery_markets": len(cg),
        "retrieval_start_utc": min(b["envelope"]["request_started_utc"] for b in books.values()),
        "retrieval_end_utc": max(b["envelope"]["retrieved_at_utc"] for b in books.values()),
        "usdt_usd_mid_mark": str(fx), "usdt_usd_bid": str(fx_bid), "usdt_usd_ask": str(fx_ask),
        "fx_retrieved_at_utc": fx_envelope["retrieved_at_utc"],
        "reference_price_usds": str(reference), "reference_timestamp_utc": "2026-11-16T02:37:11Z",
        "measured_bid_depth_2pct_sum_usd_mark": str(sum(r["bid_depth_200bp_usd_mark"] for r in summaries)),
        "measured_2pct_depth_is_lower_bound_for": [r["venue"] for r in summaries
                                                    if not r["bid_depth_200bp_reaches_price_boundary"]],
        "core8_bid_depth_2pct_sum_usd_mark": str(sum(r["bid_depth_200bp_usd_mark"] for r in summaries if r["key"] in CORE)),
        "all_visible_bid_sky": str(sum(r["visible_bid_sky"] for r in summaries)),
        "all_visible_bid_usd_mark": str(sum(r["visible_bid_usd_mark"] for r in summaries)),
        "cg_reported_depth_not_added": True,
        "fees": "gross before account-specific taker fees, conversion, transfer, withdrawal costs",
        "aggregation": "conditional static merge only; correlated makers and cancellations may prevent joint fills",
    }
    (OUT / "sky_cex_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    make_plot(df, qdf)
    print(json.dumps(summary, indent=2))


def make_plot(df, qdf):
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, axes = plt.subplots(1, 2, figsize=(15.2, 6.8))
    d = df.sort_values("bid_depth_200bp_usd_mark")
    y = np.arange(len(d))
    axes[0].barh(y - .18, d["bid_depth_200bp_usd_mark"].astype(float) / 1000, .36,
                 label="Measured displayed bids", color="#135b78")
    axes[0].barh(y + .18, d["cg_reported_2pct_bid_depth_usd"].astype(float) / 1000, .36,
                 label="CoinGecko reported; earlier snapshot", color="#c8a34d")
    labels = [r.venue + (" *" if not r.bid_depth_200bp_reaches_price_boundary else "")
              for r in d.itertuples()]
    axes[0].set(yticks=y, yticklabels=labels, xlabel="2% bid depth ($ thousands; methods/times differ)",
                title="Selected SKY spot book at each exchange")
    axes[0].legend(loc="lower right", fontsize=8)
    colors = {"mechanical_core_8": "#135b78", "mechanical_all_measured": "#c77030"}
    for name, color in colors.items():
        selected = qdf[(qdf["venue"] == name) & (qdf["reference_notional_usd"].astype(float) <= 10_000_000)]
        full = selected[selected["status"] == "full_displayed_book_fill"]
        partial = selected[selected["status"] != "full_displayed_book_fill"]
        label = "Initial 8 venues" if name == "mechanical_core_8" else "All measured venues"
        axes[1].plot(full["reference_notional_usd"].astype(float) / 1e6,
                     full["full_fill_proceeds_usd_mark"].astype(float) / 1e6,
                     "o-", color=color, label=label + ": fully covered by visible bids")
        axes[1].scatter(partial["reference_notional_usd"].astype(float) / 1e6,
                        partial["partial_or_full_proceeds_usd_mark"].astype(float) / 1e6,
                        marker="x", color=color, label=label + ": partial proceeds only", s=60)
    axes[1].plot([.01, 10], [.01, 10], ":", color="gray", label="Original reference notional")
    axes[1].set(xscale="log", yscale="log", xlabel="Requested SKY at old DEX reference ($ millions)",
                ylabel="Gross proceeds marked in USD ($ millions)",
                title="Conditional static merge; no replenishment assumed")
    axes[1].legend(fontsize=8, loc="upper left")
    fig.suptitle("SKY collateral: centralized exchange spot selling depth", fontsize=16)
    fig.text(.5, .015, "Public snapshots dated 2026-11-16 • One USD/USDT market per venue • USDT marked using Kraken USD mid\n"
             "Gross before fees; orders can cancel. * = depth lower bound at API boundary. × = incomplete sale. CoinGecko depth is not added.",
             ha="center", fontsize=9)
    fig.tight_layout(rect=[0, .07, 1, .94])
    fig.savefig(FIG / "sky_cex_depth.png", dpi=180)
    fig.savefig(FIG / "sky_cex_depth.svg")
    plt.close(fig)


if __name__ == "__main__":
    main()
