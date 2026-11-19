"""Compare independent Kyber buys and sells of identical stUSDS quantities at one block."""
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, getcontext
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts import followup_sizing
from scripts.curve_fee_analysis import FEE_DENOMINATOR, quote as curve_quote
from scripts import router_execution_audit as probe
from scripts.dex_collect import POOL, STUSDS, USDS, WAD

getcontext().prec = 64
MICRO = 10**6
URL = 'https://aggregator-api.kyberswap.com/ethereum/api/v1/routes'


def curve_fees(rpc, output, block, state, rows):
    """Check the standalone Curve path for each matched share amount and budget."""
    specs = [(POOL, 'stored_rates()', [], ['uint256[]']),
             (POOL, 'A_precise()', [], ['uint256']),
             (POOL, 'dynamic_fee(int128,int128)', [0, 1], ['uint256']),
             (POOL, 'dynamic_fee(int128,int128)', [1, 0], ['uint256'])]
    rates, amp, fee_buy, fee_sell = rpc.call_many(specs, block=block)
    assert fee_buy == fee_sell and fee_buy is not None
    data = []
    for row in rows:
        sizes = [('USDS to stUSDS', int(Decimal(row['buy_usdc']) * WAD), 0, 1),
                 ('stUSDS to USDS', int(row['share_raw']), 1, 0)]
        for direction, size, i, j in sizes:
            result = curve_quote(i, j, size, rates, state['balances'], amp, state['fee'], state['offpeg_multiplier'])
            chain_out = rpc.call(POOL, 'get_dy(int128,int128,uint256)', [i, j, size], block=block)
            assert result['output_after_fee'] == chain_out
            data.append(dict(direction=direction, input_wei=str(size), paired_cash_budget=row['buy_usdc'],
                             fee_pct=str(Decimal(result['dynamic_fee_raw']) * 100 / FEE_DENOMINATOR),
                             verified_pool_output_wei=str(chain_out),
                             output_without_fee_wei=str(result['output_before_fee'])))
    probe.save(output / 'curve_fees.json', dict(block=block, pool=POOL, stored_rates=rates, A_precise=amp,
               marginal_fee_percent=str(Decimal(fee_buy) * 100 / FEE_DENOMINATOR), rows=data))


def archive_curve_results(rpc, output, snapshot, rows):
    block = snapshot['block']
    curve_fees(rpc, output, block, snapshot['state'], rows)
    followup_sizing.DEST = output
    meta = dict(block=block, block_hash=snapshot['block_hash'], timestamp=rpc.timestamp(block),
                as_of_utc=snapshot['block_utc'])
    followup_sizing.curve(rpc, meta, 'matched')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New directory for a dated snapshot')
    parser.add_argument('--replay-curve', action='store_true', help='Replay pool fees and sizing at the archived block')
    args = parser.parse_args()
    output = (ROOT / args.output).resolve()
    rpc = ResearchRpc()
    assert rpc.verify_chain() == 1
    if args.replay_curve:
        snap = json.loads((output / 'snapshot.json').read_text())
        rows = json.loads((output / 'matched.json').read_text())
        archive_curve_results(rpc, output, snap, rows)
        return
    output.mkdir(parents=True, exist_ok=False)
    probe.OUT = output / 'execution'
    block = rpc.head()
    timestamp = datetime.fromtimestamp(rpc.timestamp(block), timezone.utc).isoformat()
    names_and_calls = [
        ('coins0', POOL, 'coins(uint256)', [0], ['address']),
        ('coins1', POOL, 'coins(uint256)', [1], ['address']),
        ('balances', POOL, 'get_balances()', [], ['uint256[]']),
        ('fee', POOL, 'fee()', [], ['uint256']),
        ('offpeg_multiplier', POOL, 'offpeg_fee_multiplier()', [], ['uint256']),
        ('nav', STUSDS, 'convertToAssets(uint256)', [WAD], ['uint256']),
        ('max_deposit', STUSDS, 'maxDeposit(address)', [POOL], ['uint256']),
        ('max_withdraw', STUSDS, 'maxWithdraw(address)', [POOL], ['uint256']),
        ('max_redeem', STUSDS, 'maxRedeem(address)', [POOL], ['uint256']),
        ('holder_balance', STUSDS, 'balanceOf(address)', [POOL], ['uint256']),
    ]
    values = rpc.call_many([call[1:] for call in names_and_calls], block=block)
    assert all(value is not None for value in values)
    state = {call[0]: value for call, value in zip(names_and_calls, values)}
    assert state['coins0'].lower() == USDS.lower() and state['coins1'].lower() == STUSDS.lower()
    assert state['holder_balance'] > 0
    header = rpc.req('eth_getBlockByNumber', [hex(block), False])
    snapshot = dict(block=block, block_hash=header['hash'], block_utc=timestamp, finality_at_capture='latest',
                    calls=names_and_calls, state=state)
    probe.save(output / 'snapshot.json', snapshot)

    def swap(token_in, token_out, amount, label):
        params = {'tokenIn': token_in, 'tokenOut': token_out, 'amountIn': str(amount)}
        for attempt in range(4):
            response = requests.get(URL, params=params, timeout=30)
            if response.status_code != 429 or attempt == 3:
                break
            time.sleep(3 * (attempt+1))
        response.raise_for_status()
        body = response.json()
        path = output / (label + '_quote.json')
        probe.save(path, dict(url=URL, params=params, response=body, received_utc=probe.now()))
        route = body['data']['routeSummary']
        assert int(route['amountIn']) == amount and route['tokenOut'].lower() == token_out.lower()
        _, metadata = probe.build('KyberSwap', body, label)
        if metadata is None:
            raise RuntimeError('No unsigned calldata for ' + label)
        metadata['source_quote'] = dict(path=str(path.relative_to(ROOT)),
                                        sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        result = probe.simulate(metadata, label, block)
        receipt = result['decoded']
        if not receipt or not receipt['router_success'] or receipt['input_consumed'] != amount:
            raise RuntimeError('Incomplete router simulation for ' + label)
        hops = [hop for branch in route['route'] for hop in branch]
        return receipt['output_received'], hops

    # Use the pool as a sizing approximation for the example near 175,000 shares.
    # The precise sell input is the measured purchase output, down to the last wei.
    approx_input = rpc.call(POOL, 'get_dx(int128,int128,uint256)', [0,1,175000*WAD], block=block)
    budgets = [10000, round(Decimal(approx_input) / WAD), 500000, 1000000]
    rows = []
    for budget in budgets:
        shares, buy = swap(probe.USDC, STUSDS, budget*MICRO, f'buy_{budget}')
        cash, sell = swap(STUSDS, probe.USDC, shares, f'sell_{budget}')
        nominal = rpc.call(STUSDS, 'previewRedeem(uint256)', [shares], block=block)
        pool_out = rpc.call(POOL, 'get_dy(int128,int128,uint256)', [1,0,shares], block=block)
        mint_amount = sum(int(hop['swapAmount']) for hop in buy
                          if hop['pool'].lower() == STUSDS.lower() and hop['tokenOut'].lower() == STUSDS.lower())
        orders = sum(int(hop['swapAmount']) for hop in sell
                     if hop['tokenIn'].lower() == STUSDS.lower() and hop['poolType'] == 'limit-order')
        bid, ask, mark = Decimal(cash)/MICRO, Decimal(budget), Decimal(nominal)/WAD
        quantity = Decimal(shares)/WAD
        rows.append(dict(buy_usdc=str(ask), sell_usdc=str(bid), shares=str(quantity),
                         share_raw=str(shares), nav_value_usds=str(mark), curve_only_sell_usds=str(Decimal(pool_out)/WAD),
                         ask_usdc_per_share=str(ask/quantity), bid_usdc_per_share=str(bid/quantity),
                         buy_discount_pct=str(100*(1-ask/mark)), sell_discount_pct=str(100*(1-bid/mark)),
                         purchase_input_minted_usds=str(Decimal(mint_amount)/WAD),
                         sale_shares_to_limit_orders=str(Decimal(orders)/WAD)))
        probe.save(output / 'matched.json', rows)
        print('Matched', budget, 'USDC', 'at block', block, flush=True)
    archive_curve_results(rpc, output, snapshot, rows)


if __name__ == '__main__':
    main()
