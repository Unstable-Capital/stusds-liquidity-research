"""Historical, read-only Morpho financing with counterfactual borrow impact.

The counterfactual holds external asset-amount flows and their ordering fixed.
It replays deployed integer interest maths, never silently provides liquidity
when a historical withdrawal/borrow would become impossible. No transaction is
broadcast. The passive benchmark is explicitly not a market-impact simulation.
"""
from __future__ import annotations

import argparse
import bisect
import copy
import csv
import gzip
import hashlib
import json
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
from decimal import Decimal, getcontext
from datetime import datetime, timezone
from pathlib import Path

import requests
from eth_abi import decode
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata as rpc_calldata
from scripts.morpho_collect import (
    MORPHO, STUSDS, WAD, YEAR, PARAM_TYPE, mc_call, multicall,
    instantaneous_rate, div_zero,
)

OUT = ROOT / "data/backtest/financing"
RAY = 10**27
VIRTUAL_SHARES = 10**6
ORACLE_SCALE = 10**36
getcontext().prec = 70
FIRST = 23808806
LAST = 26424638
IRM = "0x870aC11D48B15DB9a138Cf899d20F13F79Ba00BC"
MIN_TARGET = 10**15 // YEAR
MAX_TARGET = 2 * WAD // YEAR
INITIAL_TARGET = 4 * 10**16 // YEAR
ADJUSTMENT_SPEED = 50 * WAD // YEAR
EVENT_ABIS = {
    "Supply(bytes32,address,address,uint256,uint256)": ("supply", ["uint256", "uint256"]),
    "Withdraw(bytes32,address,address,address,uint256,uint256)": ("withdraw", ["address", "uint256", "uint256"]),
    "Borrow(bytes32,address,address,address,uint256,uint256)": ("borrow", ["address", "uint256", "uint256"]),
    "Repay(bytes32,address,address,uint256,uint256)": ("repay", ["uint256", "uint256"]),
    "Liquidate(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)": ("liquidate", ["uint256"] * 5),
    "AccrueInterest(bytes32,uint256,uint256,uint256)": ("accrue", ["uint256"] * 3),
    "SetFee(bytes32,uint256)": ("set_fee", ["uint256"]),
    "SupplyCollateral(bytes32,address,address,uint256)": ("supply_collateral", ["uint256"]),
    "WithdrawCollateral(bytes32,address,address,address,uint256)": ("withdraw_collateral", ["address", "uint256"]),
    "CreateMarket(bytes32,(address,address,address,address,uint256))": ("create", [PARAM_TYPE]),
    "BorrowRateUpdate(bytes32,uint256,uint256)": ("rate", ["uint256", "uint256"]),
}
TOPICS = {"0x" + keccak(text=s).hex(): (s, name, types) for s, (name, types) in EVENT_ABIS.items()}


def iso(ts):
    return datetime.fromtimestamp(int(ts), timezone.utc).isoformat()


def dump(name, obj):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(obj, indent=2) + "\n")


def csv_write(path, rows):
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with Path(path).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def ceildiv(a, b):
    return (a + b - 1) // b


def wexp(x):
    """Exact signed ExpLib.wExp, including range reduction and rounding."""
    ln2 = 693147180559945309
    if x < -41446531673892822312:
        return 0
    if x >= 93859467695000404319:
        return 57716089161558943949701069502944508345128422502756744429568
    q = div_zero(x + (-(ln2 // 2) if x < 0 else ln2 // 2), ln2)
    r = x - q * ln2
    exp_r = WAD + r + (r * r // WAD) // 2
    return exp_r << q if q >= 0 else exp_r >> -q


def irm_rate(target, supply, borrow, elapsed):
    """Deployed average interval rate and final adaptive target, integer exact."""
    util = borrow * WAD // supply if supply else 0
    err = div_zero((util - 9 * WAD // 10) * WAD,
                   WAD // 10 if util > 9 * WAD // 10 else 9 * WAD // 10)
    if target == 0:
        average = end = INITIAL_TARGET
    else:
        speed = div_zero(ADJUSTMENT_SPEED * err, WAD)
        linear = speed * elapsed
        def new(x):
            return min(MAX_TARGET, max(MIN_TARGET, div_zero(target * wexp(x), WAD)))
        if not linear:
            average = end = target
        else:
            end = new(linear)
            average = (target + end + 2 * new(div_zero(linear, 2))) // 4
    coeff = 3 * WAD // 4 if err < 0 else 3 * WAD
    return div_zero((div_zero(coeff * err, WAD) + WAD) * average, WAD), end


def taylor(rate, elapsed):
    first = rate * elapsed
    second = first * first // (2 * WAD)
    third = second * first // (3 * WAD)
    return first + second + third


@dataclass
class MarketState:
    supply: int = 0
    supply_shares: int = 0
    borrow: int = 0
    borrow_shares: int = 0
    timestamp: int = 0
    fee: int = 0
    target: int = INITIAL_TARGET

    def accrue(self, timestamp):
        elapsed = timestamp - self.timestamp
        if elapsed < 0:
            raise ValueError("Time reversed")
        if not elapsed:
            return 0, 0, 0
        rate, target = irm_rate(self.target, self.supply, self.borrow, elapsed)
        interest = self.borrow * taylor(rate, elapsed) // WAD
        self.supply += interest
        self.borrow += interest
        fee_assets = interest * self.fee // WAD
        fee_shares = fee_assets * (self.supply_shares + VIRTUAL_SHARES) // (self.supply - fee_assets + 1)
        self.supply_shares += fee_shares
        self.target = target
        self.timestamp = timestamp
        return rate, interest, fee_shares

    def virtual(self, timestamp):
        result = copy.copy(self)
        result.accrue(timestamp)
        return result

    @property
    def cash(self):
        return self.supply - self.borrow

    def debt(self, shares):
        return ceildiv(shares * (self.borrow + 1), self.borrow_shares + VIRTUAL_SHARES)

    def borrow_assets(self, assets):
        shares = ceildiv(assets * (self.borrow_shares + VIRTUAL_SHARES), self.borrow + 1)
        self.borrow += assets
        self.borrow_shares += shares
        return shares


def fetch_logs(addresses, topics, first=FIRST, last=LAST):
    def chunk(start):
        r = ResearchRpc(timeout=120)
        f = {"address": addresses, "fromBlock": hex(start), "toBlock": hex(min(start + 99999, last))}
        if topics is not None:
            f["topics"] = topics
        logs = r.req("eth_getLogs", [f])
        if logs is None:
            raise RuntimeError(f"Log request failed at {start}")
        return logs
    with ThreadPoolExecutor(max_workers=4) as pool:
        logs = [x for part in pool.map(chunk, range(first, last + 1, 100000)) for x in part]
    return sorted(logs, key=lambda x: (int(x["blockNumber"], 16), int(x["logIndex"], 16)))


def prepare_events():
    markets = json.loads((ROOT / "data/raw/morpho_verified_markets.json").read_text())
    path = OUT / "market_logs.json.gz"
    if path.exists():
        logs = json.load(gzip.open(path, "rt"))
        present = {log["topics"][0] for log in logs}
        missing_collateral = [t for t, (_, name, _) in TOPICS.items()
                              if "collateral" in name and t not in present]
        if missing_collateral:
            logs += fetch_logs(MORPHO, [missing_collateral, [m["marketId"] for m in markets]])
            logs.sort(key=lambda x: (int(x["blockNumber"], 16), int(x["logIndex"], 16)))
            with gzip.open(path, "wt") as f:
                json.dump(logs, f)
    else:
        logs = fetch_logs([MORPHO, IRM], [list(TOPICS), [m["marketId"] for m in markets]])
        OUT.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt") as f:
            json.dump(logs, f)
    events = []
    rpc = ResearchRpc(timeout=60)
    for log in logs:
        sig, name, types = TOPICS[log["topics"][0]]
        block = int(log["blockNumber"], 16)
        ts = int(log["blockTimestamp"], 16) if "blockTimestamp" in log else rpc.timestamp(block)
        vals = decode(types, bytes.fromhex(log["data"][2:]))
        events.append({"block": block, "timestamp": ts, "market_id": log["topics"][1],
                       "name": name, "values": list(vals), "tx_hash": log["transactionHash"],
                       "log_index": int(log["logIndex"], 16)})
    dump("events.json", events)
    print("Financing market events", len(events), flush=True)
    return events


def prepare_oracles():
    """Find every Chainlink update using all proxy/phase-aggregator logs.

    Proxy latestRoundData is read at each such block, avoiding an assumption
    about OCR event ABI or which aggregator phase is current at that block.
    """
    configs = json.loads((ROOT / "data/raw/morpho_oracle_configs.json").read_text())
    feeds = sorted({f["address"] for c in configs for f in c["feeds"]})
    rpc = ResearchRpc(timeout=120)
    path = OUT / "oracle_feed_registry.json"
    if path.exists():
        registry = json.loads(path.read_text())
    else:
        registry = []
        for feed in feeds:
            phase = rpc.call(feed, "phaseId()", out_types=["uint16"], block=LAST)
            aggregators = [rpc.call(feed, "phaseAggregators(uint16)", [i], ["address"], block=LAST)
                           for i in range(1, phase + 1)]
            registry.append({"feed": feed, "phase_at_end": phase, "aggregators": aggregators, "block": LAST})
        dump("oracle_feed_registry.json", registry)
    for row in registry:
        if "phase_boundaries" in row:
            continue
        first_phase = rpc.call(row["feed"], "phaseId()", out_types=["uint16"], block=FIRST)
        boundaries = []
        # EACAggregatorProxy's phaseId is monotone, but a confirmation need not
        # emit a log. A new aggregator can already have an answer at migration.
        for phase in range(first_phase + 1, row["phase_at_end"] + 1):
            lo, hi = FIRST, LAST
            while lo < hi:
                mid = (lo + hi) // 2
                current = rpc.call(row["feed"], "phaseId()", out_types=["uint16"], block=mid)
                if current >= phase:
                    hi = mid
                else:
                    lo = mid + 1
            boundaries.append({"phase": phase, "first_block": lo})
        row["phase_at_start"] = first_phase
        row["phase_boundaries"] = boundaries
    dump("oracle_feed_registry.json", registry)
    path = OUT / "oracle_feed_logs.json.gz"
    addresses = sorted({x for r in registry for x in r["aggregators"]} | set(feeds))
    if path.exists():
        logs = json.load(gzip.open(path, "rt"))
    else:
        logs = fetch_logs(addresses, None)
        with gzip.open(path, "wt") as f:
            json.dump(logs, f)
    jobs = []
    for r in registry:
        related = {a.lower() for a in r["aggregators"]} | {r["feed"].lower()}
        blocks = ({FIRST} | {int(l["blockNumber"], 16) for l in logs if l["address"].lower() in related}
                  | {p["first_block"] for p in r["phase_boundaries"]})
        jobs += [(r["feed"], b) for b in sorted(blocks)]
    raw_path = OUT / "oracle_feed_calls.jsonl.gz"
    if raw_path.exists():
        raw_calls = [json.loads(line) for line in gzip.open(raw_path, "rt")]
    else:
        raw_calls = []
    present = {(r["feed"], r["block"]) for r in raw_calls}
    missing = [job for job in jobs if job not in present]
    if missing:
        def batch(part):
            rr = ResearchRpc(timeout=120)
            data = rpc_calldata("latestRoundData()")
            results = rr.batch([("eth_call", [{"to": feed, "data": data}, hex(b)]) for feed, b in part])
            rows = []
            for (feed, b), result in zip(part, results):
                if not result:
                    raise RuntimeError("Oracle historical read failed")
                vals = decode(["uint80", "int256", "uint256", "uint256", "uint80"], bytes.fromhex(result[2:]))
                rows.append({"feed": feed, "block": b, "round_id": vals[0], "answer": vals[1],
                             "updated_at": vals[3], "raw_return": result})
            return rows
        with ThreadPoolExecutor(max_workers=6) as pool:
            for i, rows in enumerate(pool.map(batch, [missing[j:j + 100] for j in range(0, len(missing), 100)])):
                raw_calls += rows
                if i % 20 == 0:
                    print("Oracle historical updates", len(raw_calls), "/", len(jobs), flush=True)
        with gzip.open(raw_path, "wt") as f:
            for r in raw_calls:
                f.write(json.dumps(r) + "\n")
    answers = {}
    for feed in feeds:
        rows = sorted((r for r in raw_calls if r["feed"] == feed), key=lambda r: r["block"])
        relevant, last = [], None
        for row in rows:
            if row["answer"] != last:
                relevant.append({k: v for k, v in row.items() if k not in ("raw_return", "feed")})
                last = row["answer"]
        if any(r["answer"] <= 0 for r in relevant):
            raise AssertionError("Non-positive historical oracle price")
        answers[feed.lower()] = relevant
    dump("oracle_feed_answers.json", {"first_block": FIRST, "last_block": LAST,
                                      "registry": registry, "answer_changes": answers,
                                      "all_logs_count": len(logs), "read_count": len(raw_calls),
                                      "coverage": "All logs on proxy and registered phase aggregators, plus exact monotone phaseId migration boundaries; latestRoundData read at every logged or migration block"})
    source_url = "https://raw.githubusercontent.com/morpho-org/morpho-blue-irm/main/src/adaptive-curve-irm/libraries/ExpLib.sol"
    source = requests.get(source_url, timeout=30)
    source.raise_for_status()
    (OUT / "ExpLib.sol").write_text(source.text)
    dump("source_provenance.json", {"source_url": source_url,
                                    "sha256": hashlib.sha256(source.content).hexdigest(),
                                    "retrieved_utc": datetime.now(timezone.utc).isoformat(),
                                    "other_sources": "data/raw/morpho_sources/manifest.json"})
    print("Oracle feed history ready", {k: len(v) for k, v in answers.items()}, flush=True)
    return answers


def historical_event(state, event, validate=True):
    """Replay actual emitted assets AND shares; exact historical reconciliation."""
    v, name, ts = event["values"], event["name"], event["timestamp"]
    if name == "create":
        state.timestamp = ts
    elif name == "rate":
        # BorrowRateUpdate precedes AccrueInterest; validate without mutating.
        rate, target = irm_rate(0 if state.timestamp == ts and not state.supply and not state.borrow and state.target == 0
                                else state.target, state.supply, state.borrow, ts - state.timestamp)
        if validate and (rate, target) != tuple(v):
            raise AssertionError(("IRM", event["block"], event["market_id"], (rate, target), v))
    elif name == "accrue":
        computed = state.accrue(ts)
        if validate and tuple(v) != computed:
            raise AssertionError(("Accrue", event["block"], event["market_id"], computed, v))
    elif name == "supply":
        state.supply += v[0]
        state.supply_shares += v[1]
    elif name == "withdraw":
        state.supply -= v[1]
        state.supply_shares -= v[2]
    elif name == "borrow":
        state.borrow += v[1]
        state.borrow_shares += v[2]
    elif name == "repay":
        state.borrow = max(0, state.borrow - v[0])
        state.borrow_shares -= v[1]
    elif name == "liquidate":
        state.borrow = max(0, state.borrow - v[0]) - v[3]
        state.borrow_shares -= v[1] + v[4]
        state.supply -= v[3]
    elif name == "set_fee":
        state.fee = v[0]


def counterfactual_event(state, event):
    """Asset-mode replay. Return a failure instead of injecting missing cash."""
    v, name, ts = event["values"], event["name"], event["timestamp"]
    if name in ("rate", "create", "supply_collateral", "withdraw_collateral"):
        return None
    if name == "accrue":
        state.accrue(ts)
        return None
    if name == "set_fee":
        state.fee = v[0]
        return None
    assets = v[1] if name in ("withdraw", "borrow") else v[0]
    if name in ("withdraw", "borrow") and assets > state.cash:
        return "external_" + name + "_exceeds_remaining_cash"
    if name == "supply":
        shares = assets * (state.supply_shares + VIRTUAL_SHARES) // (state.supply + 1)
        state.supply += assets
        state.supply_shares += shares
    elif name == "withdraw":
        shares = ceildiv(assets * (state.supply_shares + VIRTUAL_SHARES), state.supply + 1)
        state.supply -= assets
        state.supply_shares -= shares
    elif name == "borrow":
        state.borrow_assets(assets)
    elif name == "repay":
        shares = assets * (state.borrow_shares + VIRTUAL_SHARES) // (state.borrow + 1)
        state.borrow = max(0, state.borrow - assets)
        state.borrow_shares -= shares
    elif name == "liquidate":
        # Counterfactual external liquidation eligibility is not generally fixed.
        # Preserve its observed asset cash flow and bad-debt loss as a scenario.
        shares = min(state.borrow_shares, assets * (state.borrow_shares + VIRTUAL_SHARES) // (state.borrow + 1))
        state.borrow = max(0, state.borrow - assets)
        state.borrow_shares -= shares
        bad = v[3]
        bad_shares = min(state.borrow_shares, ceildiv(bad * (state.borrow_shares + VIRTUAL_SHARES), state.borrow + 1))
        state.borrow -= bad
        state.supply -= bad
        state.borrow_shares -= bad_shares
    return None


class FinancingEngine:
    def __init__(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.rpc = ResearchRpc(timeout=120)
        self.markets = json.loads((ROOT / "data/raw/morpho_verified_markets.json").read_text())
        self.by_id = {m["marketId"]: m for m in self.markets}
        self.events = json.loads((OUT / "events.json").read_text()) if (OUT / "events.json").exists() else prepare_events()
        self.market_events = {m: [e for e in self.events if e["market_id"] == m] for m in self.by_id}
        self.event_blocks = {m: [e["block"] for e in es] for m, es in self.market_events.items()}
        self.states = {}
        self.history_states = {}
        self.passive_indices = {}
        for mid, es in self.market_events.items():
            state = MarketState()
            history = []
            index, indices = Decimal(1), []
            for e in es:
                if e["name"] == "accrue":
                    growth = WAD + taylor(e["values"][0], e["timestamp"] - state.timestamp)
                    index *= Decimal(growth) / WAD
                historical_event(state, e)
                history.append(copy.copy(state))
                indices.append(index)
            self.history_states[mid] = history
            self.passive_indices[mid] = indices
        self.snapshot_cache = {}
        self.observation_cache = {}
        self.oracle_configs = {c["market_id"]: c for c in json.loads((ROOT / "data/raw/morpho_oracle_configs.json").read_text())}
        self.state_index = None
        self.feed_answers = None
        if (OUT / "oracle_feed_answers.json").exists() and (ROOT / "data/backtest/episodes/manifest.json").exists():
            from scripts.backtest_episodes import get_index
            self.state_index = get_index()
            self.feed_answers = json.loads((OUT / "oracle_feed_answers.json").read_text())["answer_changes"]
            self.feed_blocks = {f: [r["block"] for r in rows] for f, rows in self.feed_answers.items()}
        self.annual = {}
        for row in csv.DictReader((ROOT / "data/processed/morpho_hourly_1y.csv").open()):
            if row["market_exists"] == "True":
                self.annual[(int(row["block"]), row["market_id"])] = row

    def actual_state(self, block, mid, virtual=True, timestamp=None):
        i = bisect.bisect_right(self.event_blocks[mid], block) - 1
        if i < 0:
            return None
        state = copy.copy(self.history_states[mid][i])
        if virtual:
            state.accrue(self.header(block)["timestamp"] if timestamp is None else timestamp)
        return state

    def passive_index(self, block, mid, timestamp):
        i = bisect.bisect_right(self.event_blocks[mid], block) - 1
        state = self.history_states[mid][i]
        elapsed = timestamp - state.timestamp
        rate, _ = irm_rate(state.target, state.supply, state.borrow, elapsed)
        return self.passive_indices[mid][i] * Decimal(WAD + taylor(rate, elapsed)) / WAD

    def header(self, block):
        block = int(block)
        path = OUT / "headers" / f"{block}.json"
        if path.exists():
            return json.loads(path.read_text())
        h = self.rpc.req("eth_getBlockByNumber", [hex(block), False])
        if h is None:
            raise RuntimeError("Missing historical block")
        row = {"block": block, "timestamp": int(h["timestamp"], 16), "hash": h["hash"]}
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(row))
        return row

    def snapshot(self, block):
        block = int(block)
        if block in self.snapshot_cache:
            return self.snapshot_cache[block]
        path = OUT / "snapshots" / f"{block}.json"
        if path.exists():
            obj = json.loads(path.read_text())
        else:
            header = self.header(block)
            eligible = [m for m in self.markets if m["creationBlockNumber"] <= block]
            calls = [mc_call(STUSDS, "convertToAssets(uint256)", ["uint256"], [RAY])]
            for m in eligible:
                mid = bytes.fromhex(m["marketId"][2:])
                calls += [mc_call(MORPHO, "accrueInterest(" + PARAM_TYPE + ")", [PARAM_TYPE], [m["params"]]),
                          mc_call(MORPHO, "market(bytes32)", ["bytes32"], [mid]),
                          mc_call(m["params"][3], "rateAtTarget(bytes32)", ["bytes32"], [mid]),
                          mc_call(m["params"][2], "price()")]
            values, raw = multicall(self.rpc, calls, block)
            rows = []
            for i, m in enumerate(eligible):
                p = 1 + 4 * i
                values_state = decode(["uint128"] * 6, values[p + 1][1])
                state = MarketState(*values_state, decode(["int256"], values[p + 2][1])[0])
                expected = self.actual_state(block, m["marketId"])
                if asdict(state) != asdict(expected):
                    raise AssertionError(("Snapshot replay mismatch", block, m["marketId"], asdict(state), asdict(expected)))
                rows.append({"market_id": m["marketId"], "state": asdict(state),
                             "oracle_price_raw": decode(["uint256"], values[p + 3][1])[0]})
            obj = {"header": header, "chi_ray": decode(["uint256"], values[0][1])[0],
                   "markets": rows, "aggregate3_return": raw}
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(obj))
        self.snapshot_cache[block] = obj
        return obj

    def entry_candidates(self, entry_block, shares_wei, ltv=None):
        snap = self.snapshot(entry_block)
        rows = []
        for row in snap["markets"]:
            m = self.by_id[row["market_id"]]
            state = MarketState(**row["state"])
            allowed = int(m["params"][4])
            requested = allowed if ltv is None else min(allowed, int(round(ltv * WAD)))
            value = int(shares_wei) * row["oracle_price_raw"] // ORACLE_SCALE
            cap = value * requested // WAD
            debt = min(state.cash, cap)
            # Borrow shares round upward, as does the resulting health-test debt.
            # The nominal asset maximum can fail by one atomic unit.
            while debt:
                hypot = copy.copy(state)
                bs = hypot.borrow_assets(debt)
                if hypot.debt(bs) <= cap:
                    break
                debt -= 1
            rows.append({"entry_block": int(entry_block), "entry_timestamp": snap["header"]["timestamp"],
                         "entry_utc": iso(snap["header"]["timestamp"]), "market_id": m["marketId"],
                         "loan_symbol": m["loanAsset"]["symbol"], "loan_address": m["params"][0],
                         "debt_decimals": m["loanAsset"]["decimals"], "debt_initial_raw": debt,
                         "cash_available_raw": state.cash, "oracle_price_raw": row["oracle_price_raw"],
                         "oracle_collateral_value_raw": value, "protocol_lltv_wad": allowed,
                         "requested_ltv_wad": requested, "shares_wei": int(shares_wei),
                         "entry_limit": "cash" if state.cash < cap else "collateral",
                         "entry_borrow_apy": math.expm1(instantaneous_rate(state.target, state.supply, state.borrow + debt) * YEAR / WAD),
                         "chi_ray": snap["chi_ray"], "market_creation_block": m["creationBlockNumber"]})
        return rows

    def oracle_price(self, block, mid, chi_ray):
        cfg = self.oracle_configs[mid]
        def answer(feed):
            if feed == "0x" + "00" * 20:
                return 1
            feed = feed.lower()
            i = bisect.bisect_right(self.feed_blocks[feed], block) - 1
            if i < 0:
                raise ValueError("No feed answer before requested block")
            return self.feed_answers[feed][i]["answer"]
        nav_sample = cfg["BASE_VAULT_CONVERSION_SAMPLE"] * chi_ray // RAY
        return cfg["SCALE_FACTOR"] * nav_sample * answer(cfg["BASE_FEED_1"]) * answer(cfg["BASE_FEED_2"]) // (
            cfg["QUOTE_VAULT_CONVERSION_SAMPLE"] * answer(cfg["QUOTE_FEED_1"]) * answer(cfg["QUOTE_FEED_2"]))

    def observations(self, start, end, mid):
        """Every block with an exact NAV and event-complete Chainlink history."""
        key = (int(start), int(end), mid)
        if key in self.observation_cache:
            return self.observation_cache[key]
        if self.state_index is not None:
            rows = []
            for b in range(start, end + 1):
                ts = int(self.state_index.timestamps[b - FIRST])
                chi = self.state_index.number("chi", b)
                rows.append({"block": b, "timestamp": ts,
                             "oracle_price_raw": self.oracle_price(b, mid, chi)})
            self.observation_cache[key] = rows
            return rows
        blocks = {start, min(start + 1, end), end}
        blocks.update(b for b, market in self.annual if market == mid and start < b <= end)
        for e in self.market_events[mid]:
            if start < e["block"] <= end:
                blocks.update([e["block"] - 1, e["block"]])
        rows = []
        for b in sorted(blocks):
            annual = self.annual.get((b, mid))
            if annual:
                rows.append({"block": b, "timestamp": int(annual["timestamp"]),
                             "oracle_price_raw": int(annual["oracle_price_raw"])})
            else:
                snap = self.snapshot(b)
                row = next(r for r in snap["markets"] if r["market_id"] == mid)
                rows.append({"block": b, "timestamp": snap["header"]["timestamp"],
                             "oracle_price_raw": row["oracle_price_raw"]})
        self.observation_cache[key] = rows
        return rows

    def simulate(self, entry_block, shares_wei, end_block, market_id, initial_debt_raw=None,
                 ltv=None, include_path=False):
        if not FIRST <= entry_block <= end_block <= LAST:
            raise ValueError("Financing simulation must remain within original annual cutoff")
        candidates = self.entry_candidates(entry_block, shares_wei, ltv)
        candidate = next((c for c in candidates if c["market_id"] == market_id), None)
        if candidate is None:
            raise ValueError("Market had not been created at entry")
        principal = candidate["debt_initial_raw"] if initial_debt_raw is None else int(initial_debt_raw)
        if principal < 0 or principal > candidate["debt_initial_raw"]:
            raise ValueError("Requested debt exceeds integer entry capacity")
        result = {**candidate, "debt_initial_raw": principal, "end_block": int(end_block)}
        row = next(r for r in self.snapshot(entry_block)["markets"] if r["market_id"] == market_id)
        cf = MarketState(**row["state"])
        user_shares = cf.borrow_assets(principal) if principal else 0
        result["entry_borrow_apy"] = math.expm1(instantaneous_rate(cf.target, cf.supply, cf.borrow) * YEAR / WAD)
        result["entry_actual_debt_raw"] = cf.debt(user_shares)
        result["entry_actual_ltv"] = (cf.debt(user_shares) / candidate["oracle_collateral_value_raw"]
                                      if candidate["oracle_collateral_value_raw"] else 0)
        actual_entry = MarketState(**row["state"])
        passive_base = self.passive_index(entry_block, market_id, candidate["entry_timestamp"])
        events = [e for e in self.market_events[market_id] if entry_block < e["block"] <= end_block]
        ix = 0
        first_liq = first_cash = passive_liq = None
        cash_reason = None
        path = []
        minimum_health = float("inf")
        cash_trough = actual_entry.cash
        event_cash = self.actual_state(entry_block, market_id, virtual=False)
        for e in events:
            historical_event(event_cash, e)
            cash_trough = min(cash_trough, event_cash.cash)
        observations = self.observations(entry_block, end_block, market_id)
        last_cf_debt = principal
        for ob in observations:
            b, ts, price = ob["block"], ob["timestamp"], ob["oracle_price_raw"]
            while ix < len(events) and events[ix]["block"] <= b:
                e = events[ix]
                if first_cash is None:
                    reason = counterfactual_event(cf, e)
                    if reason:
                        first_cash, cash_reason = e, reason
                ix += 1
            # Passive benchmark uses historical rate factors. Unlike raw
            # borrow-share ratios it does not reset when actual debt hits zero.
            passive_value = Decimal(principal) * self.passive_index(b, market_id, ts) / passive_base
            passive = int(passive_value.to_integral_value(rounding="ROUND_CEILING"))
            cap = (int(shares_wei) * price // ORACLE_SCALE) * candidate["protocol_lltv_wad"] // WAD
            if passive > cap and passive_liq is None:
                passive_liq = ob
            cf_value = cf.virtual(ts) if first_cash is None else None
            debt = cf_value.debt(user_shares) if cf_value else None
            if debt is not None:
                last_cf_debt = debt
                health = cap / debt if debt else float("inf")
                minimum_health = min(minimum_health, health)
                if debt > cap and first_liq is None:
                    first_liq = ob
            path.append({"block": b, "timestamp": ts, "oracle_price_raw": price,
                         "max_healthy_debt_raw": cap, "counterfactual_debt_raw": debt,
                         "passive_debt_raw": passive, "counterfactual_cash_raw": cf_value.cash if cf_value else None,
                         "counterfactual_borrow_apr": instantaneous_rate(cf_value.target, cf_value.supply, cf_value.borrow) * YEAR / WAD if cf_value else None,
                         "rate_at_target_wad": cf_value.target if cf_value else None})
        final = path[-1]
        result.update({"end_timestamp": final["timestamp"], "end_utc": iso(final["timestamp"]),
                       "debt_exit_raw": final["counterfactual_debt_raw"],
                       "passive_debt_exit_raw": final["passive_debt_raw"],
                       "incremental_interest_raw": None if final["counterfactual_debt_raw"] is None else final["counterfactual_debt_raw"] - principal,
                       "passive_interest_raw": final["passive_debt_raw"] - principal,
                       "first_liquidatable_block": first_liq["block"] if first_liq else None,
                       "first_liquidatable_timestamp": first_liq["timestamp"] if first_liq else None,
                       "first_liquidatable_utc": iso(first_liq["timestamp"]) if first_liq else None,
                       "first_cashflow_infeasible_block": first_cash["block"] if first_cash else None,
                       "first_cashflow_infeasible_timestamp": first_cash["timestamp"] if first_cash else None,
                       "first_cashflow_infeasible_reason": cash_reason,
                       "first_cashflow_infeasible_tx": first_cash["tx_hash"] if first_cash else None,
                       "passive_liquidatable": passive_liq is not None,
                       "passive_first_liquidatable_block": passive_liq["block"] if passive_liq else None,
                       "counterfactual_feasible": first_cash is None and first_liq is None,
                       "counterfactual_external_flow_consistent": first_cash is None,
                       "liquidation_path_clear": first_liq is None,
                       "health_path_complete": first_cash is None,
                       "health_checked_through_block": max(p["block"] for p in path if p["counterfactual_debt_raw"] is not None),
                       "minimum_health_factor_checked": minimum_health if math.isfinite(minimum_health) else None,
                       "historical_cash_trough_raw": cash_trough,
                       "health_observations": len(path),
                       "health_grid_scope": ("every Ethereum block end state; exact timestamp/NAV and event-complete Chainlink answers; intrablock health not modeled"
                                             if self.state_index is not None else
                                             "entry, entry+1, exit, hourly, every market event and predecessor; oracle/all-block refinement pending"),
                       "external_flow_assumption": "Historical external asset amounts and ordering fixed; shares recomputed in asset mode; no behavioral response or external collateral-health model",
                       "external_liquidations_in_window": sum(e["name"] == "liquidate" for e in events),
                       "entry_debt_shares_raw": user_shares})
        if include_path:
            result["path"] = path
        return result

    def max_safe(self, entry_block, shares_wei, end_block, market_id, include_path=False):
        """Hindsight maximum surviving checked observations and fixed cash flows."""
        cap = next(c for c in self.entry_candidates(entry_block, shares_wei) if c["market_id"] == market_id)
        maximum = self.simulate(entry_block, shares_wei, end_block, market_id)
        if maximum["counterfactual_feasible"]:
            out = self.simulate(entry_block, shares_wei, end_block, market_id, include_path=include_path) if include_path else maximum
        else:
            low, high = 0, min(cap["debt_initial_raw"], maximum["historical_cash_trough_raw"])
            # A one-millionth loan-token bracket is far below reported cents.
            tolerance = 10 ** max(0, cap["debt_decimals"] - 6)
            high_result = self.simulate(entry_block, shares_wei, end_block, market_id, initial_debt_raw=high)
            if high_result["counterfactual_feasible"]:
                low = high
            while high - low >= tolerance:
                mid = (low + high + 1) // 2
                result = self.simulate(entry_block, shares_wei, end_block, market_id, initial_debt_raw=mid)
                if result["counterfactual_feasible"]:
                    low = mid
                else:
                    high = mid - 1
            out = self.simulate(entry_block, shares_wei, end_block, market_id, initial_debt_raw=low, include_path=include_path)
        out["hindsight_bound"] = True
        out["safe_definition"] = "No liquidation on checked path and no impossible historical external asset flow; not a prospective guarantee"
        out["safe_debt_resolution_raw"] = 10 ** max(0, cap["debt_decimals"] - 6)
        out["protocol_max_debt_initial_raw"] = cap["debt_initial_raw"]
        return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--prepare-oracles", action="store_true")
    parser.add_argument("--entry", type=int)
    parser.add_argument("--end", type=int, default=LAST)
    parser.add_argument("--shares-wei", type=int, default=100000 * WAD)
    args = parser.parse_args()
    if args.prepare:
        prepare_events()
    if args.prepare_oracles:
        prepare_oracles()
    engine = FinancingEngine()
    if args.validate:
        samples = sorted({LAST, 24510000, 25000000, 25500000, 26000000} |
                         {m["creationBlockNumber"] for m in engine.markets})
        for b in samples:
            engine.snapshot(b)
        result = {"event_count": len(engine.events), "exact_integer_event_replay_passed": True,
                  "snapshot_blocks": samples, "snapshot_state_equal": True}
        dump("validation.json", result)
        print(json.dumps(result, indent=2))
        annual_count = oracle_count = 0
        for (b, mid), row in engine.annual.items():
            state = engine.actual_state(b, mid, timestamp=int(row["timestamp"]))
            values = {"supply_raw": state.supply, "borrow_raw": state.borrow,
                      "borrow_shares_raw": state.borrow_shares,
                      "rate_at_target_per_second_wad": state.target}
            if not all(int(row[k]) == v for k, v in values.items()):
                raise AssertionError(("Annual state", b, mid))
            annual_count += 1
            if engine.state_index is not None:
                expected = engine.oracle_price(b, mid, engine.state_index.number("chi", b))
                if expected != int(row["oracle_price_raw"]):
                    raise AssertionError(("Annual oracle", b, mid))
                oracle_count += 1
        dump("annual_state_validation.json", {"annual_states_compared": annual_count,
                                               "fields": list(values), "all_exact": True})
        if oracle_count:
            dump("oracle_validation.json", {"hourly_oracle_comparisons": oracle_count,
                                             "all_exact": True, "migration_boundary_checks": True})
        from scripts.morpho_collect import MARKET_TYPE
        now = engine.header(LAST)["timestamp"]
        checks = []
        for m in engine.markets:
            mid = m["marketId"]
            stored = engine.actual_state(LAST, mid, virtual=False)
            calls, cases = [], []
            for util in [0, 50, 90, 95, 100]:
                for seconds in [12, 3600, 86400, 30 * 86400]:
                    sa = 1000000 * 10 ** m["loanAsset"]["decimals"]
                    ba = sa * util // 100
                    hypothetical = [sa, 1, ba, 1, now - seconds, 0]
                    calls.append(mc_call(IRM, "borrowRateView(" + PARAM_TYPE + "," + MARKET_TYPE + ")",
                                         [PARAM_TYPE, MARKET_TYPE], [m["params"], hypothetical]))
                    cases.append({"market_id": mid, "utilization": util / 100, "elapsed_seconds": seconds,
                                  "supply_raw": sa, "borrow_raw": ba, "stored_target_wad": stored.target,
                                  "expected_rate": irm_rate(stored.target, sa, ba, seconds)[0]})
            vals, raw = multicall(engine.rpc, calls, LAST)
            for case, (_, raw_value) in zip(cases, vals):
                actual = decode(["uint256"], raw_value)[0]
                if actual != case["expected_rate"]:
                    raise AssertionError(("Counterfactual IRM", case, actual))
                checks.append({**case, "deployed_rate": actual, "exact_match": True})
            dump("irm_hypothetical_" + mid[2:10] + ".json", {"block": LAST, "aggregate3_return": raw, "checks": cases})
        dump("counterfactual_irm_validation.json", {"block": LAST, "checks": checks, "all_exact": True})
        print(json.dumps({"annual_state_checks": annual_count, "annual_oracle_checks": oracle_count,
                          "counterfactual_irm_checks": len(checks)}, indent=2))
    if args.entry:
        rows = []
        for candidate in engine.entry_candidates(args.entry, args.shares_wei):
            rows.append(engine.simulate(args.entry, args.shares_wei, args.end, candidate["market_id"]))
        dump(f"example_{args.entry}_{args.end}.json", rows)
        print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
