import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).parent

base_dt = datetime(2026, 6, 15, 0, 0, tzinfo=timezone.utc)

dts = [
    {
        "id": "DT-0457",
        "feeder_id": "FDR-11",
        "kva_rating": 100.0,
        "design_std": "IS1180",
        "lat": 13.0850,
        "lon": 80.2101,
        "has_dt_meter": False,
        "risk_score": 92.4,
        "band": "red",
        "pct_rating": 124.2,
        "imbalance_pct": 38.0,
        "hotspot_c": 118.4,
        "reverse_flow_min": 135,
        "consumer_count": 70,
    },
    {
        "id": "DT-0912",
        "feeder_id": "FDR-04",
        "kva_rating": 100.0,
        "design_std": "IS1180",
        "lat": 13.0882,
        "lon": 80.2145,
        "has_dt_meter": True,
        "risk_score": 81.2,
        "band": "red",
        "pct_rating": 114.6,
        "imbalance_pct": 7.2,
        "hotspot_c": 109.1,
        "reverse_flow_min": 0,
        "consumer_count": 64,
    },
    {
        "id": "DT-0318",
        "feeder_id": "FDR-02",
        "kva_rating": 63.0,
        "design_std": "IS1180",
        "lat": 13.0819,
        "lon": 80.2072,
        "has_dt_meter": False,
        "risk_score": 62.5,
        "band": "amber",
        "pct_rating": 89.0,
        "imbalance_pct": 14.5,
        "hotspot_c": 96.8,
        "reverse_flow_min": 180,
        "consumer_count": 48,
    },
    {
        "id": "DT-0105",
        "feeder_id": "FDR-01",
        "kva_rating": 160.0,
        "design_std": "IS1180",
        "lat": 13.0904,
        "lon": 80.2050,
        "has_dt_meter": True,
        "risk_score": 18.0,
        "band": "green",
        "pct_rating": 58.4,
        "imbalance_pct": 4.1,
        "hotspot_c": 74.2,
        "reverse_flow_min": 0,
        "consumer_count": 78,
    },
]

(OUT / "dts.json").write_text(json.dumps(dts, indent=2))

dt_detail = {
    **dts[0],
    "kva_r": 54.6,
    "kva_y": 38.2,
    "kva_b": 31.4,
    "i_neutral": 48.6,
    "ageing_factor": 2.4,
    "lol_min_today": 3456.0,
    "confidence": "high",
    "drivers": [
        "38.0% phase imbalance (R-phase overloaded)",
        "Ambient +4.2 °C above seasonal normal",
        "30% rooftop PV bunched on R-phase",
    ],
    "recommended_action": "Rebalance 6 connections R -> B + Evening load-shift",
}
(OUT / "dt_detail.json").write_text(json.dumps(dt_detail, indent=2))

series = []
for step in range(96):
    ts = base_dt + timedelta(minutes=15 * step)
    hr = step / 4.0
    solar = max(0.0, 38.0 * (1.0 - ((hr - 12.5) / 4.2) ** 2)) if 7.5 <= hr <= 17.5 else 0.0
    gross = 48.0 + 18.0 * (1.0 if 6 <= hr <= 9 else 0.0) + 76.0 * (1.0 if 18 <= hr <= 22.5 else 0.0)
    if 18 <= hr <= 22.5:
        gross -= abs(hr - 20.0) * 14.0
    net = gross - solar
    actual = round(net, 2) if step <= 36 else None
    p50 = round(net, 2)
    p10 = round(net * 0.90, 2)
    p90 = round(net * 1.09, 2)
    hotspot = round(68.0 + max(0.0, net) * 0.41, 2)
    series.append({
        "ts": ts.isoformat(),
        "actual_kva": actual,
        "p10_kva": p10,
        "p50_kva": p50,
        "p90_kva": p90,
        "pv_kw": round(solar, 2),
        "top_oil_c": round(hotspot - 14.0, 2),
        "hotspot_c": hotspot if step <= 36 else None,
        "hotspot_p90": round(hotspot + 4.5, 2),
        "ageing_v": round(2.0 ** ((hotspot - 98.0) / 6.0), 3),
    })
(OUT / "series.json").write_text(json.dumps(series, indent=2))

phase_map = [
    {"consumer_id": "KSN1001", "pole_id": "P-12", "dt_id_gis": "DT-0457", "phase_gis": "Y", "dt_id_inferred": "DT-0457", "phase_inferred": "R", "map_confidence": 0.42, "gis_status": "auto_corrected"},
    {"consumer_id": "KSN1004", "pole_id": "P-12", "dt_id_gis": "DT-0457", "phase_gis": "R", "dt_id_inferred": "DT-0457", "phase_inferred": "R", "map_confidence": 0.48, "gis_status": "matched"},
    {"consumer_id": "KSN1007", "pole_id": "P-12", "dt_id_gis": "DT-0457", "phase_gis": "B", "dt_id_inferred": "DT-0457", "phase_inferred": "R", "map_confidence": 0.39, "gis_status": "auto_corrected"},
    {"consumer_id": "KSN1008", "pole_id": "P-14", "dt_id_gis": "DT-0458", "phase_gis": "R", "dt_id_inferred": "DT-0457", "phase_inferred": "R", "map_confidence": 0.14, "gis_status": "field_check"},
]
(OUT / "phase_map.json").write_text(json.dumps(phase_map, indent=2))

plan = {
    "dt_id": "DT-0457",
    "rebalance_moves": [
        {"consumer_id": "KSN1001", "pole_id": "P-12", "from_phase": "R", "to_phase": "B"},
        {"consumer_id": "KSN1004", "pole_id": "P-12", "from_phase": "R", "to_phase": "B"},
        {"consumer_id": "KSN1007", "pole_id": "P-12", "from_phase": "R", "to_phase": "B"},
        {"consumer_id": "KSN1006", "pole_id": "P-14", "from_phase": "R", "to_phase": "B"},
        {"consumer_id": "KSN1008", "pole_id": "P-14", "from_phase": "R", "to_phase": "B"},
        {"consumer_id": "KSN1028", "pole_id": "P-14", "from_phase": "R", "to_phase": "B"},
    ],
    "imbalance_before_pct": 38.0,
    "imbalance_after_pct": 6.4,
    "peak_before_pct": 124.2,
    "peak_after_pct": 95.8,
    "hotspot_before_c": 118.4,
    "hotspot_after_c": 99.6,
    "load_shift_homes": [
        {"consumer_id": "KSN1012", "appliance": "washing_machine", "window": "13:00-15:00", "expected_kw": 0.5, "credit_inr": 15.0},
        {"consumer_id": "KSN1019", "appliance": "ev", "window": "23:00-04:00", "expected_kw": 3.3, "credit_inr": 15.0},
    ],
    "before_after_series": [
        {"ts": s["ts"], "before_kva": s["p50_kva"], "after_kva": round(s["p50_kva"] * 0.77 if s["p50_kva"] > 80 else s["p50_kva"] + (12.0 if 11 <= int(s["ts"][11:13]) <= 15 else 0.0), 2), "before_hotspot_c": s["hotspot_p90"], "after_hotspot_c": round(min(99.6, s["hotspot_p90"] * 0.84), 2)}
        for s in series
    ],
}
(OUT / "plan.json").write_text(json.dumps(plan, indent=2))

workorders = [
    {
        "id": "WO-2291",
        "dt_id": "DT-0457",
        "type": "phase_rebalance",
        "status": "assigned",
        "payload": {"moves": plan["rebalance_moves"], "imbalance_before_pct": 38.0},
        "assignee": "lineman_ravi",
        "photo_url": None,
        "gps_lat": 13.0850,
        "gps_lon": 80.2101,
        "created_at": base_dt.replace(hour=9, minute=5).isoformat(),
        "approved_at": base_dt.replace(hour=9, minute=12).isoformat(),
        "completed_at": None,
        "verified_at": None,
        "outcome": None,
    }
]
(OUT / "workorders.json").write_text(json.dumps(workorders, indent=2))

kpis = {
    "dts_monitored": 120,
    "high_risk_24h": 4,
    "open_work_orders": 3,
    "verified_work_orders": 12,
    "reverse_flow_events": 19,
    "overload_hours_avoided": 46.5,
    "avg_imbalance_pct": 8.4,
    "credits_paid_inr": 1845.0,
    "phase_id_accuracy_pct": 96.8,
    "gis_recovered_pct": 93.2,
    "sim_clock": base_dt.replace(hour=9, minute=0).isoformat(),
}
(OUT / "kpis.json").write_text(json.dumps(kpis, indent=2))

alerts = {
    "consumer_id": "KSN1019",
    "credits_month_inr": 45.0,
    "alerts": [
        {
            "id": "ALT-001",
            "title": "Your transformer may overload 7-10 PM today",
            "suggested_actions": [
                "Run washing machine before 5 PM (solar hours)",
                "Set AC to 26°C after 7 PM",
                "Charge EV/e-scooter after 11 PM",
            ],
            "credit_inr": 15.0,
            "status": "sent",
            "sent_at": base_dt.replace(hour=15, minute=0).isoformat(),
        }
    ],
}
(OUT / "alerts.json").write_text(json.dumps(alerts, indent=2))

cim = {
    "rdf:about": "#PowerTransformer_DT-0457",
    "cim:IdentifiedObject.name": "DT-0457",
    "cim:PowerTransformer.ratedS": {"value": 100.0, "unit": "kVA"},
    "cim:TransformerTank.coolingType": "ONAN",
    "gridsentinel:topOilTemperatureC": 104.4,
    "gridsentinel:hotSpotTemperatureC": 118.4,
    "gridsentinel:riskScore": 92.4,
    "gridsentinel:imbalancePct": 38.0,
}
(OUT / "cim_dt0457.json").write_text(json.dumps(cim, indent=2))

openadr = [
    {
        "eventID": "DR-DT0457-20260615",
        "venID": "GS-CHENNAI-ANNA-NAGAR",
        "signalName": "LOAD_CONTROL",
        "signalType": "level",
        "dt_id": "DT-0457",
        "dtstart": base_dt.replace(hour=19, minute=0).isoformat(),
        "duration": "PT3H",
        "target_kw_reduction": 14.5,
        "status": "active",
    }
]
(OUT / "openadr_events.json").write_text(json.dumps(openadr, indent=2))
print("Generated all mock JSON files.")
