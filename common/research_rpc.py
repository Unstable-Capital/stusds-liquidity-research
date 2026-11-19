"""Read-only private RPC access for research; credentials and endpoint URLs are never logged.

Uses the existing private local archive for Ethereum by default. Other chains use
the user's Alchemy key from a private file outside Git. No transaction submission.
"""
import json
import os
from pathlib import Path

import requests

from common.rpc import LOCAL_RETH, Rpc


NETWORKS = {
    'ethereum': ('eth-mainnet', 1),
    'base': ('base-mainnet', 8453),
    'arbitrum': ('arb-mainnet', 42161),
    'optimism': ('opt-mainnet', 10),
    'hyperevm': ('hyperliquid-mainnet', 999),
    'gnosis': ('gnosis-mainnet', 100),
    'linea': ('linea-mainnet', 59144),
    'mantle': ('mantle-mainnet', 5000),
    'polygon': ('polygon-mainnet', 137),
    'ronin': ('ronin-mainnet', 2020),
    'scroll': ('scroll-mainnet', 534352),
    'unichain': ('unichain-mainnet', 130),
}
READ_METHODS = frozenset({
    'eth_chainId', 'eth_blockNumber', 'eth_getBlockByNumber', 'eth_getBlockByHash',
    'eth_call', 'eth_getCode', 'eth_getBalance', 'eth_getStorageAt',
    'eth_getTransactionByHash', 'eth_getTransactionReceipt', 'eth_getLogs',
})


class ResearchRpcError(RuntimeError):
    """A sanitized error containing no provider URL or response body."""


class ResearchRpc(Rpc):
    def __init__(self, network='ethereum', *, local_eth=True, key_file=None, timeout=20):
        if network not in NETWORKS:
            raise ValueError('Unsupported research network')
        if network == 'ethereum' and not local_eth:
            raise ResearchRpcError('Ethereum research uses the internal archive node')
        self.network = network
        self.expected_chain_id = NETWORKS[network][1]
        self.provider = 'local_private_archive' if network == 'ethereum' and local_eth else 'alchemy_private'
        self.timeout = timeout
        self.errors = []
        if self.provider == 'local_private_archive':
            endpoint = LOCAL_RETH
        else:
            configured_file = key_file or os.environ.get('ALCHEMY_API_KEY_FILE')
            if not configured_file:
                raise ResearchRpcError('Set ALCHEMY_API_KEY_FILE to a private credential file')
            path = Path(configured_file).expanduser()
            if path.stat().st_mode & 0o077:
                raise ResearchRpcError('Private credential file must have mode0600')
            key = json.loads(path.read_text()).get('api_key')
            if not isinstance(key, str) or not key.strip():
                raise ResearchRpcError('Missing private RPC credential')
            endpoint = 'https://' + NETWORKS[network][0] + '.g.alchemy.com/v2/' + key.strip()
        super().__init__(endpoint)

    def __repr__(self):
        return f'ResearchRpc(network={self.network!r}, provider={self.provider!r})'

    def batch(self, reqs):
        if not reqs:
            return []
        if any(method not in READ_METHODS for method, _ in reqs):
            raise ResearchRpcError('Only allowlisted read-only RPC methods are permitted')
        payload = [{'jsonrpc': '2.0', 'id': i, 'method': method, 'params': params}
                   for i, (method, params) in enumerate(reqs)]
        try:
            response = self.s.post(self.url, json=payload, timeout=self.timeout)
        except requests.RequestException as error:
            raise ResearchRpcError(f'{self.network}: transport {type(error).__name__}') from None
        if response.status_code != 200:
            raise ResearchRpcError(f'{self.network}: HTTP{response.status_code}')
        try:
            result = response.json()
        except ValueError:
            raise ResearchRpcError(f'{self.network}: invalid JSON response') from None
        if isinstance(result, dict):
            result = [result]
        if not isinstance(result, list):
            raise ResearchRpcError(f'{self.network}: invalid RPC response shape')
        by_id = {item.get('id'): item for item in result if isinstance(item, dict)}
        values = []
        for i, (method, _) in enumerate(reqs):
            item = by_id.get(i, {})
            if 'error' in item or 'result' not in item:
                error = item.get('error')
                code = error.get('code') if isinstance(error, dict) else None
                self.errors.append({'network': self.network, 'method': method, 'code': code})
                values.append(None)
            else:
                values.append(item['result'])
        return values

    def verify_chain(self):
        value = self.req('eth_chainId', [])
        if not isinstance(value, str) or int(value, 16) != self.expected_chain_id:
            raise ResearchRpcError(f'{self.network}: chain identity check failed')
        return self.expected_chain_id
