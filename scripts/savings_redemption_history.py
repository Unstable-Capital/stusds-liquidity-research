"""Compare native Ethereum sUSDS and stUSDS redemptions on the PSM study's block grid."""

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from eth_abi import decode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.psm_usdc_redemption_history import DIRECTORY, observe as observe_psm
from scripts.sky_collect import C, ILK, MORPHO, RAY, WAD, YEAR, rpow, topic


FIRST_DEPOSIT = {"SUSDS": 20_770_669, "STUSDS": 23_517_637}
VAULT_COLUMNS = [
    "shares", "assets_usds", "wallet_usds", "pending_yield_usds", "max_global_usds",
    "usds_per_share", "supply_apy_pct",
]


def value(raw, scale=WAD):
    whole, fraction = divmod(raw, scale)
    return f"{whole}.{fraction:0{len(str(scale)) - 1}d}"


def rate_pct(ray):
    with localcontext() as ctx:
        ctx.prec = 50
        return f"{100 * ((Decimal(ray) / RAY) ** YEAR - 1):.6f}"


def vault_state(rpc, token, block, timestamp):
    keys = VAULT_COLUMNS + (["sky_debt_usds", "auction_principal_usds", "borrow_apy_pct"] if token == "STUSDS" else [])
    if block < FIRST_DEPOSIT[token]:
        return dict.fromkeys(keys)
    vault = C[token]
    def read(to, signature, args=(), outputs=("uint256",)):
        return to, signature, list(args), list(outputs)
    spec = {
        "impl": read(vault, "getImplementation()", outputs=["address"]),
        "asset": read(vault, "asset()", outputs=["address"]),
        "supply": read(vault, "totalSupply()"), "assets": read(vault, "totalAssets()"),
        "wallet": read(C["USDS"], "balanceOf(address)", [vault]), "chi": read(vault, "chi()"),
        # convertToAssets(RAY) gives the exact accrued ray-scale exchange rate.
        "accrued_chi": read(vault, "convertToAssets(uint256)", [RAY]),
        "dripped_chi": read(vault, "drip()"),
        "supply_rate": read(vault, "ssr()" if token == "SUSDS" else "str()"),
        "holder": read(vault, "balanceOf(address)", [MORPHO]),
        "max_shares": read(vault, "maxRedeem(address)", [MORPHO]),
        "max_assets": read(vault, "maxWithdraw(address)", [MORPHO]),
    }
    if token == "STUSDS":
        spec.update(vat=read(C["MCD_VAT"], "ilks(bytes32)", [ILK], ["uint256"] * 5),
                    jug=read(C["MCD_JUG"], "ilks(bytes32)", [ILK], ["uint256"] * 2),
                    dripped_rate=read(C["MCD_JUG"], "drip(bytes32)", [ILK]),
                    base=read(C["MCD_JUG"], "base()"), due=read(C["LOCKSTAKE_CLIP"], "Due()"))
    x = dict(zip(spec, rpc.call_many(list(spec.values()), block=block), strict=True))
    if None in x.values() or x["asset"] != C["USDS"].lower() or x["impl"] != C[token + "_IMP"].lower():
        raise ValueError(f"Unexpected or missing {token} implementation at {block}")
    chi = x["accrued_chi"]
    asset_rad = x["supply"] * chi
    pending = x["assets"] - x["supply"] * x["chi"] // RAY
    if x["dripped_chi"] != chi or x["assets"] != asset_rad // RAY or x["wallet"] + pending < x["assets"]:
        raise ValueError(f"{token} cash after accrual did not cover its share claims at {block}")
    free_rad = asset_rad
    extra = {}
    if token == "STUSDS":
        art, stored_rate, *_ = x["vat"]
        duty, last = x["jug"]
        # The view quotes duty, whereas redeem calls Jug.drip (base + duty).
        if x["base"] != 0:
            raise ValueError(f"Review the Jug base-rate change at {block}")
        rate = rpow(duty, timestamp - last) * stored_rate // RAY
        if rate != x["dripped_rate"]:
            raise ValueError(f"Jug.drip disagrees with accrued debt at {block}")
        debt_rad = art * rate
        free_rad = max(0, asset_rad - debt_rad - x["due"])
        extra = dict(sky_debt_usds=value(debt_rad // RAY), auction_principal_usds=value(x["due"] // RAY),
                     borrow_apy_pct=rate_pct(duty))
    if x["max_assets"] != min(x["holder"] * chi // RAY, free_rad // RAY):
        raise ValueError(f"{token} maxWithdraw mismatch at {block}")
    if x["max_shares"] != min(x["holder"], free_rad // chi if chi else 0):
        raise ValueError(f"{token} maxRedeem mismatch at {block}")
    return dict(shares=value(x["supply"]), assets_usds=value(x["assets"]), wallet_usds=value(x["wallet"]),
                pending_yield_usds=value(pending), max_global_usds=value(free_rad // RAY),
                usds_per_share=value(chi // 10**9), supply_apy_pct=rate_pct(x["supply_rate"]), **extra)


def observe(rpc, baseline):
    n = int(baseline["block"])
    time = datetime.fromisoformat(baseline["observed_utc"])
    row = {k: baseline[k] for k in ["date_utc", "sample", "block", "block_hash", "observed_utc", "shared_at_par_usdc"]}
    for token in FIRST_DEPOSIT:
        row.update({token.lower() + "_" + k: v for k, v in vault_state(rpc, token, n, int(time.timestamp())).items()})
    return row


def simulate(rpc, token, shares, block):
    tx = {"from": MORPHO, "to": C[token], "data": calldata("redeem(uint256,address,address)", [shares, MORPHO, MORPHO])}
    params = [tx, hex(block)]
    response = rpc.s.post(rpc.url, json={"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": params}, timeout=30)
    response.raise_for_status()
    payload = response.json()
    max_shares = rpc.call(C[token], "maxRedeem(address)", [MORPHO], block=block)
    expected = rpc.call(C[token], "previewRedeem(uint256)", [shares], block=block)
    success = "result" in payload
    if max_shares >= shares:
        if not success or int(payload["result"], 16) != expected:
            raise ValueError(f"{token} redemption did not pay its preview")
    elif success or "insufficient-unused-funds" not in payload.get("error", {}).get("message", ""):
        raise ValueError(f"Unexpected {token} redemption result")
    return {"requested_shares": value(shares), "max_owner_shares": value(max_shares), "preview_usds": value(expected),
            "paid_usds": value(int(payload["result"], 16)) if success else None,
            "rpc_params": params, "response": payload}


def plot(rows):
    fig, axes = plt.subplots(2, 1, figsize=(10.4, 6.8), sharex=True, layout="constrained")
    for ax, token, scale, unit, comparison, label in [
        (axes[0], "susds", 1e9, "Billions", "shared_at_par_usdc", "USDC available at par in Sky PSMs"),
        (axes[1], "stusds", 1e6, "Millions", "stusds_assets_usds", "Accrued USDS value of all stUSDS shares"),
    ]:
        observations = [r for r in rows if r[token + "_max_global_usds"]]
        dates = [datetime.fromisoformat(r["observed_utc"]) for r in observations]
        limit = [float(r[token + "_max_global_usds"]) / scale for r in observations]
        ax.plot(dates, [float(r[comparison]) / scale for r in observations], lw=1.4, color="#a65232", label=label)
        ax.fill_between(dates, 0, limit, color="#cee7e5")
        ax.plot(dates, limit, color="#086771", lw=1.5, label="USDS redeemable from the vault")
        ax.set_title("sUSDS savings" if token == "susds" else "stUSDS funding for SKY-backed loans",
                     loc="left", weight="bold", fontsize=12)
        ax.set_ylabel(unit + " of tokens")
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=.22)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(loc="upper left", fontsize=9, frameon=False)
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    fig.suptitle("How much USDS could shareholders redeem on Ethereum?", size=16, weight="bold")
    fig.supxlabel("Daily Ethereum archive observations from each vault’s first deposit.\n"
                  f"Final comparison at {rows[-1]['observed_utc'][:16].replace('T', ' ')} UTC.",
                  x=.075, ha="left", size=9, color="#405459")
    fig.savefig(ROOT / "figures/susds_stusds_redemption_history.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check-block", type=int, required=True, help="Additional finalized block for live redemption checks")
    n = p.parse_args().check_block
    rpc = ResearchRpc()
    rpc.verify_chain()
    baseline = list(csv.DictReader((DIRECTORY / "daily.csv").open()))
    finalized = int(rpc.req("eth_getBlockByNumber", ["finalized", False])["number"], 16)
    if not int(baseline[-1]["block"]) <= n <= finalized:
        raise ValueError("Use a finalized comparison block at or after the PSM study")
    for key, first in FIRST_DEPOSIT.items():
        if rpc.call(C[key], "totalSupply()", block=first - 1) != 0 or not rpc.call(C[key], "totalSupply()", block=first):
            raise ValueError(f"First share issuance block mismatch for {key}")
    rows = [observe(rpc, day) for day in baseline]
    latest = observe(rpc, observe_psm(rpc, n, "additional_finalized_check"))
    keeper = C["STUSDS_RATE_SETTER"]
    rates = {s: rpc.call(keeper, s + "()", out_types=t, block=n) for s, t in [
        ("strCfg", ["uint16"] * 3), ("dutyCfg", ["uint16"] * 3), ("tau", ["uint64"]), ("toc", ["uint128"])]}
    rates["registry"] = {k: rpc.call(C["STUSDS_VALUE_REGISTRY"], "getValue(bytes32)", [k.encode().ljust(32, b"\0")],
                                     out_types=["int256"], block=n) for k in
                         ["STUSDS_OPT_UTIL_WAD", "STUSDS_AVG_UTILIZATION_HOURS", "STUSDS_TIME_DRIFT_SPEED_WAD", "STUSDS_KEEPER_ENABLED"]}
    rates["last_update_utc"] = datetime.fromtimestamp(rates["toc"], UTC).isoformat()
    update_block = rpc.block_at(rates["toc"])
    events = rpc.req("eth_getLogs", [{"address": keeper, "fromBlock": hex(update_block), "toBlock": hex(update_block),
                                      "topics": [topic("Set(uint256,uint256,uint256,uint256)")]}])
    if len(events) != 1:
        raise ValueError("Could not identify the rate setter's latest update")
    event = events[0]
    supply_bps, borrow_bps, _, _ = decode(["uint256"] * 4, bytes.fromhex(event["data"][2:]))
    if [supply_bps, borrow_bps] != [Decimal(latest["stusds_" + k]) * 100 for k in ["supply_apy_pct", "borrow_apy_pct"]]:
        raise ValueError("Latest executed rates differ from the vault or borrower rates")
    rates["latest_set"] = {"block": update_block, "transaction": event["transactionHash"],
                           "supply_bps": supply_bps, "borrow_bps": borrow_bps}
    full = rpc.call(C["SUSDS"], "balanceOf(address)", [MORPHO], block=n)
    report = {"chain_id": 1, "matched_psm_blocks": len(rows), "first_deposit_blocks": FIRST_DEPOSIT,
              "matched_snapshot": rows[-1], "additional_snapshot": latest, "setter": rates,
              "first_leg_probes": {key: simulate(rpc, token, quantity, n) for key, token, quantity in [
                  ("sUSDS_one_share", "SUSDS", WAD), ("sUSDS_full_holder_balance", "SUSDS", full), ("stUSDS_one_share", "STUSDS", WAD)]},
              "scope": "Aggregate USDS payable for outstanding shares, before any further USDC swap. Blank stUSDS dates precede its first deposit. Cash is USDS held before the vault accrues pending yield. Each sample is an end-of-block state."}
    with (DIRECTORY / "vaults_daily.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    (DIRECTORY / "vaults_snapshot.json").write_text(json.dumps(report, indent=2) + "\n")
    plot(rows)
    print(f"{len(rows)} matched Ethereum blocks; latest check {latest['observed_utc']}")


if __name__ == "__main__":
    main()
