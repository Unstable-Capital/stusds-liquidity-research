"""Free monthly SKY spot-depth samples from Tardis, without API keys or purchases.

Only streams through the first complete captured incremental_book_L2 snapshot.
Stops before reading the rest of each daily archive. Existing successful samples
are reused. Bands retain native quote currency and captured-depth censoring.
Run from repo root: PYTHONPATH=. .venv/bin/python scripts/sky_vendor_depth_history.py
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path
from statistics import median

import requests

getcontext().prec=60
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'data/history/sky-depth-2026-11-19/vendor'
DATES=['2025-12-01']+[f'2026-{m:02d}-01' for m in range(1,12)]
PAIRS=[('binance','SKYUSDT','USDT'),('coinbase','SKY-USD','USD')]
BANDS=[Decimal('.01'),Decimal('.02'),Decimal('.05'),Decimal('.10'),Decimal('.20')]
FIELDS=['exchange','symbol','timestamp','local_timestamp','is_snapshot','side','price','amount']


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path,value):
    path.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n')


def instant(micros):
    return datetime.fromtimestamp(int(micros)/1_000_000,timezone.utc).isoformat()


def metadata(exchange):
    path=OUT/f'{exchange}_metadata.json'
    if path.exists():return json.loads(path.read_text())
    url='https://api.tardis.dev/v1/exchanges/'+exchange
    r=requests.get(url,timeout=45);r.raise_for_status();x=r.json()
    selected={k:v for k,v in x.items() if k not in ['availableSymbols','datasets']}
    selected['availableSymbols']=[z for z in x['availableSymbols'] if 'SKY' in z['id'].upper()]
    selected['datasets']={**x['datasets'],'symbols':[z for z in x['datasets']['symbols'] if 'SKY' in z['id'].upper()]}
    result={'url':url,'retrieved_utc':utc(),'http_status':r.status_code,
      'response_sha256':hashlib.sha256(r.content).hexdigest(),'full_symbol_count':len(x['availableSymbols']),
      'response_selected':selected}
    save(path,result);return result


def fetch_snapshot(exchange,symbol,quote,date):
    stem=f'{exchange}_{symbol}_{date}'
    path=OUT/'samples'/f'{stem}.json';rawpath=OUT/'snapshots'/f'{stem}.csv.gz'
    if path.exists():
        old=json.loads(path.read_text())
        if old.get('complete_initial_snapshot') and rawpath.exists():return old
    year,month,day=date.split('-')
    url=f'https://datasets.tardis.dev/v1/{exchange}/incremental_book_L2/{year}/{month}/{day}/{symbol}.csv.gz'
    result={'exchange':exchange,'symbol':symbol,'quote_currency':quote,'archive_date':date,'url':url,
      'requested_utc':utc(),'authentication':'none','data_type':'incremental_book_L2',
      'scope':'Initial complete captured snapshot only. Other snapshots and intra-day updates are not downloaded.'}
    response=None
    try:
        response=requests.get(url,stream=True,timeout=(20,45))
        result['http_status']=response.status_code
        result['http_headers']={k:v for k,v in response.headers.items() if k.lower() in [
          'content-type','content-length','content-range','date','etag','x-md5','x-amz-meta-md5','last-modified']}
        result['redirect_statuses']=[r.status_code for r in response.history]
        if response.status_code!=200:
            result['error_body_prefix']=response.raw.read(4096).decode('utf-8',errors='replace')
            save(path,result);return result
        z=gzip.GzipFile(fileobj=response.raw,mode='rb')
        reader=csv.DictReader(io.TextIOWrapper(z,encoding='utf-8',newline=''))
        result['csv_fields']=reader.fieldnames
        assert reader.fieldnames==FIELDS
        rows=[];skipped=0;first_local=None;boundary=None
        for row in reader:
            assert row['exchange']==exchange and row['symbol']==symbol
            if not rows and row['is_snapshot']!='true':
                skipped+=1
                if skipped>1_000_000:raise ValueError('Too many rows preceding initial snapshot')
                continue
            if not rows:first_local=row['local_timestamp']
            if row['is_snapshot']!='true' or row['local_timestamp']!=first_local:
                boundary=row
                break
            rows.append(row)
            if len(rows)>100_000:raise ValueError('Initial snapshot unexpectedly large')
        result['compressed_body_bytes_consumed']=response.raw.tell()
        result['skipped_pre_snapshot_updates']=skipped
        result['boundary_row_after_snapshot']=boundary
        assert rows and boundary is not None
        assert {x['side'] for x in rows}=={'bid','ask'}
        result['complete_initial_snapshot']=True
        result['snapshot_rows']=len(rows)
        result['snapshot_exchange_timestamps_us']=sorted({x['timestamp'] for x in rows})
        result['snapshot_local_timestamp_us']=first_local
        result['snapshot_local_utc']=instant(first_local)
        result['snapshot_exchange_utc_first']=instant(rows[0]['timestamp'])
        result['full_archive_checksum_verified']=False
        result['checksum_note']='Streaming intentionally stops after first snapshot. Full-file MD5 and gzip footer are not validated.'
        buf=io.StringIO(newline='');writer=csv.DictWriter(buf,FIELDS,lineterminator='\n');writer.writeheader();writer.writerows(rows)
        encoded=buf.getvalue().encode();compressed=gzip.compress(encoded,mtime=0)
        rawpath.write_bytes(compressed)
        result['extracted_snapshot_path']=str(rawpath.relative_to(ROOT))
        result['extracted_csv_sha256']=hashlib.sha256(encoded).hexdigest()
        result['extracted_gzip_sha256']=hashlib.sha256(compressed).hexdigest()
        result['extracted_gzip_bytes']=len(compressed)
    except (requests.RequestException,OSError,ValueError,AssertionError) as error:
        result['error_type']=type(error).__name__
        result['error_message']=str(error)[:300] if not isinstance(error,requests.RequestException) else 'Public archive request failed'
    finally:
        if response is not None:response.close()
    result['completed_utc']=utc()
    save(path,result)
    print(stem,result.get('http_status'),result.get('snapshot_rows'),result.get('error_type'),flush=True)
    return result


def ordinary_day_probe(exchange,symbol,date='2026-11-18'):
    url=f'https://datasets.tardis.dev/v1/{exchange}/incremental_book_L2/{date.replace("-","/")}/{symbol}.csv.gz'
    x={'url':url,'exchange':exchange,'symbol':symbol,'date':date,'retrieved_utc':utc(),'authentication':'none'}
    try:
        with requests.get(url,stream=True,timeout=(20,30)) as r:
            x['http_status']=r.status_code
            prefix=r.raw.read(4096)
            x['bytes_read']=len(prefix)
            if r.status_code==200:
                x['body_prefix_hex']=prefix[:32].hex()
            else:x['body_prefix']=prefix.decode('utf-8',errors='replace')
    except requests.RequestException as e:x['error_type']=type(e).__name__
    save(OUT/f'{exchange}_ordinary_day_probe.json',x);return x


def summarize(samples):
    rows=[];snapshots=[]
    for s in samples:
        if not s.get('complete_initial_snapshot'):continue
        with gzip.open(ROOT/s['extracted_snapshot_path'],'rt') as f:
            raw=list(csv.DictReader(f))
        bidmap={};askmap={}
        for q in raw:
            mapping=bidmap if q['side']=='bid' else askmap
            p,a=Decimal(q['price']),Decimal(q['amount'])
            if a>0:mapping[p]=a
            elif p in mapping:del mapping[p]
        bids=sorted(bidmap.items(),reverse=True);asks=sorted(askmap.items())
        assert bids and asks and bids[0][0]<asks[0][0]
        mid=(bids[0][0]+asks[0][0])/2
        common={k:s[k] for k in ['exchange','symbol','quote_currency','archive_date','snapshot_local_utc','snapshot_local_timestamp_us','snapshot_exchange_utc_first']}
        snapshots.append({**common,'bid_levels':len(bids),'ask_levels':len(asks),
          'best_bid':float(bids[0][0]),'best_ask':float(asks[0][0]),'midpoint':float(mid),
          'deepest_bid':float(bids[-1][0]),'highest_ask':float(asks[-1][0]),
          'captured_bid_tokens':float(sum(a for _,a in bids)),'captured_bid_value_quote':float(sum(p*a for p,a in bids)),
          'compressed_bytes_consumed':s['compressed_body_bytes_consumed']})
        for h in BANDS:
            floor=mid*(1-h);ceiling=mid*(1+h)
            withinbid=[(p,a) for p,a in bids if p>=floor]
            withinask=[(p,a) for p,a in asks if p<=ceiling]
            tokens=sum((a for _,a in withinbid),Decimal(0));proceeds=sum((p*a for p,a in withinbid),Decimal(0))
            # Capacity at an average-price discount budget may extend beyond the
            # terminal-price band. Fractional final level preserves the budget.
            avgtokens=Decimal(0);avgproceeds=Decimal(0);reached=False;last=None
            for price,amount in bids:
                surplus=avgproceeds-floor*avgtokens
                if price<floor and surplus-(floor-price)*amount<0:
                    take=max(Decimal(0),surplus/(floor-price))
                    avgtokens+=take;avgproceeds+=price*take;last=price;reached=True;break
                avgtokens+=amount;avgproceeds+=price*amount;last=price
            rows.append({**common,'band_percent':float(h*100),'reference_midpoint':float(mid),
              'terminal_price_floor':float(floor),'bid_tokens_within_terminal_band':float(tokens),
              'bid_proceeds_quote_within_terminal_band':float(proceeds),
              'bid_band_vwap':float(proceeds/tokens) if tokens else None,
              'bid_terminal_band_complete_in_captured_book':bids[-1][0]<=floor,
              'ask_tokens_within_terminal_band':float(sum((a for _,a in withinask),Decimal(0))),
              'ask_cost_quote_within_terminal_band':float(sum((p*a for p,a in withinask),Decimal(0))),
              'ask_terminal_band_complete_in_captured_book':asks[-1][0]>=ceiling,
              'max_sell_tokens_at_average_discount':float(avgtokens),
              'max_sell_proceeds_quote_at_average_discount':float(avgproceeds),
              'average_discount_capacity_censored_by_captured_depth':not reached,
              'average_budget_terminal_price':float(last) if last else None})
    for name,data in [('monthly_snapshots.csv',snapshots),('monthly_depth_bands.csv',rows)]:
        if data:
            with (OUT/name).open('w',newline='') as f:
                w=csv.DictWriter(f,list(data[0]));w.writeheader();w.writerows(data)
    statistics=[]
    for exchange,symbol,quote in PAIRS:
        for h in BANDS:
            subset=[r for r in rows if r['exchange']==exchange and r['band_percent']==float(h*100)]
            if not subset:continue
            item={'exchange':exchange,'symbol':symbol,'quote_currency':quote,
              'band_percent':float(h*100),'sample_count':len(subset),
              'average_capacity_censored_samples':sum(r['average_discount_capacity_censored_by_captured_depth'] for r in subset)}
            for key in ['bid_proceeds_quote_within_terminal_band','max_sell_proceeds_quote_at_average_discount']:
                values=[r[key] for r in subset]
                item.update({key+'_min':min(values),key+'_median':median(values),key+'_max':max(values)})
            statistics.append(item)
    if statistics:
        with (OUT/'monthly_band_statistics.csv').open('w',newline='') as f:
            writer=csv.DictWriter(f,list(statistics[0]));writer.writeheader();writer.writerows(statistics)
    summary={'target_window_start':'2025-11-19','target_window_end':'2026-11-19','dates':DATES,
      'requested_samples':len(samples),'successful_samples':len(snapshots),
      'samples_by_exchange':{e:sum(s['exchange']==e for s in snapshots) for e,_,_ in PAIRS},
      'snapshot_rows_total':sum(s.get('snapshot_rows',0) for s in samples),
      'downloaded_compressed_prefix_bytes':sum(s.get('compressed_body_bytes_consumed',0) for s in samples),
      'terminal_bid_bands_censored':sum(not r['bid_terminal_band_complete_in_captured_book'] for r in rows),
      'terminal_ask_bands_censored':sum(not r['ask_terminal_band_complete_in_captured_book'] for r in rows),
      'average_discount_bands_censored':sum(r['average_discount_capacity_censored_by_captured_depth'] for r in rows),
      'failures':[s for s in samples if not s.get('complete_initial_snapshot')],
      'units':'SKY base quantity and native USDT or USD quote quantity. Fees, USDT/USD basis and funding/deposit access are excluded.',
      'scope':'One initial captured L2 snapshot per monthly free day, not daily/hourly or continuous year depth. Terminal bands and average-price capacity are distinct.'}
    save(OUT/'summary.json',summary);print(json.dumps(summary,indent=2),flush=True)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--one',action='store_true');ap.add_argument('--summarize',action='store_true');args=ap.parse_args()
    (OUT/'samples').mkdir(parents=True,exist_ok=True);(OUT/'snapshots').mkdir(parents=True,exist_ok=True)
    if args.summarize:
        samples=[json.loads(f.read_text()) for f in sorted((OUT/'samples').glob('*.json'))]
    else:
        for e,_,_ in PAIRS:metadata(e)
        jobs=[(e,s,q,d) for e,s,q in PAIRS for d in (DATES[:1] if args.one else DATES)]
        with ThreadPoolExecutor(max_workers=4) as pool:samples=list(pool.map(lambda j:fetch_snapshot(*j),jobs))
        if not args.one:
            for e,s,_ in PAIRS:ordinary_day_probe(e,s)
    summarize(samples)


if __name__=='__main__':main()
