"""Chart immediately redeemable amounts against outstanding Ethereum USDS and vault claims."""

import argparse
import csv
import json
import sys
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal, ROUND_DOWN, localcontext
from math import ceil, log10
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, PercentFormatter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.research_rpc import ResearchRpc
from common.rpc import calldata
from scripts.psm_usdc_redemption_history import (
    ACTIVATION, CORE, POCKET, USDC, USDS, WRAPPER, identity, observe as observe_psm, pocket_probe,
)
from scripts.savings_redemption_history import C, FIRST_DEPOSIT, MORPHO, WAD, observe as observe_vaults, simulate


MICRO = Decimal("0.000001")
WEI = Decimal("1e-18")
ROUTES = [
    ("usds", "USDS → USDC", "usds_outstanding", "psm_par_reserves_usdc", 1e9, "Billions"),
    ("susds", "sUSDS → USDS", "susds_claims_usds", "susds_redeemable_usds", 1e9, "Billions"),
    ("stusds", "stUSDS → USDS", "stusds_claims_usds", "stusds_redeemable_usds", 1e6, "Millions"),
]


def percent(numerator, denominator):
    if denominator:
        return (100 * numerator / denominator).quantize(Decimal("0.00000001"))
    return None


def as_usdc(units):
    return units.quantize(MICRO, rounding=ROUND_DOWN)


def observe(rpc, block):
    psm = observe_psm(rpc, block, "coverage")
    vaults = observe_vaults(rpc, psm)
    calls = [(USDS, "totalSupply()", [], ["uint256"])]
    calls.extend((USDS, "balanceOf(address)", [C[token]], ["uint256"]) for token in FIRST_DEPOSIT)
    supply, savings_wallet, staking_wallet = [Decimal(v) / WAD for v in rpc.call_many(calls, block=block)]
    outside = supply - savings_wallet - staking_wallet
    reserves = Decimal(psm["shared_at_par_usdc"])
    output = Decimal(psm["max_existing_usds_at_par_usdc"])
    outside_output = min(as_usdc(outside), output)
    if as_usdc(supply) != Decimal(psm["usds_supply"]) or not 0 <= output <= min(supply, reserves) or outside < 0:
        raise ValueError(f"Inconsistent USDS supply or PSM output at block {block}")
    row = {k: psm[k] for k in ("date_utc", "observed_utc", "block", "block_hash")}
    row.update(usds_outstanding=supply, psm_par_reserves_usdc=reserves, usds_redeemable_usdc=output,
               usds_coverage_pct=percent(output, supply), psm_reserve_to_usds_supply_pct=percent(reserves, supply),
               usds_outside_two_vaults=outside, outside_vaults_redeemable_usdc=outside_output,
               outside_vaults_coverage_pct=percent(outside_output, outside),
               psm_reserve_to_outside_vaults_pct=percent(reserves, outside))
    for token, wallet in (("susds", savings_wallet), ("stusds", staking_wallet)):
        row[token + "_wallet_usds"] = wallet
        present = vaults[token + "_shares"] is not None
        shares, claims, payable = [Decimal(vaults[token + "_" + field]) if present else None
                                   for field in ("shares", "assets_usds", "max_global_usds")]
        if present and (not 0 <= payable <= claims or Decimal(vaults[token + "_wallet_usds"]) != wallet):
            raise ValueError(f"Inconsistent {token} balance or claims at {block}")
        row[token + "_shares"] = shares
        row[token + "_claims_usds"] = claims
        row[token + "_redeemable_usds"] = payable
        row[token + "_coverage_pct"] = percent(payable, claims)
    debt, auction = [vaults["stusds_" + k] for k in ("sky_debt_usds", "auction_principal_usds")]
    row["stusds_sky_loan_debt_usds"] = Decimal(debt) if debt is not None else None
    row["stusds_auction_principal_usds"] = Decimal(auction) if auction is not None else None
    if debt is not None:
        free = max(0, row["stusds_claims_usds"] - Decimal(debt) - Decimal(auction))
        if abs(free - row["stusds_redeemable_usds"]) > 2 * WEI:
            raise ValueError(f"SKY loan debt, auctions and free capacity did not reconcile at {block}")
    # Fixed point keeps micro-unit amounts and very small positive withdrawals readable in CSVs.
    return {k: format(v, "f") if isinstance(v, Decimal) else v for k, v in row.items()}


def last_block_at(rpc, when):
    timestamp = int(when.timestamp())
    block = rpc.block_at(timestamp)
    if not rpc.timestamp(block) <= timestamp < rpc.timestamp(block + 1):
        raise ValueError(f"Block {block} did not bracket {when}")
    return block


def collect(rpc, end):
    finish = datetime.fromtimestamp(rpc.timestamp(end), UTC)
    day = datetime.fromtimestamp(rpc.timestamp(ACTIVATION), UTC).date()
    daily = []
    while day < finish.date():
        cutoff = datetime.combine(day + timedelta(days=1), time.min, UTC) - timedelta(seconds=1)
        row = observe(rpc, last_block_at(rpc, cutoff))
        if row["date_utc"] != day.isoformat():
            raise ValueError(f"Missing daily close for {day}")
        daily.append(dict(sample="utc_close", **row))
        day += timedelta(days=1)
    latest = dict(sample="finalized_snapshot", **observe(rpc, end))
    hourly = [dict(sample="hourly", **observe(rpc, last_block_at(rpc, finish - timedelta(hours=h))))
              for h in range(7 * 24, 0, -1)]
    return daily + [latest], hourly + [latest]


def snapshot_checks(rpc, row):
    n = row["block"]
    identity(rpc, n)
    pocket = rpc.call(USDC, "balanceOf(address)", [POCKET], block=n)
    allowance = rpc.call(USDC, "allowance(address,address)", [POCKET, CORE], block=n)
    limit = min(pocket, allowance)
    checks = [(USDC, "paused()", [], ["bool"])]
    checks.extend((USDC, "isBlacklisted(address)", [addr], ["bool"])
                  for addr in (POCKET, CORE, "0x0000000000000000000000000000000000000001"))
    restrictions = rpc.call_many(checks, block=n)
    if None in restrictions:
        raise ValueError("Missing USDC transfer restrictions")
    exact, above = [pocket_probe(rpc, n, size) for size in (limit, limit + 1)]
    if exact["success"] != (not any(restrictions)) or above["success"]:
        raise ValueError("Pocket transfer tests disagree with its balance and allowance")
    probes = {}
    for token in FIRST_DEPOSIT:
        held = rpc.call(C[token], "balanceOf(address)", [MORPHO], block=n)
        if held:
            shares = held if token == "SUSDS" else min(WAD, held)
            probes[token] = simulate(rpc, token, shares, n)
    # This address has previously approved the public USDS wrapper. Use its real state.
    caller = "0x25a1f2861a6853688045eb1e956ca15cae8b0e64"
    outbound_fee = rpc.call(WRAPPER, "tout()", block=n)
    wrapper_test = None
    if outbound_fee == 0 and Decimal(row["usds_redeemable_usdc"]) >= 1:
        balance, approved = rpc.call_many([(USDS, "balanceOf(address)", [caller], ["uint256"]),
                                          (USDS, "allowance(address,address)", [caller, WRAPPER], ["uint256"])], block=n)
        if min(balance, approved) >= WAD:
            tx = dict(to=WRAPPER, data=calldata("buyGem(address,uint256)", [caller, 10**6]))
            tx["from"] = caller
            result = rpc.req("eth_call", [tx, hex(n)])
            if not result or int(result, 16) != WAD:
                raise ValueError("Public wrapper did not exchange one USDS for one USDC")
            wrapper_test = {"rpc_params": [tx, hex(n)], "returned_usds_paid_wei": result}
    return {"litepsm_pocket": POCKET, "core": CORE, "usdc_token": USDC, "wrapper_tout_wad": str(outbound_fee),
            "usdc_transfer_restrictions": dict(zip(("paused", "pocket_blocked", "core_blocked", "recipient_blocked"),
                                                   restrictions, strict=True)),
            "pocket_balance_micro_usdc": str(pocket), "core_allowance_micro_usdc": str(allowance),
            "pocket_limit_micro_usdc": str(limit), "at_limit": exact, "one_micro_above_limit": above,
            "wrapper_one_usdc": wrapper_test, "vault_redeems": probes}


def plot(rows, image_path, recent):
    navy, teal, purple, ochre = "#233953", "#08766F", "#9E4376", "#AD641B"
    dates = [datetime.fromisoformat(r["observed_utc"]) for r in rows]
    fig, axes = plt.subplots(3, 2, figsize=(12.5, 8.55), sharex=True, width_ratios=[1.35, 1])
    fig.subplots_adjust(left=.084, right=.96, top=.837, bottom=.133, wspace=.18, hspace=.46)
    title = "Sky redemption capacity over the past week" if recent else "Sky redemption capacity since USDS launched"
    fig.text(.084, .957, title, color=navy, fontsize=21, weight="bold")
    fig.text(.084, .916, "Outstanding claims and immediately payable amounts on Ethereum", color=navy, fontsize=12)
    handles = [Line2D([], [], lw=2, color=navy, ls=(0, (4, 2)), label="Outstanding claims"),
               Line2D([], [], lw=2.5, color=teal, label="PSM reserve / vault withdrawals"),
               Line2D([], [], lw=1.6, color=ochre, ls="-.", label="USDS outside both vaults"),
               Line2D([], [], lw=1.7, color=purple, ls=":", label="SKY debt + auction principal")]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(.08, .899), frameon=False,
               ncol=4, columnspacing=1.5, handlelength=2.6, borderaxespad=0, fontsize=9)
    for (amount_ax, pct_ax), (key, name, outstanding, payable, scale, unit) in zip(axes, ROUTES, strict=True):
        series = [r for r in rows if r[outstanding]]
        x = [datetime.fromisoformat(r["observed_utc"]) for r in series]
        total = [float(r[outstanding]) / scale for r in series]
        available = [float(r[payable]) / scale for r in series]
        pct = [float(r[key + "_coverage_pct"]) for r in series]
        amount_ax.fill_between(x, available, color="#D4ECE8")
        amount_ax.plot(x, available, color=teal, lw=2.1)
        amount_ax.plot(x, total, color=navy, ls=(0, (4, 2)), lw=1.4)
        if key == "usds":
            amount_ax.plot(x, [float(r["usds_outside_two_vaults"]) / scale for r in series],
                           color=ochre, ls="-.", lw=1.4)
            pct_ax.plot(x, [float(r["outside_vaults_coverage_pct"]) for r in series],
                        color=ochre, ls="-.", lw=1.4, zorder=3)
        if key == "stusds":
            lending = [(float(r["stusds_sky_loan_debt_usds"]) + float(r["stusds_auction_principal_usds"])) / scale
                       for r in series]
            amount_ax.plot(x, lending, color=purple, ls=":", lw=1.9)
        amount_ax.set_title(f"{name}    ·    {unit}", loc="left", color=navy, weight="bold", fontsize=11)
        amount_ax.set_ylim(bottom=0)
        amount_ax.yaxis.set_major_locator(MaxNLocator(nbins=4, min_n_ticks=3))
        pct_ax.fill_between(x, pct, color="#D4ECE8")
        pct_ax.plot(x, pct, color=teal, lw=1.75)
        pct_ax.scatter(x[-1], pct[-1], s=24, color=teal, zorder=3, clip_on=False)
        title = f"Payable share of claims     {pct[-1]:.2f}% at last block"
        if key == "usds":
            net_pct = float(series[-1]["outside_vaults_coverage_pct"])
            title = f"Payable share     all {pct[-1]:.2f}%  ·  outside vaults {net_pct:.1f}%"
        pct_ax.set_title(title, loc="left", color=navy, weight="bold", fontsize=10.5)
        pct_ax.set_ylim(-4, 104)
        pct_ax.set_yticks([0, 25, 50, 75, 100])
        pct_ax.yaxis.set_major_formatter(PercentFormatter(100, decimals=0))
        if recent and key == "stusds" and 0 < max(pct) < 1:
            peak = max(pct)
            digits = ceil(-log10(peak)) + 1
            pct_ax.set_ylim(-.045 * peak, 1.15 * peak)
            pct_ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
            pct_ax.yaxis.set_major_formatter(PercentFormatter(100, decimals=digits))
            pct_ax.set_title(f"Payable share    {pct[-1]:.2f}%  ·  peak {peak:.{digits}f}%",
                             loc="left", color=navy, weight="bold", fontsize=10.5)
        for ax in (amount_ax, pct_ax):
            ax.spines[["top", "right", "left"]].set_visible(False)
            ax.spines["bottom"].set_color("#CED9DC")
            ax.tick_params(length=0, pad=5, colors="#506371", labelsize=8.5)
            ax.grid(axis="y", color="#DEE5E8", lw=.7)
            ax.set_axisbelow(True)
    for ax in axes[-1]:
        if recent:
            ax.xaxis.set_major_locator(mdates.DayLocator())
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
        else:
            ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 5, 9]))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
        ax.set_xlim(dates[0], dates[-1] + (dates[-1] - dates[0]) * .012)
    frequency = "Hourly samples for seven days" if recent else f"UTC daily closes from {dates[0]:%d %b %Y}, plus the final partial day"
    fig.text(.084, .062, f"{frequency}. Finalized block {rows[-1]['block']:,} · {dates[-1]:%d %b %Y, %H:%M UTC}.",
             color=navy, fontsize=9.1)
    fig.text(.084, .035, "USDS and DAI share the at-par USDC reserve. Payable shares are capped at 100%. "
             "Vault claims include accrued yield.", color="#506371", fontsize=8.7)
    fig.savefig(image_path, dpi=180, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end-block", type=int, help="Finalized Ethereum snapshot block. Defaults to the latest finalized block.")
    args = parser.parse_args()
    rpc = ResearchRpc(timeout=60)
    rpc.verify_chain()
    finalized = int(rpc.req("eth_getBlockByNumber", ["finalized", False])["number"], 16)
    end = args.end_block or finalized
    if not FIRST_DEPOSIT["STUSDS"] < end <= finalized:
        raise ValueError("Choose a finalized block after stUSDS first issued shares")
    with localcontext() as ctx:
        ctx.prec = 70
        daily, hourly = collect(rpc, end)
        checks = snapshot_checks(rpc, daily[-1])
    day = daily[-1]["date_utc"]
    directory = ROOT / "data/history" / f"redemption-coverage-{day}"
    directory.mkdir(parents=True, exist_ok=True)
    for name, rows in (("daily", daily), ("hourly", hourly)):
        with (directory / f"{name}.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        plot(rows, ROOT / "figures" / f"redemption_coverage_{name}_{day}.png", recent=name == "hourly")
    evidence = dict(chain_id=1, daily_observations=len(daily), hourly_observations=len(hourly),
                    first_vault_deposits=FIRST_DEPOSIT, snapshot=daily[-1], read_only_checks=checks)
    (directory / "snapshot.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"{len(daily)} daily and {len(hourly)} hourly observations through {daily[-1]['observed_utc']}")


if __name__ == "__main__":
    main()
