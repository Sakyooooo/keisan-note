import { useState } from "react";
import { AutoAlt, AutoFeedback, AutoSystem, FinishedCheck, FinishedCheckItem } from "../api";
import { kcal } from "../format";

const HARTREE_KCAL = 627.5095;
type NewFeedback = { kind: AutoFeedback["kind"]; sys_key: string; data: Record<string, string>; label: string };

function altText(c: AutoAlt, cur: AutoAlt | undefined) {
  const d = cur && c.g !== null && cur.g !== null ? (c.g - cur.g) * HARTREE_KCAL : null;
  const rel = d === null || c.key === cur?.key ? "" : `（${d >= 0.05 ? "+" : ""}${kcal(d)}）`;
  const extra = [c.mult ? `多重度 ${c.mult}` : "", c.n_imag ? `虚振動 ${c.n_imag}` : ""].filter(Boolean).join("・");
  return `${c.name}${rel}${extra ? ` ${extra}` : ""}`;
}

/** 自動で見つけた反応 1 件。「この反応は違う」「この段は要らない」「この計算を使う」で直せる */
export function AutoSystemCard({ a, onOpen, onFeedback }: {
  a: AutoSystem;
  onOpen: (a: AutoSystem) => void;
  onFeedback: (f: NewFeedback) => void;
}) {
  const [editing, setEditing] = useState(false);
  const key = a.key || "";
  const canEdit = !!a.key && !!a.state_ids;
  return (
    <div className="bad">
      <div className="row-wrap">
        <strong>{a.title}</strong>
        <span className={`pill ${a.complete ? "ok" : "part"}`}>{a.complete ? "全部そろっている" : `図にできる状態 ${a.n_ready} / ${a.n_states}`}</span>
        {!!a.dropped && <span className="pill fchk" title="「この段は要らない」で除いた段">除いた段 {a.dropped}</span>}
      </div>
      <div className="small muted">{a.conditions} ・ 合計 {a.total}</div>
      <ol className="small auto-states">
        {a.spec.states.map((s, k) => (
          <li key={k} className="mono">
            {s.label}
            {editing && (
              <div className="auto-fix">
                {(a.alts?.[k] || []).map((cands, j) => {
                  if (!cands || cands.length < 2) return null;
                  const curKey = s.calcs[j];
                  const cur = cands.find((c) => c.key === curKey);
                  return (
                    <label key={j} className="row-wrap">
                      <span className="muted">{j === 0 ? "使う計算" : "化学種 " + (j + 1)}</span>
                      <select value={curKey} aria-label="この段で使う計算"
                        onChange={(e) => {
                          const nw = cands.find((c) => c.key === e.target.value);
                          if (!nw) return;
                          onFeedback({ kind: "pin", sys_key: key, data: { key: nw.key, replaces: curKey },
                            label: `${nw.name} を使う（${cur?.name ?? curKey} の代わり）` });
                        }}>
                        {cands.map((c) => <option key={c.key} value={c.key}>{altText(c, cur)}</option>)}
                      </select>
                    </label>
                  );
                })}
                <button type="button" className="linklike"
                  onClick={() => onFeedback({ kind: "drop_state", sys_key: key, data: { state_id: a.state_ids![k] },
                    label: `段「${s.label}」を除く（${a.title}）` })}>
                  この段は要らない
                </button>
              </div>
            )}
          </li>
        ))}
      </ol>
      {a.missing.length > 0 && (
        <div className="small">
          <div className="warn-text" style={{ fontWeight: 600 }}>足りないもの</div>
          <ul className="auto-missing">{a.missing.map((m, k) => <li key={k}>{m}</li>)}</ul>
        </div>
      )}
      <div className="row-wrap">
        <button type="button" onClick={() => onOpen(a)}>この組み合わせで図を作る</button>
        {canEdit && (
          <button type="button" onClick={() => setEditing(!editing)} title="段を除く・段で使う計算を選ぶ。直したことは覚えて、次に探すときにも使います">
            {editing ? "直すのをやめる" : "段と計算を直す"}
          </button>
        )}
        {canEdit && (
          <button type="button" title="この組み合わせは反応ではない。「隠した反応」に回します（あとで戻せます）"
            onClick={() => onFeedback({ kind: "hide", sys_key: key, data: {}, label: `隠す：${a.title}` })}>
            この反応は違う
          </button>
        )}
      </div>
    </div>
  );
}

/** 隠した反応と、覚えている直しの一覧（取り消せる） */
export function FeedbackList({ hidden, feedback, onUndo }: {
  hidden: AutoSystem[];
  feedback: AutoFeedback[];
  onUndo: (id: number) => void;
}) {
  if (feedback.length === 0) return null;
  const hideOf = (key?: string) => feedback.find((f) => f.kind === "hide" && f.sys_key === key);
  const others = feedback.filter((f) => f.kind !== "hide" || !hidden.some((h) => h.key === f.sys_key));
  return (
    <details className="pad small fb-list">
      <summary>覚えている直し {feedback.length} 件{hidden.length ? `（隠した反応 ${hidden.length} 件）` : ""}</summary>
      {hidden.length > 0 && (
        <>
          <div className="muted" style={{ marginTop: 6 }}>隠した反応</div>
          <ul>
            {hidden.map((h, i) => {
              const f = hideOf(h.key);
              return (
                <li key={i}>
                  {h.title}
                  {f ? <button type="button" className="linklike" onClick={() => onUndo(f.id)}>戻す</button>
                    : <span className="muted">（段を除いたので 1 段だけになった）</span>}
                </li>
              );
            })}
          </ul>
        </>
      )}
      {others.length > 0 && (
        <>
          <div className="muted" style={{ marginTop: 6 }}>段と計算の直し</div>
          <ul>
            {others.map((f) => (
              <li key={f.id}>
                {f.label || f.kind}
                <button type="button" className="linklike" onClick={() => onUndo(f.id)}>取り消す</button>
              </li>
            ))}
          </ul>
        </>
      )}
    </details>
  );
}

export function checkBadge(x: FinishedCheckItem | undefined) {
  if (!x) return null;
  if (x.verdict === "match") return <span className="pill ok tiny" title="自動で見つけた図と段も計算も同じ">自動と一致</span>;
  if (x.verdict === "none") return <span className="pill part tiny" title="この図の計算を使う反応は、自動では見つかっていません">自動では未検出</span>;
  const n = x.missing.length + x.extra.length + x.moved.length + x.calc_diff.length;
  return <span className="pill part tiny" title="自動で見つけた図との違い">違い {n}</span>;
}

/** 完成形と自動の図の違い（完成形の一覧の上に出す） */
export function FinishedCheckView({ check, onOpenAuto }: { check: FinishedCheck | null; onOpenAuto: (key: string) => void }) {
  if (!check || check.n_finished === 0) return null;
  const pct = check.n_states ? Math.round((100 * check.n_agree) / check.n_states) : 0;
  const diffs = check.items.filter((x) => x.verdict !== "match");
  return (
    <div className="pad small fin-check">
      <div>
        <strong>自動との一致：{check.n_match} / {check.n_finished} 図</strong>
        <span className="muted">（段の一致 {check.n_agree} / {check.n_states}、{pct}%）</span>
      </div>
      {diffs.length > 0 && (
        <details>
          <summary>違いを見る</summary>
          {diffs.map((x) => (
            <div key={x.diagram_id} className="fin-diff">
              <div><strong>★ {x.title}</strong>{x.system_title && <span className="muted"> ↔ 自動「{x.system_title}」</span>}</div>
              {x.verdict === "none" && <div className="muted">この図の計算を使う反応は、自動では見つかっていません。</div>}
              {x.missing.length > 0 && <div>自動の図に足りない段：{x.missing.join("、")}</div>}
              {x.extra.length > 0 && <div>自動の図にだけある段：{x.extra.join("、")}</div>}
              {x.moved.length > 0 && <div>順番が違う段：{x.moved.join("、")}</div>}
              {x.calc_diff.map((c, i) => (
                <div key={i}>計算が違う段「{c.label}」：完成形 {c.finished.join("・")} ／ 自動 {c.auto.join("・")}</div>
              ))}
              {x.system_key && <button type="button" className="linklike" onClick={() => onOpenAuto(x.system_key!)}>自動の図を開く</button>}
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
