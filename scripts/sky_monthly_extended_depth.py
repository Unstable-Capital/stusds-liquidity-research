"""Match five archived SKY spot books and the V2 pool on twelve monthly dates.

Reuses the saved books and midnight chain states. No downloads or transactions.
Run from the repository root with .venv/bin/python scripts/sky_monthly_extended_depth.py.
"""
import csv
import gzip
import hashlib
import json
import statistics
import sys
from datetime import datetime, timezone
from decimal import Decimal as D, getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.sky_daily_depth_history import desk_books, pool_at_usd_floor
from scripts.sky_vendor_depth_history import DATES

getcontext().prec = 80
DATA = ROOT / "data/history/sky-depth-2026-11-19"
OUT = DATA / "monthly-extended"
VENUES = ("okx", "gate", "bybit", "binance", "coinbase")
PCTS = (1, 2, 5, 10, 20)
WAD = 10**18
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def json_write(path, value):
    path.write_text(json.dumps(value, indent=2, default=str, allow_nan=False) + "\n")


def csv_write(path, rows):
    if not rows:
        path.write_text("")
        return
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def micros(timestamp):
    span = datetime.fromisoformat(timestamp.replace("Z", "+00:00")) - EPOCH
    return (span.days * 86400 + span.seconds) * 1_000_000 + span.microseconds


def seconds(microseconds):
    return D(microseconds) / 1_000_000


def normalize(book):
    result = dict(book)
    for side in ("bids", "asks"):
        levels = {}
        for price, amount, *_ in book[side]:
            price, amount = D(price), D(amount)
            assert price > 0 and amount >= 0
            if amount:
                levels[price] = amount
            else:
                levels.pop(price, None)
        result[side] = [[str(p), str(q)] for p, q in sorted(levels.items(), reverse=side == "bids")]
    assert result["bids"] and result["asks"]
    assert D(result["bids"][0][0]) < D(result["asks"][0][0])
    return result


def vendor_book(venue, day):
    symbol = "SKYUSDT" if venue == "binance" else "SKY-USD"
    manifest_path = DATA / "vendor/samples" / f"{venue}_{symbol}_{day}.json"
    manifest = json.loads(manifest_path.read_text())
    assert manifest["http_status"] == 200 and manifest["complete_initial_snapshot"]
    path = ROOT / manifest["extracted_snapshot_path"]
    packed = path.read_bytes()
    raw = gzip.decompress(packed)
    assert hashlib.sha256(packed).hexdigest() == manifest["extracted_gzip_sha256"]
    assert hashlib.sha256(raw).hexdigest() == manifest["extracted_csv_sha256"]
    levels = list(csv.DictReader(raw.decode().splitlines()))
    assert len(levels) == manifest["snapshot_rows"]
    assert all(r["is_snapshot"] == "true" and r["local_timestamp"] == manifest["snapshot_local_timestamp_us"] for r in levels)
    return normalize(dict(
        venue=venue, symbol=symbol, quote_currency=manifest["quote_currency"],
        timestamp=manifest["snapshot_local_utc"],
        exchange_timestamp=manifest["snapshot_exchange_utc_first"],
        timestamp_basis="Vendor local arrival time. Normalized exchange timestamp is retained separately.",
        source_url=manifest["url"], source_manifest=str(manifest_path.relative_to(ROOT)),
        source_snapshot=str(path.relative_to(ROOT)),
        bids=[[r["price"], r["amount"]] for r in levels if r["side"] == "bid"],
        asks=[[r["price"], r["amount"]] for r in levels if r["side"] == "ask"],
    )), [manifest_path, path]


def inputs():
    chain_path = DATA / "matched/midnight_chain.json"
    chain = json.loads(chain_path.read_text())
    desks = desk_books()
    okx_index_path = DATA / "okx/archive_index.json"
    okx_index = json.loads(okx_index_path.read_text())["archives"]
    dependencies = {chain_path, DATA / "spot-archives/midnight_books.jsonl.gz", okx_index_path,
                    ROOT / "scripts/sky_daily_depth_history.py", ROOT / "scripts/sky_spot_archive_depth.py",
                    ROOT / "scripts/sky_depth.py", ROOT / "scripts/sky_vendor_depth_history.py", Path(__file__)}
    groups = {}
    for day in DATES:
        groups[day] = {}
        for venue in ("okx", "gate", "bybit"):
            if venue not in desks.get(day, {}):
                continue
            book = normalize(desks[day][venue])
            book.update(venue=venue, symbol="SKY-USDT" if venue == "okx" else "SKY_USDT" if venue == "gate" else "SKYUSDT",
                        quote_currency="USDT", exchange_timestamp=book["timestamp"], timestamp_basis="Exchange snapshot timestamp")
            if venue == "okx":
                snapshot = DATA / "okx/snapshots" / f"{day}.json"
                book.update(source_url=okx_index[day]["url"], source_snapshot=str(snapshot.relative_to(ROOT)),
                            archive_level_limit=okx_index[day]["max_levels"])
                dependencies.add(snapshot)
            else:
                book.update(source_url=book["url"], source_snapshot="data/history/sky-depth-2026-11-19/spot-archives/midnight_books.jsonl.gz")
                if venue == "bybit":
                    book["archive_level_limit"] = 200
            groups[day][venue] = book
        for venue in ("binance", "coinbase"):
            try:
                book, paths = vendor_book(venue, day)
            except FileNotFoundError:
                continue
            groups[day][venue] = book
            dependencies.update(paths)
    source_hashes = [{"path": str(path.relative_to(ROOT)), "bytes": path.stat().st_size,
                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in sorted(dependencies)]
    return chain, groups, source_hashes


def calculate(chain, groups):
    coverage, source_rows, total_rows, selected = [], [], [], {}
    for day in DATES:
        state = chain["days"].get(day)
        books = groups[day]
        note = dict(date_utc=day, included=False, venues_available=",".join(v for v in VENUES if v in books), reason="")
        if state is None:
            note["reason"] = "Missing midnight chain state"
            coverage.append(note)
            continue
        target_us = int(state["target_timestamp"]) * 1_000_000
        chain_us = int(state["block_timestamp"]) * 1_000_000
        note.update(eth_block=state["block"], eth_block_hash=state["block_hash"],
                    eth_block_offset_seconds=seconds(chain_us - target_us))
        clock_times = [chain_us]
        for venue in VENUES:
            b = books.get(venue)
            if b is None:
                continue
            local_us, exchange_us = micros(b["timestamp"]), micros(b["exchange_timestamp"])
            clock_times.extend([local_us, exchange_us])
            note.update({f"{venue}_timestamp": b["timestamp"], f"{venue}_exchange_timestamp": b["exchange_timestamp"],
                         f"{venue}_offset_seconds": seconds(local_us - target_us),
                         f"{venue}_exchange_offset_seconds": seconds(exchange_us - target_us),
                         f"{venue}_bid_levels": len(b["bids"])})
        maximum_offset = max(abs(t - target_us) for t in clock_times)
        note.update(max_distance_to_midnight_seconds=seconds(maximum_offset),
                    earliest_to_latest_source_seconds=seconds(max(clock_times) - min(clock_times)))
        fx = {"USD": D(1)}
        for token in ("USDT", "USDS"):
            rd = state.get(token)
            if rd and rd[1] > 0 and 0 < rd[3] <= state["block_timestamp"] and rd[4] >= rd[0]:
                fx[token] = D(rd[1]) / 10**state[token + "_decimals"]
                note[token.lower() + "_usd"] = fx[token]
                note[token.lower() + "_feed_updated_utc"] = datetime.fromtimestamp(rd[3], timezone.utc).isoformat()
                note[token.lower() + "_feed_age_seconds"] = state["block_timestamp"] - rd[3]
        if set(books) != set(VENUES):
            note["reason"] = "Missing one or more of the five fixed CEX books"
        elif set(fx) != {"USD", "USDT", "USDS"} or not all(v > 0 for v in state["reserves"][:2]):
            note["reason"] = "Missing positive reserves or valid historical stablecoin feed"
        elif maximum_offset > 60_000_000:
            note["reason"] = "A book or pool timestamp is outside 60 seconds of midnight"
        if note["reason"]:
            coverage.append(note)
            continue
        note["included"] = True
        mids = {v: (D(books[v]["bids"][0][0]) + D(books[v]["asks"][0][0])) / 2 * fx[books[v]["quote_currency"]] for v in VENUES}
        benchmark = statistics.median(mids.values())
        note.update(common_mid_usd=benchmark,
                    median_mid_venue=",".join(v for v in VENUES if mids[v] == benchmark))
        note.update({v + "_mid_usd": mids[v] for v in VENUES})
        coverage.append(note)
        selected[day] = dict(chain_state=state, books=books, common_mid_usd=benchmark)
        for pct in PCTS:
            floor = benchmark * (100 - pct) / 100
            children = []
            for venue in VENUES:
                book = books[venue]
                quote = book["quote_currency"]
                native_fx = fx[quote]
                bids = [(D(p), D(q)) for p, q in book["bids"]]
                hits = [(p, q) for p, q in bids if p * native_fx >= floor]
                qty = sum((q for _, q in hits), D(0))
                cash = sum((p * q for p, q in hits), D(0))
                reaches = bids[-1][0] * native_fx <= floor
                row = dict(date_utc=day, drop_pct=pct, venue=venue, native_settlement=quote,
                           source_timestamp=book["timestamp"], common_mid_usd=benchmark, floor_usd=floor,
                           quote_usd=native_fx, source_mid_usd=mids[venue], sky_sold=qty,
                           proceeds_native=cash, proceeds_usd=cash * native_fx,
                           floor_reached_in_captured_depth=reaches, is_captured_lower_bound=not reaches,
                           bid_levels=len(bids), included_bid_levels=len(hits),
                           lowest_captured_bid_usd=bids[-1][0] * native_fx,
                           lowest_included_bid_usd=hits[-1][0] * native_fx if hits else None,
                           fee_scope="CEX taker fees excluded", source_url=book["source_url"])
                children.append(row)
            sky, usds = state["reserves"][:2]
            pq, pc = pool_at_usd_floor(sky, usds, fx["USDS"], floor)
            children.append(dict(date_utc=day, drop_pct=pct, venue="uniswap_v2", native_settlement="USDS",
                                 source_timestamp=datetime.fromtimestamp(state["block_timestamp"], timezone.utc).isoformat(),
                                 common_mid_usd=benchmark, floor_usd=floor, quote_usd=fx["USDS"],
                                 source_mid_usd=D(usds) / sky * fx["USDS"], sky_sold=D(pq) / WAD,
                                 proceeds_native=D(pc) / WAD, proceeds_usd=D(pc) / WAD * fx["USDS"],
                                 floor_reached_in_captured_depth=True, is_captured_lower_bound=False,
                                 fee_scope="0.3% V2 fee included. Gas and USDS settlement conversion excluded.",
                                 source_url="https://etherscan.io/address/" + chain["pool"],
                                 input_sky_wei=pq, output_usds_wei=pc,
                                 reserve_sky_wei=sky, reserve_usds_wei=usds))
            cex = children[:-1]
            native_usdt = sum((r["proceeds_native"] for r in cex if r["native_settlement"] == "USDT"), D(0))
            native_usd = next(r["proceeds_native"] for r in cex if r["venue"] == "coinbase")
            cex_usd = native_usdt * fx["USDT"] + native_usd
            lower = [r["venue"] for r in children if r["is_captured_lower_bound"]]
            total = dict(date_utc=day, drop_pct=pct, eth_block=state["block"], common_mid_usd=benchmark,
                         common_mid_usdt_equivalent=benchmark / fx["USDT"], usdt_usd=fx["USDT"], usds_usd=fx["USDS"],
                         floor_usd=floor, max_distance_to_midnight_seconds=note["max_distance_to_midnight_seconds"],
                         earliest_to_latest_source_seconds=note["earliest_to_latest_source_seconds"],
                         cex_sky=sum(r["sky_sold"] for r in cex),
                         cex_proceeds_usdt=native_usdt, cex_proceeds_usd_cash=native_usd, cex_proceeds_usd=cex_usd,
                         v2_sky=D(pq) / WAD, v2_proceeds_usds=D(pc) / WAD,
                         v2_proceeds_usd=D(pc) / WAD * fx["USDS"],
                         combined_sky=sum(r["sky_sold"] for r in children),
                         combined_proceeds_usd=sum(r["proceeds_usd"] for r in children),
                         cex_books_reaching_floor=sum(r["floor_reached_in_captured_depth"] for r in cex),
                         combined_is_captured_lower_bound=bool(lower), censored_venues=",".join(lower))
            for r in cex:
                venue = r["venue"]
                total.update({venue + "_sky": r["sky_sold"], venue + "_proceeds_native": r["proceeds_native"],
                              venue + "_native_settlement": r["native_settlement"], venue + "_proceeds_usd": r["proceeds_usd"],
                              venue + "_floor_reached": r["floor_reached_in_captured_depth"]})
            source_rows.extend(children)
            total_rows.append(total)
    return coverage, source_rows, total_rows, selected


def validate(total_rows, source_rows, selected):
    checks = 0
    for row in total_rows:
        children = [r for r in source_rows if r["date_utc"] == row["date_utc"] and r["drop_pct"] == row["drop_pct"]]
        assert len(children) == 6 and {r["venue"] for r in children} == set(VENUES) | {"uniswap_v2"}
        assert row["combined_sky"] == sum(r["sky_sold"] for r in children)
        assert row["combined_proceeds_usd"] == sum(r["proceeds_usd"] for r in children)
        assert row["cex_proceeds_usd"] == row["cex_proceeds_usdt"] * row["usdt_usd"] + row["cex_proceeds_usd_cash"]
        assert row["combined_proceeds_usd"] == row["cex_proceeds_usd"] + row["v2_proceeds_usd"]
        for source in children:
            if source["venue"] in VENUES:
                book = selected[row["date_utc"]]["books"][source["venue"]]
                amounts = [(D(p), D(a)) for p, a in book["bids"]]
                keep = [p * source["quote_usd"] >= row["floor_usd"] for p, _ in amounts]
                assert source["sky_sold"] == sum((a for flag, (_, a) in zip(keep, amounts) if flag), D(0))
                assert source["proceeds_native"] == sum((p * a for flag, (p, a) in zip(keep, amounts) if flag), D(0))
                assert source["is_captured_lower_bound"] == (amounts[-1][0] * source["quote_usd"] > row["floor_usd"])
            else:
                q, x, y = source["input_sky_wei"], source["reserve_sky_wei"], source["reserve_usds_wei"]
                assert source["output_usds_wei"] == q * 997 * y // (1000 * x + 997 * q)
                fn, fd = row["floor_usd"].as_integer_ratio()
                xn, xd = row["usds_usd"].as_integer_ratio()
                target = 997_000 * x * y * xn * fd
                divisor = xd * fn
                if q:
                    assert divisor * (1000 * x + 997 * q)**2 <= target
                assert divisor * (1000 * x + 997 * (q + 1))**2 > target
            checks += 1
    return dict(status="passed", aggregate_rows=len(total_rows), source_rows=checks,
                source_totals_reconciled=True, cex_selection_recomputed=True,
                v2_integer_output_and_marginal_boundary_checked=True,
                note="Checks reconcile captured static depth. Historical orders were not executed.")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    chain, groups, dependencies = inputs()
    coverage, sources, totals, selected = calculate(chain, groups)
    assert totals, "No monthly dates satisfy the fixed cohort requirements"
    validation = validate(totals, sources, selected)
    csv_write(OUT / "coverage.csv", coverage)
    csv_write(OUT / "venue_bands.csv", sources)
    csv_write(OUT / "monthly_extended.csv", totals)
    statistics_rows = []
    for pct in PCTS:
        rows = [r for r in totals if r["drop_pct"] == pct]
        values = [r["combined_proceeds_usd"] for r in rows]
        statistics_rows.append(dict(drop_pct=pct, matched_months=len(rows),
                                    min_combined_usd=min(values), min_day=rows[values.index(min(values))]["date_utc"],
                                    median_combined_usd=statistics.median(values), max_combined_usd=max(values),
                                    max_day=rows[values.index(max(values))]["date_utc"], last_combined_usd=values[-1],
                                    median_cex_usd=statistics.median(r["cex_proceeds_usd"] for r in rows),
                                    median_v2_usd=statistics.median(r["v2_proceeds_usd"] for r in rows),
                                    months_with_captured_lower_bound=sum(r["combined_is_captured_lower_bound"] for r in rows),
                                    lower_bound_venues=",".join(sorted({v for r in rows for v in r["censored_venues"].split(",") if v}))))
    csv_write(OUT / "summary.csv", statistics_rows)
    summary = dict(requested_dates=DATES, included_dates=[r["date_utc"] for r in coverage if r["included"]],
                   excluded_dates=[r for r in coverage if not r["included"]],
                   cohort=list(VENUES) + ["uniswap_v2"], marginal_bands_pct=PCTS,
                   benchmark="Median of all five CEX midpoints after historical Chainlink USDT/USD translation. Coinbase USD is at face value.",
                   max_distance_to_midnight_seconds=max(r["max_distance_to_midnight_seconds"] for r in coverage if r["included"]),
                   max_source_span_seconds=max(r["earliest_to_latest_source_seconds"] for r in coverage if r["included"]),
                   usdt_feed_age_seconds_min=min(r["usdt_feed_age_seconds"] for r in coverage if r["included"]),
                   usdt_feed_age_seconds_max=max(r["usdt_feed_age_seconds"] for r in coverage if r["included"]),
                   usds_feed_age_seconds_min=min(r["usds_feed_age_seconds"] for r in coverage if r["included"]),
                   usds_feed_age_seconds_max=max(r["usds_feed_age_seconds"] for r in coverage if r["included"]),
                   lower_bound_source_rows=sum(r["is_captured_lower_bound"] for r in sources),
                   lower_bound_aggregate_rows=sum(r["combined_is_captured_lower_bound"] for r in totals),
                   native_settlement={"okx":"USDT", "gate":"USDT", "bybit":"USDT", "binance":"USDT", "coinbase":"USD", "uniswap_v2":"USDS"},
                   scope="Twelve monthly midnight snapshots. Static visible depth, CEX fees excluded, V2 0.3% fee included. USD conversion is valuation and not a settlement execution. V3 excluded because its timestamps differ.")
    json_write(OUT / "summary.json", summary)
    json_write(OUT / "validation.json", validation)
    json_write(OUT / "source_manifest.json", dict(dependencies=dependencies, pool=chain["pool"], feeds=chain["feeds"],
                                                 collector=str(Path(__file__).relative_to(ROOT))))
    raw = json.dumps(selected, separators=(",", ":"), default=str, allow_nan=False).encode()
    (OUT / "selected_sources.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    print(json.dumps(summary, indent=2, default=str))
    print(json.dumps(validation, indent=2))


if __name__ == "__main__":
    main()
