"""Measure public Ethereum DAI/USDS redemption for native USDC at UTC day-end."""

import argparse
import csv
import json
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata


REGISTRY = json.loads((ROOT / "data/raw/sky_chainlog.json").read_text())
CORE = REGISTRY["MCD_LITE_PSM_USDC_A"]
WRAPPER = REGISTRY["WRAPPER_USDS_LITE_PSM_USDC_A"]
POCKET = REGISTRY["MCD_LITE_PSM_USDC_A_POCKET"]
OLD = REGISTRY["MCD_PSM_USDC_A"]
OLD_JOIN = REGISTRY["MCD_JOIN_PSM_USDC_A"]
VAT = REGISTRY["MCD_VAT"]
DAI = REGISTRY["MCD_DAI"]
USDS = REGISTRY["USDS"]
USDC = REGISTRY["USDC"]
DAI_JOIN = REGISTRY["MCD_JOIN_DAI"]
USDS_JOIN = REGISTRY["USDS_JOIN"]
CONVERTER = REGISTRY["DAI_USDS"]
CURVE = "0xbEbc44782C7dB0a1A60Cb6Fe97d0b483032FF1C7"
OLD_ILK = b"PSM-USDC-A".ljust(32, b"\0")
WAD, RAY, SCALE, HALTED = 10**18, 10**27, 10**12, 2**256 - 1
ACTIVATION = 20_770_191
MIGRATION = 20_914_143
MIGRATION_TX = "0x0e0dfb0127bda1451386c530c99db25fc3c6373daba1bd96feb16a8a0d18da55"
DIRECTORY = ROOT / "data/history/psm-usdc-redemption"
FIGURE = ROOT / "figures/psm_usdc_redemption_history.png"


def identity(rpc, block):
    links = [
        (WRAPPER, "psm()", CORE), (WRAPPER, "pocket()", POCKET),
        (CORE, "pocket()", POCKET), (CORE, "gem()", USDC), (CORE, "dai()", DAI),
        (CORE, "daiJoin()", DAI_JOIN), (WRAPPER, "usdsJoin()", USDS_JOIN),
        (WRAPPER, "usds()", USDS), (CONVERTER, "daiJoin()", DAI_JOIN),
        (CONVERTER, "usdsJoin()", USDS_JOIN), (OLD, "gemJoin()", OLD_JOIN),
        (OLD_JOIN, "gem()", USDC), (OLD, "vat()", VAT),
    ]
    calls = [(addr, sig, [], ["address"]) for addr, sig, _ in links]
    calls += [(CURVE, "coins(uint256)", [i], ["address"]) for i in (0, 1)]
    result = rpc.call_many(calls, block=block)
    for value, expected in zip(result, [x[2] for x in links] + [DAI, USDC], strict=True):
        if value != expected.lower():
            raise ValueError(f"Unexpected contract wiring at block {block}: {value}, expected {expected}")
    if rpc.call(USDC, "decimals()", block=block) != 6:
        raise ValueError("Unexpected USDC decimals")
    return {f"{a}.{s}{args or ''}": val for (a, s, args, _), val in zip(calls, result)}


def field(name, to, sig, *args, outputs=("uint256",)):
    return name, (to, sig, list(args), list(outputs))


READS = dict([
    field("pocket", USDC, "balanceOf(address)", POCKET),
    field("allowance", USDC, "allowance(address,address)", POCKET, CORE),
    field("lite_fee", CORE, "tout()"), field("usdc_paused", USDC, "paused()", outputs=("bool",)),
    field("pocket_blocked", USDC, "isBlacklisted(address)", POCKET, outputs=("bool",)),
    field("core_blocked", USDC, "isBlacklisted(address)", CORE, outputs=("bool",)),
    field("old_join_blocked", USDC, "isBlacklisted(address)", OLD_JOIN, outputs=("bool",)),
    field("old_usdc", USDC, "balanceOf(address)", OLD_JOIN), field("old_fee", OLD, "tout()"),
    field("old_urn", VAT, "urns(bytes32,address)", OLD_ILK, OLD, outputs=("uint256",) * 2),
    field("old_ilk", VAT, "ilks(bytes32)", OLD_ILK, outputs=("uint256",) * 5),
    field("vat_live", VAT, "live()"), field("dai_join_live", DAI_JOIN, "live()"),
    field("dai_minter", DAI, "wards(address)", DAI_JOIN),
    field("wrapper_dai_join", VAT, "can(address,address)", WRAPPER, DAI_JOIN),
    field("converter_dai_join", VAT, "can(address,address)", CONVERTER, DAI_JOIN),
    field("wrapper_usds_approval", USDS, "allowance(address,address)", WRAPPER, USDS_JOIN),
    field("converter_usds_approval", USDS, "allowance(address,address)", CONVERTER, USDS_JOIN),
    field("wrapper_dai_approval", DAI, "allowance(address,address)", WRAPPER, CORE),
    field("usds_supply", USDS, "totalSupply()"), field("join_credit", VAT, "dai(address)", USDS_JOIN),
    field("dai_buffer", DAI, "balanceOf(address)", CORE),
    field("curve_usdc", CURVE, "balances(uint256)", 1),
    field("curve_1m", CURVE, "get_dy(int128,int128,uint256)", 0, 1, 1_000_000 * WAD),
])


def units(micro):
    return f"{micro // 10**6}.{micro % 10**6:06d}"


def observe(rpc, block, sample):
    header = rpc.req("eth_getBlockByNumber", [hex(block), False])
    stamp = datetime.fromtimestamp(int(header["timestamp"], 16), UTC)
    state = dict(zip(READS, rpc.call_many(list(READS.values()), block=block), strict=True))
    if None in state.values():
        raise RuntimeError(f"Missing state at block {block}")
    lite = min(state["pocket"], state["allowance"])
    if state["lite_fee"] == HALTED or state["usdc_paused"] or state["pocket_blocked"] or state["core_blocked"]:
        lite = 0

    ink, art = state["old_urn"]
    _, rate, spot, _, dust = state["old_ilk"]
    # Legacy buyGem releases equal amounts of ink and normalized debt; the
    # at-par rate, safety and dust checks make every size up to this bound valid.
    if art and (rate != RAY or spot != RAY or dust != 0 or ink < art):
        raise ValueError(f"Review legacy vault constraints at block {block}")
    legacy = min(state["old_usdc"], ink // SCALE, art // SCALE)
    if not state["vat_live"] or state["usdc_paused"] or state["old_join_blocked"]:
        legacy = 0
    shared = lite + legacy
    lite_par = lite if state["lite_fee"] == 0 else 0
    legacy_par = legacy if state["old_fee"] == 0 else 0
    par = lite_par + legacy_par
    usds_budget = min(state["usds_supply"], state["join_credit"] // RAY) // SCALE
    if not state["dai_join_live"] or not state["dai_minter"]:
        usds_budget = 0
    # Use the wrapper on its only outlet first. The manual converter can then
    # use any remaining LitePSM or legacy inventory, with one common USDS budget.
    wrapper_limit = min(state["wrapper_usds_approval"], state["wrapper_dai_approval"]) // SCALE
    via_wrapper = min(lite_par, wrapper_limit) if state["wrapper_dai_join"] else 0
    converter_limit = state["converter_usds_approval"] // SCALE
    via_converter = min(par - via_wrapper, converter_limit) if state["converter_dai_join"] else 0
    row = dict(date_utc=stamp.date().isoformat(), sample=sample, block=block, block_hash=header["hash"],
               observed_utc=stamp.isoformat(), shared_psm_usdc=units(shared), shared_at_par_usdc=units(par),
               max_existing_usds_at_par_usdc=units(min(usds_budget, via_wrapper + via_converter)),
               lite_available_usdc=units(lite), lite_pocket_usdc=units(state["pocket"]),
               pocket_allowance_raw_6dp=state["allowance"], lite_tout_wad=state["lite_fee"],
               usdc_paused=state["usdc_paused"], lite_pocket_blocklisted=state["pocket_blocked"],
               lite_core_blocklisted=state["core_blocked"], legacy_join_blocklisted=state["old_join_blocked"],
               legacy_available_usdc=units(legacy), legacy_custody_usdc=units(state["old_usdc"]),
               legacy_locked_usdc=units(ink // SCALE), legacy_debt_dai=units(art // SCALE),
               legacy_tout_wad=state["old_fee"], usds_supply=units(state["usds_supply"] // SCALE),
               usds_join_credit_dai=units(state["join_credit"] // RAY // SCALE),
               lite_reverse_dai_buffer=units(state["dai_buffer"] // SCALE),
               curve_3pool_usdc_inventory=units(state["curve_usdc"]),
               curve_3pool_usdc_out_per_1m_dai=units(state["curve_1m"]))
    return row


def pocket_probe(rpc, block, amount):
    """Exercise the exact outbound token transfer with eth_call, without overrides."""
    recipient = "0x0000000000000000000000000000000000000001"
    raw = rpc.s.post(rpc.url, json={
        "jsonrpc": "2.0", "id": 1, "method": "eth_call",
        "params": [{"from": CORE, "to": USDC, "data": calldata(
            "transferFrom(address,address,uint256)", [POCKET, recipient, amount])}, hex(block)],
    }, timeout=20)
    raw.raise_for_status()
    response = raw.json()
    if "result" in response:
        return {"success": int(response["result"], 16) == 1}
    error = response["error"]
    if error["code"] != 3:
        raise RuntimeError(f"Unexpected RPC failure in transfer probe: {error['code']}")
    return {"success": False, "revert": error["message"]}


def plot(rows):
    dates = [datetime.fromisoformat(row["observed_utc"]) for row in rows]
    total = [float(row["shared_psm_usdc"]) / 1e9 for row in rows]
    ceiling = [float(row["max_existing_usds_at_par_usdc"]) / 1e9 for row in rows]
    fig, ax = plt.subplots(figsize=(10.8, 5.35), layout="constrained")
    ax.fill_between(dates, 0, total, color="#d1e9eb")
    ax.plot(dates, total, color="#116572", linewidth=1.7, label="USDC available across Sky’s PSMs")
    ax.plot(dates, ceiling, color="#a14627", linewidth=1.22, linestyle=(0, (4, 3)),
            label="USDC redeemable at par using existing USDS¹")
    ax.scatter(dates[-1], total[-1], color="#116572", s=28, zorder=4)
    ax.annotate(f"{total[-1]:.2f}bn", (dates[-1], total[-1]), xytext=(8, 6),
                textcoords="offset points", color="#116572", weight="bold")
    ax.set_title("USDC available to USDS and DAI holders on Ethereum", loc="left", weight="bold", pad=37)
    ax.set_ylabel("Billion USDC")
    ax.set_ylim(bottom=0)
    ax.set_xlim(dates[0] - timedelta(days=8), dates[-1] + timedelta(days=30))
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=.24)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.005), ncol=2, frameon=False, borderaxespad=0)
    fig.supxlabel("¹ Limited by Ethereum USDS supply, adapter credit and zero-fee PSM reserves.\n"
                  f"Ethereum archive state at UTC day-end. Final observation {dates[-1]:%d %b %Y, %H:%M UTC}.",
                  x=.07, ha="left", fontsize=9, color="#43535b")
    fig.savefig(FIGURE, dpi=185, bbox_inches="tight")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end-block", type=int, help="Snapshot block (defaults to finalized).")
    end_arg = parser.parse_args().end_block
    rpc = ResearchRpc(timeout=60)
    rpc.verify_chain()
    finalized = int(rpc.req("eth_getBlockByNumber", ["finalized", False])["number"], 16)
    end = end_arg or finalized
    if not MIGRATION <= end <= finalized:
        raise ValueError("Choose a finalized block after the final migration")
    wiring = identity(rpc, end)
    identity(rpc, ACTIVATION)
    boundaries = {}
    for key, n in [("usds_activation", ACTIVATION), ("migration_before", MIGRATION - 1),
                   ("migration_after", MIGRATION), ("snapshot", end)]:
        boundaries[key] = observe(rpc, n, key)
    if rpc.call(USDS, "totalSupply()", block=ACTIVATION - 1) != 0:
        raise ValueError("Unexpected initial USDS supply")
    receipt = rpc.req("eth_getTransactionReceipt", [MIGRATION_TX])
    if int(receipt["blockNumber"], 16) != MIGRATION or int(receipt["status"], 16) != 1:
        raise ValueError("Migration receipt check failed")
    last_state = boundaries["snapshot"]
    amount = min(rpc.call(USDC, "balanceOf(address)", [POCKET], block=end),
                 last_state["pocket_allowance_raw_6dp"])
    transferable = not any(last_state[k] for k in ("usdc_paused", "lite_pocket_blocklisted", "lite_core_blocklisted"))
    if not transferable:
        amount = 0
    probes = {"limit_micro_usdc": amount, "at_limit": pocket_probe(rpc, end, amount),
              "one_micro_usdc_above_limit": pocket_probe(rpc, end, amount + 1)}
    if probes["at_limit"]["success"] != transferable or probes["one_micro_usdc_above_limit"]["success"]:
        raise ValueError("USDC simulation disagrees with the pocket transfer boundary")

    rows = []
    day = date.fromisoformat(boundaries["usds_activation"]["date_utc"])
    last = date.fromisoformat(boundaries["snapshot"]["date_utc"])
    while day < last:
        cutoff = int(datetime.combine(day, time(23, 59, 59), UTC).timestamp())
        n = rpc.block_at(cutoff)
        row = observe(rpc, n, "utc_close")
        if row["date_utc"] != str(day) or not rpc.timestamp(n) <= cutoff < rpc.timestamp(n + 1):
            raise ValueError(f"Invalid UTC close block for {day}")
        rows.append(row)
        day += timedelta(days=1)
    rows.append(boundaries["snapshot"])
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    with (DIRECTORY / "daily.csv").open("w", newline="") as dest:
        writer = csv.DictWriter(dest, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    evidence = dict(chain_id=1, observations=len(rows), contract_links=wiring, migration_tx=MIGRATION_TX,
                    key_observations=boundaries, final_usdc_transfer_tests=probes,
                    shared_psm_usdc="USDC output at each public protocol route’s configured fee; count the shared LitePSM pocket once.",
                    shared_at_par_usdc="Output capacity of those routes with a zero outbound fee.",
                    max_existing_usds_at_par_usdc="At-par reserve capped by outstanding mainnet USDS and internal DAI credit of UsdsJoin. Assumes a funded, approved, eligible caller; includes USDS held by contracts.",
                    market_comparison="Direct Curve 3pool get_dy for one million DAI, fees included, gas excluded. Distinct market quote outside the PSM totals.",
                    units="USDC amounts and the displayed DAI and USDS balances have six decimal places. Allowance is raw USDC units. A tout of 10^18 equals a 100% fee.")
    (DIRECTORY / "contract_checks.json").write_text(json.dumps(evidence, indent=2) + "\n")
    plot(rows)
    print(f"{len(rows)} Ethereum observations through {rows[-1]['observed_utc']}", flush=True)


if __name__ == "__main__":
    main()
