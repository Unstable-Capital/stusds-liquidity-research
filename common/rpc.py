"""Minimal JSON-RPC helpers for the local reth archive node (Ethereum mainnet).

    from common.rpc import Rpc
    rpc = Rpc()                                   # http://127.0.0.1:8545 by default
    blk = rpc.block_at(ts)                        # last block with timestamp <= ts
    raw = rpc.call(addr, "convertToAssets(uint256)", [10**18], ["uint256"], block=blk)
"""
import os
from functools import lru_cache

import requests
from eth_abi import decode, encode
from eth_utils import keccak

LOCAL_RETH = "http://127.0.0.1:8545"


def selector(sig):
    return keccak(text=sig)[:4]


def calldata(sig, args=()):
    types = sig[sig.index("(") + 1 : -1]
    types = [t for t in types.split(",") if t]
    return "0x" + (selector(sig) + encode(types, list(args))).hex()


class Rpc:
    def __init__(self, url=None):
        self.url = url or os.environ.get("ETH_RPC_URL", LOCAL_RETH)
        self.s = requests.Session()
        self.s.trust_env = not self.url.startswith("http://127.0.0.1")  # no proxy for local node

    def batch(self, reqs):
        """reqs: list of (method, params). Returns results in order (None on error)."""
        payload = [{"jsonrpc": "2.0", "id": i, "method": m, "params": p} for i, (m, p) in enumerate(reqs)]
        out = self.s.post(self.url, json=payload, timeout=120).json()
        by_id = {o["id"]: o.get("result") for o in out}
        return [by_id.get(i) for i in range(len(reqs))]

    def req(self, method, params):
        return self.batch([(method, params)])[0]

    def head(self):
        return int(self.req("eth_blockNumber", []), 16)

    @lru_cache(maxsize=100_000)
    def timestamp(self, block):
        return int(self.req("eth_getBlockByNumber", [hex(block), False])["timestamp"], 16)

    def block_at(self, ts):
        """Binary search: last block whose timestamp <= ts."""
        head = self.head()
        if self.timestamp(head) <= ts:
            return head
        # post-merge slots are 12 s: jump close first, then widen until [lo, hi] brackets ts
        # (missed slots put the true block above the guess, by thousands of blocks per year)
        guess = max(0, min(head, head - (self.timestamp(head) - ts) // 12))
        lo, hi = max(0, guess - 5000), min(head, guess + 5000)
        while lo > 0 and self.timestamp(lo) > ts:
            lo = max(0, lo - 50_000)
        while hi < head and self.timestamp(hi) <= ts:
            hi = min(head, hi + 50_000)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.timestamp(mid) <= ts:
                lo = mid
            else:
                hi = mid - 1
        return lo

    def call(self, to, sig, args=(), out_types=("uint256",), block="latest"):
        blk = hex(block) if isinstance(block, int) else block
        res = self.req("eth_call", [{"to": to, "data": calldata(sig, args)}, blk])
        if res is None or res == "0x":
            return None
        vals = decode(list(out_types), bytes.fromhex(res[2:]))
        return vals[0] if len(vals) == 1 else vals

    def call_many(self, calls, block="latest", chunk=500):
        """calls: list of (to, sig, args, out_types). Batched eth_call at one block."""
        blk = hex(block) if isinstance(block, int) else block
        results = []
        for i in range(0, len(calls), chunk):
            part = calls[i : i + chunk]
            raw = self.batch([("eth_call", [{"to": to, "data": calldata(sig, args)}, blk]) for to, sig, args, _ in part])
            for (to, sig, args, outs), r in zip(part, raw):
                if r is None or r == "0x":
                    results.append(None)
                    continue
                try:
                    v = decode(list(outs), bytes.fromhex(r[2:]))
                    results.append(v[0] if len(v) == 1 else v)
                except Exception:
                    results.append(None)
        return results
