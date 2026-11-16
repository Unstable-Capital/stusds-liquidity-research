"""Discover stUSDS collateral markets independently of Morpho's indexer."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from eth_abi import decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from common.research_rpc import ResearchRpc
from morpho_collect import MORPHO, STUSDS


def main():
    snap = json.loads((ROOT / "data/snapshot.json").read_text())
    rpc = ResearchRpc(timeout=120)
    # A market can technically be created before its collateral contract is
    # deployed. Scan from Morpho deployment, not from stUSDS deployment.
    start, end = 18883124, snap["block"]
    before_code = rpc.req("eth_getCode", [MORPHO, hex(start - 1)])
    deployment_code = rpc.req("eth_getCode", [MORPHO, hex(start)])
    if before_code != "0x" or not deployment_code or deployment_code == "0x":
        raise AssertionError("Incorrect Morpho deployment boundary")
    topic = "0x" + keccak(text="CreateMarket(bytes32,(address,address,address,address,uint256))").hex()

    def chunk(first):
        r = ResearchRpc(timeout=120)
        f = {"address": MORPHO, "fromBlock": hex(first), "toBlock": hex(min(first + 49999, end)), "topics": [topic]}
        vals = r.req("eth_getLogs", [f])
        if vals is None:
            raise RuntimeError(f"Registry scan failed at {first}")
        matching = []
        for log in vals:
            params = decode(["address"] * 4 + ["uint256"], bytes.fromhex(log["data"][2:]))
            if params[1].lower() == STUSDS.lower():
                matching.append({"id": log["topics"][1], "params": list(params), "log": log})
        return {"from_block": first, "to_block": min(first + 49999, end), "events": len(vals)}, matching

    chunks, found = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, (c, matches) in enumerate(pool.map(chunk, range(start, end + 1, 50000))):
            chunks.append(c)
            found.extend(matches)
            if i % 20 == 0:
                print(f"Registry chunks {i+1}; matches {len(found)}", flush=True)
    result = {"from_block": start, "to_block": end, "morpho": MORPHO, "create_market_topic": topic,
              "chunks": chunks, "total_creation_events": sum(x["events"] for x in chunks), "stusds_markets": found}
    (ROOT / "data/raw/morpho_registry_scan.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"creation_events": result["total_creation_events"], "matching_markets": len(found),
                      "market_ids": [x["id"] for x in found]}, indent=2))


if __name__ == "__main__":
    main()
