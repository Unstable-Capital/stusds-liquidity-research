"""Record the latest Blue balances, or replay the saved second observation."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from scripts.morpho_collect import historical_sample

cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument("--block", type=int, help="Replay at a specific block (default: latest at execution)")
args = cli.parse_args()
rpc = ResearchRpc()
rpc.verify_chain()
tag = hex(args.block) if args.block is not None else "latest"
h = rpc.req("eth_getBlockByNumber", [tag, False])
stamp = int(h["timestamp"], 16)
header = {"block": int(h["number"], 16), "block_hash": h["hash"], "timestamp": stamp,
          "datetime_utc": datetime.fromtimestamp(stamp, timezone.utc).isoformat()}
markets = json.loads((OUT / "morpho" / "verified_blue_markets.json").read_text())
rows, raw = historical_sample(header, markets)
if rpc.req("eth_getBlockByNumber", [hex(header["block"]), False])["hash"] != header["block_hash"]:
    raise RuntimeError("Ethereum header changed")
out = {"header": header, "rows": rows, "raw": raw}
(OUT / "financing_recheck.json").write_text(json.dumps(out, indent=2) + "\n")
print(header["block"], header["datetime_utc"])
for row in rows:
    print(row["loan_symbol"], row["listed"], row["available_liquidity"], row["borrow_apy"])
