import { useEffect, useState } from "react";
import { api, CalcDetail, Group } from "../api";
import { bytes, charge, duration, EDGE_LABEL, gaussianDate, hartree, jobKind, minus, MULT, prettyBasis, STATUS, statusLabel } from "../format";
import BondTable from "./BondTable";
import FchkPanel from "./FchkPanel";
import OptChart from "./OptChart";
import Viewer3D from "./Viewer3D";

type Props = {
  calcId: number;
  groups: Group[];
  onSelect: (id: number, groupId?: number) => void;
  onChanged: (groupId?: number) => void;
};

export default function DetailPanel({ calcId, groups, onSelect, onChanged }: Props) {
  const [d, setD] = useState<CalcDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [memo, setMemo] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const [moveTo, setMoveTo] = useState("");
  const [picks, setPicks] = useState<number[]>([]);

  useEffect(() => {
    let alive = true;
    setErr(null);
    api
      .calc(calcId)
      .then((x) => {
        if (!alive) return;
        setD(x);
        setPicks([]);
        setMemo(x.memo || "");
        setSaved(null);
      })
      .catch((e) => alive && setErr(String(e)));
    return () => {
      alive = false;
    };
  }, [calcId]);

  if (err) return <aside className="card detail" data-tour="detail"><p className="pad">読み込めませんでした：{err}</p></aside>;
  if (!d) return <aside className="card detail" data-tour="detail"><p className="pad muted">読み込み中…</p></aside>;

  const st = STATUS[d.status] || STATUS.no_log;
  const fin = gaussianDate(d.finished_at);
  const saveMemo = async () => {
    if (memo === (d.memo || "")) return;
    await api.saveNote("calc", d.key, memo);
    setD({ ...d, memo });
    setSaved("保存しました");
    setTimeout(() => setSaved(null), 1500);
  };
  const decide = async (p: { key: string; kind: string }, decision: "confirmed" | "rejected") => {
    await api.edgeDecision(p.key, d.key, p.kind, decision);
    onChanged(d.group_id);
    setD(await api.calc(calcId).catch(() => d));
  };
  const move = async () => {
    if (!moveTo) return;
    let r;
    if (moveTo === "__new__") {
      const name = window.prompt("新しいグループの名前");
      if (!name) return;
      r = await api.moveCalc(d.key, null, name);
    } else {
      const g = groups.find((x) => String(x.id) === moveTo);
      if (!g) return;
      if (g.user_group_id) r = await api.moveCalc(d.key, g.user_group_id);
      else {
        // 未確定のグループに移すときは、そのグループを先に確定する
        const c = await api.confirmGroup(g.id, g.name);
        const ng = (await api.groups()).find((x) => x.id === c.group_id);
        r = await api.moveCalc(d.key, ng?.user_group_id ?? null, ng ? undefined : g.name);
      }
    }
    setMoveTo("");
    onChanged(r.group_id);
    onSelect(calcId, r.group_id);
  };

  const scfType = d.route ? "" : "";
  const nBq = d.detail?.n_bq || 0;
  return (
    <aside className="card detail" data-tour="detail">
      <div className="detail-head">
        <h2 className="mono">{d.display_name}</h2>
        <span className={`pill ${st.cls}`}>{statusLabel(d.status, d.error_link)}</span>
        {d.is_representative ? <span className="pill rep" title="同じ分子・電荷・多重度の中で、正常終了→虚振動0→基底が大きい→新しい の順で選んだ代表">代表結果</span> : null}
        {fin && <span className="muted small">{fin} 終了</span>}
      </div>

      <Viewer3D atoms={d.structure} cubes={d.cubes} source={d.structure_source} title={d.display_name} picks={picks} onPicks={setPicks}
        fchk={(() => { const f = d.files.find((x: { role: string }) => x.role === "fchk"); return f ? { file_id: f.id, size: f.size, name: f.name } : null; })()} />

      <section className="pad">
        <div className="label">自動要約</div>
        <p className="summary">{d.summary}</p>
        {d.detail?.input_note && <p className="muted small">{d.detail.input_note}</p>}
      </section>

      {d.structure && d.structure.length > 1 && <BondTable atoms={d.structure} picks={picks} onPick={setPicks} />}

      {d.status_hint && d.status !== "normal" && (
        <div className={`note ${d.status === "error" ? "note-err" : "note-warn"}`}>
          <b>{statusLabel(d.status, d.error_link)}：</b>
          {d.status_hint}
        </div>
      )}
      {d.cautions.length > 0 && (
        <div className="note note-warn">
          <b>比較の注意：</b>
          {d.cautions.join(" ")}
        </div>
      )}

      <dl className="values">
        <dt>種類</dt>
        <dd>
          {jobKind(d.job_types, nBq)}　<span className="muted small">{d.title}</span>
        </dd>
        <dt>電荷・多重度</dt>
        <dd>
          {charge(d.charge)}・{d.multiplicity ? MULT[d.multiplicity] || `多重度${d.multiplicity}` : "?"}
          {d.formula && <span className="muted mono small">　{d.formula}</span>}
        </dd>
        <dt>手法・基底</dt>
        <dd className="small">
          <span className="mono">{d.method ? d.method.toUpperCase() : "?"}</span>
          {Object.keys(d.basis_map).length > 0 ? (
            <span className="mono">
              {" / "}
              {Object.entries(
                Object.entries(d.basis_map).reduce<Record<string, string[]>>((acc, [el, b]) => {
                  (acc[prettyBasis(b)] ||= []).push(el);
                  return acc;
                }, {})
              )
                .map(([b, els]) => (els.includes("*") ? b : `${els.join(" ")}: ${b}`))
                .join("、")}
            </span>
          ) : (
            <span className="mono"> / {d.main_basis || "?"}</span>
          )}
          {Object.keys(d.ecp_map).length > 0 && (
            <span className="mono muted">
              {"　ECP "}
              {Object.entries(d.ecp_map)
                .map(([el, e]) => `${el}: ${prettyBasis(e)}`)
                .join("、")}
            </span>
          )}
        </dd>
        <dt>E(SCF)</dt>
        <dd className="mono">{d.e_scf !== null ? `${hartree(d.e_scf)} Hartree` : "—"}</dd>
        {(d.g !== null || d.h !== null) && (
          <>
            <dt>G / H / ZPE</dt>
            <dd className="mono small">
              G {minus(d.g, 6)}　H {minus(d.h, 6)}　ZPE {d.zpe?.toFixed(6) ?? "—"}
              {d.temperature && <span className="muted">　{d.temperature} K</span>}
            </dd>
          </>
        )}
        {d.n_imag !== null && (
          <>
            <dt>虚振動</dt>
            <dd>
              {d.n_imag} 本{d.lowest_freq !== null && <span className="mono small muted">　最低 {minus(d.lowest_freq, 2)} cm⁻¹</span>}
              {d.n_freq > 0 && <span className="muted small gap">振動 {d.n_freq} 本</span>}
              {d.strongest_ir && (
                <span className="muted small gap">
                  最強 {Math.round(d.strongest_ir.freq)} cm⁻¹（{Math.round(d.strongest_ir.ir_intensity)} km/mol）
                </span>
              )}
            </dd>
          </>
        )}
        {d.s2_after !== null && (
          <>
            <dt>〈S²〉</dt>
            <dd className="mono small">
              消去前 {d.s2_before?.toFixed(4) ?? "—"} → 消去後 {d.s2_after.toFixed(4)}
            </dd>
          </>
        )}
        {d.detail.orb?.open_shell && (
          <>
            <dt>電子の数</dt>
            <dd className="small">
              α {d.detail.orb.n_alpha} ・ β {d.detail.orb.n_beta}（{d.detail.orb.unrestricted ? "非制限" : "制限開殻"}）
              {d.detail.orb.n_alpha > d.detail.orb.n_beta && (
                <span>　SOMO = {d.detail.orb.unrestricted ? "α の " : ""}MO {Array.from({ length: d.detail.orb.n_alpha - d.detail.orb.n_beta }, (_, i) => d.detail.orb!.n_beta + 1 + i).join(", ")}</span>
              )}
              {d.detail.orb.unrestricted && <span>　β HOMO = β の MO {d.detail.orb.n_beta}</span>}
            </dd>
          </>
        )}
        {d.homo_energy !== null && d.detail.orb?.open_shell && (
          <>
            <dt>軌道エネルギー</dt>
            <dd className="mono small">
              α HOMO（SOMO）{minus(d.homo_energy, 5)} / α LUMO {minus(d.lumo_energy, 5)} Hartree
              {d.detail.beta_homo_energy != null && (
                <div>β HOMO {minus(d.detail.beta_homo_energy, 5)} / β LUMO {minus(d.detail.beta_lumo_energy ?? null, 5)} Hartree</div>
              )}
            </dd>
          </>
        )}
        {d.homo_energy !== null && !d.detail.orb?.open_shell && (
          <>
            <dt>HOMO / LUMO</dt>
            <dd className="mono small">
              {d.homo_index !== null && `HOMO = MO ${d.homo_index}　`}
              {minus(d.homo_energy, 5)} / {minus(d.lumo_energy, 5)} Hartree
              {d.lumo_energy !== null && <span className="muted">　（ギャップ {((d.lumo_energy - d.homo_energy) * 27.2114).toFixed(2)} eV）</span>}
            </dd>
          </>
        )}
        {d.nics.length > 0 && (
          <>
            <dt>NICS</dt>
            <dd className="mono small">
              {d.nics.map((n) => (
                <div key={n.atom_index}>
                  Bq {n.atom_index}：NICS(iso) {minus(-n.iso, 2)}
                  {n.zz !== null && `　NICS(zz) ${minus(-n.zz, 2)}`}
                  <span className="muted">　（σiso {minus(n.iso, 4)}）</span>
                </div>
              ))}
            </dd>
          </>
        )}
        {d.scan_points.length > 0 && (
          <>
            <dt>スキャン点</dt>
            <dd className="mono small">
              {d.scan_points[0].coord_label}：
              {d.scan_points.map((p) => (
                <span key={p.idx} title={p.e_scf !== null ? `E = ${p.e_scf}` : ""} className={p.converged ? "" : "warn-text"}>
                  {" "}
                  {p.value?.toFixed(2) ?? "?"}
                  {p.converged ? "" : "（停止）"}
                </span>
              ))}{" "}
              Å
            </dd>
          </>
        )}
        <dt>計算時間</dt>
        <dd className="small">
          {d.elapsed_s ? `経過 ${duration(d.elapsed_s)}（CPU ${duration(d.cpu_time_s)}）` : "—"}
          {d.elapstim_req_s ? <span className="muted">　上限 {duration(d.elapstim_req_s)}</span> : null}
        </dd>
        <dt>親</dt>
        <dd className="small">
          {d.parents.length === 0 && <span className="muted">なし</span>}
          {d.parents.map((p) => (
            <div key={p.id + p.kind}>
              <a href="#" className="mono" onClick={(e) => { e.preventDefault(); onSelect(p.id); }}>
                {p.display_name}
              </a>
              <span className="muted">　{EDGE_LABEL[p.kind] || p.kind}</span>
              {p.confidence === "inferred" && !p.confirmed_by_user && (
                <>
                  <span className="pill part" title={p.note || ""}>推定</span>
                  <button type="button" className="mini" onClick={() => decide(p, "confirmed")}>正しい</button>
                  <button type="button" className="mini" onClick={() => decide(p, "rejected")}>違う</button>
                </>
              )}
              {p.confidence === "inferred" && p.confirmed_by_user ? <span className="pill ok">確定</span> : null}
              {p.note && <div className="muted">{p.note}</div>}
            </div>
          ))}
        </dd>
        {d.children.length > 0 && (
          <>
            <dt>子</dt>
            <dd className="small">
              {d.children.map((c, i) => (
                <span key={c.id}>
                  {i > 0 && "、"}
                  <a href="#" className="mono" onClick={(e) => { e.preventDefault(); onSelect(c.id); }}>
                    {c.display_name}
                  </a>
                </span>
              ))}
            </dd>
          </>
        )}
        <dt>ファイル</dt>
        <dd className="mono small files">
          {d.files.map((f) => (
            <div key={f.id} title={f.path}>
              {f.path} <span className="muted">{bytes(f.size)}</span>
              {f.parse_error && <span className="warn-text">　読めませんでした：{f.parse_error}</span>}
            </div>
          ))}
          {d.missing.map((m) => (
            <div key={m.expected_name} className="link-text">
              {m.expected_name} は SQUID 上（未取得）
            </div>
          ))}
          {d.detail?.program === "orca" ? (
            (d.detail.moinp || d.detail.xyzfile) && (
              <div className="muted">
                {d.detail.moinp && `%moinp "${d.detail.moinp}"　`}
                {d.detail.xyzfile && `* xyzfile ${d.detail.xyzfile}`}
              </div>
            )
          ) : (
            (d.chk || d.oldchk) && (
              <div className="muted">
                {d.oldchk && `%oldchk=${d.oldchk}　`}
                {d.chk && `%chk=${d.chk}`}
              </div>
            )
          )}
        </dd>
      </dl>

      {d.detail?.program === "orca" && <FchkPanel calcId={d.id} />}

      {d.opt_steps.length > 0 && (
        <section className="pad">
          <div className="label">最適化の収束（{d.opt_steps.length} ステップ）</div>
          <OptChart steps={d.opt_steps} name={d.name} />
        </section>
      )}

      {d.detail?.messages?.length > 0 && (
        <section className="pad">
          <div className="label">出力（log・out）のメッセージ</div>
          <pre className="msg">{d.detail.messages.join("\n")}</pre>
        </section>
      )}

      <section className="pad">
        <label className="label" htmlFor="memo">
          メモ {saved && <span className="ok-text">{saved}</span>}
        </label>
        <textarea id="memo" rows={3} value={memo} placeholder="この計算について気づいたこと（索引の DB に保存。フォルダには書きません）"
          onChange={(e) => setMemo(e.target.value)} onBlur={saveMemo} />
      </section>
      <section className="pad row-wrap">
        <label className="small muted" htmlFor="move">グループを移す</label>
        <select id="move" value={moveTo} onChange={(e) => setMoveTo(e.target.value)}>
          <option value="">（選ぶ）</option>
          {groups.filter((g) => g.id !== d.group_id).map((g) => (
            <option key={g.id} value={g.id}>{g.name}</option>
          ))}
          <option value="__new__">＋ 新しいグループ…</option>
        </select>
        <button type="button" onClick={move} disabled={!moveTo}>移す</button>
        <span className="muted small mono">{d.key}</span>
      </section>
      {scfType}
    </aside>
  );
}
