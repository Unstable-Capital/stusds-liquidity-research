"""Read-only stUSDS -> USDC quote ladder, with sizes in actual stUSDS shares."""
import argparse
import concurrent.futures
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts import router_execution_audit as execution

getcontext().prec = 60
D = Decimal
STUSDS = execution.STUSDS
USDC = execution.USDC
POOL = '0x2c7c98a3b1582d83c43987202aeff638312478ae'
SIZES = [10000, 50000, 100000, 150000, 175000, 200000, 250000, 500000, 1000000, 2000000]


def utc():
    return datetime.now(timezone.utc).isoformat()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n')


def quote(out, provider, shares):
    path = out/'quotes'/f'{provider}_sell_{shares}_shares.json'
    if path.exists():
        return json.loads(path.read_text())
    amount = str(shares*10**18)
    if provider == 'kyberswap':
        url = 'https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'
        params = {'tokenIn':STUSDS,'tokenOut':USDC,'amountIn':amount}
    else:
        url = 'https://api.paraswap.io/prices'
        params = {'srcToken':STUSDS,'destToken':USDC,'srcDecimals':18,'destDecimals':6,
                  'amount':amount,'side':'SELL','network':1,'version':'6.2',
                  'userAddress':execution.PARA_WALLET,'txOrigin':execution.PARA_ORIGIN}
    obj = dict(provider=provider, shares=shares, input_raw=amount,
               input_token=STUSDS, output_token=USDC, url=url, params=params,
               requested_at_utc=utc())
    response = requests.get(url, params=params, timeout=40)
    obj.update(http_status=response.status_code,received_at_utc=utc(),
               response=response.json(), response_headers=dict(response.headers))
    save(path,obj)
    return obj


def summary(out):
    nav = D(json.loads((out/'snapshot.json').read_text())['nav_raw'])/10**18
    rows=[]
    for path in sorted((out/'quotes').glob('*.json')):
        q=json.loads(path.read_text()); kyber=q['provider']=='kyberswap'
        body=q['response']; route=body.get('data',{}).get('routeSummary',{}) if kyber else body.get('priceRoute',{})
        gross=route.get('amountOut' if kyber else 'destAmount')
        net=route.get('amountOut') if kyber else route.get('destAmountAfterFee',gross)
        ok=q['http_status']==200 and net is not None and (body.get('code')==0 if kyber else not body.get('error'))
        amount=D(net)/10**6 if net is not None else None
        price=amount/q['shares'] if amount is not None else None
        rows.append(dict(provider=q['provider'],stusds_input=q['shares'],input_raw=q['input_raw'],
                         nav_notional_usds=str(nav*q['shares']),quote_output_raw=net,
                         quoted_usdc=None if amount is None else str(amount),
                         price_usdc_per_stusds=None if price is None else str(price),
                         discount_to_nav_pct=None if price is None else str((1-price/nav)*100),
                         accepted=ok,http_status=q['http_status'],error=body.get('error'),
                         received_at_utc=q['received_at_utc'],raw_path=str(path.relative_to(ROOT))))
    with (out/'sell_quotes.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    save(out/'sell_quotes.json',rows)
    return rows


def render(out):
    rows=summary(out); snap=json.loads((out/'snapshot.json').read_text())
    figdir=ROOT/'figures'/out.name;figdir.mkdir(parents=True,exist_ok=True)
    fig,ax=plt.subplots(figsize=(10,5.4))
    for provider,label,color in [('kyberswap','KyberSwap','#166c9c'),('velora','ParaSwap / Velora','#d26820')]:
        data=sorted([r for r in rows if r['provider']==provider and r['accepted']],key=lambda r:r['stusds_input'])
        ax.plot([r['stusds_input'] for r in data],[float(r['price_usdc_per_stusds']) for r in data],
                'o-',label=label,color=color)
    nav=D(snap['nav_raw'])/10**18
    ax.axhline(float(nav),ls=':',color='#555555',label=f'NAV {nav:.6f} USDS/stUSDS')
    ax.set_xscale('log');ax.set_xlabel('Actual stUSDS shares sold');ax.set_ylabel('Average USDC received per stUSDS')
    ax.set_title('Ethereum stUSDS → USDC: sale price versus size')
    ax.legend();ax.grid(alpha=.2)
    fig.text(.5,.01,'Quoted output after route fees, before gas. Rejected ParaSwap responses omitted. '
             'Line segments guide the eye.',ha='center',fontsize=9)
    fig.tight_layout(rect=(0,.045,1,1))
    for ext in ['png','svg']:fig.savefig(figdir/f'sell_price.{ext}',dpi=170,bbox_inches='tight')
    plt.close(fig)
    pairs={(r['provider'],r['stusds_input']):r for r in rows}
    lines=['| Actual stUSDS sold | NAV value, USDS | Kyber USDC received | ParaSwap USDC received | Kyber extra output |',
           '|---:|---:|---:|---:|---:|']
    for shares in SIZES:
        k,v=[pairs[(p,shares)] for p in ['kyberswap','velora']]
        values=[]
        for r in [k,v]:
            value='Unavailable' if r['quoted_usdc'] is None else f"{D(r['quoted_usdc']):,.2f}"
            if not r['accepted']:value+=' **rejected diagnostic**'
            values.append(value)
        gap=f"{(D(k['quoted_usdc'])/D(v['quoted_usdc'])-1)*100:.4f}%" if k['accepted'] and v['accepted'] else '—'
        lines.append(f"| {shares:,} | {D(k['nav_notional_usds']):,.2f} | {values[0]} | {values[1]} | {gap} |")
    nav_lines=['| Actual stUSDS sold | Sky NAV value, USDS | Kyber USDC received | Kyber USDC/stUSDS | Below NAV | Shortfall versus NAV, at stablecoin parity |',
               '|---:|---:|---:|---:|---:|---:|']
    nav_rows=[]
    for shares in SIZES:
        k=pairs[('kyberswap',shares)]
        if k['quoted_usdc'] is None:continue
        value=D(k['nav_notional_usds']);cash=D(k['quoted_usdc']);discount=(1-cash/value)*100
        nav_rows.append(dict(stusds_input=shares,nav_value_usds=str(value),kyber_quote_usdc=str(cash),
                             kyber_price_usdc_per_stusds=str(cash/shares),discount_to_nav_pct=str(discount),
                             nav_shortfall_usds_assuming_stablecoin_parity=str(value-cash),accepted=k['accepted']))
        nav_lines.append(f"| {shares:,} | {value:,.2f} | {cash:,.2f} | {cash/shares:.6f} | {discount:.4f}% | {value-cash:,.2f} |")
    save(out/'kyber_nav_comparison.json',nav_rows)
    with (out/'kyber_nav_comparison.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(nav_rows[0]));writer.writeheader();writer.writerows(nav_rows)
    exe=[]
    for path in sorted((out/'execution').glob('*_simulation.json')):
        obj=json.loads(path.read_text());meta=obj['metadata'];decoded=obj.get('decoded')
        exe.append(dict(provider=meta['provider'],shares=str(D(meta['amount'])/10**18),block=obj['block'],
                        timestamp=obj['timestamp'],success=bool(decoded and decoded['router_success']),
                        actual_usdc=None if not decoded else str(D(decoded['output_received'])/10**6),
                        quote_difference_bps=None if not decoded else decoded['output_vs_quote_bps'],
                        artifact=str(path.relative_to(ROOT))))
    save(out/'execution_summary.json',exe)
    exelines=['| Actual stUSDS sold | Router | Block | Actual USDC received | Result |', '|---:|---|---:|---:|---|']
    for r in sorted(exe,key=lambda r:(D(r['shares']),r['provider'])):
        exelines.append(f"| {D(r['shares']):,.0f} | {r['provider']} | {r['block']:,} | "
                        f"{D(r['actual_usdc']):,.6f} | {'Passed' if r['success'] else 'Failed'} |")
    first=min(r['received_at_utc'] for r in rows);last=max(r['received_at_utc'] for r in rows)
    relative=str(out.relative_to(ROOT))
    key_k,key_v=[pairs[(p,175000)] for p in ['kyberswap','velora']]
    key_gap=(D(key_k['quoted_usdc'])/D(key_v['quoted_usdc'])-1)*100
    quote175=json.loads((ROOT/key_k['raw_path']).read_text())['response']['data']['routeSummary']
    initial=[h for leg in quote175['route'] for h in leg if h['tokenIn'].lower()==STUSDS]
    assert sum(int(h['swapAmount']) for h in initial)==175000*10**18
    route_lines=['| Initial exit source | stUSDS sold | Immediate output token |', '|---|---:|---|']
    for hop in initial:
        route_lines.append(f"| {hop['exchange']} | {D(hop['swapAmount'])/10**18:,.6f} | `{hop['tokenOut']}` |")
    largest_error=max(abs(r['quote_difference_bps']) for r in exe if r['success'])
    verified175={r['provider']:r for r in exe if D(r['shares'])==175000 and r['success']}
    assert set(verified175)=={'KyberSwap','ParaSwap'}
    verified_block=verified175['KyberSwap']['block']
    assert verified_block==verified175['ParaSwap']['block']
    verified_time=datetime.fromtimestamp(verified175['KyberSwap']['timestamp'],timezone.utc).isoformat()
    report=f'''# Ethereum stUSDS → USDC: current sell quotes

**Direction: sell stUSDS and receive USDC.** All trade sizes below are **actual stUSDS shares**, not dollar values or amounts of USDC being invested.

Quote receipts: **{first}–{last}**. On-chain anchor: block **{snap['block']:,}**, **{snap['utc']}**. NAV: **{nav:.18f} USDS per stUSDS**. The USDS NAV column assumes stablecoin parity for a dollar interpretation; quoted USDC quantities are literal token outputs.

**The sell-side gap is reproduced:** at **175,000 stUSDS**, Kyber quotes **{D(key_k['quoted_usdc']):,.2f} USDC** versus **{D(key_v['quoted_usdc']):,.2f} USDC** through ParaSwap, **{key_gap:.4f}% more USDC**. Both built routes successfully execute against the same Ethereum state. The tested difference reflects additional executable bids in Kyber's route; there is no evidence of a material overstatement of its final USDC output in these simulations.

At this size, average sale prices are **{D(key_k['price_usdc_per_stusds']):.6f} USDC/stUSDS on Kyber** and **{D(key_v['price_usdc_per_stusds']):.6f} on ParaSwap**. These are respectively **{D(key_k['discount_to_nav_pct']):.4f}%** and **{D(key_v['discount_to_nav_pct']):.4f}% below NAV**, assuming stablecoin parity. A better sale quote is still below the vault's accounting value.

## Sale-size comparison

{chr(10).join(lines)}

Outputs include the fees charged in the quoted route and exclude Ethereum gas. **Rejected diagnostic** means the response carries an excessive-price-impact error, even if its body includes a numerical route. Such a response is not an accepted offer. The gap is calculated only for pairs accepted by both APIs.

![stUSDS sale prices by size](../figures/{out.name}/sell_price.png)

## Kyber's sale quote versus Sky NAV / nominal redemption value

The benchmark is **{nav:.18f} USDS per stUSDS**, from the stUSDS vault at the stated block. Assuming the observed USDS/USDC PSM parity, the haircut is `1 − quoted USDC / (stUSDS shares × NAV)`. It includes route fees and execution price impact, but excludes gas. This is different from Kyber's percentage advantage over ParaSwap.

{chr(10).join(nav_lines)}

For **175,000 stUSDS**, nominal Sky NAV is **{D(pairs[('kyberswap',175000)]['nav_notional_usds']):,.2f} USDS**, while Kyber quotes **{D(pairs[('kyberswap',175000)]['quoted_usdc']):,.2f} USDC**: **{D(pairs[('kyberswap',175000)]['discount_to_nav_pct']):.4f}% below NAV**. The better router quote does not remove the discount to Sky's accounting value. NAV is denominated in USDS, not dollars; a stablecoin depeg would change the dollar comparison.

**Nominal redemption value is not available cash.** The funded holder's primary withdrawal capacity is zero at this snapshot. `previewRedeem` or `convertToAssets` reports the conversion value but does not override `maxWithdraw`/`maxRedeem`. [Machine-readable NAV comparison](../{relative}/kyber_nav_comparison.csv).

## Why Kyber can return more USDC

In the captured routes, ParaSwap primarily sells through the main stUSDS/USDS Curve pool and converts USDS to USDC through the PSM. Kyber adds signed limit-order liquidity, including direct USDC orders and orders into scrvUSD that subsequently convert through other contracts/pools. These additional bids reduce the amount that must be sold into Curve's limited USDS inventory.

The 175,000-share Kyber sale begins with the following exact allocation (USDS is the first output, scrvUSD the second, USDC the third):

{chr(10).join(route_lines)}

The scrvUSD vault redemption in a route is a conversion of a different intermediate token. It is not direct redemption of stUSDS. At this snapshot, `stUSDS.maxWithdraw(main Curve pool)` is **{D(snap['stusds_max_withdraw_raw'])/10**18:,.6f} USDS**, despite that address holding stUSDS. The main Curve pool has **{D(snap['curve_usds_balance_raw'])/10**18:,.2f} USDS** in its internal stablecoin balance.

The prior paired audit found that ParaSwap's anonymous partner fee is **0.01%, or 1bp**; that is much smaller than the large sell-output differences. The present full-router simulations below test whether fresh Kyber routes actually deliver their higher quoted USDC amounts.

## What the limit orders are, and whether this is RFQ

A maker commits to an exchange rate and maximum amount by signing an order. Kyber keeps the order in an off-chain order book; a taker can fill it through a smart contract. The maker's assets remain in the maker wallet until settlement, so an advertised order is conditional on sufficient balance, approval and order validity. [Kyber's off-chain relay and on-chain settlement documentation](https://docs.kyberswap.com/developer-guide/start-here/foundational-solutions/off-chain-relay.md).

The captured route calls the liquidity source **`kyberswap-limit-order-v2`**, settling through **DSLOProtocol at `0xcab2FA2eeab7065B45CBcF6E3936dDE2506b4f6C` on Ethereum**. This address matches Kyber's [official deployment list](https://docs.kyberswap.com/developer-guide/limit-order-api/contracts-and-addresses.md). The aggregator combines those order fills with Curve and downstream conversions in one Ethereum transaction. There is no centralized-exchange deposit or withdrawal in this path.

The relevant distinction is how the price is obtained. A standing limit order already specifies its rate and amount; an RFQ system asks a market maker for a quote in response to a trade request. RFQ can also use signed messages and on-chain settlement, so an off-chain signature alone does not distinguish them. The recorded Kyber legs identify existing limit orders, with the same order hashes reused across sizes and quote times. That evidence supports **standing limit-order liquidity**, rather than a newly priced RFQ for each request. [RFQ mechanism described by 0x](https://docs.0x.org/evm/0x-swap-api/introduction).

In the November 19 follow-up, both selected orders were also found in Kyber's public order-book API at **03:10 UTC**, with exactly the same order hashes and no restriction to a named taker. The direct-USDC order **50037667** offers **50,000 USDC for 49,000 stUSDS before fees**. The 175,000-share route fills **41,907.129970 stUSDS** of that order for **42,762.377520 USDC gross**, less **128.287133 USDC of order fee**, delivering **42,634.090387 USDC** from that leg. Order **50679834** supplies the scrvUSD leg. Both are from the same maker address, so their liquidity is concentrated in one counterparty's available balances and approvals. [Selected orders, public-book matches and fee calculations](../{relative}/limit_order_explanation/selected_orders.json).

Kyber additionally requires a **short-lived operator co-signature** to authorize a fill. Its API documentation advises obtaining that signature immediately before building the transaction. Thus an order's long maker expiry is not the only freshness constraint. A second signature can expire earlier; this is a relevant possible cause of aged-calldata failure, although the earlier generic revert was not conclusively localized. This execution authorization does not by itself turn the standing price into an RFQ. [Kyber fill flow and co-signature requirement](https://docs.kyberswap.com/developer-guide/limit-order-api/how-to-guides/fill-a-limit-order.md).

The two selected limit-order fills in the 175,000-share quote charge **30 basis points (0.30%) of their gross maker-token output**, already deducted in the quoted hop output. This is a liquidity-source fee, separate from the aggregator's empty `extraFee` field and from ParaSwap's 1bp partner fee. It should not be charged again when using the final received-USDC figures. [Kyber limit-order fees](https://docs.kyberswap.com/developer-guide/limit-order-api/fee-structure.md).

## Full-router execution checks

{chr(10).join(exelines)}

All rows above call actual deployed routers using their built calldata at the stated Ethereum block. Only a synthetic wallet's input-token balance and helper code are overridden. Pool balances, vault limits, maker balances and maker approvals are unchanged. Successful calls must consume the complete input and deliver the reported final USDC balance. Build slippage tolerance is 100bp for this validation; it is not an extra fee or a trading recommendation. These are independent read-only simulations, not submitted trades or a reservation of order liquidity.

The largest absolute difference between quoted and simulated actual output among these {len(exe)} calls is **{largest_error:.6f} basis points**. The fresh 175,000-share executions deliver **{D(verified175['KyberSwap']['actual_usdc']):,.6f} USDC through Kyber** and **{D(verified175['ParaSwap']['actual_usdc']):,.6f} through ParaSwap** at block **{verified_block:,}, {verified_time}**. This checks the final USDC token balance, including the non-Curve order/conversion legs, rather than trusting a USD display estimate.

Earlier saved Kyber sell calldata stopped executing as the chain advanced, while refreshed quotes and rebuilt calldata succeeded. The nested cause was not established. Consequently, a higher displayed quote should be treated as usable only after a fresh quote, build and simulation; a stored successful simulation is evidence for its recorded block.

[Raw quotes and exact input/output CSV](../{relative}/sell_quotes.csv) · [All simulation results](../{relative}/execution_summary.json) · [Snapshot](../{relative}/snapshot.json) · [Full earlier router audit and route diagnostics](router_quote_audit_2026-11-19.md) · [Execution methodology](router_execution_audit.md)

[Ten-size on-chain redemption-preview checks](../{relative}/limit_order_explanation/redemption_checks.json) · [Limit-order and NAV validation](../{relative}/limit_order_explanation/validation.json) · [Official-documentation provenance](../{relative}/limit_order_explanation/source_manifest.json)

Reproduce the saved report with `.venv/bin/python scripts/stusds_sell_refresh.py --out {relative} --render-only`. Original quotes and simulation requests/responses are retained beside the CSV. This refresh does not alter the one-year historical study.
'''
    (ROOT/'reports/stusds_to_usdc_2026-11-19.md').write_text(report)
    print(json.dumps({'data_directory':relative,'quotes':len(rows),'simulations':exe},indent=2),flush=True)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--render-only',action='store_true');args=parser.parse_args()
    out=args.out if args.out.is_absolute() else ROOT/args.out
    out.mkdir(parents=True,exist_ok=True)
    if args.render_only:
        render(out);return
    rpc=ResearchRpc();assert rpc.verify_chain()==1
    anchor=out/'snapshot.json'
    if not anchor.exists():
        block=rpc.head();header=rpc.req('eth_getBlockByNumber',[hex(block),False])
        nav=rpc.call(STUSDS,'convertToAssets(uint256)',[10**18],block=block)
        cap=rpc.call(STUSDS,'maxWithdraw(address)',[POOL],block=block)
        balance=rpc.call(POOL,'balances(uint256)',[0],block=block)
        save(anchor,dict(chain_id=1,block=block,hash=header['hash'],nav_raw=str(nav),
                         utc=datetime.fromtimestamp(int(header['timestamp'],16),timezone.utc).isoformat(),
                         stusds_max_withdraw_raw=str(cap),curve_usds_balance_raw=str(balance),
                         finality='latest_unfinalized'))
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for size in SIZES:
            observations=list(pool.map(lambda provider:quote(out,provider,size),['kyberswap','velora']))
            print('Collected',size,'stUSDS shares',[(q['provider'],q['http_status']) for q in observations],flush=True)
    rows=summary(out)
    execution.OUT=out/'execution'
    built=[]
    for row in rows:
        if row['stusds_input'] not in [10000,100000,150000,175000,1000000] or not row['accepted']:continue
        path=ROOT/row['raw_path'];raw=json.loads(path.read_text())
        label=f"{row['provider']}_sell_{row['stusds_input']}_shares"
        provider='KyberSwap' if row['provider']=='kyberswap' else 'ParaSwap'
        artifact,meta=execution.build(provider,raw['response'],label)
        if meta:
            meta.update(source_quote={'path':str(path.relative_to(ROOT)),
                                     'sha256':hashlib.sha256(path.read_bytes()).hexdigest()},
                        quote_http_status=raw['http_status'],diagnostic_rejected_quote=False)
            save(execution.OUT/(label+'_transaction.json'),meta)
            built.append((label,meta))
    block=rpc.head()
    for label,meta in built:
        result=execution.simulate(meta,label,block)
        if result.get('decoded') and result['decoded']['router_success']:
            assert result['decoded']['input_consumed']==meta['amount']
    render(out)


if __name__=='__main__':main()
