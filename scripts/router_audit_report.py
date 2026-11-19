"""Render the dated router audit from preserved quotes and contract evidence.

No networking or transactions. API acceptance and EVM execution are kept separate.
"""
import csv
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/live/router-audit-2026-11-19'
FIG = ROOT / 'figures/router-audit-2026-11-19'
REPORT = ROOT / 'reports/router_quote_audit_2026-11-19.md'
D = Decimal


def read_csv(name):
    return list(csv.DictReader((DATA / name).open()))


def read_json(name):
    return json.loads((DATA / name).read_text())


def fmt(value, places=2):
    return f'{D(str(value)):,.{places}f}'


def accepted(row):
    return row['api_success'] == 'True'


def save(fig, stem):
    fig.savefig(FIG / f'{stem}.png', dpi=175, bbox_inches='tight')
    fig.savefig(FIG / f'{stem}.svg', bbox_inches='tight')
    plt.close(fig)


def plots(rows, comparisons, nav, optimum):
    FIG.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({'font.size': 10, 'axes.spines.top': False,
                         'axes.spines.right': False, 'figure.facecolor': 'white'})
    colors = {'kyberswap': '#166c9c', 'velora': '#d26820'}
    names = {'kyberswap': 'KyberSwap', 'velora': 'ParaSwap / Velora'}
    money = FuncFormatter(lambda v, pos: f'${v/1e6:g}m' if v >= 1e6 else f'${v/1000:g}k')
    direct = read_csv('baseline/direct_quotes.csv')
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    for side, ax in zip(['buy', 'sell'], axes):
        for provider in colors:
            data = sorted([r for r in rows if r['side'] == side and
                           r['provider'] == provider and accepted(r)],
                          key=lambda r: float(r['size_nav_equivalent_usds']))
            ax.plot([float(r['size_nav_equivalent_usds']) for r in data],
                    [float(r['price_usdc_per_stusds_after_fee']) for r in data],
                    'o-', label=names[provider], color=colors[provider], markersize=4)
        ax.plot([float(r['stable_notional']) for r in direct],
                [float(r[f'curve_{side}_price_usds']) for r in direct],
                '--', color='#999999', label='Main Curve only (USDS at par)', alpha=.8)
        ax.axhline(nav, color='#444444', linestyle=':', label=f'NAV {nav:.6f}')
        ax.set_xscale('log')
        ax.xaxis.set_major_formatter(money)
        ax.set_ylabel('Average USDC per stUSDS')
        ax.set_xlabel('USDC spent' if side == 'buy' else 'stUSDS input value at fixed NAV')
        ax.set_title('BUY: lower average price is better' if side == 'buy'
                     else 'SELL: higher average price is better')
        ax.grid(alpha=.2)
        ax.legend(fontsize=8, loc='best')
    axes[0].set_ylim(1.045, 1.28)
    axes[0].text(.04, .80, 'Curve-only $5m price exceeds plot range',
                 transform=axes[0].transAxes, fontsize=8, color='#666666')
    axes[1].set_ylim(0, 1.15)
    fig.suptitle('Ethereum stUSDS — API-accepted quotes, 19 Nov 2026 02:41–02:43 UTC')
    fig.text(.5, .01, 'Fees included; gas excluded. Rejected ParaSwap responses are omitted. '
             'Line segments guide the eye; execution is separately tested.', ha='center', fontsize=9)
    fig.tight_layout(rect=(0, .035, 1, .94))
    save(fig, 'average_execution_price')

    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    for side, ax in zip(['buy', 'sell'], axes):
        pairs = sorted([r for r in comparisons if r['side'] == side and
                        r['both_api_success'] == 'True'],
                       key=lambda r: float(r['size_nav_equivalent_usds']))
        x = [float(r['size_nav_equivalent_usds']) for r in pairs]
        y = [float(r['kyber_extra_output_percent_after_fees']) for r in pairs]
        ax.plot(x, y, 'o-', color='#166c9c')
        ax.axhline(10, color='#999999', linestyle=':')
        ax.xaxis.set_major_formatter(money)
        ax.set_ylabel('Kyber extra output versus ParaSwap (%)')
        ax.set_xlabel('USDC spent' if side == 'buy' else 'stUSDS input value at fixed NAV')
        ax.set_title('Buy: extra stUSDS' if side == 'buy' else 'Sell: extra USDC')
        ax.grid(alpha=.2)
        target = 2100000 if side == 'buy' else 200000
        row = next(r for r in pairs if int(r['size_nav_equivalent_usds']) == target)
        gap = float(row['kyber_extra_output_percent_after_fees'])
        ax.annotate(f'{gap:.2f}% at ${target:,.0f}', (target, gap), xytext=(-115, 17),
                    textcoords='offset points', arrowprops={'arrowstyle': '-', 'color': '#444444'})
    fig.suptitle('The router gap grows with trade size — it is not a fixed fee')
    fig.text(.5, .01, 'Only equal-input pairs accepted by both APIs. '
             'Router output advantage is different from a discount to NAV.', ha='center', fontsize=9)
    fig.tight_layout(rect=(0, .04, 1, .94))
    save(fig, 'router_output_gap')

    dense = sorted(read_csv('baseline/curve_dense_nov19.csv'), key=lambda r: float(r['input_usds']))
    dense = [r for r in dense if float(r['input_usds']) <= 1500000]
    fig, ax = plt.subplots(figsize=(10.5, 5))
    ax.plot([float(r['input_usds']) for r in dense],
            [float(r['nav_uplift_usds']) for r in dense], color='#166c9c', label='Curve purchase only')
    size, uplift = optimum['optimal_curve_input_usds'], optimum['max_nav_uplift_usds']
    ax.plot([size, 1500000], [uplift, uplift], '--', color='#d26820',
            label='Optimal Curve allocation + remainder minted at NAV')
    ax.scatter([size], [uplift], color='#166c9c', zorder=4)
    ax.annotate(f'About ${uplift:,.2f} NAV uplift\non ${size:,.0f} Curve input',
                (size, uplift), xytext=(25, -53), textcoords='offset points',
                arrowprops={'arrowstyle': '-', 'color': '#444444'})
    ax.xaxis.set_major_formatter(money)
    ax.set_xlabel('Total USDS purchase input (USDC conversion at zero-fee PSM par)')
    ax.set_ylabel('Output valued at NAV minus input (USDS)')
    ax.set_title('Discount dollars are limited; buying more mainly mints at NAV')
    ax.set_ylim(0, uplift * 1.16)
    ax.grid(alpha=.2)
    ax.legend(loc='lower right', fontsize=9)
    fig.text(.5, .01, 'Fixed block 26,446,197. Pool fees included; gas, financing and exit costs excluded. '
             'Primary redemption capacity is zero.', ha='center', fontsize=9)
    fig.tight_layout(rect=(0, .045, 1, 1))
    save(fig, 'discount_capacity')


def quote_table(comparisons, side):
    title = 'USDC purchase input' if side == 'buy' else 'stUSDS sold, at NAV in USDS'
    unit = 'stUSDS received' if side == 'buy' else 'USDC received'
    lines = [f'| {title} | Kyber {unit} | ParaSwap {unit} | Kyber extra output |',
             '|---:|---:|---:|---:|']
    for r in sorted([r for r in comparisons if r['side'] == side],
                    key=lambda r: int(r['size_nav_equivalent_usds'])):
        valid = r['both_api_success'] == 'True'
        para = fmt(r['velora_output_after_fee_units'])
        if not valid:
            para += ' **rejected**'
        gap = fmt(r['kyber_extra_output_percent_after_fees'], 4) + '%' if valid else '—'
        lines.append(f"| {fmt(r['size_nav_equivalent_usds'], 0)} | "
                     f"{fmt(r['kyber_output_after_fee_units'])} | {para} | {gap} |")
    return '\n'.join(lines)


def execution_table():
    selections = [('Buy 10k USDC', 'kyberswap_buy_10000_canonical_latest',
                   'velora_buy_10000_canonical_latest', 18),
                  ('Buy 100k USDC', 'kyberswap_buy_100000_canonical_latest',
                   'velora_buy_100000_canonical_latest', 18),
                  ('Buy 1m USDC', 'kyber_buy_1000000_latest',
                   'velora_buy_1000000_canonical_latest', 18),
                  ('Buy 2.1m USDC', 'kyberswap_buy_2100000_canonical_final_b26446231',
                   'velora_buy_2100000_canonical_final_b26446231', 18),
                  ('Buy 2.2m USDC', 'kyberswap_buy_2200000_canonical_final_b26446231',
                   'velora_buy_2200000_canonical_final_b26446231', 18),
                  ('Sell 100k NAV, refreshed', 'kyber_sell_100000_fresh_final_b26446231',
                   'paraswap_sell_100000_valid_sender_final_b26446231', 6),
                  ('Sell 175k NAV', 'kyberswap_sell_175000_canonical_final_b26446231',
                   'velora_sell_175000_canonical_final_b26446231', 6),
                  ('Sell 200k NAV', 'kyberswap_sell_200000_canonical_final_b26446231',
                   'velora_sell_200000_canonical_final_b26446231', 6)]
    lines = ['| Full router call | Block | Kyber actual output | ParaSwap actual output | Result |',
             '|---|---:|---:|---:|---|']
    for name, kname, vname, decimals in selections:
        k = read_json(f'execution/{kname}_simulation.json')
        v = read_json(f'execution/{vname}_simulation.json')
        assert k['block'] == v['block']
        assert k['metadata']['amount'] == v['metadata']['amount']
        assert all(x['decoded']['router_success'] and x['decoded']['input_consumed'] ==
                   x['metadata']['amount'] for x in [k, v])
        unit = ' stUSDS' if decimals == 18 else ' USDC'
        links = [f"[{fmt(D(x['decoded']['output_received']) / D(10 ** decimals), 6)}{unit}]"
                 f"(../data/live/router-audit-2026-11-19/execution/{n}_simulation.json)"
                 for x, n in [(k, kname), (v, vname)]]
        lines.append(f"| {name} | {k['block']:,} | {links[0]} | {links[1]} | Both passed |")
    return '\n'.join(lines)


def main():
    rows = read_csv('quote_ladder.csv')
    comparisons = read_csv('quote_comparisons.csv')
    controls = read_json('baseline/controls.json')
    optimum = read_json('baseline/curve_optimum_nov19.json')
    nav = controls['nav_usds_per_stusds']
    plots(rows, comparisons, nav, optimum)
    first, last = min(r['received_at_utc'] for r in rows), max(r['received_at_utc'] for r in rows)
    text = f'''# Ethereum stUSDS: KyberSwap versus ParaSwap execution audit

**19 November 2026.** Live quote collection: **{first[11:19]}–{last[11:19]} UTC**. Contract normalization: Ethereum mainnet block **26,446,197**, **02:39:59 UTC**, initially unfinalized. Complete-router checks additionally use block **26,446,226, 02:45:47 UTC**, and final paired comparisons use block **26,446,231, 02:46:47 UTC**. These observations supersede the November 16 live price check; the annual study retains its own historical cutoff.

## Finding

**The roughly 10% quote gap is reproducible and largely reflects different route selection, not a fictitious Kyber stUSDS price.** A **2.1m USDC buy** returns **9.4395% more stUSDS through Kyber** in the API comparison. Both routers' complete calldata successfully executed in read-only Ethereum simulations with identical input amounts. On the sell side, Kyber offers **12.2493% more USDC for 200k of stUSDS at NAV**, also confirmed by complete-router simulation.

**A 9.44% router advantage is not a 9.44% discount to NAV.** For the 2.1m buy, Kyber's quoted cost is **1.085027 USDC/stUSDS**, about **0.1492% below NAV**. ParaSwap's cost is **1.187448**, about **9.2762% above NAV**. Kyber uses the discounted portion of Curve liquidity, then mints the remainder at NAV. ParaSwap sends the entire purchase through the same Curve pool and incurs severe price impact.

There is a separate route-freshness issue: old Kyber 100k and 1m sell calldata passed initially and reverted at later blocks. **Fetching and building new quotes restored successful execution at nearly identical economics.** Therefore the evidence supports Kyber's additional liquidity at the sampled state, but a saved API quote alone is insufficient evidence of current executability. The precise nested reason for those old-call failures is not established; it is not evidence that the stUSDS NAV or the Curve price was wrong.

## Same tokens, amounts and units

This audit uses **stUSDS only**, [Ethereum contract 0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9](https://etherscan.io/address/0x99CD4Ec3f88A45940936F469E4bB72A2A701EEB9), with USDC as the purchase/settlement asset. There is no substitution of sUSDS, USDT or similarly named tokens. Where another vault token appears inside a route, it is identified as an intermediate asset.

- A buy uses the same integer USDC input for both routers; USDC has 6 decimals and stUSDS has 18.
- A sell of “200k NAV” means **184,052.128502510029872775 stUSDS**, valued using fixed NAV **{D(controls['nav_raw']) / D(10**18):.18f} USDS/stUSDS**. It does not mean 200,000 shares. One million NAV corresponds to **920,260.642512550149363879 shares**.
- Tables report actual output token quantities **after quoted pool and router/partner fees**, before Ethereum gas. They do not use API dollar-value labels as executable prices.
- “Kyber extra output” is `(Kyber output / ParaSwap output − 1) × 100`. Buy cost is `USDC input / stUSDS output`; sell price is `USDC output / stUSDS input`. NAV comparisons assume USDC/USDS conversion at the observed zero-fee PSM parity.

There are **{len(rows)} preserved API observations across {len(comparisons)} equal-input comparisons**, covering 10k–5m and additional sizes around the reported gap. The public ParaSwap API identifies its current product as Velora; the files use `velora` as the provider key. The two API requests cannot be pinned to the same live block; the contract checks below remove that timing ambiguity for the important examples.

## Purchase ladder: USDC → stUSDS

{quote_table(comparisons, 'buy')}

## Sale ladder: stUSDS → USDC

{quote_table(comparisons, 'sell')}

**Rejected** means ParaSwap returned **HTTP 400 with an excessive-price-impact error**. The number is the diagnostic route contained in that error, not an accepted executable offer. The default builder also rejected the original 1m sell response. A separately fetched quote with an explicitly widened `maxImpact=100` diagnostic setting could be built and executed; that does not retroactively make the default response accepted. No recommendation to disable impact protection is implied.

![Average execution price by trade size](../figures/router-audit-2026-11-19/average_execution_price.png)

![Size-dependent output advantage](../figures/router-audit-2026-11-19/router_output_gap.png)

[All integer inputs, outputs, fees, quote times and statuses](../data/live/router-audit-2026-11-19/quote_ladder.csv) · [Equal-input comparisons](../data/live/router-audit-2026-11-19/quote_comparisons.csv)

## What produces the difference?

### Buying: Kyber includes primary minting

At **2.1m USDC**, both routes first convert USDC to USDS through the Lite PSM. Kyber then allocates:

| Source | USDS allocated | stUSDS quoted output | Share of input |
|---|---:|---:|---:|
| Main Curve stUSDS/USDS pool | 649,131.49 | 600,258.969623 | 30.9110% |
| Direct stUSDS vault deposit, at NAV | 1,450,868.51 | 1,335,175.906699 | 69.0890% |
| Total | 2,100,000.00 | 1,935,434.876322 | 100% |

ParaSwap instead allocates the whole 2.1m to Curve, obtaining **1,768,675.131714 stUSDS before its partner fee** and **1,768,498.264200 after it**. That pool has only about **1.776m stUSDS shares** in inventory at the normalization block. Attempting to purchase almost the entire balance makes its marginal price very expensive. This is a route-selection limitation in the tested API response, not an inaccurate Curve quote. It does not prove that every ParaSwap integration or configuration lacks a mint route.

At **1m USDC**, Kyber sends about **649,136.50 USDS to Curve** and **350,863.50 USDS to minting**: **35.0864% of the purchase input mints new stUSDS**. The resulting router advantage over ParaSwap is still only **0.0333%**, because Curve's adverse price impact accelerates at larger sizes.

Minting is actually available: on-chain `maxDeposit` is **{fmt(controls['stusds_max_deposit_usds'])} USDS**. At the same block `maxWithdraw` and `maxRedeem` are **zero**, checked with a funded synthetic holder and independently with a real large holder. Deposits and withdrawals have different constraints. Zero withdrawal capacity does **not** imply that deposits are disabled.

The PSM has **{fmt(controls['psm_usdc_cash'])} USDC**, zero observed conversion fees and about **{fmt(controls['psm_dai_buffer'])} DAI of conversion buffer**. Those reserves enable the USDC/USDS leg; they do not bypass the stUSDS redemption restriction. [Direct contract controls and pool balances](../data/live/router-audit-2026-11-19/baseline/controls.json)

### Selling: Kyber includes additional limit orders and pools

ParaSwap routes the tested sells principally through stUSDS → USDS on Curve, then the PSM to USDC. The main Curve pool has only **202,011.41 USDS** on its stablecoin side, despite **2.132m USDS of total NAV-marked TVL**. TVL is not an executable stablecoin bid balance.

At 175k NAV, Kyber instead divides the **161,045.612440 stUSDS** input across:

| Initial stUSDS exit | stUSDS allocated | Immediate quoted output |
|---|---:|---:|
| Curve → USDS | 68,258.617756 | 71,001.293221 USDS |
| Kyber limit orders → scrvUSD | 67,051.964271 | 63,174.013918 scrvUSD |
| Kyber limit orders → USDC | 25,735.030413 | 26,181.454408 USDC |

The **scrvUSD** leg subsequently uses its own ERC-4626 redemption into **crvUSD**, plus other pools/conversions, to reach USDC. That is **not a stUSDS redemption**. The route's token addresses and vault `asset()` checks identify these assets; a redemption of a different vault must not be confused with unavailable primary stUSDS liquidity. The 1m sell also includes a small Uniswap v4 allocation.

The additional bids explain why Kyber receives more USDC, but they do not make a large exit close to NAV. The successfully refreshed 1m-NAV sale receives only about **332,752 USDC**, a roughly **66.72% shortfall to NAV**. This is evidence of severe large-sale price impact, even with the better router.

## Actual execution checks and route freshness

The audit builds the routers' unsigned transaction calldata and calls the real router and pool contracts through `eth_call`. A temporary helper wallet receives exactly the input-token balance; ordinary approval and the swap happen only inside that ephemeral call. **Pool inventories, maker balances, allowances owned by makers, vault cash, debt, deposit/withdrawal limits and global token supply are not overridden.** The helper checks input consumed and output actually received, rather than trusting a router's return-value estimate.

The following later-block comparisons use the same block and input quantity for both providers. Buy outputs are shares; sell outputs are USDC:

{execution_table()}

The 2.1m buy at this later block still gives approximately **9.4393% extra stUSDS** through Kyber. The small difference from the API comparison comes from state/time accrual, not a ten-percent oracle error. Curve/ERC-4626 hop validation includes **210 block-specific checks**; the largest absolute API-versus-common-block discrepancy among those checks is below **0.01 basis point**. Complete-router calls additionally test the limit-order and non-Curve legs for the sampled routes.

The original 100k and 1m Kyber sell calldata passed block **26,446,197**, continued to pass through **26,446,214**, and first failed at **26,446,215, 02:43:35 UTC**. The reverted calls spent no input tokens in the simulation. Fresh quotes and fresh builds passed at **26,446,231**, receiving **96,411.798688 USDC** and **332,752.291380 USDC**, respectively. The nested old-call revert is generic; do not infer that an order was filled, expired or cancelled from this alone. It demonstrates the need to refresh **both the quote and calldata** before submitting an actual transaction.

Some Kyber hops advertise old pool-update block numbers. Such a number can describe the last indexed update and is not by itself proof of stale pricing. For the relevant Curve/vault legs, direct contract evaluation agrees with the quoted economics; for sampled full routes, actual router execution is the stronger check.

These are **read-only execution simulations**, not submitted trades or guarantees of future fills. Calls used a disclosed synthetic wallet and **100bp build slippage tolerance for validation**, not a recommended trading tolerance. Subsequent transactions, order validity, recipient-specific conditions, gas requirements and pending competing trades can change execution. Only listed complete calls are execution-verified; API acceptance and individual hop checks do not certify every ladder size.

[Execution method, all successes and failures](router_execution_audit.md) · [Quote/hop collection method](router_quote_audit_method.md) · [Independent fee and unit checks](router_quote_interpretation.md)

## Fees and misleading displayed dollar amounts

The observed default ParaSwap `partnerFee=0.01` is **0.01%, or 1 basis point**, not 1% or 10%. Its `destAmountAfterFee` is 99.99% of gross output, subject to integer rounding. An explicit zero-partner-fee control removes that difference. Kyber's tested responses have no extra partner fee. At 10k, both providers select effectively the same pool route, and this one-basis-point fee accounts for almost all the output gap after accounting for quote-block timing.

The main Curve pool has a **0.10% base fee** and a **5× off-peg multiplier**. In separate 10k controls, actual measured effective fees are about **0.2081% buying** and **0.2136% selling**. The sell control uses **10,000 raw shares**, unlike the NAV-normalized ladder. Fees vary with pool imbalance and trade size. The 50% admin share is paid from the existing pool fee; it is not another 50% charge. Curve's invariant price impact is additional to those fees and is the main reason large trades diverge.

The APIs also use different mark prices for their descriptive dollar fields: small controls imply approximately **$1.05643/stUSDS for Kyber** versus **$1.07745 for ParaSwap**, about a **1.99% difference**, while the on-chain NAV is about **$1.08665 USDS/stUSDS**. These dollar labels are neither guaranteed settlement proceeds nor the vault NAV. Compare raw output amounts and the actual input/output ratio. The different labels cannot explain the reproduced 9.44% raw-token output advantage.

The official [Kyber route/build/execute guide](https://docs.kyberswap.com/developer-guide/aggregator-api/how-to-guides/execute-a-swap-with-the-aggregator-api) separates route discovery, transaction building and execution. This audit retains evidence at all three stages, with the last stage simulated rather than broadcast.

## How much discount value is available now?

The main Curve pool's best measured purchase size is about **{fmt(optimum['optimal_curve_input_usds'])} USDS**, obtaining approximately **{fmt(optimum['max_nav_uplift_usds'])} USDS of total NAV uplift** after pool fees but before gas, funding and eventual exit costs. Its average discount is **{optimum['optimal_average_discount_pct']:.4f}%**. This is the result of a dense numerical search around the best observed region, not a proof of a unique optimum at the individual wei.

About **326,741 USDS** captures 90% of that maximum, **407,629** captures 95%, and **533,442** captures 99%. Additional purchase input can be minted at NAV; it does not create proportional extra discount dollars. The Kyber route around 649k Curve input closely matches this independent contract-quote optimum.

![Discount dollars versus purchase size](../figures/router-audit-2026-11-19/discount_capacity.png)

This is **NAV uplift in an illiquid credit position**, not immediately realizable cash arbitrage: primary redemption capacity is still zero. The current price audit does not refresh financing markets or extend the annual backtest. For leverage, holding-period risk and simulated historic returns, use the separately dated [full decision memo](../REPORT.md), [episode backtest](episode_backtest.md) and [historical execution audit](backtest_execution_scope.md).

## Reproduction and evidence

- [Snapshot and NAV](../data/live/router-audit-2026-11-19/snapshot.json), [raw quote directory](../data/live/router-audit-2026-11-19/quotes/), [direct hop checks](../data/live/router-audit-2026-11-19/onchain_hop_checks.csv), [router simulation directory](../data/live/router-audit-2026-11-19/execution/).
- [Fixed-block Curve sizing](../data/live/router-audit-2026-11-19/baseline/curve_optimum_nov19.json), [direct quotes and mint capacity by size](../data/live/router-audit-2026-11-19/baseline/direct_quotes.csv).
- [Collector](../scripts/router_quote_audit.py), [execution probe](../scripts/router_execution_audit.py), [market baseline](../scripts/router_market_baseline.py), [report/plots renderer](../scripts/router_audit_report.py).
- [Accounting, execution-override and provenance validation](../data/live/router-audit-2026-11-19/report_validation.json), reproducible with `.venv/bin/python scripts/validate_router_audit.py`.
- Run `.venv/bin/python scripts/router_audit_report.py` to regenerate these plots and this report from the saved evidence. API collection is explicit and timestamped; it is not part of rendering.

The raw artifacts include public protocol addresses and route data only. Private RPC credentials, wallet keys, signed user transactions and on-chain approvals are not part of this study.
'''
    REPORT.write_text(text)
    print(REPORT.relative_to(ROOT))


if __name__ == '__main__':
    main()
