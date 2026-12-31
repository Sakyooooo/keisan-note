import { useEffect, useRef } from "react";
import Plotly from "plotly.js-dist-min";
import { OptStep } from "../api";

const HARTREE = 627.5095;

// 最適化の収束グラフ：上はエネルギー（最後の点との差、kcal/mol）、下は力と変位（対数）
export default function OptChart({ steps, name }: { steps: OptStep[]; name: string }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!el.current || steps.length === 0) return;
    const x = steps.map((s) => s.step);
    const last = [...steps].reverse().find((s) => s.e_scf !== null)?.e_scf ?? 0;
    const dE = steps.map((s) => (s.e_scf === null ? null : (s.e_scf - last) * HARTREE));
    const conv = steps.map((s) => {
      try {
        return (JSON.parse(s.converged_flags) as boolean[]).filter(Boolean).length;
      } catch {
        return 0;
      }
    });
    const data = [
      { x, y: dE, type: "scatter", mode: "lines+markers", name: "ΔE (kcal/mol)", line: { color: "#0B5F86", width: 1.5 }, marker: { size: 4 }, yaxis: "y", text: conv.map((c) => `YES ${c}/4`), hovertemplate: "step %{x}<br>ΔE %{y:.3f} kcal/mol<br>%{text}<extra></extra>" },
      { x, y: steps.map((s) => s.max_force), type: "scatter", mode: "lines", name: "Max Force", line: { color: "#C2410C", width: 1.2 }, yaxis: "y2" },
      { x, y: steps.map((s) => s.rms_force), type: "scatter", mode: "lines", name: "RMS Force", line: { color: "#C2410C", width: 1, dash: "dot" }, yaxis: "y2" },
      { x, y: steps.map((s) => s.max_disp), type: "scatter", mode: "lines", name: "Max Disp.", line: { color: "#6D28D9", width: 1.2 }, yaxis: "y2" },
    ];
    const layout = {
      height: 300,
      margin: { l: 56, r: 12, t: 8, b: 30 },
      font: { size: 11, family: "inherit" },
      paper_bgcolor: "#FFFFFF",
      plot_bgcolor: "#FFFFFF",
      showlegend: true,
      legend: { orientation: "h", y: -0.1, font: { size: 10 } },
      grid: { rows: 2, columns: 1, pattern: "independent" },
      xaxis: { title: { text: "" }, gridcolor: "#EFEFEA", anchor: "y" },
      xaxis2: { title: { text: "" }, gridcolor: "#EFEFEA", anchor: "y2", matches: "x" },
      yaxis: { title: { text: "ΔE (kcal/mol)" }, gridcolor: "#EFEFEA", domain: [0.55, 1] },
      yaxis2: { title: { text: "力・変位" }, type: "log", gridcolor: "#EFEFEA", domain: [0, 0.45], exponentformat: "e" },
    };
    (data[1] as any).xaxis = "x2";
    (data[2] as any).xaxis = "x2";
    (data[3] as any).xaxis = "x2";
    Plotly.react(el.current, data, layout, {
      displaylogo: false,
      responsive: true,
      toImageButtonOptions: { format: "svg", filename: `${name}_opt` },
      modeBarButtonsToRemove: ["lasso2d", "select2d"],
    });
  }, [steps, name]);
  useEffect(() => {
    const node = el.current;
    return () => {
      if (node) Plotly.purge(node);
    };
  }, []);
  if (steps.length === 0) return null;
  return <div ref={el} className="chart" />;
}
