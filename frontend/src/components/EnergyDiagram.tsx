import { forwardRef } from "react";
import { DiagramResult } from "../api";

// 反応エネルギー図（SVG）。手で作った energy_diagram と同じ形：段ごとの横線・点線の連結・上に値・下にラベル。
const W = 960;
const H = 520;
const M = { l: 78, r: 24, t: 48, b: 96 };

function niceStep(range: number) {
  const raw = range / 5;
  const p = Math.pow(10, Math.floor(Math.log10(raw || 1)));
  const n = raw / p;
  return (n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10) * p;
}

function splitLabel(s: string): string[] {
  // 「A + B + C」は 2 行目以降に「+ …」を回す（手で作った図と同じ）
  const parts = s.split(/\s+\+\s+/);
  if (parts.length === 1 || s.length <= 16) return [s];
  if (parts.length === 2) return [parts[0], "+ " + parts[1]];
  return [parts[0] + " + " + parts[1], ...parts.slice(2).map((p) => "+ " + p)];
}

type Props = { res: DiagramResult; title: string };

const EnergyDiagram = forwardRef<SVGSVGElement, Props>(function EnergyDiagram({ res, title }, ref) {
  const pts = res.states.map((s, i) => ({ i, v: s.rel, label: s.label, ts: s.is_ts }));
  const vals = pts.map((p) => p.v).filter((v): v is number => v !== null);
  let lo = Math.min(0, ...vals);
  let hi = Math.max(0, ...vals);
  if (hi - lo < 1) hi = lo + 1;
  const step = niceStep(hi - lo);
  lo = Math.floor((lo - step * 0.4) / step) * step;
  hi = Math.ceil((hi + step * 0.3) / step) * step;
  const pw = W - M.l - M.r;
  const ph = H - M.t - M.b;
  const y = (v: number) => M.t + ph - ((v - lo) / (hi - lo)) * ph;
  const n = Math.max(pts.length, 1);
  const slot = pw / n;
  const bar = Math.min(150, slot * 0.6);
  const cx = (i: number) => M.l + slot * (i + 0.5);
  const ticks: number[] = [];
  for (let t = lo; t <= hi + 1e-9; t += step) ticks.push(Math.round(t * 1000) / 1000);
  const ylabel = res.label;
  const fmt = (v: number) => (v < 0 ? "−" : "") + Math.abs(v).toFixed(1);

  return (
    <svg ref={ref} viewBox={`0 0 ${W} ${H}`} xmlns="http://www.w3.org/2000/svg" className="ediag" role="img"
      aria-label={`${ylabel} の反応エネルギー図：` + pts.map((p) => `${p.label} ${p.v === null ? "値なし" : fmt(p.v)}`).join("、")}
      style={{ fontFamily: "'Segoe UI', 'Yu Gothic UI', 'Meiryo', 'Hiragino Sans', sans-serif" }}>
      <rect x="0" y="0" width={W} height={H} fill="#FFFFFF" />
      <text x={W / 2} y={22} fontSize="14" textAnchor="middle" fill="#17191C">{title}</text>
      {/* y 軸 */}
      <line x1={M.l} y1={M.t - 8} x2={M.l} y2={M.t + ph} stroke="#17191C" strokeWidth="1.2" />
      {ticks.map((t) => (
        <g key={t}>
          <line x1={M.l - 6} y1={y(t)} x2={M.l} y2={y(t)} stroke="#17191C" strokeWidth="1.2" />
          <text x={M.l - 10} y={y(t) + 5} fontSize="15" textAnchor="end" fill="#17191C">{t < 0 ? "−" + Math.abs(t) : t}</text>
        </g>
      ))}
      <line x1={M.l} y1={y(0)} x2={W - M.r} y2={y(0)} stroke="#DDDDDD" strokeWidth="1" />
      <text transform={`translate(${24}, ${M.t + ph / 2}) rotate(-90)`} fontSize="16" textAnchor="middle" fill="#17191C">
        <tspan fontStyle="italic">{ylabel}</tspan> (kcal mol<tspan dy="-6" fontSize="11">−1</tspan><tspan dy="6">)</tspan>
      </text>
      {/* 連結の点線 */}
      {pts.slice(1).map((p, k) => {
        const a = pts[k];
        if (a.v === null || p.v === null) return null;
        return <line key={"c" + k} x1={cx(a.i) + bar / 2} y1={y(a.v)} x2={cx(p.i) - bar / 2} y2={y(p.v)}
          stroke="#8A8A8A" strokeWidth="1.6" strokeDasharray="5 4" />;
      })}
      {/* 段 */}
      {pts.map((p) => {
        const color = p.ts ? "#C0392B" : "#222222";
        const lines = splitLabel(p.label);
        if (p.v === null) {
          return (
            <g key={p.i}>
              <text x={cx(p.i)} y={M.t + ph / 2} fontSize="13" textAnchor="middle" fill="#8A3E05">値なし</text>
              {lines.map((l, k) => <text key={k} x={cx(p.i)} y={M.t + ph / 2 + 20 + k * 18} fontSize="14" textAnchor="middle" fill="#17191C">{l}</text>)}
            </g>
          );
        }
        const v = p.v;
        return (
          <g key={p.i}>
            <line x1={cx(p.i) - bar / 2} y1={y(v)} x2={cx(p.i) + bar / 2} y2={y(v)} stroke={color} strokeWidth="6" />
            <text x={cx(p.i)} y={y(v) - 14} fontSize="20" fontWeight="700" textAnchor="middle" fill={color}>{fmt(v)}</text>
            {lines.map((l, k) => (
              <text key={k} x={cx(p.i)} y={y(v) + 28 + k * 19} fontSize="15" textAnchor="middle" fill="#17191C">{l}</text>
            ))}
          </g>
        );
      })}
    </svg>
  );
});

export default EnergyDiagram;

export function downloadSvg(svg: SVGSVGElement, name: string) {
  const s = new XMLSerializer().serializeToString(svg);
  const blob = new Blob(['<?xml version="1.0" encoding="UTF-8"?>\n' + s], { type: "image/svg+xml" });
  trigger(URL.createObjectURL(blob), name + ".svg");
}

export function downloadPng(svg: SVGSVGElement, name: string, scale = 2) {
  const s = new XMLSerializer().serializeToString(svg);
  const img = new Image();
  img.onload = () => {
    const c = document.createElement("canvas");
    c.width = W * scale;
    c.height = H * scale;
    const ctx = c.getContext("2d")!;
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.drawImage(img, 0, 0, c.width, c.height);
    c.toBlob((b) => b && trigger(URL.createObjectURL(b), name + ".png"), "image/png");
  };
  img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(s);
}

function trigger(url: string, filename: string) {
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
