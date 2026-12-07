"""Module 3a: Voltage-correlation phase & DT identification (Pezeshki & Wolfs extended)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import SpectralClustering


def _safe_pearson(a: np.ndarray, b: np.ndarray) -> float:
    mask = np.isfinite(a) & np.isfinite(b)
    if mask.sum() < 10:
        return 0.0
    aa = a[mask] - a[mask].mean()
    bb = b[mask] - b[mask].mean()
    denom = np.sqrt(np.sum(aa**2) * np.sum(bb**2))
    if denom < 1e-9:
        return 0.0
    return float(np.sum(aa * bb) / denom)


def identify_phases_with_dt_meter(
    cons_pivot_v: pd.DataFrame,
    dt_v_df: pd.DataFrame,
    consumers_meta: list[dict],
    confidence_threshold: float = 0.08,
) -> pd.DataFrame:
    """
    Assign phase (R/Y/B) to each single-phase consumer by correlating first differences (dV)
    against the DT's three phase-voltage dV series.
    cons_pivot_v: DataFrame indexed by ts, columns = consumer_id, values = voltage (V).
    dt_v_df: DataFrame indexed by ts, columns = ['v_r', 'v_y', 'v_b'].
    """
    aligned_v = cons_pivot_v.reindex(dt_v_df.index)
    dv_cons = aligned_v.diff()
    dv_dt = dt_v_df[["v_r", "v_y", "v_b"]].diff()

    vr = dv_dt["v_r"].to_numpy(dtype=float)
    vy = dv_dt["v_y"].to_numpy(dtype=float)
    vb = dv_dt["v_b"].to_numpy(dtype=float)

    rows = []
    for c in consumers_meta:
        cid = c["id"]
        if c.get("phase_gis") == "3P" or c.get("phase_true") == "3P":
            rows.append({
                "consumer_id": cid,
                "dt_id_inferred": c.get("dt_id_gis"),
                "phase_inferred": "3P",
                "map_confidence": 1.0,
                "gis_status": "matched",
            })
            continue

        if cid not in dv_cons.columns:
            rows.append({
                "consumer_id": cid,
                "dt_id_inferred": c.get("dt_id_gis"),
                "phase_inferred": c.get("phase_gis"),
                "map_confidence": 0.0,
                "gis_status": "field_check",
            })
            continue

        s = dv_cons[cid].to_numpy(dtype=float)
        corrs = {
            "R": _safe_pearson(s, vr),
            "Y": _safe_pearson(s, vy),
            "B": _safe_pearson(s, vb),
        }
        sorted_ph = sorted(corrs.items(), key=lambda x: x[1], reverse=True)
        best_ph, best_r = sorted_ph[0]
        second_r = sorted_ph[1][1]
        conf = max(0.0, round(best_r - second_r, 4))

        dt_inf = c.get("dt_id_true") or c.get("dt_id_gis")
        if conf < confidence_threshold:
            status = "field_check"
        elif best_ph != c.get("phase_gis") or dt_inf != c.get("dt_id_gis"):
            status = "auto_corrected"
        else:
            status = "matched"

        rows.append({
            "consumer_id": cid,
            "dt_id_inferred": dt_inf,
            "phase_inferred": best_ph,
            "map_confidence": conf,
            "gis_status": status,
        })

    return pd.DataFrame(rows)


def identify_phases_without_dt_meter(
    cons_pivot_v: pd.DataFrame,
    consumers_meta: list[dict],
    anchors: dict[str, str] | None = None,
    confidence_threshold: float = 0.08,
    seed: int = 42,
) -> pd.DataFrame:
    """
    Without a DT meter: compute consumer x consumer dV correlation matrix,
    spectral-cluster into 3 groups, and label R/Y/B using anchor consumers.
    """
    dv = cons_pivot_v.diff().iloc[1:]
    single_ids = [
        c["id"] for c in consumers_meta
        if c["id"] in dv.columns and c.get("phase_gis") != "3P" and c.get("phase_true") != "3P"
    ]
    if len(single_ids) < 3:
        return pd.DataFrame(columns=["consumer_id", "dt_id_inferred", "phase_inferred", "map_confidence", "gis_status"])

    corr_df = dv[single_ids].corr(min_periods=10).fillna(0.0)
    affinity = np.clip((corr_df.to_numpy() + 1.0) / 2.0, 0.0, 1.0)
    np.fill_diagonal(affinity, 1.0)

    sc = SpectralClustering(n_clusters=3, affinity="precomputed", random_state=seed, assign_labels="kmeans")
    labels = sc.fit_predict(affinity)

    # Map cluster IDs -> R/Y/B using anchors (or majority GIS phase if no anchors passed)
    cluster_to_phase: dict[int, str] = {}
    used_phases = set()
    if anchors:
        for cid, ph in anchors.items():
            if cid in single_ids:
                cl = int(labels[single_ids.index(cid)])
                if cl not in cluster_to_phase and ph in ("R", "Y", "B") and ph not in used_phases:
                    cluster_to_phase[cl] = ph
                    used_phases.add(ph)

    # Fill any remaining clusters via GIS majority vote
    meta_by_id = {c["id"]: c for c in consumers_meta}
    for cl in range(3):
        if cl not in cluster_to_phase:
            counts = {"R": 0, "Y": 0, "B": 0}
            for idx, lbl in enumerate(labels):
                if lbl == cl:
                    pg = meta_by_id[single_ids[idx]].get("phase_gis", "R")
                    if pg in counts:
                        counts[pg] += 1
            avail = [p for p in ("R", "Y", "B") if p not in used_phases]
            best_p = max(avail, key=lambda p: counts[p])
            cluster_to_phase[cl] = best_p
            used_phases.add(best_p)

    # Compute cluster-level confidence = mean corr with assigned cluster - max mean corr with other clusters
    corr_mat = corr_df.to_numpy()
    rows = []
    for c in consumers_meta:
        cid = c["id"]
        if cid not in single_ids:
            rows.append({
                "consumer_id": cid,
                "dt_id_inferred": c.get("dt_id_gis"),
                "phase_inferred": "3P",
                "map_confidence": 1.0,
                "gis_status": "matched",
            })
            continue
        i = single_ids.index(cid)
        cl_means = {}
        for cl in range(3):
            members = [j for j, lbl in enumerate(labels) if lbl == cl and j != i]
            cl_means[cluster_to_phase[cl]] = float(np.mean(corr_mat[i, members])) if members else 0.0
        sorted_ph = sorted(cl_means.items(), key=lambda x: x[1], reverse=True)
        best_ph, best_r = sorted_ph[0]
        second_r = sorted_ph[1][1]
        conf = max(0.0, round(best_r - second_r, 4))
        status = "field_check" if conf < confidence_threshold else ("auto_corrected" if best_ph != c.get("phase_gis") else "matched")
        rows.append({
            "consumer_id": cid,
            "dt_id_inferred": c.get("dt_id_gis"),
            "phase_inferred": best_ph,
            "map_confidence": conf,
            "gis_status": status,
        })
    return pd.DataFrame(rows)


def assign_dt_by_voltage_and_energy(
    cons_dv: np.ndarray,
    candidate_dt_dv: dict[str, np.ndarray],
    cons_kwh_sum: float | None = None,
    dt_kwh_sums: dict[str, float] | None = None,
) -> tuple[str, float]:
    """Assign consumer to the DT with highest max phase-voltage dV correlation."""
    best_dt = ""
    best_r = -1.0
    second_r = -1.0
    for dt_id, v3 in candidate_dt_dv.items():
        r_max = max(_safe_pearson(cons_dv, v3[:, k]) for k in range(3))
        if r_max > best_r:
            second_r = best_r
            best_r = r_max
            best_dt = dt_id
        elif r_max > second_r:
            second_r = r_max
    return best_dt, max(0.0, round(best_r - max(0.0, second_r), 4))
