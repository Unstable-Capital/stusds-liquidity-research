"""Partition stUSDS collateral across identified Morpho markets without reuse.

Protocol bounds use exact integer collateral requirements. Hindsight bounds
add every-block debt/oracle requirements and fixed-external-flow cash limits.
Conversion callbacks return executable USDS proceeds, allowing the caller to
include debt-token conversion fees instead of assuming stablecoin parity.
"""
from __future__ import annotations

import copy
import heapq
import math

import numpy as np
try:
    from scipy.optimize import minimize
except ImportError:
    minimize = None

from scripts.backtest_financing import WAD, RAY, ORACLE_SCALE, MarketState, ceildiv


def allocate_portfolio(engine, entry_block, shares_wei, end_block, mode="protocol",
                       debt_to_usds=None, grid_points=9, include_paths=False,
                       min_leg_proceeds_usds_wei=10**12, market_ids=None):
    """Return one financing portfolio with shares allocated once.

    debt_to_usds(symbol, debt_raw, block) must return USDS atomic units. A
    missing callback uses the entry oracle's implied loan/USDS conversion and
    labels that result as a valuation, not an executable conversion quote.
    market_ids optionally restricts the eligible markets before allocation,
    allowing the caller to compare subsets including their activation costs.

    The numerical search is followed by integer feasibility checks. Hindsight
    allocation uses a sampled collateral-requirement curve to seed the search,
    then verifies and improves the actual allocation. It is not a formal proof
    of a global nonlinear optimum for an arbitrary conversion callback.
    """
    if mode not in ("protocol", "hindsight"):
        raise ValueError("mode must be protocol or hindsight")
    shares_wei = int(shares_wei)
    all_candidates = engine.entry_candidates(entry_block, shares_wei)
    if market_ids is not None:
        allowed_ids = set(market_ids)
        all_candidates = [c for c in all_candidates if c["market_id"] in allowed_ids]
    candidates = [c for c in all_candidates if c["debt_initial_raw"] > 0]
    if not candidates:
        return {"mode": mode, "entry_block": entry_block, "end_block": end_block,
                "total_shares_wei": shares_wei, "allocated_shares_wei": 0,
                "unallocated_shares_wei": shares_wei, "loan_proceeds_usds_wei": 0,
                "legs": [], "counterfactual_feasible": True,
                "status": "no_funded_identified_market_at_entry"}
    snap = engine.snapshot(entry_block)
    states = {r["market_id"]: MarketState(**r["state"]) for r in snap["markets"]}
    caps, requirement_cache, value_cache, sample_costs = [], {}, {}, {}

    def fraction_debt(cap, fraction):
        if fraction <= 0:
            return 0
        if fraction >= 1:
            return cap
        return min(cap, max(0, int(cap * float(fraction))))

    def value(i, debt):
        if debt <= 0:
            return 0
        key = (i, int(debt))
        if key not in value_cache:
            c = candidates[i]
            if debt_to_usds:
                v = debt_to_usds(c["loan_symbol"], int(debt), int(entry_block))
            else:
                v = debt * c["chi_ray"] * ORACLE_SCALE // (RAY * c["oracle_price_raw"])
            if v is None or v < 0:
                raise ValueError("Unavailable/negative debt-to-USDS quote")
            value_cache[key] = int(v)
        return value_cache[key]

    def requirement(i, debt):
        debt = int(debt)
        if not debt:
            return 0
        key = (i, debt)
        if key in requirement_cache:
            return requirement_cache[key]
        c = candidates[i]
        if mode == "protocol":
            state = copy.copy(states[c["market_id"]])
            bs = state.borrow_assets(debt)
            required_value = ceildiv(state.debt(bs) * WAD, c["protocol_lltv_wad"])
            required = ceildiv(required_value * ORACLE_SCALE, c["oracle_price_raw"])
        else:
            result = engine.simulate(entry_block, shares_wei, end_block, c["market_id"],
                                     initial_debt_raw=debt, include_path=True)
            if not result["counterfactual_external_flow_consistent"]:
                return 2**255
            required = max(ceildiv(ceildiv(p["counterfactual_debt_raw"] * WAD,
                                           c["protocol_lltv_wad"]) * ORACLE_SCALE,
                                    p["oracle_price_raw"]) for p in result["path"])
            sample_costs[key] = result["incremental_interest_raw"]
        requirement_cache[key] = required
        return required

    for i, c in enumerate(candidates):
        cap = c["debt_initial_raw"]
        if mode == "hindsight":
            result = engine.simulate(entry_block, shares_wei, end_block, c["market_id"])
            cap = min(cap, result["historical_cash_trough_raw"])
            # A repay can introduce a one-atomic-unit cash residual. The exact
            # replay, rather than a float cash estimate, determines feasibility.
            while cap and requirement(i, cap) == 2**255:
                cap -= 1
        caps.append(cap)

    # If every available dollar fits, borrowing all caps is the exact capacity
    # solution for monotone positive conversion proceeds; no optimizer needed.
    full_requirements = [requirement(i, cap) for i, cap in enumerate(caps)]
    full_caps_fit = sum(full_requirements) <= shares_wei
    optimizer_status = "all_available_caps_fit"
    if full_caps_fit:
        debts = caps[:]
    else:
        grids, curves = [], []
        for i, cap in enumerate(caps):
            grid = np.linspace(0, 1, grid_points if mode == "hindsight" or minimize is None else 2)
            curve = [requirement(i, fraction_debt(cap, x)) / shares_wei for x in grid]
            grids.append(grid)
            curves.append(curve)

        def used(x):
            return sum(float(np.interp(max(0., min(1., float(z))), grids[i], curves[i])) for i, z in enumerate(x))

        def proceeds(x):
            return sum(value(i, fraction_debt(caps[i], z)) for i, z in enumerate(x)) / WAD

        # Favor the most USDS per collateral unit; for equivalent financing,
        # initialize with the lower current funding rate.
        order = sorted(range(len(candidates)), key=lambda i: (
            -(value(i, caps[i]) / full_requirements[i] if full_requirements[i] else 0),
            candidates[i]["entry_borrow_apy"]))
        start = np.zeros(len(candidates))
        remaining = 1.
        for i in order:
            if not caps[i] or remaining <= 0:
                continue
            start[i] = min(1., remaining / curves[i][-1])
            remaining -= float(np.interp(start[i], grids[i], curves[i]))
        scale = max(1., proceeds(start))
        if minimize is not None:
            opt = minimize(lambda x: -proceeds(x) / scale, start, method="SLSQP",
                           bounds=[(0., 1. if cap else 0.) for cap in caps],
                           constraints=[{"type": "ineq", "fun": lambda x: 1. - used(x)}],
                           options={"maxiter": 120, "ftol": 1e-12, "eps": 1e-6})
            allocation = opt.x if opt.success and used(opt.x) <= 1. + 1e-8 else start
            optimizer_status = str(opt.message)
        else:
            # Optional-dependency fallback: allocate ordered curve segments by
            # their marginal conversion proceeds per collateral unit.
            allocation = np.zeros(len(candidates))
            heap, remaining = [], 1.
            def push(i, j):
                if j + 1 >= len(grids[i]):
                    return
                width = curves[i][j + 1] - curves[i][j]
                gain = value(i, fraction_debt(caps[i], grids[i][j + 1])) - value(i, fraction_debt(caps[i], grids[i][j]))
                if width > 0:
                    heapq.heappush(heap, (-gain / width, i, j, width))
            for i in range(len(candidates)):
                push(i, 0)
            while heap and remaining > 0:
                _, i, j, width = heapq.heappop(heap)
                fraction = min(1., remaining / width)
                allocation[i] = grids[i][j] + fraction * (grids[i][j + 1] - grids[i][j])
                remaining -= fraction * width
                if fraction == 1:
                    push(i, j + 1)
            optimizer_status = "ordered piecewise marginal allocation (SciPy unavailable)"
        debts = [fraction_debt(cap, z) for cap, z in zip(caps, allocation)]

        # Exact integer repair after interpolation/continuous optimization.
        req = [requirement(i, d) for i, d in enumerate(debts)]
        if sum(req) > shares_wei:
            for i in reversed(order):
                if sum(req) <= shares_wei:
                    break
                budget = max(0, shares_wei - sum(req) + req[i])
                lo, hi = 0, debts[i]
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if requirement(i, mid) <= budget:
                        lo = mid
                    else:
                        hi = mid - 1
                debts[i], req[i] = lo, requirement(i, lo)

        # Fill unused shares by the largest executable incremental proceeds.
        # Repeating allows cash-limited markets to spill into the next venue.
        for _ in range(len(candidates)):
            req = [requirement(i, d) for i, d in enumerate(debts)]
            remaining = shares_wei - sum(req)
            alternatives = []
            if remaining <= 0:
                break
            for i, cap in enumerate(caps):
                if debts[i] >= cap:
                    continue
                budget = remaining + req[i]
                lo, hi = debts[i], cap
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if requirement(i, mid) <= budget:
                        lo = mid
                    else:
                        hi = mid - 1
                alternatives.append((value(i, lo) - value(i, debts[i]), i, lo))
            if not alternatives:
                break
            gain, i, new_debt = max(alternatives)
            if gain <= 0:
                break
            debts[i] = new_debt

    # Avoid activating a new debt market for a numerical residual below one
    # millionth of a USDS; this bound is retained explicitly in the output.
    omitted_dust = 0
    for i, debt in enumerate(debts):
        if debt and value(i, debt) < min_leg_proceeds_usds_wei:
            omitted_dust += value(i, debt)
            debts[i] = 0
    allocations = [requirement(i, d) for i, d in enumerate(debts)]
    if sum(allocations) > shares_wei:
        raise AssertionError("Portfolio collateral reused")
    minimum_required = sum(allocations)
    # Pledge the remaining purchased shares as a health buffer, rather than
    # leaving them idle while opening several positions at their LLTV boundary.
    # No collateral is reused: the extra shares are partitioned proportionally.
    if minimum_required:
        extra = shares_wei - minimum_required
        additions = [extra * a // minimum_required for a in allocations]
        additions[max(range(len(allocations)), key=lambda i: allocations[i])] += extra - sum(additions)
        allocations = [a + b for a, b in zip(allocations, additions)]
    legs = []
    for i, (debt, allocation) in enumerate(zip(debts, allocations)):
        if not debt:
            continue
        c = candidates[i]
        result = engine.simulate(entry_block, allocation, end_block, c["market_id"],
                                 initial_debt_raw=debt, include_path=include_paths)
        if mode == "hindsight" and not result["counterfactual_feasible"]:
            raise AssertionError("Hindsight allocation failed exact path verification")
        result["allocated_shares_wei"] = allocation
        result["loan_proceeds_usds_wei"] = value(i, debt)
        legs.append(result)
    return {"mode": mode, "entry_block": entry_block, "end_block": end_block,
            "total_shares_wei": shares_wei, "allocated_shares_wei": sum(allocations),
            "minimum_required_shares_wei": minimum_required,
            "omitted_dust_proceeds_usds_wei": omitted_dust,
            "minimum_leg_proceeds_usds_wei": min_leg_proceeds_usds_wei,
            "unallocated_shares_wei": shares_wei - sum(allocations),
            "loan_proceeds_usds_wei": sum(r["loan_proceeds_usds_wei"] for r in legs),
            "legs": legs, "counterfactual_feasible": all(r["counterfactual_feasible"] for r in legs),
            "all_cash_caps_fit_collateral": full_caps_fit, "optimizer_status": optimizer_status,
            "conversion_basis": "caller_execution_quote" if debt_to_usds else "oracle_implied_USDS_valuation_not_execution_quote",
            "optimization_scope": ("All per-market cash/health caps fit; maximal financing for monotone conversion proceeds"
                                   if full_caps_fit else "Numerical nonlinear allocation, then exact integer feasibility and residual allocation; global optimality not certified"),
            "hindsight_curve_points": grid_points if mode == "hindsight" else None,
            "collateral_reuse": False,
            "status": "allocated"}
