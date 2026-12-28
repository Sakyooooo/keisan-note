import { useMemo, useState } from "react";
import { AutoSystem, ScreenRow } from "../api";
import { Glide } from "./motion";

/** 出発状態 → TS の1段だけの反応（置換基違い・基質違いのスクリーニング）を、フォルダごとに1つの表にまとめる。 */

type Row = ScreenRow & { sys: AutoSystem; sysMissing: string[] };
type SortKey = "dG" | "complex" | "substrate";

const KCAL = (v: number | null) => (v === null ? "—" : (v < 0 ? "−" : "") + Math.abs(v).toFixed(1));
const names = (xs: (string | null)[]) => xs.filter(Boolean).join(" + ") || "—";

export default function ScreeningTables({ systems, onOpenCalc, onDiagram }: {
  systems: AutoSystem[];
  onOpenCalc: (id: number) => void;
  onDiagram: (s: AutoSystem) => void;
}) {
  const groups = useMemo(() => {
    const m = new Map<string, Row[]>();
    systems.forEach((s) => {
      if (!s.screen) return;
      const f = s.screen.folder || "（フォルダなし）";
      if (!m.has(f)) m.set(f, []);
      (s.screen.rows || []).forEach((r) => m.get(f)!.push({ ...r, sys: s, sysMissing: s.missing }));
    });
    return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [systems]);

  if (groups.length === 0) return null;
  return (
    <>
      {groups.map(([folder, rows]) => <Group key={folder} folder={folder} rows={rows} onOpenCalc={onOpenCalc} onDiagram={onDiagram} />)}
    </>
  );
}

function Group({ folder, rows, onOpenCalc, onDiagram }: {
  folder: string; rows: Row[]; onOpenCalc: (id: number) => void; onDiagram: (s: AutoSystem) => void;
}) {
  const [sort, setSort] = useState<SortKey>("dG");
  const [showMissing, setShowMissing] = useState(false);
  const done = rows.filter((r) => r.dG !== null && !r.pending);
  const vals = done.map((r) => r.dG as number);
  const min = vals.length ? Math.min(...vals) : 0;
  const max = vals.length ? Math.max(...vals) : 0;
  const conds = [...new Set(rows.map((r) => r.sys.conditions))];
  const qty = rows[0]?.qty || "G";

  const sorted = useMemo(() => {
    const out = [...rows];
    const byDG = (a: Row, b: Row) => {
      const x = a.pending || a.dG === null ? Infinity : a.dG;
      const y = b.pending || b.dG === null ? Infinity : b.dG;
      return x - y;
    };
    if (sort === "dG") out.sort(byDG);
    else if (sort === "complex") out.sort((a, b) => (a.complex || "").localeCompare(b.complex || "") || byDG(a, b));
    else out.sort((a, b) => names(a.substrates).localeCompare(names(b.substrates)) || byDG(a, b));
    return out;
  }, [rows, sort]);

  // 順位は計算が終わっているものだけ（ΔG‡ の低い順）
  const rank = new Map<Row, number>();
  [...done].sort((a, b) => (a.dG as number) - (b.dG as number)).forEach((r, i) => rank.set(r, i + 1));
  const nPending = rows.length - done.length;
  const open = (id: number | null) => (e: React.MouseEvent) => {
    e.preventDefault();
    if (id) onOpenCalc(id);
  };

  return (
    <section className="card screen-card">
      <div className="card-head">
        <h2>スクリーニング：<span className="mono">{folder}</span></h2>
        <span className="pill ok">{done.length} 件そろっている</span>
        {nPending > 0 && <span className="pill part">計算待ち {nPending}</span>}
        <div className="grow" />
        <div className="seg" role="group" aria-label="並べ方">
          <Glide />
          {([["dG", `Δ${qty}‡ の低い順`], ["complex", "錯体ごと"], ["substrate", "基質ごと"]] as const).map(([k, l]) => (
            <button key={k} type="button" className={sort === k ? "on" : ""} onClick={() => setSort(k)}>{l}</button>
          ))}
        </div>
      </div>
      <p className="pad muted small" style={{ paddingTop: 8, paddingBottom: 0 }}>
        出発状態（錯体＋基質）から TS までの Δ{qty}‡（kcal/mol、1 M 補正あり）。{conds.join(" ／ ")}
      </p>
      <div className="table-wrap">
        <table className="screen-table">
          <thead>
            <tr>
              <th className="num">順位</th><th>錯体</th><th>基質</th><th>TS</th>
              <th className="num">Δ{qty}‡</th><th className="bar-col" aria-label="棒グラフ" /><th className="num">最小との差</th>
              <th className="num">虚振動</th><th>出ていく分子</th><th />
            </tr>
          </thead>
          <tbody>
            {sorted.map((r, i) => {
              const ok = r.dG !== null && !r.pending;
              const w = ok && max > min ? 12 + 88 * (((r.dG as number) - min) / (max - min)) : ok ? 12 : 0;
              const best = ok && rank.get(r) === 1;
              const miss = [...(r.pending ? [] : r.missing), ...(r.pending || !ok ? r.sysMissing : [])];
              return (
                <tr key={i} className={best ? "best" : ok ? "" : "pending"}>
                  <td className="num mono">{rank.get(r) ?? "—"}</td>
                  <td className="mono"><a href="#" onClick={open(r.complex_id)}>{r.complex}</a></td>
                  <td className="mono">{names(r.substrates)}</td>
                  <td className="mono">
                    {r.pending
                      ? <span className="muted">未計算{r.ts ? <>（<a href="#" onClick={open(r.ts_id)}>{r.ts}</a>）</> : ""}</span>
                      : <a href="#" onClick={open(r.ts_id)}>{r.ts}</a>}
                    {miss.length > 0 && <div className="small warn-text">{miss.join("、")}</div>}
                  </td>
                  <td className={`num mono ${best ? "ok-strong" : ""}`}>{ok ? KCAL(r.dG) : "—"}</td>
                  <td className="bar-col">{ok && <div className={`screen-bar ${best ? "best" : ""}`} style={{ width: `${w}%` }} />}</td>
                  <td className="num mono muted">{ok ? (best ? "0.0" : "+" + ((r.dG as number) - min).toFixed(1)) : ""}</td>
                  <td className="num mono">{ok && r.imag !== null ? `${Math.abs(Math.round(r.imag))}i` : "—"}</td>
                  <td className="mono small">{names(r.leaving)}</td>
                  <td><button type="button" className="small" onClick={() => onDiagram(r.sys)} title="この反応をエネルギー図で開く">図</button></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rows.some((r) => r.sysMissing.length > 0) && (
        <div className="pad small" style={{ paddingTop: 6 }}>
          <button type="button" className="small" onClick={() => setShowMissing((v) => !v)}>{showMissing ? "足りないものを隠す" : "足りないものをすべて見る"}</button>
          {showMissing && (
            <ul className="auto-missing">
              {[...new Set(rows.flatMap((r) => r.sysMissing))].map((m, k) => <li key={k}>{m}</li>)}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
