import { useEffect, useRef } from "react";
import * as echarts from "echarts";
import type { DTSummary, PlanResponse, SeriesPoint } from "../api";

function useEChart(option: echarts.EChartsOption, deps: unknown[]) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current);
    chart.setOption(option);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return ref;
}

function fmtTime(iso: string) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16);
  const ist = new Date(d.getTime() + 5.5 * 3600 * 1000);
  const hh = String(ist.getUTCHours()).padStart(2, "0");
  const mm = String(ist.getUTCMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

export function LoadVsRatingChart({
  series,
  kvaRating,
  height = 250,
}: {
  series: SeriesPoint[];
  kvaRating: number;
  height?: number;
}) {
  const times = series.map((s) => fmtTime(s.ts));
  const actual = series.map((s) => s.actual_kva);
  const p50 = series.map((s) => s.p50_kva);
  const p10 = series.map((s) => s.p10_kva ?? 0);
  const bandDiff = series.map((s) =>
    s.p90_kva != null && s.p10_kva != null ? Math.max(0, +(s.p90_kva - s.p10_kva).toFixed(2)) : 0
  );
  const pv = series.map((s) => s.pv_kw);

  const ref = useEChart(
    {
      tooltip: {
        trigger: "axis",
        backgroundColor: "rgba(0, 29, 57, 0.94)",
        borderColor: "#49769F",
        textStyle: { color: "#f8fafc", fontSize: 12 },
      },
      legend: {
        data: ["Actual load", "Forecast P50", "Solar gen", "Rated capacity"],
        top: 0,
        right: 4,
        textStyle: { fontSize: 11, color: "#49769F" },
      },
      grid: { left: 46, right: 16, top: 36, bottom: 26 },
      xAxis: {
        type: "category",
        data: times,
        axisLine: { lineStyle: { color: "#BDD8E9" } },
        axisLabel: { fontSize: 10, color: "#49769F", interval: 11 },
      },
      yAxis: {
        type: "value",
        name: "kVA",
        nameTextStyle: { color: "#49769F", fontSize: 10 },
        splitLine: { lineStyle: { color: "rgba(189, 216, 233, 0.35)" } },
        axisLabel: { fontSize: 10, color: "#49769F" },
      },
      series: [
        {
          name: "P10 base",
          type: "line",
          data: p10,
          stack: "pband",
          symbol: "none",
          lineStyle: { opacity: 0 },
          silent: true,
        },
        {
          name: "P10-P90",
          type: "line",
          data: bandDiff,
          stack: "pband",
          symbol: "none",
          lineStyle: { opacity: 0 },
          areaStyle: { color: "rgba(123, 189, 232, 0.25)" },
          silent: true,
        },
        {
          name: "Solar gen",
          type: "line",
          data: pv,
          smooth: true,
          symbol: "none",
          itemStyle: { color: "#f59e0b" },
          lineStyle: { color: "#f59e0b", width: 1.6 },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: "rgba(245, 158, 11, 0.32)" },
              { offset: 1, color: "rgba(245, 158, 11, 0.02)" },
            ]),
          },
        },
        {
          name: "Forecast P50",
          type: "line",
          data: p50,
          smooth: true,
          symbol: "none",
          itemStyle: { color: "#0A4174" },
          lineStyle: { color: "#0A4174", width: 2.2, type: "dashed" },
        },
        {
          name: "Actual load",
          type: "line",
          data: actual,
          smooth: true,
          symbol: "none",
          itemStyle: { color: "#0d9488" },
          lineStyle: { color: "#0d9488", width: 3 },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: "rgba(13, 148, 136, 0.22)" },
              { offset: 1, color: "rgba(13, 148, 136, 0.0)" },
            ]),
          },
        },
        {
          name: "Rated capacity",
          type: "line",
          data: times.map(() => kvaRating),
          symbol: "none",
          itemStyle: { color: "#dc2626" },
          lineStyle: { color: "#dc2626", width: 1.5, type: "solid" },
          markPoint: {
            symbol: "roundRect",
            symbolSize: [74, 20],
            data: [{ name: "Rated", coord: [12, kvaRating], value: `${kvaRating} kVA` }],
            itemStyle: { color: "#dc2626" },
            label: { fontSize: 10, color: "#fff", fontWeight: 600 },
          },
        },
      ],
    },
    [series, kvaRating]
  );

  return <div ref={ref} style={{ height }} className="w-full" />;
}

export function PhaseBarChart({
  kvaR,
  kvaY,
  kvaB,
  height = 180,
}: {
  kvaR: number;
  kvaY: number;
  kvaB: number;
  height?: number;
}) {
  const ref = useEChart(
    {
      tooltip: {
        trigger: "axis",
        backgroundColor: "rgba(0, 29, 57, 0.94)",
        borderColor: "#49769F",
        textStyle: { color: "#f8fafc", fontSize: 12 },
      },
      grid: { left: 38, right: 12, top: 22, bottom: 26 },
      xAxis: {
        type: "category",
        data: ["R-Phase", "Y-Phase", "B-Phase"],
        axisLine: { lineStyle: { color: "#BDD8E9" } },
        axisLabel: { fontSize: 11, color: "#001D39", fontWeight: 600 },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: "rgba(189, 216, 233, 0.35)" } },
        axisLabel: { fontSize: 10, color: "#49769F" },
      },
      series: [
        {
          type: "bar",
          barWidth: "46%",
          label: { show: true, position: "top", fontSize: 11, fontWeight: 600, color: "#001D39", formatter: "{c} kVA" },
          data: [
            { value: kvaR, itemStyle: { color: "#ef4444", borderRadius: [8, 8, 0, 0] } },
            { value: kvaY, itemStyle: { color: "#f59e0b", borderRadius: [8, 8, 0, 0] } },
            { value: kvaB, itemStyle: { color: "#0A4174", borderRadius: [8, 8, 0, 0] } },
          ],
        },
      ],
    },
    [kvaR, kvaY, kvaB]
  );
  return <div ref={ref} style={{ height }} className="w-full" />;
}

export function CircleHealthDonut({ dts, height = 180 }: { dts: DTSummary[]; height?: number }) {
  const red = dts.filter((d) => d.band === "red").length;
  const amber = dts.filter((d) => d.band === "amber").length;
  const green = dts.filter((d) => d.band === "green").length;

  const ref = useEChart(
    {
      tooltip: { trigger: "item", backgroundColor: "rgba(0, 29, 57, 0.94)", textStyle: { color: "#fff", fontSize: 12 } },
      series: [
        {
          type: "pie",
          radius: ["60%", "84%"],
          center: ["50%", "50%"],
          avoidLabelOverlap: false,
          label: {
            show: true,
            position: "center",
            formatter: `${dts.length}\nDTs`,
            fontSize: 16,
            fontWeight: 700,
            color: "#001D39",
            lineHeight: 20,
          },
          data: [
            { value: green, name: "Healthy (Green)", itemStyle: { color: "#0d9488" } },
            { value: amber, name: "Watch (Amber)", itemStyle: { color: "#f59e0b" } },
            { value: red, name: "At Risk (Red)", itemStyle: { color: "#dc2626" } },
          ],
        },
      ],
    },
    [red, amber, green, dts.length]
  );
  return <div ref={ref} style={{ height }} className="w-full" />;
}

export function HotspotChart({ series, height = 240 }: { series: SeriesPoint[]; height?: number }) {
  const times = series.map((s) => fmtTime(s.ts));
  const ref = useEChart(
    {
      tooltip: {
        trigger: "axis",
        backgroundColor: "rgba(0, 29, 57, 0.94)",
        borderColor: "#49769F",
        textStyle: { color: "#f8fafc", fontSize: 12 },
      },
      legend: { data: ["Top-oil °C", "Hot-spot P90 °C", "IEC Limit (120 °C)"], top: 0, textStyle: { fontSize: 11, color: "#49769F" } },
      grid: { left: 46, right: 16, top: 34, bottom: 26 },
      xAxis: { type: "category", data: times, axisLabel: { fontSize: 10, color: "#49769F", interval: 11 } },
      yAxis: { type: "value", name: "°C", min: 40, splitLine: { lineStyle: { color: "rgba(189, 216, 233, 0.35)" } }, axisLabel: { fontSize: 10, color: "#49769F" } },
      series: [
        {
          name: "Top-oil °C",
          type: "line",
          data: series.map((s) => s.top_oil_c),
          smooth: true,
          symbol: "none",
          itemStyle: { color: "#4E8EA2" },
          lineStyle: { color: "#4E8EA2", width: 2 },
        },
        {
          name: "Hot-spot P90 °C",
          type: "line",
          data: series.map((s) => s.hotspot_p90),
          smooth: true,
          symbol: "none",
          itemStyle: { color: "#ea580c" },
          lineStyle: { color: "#ea580c", width: 2.5 },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: "rgba(234, 88, 12, 0.24)" },
              { offset: 1, color: "rgba(234, 88, 12, 0.01)" },
            ]),
          },
        },
        {
          name: "IEC Limit (120 °C)",
          type: "line",
          data: times.map(() => 120),
          symbol: "none",
          itemStyle: { color: "#dc2626" },
          lineStyle: { color: "#dc2626", width: 1.5, type: "dashed" },
        },
      ],
    },
    [series]
  );
  return <div ref={ref} style={{ height }} className="w-full" />;
}

export function BeforeAfterChart({ plan, kvaRating }: { plan: PlanResponse; kvaRating: number }) {
  const times = plan.before_after_series.map((p) => fmtTime(p.ts));
  const ref = useEChart(
    {
      tooltip: {
        trigger: "axis",
        backgroundColor: "rgba(0, 29, 57, 0.94)",
        borderColor: "#49769F",
        textStyle: { color: "#f8fafc", fontSize: 12 },
      },
      legend: { data: ["Before (kVA)", "With GridSentinel (kVA)", "Rated (100%)"], top: 0, textStyle: { fontSize: 11, color: "#49769F" } },
      grid: { left: 46, right: 16, top: 34, bottom: 26 },
      xAxis: { type: "category", data: times, axisLabel: { fontSize: 10, color: "#49769F", interval: 11 } },
      yAxis: { type: "value", name: "kVA", splitLine: { lineStyle: { color: "rgba(189, 216, 233, 0.35)" } }, axisLabel: { fontSize: 10, color: "#49769F" } },
      series: [
        {
          name: "Before (kVA)",
          type: "line",
          data: plan.before_after_series.map((p) => p.before_kva),
          smooth: true,
          symbol: "none",
          itemStyle: { color: "#94a3b8" },
          lineStyle: { color: "#94a3b8", width: 2, type: "dashed" },
        },
        {
          name: "With GridSentinel (kVA)",
          type: "line",
          data: plan.before_after_series.map((p) => p.after_kva),
          smooth: true,
          symbol: "none",
          itemStyle: { color: "#0d9488" },
          lineStyle: { color: "#0d9488", width: 3 },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: "rgba(13, 148, 136, 0.24)" },
              { offset: 1, color: "rgba(13, 148, 136, 0.02)" },
            ]),
          },
        },
        {
          name: "Rated (100%)",
          type: "line",
          data: times.map(() => kvaRating),
          symbol: "none",
          itemStyle: { color: "#dc2626" },
          lineStyle: { color: "#dc2626", width: 1.5 },
        },
      ],
    },
    [plan, kvaRating]
  );
  return <div ref={ref} style={{ height: 250 }} className="w-full" />;
}

export function ABComparisonChart({ height = 220 }: { height?: number }) {
  const ref = useEChart(
    {
      tooltip: {
        trigger: "axis",
        backgroundColor: "rgba(0, 29, 57, 0.94)",
        borderColor: "#49769F",
        textStyle: { color: "#f8fafc", fontSize: 12 },
      },
      legend: {
        data: ["Control DTs (No Action)", "GridSentinel Treated DTs"],
        top: 0,
        textStyle: { fontSize: 11, color: "#49769F" },
      },
      grid: { left: 44, right: 16, top: 36, bottom: 26 },
      xAxis: {
        type: "category",
        data: ["Overload Hrs / Mo", "Avg Imbalance (%)", "Peak Loading (%)"],
        axisLine: { lineStyle: { color: "#BDD8E9" } },
        axisLabel: { fontSize: 11, color: "#001D39", fontWeight: 600 },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: "rgba(189, 216, 233, 0.35)" } },
        axisLabel: { fontSize: 10, color: "#49769F" },
      },
      series: [
        {
          name: "Control DTs (No Action)",
          type: "bar",
          barWidth: "28%",
          data: [68.4, 24.8, 114.2],
          itemStyle: { color: "#94a3b8", borderRadius: [6, 6, 0, 0] },
        },
        {
          name: "GridSentinel Treated DTs",
          type: "bar",
          barWidth: "28%",
          data: [14.2, 7.6, 93.4],
          itemStyle: { color: "#0d9488", borderRadius: [6, 6, 0, 0] },
        },
      ],
    },
    []
  );
  return <div ref={ref} style={{ height }} className="w-full" />;
}
