import { forwardRef, useRef, useState } from "react";
import { DiagramResult } from "../api";
import { Atom, atomColor, atomRadius, dragRotate, isMetal, project, Projected, View, viewMat } from "./molview";

// 反応エネルギー図（SVG）。手で作った energy_diagram と同じ形：段ごとの横線・点線の連結・上に値・下にラベル。
const W = 960;
const H0 = 520;
const H1 = 760; // 構造を載せるときの高さ
const REST_LH = 16; // 「＋他 n 分子」の行の高さ
const M = { l: 78, r: 24, t: 48, b: 96, b2: 64, gap: 78 }; // b2・gap は上下に分けたときの下の余白と、上下の間

function niceStep(range: number) {
  const raw = range / 5;
  const p = Math.pow(10, Math.floor(Math.log10(raw || 1)));
  const n = raw / p;
  return (n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10) * p;
}

/** 文字のおよその幅（15 px の字）。全角は半角の約 2 倍 */
const textWidth = (s: string) => [...s].reduce((a, ch) => a + (ch.charCodeAt(0) > 0xff ? 15 : 8), 0);

function splitLabel(s: string, room: number): string[] {
  // 「A + B + C」は 2 行目以降に「+ …」を回す（手で作った図と同じ）。段の幅に入らないときは、1 行目も 1 つだけにする
  const parts = s.split(/\s+\+\s+/);
  if (parts.length === 1 || (s.length <= 16 && textWidth(s) <= room)) return [s];
  const two = parts[0] + " + " + parts[1];
  if (parts.length === 2 || textWidth(two) > room) return [parts[0], ...parts.slice(1).map((p) => "+ " + p)];
  return [two, ...parts.slice(2).map((p) => "+ " + p)];
}

/** 名前にも構造にも出していない、待っているだけの分子（名前と数） */
function restOf(s: DiagramResult["states"][number], hide: string[]): { name: string; n: number }[] {
  const shown = new Set(s.label.split(/\s+\+\s+/).map((x) => x.trim()));
  const out = new Map<string, number>();
  s.items.forEach((it) => { if (hide.includes(it.key) && !shown.has(it.name)) out.set(it.name, (out.get(it.name) || 0) + 1); });
  return [...out].map(([name, n]) => ({ name, n }));
}

export type MolViews = Record<string, View>;
export type Offset = { x: number; y: number };
/** 図の高さ（構造を載せるときは高くする）。上下に分けるときは、1 画面に収まる高さにする */
export function diagramHeight(res: DiagramResult, structs = true, rows = 1) {
  if (rows === 2) return H0 * 2;
  return structs && res.states.some((s) => s.structures && s.structures.length) ? H1 : H0;
}
/** 上下に分けない図の段数の上限。これより多い図は、指定がなければ上下 2 つに分ける */
const ONE_ROW_MAX = 10;
export function diagramRows(res: DiagramResult, want?: number) {
  const n = res.states.length;
  if (n < 5) return 1;
  return want === 1 || want === 2 ? want : n > ONE_ROW_MAX ? 2 : 1;
}
/** 上下に分ける位置（上の最後の段の番号）。まん中あたりの安定構造のうち、いちばん低い段で分ける */
function splitAt(res: DiagramResult) {
  const n = res.states.length, mid = (n - 1) / 2, span = Math.max(1, n * 0.15);
  let best = Math.round(mid), low = Infinity;
  res.states.forEach((s, i) => {
    if (Math.abs(i - mid) <= span && !s.is_ts && s.rel !== null && s.rel < low) { low = s.rel; best = i; }
  });
  return best;
}
export const DIAGRAM_W = W;
const SLOT_MIN = 120; // 1 段あたりの最小の幅。段の名前と構造が隣と重ならないようにする
/** 図の標準の横幅。横に並ぶのが 10 段までは決まった幅、それより多いと段の数に合わせて広げる */
export function diagramWidth(res: DiagramResult, rows = 1) {
  const n = rows === 2 ? Math.max(splitAt(res) + 1, res.states.length - splitAt(res)) : res.states.length;
  return n <= ONE_ROW_MAX ? W : M.l + M.r + SLOT_MIN * n;
}
export type ViewBox = { x: number; y: number; w: number; h: number };

type Props = {
  res: DiagramResult; title: string; structs?: boolean; showH?: boolean;
  /** 図の横幅（viewBox の単位）。全画面では画面の縦横比に合わせて広げる */
  width?: number;
  /** 図の高さ（viewBox の単位）。全画面で縦が余るときに伸ばす */
  height?: number;
  /** 2 なら図を上下 2 つに分ける（下は上の最後の段から続ける） */
  rows?: number;
  /** 拡大しているときに見せる範囲（viewBox）。null なら全体 */
  view?: ViewBox | null;
  /** false で各段の名前（状態のラベル）を描かない */
  labels?: boolean;
  /** 段ごとの、構造を隠した計算と「＋他 n 分子」を開いているか。なければ「＋他 n 分子」を描かない */
  rest?: { hide: string[]; open: boolean }[];
  onRest?: (state: number) => void;
  views?: (MolViews | undefined)[]; offsets?: (Offset | undefined)[];
  onView?: (state: number, key: string, v: View | undefined) => void;
  onOffset?: (state: number, o: Offset | undefined) => void;
};

/** 球棒モデル。pr（投影済み）を中心 (cx, cy)・倍率 sc で描く。 */
function Mol({ id, pr, sc, cx, cy, interactive, onDown, onReset }: {
  id: string; // 段の番号と、その段で何番目の構造か（書き出しで使う）
  pr: Projected; sc: number; cx: number; cy: number; interactive: boolean;
  onDown?: (e: React.PointerEvent) => void; onReset?: () => void;
}) {
  if (!pr.pts.length) return null;
  const ox = cx - ((pr.minX + pr.maxX) / 2) * sc;
  const oy = cy - ((pr.minY + pr.maxY) / 2) * sc;
  const X = (v: number) => ox + v * sc;
  const Y = (v: number) => oy + v * sc;
  const bw = Math.max(0.8, Math.min(3, 0.14 * sc));
  // 奥から順に描く（z は奥が大きい）
  type It = { z: number; el: JSX.Element };
  const items: It[] = [];
  pr.bonds.forEach(([i, j, weak], k) => {
    const a = pr.pts[i], b = pr.pts[j];
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    if (weak) {
      // 金属の近くにあるが配位していない（弱い接触）：細い灰色の点線
      items.push({ z: Math.max(a.z, b.z) + 0.01, el: (
        <line key={"b" + k} x1={X(a.x)} y1={Y(a.y)} x2={X(b.x)} y2={Y(b.y)} stroke="#9AA3AD" strokeWidth={Math.max(0.6, bw * 0.45)}
          strokeDasharray={`${Math.max(1.5, bw)} ${Math.max(1.5, bw * 1.2)}`} strokeLinecap="round" />) });
      return;
    }
    items.push({ z: Math.max(a.z, b.z) + 0.01, el: (
      <g key={"b" + k}>
        <line x1={X(a.x)} y1={Y(a.y)} x2={X(mx)} y2={Y(my)} stroke={a.el === "H" ? "#B8B8B8" : atomColor(a.el)} strokeWidth={bw} strokeLinecap="round" />
        <line x1={X(mx)} y1={Y(my)} x2={X(b.x)} y2={Y(b.y)} stroke={b.el === "H" ? "#B8B8B8" : atomColor(b.el)} strokeWidth={bw} strokeLinecap="round" />
      </g>) });
  });
  const labelAll = sc >= 22;
  pr.pts.forEach((p, k) => {
    const r = Math.max(1.2, atomRadius(p.el) * sc);
    const metal = isMetal(p.el);
    items.push({ z: p.z, el: (
      <g key={"a" + k}>
        <circle cx={X(p.x)} cy={Y(p.y)} r={r} fill={atomColor(p.el)} stroke={p.el === "H" ? "#9A9A9A" : "#222"} strokeWidth={Math.max(0.4, r * 0.12)} />
        {(metal || (labelAll && p.el !== "C" && p.el !== "H")) && (
          <text x={X(p.x)} y={Y(p.y) + (metal ? -r - 3 : 3.5)} fontSize={metal ? 12 : 9} fontWeight="700" textAnchor="middle"
            fill={metal ? "#0B4F8A" : "#FFFFFF"}>{p.el}</text>
        )}
      </g>) });
  });
  items.sort((a, b) => b.z - a.z);
  const bx = X(pr.minX) - 4, by = Y(pr.minY) - (pr.pts.some((p) => isMetal(p.el)) ? 14 : 4);
  return (
    <g data-mol={id} data-at={`${cx} ${cy} ${sc}`} onPointerDown={interactive ? onDown : undefined} onDoubleClick={interactive ? onReset : undefined}
      style={interactive ? { cursor: "grab", touchAction: "none" } : undefined}>
      <rect x={bx} y={by} width={X(pr.maxX) + 4 - bx} height={Y(pr.maxY) + 4 - by} fill="#FFFFFF" fillOpacity="0.9" rx="6" />
      {items.map((it) => it.el)}
    </g>
  );
}

type Sz = { w: number; h: number };
const GAP = 22; // 「+」の幅（px）
/** 化学種の並べ方（横一列・縦一列・大きいものの下に残りを横一列）から、いちばん大きく描けるものを選ぶ。 */
function arrange(sz: Sz[], W: number, H: number) {
  const n = sz.length;
  const sumW = sz.reduce((a, s) => a + s.w, 0), sumH = sz.reduce((a, s) => a + s.h, 0);
  const maxW = Math.max(...sz.map((s) => s.w)), maxH = Math.max(...sz.map((s) => s.h));
  const cands: { sc: number; kind: "row" | "col" | "two" }[] = [
    { sc: Math.min((W - GAP * (n - 1)) / sumW, H / maxH), kind: "row" },
    { sc: Math.min(W / maxW, (H - GAP * (n - 1)) / sumH), kind: "col" },
  ];
  if (n >= 3) {
    const rest = sz.slice(1);
    const rw = rest.reduce((a, s) => a + s.w, 0), rh = Math.max(...rest.map((s) => s.h));
    cands.push({ sc: Math.min(W / sz[0].w, (W - GAP * (rest.length - 1)) / rw, (H - GAP) / (sz[0].h + rh)), kind: "two" });
  }
  const best = cands.reduce((a, b) => (b.sc > a.sc ? b : a));
  const sc = Math.max(1, Math.min(best.sc, 40));
  // 各化学種の中心（box の左上が 0,0）と「+」の位置
  const centers: { x: number; y: number }[] = [];
  const plus: { x: number; y: number }[] = [];
  const row = (items: number[], y0: number, rowH: number) => {
    const tw = items.reduce((a, k) => a + sz[k].w * sc, 0) + GAP * (items.length - 1);
    let x = (W - tw) / 2;
    items.forEach((k, j) => {
      if (j > 0) { plus.push({ x: x + GAP / 2, y: y0 + rowH / 2 }); x += GAP; }
      centers[k] = { x: x + (sz[k].w * sc) / 2, y: y0 + rowH / 2 };
      x += sz[k].w * sc;
    });
    return tw;
  };
  let usedH: number;
  if (best.kind === "row") {
    usedH = maxH * sc;
    row(sz.map((_, k) => k), 0, usedH);
  } else if (best.kind === "col") {
    usedH = sumH * sc + GAP * (n - 1);
    let y = 0;
    sz.forEach((s, k) => {
      if (k > 0) { plus.push({ x: W / 2, y: y + GAP / 2 }); y += GAP; }
      centers[k] = { x: W / 2, y: y + (s.h * sc) / 2 };
      y += s.h * sc;
    });
  } else {
    const h0 = sz[0].h * sc, rh = Math.max(...sz.slice(1).map((s) => s.h)) * sc;
    centers[0] = { x: W / 2, y: h0 / 2 };
    plus.push({ x: W / 2, y: h0 + GAP / 2 });
    row(sz.slice(1).map((_, k) => k + 1), h0 + GAP, rh);
    usedH = h0 + GAP + rh;
  }
  return { sc, centers, plus, usedH };
}

const EnergyDiagram = forwardRef<SVGSVGElement, Props>(function EnergyDiagram(
  { res, title, structs = true, showH = false, labels = true, rest, onRest, views = [], offsets = [], onView, onOffset, width, height, rows = 1, view }, ref) {
  const W = Math.max(DIAGRAM_W, Math.round(width || DIAGRAM_W));
  const withMol = structs && res.states.some((s) => s.structures && s.structures.length);
  const interactive = !!onView;
  // ドラッグ中の一時的な向き・位置（離したときに保存する）
  const [live, setLive] = useState<{ i: number; key?: string; m?: number[]; off?: Offset } | null>(null);
  const drag = useRef<{ i: number; key: string; move: boolean; x0: number; y0: number; m0: number[]; off0: Offset; k: number; last?: { m?: number[]; off?: Offset } } | null>(null);
  const svgEl = useRef<SVGSVGElement | null>(null);
  const setRef = (el: SVGSVGElement | null) => {
    svgEl.current = el;
    if (typeof ref === "function") ref(el);
    else if (ref) (ref as React.MutableRefObject<SVGSVGElement | null>).current = el;
  };
  const viewOf = (i: number, key: string): View | undefined =>
    live && live.i === i && live.key === key && live.m ? { m: live.m } : views[i]?.[key];
  const offOf = (i: number): Offset => (live && live.i === i && live.off ? live.off : offsets[i] || { x: 0, y: 0 });
  const startDrag = (i: number, key: string) => (e: React.PointerEvent) => {
    e.preventDefault();
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    const r = svgEl.current?.getBoundingClientRect();
    drag.current = { i, key, move: e.shiftKey, x0: e.clientX, y0: e.clientY, m0: viewMat(views[i]?.[key]), off0: offsets[i] || { x: 0, y: 0 },
      // 画面の 1 px が図の何単位か（拡大していると小さくなる）
      k: r && r.width ? (svgEl.current?.viewBox.baseVal.width || W) / r.width : 1 };
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x0, dy = e.clientY - d.y0;
    if (d.move) {
      const off = { x: Math.round(d.off0.x + dx * d.k), y: Math.round(d.off0.y + dy * d.k) };
      d.last = { off };
      setLive({ i: d.i, off });
    } else {
      const m = dragRotate(d.m0, dx, dy);
      d.last = { m };
      setLive({ i: d.i, key: d.key, m });
    }
  };
  const onUp = () => {
    const d = drag.current;
    drag.current = null;
    if (d?.last?.m) onView?.(d.i, d.key, { m: d.last.m });
    if (d?.last?.off) onOffset?.(d.i, d.last.off);
    setLive(null);
  };
  const restLines = res.states.map((s, i) => {
    const r = rest?.[i] ? restOf(s, rest[i].hide) : [];
    if (!r.length) return [];
    const total = r.reduce((a, x) => a + x.n, 0);
    return rest![i].open ? r.map((x) => `+ ${x.name}${x.n > 1 ? ` ×${x.n}` : ""}`) : [`＋他 ${total} 分子`];
  });
  const two = rows === 2;
  const H = Math.round(height || diagramHeight(res, structs, two ? 2 : 1));
  const all = res.states.map((s, i) => ({ i, v: s.rel, label: s.label, ts: s.is_ts }));
  // 上下に分けるときは、上の最後の段を下の最初にもう一度描いて、つながりが分かるようにする
  const cut = two ? splitAt(res) : all.length - 1;
  const parts = two ? [all.slice(0, cut + 1), all.slice(cut)] : [all];
  const n = Math.max(1, ...parts.map((p) => p.length));
  const pw = W - M.l - M.r;
  const slot = pw / n;
  const bar = Math.min(150, slot * 0.6);
  const range = (ps: typeof all) => {
    const vals = ps.map((p) => p.v).filter((v): v is number => v !== null);
    const lo = two && vals.length ? Math.min(...vals) : Math.min(0, ...vals);
    const hi = two && vals.length ? Math.max(...vals) : Math.max(0, ...vals);
    return { lo, hi: hi - lo < 1 ? lo + 1 : hi };
  };
  const ranges = parts.map(range);
  const step = niceStep(Math.max(...ranges.map((r) => r.hi - r.lo)));
  const bounds = ranges.map((r) => ({ lo: Math.floor((r.lo - step * 0.4) / step) * step, hi: Math.ceil((r.hi + step * 0.3) / step) * step }));
  // 目盛りの細かさ（1 kcal/mol の長さ）は上下でそろえ、段の高さをそのまま見比べられるようにする
  const gap = two ? M.gap : 0;
  const total = bounds.reduce((a, b) => a + b.hi - b.lo, 0);
  const plotH = H - M.t - (two ? M.b2 : M.b) - gap;
  let top0 = M.t;
  const panels = parts.map((pts, k) => {
    const { lo, hi } = bounds[k];
    const ph = (plotH * (hi - lo)) / total;
    const top = top0;
    top0 += ph + gap;
    const ticks: number[] = [];
    for (let t = lo; t <= hi + 1e-9; t += step) ticks.push(Math.round(t * 1000) / 1000);
    return { k, pts, lo, hi, ph, top, ticks, cont: k > 0,
      y: (v: number) => top + ph - ((v - lo) / (hi - lo)) * ph,
      cx: (i: number) => M.l + slot * (i - pts[0].i + 0.5) };
  });
  const ylabel = res.label;
  const fmt = (v: number) => (v < 0 ? "−" : "") + Math.abs(v).toFixed(1);

  return (
    <svg ref={setRef} onPointerMove={interactive ? onMove : undefined} onPointerUp={interactive ? onUp : undefined} onPointerCancel={interactive ? onUp : undefined} viewBox={view ? `${view.x} ${view.y} ${view.w} ${view.h}` : `0 0 ${W} ${H}`} data-full={`0 0 ${W} ${H}`} xmlns="http://www.w3.org/2000/svg" className="ediag" role="img"
      aria-label={`${ylabel} の反応エネルギー図：` + all.map((p) => `${p.label} ${p.v === null ? "値なし" : fmt(p.v)}`).join("、")}
      style={{ fontFamily: "'Segoe UI', 'Yu Gothic UI', 'Meiryo', 'Hiragino Sans', sans-serif" }}>
      <rect x="0" y="0" width={W} height={H} fill="#FFFFFF" />
      <text x={W / 2} y={22} fontSize="14" textAnchor="middle" fill="#17191C">{title}</text>
      {panels.map(({ k: pk, pts, lo, hi, ph, top, ticks, cont, y, cx }) => (
        <g key={"panel" + pk}>
          {/* y 軸 */}
          <line x1={M.l} y1={top - 8} x2={M.l} y2={top + ph} stroke="#17191C" strokeWidth="1.2" />
          {ticks.map((t) => (
            <g key={t}>
              <line x1={M.l - 6} y1={y(t)} x2={M.l} y2={y(t)} stroke="#17191C" strokeWidth="1.2" />
              <text x={M.l - 10} y={y(t) + 5} fontSize="15" textAnchor="end" fill="#17191C">{t < 0 ? "−" + Math.abs(t) : t}</text>
            </g>
          ))}
          {lo <= 0 && hi >= 0 && <line x1={M.l} y1={y(0)} x2={W - M.r} y2={y(0)} stroke="#DDDDDD" strokeWidth="1" />}
          <text transform={`translate(${24}, ${top + ph / 2}) rotate(-90)`} fontSize="16" textAnchor="middle" fill="#17191C">
            <tspan fontStyle="italic">{ylabel}</tspan> (kcal mol<tspan dy="-6" fontSize="11">−1</tspan><tspan dy="6">)</tspan>
          </text>
          {/* 連結の点線 */}
          {pts.slice(1).map((p, k) => {
            const a = pts[k];
            if (a.v === null || p.v === null) return null;
            return <line key={"c" + k} x1={cx(a.i) + bar / 2} y1={y(a.v)} x2={cx(p.i) - bar / 2} y2={y(p.v)}
              stroke="#8A8A8A" strokeWidth="1.6" strokeDasharray="5 4" />;
          })}
          {/* 構造（段の上か下の空いているほう。状態の化学種を「+」でつないで全部） */}
          {withMol && pts.map((p) => {
            const sts = res.states[p.i].structures || [];
            if (!sts.length || p.v === null || (cont && p === pts[0])) return null; // 続きの最初の段の構造は上にある
            const v = p.v;
            const nl = labels ? splitLabel(p.label, slot - 6).length : 0;
            const restH = restLines[p.i].length * REST_LH;
            const w = Math.min(slot * 0.98, 300 * Math.max(1, Math.min(2, slot / 192)));
            const aboveTop = top - 6, aboveBot = y(v) - 40;
            const belowTop = (nl ? y(v) + 28 + (nl - 1) * 19 + 12 : y(v) + 16) + restH, belowBot = top + ph + 4;
            const up = aboveBot - aboveTop >= belowBot - belowTop;
            const room = up ? aboveBot - aboveTop : belowBot - belowTop;
            const h = Math.max(60, Math.min(200 * Math.max(1, H / H1), room));
            // 大きさと並べ方は既定の向きで決める（回している間に大きさが変わらないように）
            const base = sts.map((st) => project(st.atoms as Atom[], undefined, showH));
            const lay = arrange(base.map((b) => ({ w: b.maxX - b.minX + 0.6, h: b.maxY - b.minY + 0.9 })), w, h);
            const off = offOf(p.i);
            const left = cx(p.i) - w / 2 + off.x;
            const molTop = (up ? aboveBot - lay.usedH : belowTop) + off.y;
            return (
              <g key={"m" + p.i}>
                {sts.map((st, k) => (
                  <Mol key={st.key + k} id={`${p.i} ${k}`} pr={project(st.atoms as Atom[], viewOf(p.i, st.key), showH)} sc={lay.sc}
                    cx={left + lay.centers[k].x} cy={molTop + lay.centers[k].y} interactive={interactive}
                    onDown={startDrag(p.i, st.key)}
                    onReset={() => { onView?.(p.i, st.key, undefined); onOffset?.(p.i, undefined); }} />
                ))}
                {sts.map((st, k) => {
                  // 同じ分子が 2 つ以上あるときは、構造は 1 つだけ描いて「×n」を付ける
                  if (!st.n || st.n < 2) return null;
                  const right = lay.centers[k].x + ((base[k].maxX - base[k].minX + 0.6) * lay.sc) / 2 + 3;
                  const fits = right + 24 <= w;
                  const cy0 = lay.centers[k].y;
                  return <text key={"n" + k} x={left + (fits ? right : w)} y={molTop + (fits ? cy0 + 5 : cy0 + ((base[k].maxY - base[k].minY) * lay.sc) / 2 + 12)}
                    fontSize="15" fontWeight="700" textAnchor={fits ? "start" : "end"} fill="#17191C">×{st.n}</text>;
                })}
                {lay.plus.map((q, k) => (
                  <text key={"p" + k} x={left + q.x} y={molTop + q.y + 7} fontSize="20" fontWeight="700" textAnchor="middle" fill="#17191C">+</text>
                ))}
              </g>
            );
          })}
          {/* 段 */}
          {pts.map((p) => {
            const color = p.ts ? "#C0392B" : "#222222";
            const lines = labels ? splitLabel(p.label, slot - 6) : [];
            if (p.v === null) {
              return (
                <g key={p.i}>
                  <text x={cx(p.i)} y={top + ph / 2} fontSize="13" textAnchor="middle" fill="#8A3E05">値なし</text>
                  {lines.map((l, k) => <text key={k} x={cx(p.i)} y={top + ph / 2 + 20 + k * 18} fontSize="14" textAnchor="middle" fill="#17191C">{l}</text>)}
                </g>
              );
            }
            const v = p.v;
            return (
              <g key={p.i}>
                <line x1={cx(p.i) - bar / 2} y1={y(v)} x2={cx(p.i) + bar / 2} y2={y(v)} stroke={color} strokeWidth="6" />
                <text x={cx(p.i)} y={y(v) - 14} fontSize="20" fontWeight="700" textAnchor="middle" fill={color}>{fmt(v)}</text>
                {restLines[p.i].length > 0 && (
                  <g onClick={onRest ? () => onRest(p.i) : undefined} onPointerDown={(e) => e.stopPropagation()} style={onRest ? { cursor: "pointer" } : undefined}>
                    <title>{"この段で待っているだけの分子（ΔG には入っています）："
                      + restOf(res.states[p.i], rest![p.i].hide).map((x) => `${x.name} ×${x.n}`).join("、")}</title>
                    {restLines[p.i].map((l, k) => (
                      <text key={k} x={cx(p.i)} y={y(v) + 27 + lines.length * 19 + k * REST_LH} fontSize="12.5" textAnchor="middle" fill="#6B737C">{l}</text>
                    ))}
                  </g>
                )}
                {lines.map((l, k) => (
                  <text key={k} x={cx(p.i)} y={y(v) + 28 + k * 19} fontSize="15" textAnchor="middle" fill="#17191C">{l}</text>
                ))}
              </g>
            );
          })}
        </g>
      ))}
    </svg>
  );
});

export default EnergyDiagram;

/** 書き出し用：拡大していても図全体（data-full の範囲）の SVG 文字列と大きさ */
export function fullSvg(svg: SVGSVGElement): { el: SVGSVGElement; text: string; w: number; h: number } {
  const c = svg.cloneNode(true) as SVGSVGElement;
  const full = svg.getAttribute("data-full");
  if (full) c.setAttribute("viewBox", full);
  c.removeAttribute("data-full");
  const [, , w, h] = (full || `0 0 ${W} ${H0}`).split(/\s+/).map(Number);
  c.setAttribute("width", String(w));
  c.setAttribute("height", String(h));
  return { el: c, text: new XMLSerializer().serializeToString(c), w, h };
}

export function downloadSvg(svg: SVGSVGElement, name: string) {
  const s = fullSvg(svg).text;
  const blob = new Blob(['<?xml version="1.0" encoding="UTF-8"?>\n' + s], { type: "image/svg+xml" });
  trigger(URL.createObjectURL(blob), name + ".svg");
}

/** 図を PNG にする（scale 倍の解像度、白地）。拡大していても図全体 */
export function svgToPng(svg: SVGSVGElement, scale = 2): Promise<Blob> {
  const { text, w, h } = fullSvg(svg);
  return svgTextToPng(text, w, h, scale, "#fff");
}

/** SVG の文字列を PNG にする。bg は背景の色（null なら透明） */
export function svgTextToPng(text: string, w: number, h: number, scale: number, bg: string | null): Promise<Blob> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(w * scale));
      c.height = Math.max(1, Math.round(h * scale));
      const ctx = c.getContext("2d")!;
      if (bg) { ctx.fillStyle = bg; ctx.fillRect(0, 0, c.width, c.height); }
      ctx.drawImage(img, 0, 0, c.width, c.height);
      c.toBlob((b) => (b ? resolve(b) : reject(new Error("PNG を作れませんでした"))), "image/png");
    };
    img.onerror = () => reject(new Error("PNG を作れませんでした"));
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(text);
  });
}

export function downloadPng(svg: SVGSVGElement, name: string, scale = 2) {
  svgToPng(svg, scale).then((b) => trigger(URL.createObjectURL(b), name + ".png"));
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
