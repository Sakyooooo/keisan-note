import { useEffect, useRef, useState } from "react";
import { api, CalcDetail, Group } from "../api";
import { bytes, charge, duration, EDGE_LABEL, gaussianDate, hartree, jobKind, minus, MULT, prettyBasis, STATUS, statusLabel } from "../format";
import BondTable from "./BondTable";
import FchkPanel from "./FchkPanel";
import OptChart from "./OptChart";
import Viewer3D from "./Viewer3D";
import { useAutoSave } from "../autosave";
import { Loading } from "./motion";

type Props = {
  calcId: number;
  /** 再スキャンなどで計算が変わるたびに増える番号（値を読み直す） */
  rev: number;
  groups: Group[];
  onSelect: (id: number, groupId?: number) => void;
  onChanged: (groupId?: number) => void;
};

function Memo({ calcKey, initial }: { calcKey: string; initial: string }) {
  const { value, setValue, flush, state } = useAutoSave(initial, (text) => api.saveNote("calc", calcKey, text));
  return (
    <section className="pad">
      <label className="label" htmlFor="memo">
        メモ {state.error ? <span className="warn-text">保存できませんでした（{state.error}）</span> : state.saved && <span className="ok-text">保存しました</span>}
      </label>
      <textarea id="memo" rows={3} value={value} placeholder="この計算について気づいたこと（索引の DB に保存。フォルダには書きません）"
        onChange={(e) => setValue(e.target.value)} onBlur={flush} />
    </section>
  );
}

export default function DetailPanel({ calcId, rev, groups, onSelect, onChanged }: Props) {
  const [d, setD] = useState<CalcDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [moveTo, setMoveTo] = useState("");
  const [picks, setPicks] = useState<number[]>([]);
  const shown = useRef<number | null>(null);

  useEffect(() => {
    let alive = true;
    setErr(null);
    api
      .calc(calcId)
      .then((x) => {
        if (!alive) return;
        // 読み直しても構造や軌道が同じなら前のものを使う（3D の向きや、見ている軌道が元に戻らないように）
        const keep = <T,>(a: T | undefined, b: T): T => (JSON.stringify(a) === JSON.stringify(b) ? a! : b);
        setD((old) => (old?.id === x.id ? { ...x, structure: keep(old.structure, x.structure), cubes: keep(old.cubes, x.cubes) } : x));
        if (shown.current !== calcId) {
          setPicks([]);
          setMoveTo("");
        }
        shown.current = calcId;
      })
      .catch((e) => alive && setErr(String((e as Error)?.message || e)));
    return () => {
      alive = false;
    };
  }, [calcId, rev]);

  if (err) return <aside className="card detail" data-tour="detail"><p className="pad">この計算を表示できませんでした：{err}</p></aside>;
  if (!d) return <aside className="card detail" data-tour="detail"><Loading lines={5} /></aside>;

  const st = STATUS[d.status] || STATUS.no_log;
  const fin = gaussianDate(d.finished_at);
  const fail = (e: unknown) => alert("変更できませんでした：" + String((e as Error)?.message || e));
  const decide = async (p: { key: string; kind: string }, decision: "confirmed" | "rejected") => {
    try {
      await api.edgeDecision(p.key, d.key, p.kind, decision);
      onChanged(d.group_id);
    } catch (e) {
      fail(e);
    }
  };
  const move = () => moveCalc().catch(fail);
  const moveCalc = async () => {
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

  const nBq = d.detail?.n_bq || 0;
  // α と β の軌道が別々の計算（開殻と、非制限で解いた一重項）は、分けて出す
  const splitSpin = !!d.detail.orb?.open_shell || (!!d.detail.orb?.unrestricted && d.detail.beta_homo_energy != null);
  return (
    <aside className="card detail" data-tour="detail">
      <div key={d.id} className="detail-head detail-in">
        <h2 className="mono">{d.display_name}</h2>
        <span className={`pill ${st.cls}`}>{statusLabel(d.status, d.error_link)}</span>
        {d.is_representative ? <span className="pill rep" title="同じ分子・電荷・多重度の中で、正常終了→虚振動0→基底が大きい→新しい の順で選んだ代表">代表結果</span> : null}
        {fin && <span className="muted small">{d.status === "normal" ? `${fin} 終了` : `途中の計算は ${fin} に終了`}</span>}
      </div>

      <Viewer3D atoms={d.structure} cubes={d.cubes} source={d.structure_source} title={d.display_name} picks={picks} onPicks={setPicks}
        fchk={(() => { const f = d.files.find((x: { role: string }) => x.role === "fchk"); return f ? { file_id: f.id, size: f.size, mtime: f.mtime, name: f.name } : null; })()} />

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
          {d.d_type && <span className="muted" title="d 関数を 5 個使うか 6 個使うか（log の値）。Gaussian では基底の指定のしかたで既定が変わり、違う計算どうしのエネルギーは比べられません">　d 関数 {d.d_type}</span>}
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
                  最強 {minus(Math.round(d.strongest_ir.freq))} cm⁻¹（{Math.round(d.strongest_ir.ir_intensity)} km/mol）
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
        {d.homo_energy !== null && splitSpin && (
          <>
            <dt>軌道エネルギー</dt>
            <dd className="mono small">
              α HOMO{(d.detail.orb?.n_alpha ?? 0) > (d.detail.orb?.n_beta ?? 0) ? "（SOMO）" : ""} {minus(d.homo_energy, 5)} / α LUMO {minus(d.lumo_energy, 5)} Hartree
              {d.detail.beta_homo_energy != null && (
                <div>β HOMO {minus(d.detail.beta_homo_energy, 5)} / β LUMO {minus(d.detail.beta_lumo_energy ?? null, 5)} Hartree</div>
              )}
              {d.detail.mo_not_last && <div className="warn-text">最後の構造の値ではありません（途中で止まった計算の log には、最初の構造の軌道しか出ません）</div>}
            </dd>
          </>
        )}
        {d.homo_energy !== null && !splitSpin && (
          <>
            <dt>HOMO / LUMO</dt>
            <dd className="mono small">
              {d.homo_index !== null && `HOMO = MO ${d.homo_index}　`}
              {minus(d.homo_energy, 5)} / {minus(d.lumo_energy, 5)} Hartree
              {d.lumo_energy !== null && <span className="muted">　（ギャップ {((d.lumo_energy - d.homo_energy) * 27.2114).toFixed(2)} eV）</span>}
              {d.detail.mo_not_last && <div className="warn-text">最後の構造の値ではありません（途中で止まった計算の log には、最初の構造の軌道しか出ません）</div>}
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
                  {n.zz !== null && `　${n.axis === "normal" ? "NICS(zz)" : "NICS(z 軸)"} ${minus(-n.zz, 2)}`}
                  <span className="muted">　（σiso {minus(n.iso, 4)}）</span>
                </div>
              ))}
              {d.nics.some((n) => n.zz !== null) && (
                <div className="muted">
                  {d.nics.every((n) => n.axis === "normal")
                    ? "NICS(zz) は環の面に垂直な方向（Bq の並びの向き）の成分です。"
                    : "NICS(z 軸) は log の座標の z 軸方向の成分です。環の面が z 軸に垂直でなければ、文献の NICS(zz) とは比べられません。"}
                </div>
              )}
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
              {/^[AD]/.test(d.scan_points[0].coord_label || "") ? "°" : "Å"}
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

      {d.detail?.program === "orca" && <FchkPanel key={d.id} calcId={d.id} />}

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

      <Memo key={d.key} calcKey={d.key} initial={d.memo || ""} />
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
    </aside>
  );
}
