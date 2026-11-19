#!/usr/bin/env python3
"""Sample one official SKY-USDT L2 snapshot per UTC day without full archives.

The listing API is public. Byte ranges retrieve only a gzip/tar prefix, and the
first complete action=snapshot record is retained verbatim. No orders are sent.
"""
import argparse
import csv
import hashlib
import io
import json
import tarfile
import time
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, getcontext
from pathlib import Path
from statistics import median
from urllib.parse import urlparse

import requests

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"data/history/sky-depth-2026-11-19/okx"
API="https://www.okx.com/api/v5/public/market-data-history"
DOC="https://www.okx.com/docs-v5/en/#public-data-rest-api-get-historical-market-data"
START=date(2025,11,19)
END=date(2026,11,18)
D=Decimal
getcontext().prec=50
BANDS=[D(x)/100 for x in [1,2,5,10,20]]


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,default=str)+"\n")


def write_csv(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    if not rows:
        path.write_text("")
        return
    with path.open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def dates(start=START,end=END):
    return [start+timedelta(days=i) for i in range((end-start).days+1)]


def ms(day):
    return int(datetime.combine(day,datetime.min.time(),timezone.utc).timestamp()*1000)


def get_listing(module,start,end):
    path=OUT/"listings"/f"module{module}_{start}_{end}.json"
    if path.exists():
        envelope=json.loads(path.read_text())
        if envelope.get("http_status")==200 and envelope.get("response",{}).get("code")=="0":
            return envelope
    params=dict(module=str(module),instType="SPOT",instIdList="SKY-USDT",dateAggrType="daily",begin=str(ms(start)),end=str(ms(end)))
    for attempt in range(3):
        retrieved=utcnow()
        try:
            r=requests.get(API,params=params,timeout=(10,35))
            try:
                body=r.json()
            except ValueError:
                body=dict(non_json_body=r.text[:2000])
            envelope=dict(retrieved_utc=retrieved,url=r.url,params=params,http_status=r.status_code,
                          headers=dict(r.headers),response_sha256=sha(r.content),response=body)
            write_json(path,envelope)
            if r.status_code==200 and body.get("code")=="0":
                time.sleep(.45)
                return envelope
        except requests.RequestException as e:
            envelope=dict(retrieved_utc=retrieved,url=API,params=params,error=type(e).__name__)
            write_json(path,envelope)
        time.sleep(attempt+1)
    return envelope


def archive_entries(envelope,module):
    records=[]
    for group in envelope.get("response",{}).get("data",[]):
        for detail in group.get("details",[]):
            assert detail["instId"]=="SKY-USDT" and detail["instType"]=="SPOT"
            for f in detail.get("groupDetails",[]):
                day=datetime.fromtimestamp(int(f["dateTs"])/1000,timezone.utc).date()
                assert urlparse(f["url"]).hostname=="static.okx.com"
                assert f["filename"].startswith("SKY-USDT-L2orderbook-")
                records.append(dict(**f,day=str(day),module=module,max_levels=5000 if module==5 else 400,
                                    listed_for_requested_day=True,source_discovery="official_listing_api",
                                    listing_url=envelope["url"],listing_retrieved_utc=envelope["retrieved_utc"]))
    return records


def discover(start,end):
    available={}
    for first in dates(start,end)[::10]:
        last=min(first+timedelta(days=9),end)
        for entry in archive_entries(get_listing(5,first,last),5):
            if start<=date.fromisoformat(entry["day"])<=end:
                available[entry["day"]]=entry
        print(f"listing through {last}: {len(available)} available days",flush=True)
    # A missing deep archive can still have a shallower official snapshot.
    for day in dates(start,end):
        if str(day) not in available:
            for entry in archive_entries(get_listing(4,day,day),4):
                if entry["day"]==str(day):
                    available[str(day)]=entry
    # The official CDN can publish a file before the listing API includes it.
    # Probe only missing dates within ten days of a listed predecessor.
    for day in dates(start,end):
        if str(day) in available:
            continue
        predecessors=[d for d,e in available.items() if e.get("listed_for_requested_day") and
                      0<(day-date.fromisoformat(d)).days<=10]
        if not predecessors:
            continue
        previous_day=max(predecessors)
        witness=available[previous_day]
        url=witness["url"].replace(previous_day.replace("-",""),str(day).replace("-","")).replace(previous_day,str(day))
        probe_path=OUT/"probes"/("unlisted_"+str(day)+".json")
        prefix_path=OUT/"probes"/("unlisted_"+str(day)+".prefix.bin")
        try:
            if probe_path.exists() and prefix_path.exists():
                probe=json.loads(probe_path.read_text())
                assert probe["url"]==url
                prefix=prefix_path.read_bytes()
            else:
                with requests.get(url,headers={"Range":"bytes=0-16383","Accept-Encoding":"identity"},stream=True,timeout=(10,30)) as r:
                    prefix=r.raw.read(16384)
                    probe=dict(retrieved_utc=utcnow(),url=url,http_status=r.status_code,headers=dict(r.headers),read_bytes=len(prefix),
                               source="Predictable official CDN URL from listed predecessor, checked independently")
                    write_json(probe_path,probe)
                    prefix_path.write_bytes(prefix)
            if probe["http_status"] not in [200,206]:
                continue
            record,_,_=extract_first_snapshot(prefix)
            validate_snapshot(record,str(day),witness["max_levels"])
            total=probe["headers"].get("Content-Range","").split("/")[-1]
            available[str(day)]=dict(filename=url.rsplit("/",1)[1],dateTs=str(ms(day)),
                                    sizeMB=str(D(total)/1024**2) if total.isdigit() else "",url=url,day=str(day),
                                    module=witness["module"],max_levels=witness["max_levels"],listed_for_requested_day=False,
                                    source_discovery="official_CDN_inferred_URL_independently_verified_snapshot",
                                    inference_witness_archive=witness["url"],listing_url=None,listing_retrieved_utc=None,
                                    discovery_probe=str(probe_path.relative_to(ROOT)))
            print(f"CDN validates unlisted archive {day}",flush=True)
        except (requests.RequestException,AssertionError,ValueError,EOFError,tarfile.ReadError,zlib.error) as e:
            write_json(OUT/"probes"/("unlisted_"+str(day)+"_validation_error.json"),dict(url=url,error=type(e).__name__+": "+str(e)))
    write_json(OUT/"archive_index.json",dict(requested_start=str(start),requested_end=str(end),archives=available))
    return available


def extract_first_snapshot(prefix):
    expanded=zlib.decompressobj(16+zlib.MAX_WBITS).decompress(prefix,16*1024*1024)
    # Stream mode can read the beginning of an incomplete tar member safely.
    with tarfile.open(fileobj=io.BytesIO(expanded),mode="r|") as archive:
        for member in archive:
            if not member.isfile():
                continue
            stream=archive.extractfile(member)
            line_number=0
            while True:
                line=stream.readline()
                if not line or not line.endswith(b"\n"):
                    raise EOFError("Prefix ends before a complete snapshot")
                line_number+=1
                record=json.loads(line)
                if record.get("action")=="snapshot":
                    return record,line,dict(tar_member=member.name,tar_member_size=member.size,
                                            record_line_number=line_number,decompressed_prefix_bytes=len(expanded))
    raise ValueError("No snapshot in archive prefix")


def validate_snapshot(record,day,max_levels):
    assert record["instId"]=="SKY-USDT" and record["action"]=="snapshot"
    ts=int(record["ts"])
    assert ms(date.fromisoformat(day))<=ts<ms(date.fromisoformat(day)+timedelta(days=1))
    bids=[(D(row[0]),D(row[1])) for row in record["bids"]]
    asks=[(D(row[0]),D(row[1])) for row in record["asks"]]
    assert 0<len(bids)<=max_levels and 0<len(asks)<=max_levels
    assert all(p>0 and q>0 for p,q in bids+asks)
    assert all(a[0]>b[0] for a,b in zip(bids,bids[1:]))
    assert all(a[0]<b[0] for a,b in zip(asks,asks[1:]))
    assert bids[0][0]<asks[0][0],"Crossed/locked snapshot requires separate treatment"
    return bids,asks


def fetch_snapshot(entry):
    day=entry["day"]
    path=OUT/"snapshots"/(day+".json")
    meta_path=OUT/"provenance"/(day+".json")
    prefix_path=OUT/"prefixes"/(day+".gzip-prefix.bin")
    if path.exists() and meta_path.exists():
        record=json.loads(path.read_text())
        meta=json.loads(meta_path.read_text())
        if meta.get("status")=="valid_snapshot":
            validate_snapshot(record,day,entry["max_levels"])
            assert sha(path.read_bytes())==meta["snapshot_sha256"]
            if any(meta.get(key)!=value for key,value in entry.items()):
                meta.update(entry)
                write_json(meta_path,meta)
            return meta
    attempts=[]
    for nbytes in [16384,65536,262144,1048576,4194304]:
        for retry in range(3):
            started=utcnow()
            try:
                headers={"Range":f"bytes=0-{nbytes-1}","Accept-Encoding":"identity"}
                with requests.get(entry["url"],headers=headers,stream=True,timeout=(10,35)) as r:
                    prefix=r.raw.read(nbytes)
                    attempt=dict(retrieved_utc=started,http_status=r.status_code,request_headers=headers,
                                 response_headers=dict(r.headers),read_bytes=len(prefix),prefix_sha256=sha(prefix))
                    attempts.append(attempt)
                    if r.status_code not in [200,206]:
                        raise ValueError("Archive HTTP"+str(r.status_code))
                    if r.status_code==206:
                        assert r.headers.get("Content-Range","").startswith("bytes 0-")
                try:
                    record,line,info=extract_first_snapshot(prefix)
                except (EOFError,tarfile.ReadError,zlib.error,ValueError) as e:
                    attempts[-1]["parse_error"]=type(e).__name__+": "+str(e)
                    break
                validate_snapshot(record,day,entry["max_levels"])
                path.parent.mkdir(parents=True,exist_ok=True)
                prefix_path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(line)
                prefix_path.write_bytes(prefix)
                meta=dict(**entry,status="valid_snapshot",snapshot_sha256=sha(line),snapshot_bytes=len(line),
                          snapshot_path=str(path.relative_to(ROOT)),prefix_path=str(prefix_path.relative_to(ROOT)),
                          snapshot_utc=datetime.fromtimestamp(int(record["ts"])/1000,timezone.utc).isoformat(),
                          snapshot_timestamp_ms=int(record["ts"]),offset_from_midnight_ms=int(record["ts"])-ms(date.fromisoformat(day)),
                          full_gzip_crc_verified=False,first_complete_snapshot=True,
                          prefix_validation="HTTPS range response, tar header, complete JSON, identity/date/order/quantity checks; full archive CRC is not read",
                          attempts=attempts,**info)
                write_json(meta_path,meta)
                return meta
            except (requests.RequestException,AssertionError,ValueError) as e:
                attempts.append(dict(retrieved_utc=started,error=type(e).__name__+": "+str(e)))
                if retry<2:
                    time.sleep(retry+1)
    meta=dict(**entry,status="fetch_or_validation_failed",attempts=attempts)
    write_json(meta_path,meta)
    return meta


def depth_rows(meta):
    record=json.loads((ROOT/meta["snapshot_path"]).read_text())
    bids,asks=validate_snapshot(record,meta["day"],meta["max_levels"])
    mid=(bids[0][0]+asks[0][0])/2
    rows=[]
    for band in BANDS:
        cutoff=mid*(1-band)
        eligible=[(p,q) for p,q in bids if p>=cutoff]
        quantity=sum((q for p,q in eligible),D(0))
        proceeds=sum((p*q for p,q in eligible),D(0))
        avg=proceeds/quantity if quantity else None
        complete=bids[-1][0]<=cutoff
        rows.append(dict(day=meta["day"],snapshot_utc=meta["snapshot_utc"],timestamp_ms=record["ts"],
                         offset_from_midnight_ms=meta["offset_from_midnight_ms"],module=meta["module"],
                         native_quote="USDT",reference="same_snapshot_best_bid_ask_midpoint",midpoint_usdt=mid,
                         best_bid_usdt=bids[0][0],best_ask_usdt=asks[0][0],spread_bps=(asks[0][0]-bids[0][0])/mid*10000,
                         marginal_band_pct=band*100,cutoff_usdt=cutoff,cumulative_sky=quantity,gross_proceeds_usdt=proceeds,
                         proceeds_usdt_after_assumed_10bps=proceeds*D(".999"),
                         average_sell_price_usdt=avg,average_discount_to_midpoint_pct=(1-avg/mid)*100 if avg else None,
                         last_included_bid_usdt=eligible[-1][0] if eligible else None,
                         recorded_bid_levels=len(bids),recorded_ask_levels=len(asks),included_bid_levels=len(eligible),
                         deepest_recorded_bid_usdt=bids[-1][0],bid_level_cap=meta["max_levels"],
                         bid_book_at_level_cap=len(bids)==meta["max_levels"],
                         band_depth_complete=complete,coverage="band_reached" if complete else "lower_bound_band_not_reached",
                         snapshot_sha256=meta["snapshot_sha256"],archive_url=meta["url"]))
    return rows


def make_outputs(start,end,available,metas):
    rows=[]
    coverage=[]
    for day in dates(start,end):
        name=str(day)
        meta=metas.get(name)
        if meta and meta["status"]=="valid_snapshot":
            day_rows=depth_rows(meta)
            rows.extend(day_rows)
            coverage.append(dict(day=name,status="valid_snapshot",snapshot_utc=meta["snapshot_utc"],
                                 offset_from_midnight_ms=meta["offset_from_midnight_ms"],module=meta["module"],
                                 all_bands_reached=all(r["band_depth_complete"] for r in day_rows),
                                 archive_url=meta["url"]))
        else:
            coverage.append(dict(day=name,status="no_archive_listed" if name not in available else "fetch_or_validation_failed"))
    write_csv(OUT/"daily_depth.csv",rows)
    write_csv(OUT/"coverage.csv",coverage)
    stats=[]
    for band in BANDS:
        selected=[r for r in rows if r["marginal_band_pct"]==band*100]
        if not selected:
            continue
        minimum=min(selected,key=lambda r:r["gross_proceeds_usdt"])
        maximum=max(selected,key=lambda r:r["gross_proceeds_usdt"])
        stats.append(dict(marginal_band_pct=band*100,observations=len(selected),complete_observations=sum(r["band_depth_complete"] for r in selected),
                          first_day=selected[0]["day"],first_gross_usdt=selected[0]["gross_proceeds_usdt"],
                          last_day=selected[-1]["day"],last_gross_usdt=selected[-1]["gross_proceeds_usdt"],
                          median_gross_usdt=median(r["gross_proceeds_usdt"] for r in selected),
                          minimum_day=minimum["day"],minimum_gross_usdt=minimum["gross_proceeds_usdt"],
                          maximum_day=maximum["day"],maximum_gross_usdt=maximum["gross_proceeds_usdt"]))
    write_csv(OUT/"depth_summary.csv",stats)
    monthly=[]
    for month in sorted({r["day"][:7] for r in rows}):
        for band in BANDS:
            selected=[r for r in rows if r["day"].startswith(month) and r["marginal_band_pct"]==band*100]
            monthly.append(dict(month=month,marginal_band_pct=band*100,samples=len(selected),
                                median_gross_usdt=median(r["gross_proceeds_usdt"] for r in selected),
                                median_cumulative_sky=median(r["cumulative_sky"] for r in selected)))
    write_csv(OUT/"monthly_medians.csv",monthly)
    summary=dict(generated_utc=utcnow(),requested_start=str(start),requested_end=str(end),requested_days=len(coverage),
                 valid_days=sum(r["status"]=="valid_snapshot" for r in coverage),
                 directly_listed_days=sum(e.get("listed_for_requested_day",True) for e in available.values()),
                 unlisted_official_cdn_days=[d for d,e in available.items() if not e.get("listed_for_requested_day",True)],
                 gaps=[r for r in coverage if r["status"]!="valid_snapshot"],
                 maximum_midnight_offset_ms=max((m["offset_from_midnight_ms"] for m in metas.values() if m["status"]=="valid_snapshot"),default=None),
                 requested_instrument="SKY-USDT",venue="OKX",instrument_type="SPOT",
                 reference="Each snapshot's own (best bid+best ask)/2",quote_currency="USDT",quote_currency_converted=False,
                 fee_sensitivity_bps=10,fee_sensitivity_is_actual_account_fee=False,
                 source_docs=[DOC,"https://www.okx.com/historical-data","https://www.okx.com/en-us/help/okx-completed-mkr-token-migration"],statistics=stats,
                 stored_compressed_prefix_bytes=sum(p.stat().st_size for p in (OUT/"prefixes").glob("*.bin")),
                 caveats=["One daily snapshot of one exchange does not measure the daily minimum or maximum or aggregate CEX depth.",
                          "Only displayed bid liquidity in OKX's published spot L2 archive is measured. Orders can be cancelled and may not fill.",
                          "A cutoff not reached by the retained bids is explicitly a lower bound.",
                          "USDT proceeds are native quote units. No historical USD peg or FX conversion is assumed.",
                          "Partial archive reads cannot verify the full gzip CRC. Saved snapshot bytes and range prefixes have SHA256 hashes."])
    write_json(OUT/"summary.json",summary)
    if rows:
        make_plot(rows)
    return summary


def make_plot(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd
    frame=pd.DataFrame(rows)
    frame["time"]=pd.to_datetime(frame["timestamp_ms"].astype("int64"),unit="ms",utc=True)
    fig,axes=plt.subplots(2,1,figsize=(12,8),sharex=True,gridspec_kw={"height_ratios":[1,2]})
    daily=frame[frame.marginal_band_pct==D(1)]
    axes[0].plot(daily.time,daily.midpoint_usdt.astype(float),color="#23395d",linewidth=1)
    axes[0].set_ylabel("SKY midpoint (USDT)")
    for b in [1,2,5,10,20]:
        selected=frame[frame.marginal_band_pct==D(b)]
        axes[1].plot(selected.time,selected.gross_proceeds_usdt.astype(float)/1000,label=f"{b}% marginal cutoff",linewidth=1)
        incomplete=selected[~selected.band_depth_complete]
        axes[1].scatter(incomplete.time,incomplete.gross_proceeds_usdt.astype(float)/1000,marker="v",s=20,color="black")
    axes[1].set_ylabel("Visible sell proceeds (thousand USDT)")
    axes[1].legend(loc="upper left",ncol=2,fontsize=9)
    for ax in axes:
        ax.grid(alpha=.2)
    fig.suptitle("OKX SKY-USDT daily opening snapshots\nVisible bid depth within each local midpoint band")
    fig.text(.02,.015,"Native USDT. One snapshot per day. Missing dates are omitted. Downward markers denote lower bounds.",fontsize=9)
    fig.tight_layout(rect=(0,.04,1,.95))
    fig.savefig(OUT/"daily_depth.png",dpi=180)
    plt.close(fig)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start",type=date.fromisoformat,default=START)
    parser.add_argument("--end",type=date.fromisoformat,default=END)
    parser.add_argument("--workers",type=int,default=6)
    parser.add_argument("--analyze-only",action="store_true")
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    if args.analyze_only:
        available=json.loads((OUT/"archive_index.json").read_text())["archives"]
    else:
        available=discover(args.start,args.end)
    metas={}
    if not args.analyze_only:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures={pool.submit(fetch_snapshot,entry):day for day,entry in available.items()}
            for count,future in enumerate(as_completed(futures),1):
                day=futures[future]
                try:
                    metas[day]=future.result()
                except Exception as e:
                    metas[day]=dict(day=day,status="fetch_or_validation_failed",error=type(e).__name__+": "+str(e))
                    write_json(OUT/"provenance"/(day+".json"),metas[day])
                if count%20==0 or count==len(futures):
                    print(f"snapshots {count}/{len(futures)} valid={sum(m['status']=='valid_snapshot' for m in metas.values())}",flush=True)
    else:
        metas={p.stem:json.loads(p.read_text()) for p in (OUT/"provenance").glob("*.json")}
    summary=make_outputs(args.start,args.end,available,metas)
    print(json.dumps(summary,indent=2,default=str))


if __name__=="__main__":
    main()
