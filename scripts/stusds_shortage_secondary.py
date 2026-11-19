"""Match actual historical Curve exit quotes with same-block stUSDS liquidity.

Archive eth_call and eth_getLogs only. Quotes include Curve fees and price impact.
Counterasset sUSDS is valued through its actual ERC4626 previewRedeem call, and its
funded pool holder's maxRedeem is checked. No hypothetical gas budget is deducted.
"""
import argparse
import csv
import gzip
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from eth_abi import decode, encode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.curve_fee_analysis import quote as model_quote
from scripts.dex_collect import POOL, SMALL_POOL, STUSDS, USDS, WAD

OUT = ROOT / 'data/history/stusds-shortages-2026-11-19/secondary'
CAP = OUT.parent / 'capacity'
MC = '0xca11bde05977b3631167028862be2a173976ca11'
SUSDS = '0xa3931d71877c0e7a3148cb7eb4463524fec27fbd'
RAY = 10**27
SIZES = [1, 10000, 100000, 1000000]
POOLS = [('main', POOL, 23906029), ('secondary', SMALL_POOL, 23899524)]


def save(name, value):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def csv_save(name, rows):
    if not rows:
        raise ValueError('Refusing an empty CSV')
    with (OUT / name).open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def utc(timestamp):
    return datetime.fromtimestamp(int(timestamp), timezone.utc).isoformat()


def specs_for(point):
    block, chi = int(point['block']), int(point['chi_ray'])
    specs = [('nav_chi', STUSDS, 'convertToAssets(uint256)', [RAY], ['uint256'])]
    for size in SIZES:
        shares = size * WAD * RAY // chi
        specs.append((f'nav_{size}', STUSDS, 'previewRedeem(uint256)', [shares], ['uint256']))
    for name, pool, deployed in POOLS:
        if block < deployed:
            continue
        for key, signature, arguments, returns in [
            ('balances', 'get_balances()', [], ['uint256[]']),
            ('rates', 'stored_rates()', [], ['uint256[]']),
            ('amp', 'A_precise()', [], ['uint256']),
            ('fee', 'fee()', [], ['uint256']),
            ('offpeg', 'offpeg_fee_multiplier()', [], ['uint256']),
        ]:
            specs.append((name + '_' + key, pool, signature, arguments, returns))
        for size in SIZES:
            shares = size * WAD * RAY // chi
            specs.append((f'{name}_out_{size}', pool, 'get_dy(int128,int128,uint256)',
                          [1, 0, shares], ['uint256']))
    if block >= POOLS[1][2]:
        specs.extend([
            ('susds_chi', SUSDS, 'convertToAssets(uint256)', [RAY], ['uint256']),
            ('susds_pool_balance', SUSDS, 'balanceOf(address)', [SMALL_POOL], ['uint256']),
            ('susds_pool_max_redeem', SUSDS, 'maxRedeem(address)', [SMALL_POOL], ['uint256']),
        ])
    return specs


def mc_request(specs, block):
    calls = [(to, True, bytes.fromhex(calldata(sig, args)[2:])) for _, to, sig, args, _ in specs]
    payload = keccak(text='aggregate3((address,bool,bytes)[])')[:4] + encode(
        ['(address,bool,bytes)[]'], [calls])
    return ('eth_call', [{'to': MC, 'data': '0x' + payload.hex()}, hex(block)])


def mc_decode(specs, raw):
    if not raw or raw == '0x':
        raise RuntimeError('Multicall returned no data')
    results = decode(['(bool,bytes)[]'], bytes.fromhex(raw[2:]))[0]
    if len(results) != len(specs):
        raise RuntimeError('Multicall result count mismatch')
    values = {}
    for spec, (okay, result) in zip(specs, results):
        if not okay:
            values[spec[0]] = None
        else:
            item = decode(spec[-1], result)
            values[spec[0]] = item[0] if len(item) == 1 else item
    return values


def collect():
    OUT.mkdir(parents=True, exist_ok=True)
    source = CAP / 'hourly_capacity.csv'
    if not source.exists():
        raise RuntimeError('Canonical hourly capacity grid is not ready')
    points = list(csv.DictReader(source.open()))
    rpc = ResearchRpc(timeout=120)
    assert rpc.verify_chain() == 1
    rows, quote_count, model_matches = [], 0, 0
    begun = time.monotonic()
    with gzip.open(OUT / 'hourly_rpc.jsonl.gz', 'wt') as evidence:
        for offset in range(0, len(points), 100):
            chunk = points[offset:offset+100]
            specs = [specs_for(point) for point in chunk]
            requests = [mc_request(spec, int(point['block'])) for point, spec in zip(chunk, specs)]
            raw = rpc.batch(requests)
            values = [mc_decode(spec, result) for spec, result in zip(specs, raw)]
            # The actual previewRedeem for the quote's sUSDS output is a separate,
            # same-block call. This avoids deriving cash solely from a scaled mark.
            redeem_specs = []
            redeem_points = []
            for point, value in zip(chunk, values):
                extra = [(f'cash_{size}', SUSDS, 'previewRedeem(uint256)',
                          [value[f'secondary_out_{size}']], ['uint256']) for size in SIZES
                         if value.get(f'secondary_out_{size}') is not None]
                if extra:
                    redeem_specs.append(extra)
                    redeem_points.append(point)
            redeem_raw = rpc.batch([mc_request(spec, int(point['block']))
                                    for point, spec in zip(redeem_points, redeem_specs)])
            redemption = {int(point['block']): (spec, result, mc_decode(spec, result))
                          for point, spec, result in zip(redeem_points, redeem_specs, redeem_raw)}
            for point, spec, result, value in zip(chunk, specs, raw, values):
                block, chi = int(point['block']), int(point['chi_ray'])
                assert value['nav_chi'] == chi
                row = {k: point[k] for k in ['target_timestamp', 'target_utc', 'block',
                       'block_timestamp', 'block_utc', 'lag_seconds', 'withdrawable_wei',
                       'max_redeem_shares_wei', 'chi_ray', 'capacity_usds', 'nav_usds_per_stusds',
                       'is_zero', 'below_100k', 'below_1m', 'regime_100k']}
                redeemed = redemption.get(block)
                evidence.write(json.dumps(dict(block=block, specs=spec, result=result,
                    counterasset_redemption_specs=redeemed[0] if redeemed else [],
                    counterasset_redemption_result=redeemed[1] if redeemed else None)) + '\n')
                for name, _, deployed in POOLS:
                    exists = block >= deployed
                    row[name + '_deployed'] = exists
                    b = value.get(name + '_balances')
                    cchi = RAY if name == 'main' else value.get('susds_chi')
                    row[name + '_counterasset_reserve_raw'] = str(b[0]) if b else None
                    row[name + '_stusds_reserve_raw'] = str(b[1]) if b else None
                    row[name + '_counterasset_reserve_usds'] = b[0] * cchi / RAY / WAD if b else None
                    row[name + '_stusds_reserve'] = b[1] / WAD if b else None
                    row[name + '_tvl_usds_at_nav'] = (b[0] * cchi + b[1] * chi) / RAY / WAD if b else None
                    row[name + '_base_fee_bps'] = value[name + '_fee'] / 1e6 if exists else None
                    for size in SIZES:
                        shares = size * WAD * RAY // chi
                        nominal = value[f'nav_{size}']
                        assert nominal == shares * chi // RAY
                        row[f'input_{size}_shares_wei'] = str(shares)
                        row[f'input_{size}_actual_nav_usds_wei'] = str(nominal)
                        output = value.get(f'{name}_out_{size}')
                        cash = output if name == 'main' else (redeemed[2].get(f'cash_{size}') if redeemed else None)
                        redeem_capacity_ok = output is not None and (name == 'main' or
                            output <= value['susds_pool_max_redeem'])
                        status = 'before_pool_deployment' if not exists else (
                            'quote_reverted' if output is None else (
                            'quoted' if redeem_capacity_ok else 'counterasset_redemption_capacity_short'))
                        row[f'{name}_{size}_status'] = status
                        row[f'{name}_{size}_counterasset_out_wei'] = str(output) if output is not None else None
                        row[f'{name}_{size}_usds_out_wei'] = str(cash) if cash is not None else None
                        row[f'{name}_{size}_usds_out'] = cash / WAD if cash is not None else None
                        row[f'{name}_{size}_recovery_pct'] = 100 * cash / nominal if cash is not None else None
                        row[f'{name}_{size}_shortfall_pct'] = 100 * (nominal-cash) / nominal if cash is not None else None
                        row[f'{name}_{size}_within_1pct'] = bool(cash is not None and
                            redeem_capacity_ok and 100 * cash >= 99 * nominal) if exists else None
                        if output is not None:
                            quote_count += 1
                            calculated = model_quote(1, 0, shares, value[name + '_rates'], b,
                                value[name + '_amp'], value[name + '_fee'], value[name + '_offpeg'])['output_after_fee']
                            assert calculated == output, (block, name, size, calculated, output)
                            model_matches += 1
                            if name == 'secondary':
                                assert cash == output * cchi // RAY
                for size in SIZES:
                    eligible = [(name, int(row[f'{name}_{size}_usds_out_wei'])) for name, _, _ in POOLS
                                if row[f'{name}_{size}_status'] == 'quoted']
                    venue, cash = max(eligible, key=lambda pair: pair[1]) if eligible else (None, None)
                    nominal = int(row[f'input_{size}_actual_nav_usds_wei'])
                    row[f'best_single_{size}_venue'] = venue
                    row[f'best_single_{size}_usds_out'] = cash / WAD if cash is not None else None
                    row[f'best_single_{size}_recovery_pct'] = 100 * cash / nominal if cash is not None else None
                    row[f'best_single_{size}_shortfall_pct'] = 100 * (nominal-cash) / nominal if cash is not None else None
                    row[f'best_single_{size}_within_1pct'] = bool(100*cash >= 99*nominal) if cash is not None else None
                row['secondary_redeem_pool_balance_wei'] = str(value['susds_pool_balance']) if value.get('susds_pool_balance') is not None else None
                row['secondary_redeem_pool_max_wei'] = str(value['susds_pool_max_redeem']) if value.get('susds_pool_max_redeem') is not None else None
                rows.append(row)
            print('Historical stUSDS sale quotes', min(offset + 100, len(points)), '/', len(points), flush=True)
    csv_save('hourly_quotes.csv', rows)
    save('collection.json', dict(rows=len(rows), quote_count=quote_count, exact_integer_model_matches=model_matches,
         seconds=time.monotonic()-begun, archive_provider='local_private_archive', chain_id=1,
         capacity_grid=str(source.relative_to(ROOT)), capacity_grid_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
         first_block=int(points[0]['block']), last_block=int(points[-1]['block']),
         sizes_usds_nav=SIZES, gas_included=False, curve_fees_included=True,
         path_semantics='Independent starting-state calls. Main output is USDS. Secondary output is sUSDS followed by same-block previewRedeem into USDS, with funded-holder maxRedeem checked.',
         scope='Two named Curve pools. No historical RFQ, CEX, v4 or aggregator reconstruction. Best single pool is an alternative, not a sum or split-route optimizer.'))


def frame_load():
    frame = pd.read_csv(OUT / 'hourly_quotes.csv', low_memory=False)
    frame['time'] = pd.to_datetime(frame['block_utc'], utc=True)
    for col in frame:
        if col.endswith('_within_1pct') or col in ['main_deployed', 'secondary_deployed']:
            frame[col] = frame[col].map(lambda x: x if isinstance(x, bool) else str(x).lower() == 'true' if pd.notna(x) else np.nan)
    return frame


def statistics(frame, label, selection, rows):
    subset = frame.loc[selection]
    for venue in ['main', 'secondary', 'best_single']:
        for size in [10000, 100000, 1000000]:
            value = subset[f'{venue}_{size}_recovery_pct'].dropna()
            sufficient = subset.loc[value.index, f'{venue}_{size}_within_1pct']
            rows.append(dict(group=label, venue=venue, nav_notional_usds=size,
                grid_observations=len(subset), quote_observations=len(value),
                missing_observations=len(subset)-len(value),
                recovery_p10_pct=float(value.quantile(.1)) if len(value) else None,
                recovery_median_pct=float(value.median()) if len(value) else None,
                recovery_p90_pct=float(value.quantile(.9)) if len(value) else None,
                hours_within_1pct=int(sufficient.sum()) if len(value) else 0,
                share_quoted_hours_within_1pct=100*float(sufficient.sum())/len(value) if len(value) else None,
                first_block=int(subset.block.min()) if len(subset) else None,
                last_block=int(subset.block.max()) if len(subset) else None,
                first_sample_utc=subset.time.min().isoformat() if len(subset) else None,
                last_sample_utc=subset.time.max().isoformat() if len(subset) else None,
                main_counterasset_reserve_median_usds=float(subset.main_counterasset_reserve_usds.median()) if subset.main_counterasset_reserve_usds.notna().any() else None,
                secondary_counterasset_reserve_median_usds=float(subset.secondary_counterasset_reserve_usds.median()) if subset.secondary_counterasset_reserve_usds.notna().any() else None))


def summarize():
    frame = frame_load()
    end = frame.time.max()
    rows = []
    statistics(frame, 'full_year', frame.block.notna(), rows)
    for regime in sorted(frame.regime_100k.unique()):
        statistics(frame, 'regime_' + str(regime), frame.regime_100k == regime, rows)
    for days in [1, 7, 30, 365]:
        statistics(frame, f'trailing_{days}d', frame.time > end-pd.Timedelta(days=days), rows)
    # This is the latest uninterrupted sampled-hour <100k run. Exact block episode
    # boundaries are used when the companion capacity collector has published them.
    below = frame.capacity_usds < 100000
    last_normal = frame.loc[~below].index.max()
    sampled_start = int(last_normal + 1) if pd.notna(last_normal) else 0
    start_time = frame.loc[sampled_start, 'time']
    episode = dict(method='Latest uninterrupted under-100k run on the common hourly grid',
                   first_sample_block=int(frame.loc[sampled_start, 'block']),
                   first_sample_utc=start_time.isoformat(), last_sample_utc=end.isoformat(),
                   right_censored=bool(below.iloc[-1]), first_sample_index=sampled_start)
    statistics(frame, 'latest_sampled_shortage', frame.index >= sampled_start, rows)
    for days in [7, 30, 365]:
        statistics(frame, f'preceding_{days}d_before_latest_sampled_shortage',
                   (frame.time < start_time) & (frame.time >= start_time-pd.Timedelta(days=days)), rows)
    exact = json.loads((CAP / 'episodes_lt100k.json').read_text())[-1]
    exact_start = pd.to_datetime(exact['start_utc'], utc=True)
    statistics(frame, 'latest_exact_shortage', frame.block >= int(exact['first_block']), rows)
    for regime in sorted(frame.regime_100k.unique()):
        statistics(frame, 'before_latest_exact_shortage_regime_' + str(regime),
                   (frame.block < int(exact['first_block'])) & (frame.regime_100k == regime), rows)
        statistics(frame, 'latest_exact_shortage_regime_' + str(regime),
                   (frame.block >= int(exact['first_block'])) & (frame.regime_100k == regime), rows)
    for days in [7, 30, 365]:
        statistics(frame, f'preceding_{days}d_before_latest_exact_shortage',
                   (frame.time < exact_start) & (frame.time >= exact_start-pd.Timedelta(days=days)), rows)
    csv_save('group_statistics.csv', rows)
    latest = frame.iloc[-1].drop(labels=['time']).to_dict()
    latest = {key: (None if pd.isna(value) else value.item() if isinstance(value, np.generic) else value)
              for key, value in latest.items()}
    coverage = []
    for size in [10000,100000,1000000]:
        both = frame.main_deployed & frame.secondary_deployed
        better = both & (frame[f'best_single_{size}_venue'] == 'secondary')
        coverage.append(dict(nav_notional_usds=size, common_pool_observations=int(both.sum()),
             secondary_better_observations=int(better.sum()),
             secondary_better_first_utc=frame.loc[better,'time'].min().isoformat() if better.any() else None,
             secondary_better_last_utc=frame.loc[better,'time'].max().isoformat() if better.any() else None))
    save('summary.json', dict(latest=latest, latest_sampled_shortage=episode, latest_exact_shortage=exact,
         groups=rows, annual_grid_rows=len(frame), first_utc=frame.time.min().isoformat(),
         end_utc=end.isoformat(), secondary_pool_comparison=coverage,
         interpretation='Observational association at hourly samples. Regime assignment uses same-block stUSDS global primary-redemption capacity. Quantiles summarize recovery percentages after Curve fees and before gas.'))
    print('Wrote hourly regime and recent-window comparisons', flush=True)


def flows():
    """Reconcile observed USDS token transfers and LP-accounted reserve changes."""
    rpc = ResearchRpc(timeout=120)
    frame = frame_load()
    end_block = int(frame.block.iloc[-1])
    end_time = frame.time.iloc[-1]
    exact = json.loads((CAP / 'episodes_lt100k.json').read_text())[-1]
    windows = {f'trailing_{days}d': int(frame.loc[frame.time <= end_time-pd.Timedelta(days=days)].iloc[-1].block)
               for days in [7, 30]}
    windows['latest_exact_shortage'] = int(exact['first_block']) - 1
    first = min(windows.values()) + 1
    signatures = {
        'TokenExchange(address,int128,uint256,int128,uint256)': ('swap', ['int128','uint256','int128','uint256']),
        'AddLiquidity(address,uint256[],uint256[],uint256,uint256)': ('lp_add', ['uint256[]','uint256[]','uint256','uint256']),
        'RemoveLiquidity(address,uint256[],uint256[],uint256)': ('lp_remove', ['uint256[]','uint256[]','uint256']),
        'RemoveLiquidityOne(address,int128,uint256,uint256,uint256)': ('lp_remove_one', ['int128','uint256','uint256','uint256']),
        'RemoveLiquidityImbalance(address,uint256[],uint256[],uint256,uint256)': ('lp_remove_imbalance', ['uint256[]','uint256[]','uint256','uint256']),
    }
    topics = {'0x'+keccak(text=signature).hex(): value for signature, value in signatures.items()}
    transfer = '0x'+keccak(text='Transfer(address,address,uint256)').hex()
    padded_pool = '0x'+'0'*24+POOL[2:]
    queries = [dict(address=POOL, fromBlock=hex(first), toBlock=hex(end_block), topics=[list(topics)]),
               dict(address=USDS, fromBlock=hex(first), toBlock=hex(end_block), topics=[transfer, padded_pool]),
               dict(address=USDS, fromBlock=hex(first), toBlock=hex(end_block), topics=[transfer, None, padded_pool])]
    results = rpc.batch([('eth_getLogs',[query]) for query in queries])
    assert all(result is not None for result in results)
    with gzip.open(OUT/'reserve_flow_logs.json.gz', 'wt') as handle:
        json.dump(dict(queries=queries, results=results), handle)
    blocks = sorted(set(int(log['blockNumber'],16) for logs in results for log in logs) | set(windows.values()) | {end_block})
    headers = {}
    for offset in range(0, len(blocks), 200):
        part = blocks[offset:offset+200]
        for block, header in zip(part, rpc.batch([('eth_getBlockByNumber',[hex(b),False]) for b in part])):
            headers[block] = dict(block=block, block_hash=header['hash'], timestamp=int(header['timestamp'],16),
                                  utc=utc(int(header['timestamp'],16)))
    save('reserve_flow_block_headers.json', list(headers.values()))
    events = []
    for log in results[0]:
        category, types = topics[log['topics'][0]]
        decoded = decode(types, bytes.fromhex(log['data'][2:]))
        if category == 'swap':
            i, dx, j, dy = decoded
            assert sorted([i,j]) == [0,1]
            delta = dx if i == 0 else -dy
            subgroup = 'buy_stusds' if i == 0 else 'sell_stusds'
            shares_delta = -dy if i == 0 else dx
        elif category == 'lp_remove_one':
            token, _, amount, _ = decoded
            delta = -amount if token == 0 else 0
            shares_delta = -amount if token == 1 else 0
            subgroup = category
        else:
            amount = decoded[0]
            sign = 1 if category == 'lp_add' else -1
            delta, shares_delta = sign*amount[0], sign*amount[1]
            subgroup = category
        block = int(log['blockNumber'],16)
        events.append(dict(block=block, utc=headers[block]['utc'], transaction_hash=log['transactionHash'],
                      log_index=int(log['logIndex'],16), category=category, subgroup=subgroup,
                      usds_into_pool_wei=str(delta), usds_into_pool=delta/WAD,
                      stusds_into_pool_wei=str(shares_delta), stusds_into_pool=shares_delta/WAD))
    csv_save('reserve_flow_events.csv', events)
    transfers = []
    seen = set()
    for log in results[1]+results[2]:
        key = (log['transactionHash'],log['logIndex'])
        if key in seen:
            continue
        seen.add(key)
        sender, recipient = ['0x'+topic[-40:] for topic in log['topics'][1:3]]
        amount = int(log['data'],16)
        delta = amount * (int(recipient.lower()==POOL.lower())-int(sender.lower()==POOL.lower()))
        transfers.append(dict(block=int(log['blockNumber'],16), transaction_hash=log['transactionHash'],
                              log_index=int(log['logIndex'],16), sender=sender, recipient=recipient,
                              amount_wei=str(amount), net_usds_into_pool_wei=str(delta)))
    csv_save('reserve_flow_transfers.csv', transfers)
    states = {}
    specs = [('available', POOL, 'balances(uint256)', [0], ['uint256']),
             ('admin', POOL, 'admin_balances(uint256)', [0], ['uint256']),
             ('erc20', USDS, 'balanceOf(address)', [POOL], ['uint256'])]
    for block in sorted(set(windows.values()) | {end_block}):
        raw = rpc.batch([mc_request(specs,block)])[0]
        state = mc_decode(specs,raw)
        assert all(value is not None for value in state.values())
        state['unaccounted_token_gap'] = state['erc20']-state['available']-state['admin']
        states[block] = state
        save(f'reserve_state_{block}.json', dict(block=block, specs=specs, raw_result=raw,
                                             decoded={key:str(value) for key,value in state.items()}))
    summaries = []
    for label, baseline in windows.items():
        selected = [event for event in events if baseline < event['block'] <= end_block]
        start, end = states[baseline], states[end_block]
        by_category = {category: sum(int(event['usds_into_pool_wei']) for event in selected if event['subgroup']==category)
                       for category in ['buy_stusds','sell_stusds','lp_add','lp_remove','lp_remove_one','lp_remove_imbalance']}
        swap = by_category['buy_stusds']+by_category['sell_stusds']
        lp = sum(value for key,value in by_category.items() if key.startswith('lp_'))
        actual_transfer_net = sum(int(item['net_usds_into_pool_wei']) for item in transfers if baseline < item['block'] <= end_block)
        event_net = swap + lp
        token_delta = end['erc20']-start['erc20']
        available_delta = end['available']-start['available']
        admin_delta = end['admin']-start['admin']
        gap_delta = end['unaccounted_token_gap']-start['unaccounted_token_gap']
        residual_transfers = actual_transfer_net-event_net
        assert actual_transfer_net == token_delta
        assert available_delta == event_net + residual_transfers-admin_delta-gap_delta
        entry = dict(window=label, baseline_block=baseline, baseline_utc=headers[baseline]['utc'],
                     first_included_block=baseline+1, end_block=end_block, end_utc=headers[end_block]['utc'],
                     event_count=len(selected), start_available_usds=start['available']/WAD,
                     end_available_usds=end['available']/WAD, available_delta_usds=available_delta/WAD,
                     swaps_net_usds=swap/WAD, lp_net_usds=lp/WAD,
                     other_erc20_transfers_net_usds=residual_transfers/WAD,
                     admin_balance_delta_usds=admin_delta/WAD,
                     unaccounted_token_gap_delta_usds=gap_delta/WAD,
                     residual_reserve_adjustment_usds=(available_delta-event_net)/WAD,
                     actual_erc20_net_usds=actual_transfer_net/WAD,
                     exact_transfer_reconciliation=True, exact_reserve_reconciliation=True,
                     categories_usds={key:value/WAD for key,value in by_category.items()},
                     exact_wei=dict(start_available=str(start['available']), end_available=str(end['available']),
                                    available_delta=str(available_delta), swaps_net=str(swap), lp_net=str(lp),
                                    other_transfer_net=str(residual_transfers), admin_delta=str(admin_delta),
                                    gap_delta=str(gap_delta)))
        summaries.append(entry)
    save('reserve_flows_summary.json', dict(pool=POOL, counterasset=USDS, windows=summaries,
         identity='Change in LP-accounted USDS reserve = swap event net + LP event net + other ERC20 transfer net - change in admin balances - change in unaccounted token gap.',
         scope='USDS token quantities. Fee allocation reduces LP-accounted reserves. Admin-fee payouts may offset the admin-balance change. Unclassified transfers are retained explicitly.'))
    print('Reserve-flow reconciliation passed for', len(summaries), 'windows', flush=True)


def validate():
    frame = frame_load()
    source = pd.read_csv(CAP / 'hourly_capacity.csv', dtype={'withdrawable_wei': str, 'chi_ray': str})
    collection = json.loads((OUT/'collection.json').read_text())
    checks = []
    def check(name, passed, detail=None):
        checks.append(dict(name=name, passed=bool(passed), detail=detail))
    check('Exactly 8,761 hourly rows', len(frame) == 8761)
    check('Canonical same-block join preserves order', frame.block.tolist() == source.block.tolist())
    check('All dated state and quotes match canonical capacity source checksum',
          hashlib.sha256((CAP/'hourly_capacity.csv').read_bytes()).hexdigest() == collection['capacity_grid_sha256'])
    check('Every actual quote matches independent integer Curve calculation',
          collection['quote_count'] == collection['exact_integer_model_matches'])
    for venue, _, deployed in POOLS:
        check(venue + ' predeployment is missing', frame.loc[frame.block < deployed, venue+'_10000_usds_out'].isna().all())
        check(venue + ' deployed quotes are complete', frame.loc[frame.block >= deployed, venue+'_10000_usds_out'].notna().all())
        for size in SIZES:
            subset = frame.loc[frame[venue+'_deployed']]
            check(f'{venue} {size} recovery reconciles', np.allclose(
                subset[f'{venue}_{size}_recovery_pct'],
                100 * subset[f'{venue}_{size}_usds_out'] / (subset[f'input_{size}_actual_nav_usds_wei'].astype(float)/WAD), rtol=1e-12))
    check('Secondary funded-holder redeem capacity always covers quoted output',
          not any((frame[f'secondary_{size}_status'] == 'counterasset_redemption_capacity_short').any() for size in SIZES))
    check('Exactly one capacity regime per row', (frame.capacity_usds >= 0).all() and
          ((frame.capacity_usds == 0).astype(int)+((frame.capacity_usds > 0)&(frame.capacity_usds < 100000)).astype(int)+(frame.capacity_usds>=100000).astype(int)).eq(1).all())
    integer_nav_ok, integer_floor_ok = True, True
    exact_rows = list(csv.DictReader((OUT/'hourly_quotes.csv').open()))
    for row in exact_rows:
        chi = int(row['chi_ray'])
        for size in SIZES:
            shares = int(row[f'input_{size}_shares_wei'])
            nominal = int(row[f'input_{size}_actual_nav_usds_wei'])
            integer_nav_ok &= nominal == shares*chi//RAY
            for venue in ['main','secondary']:
                raw = row[f'{venue}_{size}_usds_out_wei']
                if raw:
                    within = row[f'{venue}_{size}_within_1pct'] == 'True'
                    expected = 100*int(raw) >= 99*nominal and row[f'{venue}_{size}_status'] == 'quoted'
                    integer_floor_ok &= within == expected
    check('Every saved share input reconciles to exact previewRedeem NAV', integer_nav_ok)
    check('Every saved 1 percent floor flag uses integer cash and exact NAV', integer_floor_ok)
    save('validation.json', dict(checks=checks, all_passed=all(row['passed'] for row in checks)))
    if not all(row['passed'] for row in checks):
        raise AssertionError([row for row in checks if not row['passed']])
    print('Secondary quote validation passed', len(checks), flush=True)


def report():
    summary = json.loads((OUT/'summary.json').read_text())
    collection = json.loads((OUT/'collection.json').read_text())
    flow = json.loads((OUT/'reserve_flows_summary.json').read_text())
    validation = json.loads((OUT/'validation.json').read_text())
    groups = summary['groups']
    latest = summary['latest']
    current = summary['latest_exact_shortage']
    selected = [row for row in groups if row['venue']=='main' and row['nav_notional_usds']==100000 and
                row['group'] in ['regime_at_least_100k','regime_positive_below_100k','regime_zero']]
    lines = [
        '# stUSDS secondary exit depth during vault liquidity shortages', '',
        f'The comparison covers {summary["first_utc"]} through {summary["end_utc"]}. It contains 8,761 hourly targets and {collection["quote_count"]:,} actual historical Curve quotes. Every quote matches the independent integer StableSwap calculation. The block grid is shared with the exact primary-redemption-capacity study.', '',
        'Amounts called 10,000, 100,000 and 1 million are USDS-denominated NAV notionals. Each input is the integer stUSDS share quantity at or immediately below the chosen NAV. The denominator is the actual same-block stUSDS previewRedeem result for that input. The additional 1 USDS size measures a small-trade reference. These prices include Curve fees and price impact. Gas, MEV and a subsequent USDS-to-USDC conversion are outside this comparison.', '',
        'The main pool pays USDS directly. The secondary pool pays sUSDS, which is a counterasset in this route. Its historical output is converted with an actual same-block sUSDS previewRedeem call. Its pool holder has enough maxRedeem capacity to cover every quoted output. These are contract quotes and capacity checks. A full two-hop transaction is outside the annual reconstruction.', '',
        'The three regimes are mutually exclusive. They represent at least 100,000 USDS of global primary redemption capacity, positive capacity below that level, and exactly zero capacity. They describe the capacity threshold and do not classify overall credit quality. The capacity data come from a synthetic sufficiently funded holder with no changes to global protocol state.', '',
        '| Primary capacity | Main-pool quote observations | 100k recovery median | Recovery p10 | Observations within 1% of NAV |',
        '|---|---:|---:|---:|---:|',
    ]
    labels = {'regime_at_least_100k':'At least 100k', 'regime_positive_below_100k':'Positive and below 100k', 'regime_zero':'Exactly zero'}
    for row in selected:
        lines.append(f'| {labels[row["group"]]} | {row["quote_observations"]:,} | {row["recovery_median_pct"]:.4f}% | {row["recovery_p10_pct"]:.4f}% | {row["share_quoted_hours_within_1pct"]:.4f}% |')
    prior = next(row for row in groups if row['group']=='before_latest_exact_shortage_regime_zero' and row['venue']=='main' and row['nav_notional_usds']==100000)
    prior_large = next(row for row in groups if row['group']=='before_latest_exact_shortage_regime_zero' and row['venue']=='main' and row['nav_notional_usds']==1000000)
    now = next(row for row in groups if row['group']=='latest_exact_shortage' and row['venue']=='main' and row['nav_notional_usds']==100000)
    now_large = next(row for row in groups if row['group']=='latest_exact_shortage' and row['venue']=='main' and row['nav_notional_usds']==1000000)
    previous = next(row for row in groups if row['group']=='preceding_7d_before_latest_exact_shortage' and row['venue']=='main' and row['nav_notional_usds']==100000)
    lines.extend(['',
        f'Before the ongoing episode, all {prior["quote_observations"]} sampled main-pool zero-capacity observations allowed a 100,000 USDS NAV exit within 1%. Their median recovery was {prior["recovery_median_pct"]:.4f}%. The ongoing under-100k episode began at block {current["first_block"]:,} on {current["start_utc"]}. Its {now["quote_observations"]} hourly quotes have a median 100k recovery of {now["recovery_median_pct"]:.4f}%, compared with {previous["recovery_median_pct"]:.4f}% over the preceding seven days. {now["share_quoted_hours_within_1pct"]:.2f}% of current-episode observations meet the 1% floor.', '',
        f'For a 100k exit, shortfalls beyond 1% are concentrated in the current episode. Larger sales faced limits earlier. Before the current episode, only {prior_large["share_quoted_hours_within_1pct"]:.2f}% of sampled 1 million NAV exits during exact-zero capacity met the 1% floor. Their recovery p10 was {prior_large["recovery_p10_pct"]:.4f}%. None of the current episode\'s {now_large["quote_observations"]} sampled 1 million exits meet that floor, and their median recovery is {now_large["recovery_median_pct"]:.4f}%.', '',
        'This is an observational comparison. Both vault utilization and secondary-market pricing can respond to the same flows and risk expectations. A causal estimate would require controlling for those joint drivers.', '',
        '| Current NAV input | Main Curve USDS proceeds | Main recovery | Secondary Curve USDS redemption value |',
        '|---|---:|---:|---:|'])
    for size in [10000,100000,1000000]:
        lines.append(f'| {size:,} | {latest[f"main_{size}_usds_out"]:,.2f} | {latest[f"main_{size}_recovery_pct"]:.4f}% | {latest[f"secondary_{size}_usds_out"]:,.2f} |')
    lines.extend(['',
        f'The latest main-pool USDS reserve is {latest["main_counterasset_reserve_usds"]:,.2f}. The secondary pool holds counterassets worth {latest["secondary_counterasset_reserve_usds"]:.2f} USDS. The secondary pool historically held substantial liquidity, so it remains in the annual comparison. During the {summary["secondary_pool_comparison"][1]["common_pool_observations"]:,} hours with both pools deployed, it provided a better 100k single-pool exit in {summary["secondary_pool_comparison"][1]["secondary_better_observations"]} observations.', '',
        'Each size starts from the original block state. The best single-pool series chooses one of the two alternative outputs. Its scope covers those two independently measured routes. Historical aggregator, RFQ and v4 liquidity, split-pool optimization and a continuous maximum-size search fall outside this reconstruction. The 1% indicators establish whether each sampled trade size meets the floor.', '',
        'Main-pool reserve attribution is measured from actual TokenExchange, AddLiquidity and removal events. ERC20 USDS transfers and endpoint admin balances reconcile the available reserve to the wei.', '',
        '| Window | Starting USDS reserve | Ending reserve | Net swaps into pool | Net LP flows into pool | Other reserve adjustment |',
        '|---|---:|---:|---:|---:|---:|'])
    window_labels = {'trailing_7d':'Trailing 7 days','trailing_30d':'Trailing 30 days','latest_exact_shortage':'Current exact shortage episode'}
    for row in flow['windows']:
        lines.append(f'| {window_labels[row["window"]]} | {row["start_available_usds"]:,.2f} | {row["end_available_usds"]:,.2f} | {row["swaps_net_usds"]:,.2f} | {row["lp_net_usds"]:,.2f} | {row["residual_reserve_adjustment_usds"]:,.2f} |')
    lines.extend(['',
        'Net selling removed USDS from the main pool during the current episode while LP flows added USDS. The remaining reserve adjustment combines other ERC20 transfers with the change in admin balances. Exact component values and the reconciliation identity are retained in reserve_flows_summary.json. This accounting separates actual swap flows from LP cash withdrawal.', '',
        'The main pool first existed at block 23,906,029. The secondary pool first existed at block 23,899,524. Earlier observations have missing quotes. A failed quote would also remain explicitly unavailable. A pool with a very poor but successfully returned price remains in the sample. Different deployment dates create different denominators when comparing the main series with the best single-pool series. Hourly observations measure the sampled distribution. The companion study captures short episodes and reopenings between those samples.', '',
        'The latest uninterrupted hourly shortage begins earlier than the exact episode because brief reopenings occur between hourly targets. Recent-episode comparisons use the exact Nov13 start. The requested preceding-365-day comparison is limited by the available one-year archive window, and its first and last actual sample times are saved beside its observation count.', '',
        'The archive read functions, output-fee calculation and reserve accounting are described by [Curve integration documentation](https://docs.curve.finance/developer/integration/stableswap-ng/), the [StableSwap-NG views source](https://docs.curve.finance/developer/stableswap-exchange/stableswap-ng/utility_contracts/views), and the [pool balance implementation](https://docs.curve.finance/developer/amm/stableswap-ng/overview/). The NAV and primary withdrawal constraints follow the [Sky stUSDS source](https://github.com/sky-ecosystem/stusds/blob/master/src/StUsds.sol). Actual historical RPC responses determine every numeric result here.', '',
        'Run the collector after the companion capacity grid exists.', '',
        '```bash', '.venv/bin/python scripts/stusds_shortage_secondary.py --collect --summarize --flows --validate --report', '```', '',
        'Offline regeneration uses the retained quotes and flow evidence.', '',
        '```bash', '.venv/bin/python scripts/stusds_shortage_secondary.py --summarize --validate --report', '```', '',
        f'All {len(validation["checks"])} saved validation checks pass. Raw hourly RPC results, fixed-size quotes, regime statistics and event evidence are retained in this directory.', '',
    ])
    (OUT/'method.md').write_text('\n'.join(lines))
    events = list(csv.DictReader((OUT/'reserve_flow_events.csv').open()))
    daily = []
    for day in sorted({event['utc'][:10] for event in events}):
        selected = [event for event in events if event['utc'][:10] == day]
        row = dict(day_utc=day, event_count=len(selected))
        for subgroup in ['buy_stusds','sell_stusds','lp_add','lp_remove','lp_remove_one','lp_remove_imbalance']:
            value = sum(int(event['usds_into_pool_wei']) for event in selected if event['subgroup']==subgroup)
            row[subgroup+'_usds'] = value/WAD
            row[subgroup+'_usds_wei'] = str(value)
        daily.append(row)
    csv_save('reserve_flow_daily.csv', daily)
    owned = [path for path in OUT.iterdir() if path.is_file() and path.name != 'file_manifest.json']
    inputs = [Path(__file__), CAP/'hourly_capacity.csv', CAP/'episodes_lt100k.json',
              ROOT/'data/raw/dex_CurveStableSwapNG.vy', ROOT/'scripts/curve_fee_analysis.py']
    save('file_manifest.json', dict(files=[dict(path=str(path.relative_to(ROOT)), bytes=path.stat().st_size,
         sha256=hashlib.sha256(path.read_bytes()).hexdigest()) for path in sorted(owned+inputs)]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect', action='store_true')
    parser.add_argument('--summarize', action='store_true')
    parser.add_argument('--validate', action='store_true')
    parser.add_argument('--flows', action='store_true')
    parser.add_argument('--report', action='store_true')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.collect:
        collect()
    if args.summarize:
        summarize()
    if args.validate:
        validate()
    if args.flows:
        flows()
    if args.report:
        report()


if __name__ == '__main__':
    main()
