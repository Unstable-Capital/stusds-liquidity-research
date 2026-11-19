"""Fresh SKY exit-depth quotes, exact pool control, and read-only simulations.

This dated study keeps USD reference, native output token and on-chain evidence
separate. Routes from different aggregators/output currencies overlap and are
alternatives, never additive liquidity. Default parses saved evidence only.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import math
import sys
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc

getcontext().prec = 60
OUT = ROOT / 'data/live/sky-exit-2026-11-19/dex'
SKY = '0x56072c95faa701256059aa122697b133aded9279'
TOKENS = {'USDC': ('0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48', 6),
          'USDT': ('0xdac17f958d2ee523a2206206994597c13d831ec7', 6),
          'USDS': ('0xdc035d45d973e3ec169d2276ddab16f1e407384f', 18)}
WAD = 10**18
P0 = Decimal('0.048795')
FX = {'USDC': Decimal('0.99975'), 'USDT': Decimal('0.998865'), 'USDS': Decimal('0.99975')}
NOTIONALS = [100, 1000, 10000, 25000, 50000, 100000, 250000, 500000,
             1000000, 2000000, 5000000, 10000000, 25000000, 50000000, 100000000, 200000000]
LOCK = threading.Lock()
LAST_REQUEST = {}


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp=path.with_name(path.name+f'.{threading.get_ident()}.tmp')
    temp.write_text(json.dumps(value, indent=2) + '\n')
    temp.replace(path)


def csvwrite(path, rows):
    if not rows:
        return
    temp=path.with_name(path.name+f'.{threading.get_ident()}.tmp')
    with temp.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    temp.replace(path)


def q_from_notional(n):
    return int(Decimal(n) / P0 * WAD)


def filename(provider, symbol, amount, guard=False):
    suffix = '_guard100' if guard else ''
    return OUT / 'quotes' / f'{provider}_{symbol}_{amount}{suffix}.json'


def quote(provider, symbol, amount, guard=False):
    amount = int(amount)
    path = filename(provider, symbol, amount, guard)
    if path.exists():
        return json.loads(path.read_text())
    token, decimals = TOKENS[symbol]
    if provider == 'kyber':
        url = 'https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'
        params = {'tokenIn': SKY, 'tokenOut': token, 'amountIn': str(amount)}
    else:
        url = 'https://api.paraswap.io/prices'
        params = {'srcToken': SKY, 'destToken': token, 'srcDecimals': 18, 'destDecimals': decimals,
                  'amount': str(amount), 'side': 'SELL', 'network': 1, 'version': '6.2'}
        if guard:
            params['maxImpact'] = '100'
    raw = {'provider': provider, 'output_symbol': symbol, 'input_token': SKY, 'output_token': token,
           'input_raw': str(amount), 'output_decimals': decimals, 'url': url, 'params': params,
           'controlled_wider_impact_guard': guard, 'attempts': []}
    for attempt in range(3):
        # Keep per-provider request starts at least 1.15 seconds apart, and use
        # at most two workers globally. No automatic quote freshness claims.
        with LOCK:
            pause = max(0, 1.15 - (time.monotonic() - LAST_REQUEST.get(provider, 0)))
            if pause:
                time.sleep(pause)
            LAST_REQUEST[provider] = time.monotonic()
        started = now()
        try:
            r = requests.get(url, params=params, timeout=45, headers={'Accept': 'application/json'})
            try:
                body = r.json()
            except ValueError:
                body = {'response_text': r.text}
            observation = {'started_at_utc': started, 'received_at_utc': now(), 'http_status': r.status_code,
                           'response': body, 'response_headers': dict(r.headers)}
            raw['attempts'].append(observation)
            if r.status_code == 429 and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            raw.update(observation)
            break
        except requests.RequestException as error:
            raw['transport_error'] = type(error).__name__
            raw['received_at_utc'] = now()
            break
    save(path, raw)
    row = parse(raw, path)
    print(provider, symbol, f'{amount/WAD:.3f}', row['http_status'], row['output_units_after_fee'], flush=True)
    return raw


def parse(raw, path=None):
    body = raw.get('response', {})
    if raw['provider'] == 'kyber':
        route = body.get('data', {}).get('routeSummary', {})
        before = after = route.get('amountOut')
        success = body.get('code') == 0
        gas, gas_usd = route.get('gas'), route.get('gasUsd')
        fees = route.get('extraFee')
        route_text = '; '.join(' -> '.join(h['exchange'] for h in l) for l in route.get('route', []))
        blocks = sorted({h.get('poolExtra', {}).get('blockNumber', 0) for l in route.get('route', []) for h in l})
        route_block = None
    else:
        route = body.get('priceRoute', {})
        before, after = route.get('destAmount'), route.get('destAmountAfterFee', route.get('destAmount'))
        success = not body.get('error')
        gas, gas_usd = route.get('gasCost'), route.get('gasCostUSD')
        fees = {'partner': route.get('partner'), 'partnerFee': route.get('partnerFee')}
        route_text = '; '.join(' -> '.join('+'.join(e['exchange'] for e in s['swapExchanges'])
                                         for s in l['swaps']) for l in route.get('bestRoute', []))
        blocks = sorted({int(e.get('data', {}).get('blockNumber') or 0) for l in route.get('bestRoute', [])
                         for s in l['swaps'] for e in s['swapExchanges']})
        route_block = route.get('blockNumber')
    q = Decimal(raw['input_raw']) / WAD
    output = Decimal(after) / 10**raw['output_decimals'] if after is not None else None
    usd = output * FX[raw['output_symbol']] if output is not None else None
    accepted = raw.get('http_status') == 200 and success and output is not None
    return {'provider': raw['provider'], 'output_symbol': raw['output_symbol'], 'input_raw': raw['input_raw'],
            'sky_quantity': str(q), 'common_reference_usd_per_sky': str(P0), 'reference_notional_usd': str(q*P0),
            'output_usd_fx': str(FX[raw['output_symbol']]), 'output_raw_before_fee': before,
            'output_raw_after_fee': after, 'output_units_after_fee': str(output) if output is not None else None,
            'proceeds_usd_after_swap_fees_before_gas': str(usd) if usd is not None else None,
            'average_usd_per_sky': str(usd/q) if usd is not None and q else None,
            'average_shortfall_percent_vs_common_reference': str((1-usd/(q*P0))*100) if usd is not None and q else None,
            'gas_units_api_estimate': gas, 'gas_usd_api_estimate': gas_usd,
            'fee_metadata': json.dumps(fees), 'http_status': raw.get('http_status'), 'api_success': accepted,
            'classification': ('api_accepted_not_execution_verified' if accepted else
                               'diagnostic_route_api_rejected' if output is not None else 'unavailable'),
            'controlled_wider_impact_guard': raw.get('controlled_wider_impact_guard', False),
            'error': body.get('error'), 'received_at_utc': raw.get('received_at_utc'),
            'route_block': route_block, 'route_hop_blocks': json.dumps(blocks), 'route': route_text,
            'raw_path': str(path.relative_to(ROOT)) if path else None}


def reference():
    snap = json.loads((OUT / 'snapshot.json').read_text())
    rpc = ResearchRpc()
    psm = '0xf6e72db5454dd049d0788e411b06cfaf16853042'
    tin, tout = rpc.call_many([(psm, 'tin()', [], ['uint256']), (psm, 'tout()', [], ['uint256'])], snap['block'])
    assert tin == tout == 0
    result = {'reference_usd_per_sky': str(P0), 'reference_method': 'Median Coinbase SKY/USD mid, Kraken SKY/USD mid, OKX SKY/USDT mid normalized by Kraken USDT/USD',
              'reference_times_utc': '2026-11-19 03:32:31–03:32:32 UTC',
              'coinbase_mid_usd': '0.048795', 'kraken_mid_usd': '0.048800', 'okx_mid_usd': '0.04879455525',
              'token_fx_usd': {k: str(v) for k, v in FX.items()},
              'usds_fx_basis': 'USDS→USDC via existing Sky PSM with tin=tout=0 at pinned block, then fixed USDC/USD mid; capacity and conversion gas separate',
              'psm': psm, 'psm_tin_raw': str(tin), 'psm_tout_raw': str(tout), 'block': snap['block'],
              'cex_raw_directory': 'data/live/sky-exit-2026-11-19/cex/raw',
              'fixed_200m_usd_sky_raw': str(q_from_notional(200000000))}
    save(OUT / 'reference.json', result)
    return result


def summarize():
    rows = [parse(json.loads(p.read_text()), p) for p in sorted((OUT / 'quotes').glob('*.json'))]
    rows.sort(key=lambda r: (int(r['input_raw']), r['provider'], r['output_symbol'], r['controlled_wider_impact_guard']))
    # Supplement fixed common-reference comparisons with each provider/endpoint's
    # own smallest saved trade. The two denominators must never be conflated.
    baselines={}
    for row in rows:
        key=row['provider'],row['output_symbol']
        if row['api_success'] and key not in baselines:
            baselines[key]=Decimal(row['average_usd_per_sky'])
    for row in rows:
        local=baselines.get((row['provider'],row['output_symbol']))
        row['provider_endpoint_small_trade_usd_per_sky']=str(local) if local else None
        row['average_shortfall_percent_vs_provider_endpoint_small_trade']=(
            str((1-Decimal(row['average_usd_per_sky'])/local)*100)
            if local and row['average_usd_per_sky'] is not None else None)
    csvwrite(OUT / 'quote_ladder.csv', rows); save(OUT / 'quote_ladder.json', rows)
    envelope = []
    for amount in sorted({int(r['input_raw']) for r in rows}):
        options = [r for r in rows if int(r['input_raw']) == amount and r['api_success']]
        if not options:
            continue
        best = max(options, key=lambda r: Decimal(r['proceeds_usd_after_swap_fees_before_gas']))
        envelope.append({**best, 'scope': 'best single captured route at this input; providers/outputs are alternatives, never added'})
    csvwrite(OUT / 'best_measured_envelope.csv', envelope); save(OUT / 'best_measured_envelope.json', envelope)
    secants = []
    for lo, hi in zip(envelope, envelope[1:]):
        q0, q1 = Decimal(lo['sky_quantity']), Decimal(hi['sky_quantity'])
        c0, c1 = Decimal(lo['proceeds_usd_after_swap_fees_before_gas']), Decimal(hi['proceeds_usd_after_swap_fees_before_gas'])
        p = (c1-c0)/(q1-q0)
        secants.append({'sky_quantity_low': str(q0), 'sky_quantity_high': str(q1), 'sky_quantity_mid': str((q0+q1)/2),
                        'reference_notional_low_usd': str(q0*P0), 'reference_notional_high_usd': str(q1*P0),
                        'incremental_cash_usd': str(c1-c0), 'secant_usd_per_sky': str(p),
                        'secant_drop_percent_vs_common_reference': str((1-p/P0)*100),
                        'low_route': lo['raw_path'], 'high_route': hi['raw_path'],
                        'nonmonotone_cash_flag': c1<c0, 'not_exact_terminal_price': True,
                        'method': 'Adjacent independent quote envelope finite difference; time/optimizer changes can create noise'})
    csvwrite(OUT / 'marginal_secants.csv', secants); save(OUT / 'marginal_secants.json', secants)
    # Local small-trade quote references remain separate from common USD/SKY.
    local = []
    for provider in ['kyber', 'velora']:
        for symbol in TOKENS:
            options = [r for r in rows if r['provider']==provider and r['output_symbol']==symbol and r['api_success']]
            if options:
                b = min(options, key=lambda r:int(r['input_raw']))
                local.append({'provider':provider,'output_symbol':symbol,'sky_quantity':b['sky_quantity'],
                              'small_trade_usd_per_sky':b['average_usd_per_sky'],'raw_path':b['raw_path'],
                              'received_at_utc':b['received_at_utc']})
    save(OUT/'local_small_trade_references.json',local)
    return rows


def best_at(amount, all_outputs=False):
    """Best captured exact-input route, not a sum or globally optimal claim."""
    symbols=list(TOKENS) if all_outputs else ['USDC']
    specs=[(p,s,int(amount),False) for p in ['kyber','velora'] for s in symbols]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        raws=list(pool.map(lambda a:quote(*a),specs))
    rows=[parse(r,filename(r['provider'],r['output_symbol'],int(r['input_raw']))) for r in raws]
    # Also retain a better previously measured alternative endpoint at exactly Q.
    for p in ['kyber','velora']:
        for s in TOKENS:
            path=filename(p,s,int(amount))
            if path.exists() and not any(r['provider']==p and r['output_symbol']==s for r in rows):
                rows.append(parse(json.loads(path.read_text()),path))
    valid=[r for r in rows if r['api_success']]
    return max(valid,key=lambda r:Decimal(r['proceeds_usd_after_swap_fees_before_gas'])) if valid else None


def metric_at(amount, mode):
    amount=int(amount)
    if mode=='average_execution':
        row=best_at(amount)
        if not row:return {'valid':False,'reason':'no accepted quote','input_raw':str(amount)}
        p=Decimal(row['average_usd_per_sky'])
        return {'valid':True,'input_raw':str(amount),'usd_per_sky':str(p),
                'drop_percent_common':str((1-p/P0)*100),'route':row}
    width=max(1000*WAD,amount//40)  # centered +/-2.5%; disclose finite interval.
    low,high=max(1,amount-width),amount+width
    a,b=best_at(low),best_at(high)
    if not a or not b:return {'valid':False,'reason':'no accepted quote at finite-difference endpoint','input_raw':str(amount)}
    c0=Decimal(a['proceeds_usd_after_swap_fees_before_gas']);c1=Decimal(b['proceeds_usd_after_swap_fees_before_gas'])
    p=(c1-c0)/(Decimal(high-low)/WAD)
    valid=p>0 and p<P0*Decimal('1.1')
    return {'valid':valid,'reason':None if valid else 'nonmonotone or excessively noisy finite difference',
            'input_raw':str(amount),'usd_per_sky':str(p),'drop_percent_common':str((1-p/P0)*100),
            'finite_difference_low_raw':str(low),'finite_difference_high_raw':str(high),
            'low_route':a,'high_route':b,'not_exact_terminal_price':True}


def refine_thresholds():
    """Bounded bisection around five depth bands; report brackets, not false precision.

    USDC Kyber/Velora candidate envelopes determine refinement. Six endpoint
    alternatives are checked at each retained safe endpoint afterwards. Marginal
    means a centered +/-2.5% finite-difference slope, not an infinitesimal proof.
    """
    summarize()
    envelope=json.loads((OUT/'best_measured_envelope.json').read_text())
    out=[]
    for mode in ['average_execution','marginal_finite_difference']:
        for threshold in [1,2,5,10,20]:
            # An average-loss threshold supplies a conservative high starting Q
            # for a concave proceeds curve; actual finite-difference checks decide.
            above=[r for r in envelope if Decimal(r['average_shortfall_percent_vs_common_reference'])>=threshold]
            if not above:
                out.append({'definition':mode,'threshold_drop_percent':threshold,'status':'not bracketed in measured range'})
                continue
            high=int(min(above,key=lambda r:int(r['input_raw']))['input_raw'])
            low=max(1,high//32)
            lm,hm=metric_at(low,mode),metric_at(high,mode)
            for _ in range(5):
                if lm['valid'] and Decimal(lm['drop_percent_common'])<=threshold:break
                low=max(1,low//2);lm=metric_at(low,mode)
            for _ in range(4):
                if hm['valid'] and Decimal(hm['drop_percent_common'])>=threshold:break
                high*=2;hm=metric_at(high,mode)
            history=[lm,hm]
            status='bracketed'
            if not(lm['valid'] and hm['valid'] and Decimal(lm['drop_percent_common'])<=threshold<=Decimal(hm['drop_percent_common'])):
                status='unreliable_or_unbracketed'
            else:
                # At most seven bisections from a broad low/high interval.
                for _ in range(7):
                    if Decimal(high-low)/max(low,1)<Decimal('0.015'):break
                    mid=(low+high)//2;mm=metric_at(mid,mode);history.append(mm)
                    if not mm['valid']:
                        status='noisy_finite_difference_stopped';break
                    if Decimal(mm['drop_percent_common'])<=threshold:low,lm=mid,mm
                    else:high,hm=mid,mm
            best=best_at(low,all_outputs=True)
            obj={'definition':mode,'threshold_drop_percent':threshold,'status':status,
                 'low_input_raw':str(low),'high_input_raw':str(high),
                 'sky_quantity_low':str(Decimal(low)/WAD),'sky_quantity_high':str(Decimal(high)/WAD),
                 'reference_notional_low_usd':str(Decimal(low)/WAD*P0),'reference_notional_high_usd':str(Decimal(high)/WAD*P0),
                 'metric_low':lm,'metric_high':hm,'best_safe_input_route':best,'search_observations':history,
                 'scope':'USDC candidate-envelope bisection, all three output endpoints checked at retained low Q; live API snapshots at different times'}
            out.append(obj);save(OUT/'threshold_search.json',out);summarize()
            print('THRESHOLD',mode,threshold,status,float(Decimal(low)/WAD*P0),float(Decimal(high)/WAD*P0),flush=True)
    rows=[]
    local=max((Decimal(r['small_trade_usd_per_sky']) for r in json.loads((OUT/'local_small_trade_references.json').read_text())),default=P0)
    for x in out:
        if 'low_input_raw' not in x:continue
        q=Decimal(x['low_input_raw'])/WAD;r=x['best_safe_input_route'];c=Decimal(r['proceeds_usd_after_swap_fees_before_gas']) if r else None
        lp=Decimal(x['metric_low']['usd_per_sky']) if x['metric_low'].get('usd_per_sky') else None
        hp=Decimal(x['metric_high']['usd_per_sky']) if x['metric_high'].get('usd_per_sky') else None
        rows.append({'definition':x['definition'],'threshold_drop_percent_common':x['threshold_drop_percent'],
                     'status':x['status'],'sky_quantity_low':x['sky_quantity_low'],'sky_quantity_high':x['sky_quantity_high'],
                     'reference_notional_low_usd':x['reference_notional_low_usd'],'reference_notional_high_usd':x['reference_notional_high_usd'],
                     'proceeds_usd_at_low':str(c) if c is not None else None,
                     'average_usd_per_sky_at_low':str(c/q) if c is not None else None,
                     'average_shortfall_percent_common_at_low':str((1-c/q/P0)*100) if c is not None else None,
                     'metric_drop_percent_common_low':str((1-lp/P0)*100) if lp else None,
                     'metric_drop_percent_common_high':str((1-hp/P0)*100) if hp else None,
                     'best_small_trade_usd_per_sky':str(local),
                     'metric_drop_percent_local_small_trade_low':str((1-lp/local)*100) if lp else None,
                     'metric_drop_percent_local_small_trade_high':str((1-hp/local)*100) if hp else None,
                     'best_route_provider':r['provider'] if r else None,'best_output_symbol':r['output_symbol'] if r else None,
                     'finite_difference_warning':'Centered +/-2.5% quantity; API times/optimizer may differ; not exact terminal price' if x['definition'].startswith('marginal') else None})
    csvwrite(OUT/'thresholds.csv',rows);save(OUT/'thresholds.json',rows)
    return rows


def pool_control():
    s=json.loads((OUT/'snapshot.json').read_text());x=Decimal(s['sky_reserve_raw'])/WAD;y=Decimal(s['usds_reserve_raw'])/WAD
    f=Decimal('0.997'); fx=FX['USDS']; rows=[]
    for threshold in [1,2,5,10,20]:
        target=P0*(1-Decimal(threshold)/100)
        # Exact continuous-form derivative and average price, fee included;
        # raw-integer swap output retained below. These are ONE POOL only.
        q_marg=max(Decimal(0),((y*f*x*fx/target).sqrt()-x)/f)
        q_avg=max(Decimal(0),(y*f*fx/target-x)/f)
        for mode,q in [('marginal_derivative',q_marg),('average_execution',q_avg)]:
            raw=int(q*WAD);out_raw=raw*997*int(s['usds_reserve_raw'])//(int(s['sky_reserve_raw'])*1000+raw*997)
            cash=Decimal(out_raw)/WAD*fx
            rows.append({'threshold_drop_percent':threshold,'definition':mode,'sky_quantity':str(Decimal(raw)/WAD),
                         'reference_notional_usd':str(Decimal(raw)/WAD*P0),'proceeds_usd':str(cash),
                         'usds_out_raw':str(out_raw),'average_usd_per_sky':str(cash/(Decimal(raw)/WAD)) if raw else None,
                         'pool':s['v2_pool'],'block':s['block'],'scope':'single verified UniswapV2 pool only; not additive to aggregator depth'})
    csvwrite(OUT/'v2_exact_threshold_control.csv',rows);save(OUT/'v2_exact_threshold_control.json',rows)


def sweep():
    reference();pool_control()
    # Start with small reference, risk-relevant sizes and full scenario.
    priority=[100,100000,1000000,10000000,200000000]+[n for n in NOTIONALS if n not in [100,100000,1000000,10000000,200000000]]
    specs=[]
    for n in priority:
        q=q_from_notional(n)
        specs.extend(('kyber',s,q,False) for s in TOKENS)
        specs.append(('velora','USDC',q,False))
        if n in [100,1000000,10000000,200000000]:
            specs.extend(('velora',s,q,False) for s in ['USDT','USDS'])
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for _ in pool.map(lambda args:quote(*args),specs):
            summarize()


def simulate_file(path, label, block=None, refresh=False):
    from scripts import router_execution_audit as probe
    probe.OUT=OUT/'execution';probe.BALANCE_SLOTS[SKY]=2
    raw=json.loads(path.read_text())
    artifact,meta=probe.build(raw['provider'],raw['response'],label,100)
    if not meta:
        return {'label':label,'build_failed':True,'http_status':artifact.get('http_status')}
    meta.update(quote_http_status=raw.get('http_status'),source_quote=str(path.relative_to(ROOT)),
                controlled_wider_impact_guard=raw.get('controlled_wider_impact_guard',False))
    probe.save(probe.OUT/(label+'_transaction.json'),meta)
    return probe.simulate(meta,label,block if block is not None else json.loads((OUT/'snapshot.json').read_text())['block'])


def stress_scenarios(cex_quantity, cex_gross_usd):
    """Independent full-sale and CEX-then-DEX stress cases; no trading authorization."""
    cex_raw=int(Decimal(cex_quantity)*WAD)
    pledged=9149116600441102947790765285
    cases=[('200m',q_from_notional(200000000),0),('full_pledged',pledged,0),
           ('200m_residual',q_from_notional(200000000)-cex_raw,cex_raw),
           ('full_pledged_residual',pledged-cex_raw,cex_raw)]
    manifest=[]
    for name,amount,cex_part in cases:
        # First preserve ordinary endpoint status, including diagnostic routes.
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda a:quote(*a),[(p,s,amount,False) for p in ['kyber','velora'] for s in TOKENS]))
        # At extreme size Velora's default impact guard rejects the route. A
        # separate, explicitly widened guard records what the same router can do.
        guarded=quote('velora','USDC',amount,True)
        options=[]
        for p in ['kyber','velora']:
            for s in TOKENS:
                path=filename(p,s,amount)
                options.append(parse(json.loads(path.read_text()),path))
        guard_path=filename('velora','USDC',amount,True)
        options.append(parse(guarded,guard_path))
        accepted=[r for r in options if r['api_success']]
        best=max(accepted,key=lambda r:Decimal(r['proceeds_usd_after_swap_fees_before_gas']))
        simulations={}
        kyber_label='kyber_'+name+'_USDC'
        existing=OUT/'execution'/(kyber_label+'_simulation.json')
        simulations['kyber_USDC']=(json.loads(existing.read_text()) if existing.exists()
                                    else simulate_file(filename('kyber','USDC',amount),kyber_label))
        best_path=ROOT/best['raw_path']
        if best['provider']=='kyber' and best['output_symbol']=='USDC':
            best_sim=simulations['kyber_USDC'];best_label=kyber_label
        else:
            best_label=best['provider']+'_'+name+'_'+best['output_symbol']+('_guard100' if best['controlled_wider_impact_guard'] else '')
            best_sim=simulate_file(best_path,best_label);simulations['best_captured']=best_sim
        verified=[]
        for result in simulations.values():
            d=result.get('decoded') or {}
            if d.get('router_success'):
                symbol=next(s for s,(address,_) in TOKENS.items() if address==result['metadata']['output'].lower())
                cash=Decimal(d['output_received'])/10**TOKENS[symbol][1]*FX[symbol]
                verified.append((cash,result,symbol))
        if verified:
            received,best_sim,best_verified_symbol=max(verified,key=lambda x:x[0]);best_label=best_sim['label']
        else:received=None;best_verified_symbol=None
        decoded=best_sim.get('decoded') or {}
        cex_cash=Decimal(cex_gross_usd) if cex_part else Decimal(0)
        entry={'scenario':name,'dex_input_sky_raw':str(amount),'dex_input_sky':str(Decimal(amount)/WAD),
               'cex_sky_raw':str(cex_part),'cex_sky':str(Decimal(cex_part)/WAD),
               'total_sky_raw':str(amount+cex_part),'total_reference_mark_usd':str(Decimal(amount+cex_part)/WAD*P0),
               'cex_gross_usd':str(cex_cash),'best_captured_route':best,
               'best_simulation_path':str((OUT/'execution'/(best_label+'_simulation.json')).relative_to(ROOT)),
               'best_router_simulation_success':decoded.get('router_success'),
               'best_verified_output_symbol':best_verified_symbol,
               'best_simulated_dex_proceeds_usd_after_swap_fees_before_gas':str(received) if received is not None else None,
               'combined_usd_before_cex_taker_fees_and_gas':str(cex_cash+received) if received is not None else None,
               'scope':'Counterfactual immediate sale from a synthetic unencumbered wallet, not currently auctionable collateral; CEX+DEX assumes displayed liquidity survives both legs'}
        manifest.append(entry);save(OUT/'stress_scenarios.json',manifest);summarize()
    rows=[]
    for x in manifest:
        rows.append({k:v for k,v in x.items() if k!='best_captured_route'})
    csvwrite(OUT/'stress_scenarios.csv',rows)
    return manifest


def validate():
    rows=summarize();checks=[];seen=set()
    for r in rows:
        key=(r['provider'],r['output_symbol'],r['input_raw'],r['controlled_wider_impact_guard'])
        assert key not in seen;seen.add(key)
        assert Decimal(r['common_reference_usd_per_sky'])==P0
        assert Decimal(r['reference_notional_usd'])==Decimal(r['input_raw'])/WAD*P0
        if r['api_success']:assert r['http_status']==200 and int(r['output_raw_after_fee'])>0
        if r['http_status']!=200 and r['output_raw_after_fee']:assert r['classification']=='diagnostic_route_api_rejected'
        if r['output_raw_after_fee'] is not None:
            assert int(r['output_raw_after_fee'])<=int(r['output_raw_before_fee'])
            expected=Decimal(r['output_raw_after_fee'])/10**TOKENS[r['output_symbol']][1]*FX[r['output_symbol']]
            assert expected==Decimal(r['proceeds_usd_after_swap_fees_before_gas'])
    checks.extend(['unique provider/endpoint/input/guard observations','one fixed USD reference and explicit FX',
                   'integer input and output decimal arithmetic','HTTP-rejected diagnostics excluded from accepted routes',
                   'after-fee output does not exceed before-fee output'])
    search=OUT/'threshold_search.json'
    if search.exists():
        for r in json.loads(search.read_text()):
            if r['status']=='bracketed':
                assert r['metric_low']['valid'] and r['metric_high']['valid']
                assert Decimal(r['metric_low']['drop_percent_common'])<=r['threshold_drop_percent']<=Decimal(r['metric_high']['drop_percent_common'])
        checks.append('reported bisection brackets straddle target under saved quote metric')
    simulations=[]
    for path in sorted((OUT/'execution').glob('*_simulation.json')):
        x=json.loads(path.read_text());m=x['metadata'];d=x.get('decoded') or {}
        assert x['balance_slot']==2 and m['input'].lower()==SKY
        override=x['request']['params'][2]
        assert set(a.lower() for a in override)=={SKY,m['wallet'].lower()}
        assert set(override[SKY])=={'stateDiff'} and len(override[SKY]['stateDiff'])==1
        if d.get('router_success'):
            assert d['input_consumed']==m['amount'] and d['output_received']>0
        simulations.append({'label':x['label'],'provider':m['provider'],'block':x['block'],
                            'input_sky_raw':str(m['amount']),'input_sky':str(Decimal(m['amount'])/WAD),
                            'output_token':m['output'],'router_success':d.get('router_success'),
                            'output_received_raw':str(d['output_received']) if 'output_received' in d else None,
                            'quote_difference_bps':d.get('output_vs_quote_bps'),'internal_gas':d.get('router_internal_gas'),
                            'artifact':str(path.relative_to(ROOT))})
    checks.append('simulation overrides restricted to synthetic wallet code and its SKY balance slot; passing cases consume exact input')
    stress=OUT/'stress_scenarios.json'
    if stress.exists():
        for r in json.loads(stress.read_text()):
            assert int(r['total_sky_raw'])==int(r['dex_input_sky_raw'])+int(r['cex_sky_raw'])
        checks.append('stress scenario exact collateral quantity conservation')
        cex_path=OUT.parent/'cex/aggregate_bands.csv'
        if cex_path.exists():
            cex=next(x for x in csv.DictReader(cex_path.open()) if x['group']=='all_measured_selected_books' and x['downside_pct']=='20')
            for r in json.loads(stress.read_text()):
                if int(r['cex_sky_raw']):
                    assert int(r['cex_sky_raw'])==int(Decimal(cex['cumulative_sky'])*WAD)
                    assert abs(Decimal(r['cex_gross_usd'])-Decimal(cex['gross_proceeds_usd_mark']))<Decimal('0.000000001')
            checks.append('residual quantity and CEX cash reconcile to final all-measured 20% CEX band')
    csvwrite(OUT/'execution_summary.csv',simulations);save(OUT/'execution_summary.json',simulations)
    result={'validated_at_utc':now(),'quote_count':len(rows),'accepted_quotes':sum(r['api_success'] for r in rows),
            'diagnostic_quotes':sum(r['classification']=='diagnostic_route_api_rejected' for r in rows),
            'checks_passed':checks,'simulation_count':len(simulations),
            'successful_simulations':sum(r['router_success'] is True for r in simulations)}
    save(OUT/'validation.json',result);return result


def write_report():
    result=validate();rows=json.loads((OUT/'quote_ladder.json').read_text())
    thresholds=json.loads((OUT/'thresholds.json').read_text()) if (OUT/'thresholds.json').exists() else []
    stress=json.loads((OUT/'stress_scenarios.json').read_text()) if (OUT/'stress_scenarios.json').exists() else []
    s=json.loads((OUT/'snapshot.json').read_text())
    lines=['# Ethereum SKY DEX exit depth — 19 November 2026','',
           'This study measures exact-input sales of Ethereum SKY into USDC, USDT, and USDS using saved KyberSwap and Velora routes. The providers and settlement endpoints overlap in their underlying pools. Each quoted route is an alternative way to sell the same SKY inventory. The headline depth uses the best captured route at each measured input. A globally optimal allocation across every Ethereum venue would require a wider search.','',
           f'Controls and simulations use Ethereum block **{s["block"]:,}**, timestamp **{s["datetime_utc"]}**, and hash `{s["block_hash"]}`. This was the latest block at retrieval and was still awaiting finality. Public API quote observations span **{min(r["received_at_utc"] for r in rows)} to {max(r["received_at_utc"] for r in rows)}**. Those quotes use each provider’s live state. The evidence preserves their original output amounts alongside the separate common-block controls.','',
           'The common reference is **$0.048795 per SKY**, the median of Coinbase SKY/USD, Kraken SKY/USD, and FX-normalized OKX SKY/USDT mids at 03:32:31–32 UTC. Fixed valuation rates are USDC/USD 0.99975 and USDT/USD 0.998865. USDS is valued through the Sky PSM conversion into USDC, followed by the USDC/USD rate. An on-chain check confirmed `tin=tout=0`. The routes deliver native USDC, USDT, or USDS. Dollar figures value those stablecoin proceeds, and receiving fiat would require a separate conversion. Every row also carries its provider and endpoint’s small-trade reference, allowing the reader to distinguish a local DEX premium or discount from sale impact.','',
           'Average execution loss means `1 − total dollar proceeds / (SKY sold × reference price)`. Marginal depth estimates the price for additional SKY near the sale size through finite differences. A 20% average loss can accompany a larger drop in the final traded price. Route output includes swap and quoted partner fees. Gas is reported separately. CEX combination figures exclude CEX taker fees and gas.','',
           '| Price-drop definition | Target vs common reference | SKY input bracket | Reference input value bracket | Cash at retained lower input |','|---|---:|---:|---:|---:|']
    for r in thresholds:
        mode='Average execution' if r['definition']=='average_execution' else 'Marginal finite difference'
        lines.append(f'| {mode} | {r["threshold_drop_percent_common"]}% | {float(r["sky_quantity_low"]):,.0f}–{float(r["sky_quantity_high"]):,.0f} | ${float(r["reference_notional_low_usd"]):,.0f}–${float(r["reference_notional_high_usd"]):,.0f} | ${float(r["proceeds_usd_at_low"]):,.0f} |')
    lines.extend(['','The marginal metric is the centered slope `[C(1.025Q) − C(0.975Q)] / (0.05Q)`, with a minimum half-width of 1,000 SKY, using independently quoted candidate routes. It estimates the average incremental price over that interval. An exact final pool price would require a separate state calculation. Bisection uses the best captured Kyber/Velora USDC outputs. All three settlement endpoints are compared at each retained lower input. USDT or USDS outputs can be better at individual points, so the bounds apply to the stated candidate search. The exact input/quote pairs and every bisection observation are retained in `threshold_search.json`.', '',
                  'Quotes were acquired at different times and route optimization is discrete. This can make the apparent cash curve or its finite differences noisy. For example, the initial $100,000 Kyber/USDC observation showed approximately 0.9917% average shortfall, while the later 1% bisection returned a lower input bracket. One of 142 densely adjacent cash intervals decreases near $902,000 input. That interval produces an economically unusable raw secant and should be flagged as quote noise. The displayed brackets describe the saved search observations and can differ from earlier or later quotes. The evidence retains the raw adjacent secants and flags for decreasing cash. At retained band inputs, allowing USDT/USDS settlement improves captured cash by 0–14.24 basis points relative to the USDC candidates. The cash column includes those improvements, and the bisection retains its stated USDC scope.', '',
                  'The verified Uniswap V2 SKY/USDS pool `0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c` held **78,505,155.496790 SKY and 3,844,039.685115 USDS** at the common block. Its fee-free reserve mid was 0.048965442598 USDS/SKY. An exact constant-product control includes the pool’s 0.3% fee and computes average and marginal thresholds directly from those reserves. This single-pool control is shown separately because aggregator routes already use its inventory. Its 20% marginal-derivative threshold is approximately $454,008 of reference SKY value, versus approximately $961,663 for 20% average loss. See `v2_exact_threshold_control.csv`.','',
                  'The fixed $200 million input is 4,098,780,612.767701608771390511 SKY. Actual debt-bearing pledged collateral is 9,149,116,600.441102947790765285 SKY at this block, confirmed separately by the complete urn inventory. Debt-free locked SKY is excluded. Selling all pledged collateral is an intentionally severe stress test. The sale simulates an unencumbered owner. Currently the auction circuit breaker prevents this disposition. The simulation scope covers an immediate sale from a synthetic wallet. Repayment, collateral unlocking, auction pacing, market-maker replenishment, arbitrage inflows, and off-chain buyers would require additional modeling.', '',
                  '| Stress scenario | DEX SKY input | Best simulated DEX cash, USD mark | CEX gross cash | Conditional combined cash |','|---|---:|---:|---:|---:|'])
    scenario_labels={'200m':'$200 million sale on DEXs',
                     'full_pledged':'All pledged SKY sold on DEXs',
                     '200m_residual':'$200 million sale through CEXs, then DEXs',
                     'full_pledged_residual':'All pledged SKY through CEXs, then DEXs'}
    for x in stress:
        cash=x['best_simulated_dex_proceeds_usd_after_swap_fees_before_gas'];combined=x['combined_usd_before_cex_taker_fees_and_gas']
        label=scenario_labels.get(x['scenario'],x['scenario'].replace('_',' ').capitalize())
        lines.append(f'| {label} | {float(x["dex_input_sky"]):,.6f} | '+(f'${float(cash):,.2f}' if cash else 'unverified')+f' | ${float(x["cex_gross_usd"]):,.2f} | '+(f'${float(combined):,.2f}' if combined else 'unverified')+' |')
    lines.extend(['','The two residual scenarios first remove **55,752,161.38646135304630592 SKY**, the final 27-book CEX inventory at a 20% bid-price cutoff, with gross proceeds of **$2,647,346.0992705382452**. They then quote and simulate the remaining tokens on DEXs. CEX and DEX snapshots are independent. Shared market makers, transfers, fees, order limits, latency, and liquidity withdrawal can invalidate this conditional combination. Each token and each cash receipt is counted once. Native output amounts, chosen provider, original impact guard, and each execution artifact are retained in `stress_scenarios.json`.', '',
                  'Velora default HTTP 400 responses containing a `priceRoute` are retained as diagnostic rejected routes. For extreme stress inputs, a separate request explicitly sets `maxImpact=100`. Those controlled quotes are labeled and their unsigned calldata is simulated. This setting permits a quote with a larger price impact while preserving existing pool liquidity. The evidence also preserves each original rejection. Kyber and Velora are benchmarked using identical integer SKY input, and Velora output uses `destAmountAfterFee`.', '',
                  'Execution checks use the existing research router probe. The SKY balance mapping was independently verified at slot 2 against a real pool holder. The overrides fund the synthetic wallet’s SKY balance entry and install its helper runtime. Pool reserves, oracle values, maker inventories, router code, and protocol limits retain their actual state. Passing simulations consume the entire specified SKY input and measure actual recipient output at the common block. A later transaction would require a fresh execution check. The work used unsigned calldata and read-only calls.', '',
                  f'**{len(result["checks_passed"])} consistency checks passed**, covering **{result["quote_count"]} quote records** and **{result["successful_simulations"]}/{result["simulation_count"]} successful saved simulations**. The directory `data/live/sky-exit-2026-11-19/dex/` contains full quote envelopes, the shared reference, reserve snapshot, both depth definitions, every search observation, all simulation requests/responses, and exact CEX residual arithmetic.', '',
                  '```bash','.venv/bin/python scripts/sky_dex_depth_20261119.py --validate --report',
                  '# Optional collection of missing quotes. Existing responses are reused.',
                  '.venv/bin/python scripts/sky_dex_depth_20261119.py --collect',
                  '.venv/bin/python scripts/sky_dex_depth_20261119.py --refine','```','',
                  'The interfaces are documented in the [Kyber aggregator API](https://api-docs.kyberswap.com/aggregator-api.html), [Velora Market API](https://www.velora.xyz/docs/api-reference/market/prices), and [Uniswap V2 pair source](https://github.com/Uniswap/v2-core/blob/master/contracts/UniswapV2Pair.sol). The saved API and Ethereum records support the numerical findings.'])
    path=ROOT/'reports/sky_dex_depth_2026-11-19.md';path.write_text('\n'.join(lines)+'\n')


def main():
    p=argparse.ArgumentParser();p.add_argument('--collect',action='store_true');p.add_argument('--extra-raw',type=int)
    p.add_argument('--simulate',type=Path);p.add_argument('--label');p.add_argument('--block',type=int)
    p.add_argument('--refine',action='store_true')
    p.add_argument('--stress-cex-quantity');p.add_argument('--stress-cex-gross-usd')
    p.add_argument('--validate',action='store_true');p.add_argument('--report',action='store_true')
    args=p.parse_args()
    if args.collect:sweep()
    if args.extra_raw:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda a:quote(*a),[(p,s,args.extra_raw,False) for p in ['kyber','velora'] for s in TOKENS]))
    if args.simulate:simulate_file(args.simulate,args.label or args.simulate.stem,args.block)
    if args.refine:refine_thresholds()
    if args.stress_cex_quantity:
        if args.stress_cex_gross_usd is None:raise ValueError('--stress-cex-gross-usd required')
        stress_scenarios(args.stress_cex_quantity,args.stress_cex_gross_usd)
    if args.validate:validate()
    if args.report:write_report()
    summarize();pool_control()


if __name__=='__main__':main()
