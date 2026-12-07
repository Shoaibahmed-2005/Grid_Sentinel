import type { DTDetail, DTSummary, KPIsResponse, PhaseMapEntry, PlanResponse, SeriesPoint, WorkOrder } from "./api";

const BASE_DAY = "2026-06-15";

export const MOCK_DTS: DTSummary[] = [
  { id: "DT-0457", feeder_id: "FDR-11", kva_rating: 100, design_std: "IS1180", lat: 13.085, lon: 80.2101, has_dt_meter: false, risk_score: 92.4, band: "red", pct_rating: 124.2, imbalance_pct: 38.0, hotspot_c: 118.4, reverse_flow_min: 135, consumer_count: 70 },
  { id: "DT-0912", feeder_id: "FDR-04", kva_rating: 100, design_std: "IS1180", lat: 13.0882, lon: 80.2145, has_dt_meter: true, risk_score: 81.2, band: "red", pct_rating: 114.6, imbalance_pct: 7.2, hotspot_c: 109.1, reverse_flow_min: 0, consumer_count: 64 },
  { id: "DT-0318", feeder_id: "FDR-02", kva_rating: 63, design_std: "IS1180", lat: 13.0819, lon: 80.2072, has_dt_meter: false, risk_score: 62.5, band: "amber", pct_rating: 89.0, imbalance_pct: 14.5, hotspot_c: 96.8, reverse_flow_min: 180, consumer_count: 48 },
  { id: "DT-0105", feeder_id: "FDR-01", kva_rating: 160, design_std: "IS1180", lat: 13.0904, lon: 80.205, has_dt_meter: true, risk_score: 18.0, band: "green", pct_rating: 58.4, imbalance_pct: 4.1, hotspot_c: 74.2, reverse_flow_min: 0, consumer_count: 78 },
];

export const MOCK_DETAIL: DTDetail = {
  ...MOCK_DTS[0],
  kva_r: 54.6,
  kva_y: 38.2,
  kva_b: 31.4,
  i_neutral: 48.6,
  ageing_factor: 2.4,
  lol_min_today: 3456,
  confidence: "high",
  drivers: [
    "38.0% phase imbalance (R-phase overloaded)",
    "Ambient +4.2 °C above seasonal normal",
    "30% rooftop PV bunched on R-phase",
  ],
  recommended_action: "Rebalance 6 connections R -> B + Evening load-shift",
};

export const MOCK_SERIES: SeriesPoint[] = Array.from({ length: 96 }, (_, s) => {
  const d = new Date(Date.UTC(2026, 5, 15, 0, s * 15));
  const istHr = ((s / 4) + 5.5) % 24;
  const pv = istHr >= 7 && istHr <= 17.5 ? Math.max(0, 38 * (1 - ((istHr - 12.2) / 4.5) ** 2)) : 0;
  const gross = 42 + 16 * Math.exp(-0.5 * ((istHr - 7.5) / 1.5) ** 2) + 82 * Math.exp(-0.5 * ((istHr - 20) / 1.8) ** 2);
  const net = +(gross - pv).toFixed(2);
  const hs = +(70 + Math.max(0, net) * 0.39).toFixed(2);
  return {
    ts: d.toISOString(),
    actual_kva: s <= 36 ? net : null,
    p10_kva: +(net * 0.91).toFixed(2),
    p50_kva: net,
    p90_kva: +(net * 1.08).toFixed(2),
    pv_kw: +pv.toFixed(2),
    top_oil_c: +(hs - 14).toFixed(2),
    hotspot_c: s <= 36 ? hs : null,
    hotspot_p90: +(hs + 4.2).toFixed(2),
    ageing_v: +(2 ** ((hs - 98) / 6)).toFixed(3),
  };
});

export const MOCK_PHASE_MAP: PhaseMapEntry[] = [
  { consumer_id: "KSN1001", pole_id: "P-12", dt_id_gis: "DT-0457", phase_gis: "Y", dt_id_inferred: "DT-0457", phase_inferred: "R", map_confidence: 0.42, gis_status: "auto_corrected" },
  { consumer_id: "KSN1004", pole_id: "P-12", dt_id_gis: "DT-0457", phase_gis: "R", dt_id_inferred: "DT-0457", phase_inferred: "R", map_confidence: 0.48, gis_status: "matched" },
  { consumer_id: "KSN1007", pole_id: "P-12", dt_id_gis: "DT-0457", phase_gis: "B", dt_id_inferred: "DT-0457", phase_inferred: "R", map_confidence: 0.39, gis_status: "auto_corrected" },
  { consumer_id: "KSN1008", pole_id: "P-14", dt_id_gis: "DT-0458", phase_gis: "R", dt_id_inferred: "DT-0457", phase_inferred: "R", map_confidence: 0.11, gis_status: "field_check" },
];

export const MOCK_PLAN: PlanResponse = {
  dt_id: "DT-0457",
  rebalance_moves: [
    { consumer_id: "KSN1001", pole_id: "P-12", from_phase: "R", to_phase: "B" },
    { consumer_id: "KSN1004", pole_id: "P-12", from_phase: "R", to_phase: "B" },
    { consumer_id: "KSN1007", pole_id: "P-12", from_phase: "R", to_phase: "B" },
    { consumer_id: "KSN1006", pole_id: "P-14", from_phase: "R", to_phase: "B" },
    { consumer_id: "KSN1008", pole_id: "P-14", from_phase: "R", to_phase: "B" },
    { consumer_id: "KSN1028", pole_id: "P-14", from_phase: "R", to_phase: "B" },
  ],
  imbalance_before_pct: 38.0,
  imbalance_after_pct: 6.4,
  peak_before_pct: 124.2,
  peak_after_pct: 95.8,
  hotspot_before_c: 118.4,
  hotspot_after_c: 99.6,
  load_shift_homes: [
    { consumer_id: "KSN1012", appliance: "washing_machine", window: "13:00-15:00", expected_kw: 0.5, credit_inr: 15 },
    { consumer_id: "KSN1019", appliance: "ev", window: "23:00-04:00", expected_kw: 3.3, credit_inr: 15 },
  ],
  before_after_series: MOCK_SERIES.map((s) => ({
    ts: s.ts,
    before_kva: s.p50_kva ?? 50,
    after_kva: +(s.p50_kva && s.p50_kva > 85 ? s.p50_kva * 0.77 : (s.p50_kva ?? 50)).toFixed(2),
    before_hotspot_c: s.hotspot_p90 ?? 95,
    after_hotspot_c: +(Math.min(99.6, (s.hotspot_p90 ?? 95) * 0.84)).toFixed(2),
  })),
};

export const MOCK_WORKORDERS: WorkOrder[] = [
  {
    id: "WO-2290",
    dt_id: "DT-0318",
    type: "inspection",
    status: "verified",
    payload: { note: "Verify inverter voltage trip settings" },
    assignee: "lineman_ravi",
    created_at: `${BASE_DAY}T09:00:00+00:00`,
    approved_at: `${BASE_DAY}T09:10:00+00:00`,
    completed_at: `${BASE_DAY}T11:30:00+00:00`,
    verified_at: `${BASE_DAY}T21:00:00+00:00`,
    outcome: { imbalance_after_pct: 6.1, max_loading_pct: 84.0 },
  },
];

export const MOCK_KPIS: KPIsResponse = {
  dts_monitored: 120,
  high_risk_24h: 2,
  open_work_orders: 0,
  verified_work_orders: 1,
  reverse_flow_events: 2,
  overload_hours_avoided: 46.5,
  avg_imbalance_pct: 8.4,
  credits_paid_inr: 30,
  phase_id_accuracy_pct: 96.8,
  gis_recovered_pct: 93.2,
  sim_clock: `${BASE_DAY}T09:00:00+00:00`,
};
