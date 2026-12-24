import { useState } from "react";
import { api, GroupDetail } from "../api";
import { charge, hartree, jobKind, STATUS, statusLabel } from "../format";

type Props = {
  data: GroupDetail;
  selected: number | null;
  onSelect: (id: number) => void;
  onChanged: (groupId?: number) => void;
};

export default function LineagePanel({ data, selected, onSelect, onChanged }: Props) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(data.group.name);
  const [onlyResults, setOnlyResults] = useState(false);
  const g = data.group;
  const rows = onlyResults ? data.rows.filter((r) => r.e_scf !== null) : data.rows;
  const confirm = async () => {
    try {
      const r = await api.confirmGroup(g.id, name);
      setEditing(false);
      onChanged(r.group_id);
    } catch (e) {
      alert("確定できませんでした：" + String((e as Error)?.message || e));
    }
  };
  const common = data.common;
  return (
    <section className="card lineage" data-tour="lineage">
      <div className="card-head">
        {editing ? (
          <form className="row-wrap" onSubmit={(e) => { e.preventDefault(); confirm(); }}>
            <label className="sr" htmlFor="gname">グループ名</label>
            <input id="gname" value={name} onChange={(e) => setName(e.target.value)} autoFocus />
            <button type="submit" className="primary">確定</button>
            <button type="button" onClick={() => setEditing(false)}>やめる</button>
          </form>
        ) : (
          <>
            <h1>{g.name} の系譜</h1>
            <span className="muted small">
              {data.rows.length}計算 ・ {g.confirmed ? "確定済み" : `自動推定（${g.rule}）`}
            </span>
            <button type="button" className="mini" onClick={() => { setName(g.name); setEditing(true); }}>
              {g.confirmed ? "名前を変える" : "名前を付けて確定"}
            </button>
          </>
        )}
        <div className="grow" />
        <label className="small muted row-wrap">
          <input type="checkbox" checked={onlyResults} onChange={(e) => setOnlyResults(e.target.checked)} />
          結果がある計算だけ
        </label>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>計算</th>
              <th>種類</th>
              <th>基底（ECP元素以外）</th>
              <th>電荷 / 多重度</th>
              <th>状態</th>
              <th className="num">E(SCF) / Hartree</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const st = STATUS[r.status] || STATUS.no_log;
              const depth = onlyResults ? 0 : r.depth || 0;
              return (
                <tr key={r.id} className={r.id === selected ? "sel" : ""} onClick={() => onSelect(r.id)}
                  tabIndex={0} onKeyDown={(e) => { if (e.key === "Enter") onSelect(r.id); }}>
                  <td className="mono name" style={{ paddingLeft: 10 + depth * 16 }}>
                    {depth > 0 && (
                      <span className={`branch ${r.via?.confidence === "inferred" && !r.via?.confirmed ? "inferred" : ""}`}
                        title={r.via ? r.via.kind : ""}>
                        └{" "}
                      </span>
                    )}
                    {r.display_name}
                    {r.is_representative ? <span className="star" title="代表結果">★</span> : null}
                    {r.is_copy ? <span className="pill nolog tiny">コピー名</span> : null}
                    {r.orbitals && r.orbitals.length > 0 && (
                      <span className="pill orb tiny" title="軌道の cube があります。詳細の 3D 表示で見られます">{r.orbitals.join("・")}</span>
                    )}
                  </td>
                  <td>{jobKind(r.job_types)}</td>
                  <td className="mono small">{r.main_basis || "?"}</td>
                  <td className="mono small">
                    {charge(r.charge)} / {r.multiplicity ?? "?"}
                  </td>
                  <td>
                    <span className={`pill ${st.cls}`}>{statusLabel(r.status, r.error_link)}</span>
                  </td>
                  <td className="mono num small">{hartree(r.e_scf)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="foot small muted">
        {Object.keys(common).length > 0 && (
          <span>
            共通条件：{[common.method, common.ecp, common.solvent, common.dispersion].filter(Boolean).join(" ・ ")}
          </span>
        )}
        <span>└ は %oldchk / geom=check / .sh 内の生成スクリプト（ORCA は %moinp / xyzfile）による親子関係。点線の └ はタイトルからの推定（詳細で確定できます）。★ は代表結果</span>
        {data.external_parents.length > 0 && (
          <span>
            ほかのグループの親：
            {data.external_parents.map((e) => e.parent_name).join("、")}
          </span>
        )}
      </div>
    </section>
  );
}
