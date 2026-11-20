"""Offline inventory of the retained market-depth evidence. Does not collect books."""
import collections
import csv
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
HIST = 'data/history/sky-depth-2026-11-19/'
SHORT = 'data/history/stusds-shortages-2026-11-19/'
inventory, sources, checks = [], {}, {}


def read(name):
    path = ROOT / name
    sources[name] = {'bytes': path.stat().st_size,
                     'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    with (gzip.open(path, 'rt') if name.endswith('.gz') else path.open()) as stream:
        rows = list(csv.DictReader(stream))
    sources[name]['rows'] = len(rows)
    return rows


def add(asset, venue, pair, cadence, times, count, measure, native, evidence,
        limits='', scope='historical time series'):
    inventory.append(dict(asset=asset, venue=venue, pair=pair, scope=scope,
                          cadence=cadence, first_observation=min(times),
                          last_observation=max(times), observations=count,
                          measure=measure, native_receipt=native,
                          limitations=limits, evidence_path=evidence))


bands = '1,2,5,10,20% marginal sale-price floors'
name = HIST + 'okx/daily_depth.csv'
rows = read(name)
times = sorted({r['snapshot_utc'] for r in rows})
assert len(rows) == 1825 and len(times) == 365
assert all(r['band_depth_complete'] == 'True' for r in rows)
add('SKY', 'OKX', 'SKY-USDT', 'one opening snapshot/day near 00:00 UTC', times,
    len(times), bands, 'USDT', name, 'All five bands reached. Recorded bids 130–483; archive cap 5,000.')
checks['okx_incomplete_bands'] = 0

name = HIST + 'spot-archives/venue_daily.csv'
rows = read(name)
coverage = read(HIST + 'spot-archives/coverage.csv')
for venue, expected in [('gate', 363), ('bybit', 365)]:
    rr = [r for r in rows if r['venue'] == venue]
    times = sorted({r['utc'] for r in rr})
    assert len(times) == expected
    missing = [r['requested_utc'] for r in coverage
               if r['venue'] == venue and r['status'] != 'observed']
    incomplete = dict(collections.Counter(r['marginal_drop_pct'] for r in rr
                                         if r['reached_floor'] == 'False'))
    checks[venue] = dict(missing_days=missing, incomplete_by_local_band=incomplete,
                        min_bid_levels=min(int(r['quoted_levels']) for r in rr),
                        max_bid_levels=max(int(r['quoted_levels']) for r in rr))
    add('SKY', venue.title(), 'SKY_USDT' if venue == 'gate' else 'SKYUSDT',
        'one opening snapshot/day near 00:00 UTC', times, len(times), bands,
        'USDT', name, f'Missing requested days {missing}; incomplete local bands {incomplete}.')

name = HIST + 'vendor/monthly_depth_bands.csv'
rows = read(name)
snapshots = read(HIST + 'vendor/monthly_snapshots.csv')
for venue in ['binance', 'coinbase']:
    rr = [r for r in rows if r['exchange'] == venue]
    ss = [r for r in snapshots if r['exchange'] == venue]
    assert len(ss) == 12 and len(rr) == 60
    assert all(r['bid_terminal_band_complete_in_captured_book'] == 'True' for r in rr)
    add('SKY', venue.title(), ss[0]['symbol'],
        'first-of-month opening snapshot only; Tardis L2 archive',
        [r['snapshot_local_utc'] for r in ss], len(ss), bands,
        ss[0]['quote_currency'], name,
        'All five marginal bands reached. No intervening daily or hourly observations.')

name = HIST + 'matched/daily.csv'
rows = read(name)
times = sorted({r['date_utc'] for r in rows})
assert len(times) == 362 and len(rows) == 1810
checks['daily_matched_complete_dates_by_band'] = {
    b: sum(r['cex_books_reaching_floor'] == '3' for r in rows if r['drop_pct'] == b)
    for b in ['1', '2', '5', '10', '20']}
add('SKY', 'OKX + Gate + Bybit + Uniswap V2', 'three SKY/USDT books + SKY/USDS',
    'matched midnight daily cohort', times, len(times), bands,
    'USDT + USDS, separately marked to USD', name,
    'No Nov7–9 or Nov19,2026. Common median CEX USD midpoint. V3 excluded. Wider truncated bands are lower bounds.',
    'combined historical cohort; overlaps constituent data')

name = HIST + 'monthly-extended/venue_bands.csv'
rows = read(name)
times = sorted({r['date_utc'] for r in rows})
assert len(times) == 12 and len(rows) == 360
checks['monthly_lower_bound_venue_rows_by_band'] = dict(collections.Counter(
    r['drop_pct'] for r in rows if r['is_captured_lower_bound'] == 'True'))
add('SKY', 'five CEXs + Uniswap V2', 'adds Binance SKY/USDT and Coinbase SKY/USD',
    'matched first-of-month midnight cohort', times, len(times), bands,
    'USDT + USD + USDS, separately marked to USD', name,
    'Bybit truncated at10% on4dates and20% on10dates. V3 excluded. Monthly points do not fill daily gaps.',
    'combined historical cohort; overlaps constituent data')

name = HIST + 'v2/hourly_bands.csv.gz'
rows = read(name)
assert len(rows) == 8761
add('SKY', 'Uniswap V2 Ethereum', 'SKY/USDS 0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c',
    'hourly; 03:37:11UTC endpoint grid', [r['target_utc'] for r in rows], len(rows),
    bands + '; both reserves', 'USDS', name,
    'Local pool midpoint; fee-inclusive curve solution. Midnight cohort states are separately sampled.')
name = HIST + 'secondary-dex/daily_bands.csv'
rows = read(name)
times = sorted({r['target_utc'] for r in rows})
assert len(times) == 366 and len(rows) == 1830 and all(r['status'] == 'verified' for r in rows)
add('SKY', 'Uniswap V3 Ethereum', 'SKY/WETH 0.30% 0x764510ab1d39cf300e7abe8f5b8977d18f290628',
    'daily at03:37:11UTC targets', times, len(times), bands, 'WETH', name,
    'USD column marks WETH with Chainlink; it is not executed stablecoin output. Local first-hop marginal floor.')
name = SHORT + 'sky/hourly_collateral_depth.csv.gz'
rows = read(name)
assert len(rows) == 8761
add('SKY', 'Uniswap V2 and V3 Ethereum', 'SKY/USDS; SKY/WETH0.30% -> WETH/USDC0.05%',
    'hourly on same block grid as stUSDS', [r['target_utc'] for r in rows], len(rows),
    '2% and20% marginal floors; reserves and active liquidity', 'USDS; WETH; onward USDC', name,
    'V3 floor is measured on SKY/WETH first hop. Onward USDC uses actual fee/impact quote. Independent route states.')

name = SHORT + 'secondary/hourly_quotes.csv'
rows = read(name)
creation_name = 'data/raw/dex_creation_boundaries.json'
creation = json.loads((ROOT / creation_name).read_text())
checks['curve_creation'] = creation
for venue, address, pair, expected in [
    ('main', '0x2c7c98a3b1582d83c43987202aeff638312478ae', 'stUSDS/USDS', 8506),
    ('secondary', '0xb0cefac820228827a3f40deedbca88d5de44bca9', 'stUSDS/sUSDS', 8528)]:
    good = [r for r in rows if r[venue + '_100000_status'] == 'quoted']
    assert len(good) == expected
    status = dict(collections.Counter(r[venue + '_100000_status'] for r in rows))
    checks[venue + '_curve_status'] = status
    stamp = dt.datetime.fromtimestamp(creation[address]['timestamp'], dt.timezone.utc).isoformat()
    add('stUSDS', 'Curve Ethereum ' + venue, pair + ' ' + address,
        'hourly, missing before deployment', [r['target_utc'] for r in good], len(good),
        'sell shares worth1,10k,100k,1m USDS NAV; counterasset reserves and NAV TVL',
        'USDS' if venue == 'main' else 'sUSDS, converted with same-block previewRedeem', name,
        f'Deployed {stamp} at block{creation[address]["creation_block"]}. {status}. No continuous maximum-size or split-pool curve.')

name = SHORT + 'sky/episode_boundary_quotes.csv'
rows = read(name)
blocks = sorted({r['block'] for r in rows}, key=int)
assert len(rows) == 854 and len(blocks) == 771
add('SKY and stUSDS', 'same V2/V3 + main Curve', 'shortage start/end and adjacent blocks',
    'event boundaries; irregular', ['block' + blocks[0], 'block' + blocks[-1]], len(blocks),
    'SKY20% floor; stUSDS100k USDS-NAV quote', 'USDS; onward USDC', name,
    '854 rows repeat771unique blocks for107zero and107sub100k episodes. Not an additional regular time series.',
    'irregular event-boundary observations')

for name, asset, venue, pair, measure in [
    ('data/processed/dex_hourly_1y.csv', 'stUSDS', 'Curve main', 'stUSDS/USDS',
     'buy1/10k/100k/500k/1m USDS; sell1/10k/100k/500k/1m actual shares; TVL'),
    ('data/processed/dex_secondary_hourly_1y.csv', 'stUSDS', 'Curve secondary', 'stUSDS/sUSDS',
     'buy1/10k/100k USDS notionals; sell1/10k/100k actual stUSDS shares; TVL'),
    ('data/processed/dex_hourly.csv', 'stUSDS', 'Curve main', 'stUSDS/USDS', '30day size quotes and TVL'),
    ('data/processed/sky_depth_hourly_1y.csv', 'SKY', 'Uniswap V2', 'SKY/USDS', 'reserves, spot and TVL only'),
    ('data/processed/sky_depth_hourly.csv', 'SKY', 'Uniswap V2', 'SKY/USDS', '30day reserves, spot and TVL only')]:
    rows = read(name)
    add(asset, venue, pair, 'hourly', [r['datetime_utc'] for r in rows], len(rows),
        measure, 'USDS value', name,
        'Earlier Nov16cutoff retained. Pool prelaunch values missing. Overlaps later studies; do not concatenate without reconciling units and blocks.',
        'earlier snapshot study; overlapping history')

name = 'data/processed/sky_depth_v2_quotes_1y.csv'
rows = read(name)
assert len(rows) == 11 and {r['block'] for r in rows} == {'26424638'}
add('SKY', 'Uniswap V2', 'SKY/USDS', 'one final block, eleven input sizes',
    ['2026-11-16T02:37:11+00:00'], 1, 'eleven fixed-size quotes at block26424638',
    'USDS', name, 'Filename _1y denotes parent study, not a year of swap-size quotes.',
    'dated spot snapshot; not a historical series')

name = 'data/live/sky-exit-2026-11-19/cex/venues.csv'
rows = read(name)
read('data/live/sky-exit-2026-11-19/cex/venue_bands.csv')
assert len(rows) == 27
for r in rows:
    # Preserve exact native market symbols and exchange/retrieval timestamp provenance.
    add('SKY', r['venue'], r['market'], 'one Nov19 book', [r['retrieved_at_utc']], 1,
        bands, r['quote'], r['raw_path'],
        f"{r['bid_levels']} captured bid levels. Book timestamp {r['book_timestamp_utc']}; {r['timestamp_basis']}. See venue_bands.csv for each cutoff.",
        'dated spot snapshot; not a historical series')
checks['live_selected_cex_books'] = len(rows)

for name, asset, count, notes in [
    ('data/live/sky-exit-2026-11-19/dex/quote_ladder.csv', 'SKY', 378,
     'Multi-route provider ladder and finite-difference marginal boundaries; API states differ across requests.'),
    ('data/live/router-audit-2026-11-19/quote_ladder.csv', 'stUSDS', 42,
     'Buy/sell Kyber and Velora API responses, including rejected diagnostics. Selected full router calls separately verified.')]:
    rows = read(name)
    assert len(rows) == count
    add(asset, 'KyberSwap and Velora', 'aggregated routes; mixed first-hop liquidity',
        'dated Nov19 request campaign', [r['received_at_utc'] for r in rows], len(rows),
        'size ladder; API responses are not all accepted executable quotes', 'USDC/USDT as recorded', name,
        notes + ' Shared pools and limit orders cannot be added to direct-pool capacity.',
        'dated request campaign; not a historical series')

with (OUT / 'coverage_inventory.csv').open('w', newline='') as stream:
    writer = csv.DictWriter(stream, fieldnames=list(inventory[0]))
    writer.writeheader()
    writer.writerows(inventory)
(OUT / 'coverage_audit.json').write_text(json.dumps(dict(
    audited_utc=dt.datetime.now(dt.timezone.utc).isoformat(), inventory_rows=len(inventory),
    checks=checks, input_sources=sources, scope='Offline audit of retained evidence; no source refresh.'), indent=2) + '\n')
print(json.dumps(dict(inventory_rows=len(inventory), checks=checks), indent=2))
