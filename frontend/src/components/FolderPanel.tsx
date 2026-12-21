import { Fragment, useMemo, useState } from "react";
import { FolderData, FolderGroup, GroupDetail } from "../api";
import { charge, jobKind, STATUS, statusLabel } from "../format";
import LineagePanel from "./LineagePanel";

/** 名前の頭（最初の「_」より前）。abc_TS → abc、abc2_int → abc2。「_」がなければ見出しなし */
const prefixOf = (name: string, depth = 1) => {
  const parts = name.split("_");
  if (parts.length <= depth) return depth === 1 ? "" : parts.slice(0, depth - 1).join("_");
  return parts.slice(0, depth).join("_");
};

/** 名前の頭で小見出しに分ける。1 つの見出しが大きく（9 件以上）、頭 2 つ分で分けても 1 見出しあたり 3 件以上になるなら、さらに分ける */
function sectionsOf(gs: FolderGroup[]): [string, FolderGroup[]][] {
  const by = (xs: FolderGroup[], depth: number) => {
    const m = new Map<string, FolderGroup[]>();
    for (const g of xs) {
      const p = prefixOf(g.name, depth);
      if (!m.has(p)) m.set(p, []);
      m.get(p)!.push(g);
    }
    return m;
  };
  const out: [string, FolderGroup[]][] = [];
  for (const [p, xs] of by(gs, 1)) {
    if (p && xs.length >= 9) {
      const sub = by(xs, 2);
      if (sub.size > 1 && sub.size * 3 <= xs.length) {
        out.push(...sub.entries());
        continue;
      }
    }
    out.push([p, xs]);
  }
  return out.sort((a, b) => (a[0] === "" ? 1 : b[0] === "" ? -1 : a[0].localeCompare(b[0], "ja", { numeric: true })));
}

type Sort = "name" | "updated";

const E6 = (v: number) => (v < 0 ? "−" : "") + Math.abs(v).toFixed(6);
const DAY = (t: number) => { const d = new Date(t * 1000); return `${d.getMonth() + 1}/${d.getDate()}`; };

/** フォルダの一覧：分子（グループ）ごとに 1 行。行を押すとその場で系譜が開く */
export default function FolderPanel({ data, loading, openId, gd, selected, onToggle, onSelect, onChanged, onCompare }: {
  data: FolderData | null; loading: boolean;
  /** 開いている分子（グループ） */
  openId: number | null; gd: GroupDetail | null;
  selected: number | null;
  onToggle: (groupId: number) => void;
  onSelect: (calcId: number) => void;
  onChanged: (groupId?: number) => void;
  onCompare: () => void;
}) {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort>("name");
  const groups = data?.groups || [];
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    const gs = t ? groups.filter((g) => g.name.toLowerCase().includes(t) || (g.rep?.display_name || "").toLowerCase().includes(t)) : groups.slice();
    if (sort === "updated") gs.sort((a, b) => (b.updated || 0) - (a.updated || 0));
    else gs.sort((a, b) => a.name.localeCompare(b.name, "ja", { numeric: true }));
    return gs;
  }, [groups, q, sort]);
  // 名前の頭ごとの小見出し（名前順で、頭が 2 種類以上あるときだけ）
  const sections = useMemo(() => {
    if (sort !== "name") return [["", shown]] as [string, FolderGroup[]][];
    const sec = sectionsOf(shown);
    return sec.length <= 1 ? ([["", shown]] as [string, FolderGroup[]][]) : sec;
  }, [shown, sort]);
  const nCalc = groups.reduce((a, g) => a + g.n, 0);
  const nTodo = groups.reduce((a, g) => a + (g.counts.error || 0) + (g.counts.incomplete || 0), 0);
  const title = data ? data.dir || "（読み込んだフォルダの直下）" : "";

  const row = (g: FolderGroup) => {
    const r = g.rep;
    const st = r ? STATUS[r.status] || STATUS.no_log : null;
    const open = g.id === openId;
    const others = Object.entries(g.counts).filter(([k]) => k !== "normal");
    return (
      <Fragment key={g.id}>
        <tr className={`folder-row ${open ? "sel" : ""}`} onClick={() => onToggle(g.id)} tabIndex={0} aria-expanded={open}
          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onToggle(g.id); } }}>
          <td className="mono name">
            <span className="dir-caret">{open ? "▾" : "▸"}</span>
            {g.name}
            {!g.confirmed && <span className="auto" title={`自動推定：${g.rule}`}>推定</span>}
            {g.n_orb ? <span className="pill orb tiny" title={`軌道（cube）がある計算 ${g.n_orb} 件`}>軌道</span> : null}
          </td>
          <td className="num mono small">{g.n}</td>
          <td className="small">{r ? <>{jobKind(r.job_types)}<span className="muted"> ・ {charge(r.charge)} / {r.multiplicity ?? "?"}</span></> : "—"}</td>
          <td>
            {st && r && <span className={`pill ${st.cls}`}>{statusLabel(r.status, r.error_link)}</span>}
            {others.length > 0 && (
              <span className="muted small" title="この分子のほかの計算の状態">
                {" "}{others.map(([k, n]) => `${STATUS[k]?.label || k} ${n}`).join("・")}
              </span>
            )}
          </td>
          <td className="num mono small" title={r?.e_scf !== null && r?.e_scf !== undefined ? `E(SCF) ${E6(r.e_scf)}` : ""}>
            {r?.g !== null && r?.g !== undefined ? E6(r.g) : r?.e_scf !== null && r?.e_scf !== undefined ? <><span className="muted">E </span>{E6(r.e_scf)}</> : "—"}
          </td>
          <td className="num small">
            {r?.n_imag === null || r?.n_imag === undefined ? "—" : r.n_imag === 0 ? "0" : (
              <span className={r.n_imag === 1 ? "" : "warn-text"} title={r.lowest_freq !== null ? `いちばん低い振動 ${r.lowest_freq} cm⁻¹` : ""}>
                {r.n_imag}
              </span>
            )}
          </td>
          <td className="small muted">{g.updated ? DAY(g.updated) : "—"}</td>
        </tr>
        {open && (
          <tr className="folder-open">
            <td colSpan={7}>
              {gd && gd.group.id === g.id ? (
                <LineagePanel key={gd.group.id + ":" + gd.group.name} data={gd} selected={selected} onSelect={onSelect} onChanged={onChanged} />
              ) : (
                <p className="pad muted small">読み込み中…</p>
              )}
            </td>
          </tr>
        )}
      </Fragment>
    );
  };

  return (
    <section className="card lineage folder-panel" data-tour="lineage">
      <div className="card-head">
        <h1 className="mono" title={title}>{title}</h1>
        <span className="muted small">
          分子 {groups.length} ・ 計算 {nCalc}{nTodo ? ` ・ エラー/未完了 ${nTodo}` : ""}
        </span>
        <div className="grow" />
        <button type="button" className="primary" onClick={onCompare} disabled={!data || !groups.length}
          title="このフォルダの計算で作れるエネルギー図（自動で見つけた反応）を、比較画面で候補として出します">
          比較（このフォルダの図を提案）
        </button>
      </div>
      <div className="pad row-wrap folder-tools">
        <label className="sr" htmlFor="folder-q">分子を絞り込む</label>
        <input id="folder-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="名前で絞り込み（例：TS）" />
        <div className="seg" role="group" aria-label="並べ方">
          <button type="button" className={sort === "name" ? "on" : ""} onClick={() => setSort("name")}>名前順</button>
          <button type="button" className={sort === "updated" ? "on" : ""} onClick={() => setSort("updated")}>更新順</button>
        </div>
        {q && <span className="muted small">{shown.length} / {groups.length} 件</span>}
      </div>
      {loading && !data ? (
        <p className="pad muted">読み込み中…</p>
      ) : (
        <div className="table-wrap">
          <table className="folder-table">
            <colgroup>
              <col style={{ width: "29%" }} /><col style={{ width: "6%" }} /><col style={{ width: "14%" }} />
              <col style={{ width: "21%" }} /><col style={{ width: "16%" }} /><col style={{ width: "7%" }} /><col style={{ width: "7%" }} />
            </colgroup>
            <thead>
              <tr>
                <th>分子</th>
                <th className="num">計算</th>
                <th>代表の計算</th>
                <th>状態</th>
                <th className="num" title="G がない計算は E(SCF)（E と表示）">G / Hartree</th>
                <th className="num">虚振動</th>
                <th>更新</th>
              </tr>
            </thead>
            <tbody>
              {sections.map(([p, gs]) => (
                <Fragment key={"s:" + p}>
                  {sections.length > 1 && (
                    <tr className="folder-sec"><td colSpan={7}>{p ? `${p}_ …` : "その他"}<span className="muted small"> {gs.length}</span></td></tr>
                  )}
                  {gs.map(row)}
                </Fragment>
              ))}
              {shown.length === 0 && (
                <tr><td colSpan={7} className="muted small">{q ? "当てはまる分子がありません" : "このフォルダに計算がありません"}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}
      <div className="foot small muted">
        <span>代表の計算は ★ の計算（なければ結果のある新しい計算）。エネルギーは G（ないときは E(SCF) に「E」）。行を押すと系譜が開き、計算を押すと右に詳細が出ます。</span>
      </div>
    </section>
  );
}
