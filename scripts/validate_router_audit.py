"""Offline accounting/provenance checks for the 19 November router audit."""
import csv
import hashlib
import json
import re
from decimal import Decimal, getcontext
from pathlib import Path
from urllib.parse import unquote

from eth_abi import decode, encode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/live/router-audit-2026-11-19'
getcontext().prec = 75
D = Decimal
WAD = 10**18
STUSDS = '0x99cd4ec3f88a45940936f469e4bb72a2a701eeb9'
USDC = '0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'


def load(path):
    def invalid(value):
        raise ValueError('Non-finite JSON value: ' + value)
    return json.loads(path.read_text(), parse_constant=invalid)


def main():
    checks = {}
    paths = sorted(DATA.rglob('*.json'))
    for path in paths:
        load(path)
    checks['strict_json_artifacts'] = len(paths)
    snap = load(DATA/'snapshot.json')
    nav_raw = int(snap['nav_raw'])
    rows = list(csv.DictReader((DATA/'quote_ladder.csv').open()))
    pairs = {}
    for row in rows:
        buy = row['side'] == 'buy'
        amount = int(row['input_raw'])
        size = int(row['size_nav_equivalent_usds'])
        assert amount == (size * 10**6 if buy else size * WAD * WAD // nav_raw)
        assert row['input_token'].lower() == (USDC if buy else STUSDS)
        assert row['output_token'].lower() == (STUSDS if buy else USDC)
        raw = load(ROOT/row['raw_path'])
        assert int(raw['input_raw']) == amount
        assert raw['http_status'] == int(row['http_status'])
        assert row['api_success'] == ('True' if raw['http_status'] == 200 else 'False')
        if raw['http_status'] != 200:
            assert row['quote_classification'] == 'diagnostic_route_api_rejected'
        output = int(row['output_raw_after_fee'])
        units = D(output) / (WAD if buy else 10**6)
        assert units == D(row['output_units_after_fee'])
        price = D(row['input_units'])/units if buy else units/D(row['input_units'])
        assert abs(price-D(row['price_usdc_per_stusds_after_fee'])) < D('1e-55')
        if row['provider'] == 'velora':
            gross = int(raw['response']['priceRoute']['destAmount'])
            # The public API rounds its net-output display to nearest atomic
            # unit; this is not a statement about an on-chain fee transfer.
            assert output == (gross*9999+5000)//10000
        key = row['side'], size
        if key in pairs:
            assert pairs[key] == amount
        pairs[key] = amount
    assert len(rows) == 42 and len(pairs) == 21
    checks['exact_input_quote_and_fee_reconciliations'] = len(rows)
    compiled = load(DATA/'execution/compiler.json')
    source = (DATA/'execution/RouterExecutionProbe.sol').read_bytes()
    assert hashlib.sha256(source).hexdigest() == compiled['source_sha256']
    passed = failed = hashes = 0
    for path in sorted((DATA/'execution').glob('*_simulation.json')):
        obj = load(path)
        meta = obj['metadata']
        request = obj['request']
        assert request['method'] == 'eth_call'
        assert int(request['params'][1],16) == obj['block']
        token = meta['input'].lower()
        wallet = request['params'][0]['to']
        if meta.get('wallet'):
            assert wallet.lower() == meta['wallet'].lower()
        override = request['params'][2]
        assert {a.lower() for a in override} == {token, wallet.lower()}
        assert override[wallet] == {'code': compiled['runtime']}
        slot = '0x' + keccak(encode(['address','uint256'], [wallet, obj['balance_slot']])).hex()
        amount = meta['amount']
        assert override[token] == {'stateDiff': {slot: '0x'+amount.to_bytes(32,'big').hex()}}
        assert int(obj['balance_validation_raw'],16) == amount
        assert obj['source_sha256'] == compiled['source_sha256']
        quote = meta.get('source_quote')
        if quote:
            source_path = ROOT/quote['path']
            assert hashlib.sha256(source_path.read_bytes()).hexdigest() == quote['sha256']
            hashes += 1
        result = obj['response'].get('result')
        if result:
            ok, ret, balances = decode(['bool','bytes','uint256[5]'],bytes.fromhex(result[2:]))
            decoded = obj['decoded']
            assert ok == decoded['router_success']
            assert decoded['input_consumed'] == balances[0]-balances[1]
            assert decoded['output_received'] == balances[3]-balances[2]
            assert balances[0] == amount and balances[2] == 0
            if ok:
                assert decoded['input_consumed'] == amount
                assert decoded['output_received'] > 0
                passed += 1
            else:
                assert decoded['input_consumed'] == decoded['output_received'] == 0
                failed += 1
        else:
            assert obj['response'].get('error') and obj['decoded'] is None
            failed += 1
    checks.update(successful_complete_calls=passed, retained_failed_calls=failed,
                  simulation_quote_source_hashes=hashes, protocol_state_overrides=0)
    controls = load(DATA/'baseline/controls.json')
    assert controls['stusds_max_deposit_usds'] > 5_000_000
    assert controls['stusds_max_withdraw_usds'] == controls['stusds_max_redeem_shares'] == 0
    assert controls['psm_tin'] == controls['psm_tout'] == 0
    optimal = load(DATA/'baseline/curve_optimum_nov19.json')
    uplift = optimal['max_nav_uplift_usds']
    size = optimal['optimal_curve_input_usds']
    assert abs(optimal['optimal_average_discount_pct'] - uplift/(size+uplift)*100) < 1e-10
    checks['capacity_and_uplift_accounting'] = True
    reports = [ROOT/'README.md', ROOT/'REPORT.md'] + sorted((ROOT/'reports').glob('router*.md'))
    count = 0
    for report in reports:
        for link in re.findall(r'\]\(([^)]+)\)', report.read_text()):
            if '://' in link or link.startswith(('#','mailto:')):
                continue
            target = unquote(link.split('#')[0].split(' "')[0])
            assert (report.parent/target).exists(), (report.name, target)
            count += 1
    checks['existing_local_report_links'] = count
    (DATA/'report_validation.json').write_text(json.dumps(checks,indent=2,allow_nan=False)+'\n')
    print(json.dumps(checks, indent=2))


if __name__ == '__main__':
    main()
