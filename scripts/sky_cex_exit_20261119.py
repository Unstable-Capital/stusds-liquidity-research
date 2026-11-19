#!/usr/bin/env python3
"""Fresh SKY sell-depth audit. Offline by default, with optional public refresh.

Reuses the earlier verified venue parsers. All outputs stay under this audit's
directory. Prices and quantities use Decimal. Requests use public data APIs.
"""
import argparse
import concurrent.futures
import csv
import hashlib
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import sky_cex_depth as previous

getcontext().prec = 55
D = Decimal
OUT = ROOT / "data/live/sky-exit-2026-11-19/cex"
RAW = OUT / "raw"
SKY = "0x56072c95faa701256059aa122697b133aded9279"
BANDS = [1, 2, 5, 10, 20]
# Exactly one selected spot book per venue. Other discovered pairs are retained
# in coverage, not automatically treated as additional independent liquidity.
CONFIG = {k: dict(name=v[0], cg=v[1], quote=v[2], market=v[3], limit=v[4], raw=k+"_book")
          for k, v in previous.CONFIG.items()}
CONFIG.update({
    "binance": dict(name="Binance", cg="binance", quote="USDT", market="SKYUSDT", limit=1000, raw="binance_book"),
    "bybit": dict(name="Bybit", cg="bybit_spot", quote="USDT", market="SKYUSDT", limit=200, raw="bybit_book"),
    "bitunix": dict(name="Bitunix", cg="bitunix", quote="USDT", market="SKYUSDT", limit=None, raw="bitunix_book"),
    "upbit": dict(name="Upbit", cg="upbit", quote="KRW", market="KRW-SKY", limit=30, raw="upbit_book"),
    "bithumb": dict(name="Bithumb", cg="bithumb", quote="KRW", market="SKY_KRW", limit=30, raw="bithumb_book"),
    "bitvavo": dict(name="Bitvavo", cg="bitvavo", quote="EUR", market="SKY-EUR", limit=1000, raw="bitvavo_book"),
    "bitbank": dict(name="Bitbank", cg="bitbank", quote="JPY", market="sky_jpy", limit=None, raw="bitbank_book"),
    "gemini": dict(name="Gemini", cg="gemini", quote="USD", market="skyusd", limit=1000, raw="gemini_book"),
    "bitstamp": dict(name="Bitstamp", cg="bitstamp", quote="EUR", market="skyeur", limit=None, raw="bitstamp_book"),
    "cryptocom": dict(name="Crypto.com", cg="crypto_com", quote="USD", market="SKY_USD", limit=50, raw="cryptocom_book"),
    "poloniex": dict(name="Poloniex", cg="poloniex", quote="USDT", market="SKY_USDT", limit=150, raw="poloniex_book"),
    "bingx": dict(name="BingX", cg="bingx", quote="USDT", market="SKY-USDT", limit=1000, raw="bingx_book"),
    "xt": dict(name="XT", cg="xt", quote="USDT", market="sky_usdt", limit=1000, raw="xt_book"),
    "coinstore": dict(name="Coinstore", cg="coinstore", quote="USDT", market="SKYUSDT", limit=100, raw="coinstore_book_deep"),
    "coinw": dict(name="CoinW", cg="coinw", quote="USDT", market="SKY_USDT", limit=200, raw="coinw_book_deep"),
    "bitazza": dict(name="Bitazza", cg="bitazza", quote="THB", market="SKYTHB", limit=500, raw="bitazza_book_valid"),
})
CONFIG["whitebit"].update(raw="whitebit_book_deep", limit=1000)
CONFIG["mexc"].update(raw="mexc_usdc_book", quote="USDC", market="SKYUSDC")
CONFIG["binance"].update(raw="binance_marketdata_book")
CORE = {"binance", "coinbase", "kraken", "okx", "bitget", "gate", "kucoin", "bitvavo",
        "upbit", "bithumb", "bitbank", "bitstamp", "gemini", "cryptocom"}
CMC_SLUG = {k: k for k in CONFIG}
CMC_SLUG.update(coinbase="coinbase-exchange", cryptocom="crypto-com-exchange", blofin="blofin")


def now():
    return datetime.now(timezone.utc).isoformat()


def load(name):
    return json.loads((RAW / (name + ".json")).read_text())


def dump(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, default=str) + "\n")


def csv_dump(name, rows):
    if not rows:
        return
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def refresh():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = OUT / "previous" / stamp
    archive.mkdir(parents=True)
    paths = sorted(RAW.glob("*.json"))
    def fetch(path):
        old = json.loads(path.read_text())
        if "url" not in old:
            return
        (archive / path.name).write_bytes(path.read_bytes())
        envelope = dict(url=old["url"], request_started_utc=now())
        try:
            response = requests.get(old["url"], timeout=20)
            envelope.update(retrieved_at_utc=now(), http_status=response.status_code,
                            sha256=hashlib.sha256(response.content).hexdigest(),
                            headers={k: v for k, v in response.headers.items()
                                     if k.lower() in {"date", "cache-control", "age", "content-type"}})
            try:
                envelope["response"] = response.json()
            except ValueError:
                envelope["response_text"] = response.text
        except requests.RequestException as e:
            envelope.update(error=type(e).__name__, retrieved_at_utc=now())
        path.write_text(json.dumps(envelope, indent=2) + "\n")
        return dict(file=path.name, status=envelope.get("http_status"), error=envelope.get("error"))
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        print(json.dumps(list(pool.map(fetch, paths))))


def basic_book(data):
    bids = sorted([(D(str(p)), D(str(q))) for p, q, *_ in data["bids"] if D(str(q)) > 0], reverse=True)
    asks = sorted([(D(str(p)), D(str(q))) for p, q, *_ in data["asks"] if D(str(q)) > 0])
    if not bids or not asks:
        raise ValueError("No two-sided book returned")
    if any(p <= 0 for p, q in bids + asks) or bids[0][0] > asks[0][0]:
        raise ValueError("Invalid or crossed book")
    assert len({p for p, _ in bids}) == len(bids), "Duplicate bid price levels"
    return {"bids": bids, "asks": asks}


def kraken_fx(name):
    e = load(name)
    if e.get("http_status") != 200 or e["response"].get("error"):
        raise ValueError("FX response unavailable: " + name)
    return basic_book(next(iter(e["response"]["result"].values())))


def mid(book):
    return (book["bids"][0][0] + book["asks"][0][0]) / 2


def parse_book(key):
    cfg = CONFIG[key]
    env = load(cfg["raw"])
    if env.get("http_status") != 200:
        raise ValueError("HTTP " + str(env.get("http_status")) + " " + str(env.get("error", "")))
    r = env.get("response")
    if key in previous.CONFIG:
        old_load = previous.load
        previous.load = lambda name: load(cfg["raw"] if name == key + "_book" else name)
        try:
            b = previous.parse_book(key)
        finally:
            previous.load = old_load
        b.update(raw_name=cfg["raw"])
        return b
    timestamp = None
    if key == "upbit":
        z = r[0]
        b = {"bids": [(x["bid_price"], x["bid_size"]) for x in z["orderbook_units"]],
             "asks": [(x["ask_price"], x["ask_size"]) for x in z["orderbook_units"]]}
        timestamp = previous.utc(z["timestamp"], 1000)
    elif key == "bithumb":
        assert r["status"] == "0000"
        z = r["data"]
        b = {side: [(x["price"], x["quantity"]) for x in z[side]] for side in ("bids", "asks")}
        timestamp = previous.utc(z["timestamp"], 1000)
    elif key == "gemini":
        b = {side: [(x["price"], x["amount"]) for x in r[side]] for side in ("bids", "asks")}
        timestamp = previous.utc(max(float(x["timestamp"]) for x in r["bids"] + r["asks"]))
    elif key == "cryptocom":
        assert r["code"] == 0
        b = r["result"]["data"][0]
        timestamp = previous.utc(b["t"], 1000) if "t" in b else None
    elif key == "poloniex":
        b = {side: list(zip(r[side][::2], r[side][1::2])) for side in ("bids", "asks")}
        timestamp = previous.utc(r["ts"], 1000)
    elif key == "bingx":
        assert r["code"] == 0
        b = r["data"]
        timestamp = previous.utc(r["timestamp"], 1000)
    elif key == "xt":
        assert r["rc"] == 0
        b = r["result"]
        timestamp = previous.utc(b["timestamp"], 1000)
    elif key == "coinstore":
        b = {"bids": r["data"]["b"], "asks": r["data"]["a"]}
    elif key == "coinw":
        assert r["success"]
        b = r["data"]
    elif key == "bitbank":
        assert r["success"] == 1
        b = r["data"]
        timestamp = previous.utc(b["timestamp"], 1000)
    elif key == "bitazza":
        if not isinstance(r, list):
            raise ValueError("Invalid Bitazza response")
        b = {"bids": [(x[6], x[8]) for x in r if x[9] == 0],
             "asks": [(x[6], x[8]) for x in r if x[9] == 1]}
    else:
        b = r
        if key == "bitvavo":
            # Official Bitvavo REST documentation specifies nanoseconds.
            timestamp = previous.utc(r["timestamp"], 10**9)
        if key == "bitstamp":
            timestamp = previous.utc(r["timestamp"])
    result = basic_book(b)
    result.update(key=key, envelope=env, raw_name=cfg["raw"],
                  timestamp=timestamp or env["retrieved_at_utc"],
                  timestamp_basis="exchange response timestamp" if timestamp else "HTTP retrieval; no book timestamp")
    return result


def sell(bids, base_amount):
    left, received = base_amount, D(0)
    for price, size in bids:
        take = min(left, size)
        received += take * price
        left -= take
        if not left:
            break
    return received, left


def buy(asks, quote_budget):
    left, received = quote_budget, D(0)
    for price, size in asks:
        spent = min(left, price * size)
        received += spent / price
        left -= spent
        if not left:
            break
    return received, left


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    if args.refresh:
        refresh()
    cg_contract = load("coingecko_contract")["response"]
    cmc_meta = load("cmc_metadata")["response"]["data"]
    assert cg_contract["id"] == "sky" and cg_contract["platforms"]["ethereum"].lower() == SKY
    assert cmc_meta["id"] == 33038 and any(SKY in u.lower() for u in cmc_meta["urls"]["explorer"])
    cg = load("coingecko_tickers_1")["response"]["tickers"] + load("coingecko_tickers_2")["response"]["tickers"]
    cmc_pages = [load(n)["response"]["data"] for n in ("cmc_markets", "cmc_markets_2")]
    assert all(x["id"] == 33038 for x in cmc_pages)
    cmc = list({x["marketId"]: x for page in cmc_pages for x in page["marketPairs"]}.values())
    discovery = []
    for x in cg:
        discovery.append(dict(source="CoinGecko", venue=x["market"]["name"], venue_id=x["market"]["identifier"],
                              base=x["base"], quote=x["target"], coin_id=x.get("coin_id"),
                              volume_usd_reported=x.get("converted_volume", {}).get("usd"),
                              depth_minus_2pct_usd_reported=x.get("cost_to_move_down_usd"),
                              is_stale=x.get("is_stale"), is_anomaly=x.get("is_anomaly"),
                              source_timestamp=x.get("last_fetch_at"), market_url=x.get("trade_url")))
    for x in cmc:
        discovery.append(dict(source="CoinMarketCap", venue=x["exchangeName"], venue_id=x["exchangeSlug"],
                              base=x["baseSymbol"], quote=x["quoteSymbol"], coin_id=x["baseCurrencyId"],
                              volume_usd_reported=x.get("volumeUsd"),
                              depth_minus_2pct_usd_reported=x.get("depthUsdNegativeTwo"),
                              is_stale=None, is_anomaly=x.get("outlierDetected"),
                              source_timestamp=x.get("lastUpdated"), market_url=x.get("marketUrl")))
    csv_dump("discovery.csv", discovery)

    fx_books = {s: kraken_fx("kraken_" + s.lower() + "_usd") for s in ("USDT", "USDC", "EUR", "BTC")}
    up = load("upbit_usdt_krw")["response"][0]
    krw_book = basic_book({"bids": [(x["bid_price"], x["bid_size"]) for x in up["orderbook_units"]],
                          "asks": [(x["ask_price"], x["ask_size"]) for x in up["orderbook_units"]]})
    jpy_book = basic_book(load("bitbank_btc_jpy")["response"]["data"])
    thb_raw = load("bitazza_usdt_thb")["response"]
    thb_book = basic_book({"bids": [(x[6], x[8]) for x in thb_raw if x[9] == 0],
                          "asks": [(x[6], x[8]) for x in thb_raw if x[9] == 1]})
    fx = {"USD": D(1), **{s: mid(b) for s, b in fx_books.items()},
          "KRW": mid(fx_books["USDT"]) / mid(krw_book),
          "JPY": mid(fx_books["BTC"]) / mid(jpy_book),
          "THB": mid(fx_books["USDT"]) / mid(thb_book)}
    fx_rows = [dict(quote_currency=k, usd_mid_mark=v, usdc_mid_mark=v / fx["USDC"],
                   interpretation="display valuation only; quantity-aware conversion modeled separately") for k, v in fx.items()]
    csv_dump("fx_marks.csv", fx_rows)

    books, errors, identities = {}, [], []
    for key, cfg in CONFIG.items():
        cg_match = [x for x in cg if x["market"]["identifier"] == cfg["cg"] and x["base"] == "SKY"
                    and x["target"] == cfg["quote"] and x.get("coin_id") == "sky"]
        cmc_match = [x for x in cmc if x["baseCurrencyId"] == 33038 and x["quoteSymbol"] == cfg["quote"]
                     and x["exchangeSlug"] == CMC_SLUG[key]]
        # No ticker-name-only acceptance: exact asset directory mapping required.
        if not (cg_match or cmc_match):
            errors.append(dict(key=key, venue=cfg["name"], reason="No exact asset-directory identity match", raw=cfg["raw"]))
            continue
        identities.append(dict(key=key, venue=cfg["name"], market=cfg["market"],
                               exact_coingecko_match=bool(cg_match), exact_cmc_id_match=bool(cmc_match),
                               ethereum_contract=SKY, exchange_contract_checked=key in {"coinbase", "bitget", "gate", "kucoin"}))
        try:
            books[key] = parse_book(key)
        except (ValueError, KeyError, TypeError, AssertionError, IndexError) as e:
            errors.append(dict(key=key, venue=cfg["name"], reason=str(e), raw=cfg["raw"]))
    for key, name in (("coinbase", "coinbase_currency"), ("bitget", "bitget_currency"),
                      ("gate", "gate_currency"), ("kucoin", "kucoin_currency")):
        assert SKY in json.dumps(load(name)["response"]).lower(), "Exchange contract mismatch: " + key
    csv_dump("identity_checks.csv", identities)
    dump("unavailable.json", errors)

    # Detect identical full returned books as possible aliases; don't add twice.
    seen, duplicates = {}, []
    for key in list(books):
        b = books[key]
        fingerprint = hashlib.sha256(json.dumps({s: b[s] for s in ("bids", "asks")}, default=str).encode()).hexdigest()
        if fingerprint in seen and CONFIG[key]["quote"] == CONFIG[seen[fingerprint]]["quote"]:
            duplicates.append(dict(excluded=key, retained=seen[fingerprint], reason="identical returned book"))
            del books[key]
        else:
            seen[fingerprint] = key
    dump("duplicate_books.json", duplicates)
    references = {k: mid(books[k]) * fx[CONFIG[k]["quote"]] for k in ("coinbase", "kraken", "okx")}
    reference = statistics.median(references.values())
    dump("reference.json", dict(reference_price_usd=reference, reference_price_usdc=reference/fx["USDC"],
                                definition="Median normalized best-bid/ask midpoint of Coinbase, Kraken and OKX",
                                components=references,
                                request_times={k: books[k]["envelope"]["retrieved_at_utc"] for k in references},
                                fx_marks=fx))

    venue_rows, levels, band_rows = [], [], []
    for key, book in books.items():
        cfg = CONFIG[key]
        mark, local_mid = fx[cfg["quote"]], mid(book)
        matched = [x for x in discovery if x["source"] == "CoinGecko" and x["venue_id"] == cfg["cg"]
                   and x["base"] == "SKY" and x["quote"] == cfg["quote"]]
        venue_rows.append(dict(key=key, venue=cfg["name"], market=cfg["market"], quote=cfg["quote"],
                               bid_levels=len(book["bids"]), ask_levels=len(book["asks"]), requested_limit=cfg["limit"],
                               best_bid_native=book["bids"][0][0], best_ask_native=book["asks"][0][0],
                               mid_native=local_mid, mid_usd_mark=local_mid*mark,
                               deviation_from_common_reference_pct=(local_mid*mark/reference-1)*100,
                               lowest_bid_native=book["bids"][-1][0], lowest_bid_usd_mark=book["bids"][-1][0]*mark,
                               visible_bid_sky=sum(q for _,q in book["bids"]),
                               visible_bid_proceeds_native=sum(p*q for p,q in book["bids"]),
                               book_timestamp_utc=book["timestamp"], timestamp_basis=book["timestamp_basis"],
                               retrieved_at_utc=book["envelope"]["retrieved_at_utc"],
                               raw_path=str((RAW/(cfg["raw"]+".json")).relative_to(ROOT)),
                               cg_is_anomaly=matched[0]["is_anomaly"] if matched else None,
                               cg_2pct_depth_usd=matched[0]["depth_minus_2pct_usd_reported"] if matched else None))
        for p,q in book["bids"]:
            levels.append(dict(key=key, market=cfg["market"], quote=cfg["quote"], price_native=p,
                               price_usd_mark=p*mark, size_sky=q, proceeds_native=p*q, proceeds_usd_mark=p*q*mark))
        for basis, ref in (("local_mid", local_mid), ("common_usd_reference", reference/mark)):
            for band in BANDS:
                cutoff = ref*(1-D(band)/100)
                selected = [(p,q) for p,q in book["bids"] if p >= cutoff]
                qty, gross = sum((q for _,q in selected),D(0)), sum((p*q for p,q in selected),D(0))
                band_rows.append(dict(key=key, venue=cfg["name"], market=cfg["market"], quote=cfg["quote"],
                                      reference_basis=basis, downside_pct=band, cutoff_native=cutoff,
                                      cutoff_usd_mark=cutoff*mark, cumulative_sky=qty,
                                      gross_proceeds_native=gross, gross_proceeds_usd_mark=gross*mark,
                                      net_10bp_assumption_native=gross*D("0.999"),
                                      net_10bp_assumption_usd_mark=gross*D("0.999")*mark,
                                      net_60bp_assumption_usd_mark=gross*D("0.994")*mark,
                                      average_price_native=gross/qty if qty else None,
                                      average_price_usd_mark=gross*mark/qty if qty else None,
                                      average_impact_pct=(1-gross/qty/ref)*100 if qty else None,
                                      final_bid_native=selected[-1][0] if selected else None,
                                      selected_levels=len(selected),
                                      boundary_reached=book["bids"][-1][0] <= cutoff,
                                      depth_status="observed band covered" if book["bids"][-1][0] <= cutoff else "lower bound; returned book stops before cutoff"))
    csv_dump("venues.csv", venue_rows)
    csv_dump("bid_levels.csv", levels)
    csv_dump("venue_bands.csv", band_rows)

    comparisons=[]
    for key, book in books.items():
        cfg=CONFIG[key]
        local=next(r for r in band_rows if r["key"]==key and r["reference_basis"]=="local_mid" and r["downside_pct"]==2)
        cg_match=[x for x in cg if x["market"]["identifier"]==cfg["cg"] and x["base"]=="SKY"
                  and x["target"]==cfg["quote"] and x.get("coin_id")=="sky"]
        cmc_match=[x for x in cmc if x["baseCurrencyId"]==33038 and x["quoteSymbol"]==cfg["quote"]
                   and x["exchangeSlug"]==CMC_SLUG[key]]
        for source, matches, depth_field, stamp_field in (("CoinGecko",cg_match,"cost_to_move_down_usd","last_fetch_at"),
                                                         ("CoinMarketCap",cmc_match,"depthUsdNegativeTwo","lastUpdated")):
            x=matches[0] if matches else {}
            reported=D(str(x[depth_field])) if x.get(depth_field) is not None else None
            measured=local["gross_proceeds_usd_mark"]
            comparisons.append(dict(key=key,venue=cfg["name"],market=cfg["market"],source=source,
                                    reported_2pct_depth_usd=reported,reported_timestamp_utc=x.get(stamp_field),
                                    measured_2pct_local_mid_depth_usd=measured,
                                    measured_retrieved_at_utc=book["envelope"]["retrieved_at_utc"],
                                    measured_book_timestamp_utc=book["timestamp"],
                                    measured_boundary_reached=local["boundary_reached"],
                                    difference_usd=measured-reported if reported is not None else None,
                                    difference_pct=(measured/reported-1)*100 if reported else None))
    csv_dump("discovery_depth_comparison.csv",comparisons)
    comparison_totals=[]
    for source in ("CoinGecko","CoinMarketCap"):
        matched=[r for r in comparisons if r["source"]==source and r["reported_2pct_depth_usd"] is not None]
        comparison_totals.append(dict(source=source,matched_books=len(matched),
                                      publisher_2pct_depth_sum_usd=sum(r["reported_2pct_depth_usd"] for r in matched),
                                      measured_same_books_2pct_local_mid_sum_usd=sum(r["measured_2pct_local_mid_depth_usd"] for r in matched),
                                      snapshots_not_synchronous=True))
    dump("discovery_comparison_totals.json",comparison_totals)

    groups = {"reference_3": set(references), "selected_established_venues": CORE & set(books),
              "all_measured_selected_books": set(books)}
    aggregate, currency_rows, conversions = [], [], []
    for group, keys in groups.items():
        for band in BANDS:
            chosen = [r for r in band_rows if r["key"] in keys and r["reference_basis"] == "common_usd_reference"
                      and r["downside_pct"] == band]
            qty = sum(r["cumulative_sky"] for r in chosen)
            gross = sum(r["gross_proceeds_usd_mark"] for r in chosen)
            unreached = [r["key"] for r in chosen if not r["boundary_reached"]]
            native = defaultdict(Decimal)
            for r in chosen:
                native[r["quote"]] += r["gross_proceeds_native"]
            aggregate.append(dict(group=group, downside_pct=band, reference_price_usd=reference,
                                  cutoff_usd=reference*(1-D(band)/100), cumulative_sky=qty,
                                  gross_proceeds_usd_mark=gross, net_10bp_assumption_usd_mark=gross*D("0.999"),
                                  net_60bp_assumption_usd_mark=gross*D("0.994"),
                                  average_price_usd_mark=gross/qty if qty else None,
                                  average_impact_pct=(1-gross/qty/reference)*100 if qty else None,
                                  markets=len(keys), observed_bands_covered=len(keys)-len(unreached),
                                  lower_bound_venues=";".join(sorted(unreached)),
                                  depth_status="observed bands covered" if not unreached else "lower bound"))
            for currency, amount in native.items():
                currency_rows.append(dict(group=group, downside_pct=band, quote=currency,
                                          gross_proceeds_native=amount, gross_proceeds_usd_mark=amount*fx[currency],
                                          net_10bp_assumption_native=amount*D("0.999")))
            # Optional conversion exercise, not a requirement to settle in USDC.
            # Each shared FX ladder is consumed once per aggregate scenario.
            for fee_bps in (0, 10, 60):
                haircut=1-D(fee_bps)/10000
                money={s:a*haircut for s,a in native.items()}
                usdt=money.get("USDT",D(0)); usd=money.get("USD",D(0))
                usdc=money.get("USDC",D(0)); residual={}
                for s,b in (("KRW",krw_book),("THB",thb_book)):
                    got,left=buy(b["asks"],money.get(s,D(0)));usdt+=got*haircut
                    if left:residual[s]=str(left)
                got_btc,left=buy(jpy_book["asks"],money.get("JPY",D(0)))
                if left:residual["JPY"]=str(left)
                for s,amount in (("USDT",usdt),("EUR",money.get("EUR",D(0))),("BTC",got_btc*haircut)):
                    got,left=sell(fx_books[s]["bids"],amount);usd+=got*haircut
                    if left:residual[s]=str(left)
                got,left=buy(fx_books["USDC"]["asks"],usd);usdc+=got*haircut
                if left:residual["USD"]=str(left)
                conversions.append(dict(group=group, downside_pct=band, assumed_fee_bps_per_trade=fee_bps,
                                        final_usdc=usdc, complete_conversion=not residual, residual_currency=json.dumps(residual),
                                        original_usd_mid_mark=gross,
                                        scope="conditional FX-book walk; no transfer fees/delays; pooled FX depth used once per scenario"))
    csv_dump("aggregate_bands.csv", aggregate)
    csv_dump("aggregate_native_proceeds.csv", currency_rows)
    csv_dump("optional_conversion_usdc.csv", conversions)
    for group in groups:
        rows=[r for r in aggregate if r["group"]==group]
        assert all(a["cumulative_sky"] <= b["cumulative_sky"] and a["gross_proceeds_usd_mark"] <= b["gross_proceeds_usd_mark"]
                   for a,b in zip(rows,rows[1:]))
        for r in rows:
            cash=[x for x in currency_rows if x["group"]==group and x["downside_pct"]==r["downside_pct"]]
            assert abs(sum(x["gross_proceeds_usd_mark"] for x in cash)-r["gross_proceeds_usd_mark"]) < D("1e-40")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(9,5),layout="constrained")
    for group,label,color in (("all_measured_selected_books",f"All {len(books)} selected books","#176b87"),
                              ("selected_established_venues",f"{len(groups['selected_established_venues'])}-venue sensitivity subset","#bc6c25")):
        rows=[r for r in aggregate if r["group"]==group]
        ys=[float(r["gross_proceeds_usd_mark"])/1e6 for r in rows]
        ax.plot(BANDS,ys,"-o",label=label,color=color)
        for x,y,r in zip(BANDS,ys,rows):
            if r["lower_bound_venues"]:
                ax.annotate("≥",(x,y),xytext=(2,8),textcoords="offset points",color=color)
    ax.set(xlabel=f"Maximum marginal price decline from ${float(reference):.6f}/SKY (%)",
           ylabel="Visible gross bid proceeds (USD mark, millions)",xticks=BANDS,
           title="SKY spot CEX sell depth · 19 Nov 2026\n≥ marks a returned book ending before the cutoff")
    ax.grid(alpha=.2);ax.legend(loc="lower right")
    fig.savefig(OUT/"visible_depth.png",dpi=170)
    plt.close(fig)

    cg_selected={(CONFIG[k]["cg"],"SKY",CONFIG[k]["quote"]):k for k in CONFIG}
    cmc_selected={(CMC_SLUG[k],"SKY",CONFIG[k]["quote"]):k for k in CONFIG}
    coverage=[]
    for x in discovery:
        if x["base"] != "SKY" or x["coin_id"] not in {"sky",33038}:
            continue
        mapping=cg_selected if x["source"]=="CoinGecko" else cmc_selected
        key=mapping.get((x["venue_id"],x["base"],x["quote"]))
        state="measured selected book" if key in books else "selected endpoint unavailable" if key else "not measured / other pair / possible shared liquidity"
        coverage.append({**x,"coverage":state,"key":key})
    csv_dump("coverage.csv",coverage)
    dump("summary.json",dict(created_at_utc=now(),reference_price_usd=reference,reference_price_usdc=reference/fx["USDC"],
                             measured_books=len(books), requested_selected_books=len(CONFIG), errors=errors,
                             discovery_cg_rows=len(cg),discovery_cmc_unique_pairs=len(cmc),
                             cmc_reported_pairs=cmc_pages[0]["numMarketPairs"],
                             all_returned_book_window_utc=[min(r["retrieved_at_utc"] for r in venue_rows),max(r["retrieved_at_utc"] for r in venue_rows)],
                             group_members={g:sorted(k) for g,k in groups.items()},aggregate_bands=aggregate,
                             fee_note="10bp and60bp are explicit scenario assumptions, not verified user fee tiers"))
    dump("raw_manifest.json",[{"path":str(p.relative_to(ROOT)),"bytes":p.stat().st_size,
                               "sha256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(RAW.glob("*.json"))])
    print(json.dumps({"measured_books":len(books),"unavailable":errors,"reference_usd":str(reference),
                      "aggregate_bands":[r for r in aggregate if r["group"]=="all_measured_selected_books"]},default=str,indent=2))


if __name__ == "__main__":
    main()
