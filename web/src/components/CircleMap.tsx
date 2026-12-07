import { useEffect, useRef } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { ArrowRight, Sparkles } from "lucide-react";
import type { DTDetail, DTSummary } from "../api";

const BAND_COLORS: Record<string, string> = {
  red: "#dc2626",
  amber: "#f59e0b",
  green: "#0d9488",
};

export function CircleMap({
  dts,
  selectedId,
  selectedDetail,
  onSelect,
  onInspect,
}: {
  dts: DTSummary[];
  selectedId: string;
  selectedDetail?: DTDetail;
  onSelect: (id: string) => void;
  onInspect: () => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: "https://tiles.openfreemap.org/styles/positron",
      center: [80.2115, 13.085],
      zoom: 13.4,
      attributionControl: false,
    });
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-left");
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    markersRef.current.forEach((m) => m.remove());
    markersRef.current = [];

    dts.forEach((d) => {
      const el = document.createElement("button");
      const isSelected = d.id === selectedId;
      el.className = `rounded-full border-2 border-white shadow-md cursor-pointer transition-all ${
        d.band === "red" ? "dt-marker-red" : ""
      }`;
      el.style.width = isSelected ? "18px" : d.band === "red" ? "14px" : "10px";
      el.style.height = isSelected ? "18px" : d.band === "red" ? "14px" : "10px";
      el.style.backgroundColor = BAND_COLORS[d.band] || "#0d9488";
      el.style.outline = isSelected ? "2.5px solid #001D39" : "none";
      el.title = `${d.id} · ${d.band.toUpperCase()} · ${d.pct_rating}% load · ${d.hotspot_c}°C`;
      el.onclick = () => onSelect(d.id);

      const marker = new maplibregl.Marker({ element: el }).setLngLat([d.lon, d.lat]).addTo(map);
      markersRef.current.push(marker);
    });
  }, [dts, selectedId, onSelect]);

  const redCount = dts.filter((d) => d.band === "red").length;
  const amberCount = dts.filter((d) => d.band === "amber").length;
  const greenCount = dts.filter((d) => d.band === "green").length;

  return (
    <div className="relative w-full h-[360px] rounded-2xl overflow-hidden border border-[#BDD8E9] bg-[#eaf3f8] shadow-inner">
      <div ref={containerRef} className="w-full h-full" />

      {/* Top-left floating band summary pill (Inspiration 4) */}
      <div className="absolute top-3 left-12 bg-white/95 backdrop-blur-md px-3.5 py-1.5 rounded-full text-xs font-semibold flex items-center gap-3.5 shadow-sm border border-[#BDD8E9]/80">
        <span className="flex items-center gap-1.5 text-slate-700">
          <span className="w-2.5 h-2.5 rounded-full bg-red-600 inline-block" /> {redCount} Red
        </span>
        <span className="flex items-center gap-1.5 text-slate-700">
          <span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" /> {amberCount} Amber
        </span>
        <span className="flex items-center gap-1.5 text-slate-700">
          <span className="w-2.5 h-2.5 rounded-full bg-teal-600 inline-block" /> {greenCount} Green
        </span>
      </div>

      {/* Floating Glassmorphic DT Inspector Card (Inspiration 3) */}
      {selectedDetail && (
        <div className="hidden md:flex flex-col w-64 absolute top-3 right-3 bg-white/92 backdrop-blur-md rounded-2xl p-3.5 shadow-lg border border-[#BDD8E9] text-xs">
          <div className="flex items-center justify-between">
            <div>
              <div className="font-bold text-sm text-[#001D39]">{selectedDetail.id}</div>
              <div className="text-[11px] text-[#49769F]">{selectedDetail.feeder_id} · {selectedDetail.kva_rating} kVA</div>
            </div>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                selectedDetail.band === "red"
                  ? "bg-red-100 text-red-700"
                  : selectedDetail.band === "amber"
                  ? "bg-amber-100 text-amber-700"
                  : "bg-teal-100 text-teal-800"
              }`}
            >
              {selectedDetail.band}
            </span>
          </div>

          <div className="mt-2.5">
            <div className="flex justify-between text-[11px] text-[#49769F] mb-1">
              <span>Transformer Health</span>
              <span className="font-semibold text-[#001D39] tabular-nums">Risk {selectedDetail.risk_score}</span>
            </div>
            <div className="w-full h-1.5 rounded-full bg-slate-200 overflow-hidden">
              <div
                className={`h-full rounded-full ${
                  selectedDetail.band === "red" ? "bg-red-600" : selectedDetail.band === "amber" ? "bg-amber-500" : "bg-teal-600"
                }`}
                style={{ width: `${Math.min(100, selectedDetail.risk_score)}%` }}
              />
            </div>
          </div>

          <div className="mt-2.5 space-y-1 text-[11px] border-t border-slate-100 pt-2 tabular-nums">
            <div className="flex justify-between">
              <span className="text-[#49769F]">Peak Loading</span>
              <span className="font-semibold text-[#001D39]">{selectedDetail.pct_rating}%</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#49769F]">Winding Hot-spot</span>
              <span className="font-semibold text-[#001D39]">{selectedDetail.hotspot_c} °C</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#49769F]">Phase Imbalance</span>
              <span className="font-semibold text-[#001D39]">{selectedDetail.imbalance_pct}%</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#49769F]">Neutral Current</span>
              <span className="font-semibold text-[#001D39]">{selectedDetail.i_neutral} A</span>
            </div>
          </div>

          <div className="mt-2.5 rounded-xl bg-[#001D39] text-white p-2.5 space-y-1.5">
            <div className="flex items-center gap-1 text-[10px] font-semibold text-[#7BBDE8] uppercase tracking-wider">
              <Sparkles className="w-3 h-3" /> AI Insights
            </div>
            <div className="text-[11px] text-slate-200 leading-snug">
              {selectedDetail.drivers[0] || selectedDetail.recommended_action}
            </div>
            <button
              onClick={onInspect}
              className="w-full mt-1 py-1.5 rounded-lg bg-[#4E8EA2] hover:bg-[#6EA2B3] text-white font-medium text-[11px] flex items-center justify-center gap-1 transition"
            >
              Inspect & Optimise <ArrowRight className="w-3 h-3" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
