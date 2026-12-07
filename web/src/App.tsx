import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ClipboardList,
  Clock,
  FileBarChart2,
  Flame,
  GitCompare,
  HelpCircle,
  LayoutGrid,
  Pause,
  Play,
  RotateCcw,
  Search,
  ShieldCheck,
  Sliders,
  Sparkles,
  Sun,
} from "lucide-react";
import { API_BASE, api, type PlanResponse } from "./api";
import {
  BeforeAfterChart,
  CircleHealthDonut,
  HotspotChart,
  LoadVsRatingChart,
  PhaseBarChart,
} from "./components/Charts";
import { CircleMap } from "./components/CircleMap";
import { GISView, ReportsView, WorkOrdersView } from "./components/SecondaryViews";

type Tab = "overview" | "dt" | "workorders" | "gis" | "reports";

function ProgressRing({ value, label, color = "#0A4174" }: { value: number; label: string; color?: string }) {
  const r = 24;
  const circ = 2 * Math.PI * r;
  const offset = circ - (Math.min(100, Math.max(0, value)) / 100) * circ;
  return (
    <div className="flex flex-col items-center">
      <div className="relative w-16 h-16 flex items-center justify-center">
        <svg className="w-16 h-16 -rotate-90">
          <circle cx="32" cy="32" r={r} stroke="#BDD8E9" strokeWidth="5" fill="none" opacity="0.45" />
          <circle
            cx="32"
            cy="32"
            r={r}
            stroke={color}
            strokeWidth="5"
            strokeLinecap="round"
            strokeDasharray={circ}
            strokeDashoffset={offset}
            fill="none"
          />
        </svg>
        <span className="absolute text-xs font-bold text-[#001D39] tabular-nums">{value.toFixed(0)}%</span>
      </div>
      <span className="text-[11px] text-[#49769F] font-medium mt-1">{label}</span>
    </div>
  );
}

function RiskSpectrumBar({ score }: { score: number }) {
  const bars = 36;
  const activeIdx = Math.min(bars - 1, Math.max(0, Math.round((score / 100) * (bars - 1))));
  return (
    <div className="flex items-center gap-[3px] h-7">
      {Array.from({ length: bars }).map((_, idx) => {
        const pct = idx / (bars - 1);
        const bg = pct < 0.4 ? "#0d9488" : pct < 0.7 ? "#f59e0b" : "#dc2626";
        const isMarker = idx === activeIdx;
        return (
          <div
            key={idx}
            className="flex-1 rounded-full transition-all"
            style={{
              height: isMarker ? "26px" : "16px",
              backgroundColor: bg,
              opacity: isMarker ? 1 : 0.42,
              border: isMarker ? "2px solid #001D39" : "none",
            }}
          />
        );
      })}
    </div>
  );
}

export default function App() {
  const qc = useQueryClient();
  const [tab, setTab] = useState<Tab>("overview");
  const [selectedDtId, setSelectedDtId] = useState("DT-0457");
  const [searchQuery, setSearchQuery] = useState("");
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [directorOpen, setDirectorOpen] = useState(true);
  const [wsConnected, setWsConnected] = useState(false);
  const [role, setRole] = useState<"engineer" | "admin">("admin");
  const [isPlaying, setIsPlaying] = useState(false);
  const [simSpeed, setSimSpeed] = useState<1 | 600>(1);
  const [activeScenario, setActiveScenario] = useState<string>("heatwave");
  const [toast, setToast] = useState<{ title: string; detail: string } | null>(null);
  const [demoStep, setDemoStep] = useState<number>(1);
  const [showGuide, setShowGuide] = useState(true);
  const [approvedDtId, setApprovedDtId] = useState<string | null>(null);

  const notify = (title: string, detail: string) => {
    setToast({ title, detail });
  };

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 5500);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    api.login(role, "gs").then((r) => localStorage.setItem("gs_token", r.access_token)).catch(() => {});
  }, [role]);

  useEffect(() => {
    const wsUrl = API_BASE.replace(/^http/, "ws") + "/live";
    const ws = new WebSocket(wsUrl);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onmessage = () => {
      qc.invalidateQueries();
    };
    return () => ws.close();
  }, [qc]);

  const { data: kpis } = useQuery({ queryKey: ["kpis"], queryFn: api.getKPIs, refetchInterval: 5000 });
  const { data: dts = [] } = useQuery({ queryKey: ["dts"], queryFn: () => api.getDTs(), refetchInterval: 5000 });
  const { data: ranked = [] } = useQuery({ queryKey: ["ranked"], queryFn: api.getRankedRisk, refetchInterval: 5000 });
  const { data: dtDetail } = useQuery({
    queryKey: ["dt", selectedDtId],
    queryFn: () => api.getDT(selectedDtId),
    enabled: !!selectedDtId,
  });
  const { data: series = [] } = useQuery({
    queryKey: ["series", selectedDtId],
    queryFn: () => api.getDTSeries(selectedDtId),
    enabled: !!selectedDtId,
  });
  const { data: phaseMap = [] } = useQuery({
    queryKey: ["phaseMap", selectedDtId],
    queryFn: () => api.getPhaseMap(selectedDtId),
    enabled: !!selectedDtId,
  });
  const { data: workOrders = [] } = useQuery({ queryKey: ["workorders"], queryFn: api.getWorkOrders, refetchInterval: 5000 });

  const filteredRanked = useMemo(() => {
    if (!searchQuery.trim()) return ranked;
    const q = searchQuery.toLowerCase();
    return ranked.filter(
      (d) =>
        d.id.toLowerCase().includes(q) ||
        d.feeder_id.toLowerCase().includes(q) ||
        d.recommended_action.toLowerCase().includes(q)
    );
  }, [ranked, searchQuery]);

  const planMut = useMutation({
    mutationFn: (id: string) => api.generatePlan(id),
    onSuccess: (data) => {
      setPlan(data);
      setDemoStep((s) => Math.max(s, 3));
      notify(
        `Optimised Plan Ready for ${data.dt_id}`,
        `${data.rebalance_moves.length} phase moves cut imbalance from ${data.imbalance_before_pct}% → ${data.imbalance_after_pct}% and peak → ${data.peak_after_pct}%.`
      );
    },
  });

  const approveMut = useMutation({
    mutationFn: async () => {
      if (!plan) return;
      const wo = await api.createWorkOrder(plan.dt_id, "phase_rebalance", {
        moves: plan.rebalance_moves,
        load_shift_homes: plan.load_shift_homes,
      });
      await api.patchWorkOrder(wo.id, "approved");
      return wo;
    },
    onSuccess: (wo) => {
      qc.invalidateQueries({ queryKey: ["workorders"] });
      qc.invalidateQueries({ queryKey: ["kpis"] });
      setApprovedDtId(plan?.dt_id ?? null);
      setDemoStep((s) => Math.max(s, 4));
      notify(
        `Work Order ${wo?.id ?? ""} Approved`,
        `Dispatched to lineman with ${plan?.rebalance_moves.length ?? 6} meter-move instructions.`
      );
    },
  });

  const woPatchMut = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) => api.patchWorkOrder(id, status),
    onSuccess: (wo) => {
      qc.invalidateQueries({ queryKey: ["workorders"] });
      qc.invalidateQueries({ queryKey: ["kpis"] });
      qc.invalidateQueries({ queryKey: ["dts"] });
      notify(`Work Order ${wo.id} → ${wo.status.toUpperCase()}`, `Updated ${wo.dt_id} closed-loop state.`);
    },
  });

  const gisMut = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "accept" | "field_check" }) => api.resolveGIS(id, action),
    onSuccess: (_, vars) => {
      qc.invalidateQueries({ queryKey: ["phaseMap", selectedDtId] });
      notify(
        `GIS Record ${vars.id}`,
        vars.action === "accept" ? "Inferred phase accepted into GIS registry." : "Flagged for physical lineman field check."
      );
    },
  });

  const clockMut = useMutation({
    mutationFn: (p: { action: string; target?: string; speed?: number }) => api.simClock(p.action, p.target, p.speed),
    onSuccess: (_, vars) => {
      qc.invalidateQueries();
      if (vars.action === "play") {
        setIsPlaying(true);
        notify("Simulation Clock Running", `Streaming 15-min smart-meter intervals at ${simSpeed}× speed.`);
      } else if (vars.action === "pause") {
        setIsPlaying(false);
        notify("Simulation Clock Paused", "Time progression paused. Use Jump buttons or Play to resume.");
      } else if (vars.action === "speed" && vars.speed) {
        setSimSpeed(vars.speed as 1 | 600);
        notify(`Clock Speed Set to ${vars.speed}×`, vars.speed === 600 ? "Fast-forward mode enabled (15 sim-min every 1.5s)." : "Normal 1× replay speed.");
      } else if (vars.action === "jump") {
        if (vars.target === "next_morning") {
          setDemoStep(5);
          notify("Jumped to Next Morning (+24h)", "Closed-loop verifier checked imbalance < 10% & load ≤ 100%: Work Orders verified & DT-0457 turned GREEN.");
        } else {
          notify(`Clock Jumped to ${vars.target} UTC`, "Actual load curve updated up to the selected time.");
        }
      }
    },
  });

  const scenarioMut = useMutation({
    mutationFn: (scenario: string) => api.simScenario(scenario),
    onSuccess: (_, scenario) => {
      setPlan(null);
      qc.invalidateQueries();
      if (scenario === "reset") {
        setActiveScenario("heatwave");
        setIsPlaying(false);
        setSimSpeed(1);
        setDemoStep(1);
        notify("Demo Reset to 09:00 Seed", "DT-0457 restored to RED (124.2% load, 38% imbalance). Ready for walkthrough.");
      } else if (scenario === "heatwave") {
        setActiveScenario("heatwave");
        setSelectedDtId("DT-0457");
        notify("Heatwave Scenario Active", "DT-0457 pushed to 124.2% evening peak & 118.4 °C hot-spot.");
      } else if (scenario === "cloudy_afternoon") {
        setActiveScenario("cloudy_afternoon");
        setSelectedDtId("DT-0318");
        notify("Cloudy Afternoon Active", "Rooftop solar generation dropped; midday reverse-flow reduced on DT-0318.");
      } else if (scenario === "ev_surge") {
        setActiveScenario("ev_surge");
        setSelectedDtId("DT-0912");
        notify("EV Surge Scenario Active", "Evening EV + AC charging spiked DT-0912 to 121.0% load (115.2 °C).");
      } else if (scenario === "lineman_completes") {
        setDemoStep((s) => Math.max(s, 4));
        notify("Lineman Completed Field Fix", "6 connections moved R → B on DT-0457. Click 'Next Morning (Verify)' to close the loop!");
      }
    },
  });

  // Live clock progression when Play is active
  useEffect(() => {
    if (!isPlaying) return;
    const intervalMs = simSpeed === 600 ? 1800 : 4000;
    const id = setInterval(() => {
      const curIso = kpis?.sim_clock;
      if (!curIso) return;
      const next = new Date(new Date(curIso).getTime() + (simSpeed === 600 ? 60 : 15) * 60 * 1000);
      api.simClock("jump", next.toISOString()).then(() => qc.invalidateQueries());
    }, intervalMs);
    return () => clearInterval(id);
  }, [isPlaying, simSpeed, kpis?.sim_clock, qc]);

  const exportCsv = () => {
    const headers = "dt_id,feeder_id,kva_rating,risk_score,band,pct_rating,imbalance_pct,hotspot_c\n";
    const rows = ranked
      .map((d) => `${d.id},${d.feeder_id},${d.kva_rating},${d.risk_score},${d.band},${d.pct_rating},${d.imbalance_pct},${d.hotspot_c}`)
      .join("\n");
    const blob = new Blob([headers + rows], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "gridsentinel_circle_report.csv";
    a.click();
  };

  const formatIstClock = (iso?: string) => {
    if (!iso) return "14:30 IST";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso.slice(11, 16);
    const ist = new Date(d.getTime() + 5.5 * 3600 * 1000);
    return `${ist.toISOString().slice(0, 10)} · ${String(ist.getUTCHours()).padStart(2, "0")}:${String(
      ist.getUTCMinutes()
    ).padStart(2, "0")} IST`;
  };

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Frosted Header Bar — Row 1: Brand + Nav + Live, Row 2: Search + Utility Controls */}
      <header className="sticky top-0 z-30 bg-white/90 backdrop-blur-md border-b border-[#BDD8E9] px-6 py-2.5 space-y-2.5">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 shrink-0">
            <img
              src="/logo-icon.png"
              alt="GridSentinel Logo"
              className="w-10 h-10 rounded-xl object-cover shadow-sm border border-[#BDD8E9]/60"
            />
            <div>
              <div className="font-bold text-base leading-tight tracking-tight text-[#001D39]">GridSentinel</div>
              <div className="text-[11px] font-semibold text-[#49769F] uppercase tracking-wider">Anna Nagar Circle</div>
            </div>
          </div>

          <nav className="hidden md:flex items-center gap-1 bg-[#e8f1f8] p-1 rounded-xl border border-[#BDD8E9]/70 text-[13px] shrink-0">
            {[
              { id: "overview", label: "Overview", icon: LayoutGrid },
              { id: "dt", label: "Transformers", icon: Activity },
              { id: "workorders", label: "Work Orders", icon: ClipboardList },
              { id: "gis", label: "GIS Corrections", icon: GitCompare },
              { id: "reports", label: "Reports", icon: FileBarChart2 },
            ].map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setTab(item.id as Tab)}
                  className={`flex items-center gap-1.5 px-3.5 py-2 rounded-lg whitespace-nowrap transition-all ${
                    active
                      ? "bg-[#001D39] text-white font-semibold shadow-sm"
                      : "text-[#49769F] hover:text-[#001D39] hover:bg-white/70 font-medium"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  {item.label}
                </button>
              );
            })}
          </nav>

          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border whitespace-nowrap shrink-0 ${
              wsConnected
                ? "bg-teal-50 text-teal-800 border-teal-200"
                : "bg-slate-50 text-slate-600 border-slate-200"
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${wsConnected ? "bg-teal-500 animate-pulse" : "bg-slate-400"}`} />
            {wsConnected ? "Live Stream" : "Sync"}
          </span>
        </div>

        {/* Row 2: Search bar to end of line */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#BDD8E9]/50 text-xs">
          <div className="relative flex-1 min-w-[220px] max-w-md">
            <Search className="w-4 h-4 text-[#49769F] absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search DT-0457, feeder, or recommended action..."
              className="pl-10 pr-4 py-2 w-full rounded-full bg-[#f1f6fa] border border-[#BDD8E9] text-xs text-[#001D39] placeholder-[#6EA2B3] focus:outline-none focus:ring-2 focus:ring-[#4E8EA2]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 bg-[#f1f6fa] border border-[#BDD8E9] px-3.5 py-2 rounded-full font-mono text-xs text-[#001D39] tabular-nums whitespace-nowrap">
              <Clock className="w-3.5 h-3.5 text-[#49769F]" />
              {formatIstClock(kpis?.sim_clock)}
            </div>

            {role === "admin" && (
              <button
                onClick={() => setDirectorOpen((v) => !v)}
                title="Toggle Simulation & Scenario Controls"
                className={`px-3.5 py-2 rounded-full font-semibold flex items-center gap-1.5 border whitespace-nowrap transition ${
                  directorOpen
                    ? "bg-[#0A4174] text-white border-[#0A4174]"
                    : "bg-white text-[#0A4174] border-[#BDD8E9]"
                }`}
              >
                <Sliders className="w-3.5 h-3.5" />
                Director
              </button>
            )}

            <button
              onClick={() => setShowGuide((v) => !v)}
              title="Show 5-Step Judge Walkthrough"
              className={`px-3.5 py-2 rounded-full font-semibold flex items-center gap-1.5 border whitespace-nowrap transition ${
                showGuide ? "bg-teal-50 text-teal-800 border-teal-200" : "bg-white text-[#49769F] border-[#BDD8E9]"
              }`}
            >
              <HelpCircle className="w-3.5 h-3.5" />
              Guide
            </button>

            <select
              value={role}
              onChange={(e) => {
                const r = e.target.value as "engineer" | "admin";
                setRole(r);
                notify(
                  r === "admin" ? "Switched to Admin View" : "Switched to Engineer View",
                  r === "admin"
                    ? "Demo Director controls enabled for scenario simulation."
                    : "DISCOM Engineer operational view (Demo Director hidden)."
                );
              }}
              className="border border-[#BDD8E9] rounded-full px-3.5 py-2 text-xs bg-white font-semibold text-[#001D39]"
            >
              <option value="admin">Admin (Demo)</option>
              <option value="engineer">Engineer</option>
            </select>
          </div>
        </div>
      </header>

      {/* Demo Director Bar */}
      {directorOpen && role === "admin" && (
        <div className="bg-[#001D39] text-slate-100 px-6 py-3.5 flex flex-wrap items-center gap-3 text-[13px] border-b border-[#0A4174] shadow-md">
          <div className="flex items-center gap-2 pr-3 border-r border-slate-700">
            <Sliders className="w-4 h-4 text-[#7BBDE8]" />
            <span className="font-bold text-[#7BBDE8] uppercase tracking-wider text-xs">Demo Director</span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => clockMut.mutate({ action: "play" })}
              title="Start streaming 15-min intervals forward"
              className={`px-3.5 py-1.5 rounded-full flex items-center gap-1.5 transition font-semibold ${
                isPlaying ? "bg-teal-600 text-white ring-2 ring-teal-300" : "bg-[#0A4174] hover:bg-[#49769F]"
              }`}
            >
              <Play className="w-3.5 h-3.5" /> {isPlaying ? "Playing..." : "Play"}
            </button>
            <button
              onClick={() => clockMut.mutate({ action: "pause" })}
              title="Pause simulation clock"
              className={`px-3.5 py-1.5 rounded-full flex items-center gap-1.5 transition font-semibold ${
                !isPlaying ? "bg-white/20 text-white border border-white/30" : "bg-[#0A4174] hover:bg-[#49769F]"
              }`}
            >
              <Pause className="w-3.5 h-3.5" /> Pause
            </button>
            <button
              onClick={() => clockMut.mutate({ action: "speed", speed: simSpeed === 600 ? 1 : 600 })}
              title="Toggle replay speed between 1× and 600×"
              className={`px-3.5 py-1.5 rounded-full font-semibold transition ${
                simSpeed === 600 ? "bg-[#7BBDE8] text-[#001D39] font-bold" : "bg-white/10 hover:bg-white/20"
              }`}
            >
              {simSpeed}× Speed
            </button>
            <button onClick={() => clockMut.mutate({ action: "jump", target: "09:00" })} title="Jump clock to 09:00 UTC (morning alert)" className="px-3.5 py-1.5 bg-white/10 hover:bg-white/20 rounded-full font-medium">09:00</button>
            <button onClick={() => clockMut.mutate({ action: "jump", target: "18:00" })} title="Jump clock to 18:00 UTC (evening peak)" className="px-3.5 py-1.5 bg-white/10 hover:bg-white/20 rounded-full font-medium">18:00 Peak</button>
            <button
              onClick={() => clockMut.mutate({ action: "jump", target: "next_morning" })}
              title="Advance +24h to auto-verify completed work orders"
              className="px-4 py-1.5 bg-teal-600 hover:bg-teal-500 rounded-full font-semibold text-white shadow-sm"
            >
              Next Morning (Verify)
            </button>
          </div>

          <div className="h-5 w-px bg-slate-700 hidden xl:block" />

          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-300 font-medium">Scenarios:</span>
            <button
              onClick={() => scenarioMut.mutate("heatwave")}
              title="Stress DT-0457 to 124.2% load & 118.4°C hot-spot"
              className={`px-3.5 py-1.5 rounded-full border transition font-medium ${
                activeScenario === "heatwave"
                  ? "bg-red-600 text-white border-red-400 font-semibold"
                  : "bg-red-500/20 hover:bg-red-500/35 text-red-200 border-red-400/30"
              }`}
            >
              Heatwave
            </button>
            <button
              onClick={() => scenarioMut.mutate("cloudy_afternoon")}
              title="Drop midday solar reverse-flow on DT-0318"
              className={`px-3.5 py-1.5 rounded-full transition font-medium ${
                activeScenario === "cloudy_afternoon" ? "bg-[#4E8EA2] text-white font-semibold" : "bg-white/10 hover:bg-white/20"
              }`}
            >
              Cloudy
            </button>
            <button
              onClick={() => scenarioMut.mutate("ev_surge")}
              title="Spike EV + AC evening load on DT-0912 to 121%"
              className={`px-3.5 py-1.5 rounded-full border transition font-medium ${
                activeScenario === "ev_surge"
                  ? "bg-amber-500 text-[#001D39] border-amber-300 font-semibold"
                  : "bg-amber-500/20 hover:bg-amber-500/35 text-amber-200 border-amber-400/30"
              }`}
            >
              EV Surge
            </button>
            <button
              onClick={() => scenarioMut.mutate("lineman_completes")}
              title="Simulate lineman moving 6 connections R → B in the field"
              className="px-4 py-1.5 bg-[#4E8EA2] hover:bg-[#6EA2B3] rounded-full font-semibold text-white"
            >
              Lineman Completes
            </button>
          </div>

          <button
            onClick={() => scenarioMut.mutate("reset")}
            title="Reset all 120 DTs and work orders to initial 09:00 seed"
            className="ml-auto px-3.5 py-1.5 bg-white/10 hover:bg-white/20 rounded-full flex items-center gap-1.5 font-medium"
          >
            <RotateCcw className="w-3.5 h-3.5" /> Reset
          </button>
        </div>
      )}

      {/* Main Bento Container */}
      <main className="p-5 space-y-5 flex-1 max-w-[1600px] w-full mx-auto">
        {/* 5-Step Judge Walkthrough Strip */}
        {showGuide && (
          <div className="bento-card px-5 py-4 flex flex-wrap items-center justify-between gap-3 bg-gradient-to-r from-white/95 to-[#e8f1f8]/95">
            <div className="flex items-center gap-2.5 text-sm">
              <div className="p-1.5 rounded-lg bg-[#0A4174]/10 text-[#0A4174]">
                <Sparkles className="w-4 h-4" />
              </div>
              <div>
                <div className="font-bold text-[#001D39]">Judge Demo Guide — DT-0457 Closed-Loop Story</div>
                <div className="text-xs text-[#49769F]">Click each step in order to watch DT-0457 go from Red to Verified Green</div>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {[
                { n: 1, label: "1. Inspect Red DT-0457", action: () => { setSelectedDtId("DT-0457"); setTab("dt"); setDemoStep(2); } },
                { n: 2, label: "2. Generate Plan", action: () => { setSelectedDtId("DT-0457"); setTab("dt"); planMut.mutate("DT-0457"); } },
                { n: 3, label: "3. Approve Work Order", action: () => { if (plan) approveMut.mutate(); else { setTab("dt"); notify("Step 2 First", "Click 'Generate Plan' before approving the work order."); } } },
                { n: 4, label: "4. Lineman Completes", action: () => scenarioMut.mutate("lineman_completes") },
                { n: 5, label: "5. Next Morning Verify", action: () => clockMut.mutate({ action: "jump", target: "next_morning" }) },
              ].map((st) => (
                <button
                  key={st.n}
                  onClick={st.action}
                  className={`px-3.5 py-2 rounded-full font-semibold transition border ${
                    demoStep > st.n
                      ? "bg-teal-100 text-teal-800 border-teal-300"
                      : demoStep === st.n
                      ? "bg-[#001D39] text-white border-[#001D39] shadow-sm"
                      : "bg-white text-[#49769F] border-[#BDD8E9] hover:border-[#0A4174] hover:text-[#001D39]"
                  }`}
                >
                  {demoStep > st.n ? `✓ ${st.label}` : st.label}
                </button>
              ))}
            </div>
          </div>
        )}
        {/* Live Alert Ticker (Inspiration 4) */}
        {ranked[0]?.band === "red" && tab === "overview" && (
          <div className="bento-card px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 border-l-4 border-l-red-500">
            <div className="flex items-center gap-3 text-[13px]">
              <span className="px-2.5 py-1 rounded-full bg-red-100 text-red-700 font-bold uppercase text-[11px]">Live Alert</span>
              <span className="font-medium text-[#001D39]">
                <strong>{ranked[0].id}</strong> ({ranked[0].feeder_id}) projected at{" "}
                <strong>{ranked[0].pct_rating}%</strong> load ({ranked[0].hotspot_c} °C hot-spot) during evening peak.
              </span>
            </div>
            <button
              onClick={() => {
                setSelectedDtId(ranked[0].id);
                setTab("dt");
              }}
              className="px-3.5 py-1.5 rounded-full bg-[#e8f1f8] hover:bg-[#BDD8E9]/60 text-xs font-semibold text-[#001D39] flex items-center gap-1.5"
            >
              Open Optimiser <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {tab === "overview" && (
          <>
            {/* Top Bento Row: 4 KPI Cards + 1 Oceanic Dark Quick-Action Card (Inspirations 1 & 6) */}
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
              <div className="bento-card p-4 flex flex-col justify-between">
                <div className="flex items-center justify-between text-xs text-[#49769F] font-medium">
                  <span>Transformers</span>
                  <Activity className="w-4 h-4 text-[#0A4174]" />
                </div>
                <div className="text-3xl font-bold mt-2 tabular-nums text-[#001D39]">{kpis?.dts_monitored ?? 120}</div>
                <div className="text-[11px] text-[#4E8EA2] font-medium mt-1">100% virtual-metered</div>
              </div>

              <div className="bento-card p-4 flex flex-col justify-between">
                <div className="flex items-center justify-between text-xs text-[#49769F] font-medium">
                  <span>High Risk (24h)</span>
                  <Flame className="w-4 h-4 text-red-500" />
                </div>
                <div className="flex items-baseline gap-2 mt-2">
                  <span className="text-3xl font-bold tabular-nums text-red-600">{kpis?.high_risk_24h ?? 4}</span>
                  <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-red-100 text-red-700 font-semibold">Action</span>
                </div>
                <div className="text-[11px] text-[#49769F] mt-1">Before 18:00 IST peak</div>
              </div>

              <div className="bento-card p-4 flex flex-col justify-between">
                <div className="flex items-center justify-between text-xs text-[#49769F] font-medium">
                  <span>Verified Fixes</span>
                  <ShieldCheck className="w-4 h-4 text-teal-600" />
                </div>
                <div className="flex items-baseline gap-2 mt-2">
                  <span className="text-3xl font-bold tabular-nums text-teal-700">{kpis?.verified_work_orders ?? 1}</span>
                  <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-teal-100 text-teal-800 font-semibold">Closed-loop</span>
                </div>
                <div className="text-[11px] text-[#49769F] mt-1">{kpis?.overload_hours_avoided ?? 46.5} h avoided</div>
              </div>

              <div className="bento-card p-4 flex flex-col justify-between">
                <div className="flex items-center justify-between text-xs text-[#49769F] font-medium">
                  <span>Reverse Flow</span>
                  <Sun className="w-4 h-4 text-amber-500" />
                </div>
                <div className="text-3xl font-bold mt-2 tabular-nums text-amber-600">{kpis?.reverse_flow_events ?? 21}</div>
                <div className="text-[11px] text-[#49769F] mt-1">Midday PV back-feed</div>
              </div>

              <div className="bento-dark p-4 col-span-2 lg:col-span-1 flex flex-col justify-between">
                <div className="text-[11px] uppercase tracking-wider text-[#7BBDE8] font-semibold">Phase-ID & GIS</div>
                <div className="flex items-center justify-between mt-1">
                  <div>
                    <div className="text-2xl font-bold tabular-nums">{kpis?.phase_id_accuracy_pct ?? 96.8}%</div>
                    <div className="text-[11px] text-slate-300">Phase-ID accuracy</div>
                  </div>
                  <button
                    onClick={() => setTab("dt")}
                    className="p-2 rounded-xl bg-white/15 hover:bg-white/25 transition"
                    title="Inspect Selected DT"
                  >
                    <ArrowRight className="w-4 h-4 text-white" />
                  </button>
                </div>
                <div className="text-[11px] text-[#BDD8E9] mt-1">GIS recovered: {kpis?.gis_recovered_pct ?? 93.2}%</div>
              </div>
            </div>

            {/* Map-First Split Row (Inspirations 3 & 4) */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              <div className="lg:col-span-7 bento-card p-4">
                <div className="flex items-center justify-between mb-3">
                  <div>
                    <h2 className="text-sm font-bold text-[#001D39]">Anna Nagar Feeder Circle — Live Risk Map</h2>
                    <p className="text-[11px] text-[#49769F]">Click any transformer marker to inspect virtual meter & AI insights</p>
                  </div>
                </div>
                <CircleMap
                  dts={dts}
                  selectedId={selectedDtId}
                  selectedDetail={dtDetail}
                  onSelect={(id) => {
                    setSelectedDtId(id);
                    setPlan(null);
                  }}
                  onInspect={() => setTab("dt")}
                />
              </div>

              <div className="lg:col-span-5 bento-card p-4 flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <h2 className="text-sm font-bold text-[#001D39]">{selectedDtId} — Loading vs Rated Capacity</h2>
                    <span className="text-[11px] font-medium text-[#49769F]">IST (Local)</span>
                  </div>
                  <p className="text-[11px] text-[#49769F] mb-2">Actual load, 24-h LightGBM P50/P10–P90 band, & solar</p>
                  <LoadVsRatingChart series={series} kvaRating={dtDetail?.kva_rating ?? 100} height={240} />
                </div>

                {/* Risk Spectrum Bar (Inspiration 3) */}
                <div className="mt-2 pt-3 border-t border-[#BDD8E9]/50">
                  <div className="flex items-center justify-between text-[11px] mb-1.5">
                    <span className="font-semibold text-[#001D39]">24-h Thermal & Overload Spectrum</span>
                    <span className="text-[#49769F] tabular-nums">Score: <strong className="text-[#001D39]">{dtDetail?.risk_score ?? 0}/100</strong></span>
                  </div>
                  <RiskSpectrumBar score={dtDetail?.risk_score ?? 0} />
                </div>
              </div>
            </div>

            {/* Bottom Bento Row: At-Risk Table + Phase Bars + Circle Health Donut & Progress Rings (Inspirations 1 & 6) */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              <div className="lg:col-span-6 bento-card p-4">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                  <h2 className="text-sm font-bold text-[#001D39]">Top At-Risk Transformers</h2>
                  <div className="flex items-center gap-2">
                    <div className="relative">
                      <Search className="w-3.5 h-3.5 text-[#49769F] absolute left-2.5 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                        placeholder="Filter DT or feeder..."
                        className="pl-8 pr-3 py-1 w-40 rounded-full bg-[#f1f6fa] border border-[#BDD8E9] text-xs text-[#001D39] placeholder-[#6EA2B3] focus:outline-none focus:ring-2 focus:ring-[#4E8EA2]"
                      />
                    </div>
                    <span className="text-xs text-[#49769F] font-medium">{filteredRanked.length} DTs</span>
                  </div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[#49769F] border-b border-[#BDD8E9]/60">
                      <tr>
                        <th className="py-2 px-2.5 font-semibold">DT ID</th>
                        <th className="py-2 px-2.5 font-semibold">Band</th>
                        <th className="py-2 px-2.5 font-semibold">Hot-spot</th>
                        <th className="py-2 px-2.5 font-semibold">Imbalance</th>
                        <th className="py-2 px-2.5 font-semibold">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#BDD8E9]/40">
                      {filteredRanked.slice(0, 5).map((d) => (
                        <tr
                          key={d.id}
                          onClick={() => {
                            setSelectedDtId(d.id);
                            setPlan(null);
                            setTab("dt");
                          }}
                          className="hover:bg-[#e8f1f8]/60 cursor-pointer transition"
                        >
                          <td className="py-2.5 px-2.5 font-mono font-bold text-[#001D39]">{d.id}</td>
                          <td className="py-2.5 px-2.5">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                                d.band === "red"
                                  ? "bg-red-100 text-red-700"
                                  : d.band === "amber"
                                  ? "bg-amber-100 text-amber-700"
                                  : "bg-teal-100 text-teal-800"
                              }`}
                            >
                              {d.band}
                            </span>
                          </td>
                          <td className="py-2.5 px-2.5 tabular-nums font-medium">{d.hotspot_c} °C</td>
                          <td className="py-2.5 px-2.5 tabular-nums">{d.imbalance_pct}%</td>
                          <td className="py-2.5 px-2.5 text-[#49769F] truncate max-w-[180px]">{d.recommended_action}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="lg:col-span-3 bento-card p-4">
                <div className="flex items-center justify-between mb-1">
                  <h2 className="text-sm font-bold text-[#001D39]">Phase Balance ({selectedDtId})</h2>
                  <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                    (dtDetail?.imbalance_pct ?? 0) > 15 ? "bg-red-100 text-red-700" : "bg-teal-100 text-teal-800"
                  }`}>
                    {dtDetail?.imbalance_pct ?? 0}%
                  </span>
                </div>
                <p className="text-[11px] text-[#49769F] mb-1 tabular-nums">Neutral: <strong>{dtDetail?.i_neutral ?? 0} A</strong></p>
                <PhaseBarChart kvaR={dtDetail?.kva_r ?? 0} kvaY={dtDetail?.kva_y ?? 0} kvaB={dtDetail?.kva_b ?? 0} height={185} />
              </div>

              <div className="lg:col-span-3 bento-card p-4 flex flex-col justify-between">
                <h2 className="text-sm font-bold text-[#001D39]">Circle Health & Model Proof</h2>
                <CircleHealthDonut dts={dts} height={135} />
                <div className="flex items-center justify-around pt-1 border-t border-[#BDD8E9]/50">
                  <ProgressRing value={kpis?.phase_id_accuracy_pct ?? 97} label="Phase ID" color="#0A4174" />
                  <ProgressRing value={kpis?.gis_recovered_pct ?? 93} label="GIS Fix" color="#0d9488" />
                </div>
              </div>
            </div>
          </>
        )}

        {tab === "dt" && dtDetail && (
          <div className="space-y-5">
            <div className="bento-card p-5 flex flex-wrap items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2.5">
                  <h2 className="text-xl font-bold tracking-tight text-[#001D39]">{dtDetail.id}</h2>
                  <span
                    className={`text-xs px-2.5 py-0.5 rounded-full font-bold uppercase ${
                      dtDetail.band === "red"
                        ? "bg-red-100 text-red-700"
                        : dtDetail.band === "amber"
                        ? "bg-amber-100 text-amber-700"
                        : "bg-teal-100 text-teal-800"
                    }`}
                  >
                    {dtDetail.band} · Risk {dtDetail.risk_score}
                  </span>
                  <span className="text-xs bg-[#e8f1f8] text-[#0A4174] px-2.5 py-0.5 rounded-full font-medium">
                    Confidence: {dtDetail.confidence}
                  </span>
                </div>
                <p className="text-xs text-[#49769F] mt-1.5">
                  {dtDetail.feeder_id} · {dtDetail.kva_rating} kVA ({dtDetail.design_std}) · {dtDetail.consumer_count} consumers · Neutral {dtDetail.i_neutral} A
                </p>
              </div>
              <div className="flex items-center gap-2.5">
                <button
                  onClick={() => {
                    setApprovedDtId(null);
                    planMut.mutate(dtDetail.id);
                  }}
                  disabled={planMut.isPending}
                  className={`px-4 py-2 rounded-xl text-xs font-semibold shadow-sm transition ${
                    plan?.dt_id === dtDetail.id
                      ? "bg-[#0A4174] hover:bg-[#001D39] text-white ring-2 ring-[#7BBDE8]/50"
                      : "bg-[#001D39] hover:bg-[#0A4174] text-white"
                  }`}
                >
                  {planMut.isPending
                    ? "Optimising..."
                    : plan?.dt_id === dtDetail.id
                    ? "✓ Plan Generated (Re-run)"
                    : "Generate Plan"}
                </button>
                {plan && (
                  <button
                    onClick={() => approveMut.mutate()}
                    disabled={approveMut.isPending || approvedDtId === dtDetail.id}
                    className={`px-4 py-2 rounded-xl text-xs font-semibold shadow-sm transition ${
                      approvedDtId === dtDetail.id
                        ? "bg-teal-100 text-teal-800 border border-teal-300 cursor-default"
                        : "bg-teal-600 hover:bg-teal-700 text-white"
                    }`}
                  >
                    {approveMut.isPending
                      ? "Approving..."
                      : approvedDtId === dtDetail.id
                      ? "✓ Work Order Approved"
                      : "Approve Work Order"}
                  </button>
                )}
              </div>
            </div>

            {plan && (
              <div className="bento-card p-5 space-y-3 border-l-4 border-l-teal-600">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-bold text-[#001D39]">
                    Optimised Action Plan — {plan.rebalance_moves.length} Phase Moves + {plan.load_shift_homes.length} Load-Shift Homes
                  </h3>
                  <div className="flex items-center gap-2.5 text-xs font-medium tabular-nums">
                    <span className="bg-[#e8f1f8] px-2.5 py-1 rounded-full text-[#001D39]">
                      Imbalance: {plan.imbalance_before_pct}% → <strong>{plan.imbalance_after_pct}%</strong>
                    </span>
                    <span className="bg-[#e8f1f8] px-2.5 py-1 rounded-full text-[#001D39]">
                      Peak: {plan.peak_before_pct}% → <strong>{plan.peak_after_pct}%</strong>
                    </span>
                    <span className="bg-[#e8f1f8] px-2.5 py-1 rounded-full text-[#001D39]">
                      Hot-spot: {plan.hotspot_before_c}°C → <strong>{plan.hotspot_after_c}°C</strong>
                    </span>
                  </div>
                </div>
                <BeforeAfterChart plan={plan} kvaRating={dtDetail.kva_rating} />
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="bento-card p-4">
                <h3 className="text-sm font-bold mb-2">Load vs Rating (P10–P90 Band & Solar · IST)</h3>
                <LoadVsRatingChart series={series} kvaRating={dtDetail.kva_rating} />
              </div>
              <div className="bento-card p-4">
                <h3 className="text-sm font-bold mb-2">IEC 60076-7 Thermal & Ageing (IST)</h3>
                <HotspotChart series={series} />
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              <div className="bento-dark p-4">
                <h3 className="text-sm font-bold mb-3 flex items-center gap-1.5 text-[#7BBDE8]">
                  <AlertTriangle className="w-4 h-4 text-amber-400" /> Why {dtDetail.band.toUpperCase()}?
                </h3>
                <ul className="space-y-2 text-xs text-slate-200">
                  {dtDetail.drivers.map((drv, i) => (
                    <li key={i} className="flex items-start gap-2 bg-white/10 p-2.5 rounded-xl">
                      <span className="w-1.5 h-1.5 rounded-full bg-[#7BBDE8] mt-1.5 shrink-0" />
                      <span>{drv}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="lg:col-span-2 bento-card p-4">
                <h3 className="text-sm font-bold mb-2">GIS vs Inferred Phase Map (Voltage Correlation)</h3>
                <div className="max-h-52 overflow-y-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[#49769F] border-b border-[#BDD8E9]/60 sticky top-0 bg-white">
                      <tr>
                        <th className="py-2 px-2.5">Consumer</th>
                        <th className="py-2 px-2.5">Pole</th>
                        <th className="py-2 px-2.5">GIS Phase</th>
                        <th className="py-2 px-2.5">Inferred</th>
                        <th className="py-2 px-2.5">Confidence</th>
                        <th className="py-2 px-2.5">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#BDD8E9]/40">
                      {phaseMap.slice(0, 15).map((p) => (
                        <tr key={p.consumer_id}>
                          <td className="py-1.5 px-2.5 font-mono font-semibold">{p.consumer_id}</td>
                          <td className="py-1.5 px-2.5">{p.pole_id}</td>
                          <td className="py-1.5 px-2.5">{p.phase_gis}</td>
                          <td className="py-1.5 px-2.5 font-bold text-teal-700">{p.phase_inferred}</td>
                          <td className="py-1.5 px-2.5 tabular-nums">{p.map_confidence.toFixed(2)}</td>
                          <td className="py-1.5 px-2.5">
                            <span className={`px-2 py-0.5 rounded-full text-[11px] ${
                              p.gis_status === "auto_corrected" ? "bg-blue-50 text-blue-700" : p.gis_status === "field_check" ? "bg-amber-50 text-amber-700" : "bg-slate-100 text-slate-600"
                            }`}>
                              {p.gis_status}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
        )}

        {tab === "workorders" && (
          <WorkOrdersView
            workOrders={workOrders}
            onPatch={(id, status) => woPatchMut.mutate({ id, status })}
          />
        )}

        {tab === "gis" && (
          <GISView
            selectedDtId={selectedDtId}
            phaseMap={phaseMap}
            kpis={kpis}
            onResolve={(id, action) => gisMut.mutate({ id, action })}
          />
        )}

        {tab === "reports" && (
          <ReportsView kpis={kpis} ranked={ranked} onExportCsv={exportCsv} />
        )}
      </main>

      {/* Live Action Feedback Toast */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 max-w-sm bento-dark px-4 py-3 border border-[#4E8EA2]/60 shadow-2xl flex items-start gap-3">
          <div className="w-2 h-2 rounded-full bg-teal-400 mt-1.5 shrink-0 animate-pulse" />
          <div className="text-xs flex-1">
            <div className="font-bold text-white">{toast.title}</div>
            <div className="text-slate-300 mt-0.5 leading-snug">{toast.detail}</div>
          </div>
          <button onClick={() => setToast(null)} className="text-slate-400 hover:text-white text-xs font-bold">✕</button>
        </div>
      )}
    </div>
  );
}
