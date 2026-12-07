export interface DTSummary {
  id: string;
  feeder_id: string;
  kva_rating: number;
  design_std: string;
  lat: number;
  lon: number;
  has_dt_meter: boolean;
  risk_score: number;
  band: "green" | "amber" | "red";
  pct_rating: number;
  imbalance_pct: number;
  hotspot_c: number;
  reverse_flow_min: number;
  consumer_count: number;
}

export interface DTDetail extends DTSummary {
  kva_r: number;
  kva_y: number;
  kva_b: number;
  i_neutral: number;
  ageing_factor: number;
  lol_min_today: number;
  confidence: "high" | "medium" | "low";
  drivers: string[];
  recommended_action: string;
}

export interface SeriesPoint {
  ts: string;
  actual_kva: number | null;
  p10_kva: number | null;
  p50_kva: number | null;
  p90_kva: number | null;
  pv_kw: number | null;
  top_oil_c: number | null;
  hotspot_c: number | null;
  hotspot_p90: number | null;
  ageing_v: number | null;
}

export interface PhaseMapEntry {
  consumer_id: string;
  pole_id: string;
  dt_id_gis: string;
  phase_gis: string;
  dt_id_inferred: string;
  phase_inferred: string;
  map_confidence: number;
  gis_status: "matched" | "auto_corrected" | "field_check" | "accepted";
}

export interface PlanResponse {
  dt_id: string;
  rebalance_moves: Array<{
    consumer_id: string;
    pole_id: string;
    from_phase: string;
    to_phase: string;
  }>;
  imbalance_before_pct: number;
  imbalance_after_pct: number;
  peak_before_pct: number;
  peak_after_pct: number;
  hotspot_before_c: number;
  hotspot_after_c: number;
  load_shift_homes: Array<{
    consumer_id: string;
    appliance: string;
    window: string;
    expected_kw: number;
    credit_inr: number;
  }>;
  before_after_series: Array<{
    ts: string;
    before_kva: number;
    after_kva: number;
    before_hotspot_c: number;
    after_hotspot_c: number;
  }>;
}

export interface WorkOrder {
  id: string;
  dt_id: string;
  type: string;
  status: string;
  payload: Record<string, unknown>;
  assignee: string | null;
  created_at: string;
  approved_at: string | null;
  completed_at: string | null;
  verified_at: string | null;
  outcome: Record<string, unknown> | null;
}

export interface KPIsResponse {
  dts_monitored: number;
  high_risk_24h: number;
  open_work_orders: number;
  verified_work_orders: number;
  reverse_flow_events: number;
  overload_hours_avoided: number;
  avg_imbalance_pct: number;
  credits_paid_inr: number;
  phase_id_accuracy_pct: number;
  gis_recovered_pct: number;
  sim_clock: string;
}

import {
  MOCK_DETAIL,
  MOCK_DTS,
  MOCK_KPIS,
  MOCK_PHASE_MAP,
  MOCK_PLAN,
  MOCK_SERIES,
  MOCK_WORKORDERS,
} from "./mockFallback";

export const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function req<T>(path: string, fallback: T, init?: RequestInit): Promise<T> {
  const token = localStorage.getItem("gs_token");
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 6000);
  try {
    const res = await fetch(`${API_BASE}${path}`, { ...init, headers, signal: ctrl.signal });
    clearTimeout(timer);
    if (!res.ok) throw new Error(`API ${res.status}`);
    return (await res.json()) as T;
  } catch {
    clearTimeout(timer);
    return fallback;
  }
}

export const api = {
  login: (username: string, password: string) =>
    req<{ access_token: string; role: string; username: string }>(
      "/auth/login",
      { access_token: "demo-fallback", role: username, username },
      { method: "POST", body: JSON.stringify({ username, password }) }
    ),
  getKPIs: () => req<KPIsResponse>("/kpis", MOCK_KPIS),
  getDTs: (band?: string) => req<DTSummary[]>(band ? `/dts?band=${band}` : "/dts", MOCK_DTS),
  getRankedRisk: () => req<DTDetail[]>("/risk/ranked", MOCK_DTS.map((d) => ({ ...MOCK_DETAIL, ...d }))),
  getDT: (id: string) => {
    const found = MOCK_DTS.find((d) => d.id === id) || MOCK_DTS[0];
    return req<DTDetail>(`/dts/${id}`, { ...MOCK_DETAIL, ...found });
  },
  getDTSeries: (id: string) => req<SeriesPoint[]>(`/dts/${id}/series`, MOCK_SERIES),
  getPhaseMap: (id: string) => req<PhaseMapEntry[]>(`/dts/${id}/phase-map`, MOCK_PHASE_MAP),
  resolveGIS: (consumerId: string, action: "accept" | "field_check") =>
    req(`/gis/corrections/${consumerId}/resolve?action=${action}`, { ok: true }, { method: "POST" }),
  generatePlan: (id: string) => req<PlanResponse>(`/dts/${id}/plan`, { ...MOCK_PLAN, dt_id: id }, { method: "POST" }),
  getWorkOrders: () => req<WorkOrder[]>("/workorders", MOCK_WORKORDERS),
  createWorkOrder: (dt_id: string, type: string, payload: Record<string, unknown>) =>
    req<WorkOrder>(
      "/workorders",
      {
        id: "WO-2291",
        dt_id,
        type,
        status: "draft",
        payload,
        assignee: "lineman_ravi",
        created_at: new Date().toISOString(),
        approved_at: null,
        completed_at: null,
        verified_at: null,
        outcome: null,
      },
      { method: "POST", body: JSON.stringify({ dt_id, type, payload }) }
    ),
  patchWorkOrder: (id: string, status: string) =>
    req<WorkOrder>(
      `/workorders/${id}`,
      { ...MOCK_WORKORDERS[0], id, status },
      { method: "PATCH", body: JSON.stringify({ status }) }
    ),
  simClock: (action: string, target_time?: string, speed?: number) =>
    req("/sim/clock", { ok: true }, { method: "POST", body: JSON.stringify({ action, target_time, speed }) }),
  simScenario: (scenario: string) =>
    req("/sim/scenario", { ok: true }, { method: "POST", body: JSON.stringify({ scenario }) }),
};
