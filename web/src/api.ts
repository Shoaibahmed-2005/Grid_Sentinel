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

export const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const token = localStorage.getItem("gs_token");
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    throw new Error(`API ${res.status}: ${await res.text()}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  login: (username: string, password: string) =>
    req<{ access_token: string; role: string; username: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  getKPIs: () => req<KPIsResponse>("/kpis"),
  getDTs: (band?: string) => req<DTSummary[]>(band ? `/dts?band=${band}` : "/dts"),
  getRankedRisk: () => req<DTDetail[]>("/risk/ranked"),
  getDT: (id: string) => req<DTDetail>(`/dts/${id}`),
  getDTSeries: (id: string) => req<SeriesPoint[]>(`/dts/${id}/series`),
  getPhaseMap: (id: string) => req<PhaseMapEntry[]>(`/dts/${id}/phase-map`),
  resolveGIS: (consumerId: string, action: "accept" | "field_check") =>
    req(`/gis/corrections/${consumerId}/resolve?action=${action}`, { method: "POST" }),
  generatePlan: (id: string) => req<PlanResponse>(`/dts/${id}/plan`, { method: "POST" }),
  getWorkOrders: () => req<WorkOrder[]>("/workorders"),
  createWorkOrder: (dt_id: string, type: string, payload: Record<string, unknown>) =>
    req<WorkOrder>("/workorders", {
      method: "POST",
      body: JSON.stringify({ dt_id, type, payload }),
    }),
  patchWorkOrder: (id: string, status: string) =>
    req<WorkOrder>(`/workorders/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  simClock: (action: string, target_time?: string, speed?: number) =>
    req("/sim/clock", {
      method: "POST",
      body: JSON.stringify({ action, target_time, speed }),
    }),
  simScenario: (scenario: string) =>
    req("/sim/scenario", {
      method: "POST",
      body: JSON.stringify({ scenario }),
    }),
};
