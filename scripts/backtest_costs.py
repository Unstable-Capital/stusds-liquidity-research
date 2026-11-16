"""Historical stablecoin routes and explicit gas-cost estimates for episode tests.

Swap quantities and tolls are archive reads. Gas prices and ETH/USDS oracle marks
are measured at each execution block; gas units remain a disclosed bundle model,
calibrated separately against actual receipts, not a full EVM bundle simulation.
"""
import json
import statistics
import sys
from pathlib import Path

from eth_abi import encode, decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc

DEST = ROOT / 'data/backtest/costs'
WAD = 10**18
USDC = '0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'
USDT = '0xdac17f958d2ee523a2206206994597c13d831ec7'
USDS = '0xdc035d45d973e3ec169d2276ddab16f1e407384f'
PSM = '0xf6e72db5454dd049d0788e411b06cfaf16853042'
THREE_POOL = '0xbebc44782c7db0a1a60cb6fe97d0b483032ff1c7'
V3_FACTORY = '0x1f98431c8ad98523631ae4a59f267346ea31f984'
QUOTER = '0x61ffe014ba17989e743c5f6cb21bf9697530b21e'
ETH_USD = '0x5f4ec3df9cbd43714fe2740f5e3616155c5b8419'
USDS_USD = '0xff30586cd0f29ed462364c7e81375fc0c71219b1'


class CostEngine:
    def __init__(self):
        DEST.mkdir(parents=True, exist_ok=True)
        self.rpc = ResearchRpc(timeout=90)
        self.rpc.verify_chain()
        self.path = DEST / 'archive_calls.json'
        self.cache = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.gas_cache = {}
        self.pool_cache = {}

    def flush(self):
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.cache, indent=2) + '\n')
        temporary.replace(self.path)

    def call(self, block, to, signature, args=(), types=None, outputs=('uint256',)):
        if types is None:
            inside = signature[signature.index('(') + 1:-1]
            types = inside.split(',') if inside else []
        payload = '0x' + (keccak(text=signature)[:4] + encode(types, args)).hex()
        key = f'{block}:{to.lower()}:{payload}'
        if key not in self.cache:
            result = self.rpc.req('eth_call', [{'to': to, 'data': payload}, hex(int(block))])
            self.cache[key] = {'block': int(block), 'to': to, 'signature': signature,
                               'calldata': payload, 'return': result}
        raw = self.cache[key]['return']
        if raw is None or raw == '0x':
            return None
        result = decode(list(outputs), bytes.fromhex(raw[2:]))
        return result[0] if len(result) == 1 else result

    def psm(self, block):
        pocket = self.call(block, PSM, 'pocket()', outputs=['address'])
        tin = self.call(block, PSM, 'tin()')
        tout = self.call(block, PSM, 'tout()')
        cash = self.call(block, USDC, 'balanceOf(address)', [pocket])
        allowance = self.call(block, USDC, 'allowance(address,address)', [pocket, PSM])
        dai = '0x6b175474e89094c44da98b954eedeac495271d0f'
        dai_buffer = self.call(block, dai, 'balanceOf(address)', [PSM])
        if None in [tin, tout, cash, allowance, dai_buffer]:
            raise RuntimeError('Missing historical PSM route state')
        return dict(tin=tin, tout=tout, cash_usdc_raw=min(cash, allowance), dai_buffer_raw=dai_buffer)

    def v3_quote(self, block, token_in, token_out, amount, fee, exact_output=False):
        pool = self.call(block, V3_FACTORY, 'getPool(address,address,uint24)',
                         [token_in, token_out, fee], outputs=['address'])
        if pool is None or int(pool, 16) == 0:
            return None
        kind = 'quoteExactOutputSingle' if exact_output else 'quoteExactInputSingle'
        values = self.call(block, QUOTER, kind + '((address,address,uint256,uint24,uint160))',
                           [(token_in, token_out, amount, fee, 0)],
                           types=['(address,address,uint256,uint24,uint160)'],
                           outputs=['uint256', 'uint160', 'uint32', 'uint256'])
        return None if values is None else values[0]

    def usdt_to_usdc(self, block, amount):
        options = []
        value = self.call(block, THREE_POOL, 'get_dy(int128,int128,uint256)', [2, 1, amount])
        if value is not None:
            # Legacy 3pool get_dy and exchange round in a different order.
            # An actual historical balance-delta probe at block24915124
            # delivered one USDC atomic unit less than its get_dy quote.
            options.append((max(0, value - 1), 'Curve 3pool USDT→USDC; 1-atomic-unit execution buffer'))
        for fee in [100, 500]:
            value = self.v3_quote(block, USDT, USDC, amount, fee)
            if value is not None:
                options.append((value, f'Uniswap V3 {fee / 10000:g}% USDT→USDC'))
        if not options:
            raise RuntimeError('No measured USDT conversion route')
        return max(options)

    def usdc_for_usdt(self, block, amount):
        options = []
        # A single exact-output inversion of the deployed 3pool get_dy.
        low, high = 0, max(1, amount * 2)
        def executable_output(value):
            quote = self.call(block, THREE_POOL, 'get_dy(int128,int128,uint256)', [1, 2, value])
            return None if quote is None else max(0, quote - 1)
        output = executable_output(high)
        while output is not None and output < amount and high < amount * 1024:
            high *= 2
            output = executable_output(high)
        if output is not None and output >= amount:
            while low + 1 < high:
                middle = (low + high) // 2
                output = executable_output(middle)
                if output is None:
                    raise RuntimeError('Historical exact-output search failed')
                if output >= amount:
                    high = middle
                else:
                    low = middle
            options.append((high, 'Curve 3pool USDC→USDT; 1-atomic-unit execution buffer'))
        for fee in [100, 500]:
            value = self.v3_quote(block, USDC, USDT, amount, fee, exact_output=True)
            if value is not None:
                options.append((value, f'Uniswap V3 {fee / 10000:g}% USDC→USDT'))
        if not options:
            raise RuntimeError('No measured USDT repayment conversion route')
        return min(options)

    def loan_to_usds(self, block, symbol, amount_raw):
        if amount_raw == 0:
            return dict(usds_raw=0, route='no debt', feasible=True, conversion_cost_usds=0)
        if symbol == 'USDS':
            return dict(usds_raw=amount_raw, route='USDS, no conversion', feasible=True, conversion_cost_usds=0)
        cash, route = (amount_raw, 'USDC') if symbol == 'USDC' else self.usdt_to_usdc(block, amount_raw)
        state = self.psm(block)
        if state['tin'] >= WAD:
            return dict(usds_raw=0, route=route, feasible=False, reason='PSM sell disabled or toll consumes input')
        gross = cash * 10**12
        value = gross - gross * state['tin'] // WAD
        return dict(usds_raw=value, route=route + '→USDS PSM wrapper (DAI/USDC LitePSM)→USDS',
                    feasible=value <= state['dai_buffer_raw'],
                    conversion_cost_usds=amount_raw / 10**6 - value / WAD)

    def usds_for_repay(self, block, symbol, amount_raw):
        if amount_raw == 0:
            return dict(usds_raw=0, route='no debt', feasible=True, conversion_cost_usds=0)
        if symbol == 'USDS':
            return dict(usds_raw=amount_raw, route='USDS, no conversion', feasible=True, conversion_cost_usds=0)
        cash, route = (amount_raw, 'USDC') if symbol == 'USDC' else self.usdc_for_usdt(block, amount_raw)
        state = self.psm(block)
        if state['tout'] == 2**256 - 1:
            return dict(usds_raw=0, route=route, feasible=False, reason='PSM buy disabled')
        gross = cash * 10**12
        value = gross + gross * state['tout'] // WAD
        return dict(usds_raw=value, route='USDS→USDS PSM wrapper (DAI/USDC LitePSM)→' + route,
                    feasible=cash <= state['cash_usdc_raw'],
                    conversion_cost_usds=value / WAD - amount_raw / 10**6)

    def block_gas(self, block):
        if block in self.gas_cache:
            return self.gas_cache[block]
        path = DEST / f'gas_block_{block}.json'
        if path.exists():
            result = json.loads(path.read_text())
        else:
            header = self.rpc.req('eth_getBlockByNumber', [hex(int(block)), True])
            if not header:
                raise RuntimeError('Missing historical block gas data')
            base = int(header['baseFeePerGas'], 16)
            transactions = []
            for tx in header['transactions']:
                # Mined transaction gasPrice is effective; retain cap/tip too.
                price = int(tx['gasPrice'], 16)
                transactions.append(dict(hash=tx['hash'], effective_gas_price_wei=price,
                                         priority_fee_wei=max(0, price-base)))
            tip = int(statistics.median(x['priority_fee_wei'] for x in transactions)) if transactions else 0
            feeds = {}
            for name, address in [('ETH_USD', ETH_USD), ('USDS_USD', USDS_USD)]:
                decimals = self.call(block, address, 'decimals()', outputs=['uint8'])
                round_data = self.call(block, address, 'latestRoundData()',
                                       outputs=['uint80', 'int256', 'uint256', 'uint256', 'uint80'])
                if decimals is None or round_data is None or round_data[1] <= 0:
                    raise RuntimeError('Missing positive historical gas conversion oracle')
                feeds[name] = dict(address=address, decimals=decimals, latest_round=list(round_data),
                                   value=round_data[1]/10**decimals)
            result = dict(block=int(block), block_hash=header['hash'], timestamp=int(header['timestamp'],16),
                          base_fee_wei=base, median_priority_fee_wei=tip, modeled_gas_price_wei=base+tip,
                          transactions=transactions, feeds=feeds,
                          eth_price_usds=feeds['ETH_USD']['value']/feeds['USDS_USD']['value'])
            path.write_text(json.dumps(result, indent=2)+'\n')
        self.gas_cache[block] = result
        return result

    def gas_cost(self, block, leg, leveraged=False, secondary_pool=False, usdt=False, multiplier=1):
        # Explicit initial budget, superseded by receipt-calibrated median when
        # calibration has a matching category. No claim of exact bundle gas.
        defaults = {'unleveraged_entry': 250000, 'unleveraged_exit': 150000,
                    'leveraged_entry': 650000, 'leveraged_exit': 350000}
        key = ('leveraged_' if leveraged else 'unleveraged_') + leg
        units = defaults[key]
        calibration = DEST / 'gas_calibration.json'
        source = ('650,000-unit budget informed by historical callback execution probes; actual block gas price'
                  if key == 'leveraged_entry' else 'explicit gas-unit budget; actual historical gas price')
        if calibration.exists():
            groups = json.loads(calibration.read_text())['categories']
            group = groups.get(key, {})
            baseline = group.get('subgroups', {}).get('no_usdt_log', {})
            if baseline.get('sample_count', 0) >= 3:
                units = baseline['median_gas_used']
                source = 'median gasUsed of matched historical category without USDT logs'
            elif group.get('sample_count', 0) >= 3:
                units = group['median_gas_used']
                source = 'median gasUsed of matched historical transaction category'
            # Most plain redeem receipts stop at USDS. Explicitly budget the
            # wrapper conversion to final USDC; do not pretend their median
            # already measures the complete capital round trip.
            if key == 'unleveraged_exit':
                units += 100000
                source += '; plus 100,000-unit USDS-to-USDC wrapper budget'
        if secondary_pool and leg == 'entry':
            units += 65000
        if usdt:
            units += 175000 if leg == 'entry' else 100000
        units = int(units*multiplier)
        state = self.block_gas(block)
        eth = units*state['modeled_gas_price_wei']/WAD
        return dict(gas_units=units, gas_units_method=source,
                    gas_price_wei=state['modeled_gas_price_wei'], eth_price_usds=state['eth_price_usds'],
                    gas_eth=eth, gas_usds=eth*state['eth_price_usds'],
                    scope='Estimated transaction gas; actual block fee and oracle marks; excludes MEV bribes and failed transactions')


if __name__ == '__main__':
    engine = CostEngine()
    for symbol in ['USDS', 'USDC', 'USDT']:
        amount = 10000 * 10**(18 if symbol == 'USDS' else 6)
        print(symbol, engine.loan_to_usds(26424638, symbol, amount), engine.usds_for_repay(26424638, symbol, amount))
    print(engine.gas_cost(26424638, 'entry', leveraged=True))
    engine.flush()
