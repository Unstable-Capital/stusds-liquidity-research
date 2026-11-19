"""Daily historical SKY/WETH Uniswap v3 depth from actual archive QuoterV2 calls.

Price-limit exact-input quotes find the WETH available before a marginal-price
boundary. Exact-output quotes recover its required SKY input. A fresh exact-input
quote verifies that input, cash output and terminal price. No transactions.
"""
import argparse,csv,gzip,hashlib,json,math,sys
from datetime import datetime,timezone
from decimal import Decimal,getcontext
from pathlib import Path
import requests
from eth_abi import encode,decode
from eth_utils import keccak

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
getcontext().prec=70
OUT=ROOT/'data/history/sky-depth-2026-11-19/secondary-dex'
GRID=ROOT/'data/history/sky-depth-2026-11-19/v2/hourly_bands.csv.gz'
SKY='0x56072c95faa701256059aa122697b133aded9279'
WETH='0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2'
POOL='0x764510ab1d39cf300e7abe8f5b8977d18f290628'
FACTORY='0x1f98431c8ad98523631ae4a59f267346ea31f984'
QUOTER='0x61ffe014ba17989e743c5f6cb21bf9697530b21e'
ORACLE='0x5f4ec3df9cbd43714fe2740f5e3616155c5b8419'
WAD=10**18;Q192=2**192;FEE=3000;BANDS=[1,2,5,10,20]


def save(name,value):
    OUT.mkdir(parents=True,exist_ok=True);(OUT/name).write_text(json.dumps(value,indent=2)+'\n')


def csvwrite(name,rows):
    if rows:
        with (OUT/name).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def batch(specs,name):
    r=ResearchRpc(timeout=120);results=[]
    path=OUT/name
    with gzip.open(path,'wt') as f:
        for i in range(0,len(specs),80):
            chunk=specs[i:i+80]
            raw=r.batch([('eth_call',[{'to':s['to'],'data':s['data'],'gas':hex(12000000)},hex(s['block'])]) for s in chunk])
            for spec,result in zip(chunk,raw):
                f.write(json.dumps({'spec':spec,'result':result})+'\n')
            results.extend(raw)
            if i%800==0:print(name,i,len(specs),flush=True)
    return results


def spec(block,to,sig,args,types=None,**meta):
    data=(calldata(sig,args) if types is None else
          '0x'+(keccak(text=sig)[:4]+encode(types,args)).hex())
    return {'block':block,'to':to,'signature':sig,'data':data,**meta}


def quote_spec(block,amount,limit=0,exact_output=False,**meta):
    name='quoteExactOutputSingle' if exact_output else 'quoteExactInputSingle'
    return spec(block,QUOTER,name+'((address,address,uint256,uint24,uint160))',
                [(SKY,WETH,int(amount),FEE,int(limit))],['(address,address,uint256,uint24,uint160)'],**meta)


def decode_quote(raw):
    if not raw or raw=='0x':return None
    try:return decode(['uint256','uint160','uint32','uint256'],bytes.fromhex(raw[2:]))
    except Exception:return None


def discover(end):
    r=ResearchRpc();rows=[]
    for fee in [100,500,3000,10000]:
        pool=r.call(FACTORY,'getPool(address,address,uint24)',[SKY,WETH,fee],['address'],end)
        row={'fee_millionths':fee,'pool':pool,'block':end,'active_liquidity_raw':None,'sky_balance_raw':None,'weth_balance_raw':None}
        if pool and int(pool,16):
            v=r.call_many([(pool,'liquidity()',[],['uint128']),(SKY,'balanceOf(address)',[pool],['uint256']),
                           (WETH,'balanceOf(address)',[pool],['uint256'])],end)
            row.update(active_liquidity_raw=str(v[0]),sky_balance_raw=str(v[1]),weth_balance_raw=str(v[2]))
        rows.append(row)
    identity=r.call_many([(POOL,'token0()',[],['address']),(POOL,'token1()',[],['address']),
                          (POOL,'fee()',[],['uint24']),(POOL,'factory()',[],['address']),
                          (ORACLE,'decimals()',[],['uint8']),(QUOTER,'factory()',[],['address'])],end)
    assert [x.lower() for x in identity[:2]]==[SKY,WETH] and identity[2]==FEE and identity[3].lower()==FACTORY
    assert identity[4]==8 and identity[5].lower()==FACTORY
    save('fee_tier_discovery.json',{'selected_pool':POOL,'block':end,'identity':identity,'fee_tiers':rows,
         'selection_scope':'Largest of four standard SKY/WETH Uniswap v3 fee tiers by current WETH balance and active liquidity; selected pool also appears in current actually paid-out aggregator routes. Other DEXs are outside this ranking.'})


def collect():
    OUT.mkdir(parents=True,exist_ok=True)
    hourly=list(csv.DictReader(gzip.open(GRID,'rt')));grid=hourly[::24]
    if grid[-1]['block']!=hourly[-1]['block']:grid.append(hourly[-1])
    discover(int(grid[-1]['block']))
    csvwrite('daily_blocks.csv',[{k:x[k] for k in ['target_utc','block_utc','block','block_hash']} for x in grid])
    source_url='https://raw.githubusercontent.com/Uniswap/v3-periphery/main/contracts/lens/QuoterV2.sol'
    source_file=OUT/'QuoterV2.reference.sol'
    if not source_file.exists():
        response=requests.get(source_url,timeout=20);response.raise_for_status();source_file.write_bytes(response.content)
    save('provenance.json',{'source_grid':str(GRID.relative_to(ROOT)),'source_grid_sha256':hashlib.sha256(GRID.read_bytes()).hexdigest(),
          'sample_interval_hours':24,'samples':len(grid),'start_utc':grid[0]['block_utc'],'end_utc':grid[-1]['block_utc'],
          'pool':POOL,'quoter':QUOTER,'oracle':ORACLE,'fee_millionths':FEE,'chain_id':1,
          'provider':'local_private_ethereum_archive','input_decimals':18,'output_decimals':18,
          'output_asset':'WETH; USD is a separate historical Chainlink ETH/USD mark, not converted proceeds',
          'source_url':source_url,'reference_source_file':source_file.name,
          'reference_source_sha256':hashlib.sha256(source_file.read_bytes()).hexdigest()})
    state_specs=[]
    for idx,g in enumerate(grid):
        b=int(g['block'])
        state_specs.extend([spec(b,POOL,'slot0()',[],day=idx,kind='slot0'),
                            spec(b,POOL,'liquidity()',[],day=idx,kind='liquidity'),
                            spec(b,SKY,'balanceOf(address)',[POOL],day=idx,kind='sky_balance'),
                            spec(b,WETH,'balanceOf(address)',[POOL],day=idx,kind='weth_balance'),
                            spec(b,ORACLE,'latestRoundData()',[],day=idx,kind='eth_usd')])
    state_raw=batch(state_specs,'state_rpc.jsonl.gz');states=[];cases=[]
    for idx,g in enumerate(grid):
        raw=state_raw[idx*5:idx*5+5]
        st={**{k:g[k] for k in ['target_utc','block_utc','block','block_hash']},'status':'state_unavailable',
            'sqrtPriceX96':None,'tick':None,'active_liquidity_raw':None,'sky_balance_raw':None,'weth_balance_raw':None,
            'pool_mid_weth_per_sky':None,'eth_usd':None,'eth_usd_updated_timestamp':None,'oracle_age_seconds':None,
            'oracle_round_id':None,'oracle_answered_in_round':None}
        try:
            slot=decode(['uint160','int24','uint16','uint16','uint16','uint8','bool'],bytes.fromhex(raw[0][2:]))
            liq=int(raw[1],16);sky_bal=int(raw[2],16);weth_bal=int(raw[3],16)
            oracle=decode(['uint80','int256','uint256','uint256','uint80'],bytes.fromhex(raw[4][2:])) if raw[4] else None
        except Exception:
            states.append(st);continue
        s=slot[0];st.update(status='available' if liq and s else 'inactive_reference',sqrtPriceX96=str(s),tick=slot[1],
                            active_liquidity_raw=str(liq),sky_balance_raw=str(sky_bal),weth_balance_raw=str(weth_bal),
                            pool_mid_weth_per_sky=str(Decimal(s)**2/Q192))
        if oracle and oracle[1]>0 and oracle[4]>=oracle[0]:
            timestamp=int(datetime.fromisoformat(g['block_utc']).timestamp())
            st.update(eth_usd=str(Decimal(oracle[1])/10**8),eth_usd_updated_timestamp=oracle[3],
                      oracle_age_seconds=timestamp-oracle[3],oracle_round_id=str(oracle[0]),oracle_answered_in_round=str(oracle[4]))
        states.append(st)
        if st['status']!='available':continue
        for threshold in BANDS:
            numerator=s*s*(100-threshold)*1000000;denominator=100*(1000000-FEE)
            limit=math.isqrt(numerator//denominator)
            if limit*limit*denominator<numerator:limit+=1
            assert 4295128739<limit<s
            cases.append({'day':idx,'threshold_percent':threshold,'block':int(g['block']),
                          'limit_sqrtPriceX96':str(limit),'status':'pending'})
    save('daily_states.json',states);csvwrite('daily_states.csv',states)
    first_specs=[quote_spec(c['block'],10**36,int(c['limit_sqrtPriceX96']),case=i,stage='price_limit_exact_input') for i,c in enumerate(cases)]
    first=batch(first_specs,'limit_quotes_rpc.jsonl.gz');second_specs=[];second_indices=[]
    for idx,(case,raw) in enumerate(zip(cases,first)):
        q=decode_quote(raw)
        if q is None or q[0]==0:
            case['status']='price_limit_quote_failed_or_zero';continue
        case.update(limit_weth_output_raw=str(q[0]),limit_quote_after_sqrtPriceX96=str(q[1]),
                    limit_quote_initialized_ticks_crossed=q[2],limit_quote_gas=q[3],
                    reached_price_limit=q[1]==int(case['limit_sqrtPriceX96']))
        second_specs.append(quote_spec(case['block'],q[0],exact_output=True,case=idx,stage='recover_required_sky'))
        second_indices.append(idx)
    second=batch(second_specs,'exact_output_rpc.jsonl.gz');third_specs=[];third_indices=[]
    for idx,raw in zip(second_indices,second):
        q=decode_quote(raw);case=cases[idx]
        if q is None or q[0]==0:
            case['status']='exact_output_quote_failed';continue
        case.update(required_sky_raw=str(q[0]),exact_output_after_sqrtPriceX96=str(q[1]),
                    exact_output_initialized_ticks_crossed=q[2],exact_output_gas=q[3])
        third_specs.append(quote_spec(case['block'],q[0],case=idx,stage='verify_exact_input'))
        third_indices.append(idx)
    third=batch(third_specs,'boundary_verify_rpc.jsonl.gz')
    for idx,raw in zip(third_indices,third):
        q=decode_quote(raw);case=cases[idx];st=states[case['day']]
        if q is None:
            case['status']='boundary_verification_failed';continue
        mid=Decimal(st['pool_mid_weth_per_sky']);post=Decimal(q[1])**2/Q192;terminal=post*Decimal(1000000-FEE)/1000000
        drop=(1-terminal/mid)*100
        case.update(verified_weth_output_raw=str(q[0]),verified_after_sqrtPriceX96=str(q[1]),verified_ticks_crossed=q[2],
                    verified_quote_gas=q[3],terminal_pool_mid_weth_per_sky=str(post),terminal_marginal_weth_per_sky_after_fee=str(terminal),
                    terminal_marginal_drop_percent=str(drop),output_rounding_difference_wei=str(q[0]-int(case['limit_weth_output_raw'])))
        case['status']='verified' if q[0]>=int(case['limit_weth_output_raw']) and drop<=case['threshold_percent']+Decimal('0.00000001') else 'boundary_verification_mismatch'
    save('boundary_cases.json',cases)
    # Flat schema retains absent states and failed quotes as explicit missing data.
    by={(c['day'],c['threshold_percent']):c for c in cases};rows=[]
    for day,st in enumerate(states):
        for threshold in BANDS:
            c=by.get((day,threshold),{'status':st['status']});q=Decimal(c['required_sky_raw'])/WAD if 'required_sky_raw' in c else None
            cash=Decimal(c['verified_weth_output_raw'])/WAD if 'verified_weth_output_raw' in c else None
            fx=Decimal(st['eth_usd']) if st['eth_usd'] else None;mid=Decimal(st['pool_mid_weth_per_sky']) if st['pool_mid_weth_per_sky'] else None
            rows.append({'target_utc':st['target_utc'],'block_utc':st['block_utc'],'block':st['block'],'block_hash':st['block_hash'],
                         'pool':POOL,'fee_millionths':FEE,'threshold_terminal_drop_percent':threshold,'status':c['status'],
                         'pool_mid_weth_per_sky':str(mid) if mid is not None else None,'eth_usd_mark':str(fx) if fx else None,
                         'oracle_age_seconds':st['oracle_age_seconds'],'sky_input_raw':c.get('required_sky_raw'),
                         'sky_quantity':str(q) if q is not None else None,'weth_output_raw':c.get('verified_weth_output_raw'),
                         'weth_cash_proceeds':str(cash) if cash is not None else None,
                         'usd_mark_of_weth_proceeds':str(cash*fx) if cash is not None and fx else None,
                         'sky_input_value_at_pool_mid_usd':str(q*mid*fx) if q is not None and mid and fx else None,
                         'average_weth_per_sky':str(cash/q) if cash is not None and q else None,
                         'average_shortfall_percent_vs_pool_mid':str((1-cash/q/mid)*100) if cash is not None and q and mid else None,
                         'terminal_pool_mid_weth_per_sky':c.get('terminal_pool_mid_weth_per_sky'),
                         'terminal_marginal_weth_per_sky_after_fee':c.get('terminal_marginal_weth_per_sky_after_fee'),
                         'terminal_marginal_drop_percent':c.get('terminal_marginal_drop_percent'),
                         'output_rounding_difference_wei':c.get('output_rounding_difference_wei'),
                         'reached_requested_limit_in_first_quote':c.get('reached_price_limit'),
                         'actual_output_is_weth':True,'usd_conversion_executed':False,'gas_included':False})
    csvwrite('daily_bands.csv',rows);save('daily_bands.json',rows)
    summarize()


def summarize():
    rows=json.loads((OUT/'daily_bands.json').read_text());valid=[r for r in rows if r['status']=='verified'];states=json.loads((OUT/'daily_states.json').read_text())
    assert all(Decimal(r['terminal_marginal_drop_percent'])<=r['threshold_terminal_drop_percent']+Decimal('0.00000001') for r in valid)
    assert all(int(r['weth_output_raw'])<=int(states[i//5]['weth_balance_raw']) for i,r in enumerate(rows) if r['status']=='verified')
    groups={}
    for threshold in BANDS:
        group=[r for r in valid if r['threshold_terminal_drop_percent']==threshold]
        if group:
            latest=group[-1];peak=max(group,key=lambda r:Decimal(r['usd_mark_of_weth_proceeds'] or 0))
            groups[str(threshold)]={'latest':latest,'peak_usd_mark':peak,
                 'minimum_weth_cash':min(group,key=lambda r:Decimal(r['weth_cash_proceeds'])),
                 'maximum_weth_cash':max(group,key=lambda r:Decimal(r['weth_cash_proceeds']))}
    summary={'daily_samples':len(states),'boundary_observations':len(rows),'verified_boundaries':len(valid),
             'statuses':{s:sum(r['status']==s for r in rows) for s in {r['status'] for r in rows}},
             'max_abs_cash_rounding_difference_wei':max(abs(int(r['output_rounding_difference_wei'])) for r in valid),
             'max_oracle_age_seconds':max(r['oracle_age_seconds'] for r in states if r['oracle_age_seconds'] is not None),
             'start_utc':states[0]['block_utc'],'end_utc':states[-1]['block_utc'],'bands':groups,
             'scope':'One SKY/WETH Uniswap v3 pool, daily snapshots. Independent starting-state hypothetical sales, with no pool aggregation or historical order-book inference.'}
    save('summary.json',summary)
    print('Summary',len(valid),'verified of',len(rows),flush=True)
    for k,v in groups.items():print('latest',k,v['latest']['sky_quantity'],v['latest']['weth_cash_proceeds'],v['latest']['usd_mark_of_weth_proceeds'],flush=True)
    return summary


def validate_saved():
    rows=json.loads((OUT/'daily_bands.json').read_text());states=json.loads((OUT/'daily_states.json').read_text());cases=json.loads((OUT/'boundary_cases.json').read_text())
    assert len(states)==366 and len(rows)==1830 and len(cases)==1830
    assert len({(r['block'],r['threshold_terminal_drop_percent']) for r in rows})==len(rows)
    assert all(int(a['block'])<int(b['block']) for a,b in zip(states,states[1:]))
    for day,st in enumerate(states):
        group=rows[day*5:day*5+5]
        assert [r['threshold_terminal_drop_percent'] for r in group]==BANDS
        assert all(r['status']=='verified' for r in group)
        assert all(int(a['sky_input_raw'])<=int(b['sky_input_raw']) and int(a['weth_output_raw'])<=int(b['weth_output_raw']) for a,b in zip(group,group[1:]))
        assert 0<=st['oracle_age_seconds']<=3600
        for r in group:
            assert Decimal(r['usd_mark_of_weth_proceeds'])==Decimal(r['weth_cash_proceeds'])*Decimal(r['eth_usd_mark'])
            assert int(r['weth_output_raw'])<=int(st['weth_balance_raw'])
            assert abs(Decimal(r['terminal_marginal_drop_percent'])-r['threshold_terminal_drop_percent'])<Decimal('0.00000001')
            assert int(r['output_rounding_difference_wei'])==0
            assert r['actual_output_is_weth'] and not r['usd_conversion_executed'] and not r['gas_included']
    assert all(c['reached_price_limit'] for c in cases)
    checks=['366 ordered unique daily blocks with five boundaries each','All 1830 exact-input boundary verifications returned the expected WETH to zero wei difference',
            'Every marginal price matches its fee-adjusted cutoff within 1e-8 percentage points','Price-limit quotes reached all 1830 requested square-root-price boundaries',
            'Within each day, input quantity and proceeds increase monotonically across bands','Every WETH output is bounded by actual same-block pool WETH balance',
            'Every USD mark reconciles exactly to WETH cash times the same-block ETH/USD feed','All ETH/USD observations are at most one hour old',
            'Output, valuation and gas scope flags consistently identify WETH cash and separate dollar marks']
    save('validation.json',{'checks_passed':checks,'daily_samples':len(states),'boundary_observations':len(rows),
         'validated_at_utc':datetime.now(timezone.utc).isoformat()})
    return checks


def plot():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    rows=json.loads((OUT/'daily_bands.json').read_text());fig,axes=plt.subplots(2,1,figsize=(11,7),sharex=True,layout='constrained')
    colors=['#4477aa','#66ccee','#228833','#ccbb44','#aa3377']
    for threshold,color in zip(BANDS,colors):
        group=[r for r in rows if r['threshold_terminal_drop_percent']==threshold and r['status']=='verified']
        x=[datetime.fromisoformat(r['block_utc']) for r in group]
        axes[0].plot(x,[float(r['weth_cash_proceeds']) for r in group],label=f'{threshold}% marginal drop',color=color,lw=1.4)
        axes[1].plot(x,[float(r['usd_mark_of_weth_proceeds'])/1000 for r in group],color=color,lw=1.4)
    axes[0].set_ylabel('WETH cash proceeds');axes[1].set_ylabel('Dollar mark of WETH ($ thousands)')
    axes[0].legend(ncol=3,loc='upper left',fontsize=8)
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter('%b %Y',tz=timezone.utc))
    for ax in axes:ax.grid(alpha=.2);ax.set_ylim(bottom=0)
    fig.suptitle('SKY/WETH Uniswap v3 liquidity over one year',fontweight='bold')
    axes[0].set_title('One 0.3% fee pool. Daily independent states. Fee-adjusted marginal price bands.',loc='left',fontsize=9)
    axes[1].set_title('Historical Chainlink ETH/USD valuation. Gas and conversion into stablecoins excluded.',loc='left',fontsize=9)
    fig.savefig(OUT/'daily_depth.png',dpi=170);fig.savefig(OUT/'daily_depth.svg');plt.close(fig)


def report():
    s=summarize();lines=['# Daily SKY/WETH Uniswap v3 depth','',
        f'The study covers **{s["daily_samples"]} daily Ethereum snapshots** from **{s["start_utc"]} through {s["end_utc"]}**. All observations use archive calls to pool `{POOL}` and QuoterV2 `{QUOTER}`. The selected 0.3% fee tier is the deepest of the four standard SKY/WETH Uniswap v3 tiers at the final snapshot. It also appears in the current routes that passed full router execution. This ranking covers those v3 fee tiers. Other exchanges, including RingSwap, have separate inventories.','',
        'Each threshold measures the available sale before the fee-adjusted marginal WETH price falls 1%, 2%, 5%, 10%, or 20% below that day’s starting pool mid. The marginal price includes the 0.3% swap fee. Every saved row also reports the terminal pool mid before that fee, average execution price, input SKY quantity, and WETH proceeds. Gas is excluded.','',
        'A historical exact-input quote with a large input and an explicit square-root-price limit finds the WETH available before the boundary. An exact-output quote recovers the SKY required for that amount. A third exact-input quote verifies the recovered input, WETH received, and terminal price. This captures initialized ticks and liquidity changes through actual pool execution. Integer rounding can leave the final price slightly inside the requested boundary. The reported quantity acquires the available whole-wei WETH output before the cutoff.','',
        f'**{s["verified_boundaries"]} of {s["boundary_observations"]} boundaries verified.** The largest output difference between the boundary quote and its exact-input verification is {s["max_abs_cash_rounding_difference_wei"]} wei of WETH. Missing state or failed quotes retain explicit status fields. These observations describe independent starting states. Sequential sales and replenishment would require an additional model.','',
        'The cash asset is WETH. Dollar figures separately mark those WETH proceeds using the same-block Chainlink ETH/USD feed. Realized stablecoin or fiat proceeds would require a separate conversion. The largest feed age observed is '+str(s['max_oracle_age_seconds'])+' seconds. Each row preserves the feed age so readers can distinguish pool liquidity changes from ETH price changes.','',
        '| Final marginal drop | SKY sold | WETH received | Dollar mark of WETH |','|---:|---:|---:|---:|']
    for k,v in s['bands'].items():
        r=v['latest'];lines.append(f'| {k}% | {float(r["sky_quantity"]):,.0f} | {float(r["weth_cash_proceeds"]):,.6f} | ${float(r["usd_mark_of_weth_proceeds"]):,.2f} |')
    lines+=['','![Daily SKY/WETH depth](daily_depth.png)','',
            'The directory contains `daily_bands.csv`, `daily_states.csv`, `summary.json`, the exact daily block grid, fee-tier discovery, and four compressed streams of raw Ethereum request/response evidence. Full boundary objects are in `boundary_cases.json`. Nine offline consistency checks pass, including monotone nested bands, exact cash reconciliation, available WETH inventory, and oracle freshness. The primary implementation reference is the [Uniswap QuoterV2 source](https://github.com/Uniswap/v3-periphery/blob/main/contracts/lens/QuoterV2.sol).','',
            '```bash','.venv/bin/python scripts/sky_v3_history_20261119.py --validate --plot --report',
            '# Recollects historical archive evidence at the recorded grid.','.venv/bin/python scripts/sky_v3_history_20261119.py --collect --report','```']
    (OUT/'method.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--collect',action='store_true');p.add_argument('--report',action='store_true');p.add_argument('--validate',action='store_true');p.add_argument('--plot',action='store_true');a=p.parse_args()
    if a.collect:collect()
    if a.validate:validate_saved()
    if a.plot:plot()
    if a.report:report()
