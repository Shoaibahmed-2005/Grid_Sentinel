"""OpenDSSDirect.py unbalanced 3-phase 4-wire LT feeder simulator."""
from __future__ import annotations

import numpy as np
import opendssdirect as dss
import pandas as pd


def simulate_dt_opendss(
    dt_meta: dict,
    consumers: list[dict],
    kw_mat: np.ndarray,
    kvar_mat: np.ndarray,
    weather_df: pd.DataFrame,
    seed: int = 42,
    apply_noise: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Build an unbalanced 3-phase 4-wire OpenDSS model (11 kV / 433 V Dyn11 DT,
    explicit neutral, radial LT poles ~40m apart) and run quasi-static 15-min
    power flow over all time steps.

    Returns (consumer_readings_df, dt_readings_df).
    """
    rng = np.random.default_rng(seed)
    dt_id = dt_meta["id"]
    kva_rating = float(dt_meta["kva_rating"])
    n_steps = len(weather_df)
    ts_list = pd.to_datetime(weather_df["ts"], utc=True).to_list()

    dss.Text.Command("Clear")
    dss.Text.Command(f"New Circuit.{dt_id} basekv=11.0 pu=1.01 phases=3 bus1=srcbus")
    dss.Text.Command(
        f"New Transformer.DT phases=3 windings=2 xhl=4.5 "
        f"buses=[srcbus.1.2.3, dt_sec.1.2.3.0] conns=[delta, wye] "
        f"kVs=[11.0, 0.433] kVAs=[{kva_rating}, {kva_rating}] %r=1.2"
    )
    # Explicit 4-wire line code (ABC/ACSR equivalent)
    dss.Text.Command(
        "New Linecode.LT4W nphases=4 units=km "
        "rmatrix=[0.54 0.05 0.05 0.05 | 0.05 0.54 0.05 0.05 | 0.05 0.05 0.54 0.05 | 0.05 0.05 0.05 0.68] "
        "xmatrix=[0.32 0.12 0.12 0.12 | 0.12 0.32 0.12 0.12 | 0.12 0.12 0.32 0.12 | 0.12 0.12 0.12 0.36]"
    )

    # Build radial 4-wire LT circuits & poles (~40m apart)
    poles_built = set()
    for c in consumers:
        circ = c.get("circuit_idx", 0)
        pnum = c.get("pole_num", 1)
        for p in range(1, pnum + 1):
            key = (circ, p)
            if key not in poles_built:
                prev_bus = "dt_sec.1.2.3.0" if p == 1 else f"c{circ}_p{p - 1}.1.2.3.4"
                curr_bus = f"c{circ}_p{p}.1.2.3.4"
                dss.Text.Command(
                    f"New Line.L_c{circ}_p{p} phases=4 bus1={prev_bus} bus2={curr_bus} "
                    f"linecode=LT4W length=0.04 units=km"
                )
                # Pole neutral earthing (~5 ohm)
                dss.Text.Command(f"New Reactor.G_c{circ}_p{p} phases=1 bus1=c{circ}_p{p}.4 bus2=0 r=5.0 x=0")
                poles_built.add(key)

        bus_base = f"c{circ}_p{pnum}"
        ph = c["phase_true"]
        cid = c["id"]
        if ph == "3P":
            dss.Text.Command(
                f"New Load.{cid} phases=3 bus1={bus_base}.1.2.3.4 conn=wye kv=0.433 kw=1.0 kvar=0.3 model=1 vminpu=0.75 vmaxpu=1.25"
            )
        else:
            node_map = {"R": "1", "Y": "2", "B": "3"}
            n = node_map[ph]
            dss.Text.Command(
                f"New Load.{cid} phases=1 bus1={bus_base}.{n}.4 conn=wye kv=0.250 kw=1.0 kvar=0.3 model=1 vminpu=0.75 vmaxpu=1.25"
            )

    dss.Text.Command("Set Voltagebases=[11.0, 0.433]")
    dss.Text.Command("Calcv")

    # Identify bus/node indices for fast voltage extraction
    cons_bus_node = []
    for c in consumers:
        bus_base = f"c{c.get('circuit_idx', 0)}_p{c.get('pole_num', 1)}"
        ph = c["phase_true"]
        cons_bus_node.append((c["id"], bus_base, ph))

    cons_rows = []
    dt_rows = []
    load_names = [c["id"] for c in consumers]

    for t in range(n_steps):
        ts = ts_list[t]
        for j, cname in enumerate(load_names):
            dss.Loads.Name(cname)
            dss.Loads.kW(float(kw_mat[t, j]))
            dss.Loads.kvar(float(kvar_mat[t, j]))

        dss.Solution.Solve()

        # DT secondary voltages & currents
        dss.Circuit.SetActiveBus("dt_sec")
        v_dt = dss.Bus.VMagAngle()  # [mag1, ang1, mag2, ang2, mag3, ang3, ...]
        v_r = v_dt[0] if len(v_dt) >= 2 else 240.0
        v_y = v_dt[2] if len(v_dt) >= 4 else 240.0
        v_b = v_dt[4] if len(v_dt) >= 6 else 240.0

        dss.Circuit.SetActiveElement("Transformer.DT")
        powers = dss.CktElement.Powers()  # winding 1 (6 values) + winding 2 (8 values for 4 terminals)
        currents = dss.CktElement.CurrentsMagAng()
        # Winding 2 starts at index 6 in Powers (4 terminals x 2 = 8 floats: P1, Q1, P2, Q2, P3, Q3, P0, Q0)
        # Note: powers into transformer secondary are negative when supplying load
        kw_r = round(-powers[8] if len(powers) >= 14 else 0.0, 3)
        kvar_r = round(-powers[9] if len(powers) >= 14 else 0.0, 3)
        kw_y = round(-powers[10] if len(powers) >= 14 else 0.0, 3)
        kvar_y = round(-powers[11] if len(powers) >= 14 else 0.0, 3)
        kw_b = round(-powers[12] if len(powers) >= 14 else 0.0, 3)
        kvar_b = round(-powers[13] if len(powers) >= 14 else 0.0, 3)

        # Winding 2 currents start at index 6 in CurrentsMagAng (3*2=6 for winding 1)
        i_r = round(currents[6] if len(currents) >= 14 else 0.0, 2)
        i_y = round(currents[8] if len(currents) >= 14 else 0.0, 2)
        i_b = round(currents[10] if len(currents) >= 14 else 0.0, 2)
        i_n = round(currents[12] if len(currents) >= 14 else 0.0, 2)

        dt_rows.append({
            "dt_id": dt_id,
            "ts": ts,
            "source": "meter",
            "v_r": round(v_r, 1),
            "v_y": round(v_y, 1),
            "v_b": round(v_b, 1),
            "i_r": i_r,
            "i_y": i_y,
            "i_b": i_b,
            "kw_r": kw_r,
            "kw_y": kw_y,
            "kw_b": kw_b,
            "kvar_r": kvar_r,
            "kvar_y": kvar_y,
            "kvar_b": kvar_b,
            "i_neutral": i_n,
        })

        # Consumer voltages
        for j, (cid, bus_base, ph) in enumerate(cons_bus_node):
            dss.Circuit.SetActiveBus(bus_base)
            vmag = dss.Bus.VMagAngle()
            if ph == "R" or ph == "3P":
                v_val = vmag[0] if len(vmag) >= 2 else 235.0
            elif ph == "Y":
                v_val = vmag[2] if len(vmag) >= 4 else 235.0
            else:
                v_val = vmag[4] if len(vmag) >= 6 else 235.0

            if apply_noise:
                v_val = v_val * (1.0 + rng.normal(0.0, 0.0025))  # +/- 0.5% (~2 sigma)
            v_val = round(float(v_val), 1)
            kw_val = float(kw_mat[t, j])
            kvar_val = float(kvar_mat[t, j])
            i_val = round(abs(kw_val * 1000.0) / max(180.0, v_val * 0.95), 2)
            kwh_imp = round(max(0.0, kw_val) * 0.25, 4)
            kwh_exp = round(max(0.0, -kw_val) * 0.25, 4)

            cons_rows.append({
                "consumer_id": cid,
                "ts": ts,
                "v": v_val,
                "i": i_val,
                "kw": kw_val,
                "kvar": kvar_val,
                "kwh_imp": kwh_imp,
                "kwh_exp": kwh_exp,
                "quality": 0,
            })

    cons_df = pd.DataFrame(cons_rows)
    dt_df = pd.DataFrame(dt_rows)

    if apply_noise and len(cons_df) > 0:
        # Inject 1.5% missing intervals
        miss_mask = rng.random(len(cons_df)) < 0.015
        cons_df = cons_df.loc[~miss_mask].reset_index(drop=True)

    return cons_df, dt_df


def rerun_dt_with_rebalance(
    dt_meta: dict,
    consumers: list[dict],
    new_phase_map: dict[str, str],
    dr_shifts: dict[str, dict],
    weather_df: pd.DataFrame,
    seed: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Closed-loop re-run: apply lineman's new phase assignments & DR shifts, then re-solve OpenDSS."""
    from sim.load_profiles import generate_consumer_loads

    updated_consumers = []
    for c in consumers:
        c_copy = dict(c)
        if c_copy["id"] in new_phase_map and c_copy["phase_true"] != "3P":
            c_copy["phase_true"] = new_phase_map[c_copy["id"]]
        updated_consumers.append(c_copy)

    kw_mat, kvar_mat = generate_consumer_loads(
        updated_consumers,
        weather_df,
        evening_scale=float(dt_meta.get("evening_scale", 1.0)),
        kva_rating=float(dt_meta["kva_rating"]),
        seed=seed,
        dr_shifts=dr_shifts,
    )
    return simulate_dt_opendss(
        dt_meta,
        updated_consumers,
        kw_mat,
        kvar_mat,
        weather_df,
        seed=seed,
        apply_noise=False,
    )
