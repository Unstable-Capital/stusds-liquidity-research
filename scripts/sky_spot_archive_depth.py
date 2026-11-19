"""Sample midnight SKY spot books from Gate and Bybit public archives."""
import argparse
import csv
import gzip
import hashlib
import json
import statistics
import struct
import tempfile
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data/history/sky-depth-2026-11-19/spot-archives"
CUTOFFS = (1, 2, 5, 10, 20)
VENUES = ("gate", "bybit")
LOCAL = threading.local()


def get_session():
    if not hasattr(LOCAL, "http"):
        LOCAL.http = requests.Session()
    return LOCAL.http


def source_url(venue, d):
    if venue == "gate":
        return f"https://download.gatedata.org/spot/orderbooks/{d:%Y%m}/SKY_USDT-{d:%Y%m%d}00.csv.gz"
    return f"https://quote-saver.bycsi.com/orderbook/spot/SKYUSDT/{d}_SKYUSDT_ob200.data.zip"


def unpack_gate(payload, date_utc):
    gzip_reader = zlib.decompressobj(31)
    plain = gzip_reader.decompress(payload)
    # A row with an action other than set closes the initial full image.
    lines = plain.split(b"\n")
    bids, asks = [], []
    initial = None
    sequence = None
    for row in csv.reader(line.decode() for line in lines[:-1] if line.strip()):
        stamp, side, action, price, qty, update_id = [s.strip() for s in row[:6]]
        if action != "set":
            if not bids or not asks:
                raise ValueError("Incomplete opening set")
            break
        if initial is None:
            initial, sequence = D(stamp), update_id
        if D(stamp) != initial or update_id != sequence or side not in ("1", "2"):
            raise ValueError("Inconsistent opening snapshot")
        (bids if side == "2" else asks).append([price, qty])
    else:
        if not gzip_reader.eof or not bids or not asks:
            raise EOFError("Opening set continues beyond supplied prefix")
    return initial, sequence, bids, asks


def unpack_bybit(payload, date_utc):
    if payload[:4] != b"PK\x03\x04" or len(payload) < 30:
        raise ValueError("ZIP local header missing")
    method = int.from_bytes(payload[8:10], "little")
    filename_len, extra_len = struct.unpack("<HH", payload[26:30])
    start = 30 + filename_len + extra_len
    archive_member = payload[30:30+filename_len].decode()
    if "SKYUSDT" not in archive_member or str(date_utc) not in archive_member:
        raise ValueError("Unexpected ZIP member")
    if method == 8:
        plain = zlib.decompressobj(-15).decompress(payload[start:], 2_000_000)
    elif method == 0:
        plain = payload[start:]
    else:
        raise ValueError("Unsupported ZIP compression")
    line, sep, _ = plain.partition(b"\n")
    if not sep:
        raise EOFError("Opening line continues beyond supplied prefix")
    j = json.loads(line)
    if j["type"] != "snapshot" or j["data"]["s"] != "SKYUSDT" or j["topic"] != "orderbook.200.SKYUSDT":
        raise ValueError("Unexpected instrument or message type")
    return D(j["ts"])/1000, str(j["data"]["u"]), j["data"]["b"], j["data"]["a"]


def acquire(item):
    venue, d = item
    url = source_url(venue, d)
    record = dict(venue=venue, requested_utc=d.isoformat(), url=url,
                  fetched_utc=datetime.now(timezone.utc).isoformat(), status="unavailable")
    try:
        for size in (32768, 131072, 524288):
            for attempt in range(3):
                with get_session().get(url, headers={"Range": f"bytes=0-{size-1}"},
                                       timeout=(5, 16), stream=True) as response:
                    record["http"] = response.status_code
                    if response.status_code in (200, 206):
                        if response.status_code == 206 and not response.headers.get("content-range", "").startswith("bytes 0-"):
                            raise ValueError("Range did not start at byte zero")
                        payload = response.raw.read(size)
                        record.update(compressed_prefix_bytes=len(payload), prefix_sha256=hashlib.sha256(payload).hexdigest())
                        break
                    if response.status_code not in (429, 500, 502, 503, 504) or attempt == 2:
                        return record
                    time.sleep(1 + attempt)
            try:
                stamp, seq, bids, asks = (unpack_gate if venue == "gate" else unpack_bybit)(payload, d)
            except EOFError:
                continue
            snapshot_time = datetime.fromtimestamp(float(stamp), timezone.utc)
            if snapshot_time.date() != d:
                raise ValueError("Date mismatch")
            def normalize(levels, reverse):
                levels = [(D(p), D(q)) for p,q in levels if D(q) > 0]
                assert levels and all(p > 0 for p,q in levels) and len({p for p,q in levels}) == len(levels)
                return [[str(p), str(q)] for p,q in sorted(levels, reverse=reverse)]
            bids, asks = normalize(bids, True), normalize(asks, False)
            if D(bids[0][0]) >= D(asks[0][0]):
                raise ValueError("Crossed book")
            record.update(status="observed", timestamp=snapshot_time.isoformat(), sequence=seq, bids=bids, asks=asks)
            return record
        record["reason"] = "Opening snapshot exceeds maximum archived prefix"
    except (requests.RequestException, OSError, ValueError, AssertionError, zlib.error, KeyError) as e:
        record["reason"] = f"{type(e).__name__} {str(e)[:180]}"
    return record


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def write_cache(path, records):
    data = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        pending = Path(temp.name)
        try:
            temp.write(gzip.compress(data.encode(), mtime=0))
            temp.flush()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def bands(book, midpoint):
    bids = [(D(p), D(q)) for p,q in book["bids"]]
    result = {}
    for pct in CUTOFFS:
        floor = midpoint * (100-pct)/100
        hits = [(p,q) for p,q in bids if p >= floor]
        result[pct] = (sum(q for p,q in hits), sum(p*q for p,q in hits), bids[-1][0] <= floor)
    return result


def tables(records):
    single, paired = [], []
    groups = {}
    for r in records:
        if r["status"] != "observed":
            continue
        groups.setdefault(r["requested_utc"], []).append(r)
        mid = (D(r["bids"][0][0]) + D(r["asks"][0][0]))/2
        for pct, (qty, cash, reached) in bands(r, mid).items():
            single.append(dict(utc=r["timestamp"], venue=r["venue"], local_mid_usdt=mid,
                               marginal_drop_pct=pct, sky_sold=qty, proceeds_usdt=cash,
                               quoted_levels=len(r["bids"]), lowest_bid_usdt=r["bids"][-1][0], reached_floor=reached))
    for day, books in sorted(groups.items()):
        if {r["venue"] for r in books} != set(VENUES):
            continue
        times = [datetime.fromisoformat(r["timestamp"]) for r in books]
        lag = (max(times) - min(times)).total_seconds()
        if lag > 60:
            continue
        mid = statistics.median((D(r["bids"][0][0]) + D(r["asks"][0][0]))/2 for r in books)
        states = [bands(r, mid) for r in books]
        for pct in CUTOFFS:
            observations = [state[pct] for state in states]
            qty, cash, reached = map(sum, zip(*observations))
            paired.append(dict(date_utc=day, seconds_between_books=lag, shared_mid_usdt=mid, marginal_drop_pct=pct,
                               sky_sold=qty, proceeds_usdt=cash, books_reaching_floor=reached))
    write_csv(DEST/"venue_daily.csv", single)
    if paired:
        write_csv(DEST/"paired_daily.csv", paired)
    ledger = [{k:r.get(k) for k in ("venue","requested_utc","status","http","timestamp","fetched_utc",
                                      "compressed_prefix_bytes","prefix_sha256","url","reason")} for r in records]
    write_csv(DEST/"coverage.csv", ledger)
    summary = []
    for name, observations in [(v,[r for r in single if r["venue"]==v]) for v in VENUES] + [("bybit_and_gate",paired)]:
        for pct in CUTOFFS:
            rows = [r for r in observations if r["marginal_drop_pct"] == pct]
            if not rows:
                continue
            cash = [r["proceeds_usdt"] for r in rows]
            qty = [r["sky_sold"] for r in rows]
            dates = [r.get("utc",r.get("date_utc")) for r in rows]
            summary.append(dict(group=name, drop_pct=pct, snapshots=len(rows), first_utc=min(dates), last_utc=max(dates),
                                min_usdt=min(cash), median_usdt=statistics.median(cash), max_usdt=max(cash),
                                median_sky=statistics.median(qty),
                                all_books_reach_floor=sum(r.get("reached_floor",r.get("books_reaching_floor")==2) for r in rows)))
    write_csv(DEST/"summary.csv", summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true", help="Retrieve missing dates from the public spot archives")
    args = parser.parse_args()
    DEST.mkdir(parents=True, exist_ok=True)
    cache = DEST/"midnight_books.jsonl.gz"
    existing = [json.loads(line) for line in gzip.decompress(cache.read_bytes()).splitlines()] if cache.is_file() else []
    if args.collect:
        by_key = {(r["venue"], r["requested_utc"]): r for r in existing}
        days = [date(2025,11,19) + timedelta(days=n) for n in range(366)]
        work = [(venue,d) for d in days for venue in VENUES
                if by_key.get((venue,d.isoformat()),{}).get("status") != "observed"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            for i,r in enumerate(pool.map(acquire,work),1):
                by_key[(r["venue"],r["requested_utc"])] = r
                if i%100 == 0:
                    print(i, "of",len(work),flush=True)
        existing = [v for k,v in sorted(by_key.items(), key=lambda pair:(pair[0][1],pair[0][0]))]
        write_cache(cache,existing)
    if not existing:
        raise FileNotFoundError("Use --collect for the first capture.")
    tables(existing)
    print("Observed", sum(r["status"]=="observed" for r in existing), "of",len(existing),"venue dates",flush=True)


if __name__ == "__main__":
    main()
