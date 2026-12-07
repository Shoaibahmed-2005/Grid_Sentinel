"""Module 6: Two-stage Action Optimiser (OR-Tools CP-SAT phase rebalance + MILP load-shift)."""
from __future__ import annotations

import numpy as np

try:
    from ortools.linear_solver import pywraplp
    from ortools.sat.python import cp_model
    HAS_ORTOOLS = True
except (ImportError, OSError):
    HAS_ORTOOLS = False

from scipy.optimize import Bounds, LinearConstraint
from scipy.optimize import milp as scipy_milp

from analytics.thermal import HOTSPOT_RED_LIMIT_C, run_thermal_model


def optimise_phase_rebalance(
    consumers: list[dict],
    consumer_p90_kw: np.ndarray,
    evening_slots: list[int],
    midday_slots: list[int],
    max_moves: int | None = None,
    tolerance_pct: float = 0.10,
) -> dict:
    """
    OR-Tools CP-SAT solver:
    - x[c, p] = 1 if single-phase consumer c ends on phase p in {0:R, 1:Y, 2:B}.
    - Minimize number of moves off current phase (tie-break on fewest poles visited).
    - Keep each phase within +/-10% of 3-phase mean in evening & midday slots.
    """
    phases = ["R", "Y", "B"]
    ph_to_idx = {"R": 0, "Y": 1, "B": 2}
    n_cons = len(consumers)

    # Scale kW to integer watts for CP-SAT
    watts = np.round(consumer_p90_kw * 1000.0).astype(int)
    check_slots = sorted(set(evening_slots + midday_slots))

    if not HAS_ORTOOLS:
        # Fast deterministic greedy rebalance fallback (minimizes moves, respects available_phases & max_moves)
        new_phase_map = {
            c["id"]: (c.get("phase_inferred") or c.get("phase_gis") or "R") for c in consumers
        }
        moves = []
        ev = evening_slots if evening_slots else list(range(len(consumer_p90_kw)))
        for _ in range(max_moves if (max_moves is not None and max_moves > 0) else n_cons):
            ph_totals = {"R": 0.0, "Y": 0.0, "B": 0.0}
            for i, c in enumerate(consumers):
                ph = new_phase_map[c["id"]]
                w = float(np.mean(consumer_p90_kw[ev, i]))
                if ph == "3P":
                    for k in ph_totals:
                        ph_totals[k] += w / 3.0
                else:
                    ph_totals[ph] += w
            mean_v = sum(ph_totals.values()) / 3.0
            imb = max(abs(v - mean_v) for v in ph_totals.values()) / max(1e-6, mean_v)
            if imb < tolerance_pct * 0.8:
                break
            src_ph = max(ph_totals, key=lambda k: ph_totals[k])
            dst_ph = min(ph_totals, key=lambda k: ph_totals[k])
            target_diff = (ph_totals[src_ph] - ph_totals[dst_ph]) / 2.0
            best_c = None
            best_err = float("inf")
            for i, c in enumerate(consumers):
                if new_phase_map[c["id"]] == src_ph and dst_ph in c.get("available_phases", "RYB"):
                    w = float(np.mean(consumer_p90_kw[ev, i]))
                    err = abs(w - target_diff)
                    if err < best_err:
                        best_err = err
                        best_c = c
            if best_c is None:
                break
            new_phase_map[best_c["id"]] = dst_ph
            moves.append({
                "consumer_id": best_c["id"],
                "pole_id": best_c.get("pole_id", "P-01"),
                "from_phase": src_ph,
                "to_phase": dst_ph,
            })

        def _calc_fb(pmap: dict[str, str]) -> tuple[float, np.ndarray]:
            ph_series = np.zeros((watts.shape[0], 3), dtype=float)
            for i, c in enumerate(consumers):
                ph = pmap[c["id"]]
                kw_col = consumer_p90_kw[:, i]
                if ph == "3P":
                    ph_series += kw_col[:, None] / 3.0
                else:
                    ph_series[:, ph_to_idx[ph]] += kw_col
            ev_s = ph_series[evening_slots] if evening_slots else ph_series
            mean_ev = np.mean(ev_s, axis=1, keepdims=True)
            max_dev = np.max(np.abs(ev_s - mean_ev), axis=1)
            imb = np.where(mean_ev[:, 0] > 0.5, (max_dev / mean_ev[:, 0]) * 100.0, 0.0)
            return float(np.max(imb)), np.sum(ph_series, axis=1)

        imb_before, kw_before = _calc_fb({c["id"]: (c.get("phase_inferred") or c.get("phase_gis") or "R") for c in consumers})
        imb_after, kw_after = _calc_fb(new_phase_map)
        return {
            "moves": moves,
            "new_phase_map": new_phase_map,
            "imbalance_before_pct": round(imb_before, 2),
            "imbalance_after_pct": round(imb_after, 2),
            "kw_before": kw_before,
            "kw_after_rebalance": kw_after,
        }

    model = cp_model.CpModel()
    x = {}
    moved = {}
    poles = sorted({c.get("pole_id", "P-01") for c in consumers})
    pole_used = {p: model.NewBoolVar(f"pole_{p}") for p in poles}

    for i, c in enumerate(consumers):
        cur_ph = c.get("phase_inferred") or c.get("phase_gis") or "R"
        avail = c.get("available_phases", "RYB")
        if cur_ph == "3P":
            # 3-phase consumer fixed (represented evenly in load, no decision vars)
            continue

        for p_idx, ph in enumerate(phases):
            x[i, p_idx] = model.NewBoolVar(f"x_{i}_{ph}")
            if ph not in avail:
                model.Add(x[i, p_idx] == 0)

        model.Add(sum(x[i, p_idx] for p_idx in range(3)) == 1)

        cur_idx = ph_to_idx.get(cur_ph, 0)
        moved[i] = model.NewBoolVar(f"moved_{i}")
        model.Add(moved[i] == 1 - x[i, cur_idx])
        pole_id = c.get("pole_id", "P-01")
        model.Add(moved[i] <= pole_used[pole_id])

    if max_moves is not None and max_moves > 0 and moved:
        model.Add(sum(moved.values()) <= max_moves)

    # 3-phase base load per phase per slot
    three_p_idx = [i for i, c in enumerate(consumers) if (c.get("phase_inferred") or c.get("phase_gis")) == "3P"]
    single_idx = [i for i in range(n_cons) if i not in three_p_idx]

    # Phase balance constraints for each checked slot (with soft slack fallback so always feasible)
    slack_vars = []
    for t in check_slots:
        base_3p = sum(int(watts[t, i] // 3) for i in three_p_idx)
        total_1p = sum(int(watts[t, i]) for i in single_idx)
        total_slot = total_1p + 3 * base_3p
        if total_slot <= 1000:
            continue
        mean_w = total_slot // 3
        tol_w = max(500, int(abs(mean_w) * tolerance_pct))
        lo_bound = mean_w - tol_w
        hi_bound = mean_w + tol_w

        for p_idx in range(3):
            ph_load = base_3p + sum(int(watts[t, i]) * x[i, p_idx] for i in single_idx)
            s_hi = model.NewIntVar(0, 500_000, f"shi_{t}_{p_idx}")
            s_lo = model.NewIntVar(0, 500_000, f"slo_{t}_{p_idx}")
            model.Add(ph_load <= hi_bound + s_hi)
            model.Add(ph_load >= lo_bound - s_lo)
            slack_vars.extend([s_hi, s_lo])

    # Objective: minimize slack heavily, then moves, then poles visited
    obj = (
        10_000 * sum(slack_vars)
        + 100 * sum(moved.values())
        + sum(pole_used.values())
    )
    model.Minimize(obj)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 2.0
    # Single worker + fixed seed: CP-SAT's portfolio search is otherwise
    # non-deterministic across machines with different core counts, so the same
    # DT produced a different plan locally and on the deployment. A demo that
    # shows different numbers each time it is run is not a demo.
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 42
    status = solver.Solve(model)

    moves = []
    new_phase_map = {}
    for i, c in enumerate(consumers):
        cur_ph = c.get("phase_inferred") or c.get("phase_gis") or "R"
        if cur_ph == "3P":
            new_phase_map[c["id"]] = "3P"
            continue
        chosen = cur_ph
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            for p_idx, ph in enumerate(phases):
                if solver.Value(x[i, p_idx]) == 1:
                    chosen = ph
                    break
        new_phase_map[c["id"]] = chosen
        if chosen != cur_ph:
            moves.append({
                "consumer_id": c["id"],
                "pole_id": c.get("pole_id", "P-01"),
                "from_phase": cur_ph,
                "to_phase": chosen,
            })

    # Compute before and after imbalance across evening slots
    def _calc_imbalance_and_peak(pmap: dict[str, str]) -> tuple[float, np.ndarray]:
        ph_series = np.zeros((watts.shape[0], 3), dtype=float)
        for i, c in enumerate(consumers):
            ph = pmap[c["id"]]
            kw_col = consumer_p90_kw[:, i]
            if ph == "3P":
                ph_series += kw_col[:, None] / 3.0
            else:
                ph_series[:, ph_to_idx[ph]] += kw_col
        ev = ph_series[evening_slots] if evening_slots else ph_series
        mean_ev = np.mean(ev, axis=1, keepdims=True)
        max_dev = np.max(np.abs(ev - mean_ev), axis=1)
        imb = np.where(mean_ev[:, 0] > 0.5, (max_dev / mean_ev[:, 0]) * 100.0, 0.0)
        total_kw = np.sum(ph_series, axis=1)
        return float(np.max(imb)), total_kw

    imb_before, kw_before = _calc_imbalance_and_peak({
        c["id"]: (c.get("phase_inferred") or c.get("phase_gis") or "R") for c in consumers
    })
    imb_after, kw_after = _calc_imbalance_and_peak(new_phase_map)

    return {
        "moves": moves,
        "new_phase_map": new_phase_map,
        "imbalance_before_pct": round(imb_before, 2),
        "imbalance_after_pct": round(imb_after, 2),
        "kw_before": kw_before,
        "kw_after_rebalance": kw_after,
    }


def optimise_load_shift(
    consumers: list[dict],
    post_rebalance_kva: np.ndarray,
    kva_rating: float,
    evening_slots: list[int],
    response_rate: float = 0.35,
    credit_inr: float = 15.0,
) -> dict:
    """
    OR-Tools MILP solver: select cheapest set of homes with flexible loads
    so forecast evening peak <= 90% of rating.
    """
    target_kva = 0.90 * kva_rating
    peak_kva = float(np.max(post_rebalance_kva[evening_slots])) if evening_slots else float(np.max(post_rebalance_kva))
    if peak_kva <= kva_rating:
        return {"selected_homes": [], "expected_reduction_kw": 0.0, "post_dr_kva": post_rebalance_kva}

    appliance_kw = {"washing_machine": 0.5, "pump": 0.75, "ev": 3.3, "ac": 1.5}
    candidates = []
    for c in consumers:
        flex = c.get("flex_loads", [])
        if flex:
            # Pick highest flexible appliance kW
            best_app = max(flex, key=lambda a: appliance_kw.get(a, 0.5))
            eff_kw = appliance_kw.get(best_app, 0.5) * response_rate
            candidates.append((c["id"], best_app, eff_kw))

    if not candidates:
        return {"selected_homes": [], "expected_reduction_kw": 0.0, "post_dr_kva": post_rebalance_kva}

    needed_kw = max(0.0, peak_kva - target_kva)
    window_map = {
        "washing_machine": "13:00-15:00",
        "pump": "13:30-15:00",
        "ev": "23:00-04:00",
        "ac": "19:00-22:00",
    }
    selected = []
    total_red = 0.0

    if not HAS_ORTOOLS:
        eff_arr = np.array([c[2] for c in candidates], dtype=float)
        n_c = len(candidates)
        # scipy MILP: [y_0..y_{n-1}, slack]
        c_obj = np.concatenate([np.full(n_c, credit_inr), [10_000.0]])
        A = np.zeros((1, n_c + 1), dtype=float)
        A[0, :n_c] = eff_arr
        A[0, n_c] = 1.0
        integrality = np.concatenate([np.ones(n_c), [0]])
        bounds = Bounds(lb=np.zeros(n_c + 1), ub=np.concatenate([np.ones(n_c), [1000.0]]))
        res = scipy_milp(c=c_obj, integrality=integrality, bounds=bounds, constraints=LinearConstraint(A, lb=needed_kw, ub=np.inf))
        if res.success:
            for i, (cid, app, eff_kw) in enumerate(candidates):
                if res.x[i] > 0.5:
                    selected.append({
                        "consumer_id": cid,
                        "appliance": app,
                        "window": window_map.get(app, "13:00-15:00"),
                        "expected_kw": round(eff_kw, 2),
                        "credit_inr": credit_inr,
                    })
                    total_red += eff_kw
    else:
        solver = pywraplp.Solver.CreateSolver("SCIP")
        if solver is None:
            solver = pywraplp.Solver.CreateSolver("CBC")

        y = [solver.BoolVar(f"y_{i}") for i in range(len(candidates))]
        slack = solver.NumVar(0.0, 1000.0, "slack")

        total_shift = solver.Sum(y[i] * candidates[i][2] for i in range(len(candidates)))
        solver.Add(total_shift + slack >= needed_kw)

        # Objective: minimize total credits + heavy slack penalty
        solver.Minimize(credit_inr * solver.Sum(y) + 10_000.0 * slack)
        solver.Solve()

        for i, (cid, app, eff_kw) in enumerate(candidates):
            if y[i].solution_value() > 0.5:
                selected.append({
                    "consumer_id": cid,
                    "appliance": app,
                    "window": window_map.get(app, "13:00-15:00"),
                    "expected_kw": round(eff_kw, 2),
                    "credit_inr": credit_inr,
                })
                total_red += eff_kw

    post_dr = post_rebalance_kva.copy()
    if total_red > 0:
        # Apply the shifted load across every slot that is actually over the
        # target, not just the nominal evening window. A demand-response event
        # is called for the duration of the overload; clipping it to 18:00-23:00
        # left the shoulder slots untouched and they became the new peak.
        window = post_rebalance_kva > target_kva
        if evening_slots:
            window[evening_slots] = True
        post_dr[window] = np.maximum(0.0, post_dr[window] - total_red)

    return {
        "selected_homes": selected,
        "expected_reduction_kw": round(total_red, 2),
        "post_dr_kva": post_dr,
    }


def build_action_plan(
    dt_meta: dict,
    consumers: list[dict],
    consumer_p90_kw: np.ndarray,
    ambient_c: np.ndarray,
    timestamps: list[str],
    evening_slots: list[int],
    midday_slots: list[int],
) -> dict:
    """Full Module 6 pipeline: Phase rebalance -> Load-shift (if needed) -> Thermal re-run."""
    rating = float(dt_meta["kva_rating"])
    preset = dt_meta.get("design_std", "IS1180")

    reb = optimise_phase_rebalance(consumers, consumer_p90_kw, evening_slots, midday_slots)
    kw_before = reb["kw_before"]
    kw_after = reb["kw_after_rebalance"]

    # Convert kW to approx kVA (pf ~ 0.95)
    kva_before = kw_before / 0.95
    kva_after = kw_after / 0.95

    th_before = run_thermal_model(kva_before / rating, ambient_c, preset_name=preset)
    th_after_reb = run_thermal_model(kva_after / rating, ambient_c, preset_name=preset)

    # Check if load-shift is needed
    need_dr = (
        float(np.max(kva_after)) > rating
        or float(np.max(th_after_reb["hotspot_c"])) > HOTSPOT_RED_LIMIT_C
    )
    if need_dr:
        dr = optimise_load_shift(consumers, kva_after, rating, evening_slots)
        kva_final = dr["post_dr_kva"]
        load_shift_homes = dr["selected_homes"]
    else:
        kva_final = kva_after
        load_shift_homes = []

    th_final = run_thermal_model(kva_final / rating, ambient_c, preset_name=preset)

    series = []
    for t, ts in enumerate(timestamps):
        series.append({
            "ts": ts,
            "before_kva": round(float(kva_before[t]), 2),
            "after_kva": round(float(kva_final[t]), 2),
            "before_hotspot_c": round(float(th_before["hotspot_c"][t]), 2),
            "after_hotspot_c": round(float(th_final["hotspot_c"][t]), 2),
        })

    return {
        "dt_id": dt_meta["id"],
        "rebalance_moves": reb["moves"],
        "imbalance_before_pct": reb["imbalance_before_pct"],
        "imbalance_after_pct": reb["imbalance_after_pct"],
        "peak_before_pct": round(float(np.max(kva_before) / rating * 100.0), 1),
        "peak_after_pct": round(float(np.max(kva_final) / rating * 100.0), 1),
        "hotspot_before_c": round(float(np.max(th_before["hotspot_c"])), 1),
        "hotspot_after_c": round(float(np.max(th_final["hotspot_c"])), 1),
        "load_shift_homes": load_shift_homes,
        "before_after_series": series,
    }
