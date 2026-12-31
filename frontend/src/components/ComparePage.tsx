import { useEffect, useMemo, useRef, useState } from "react";
import { api, AutoFeedback, AutoSystem, Choice, Diagram, DiagramResult, DiagramSnapshot, DiagramSpec, FinishedCheck, specInFolder, SpinPair } from "../api";
import { AutoSystemCard, checkBadge, FeedbackList, FinishedCheckView } from "./AutoSystemCard";
import { parseDiagramFile, useDiagramDoc } from "./diagramDoc";
import { kcal, minus, MULT, STATUS, statusLabel } from "../format";
import EnergyDiagram from "./EnergyDiagram";
import DiagramFrame from "./DiagramFrame";
import { Glide, Loading } from "./motion";


const SAVED_AT = (t: number | null | undefined) =>
  t ? new Date(t * 1000).toLocaleString("ja-JP", { year: "numeric", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "";

/** 完成形として保存したときの値と今の値の違い（計算が増えた・再計算された・log を取り直した等） */
function snapshotDiff(snap: DiagramSnapshot, res: DiagramResult): string[] {
  const out: string[] = [];
  if (snap.qty !== res.qty || snap.std1M !== res.std1M) return out;
  res.states.forEach((st, i) => {
    const old = snap.states[i];
    if (!old) return;
    const a = old.rel, b = st.rel;
    const changedRel = (a === null) !== (b === null) || (a !== null && b !== null && Math.abs(a - b) >= 0.05);
    const oldVal = Object.fromEntries(old.items.map((it) => [it.key, it.value]));
    const recalc = st.items.filter((it) => {
      const v0 = oldVal[it.key], v1 = it.value ?? null;
      return (v0 ?? null) === null ? v1 !== null : v1 === null || Math.abs((v0 as number) - v1) > 1e-6;
    }).map((it) => it.name);
    if (changedRel || recalc.length) {
      out.push(`${st.label}：${kcal(a)} → ${kcal(b)}` + (recalc.length ? `（値が変わった計算：${recalc.join("、")}）` : ""));
    }
  });
  return out;
}

/** 〈S²〉（消去前 → 消去後）。閉殻で計算した一重項には出ない */
const s2Text = (x: SpinPair["low"]) =>
  x.s2 === null ? "" : `・〈S²〉 ${x.s2.toFixed(3)}${x.s2_after !== null ? ` → ${x.s2_after.toFixed(3)}` : ""}`;

function blankSpec(): DiagramSpec {
  return { states: [{ label: "出発", calcs: [] }], qty: "G", std1M: true, notes: [] };
}

export default function ComparePage({ onOpenCalc, rev = 0, incoming, onIncomingUsed, folder = null, folderName, onClearFolder }: {
  onOpenCalc: (id: number) => void;
  /** 再スキャンなどで計算が変わるたびに増える番号 */
  rev?: number;
  /** フォルダの一覧の「比較」から開いたときのフォルダ。そのフォルダで作れる図を上に提案する */
  folder?: string | null;
  /** フォルダに自分で付けた名前 */
  folderName?: string;
  onClearFolder?: () => void;
  /** ほかのタブ（スクリーニング）から開く反応。あれば新しい図として開く */
  incoming?: { title: string; spec: DiagramSpec } | null;
  onIncomingUsed?: () => void;
}) {
  const [diagrams, setDiagrams] = useState<Diagram[]>([]);
  const putInList = (d: Diagram) => setDiagrams((ds) => (ds.some((x) => x.id === d.id) ? ds.map((x) => (x.id === d.id ? d : x)) : [...ds, d]));
  const { key: docKey, cur, saved, error: saveErr, open, edit: editDoc, store, remove, retry } = useDiagramDoc(putInList);
  const [ready, setReady] = useState(false);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  // 計算した結果と、どの図のどの定義から計算したか（別の図の結果を、いまの図のものとして出さないため）
  const [out, setOut] = useState<{ docKey: number; spec: DiagramSpec; res: DiagramResult } | null>(null);
  const [computeErr, setComputeErr] = useState<string | null>(null);
  const [choices, setChoices] = useState<Choice[]>([]);
  const [spin, setSpin] = useState<SpinPair[]>([]);
  // null は「探している途中」。探すのに数秒〜十数秒かかる（ブラウザ版は特に）ので、その間は「見つからない」と言わない
  const [auto, setAuto] = useState<AutoSystem[] | null>(null);
  const [autoErr, setAutoErr] = useState<string | null>(null);
  const autoStarted = useRef(false);
  const [check, setCheck] = useState<FinishedCheck | null>(null);
  const [feedback, setFeedback] = useState<AutoFeedback[]>([]);
  const svgRef = useRef<SVGSVGElement>(null);
  const msg = (e: unknown) => String((e as Error)?.message || e);

  useEffect(() => {
    api.diagrams().then((ds) => {
      setDiagrams(ds);
      if (incoming) {
        open({ id: 0, title: incoming.title, spec: incoming.spec });
        onIncomingUsed?.();
      } else {
        // 前に開いていた図があればその続き（保存していない変更があればそのまま、なければ保存されている内容）
        const now = ds.find((d) => d.id === cur?.id);
        if (!cur || (cur.id && !now)) open(ds[0] || { id: 0, title: "反応エネルギー図", spec: blankSpec() });
        else if (now && saved) open(now);
      }
      setReady(true);
    }).catch((e) => setLoadErr(msg(e)));
    // 自動の組み合わせ探しは重いので、図の計算が先に返ってから始める（ブラウザ版は1つずつ順に処理するため）
    const t = setTimeout(startAuto, 3000);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    api.choices().then(setChoices).catch((e) => setLoadErr(msg(e)));
    api.spin().then(setSpin).catch(() => {});
    if (autoStarted.current) loadAuto(); // 再スキャンしたあと
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rev]);

  function startAuto() {
    if (autoStarted.current) return;
    autoStarted.current = true;
    loadAuto();
  }
  /** 自動の組み合わせと、直しの一覧、完成形との突き合わせを読み直す */
  function loadAuto() {
    setAutoErr(null);
    api.auto()
      .then((a) => {
        setAuto(a);
        api.feedback().then(setFeedback).catch(() => {});
        api.autoCheck().then(setCheck).catch(() => setCheck(null));
      })
      .catch((e) => {
        setAuto([]);
        setAutoErr(msg(e));
      });
  }
  const sendFeedback = async (f: Parameters<typeof api.addFeedback>[0]) => {
    try {
      await api.addFeedback(f);
      loadAuto();
    } catch (e) {
      alert("直しを保存できませんでした：" + msg(e));
    }
  };
  const undoFeedback = async (id: number) => {
    try {
      await api.deleteFeedback(id);
      loadAuto();
    } catch (e) {
      alert("取り消せませんでした：" + msg(e));
    }
  };
  const res = out?.docKey === docKey ? out.res : null;
  useEffect(() => {
    if (res) startAuto();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [res]);

  // 再計算。文字を打つたびに計算し直さないよう、続けて編集している間は少し待つ
  const spec0 = ready ? cur?.spec : undefined;
  useEffect(() => {
    if (!spec0) return;
    let live = true;
    const t = setTimeout(() => {
      api.compute(spec0).then((r) => {
        if (!live) return;
        setOut({ docKey, spec: spec0, res: r });
        setComputeErr(null);
      }).catch((e) => live && setComputeErr(msg(e)));
    }, res ? 150 : 0);
    return () => {
      live = false;
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [spec0, rev]);

  const byKey = useMemo(() => Object.fromEntries(choices.map((c) => [c.key, c])), [choices]);
  const groupsOfChoices = useMemo(() => {
    const m = new Map<string, Choice[]>();
    choices.forEach((c) => {
      const g = c.group || "その他";
      if (!m.has(g)) m.set(g, []);
      m.get(g)!.push(c);
    });
    return [...m.entries()];
  }, [choices]);

  if (loadErr && !ready) return <div className="note note-err">図を読み込めませんでした：{loadErr}</div>;
  if (!cur || !ready) return <Loading lines={4} />;
  const spec = cur.spec;
  const edit = (f: (s: DiagramSpec) => DiagramSpec, title?: string) =>
    editDoc({ ...cur, title: title ?? cur.title, spec: f(structuredClone(spec)) });
  const setState = (i: number, f: (s: DiagramSpec["states"][number]) => void) =>
    edit((s) => {
      f(s.states[i]);
      return s;
    });
  const move = (i: number, d: number) =>
    edit((s) => {
      const j = i + d;
      if (j < 0 || j >= s.states.length) return s;
      [s.states[i], s.states[j]] = [s.states[j], s.states[i]];
      return s;
    });

  /** 別の図に移る前に。作業中の図は自動で保存するが、完成形の図の変更は「完成形を更新」を押すまで保存しないので確かめる */
  const canLeave = () => saved || !cur.finished ||
    window.confirm(`完成形の図「${cur.title}」の変更を、まだ保存していません。変更を捨てて、別の図に移りますか？`);
  const pick = (id: number) => {
    const d = diagrams.find((x) => x.id === id);
    if (d && canLeave()) open(d);
  };
  const recheck = () => {
    if (auto !== null) api.autoCheck().then(setCheck).catch(() => {});
  };
  /** 完成形として保存（今の値を記録する）。完成形の図なら、変更を反映して保存し直す。false なら完成形から外す */
  const finish = async (finished = true) => {
    try {
      await store(finished);
      recheck();
    } catch (e) {
      alert("保存できませんでした：" + msg(e));
    }
  };
  const newDiagram = () => canLeave() && open({ id: 0, title: "新しい反応エネルギー図", spec: blankSpec() });
  const dup = () => canLeave() && open({ id: 0, title: cur.title + "（コピー）", spec: structuredClone(spec) }, true);
  const del = async () => {
    if (!cur.id) return;
    if (!window.confirm(`${cur.finished ? "完成形の図" : "図"}「${cur.title}」を削除します。元に戻せません。よろしいですか？`)) return;
    try {
      await remove();
    } catch (e) {
      alert("削除できませんでした：" + msg(e));
      return;
    }
    const rest = diagrams.filter((d) => d.id !== cur.id);
    setDiagrams(rest);
    open(rest[0] || { id: 0, title: "反応エネルギー図", spec: blankSpec() });
  };
  const exportJson = () => {
    const blob = new Blob([JSON.stringify({ keisan_note_diagram: 1, title: cur.title, spec }, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = fname + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  const importJson = async (f: File) => {
    try {
      const d = parseDiagramFile(await f.text());
      if (canLeave()) open({ id: 0, ...d }, true);
    } catch (e) {
      alert("読み込めませんでした：" + msg(e));
    }
  };
  const fname = (cur.title || "energy_diagram").replace(/[\\/:*?"<>|\s]+/g, "_") + "_" + spec.qty;
  const nOk = res?.checks.filter((c) => c.ok === true).length ?? 0;
  const nWarn = res?.checks.filter((c) => c.ok === false).length ?? 0;

  // 開いただけでは保存しない（見るたびに「作業中」の図が増えないように）。変更したときか、完成形にしたときに保存する
  const openAuto = (a: AutoSystem) => {
    if (!canLeave()) return;
    open({ id: 0, title: a.title, spec: structuredClone(a.spec) });
    window.scrollTo({ top: 0 });
  };
  const finishedList = diagrams.filter((d) => d.finished);
  const workingList = diagrams.filter((d) => !d.finished);
  const fresh = !!res && out?.spec === spec; // いまの定義で計算し終わっているか
  const diff = cur.finished && cur.snapshot && fresh && saved ? snapshotDiff(cur.snapshot, res) : [];
  const shownAuto = (auto || []).filter((a) => !a.hidden);
  const hiddenAuto = (auto || []).filter((a) => a.hidden);
  const autoDiagrams = shownAuto.filter((a) => !a.screen);
  const nScreen = shownAuto.length - autoDiagrams.length;
  // フォルダから開いたとき：そのフォルダの計算でできている図（自動・保存した図）
  const inDir = (spec: DiagramSpec) => folder !== null && specInFolder(spec, folder);
  const dirAuto = folder !== null ? autoDiagrams.filter((a) => inDir(a.spec)) : [];
  const dirScreen = folder !== null ? shownAuto.filter((a) => a.screen && inDir(a.spec)).length : 0;
  const dirSaved = folder !== null ? diagrams.filter((d) => inDir(d.spec)) : [];
  const checkOf = (id: number) => check?.items.find((x) => x.diagram_id === id);
  const openAutoByKey = (key: string) => {
    const a = shownAuto.find((x) => x.key === key);
    if (a) openAuto(a);
  };

  return (
    <div className="todo">
      <section className="card todo-main">
        {folder !== null && (
          <div className="folder-suggest" role="region" aria-label="このフォルダで作れるエネルギー図">
            <div className="row-wrap">
              <strong>フォルダ {folderName ? <>{folderName}（<span className="mono">{folder || "直下"}</span>）</> : <span className="mono">{folder || "（直下）"}</span>} で作れるエネルギー図</strong>
              <div className="grow" />
              <button type="button" className="mini" onClick={onClearFolder}>閉じて全部の反応を見る</button>
            </div>
            {auto === null ? (
              <p className="muted small">計算の組み合わせを探しています…（計算の数が多いと十数秒かかります）</p>
            ) : dirAuto.length === 0 && dirSaved.length === 0 ? (
              <p className="muted small">このフォルダの計算だけでそろう反応は見つかりませんでした。右の「自動で見つけた反応」にほかのフォルダと組み合わせた候補があります。</p>
            ) : (
              <ul className="suggest-list">
                {dirAuto.map((a, i) => (
                  <li key={a.key || i}>
                    <button type="button" className={cur.id === 0 && cur.title === a.title ? "primary" : ""} onClick={() => openAuto(a)}>図を開く</button>
                    <span><b>{a.title}</b>
                      <span className="muted small"> ・ {a.spec.states.length} 段 ・ {a.conditions}</span></span>
                    <span className={`pill tiny ${a.complete ? "ok" : "part"}`}>{a.complete ? "全部そろっている" : `図にできる状態 ${a.n_ready} / ${a.n_states}`}</span>
                  </li>
                ))}
                {dirSaved.map((d) => (
                  <li key={"d" + d.id}>
                    <button type="button" className={cur.id === d.id ? "primary" : ""} onClick={() => pick(d.id)}>図を開く</button>
                    <span><b>{d.finished ? "★ " : ""}{d.title}</b><span className="muted small"> ・ {d.finished ? "保存した完成形" : "作業中の図"} ・ {d.spec.states.length} 段</span></span>
                  </li>
                ))}
              </ul>
            )}
            {dirScreen > 0 && <p className="muted small">出発状態 → TS だけの反応（スクリーニング）{dirScreen} 件は「スクリーニング」タブの表にあります。</p>}
          </div>
        )}
        <div className="card-head">
          <select aria-label="エネルギー図を選ぶ" value={cur.id || ""} onChange={(e) => pick(Number(e.target.value))}>
            {!cur.id && <option value="">（新規・未保存）</option>}
            {finishedList.length > 0 && (
              <optgroup label="完成形（保存した図）">
                {finishedList.map((d) => <option key={d.id} value={d.id}>★ {d.title}</option>)}
              </optgroup>
            )}
            <optgroup label="作業中">
              {workingList.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
            </optgroup>
          </select>
          <button type="button" onClick={newDiagram}>新規</button>
          <button type="button" onClick={dup}>複製</button>
          <button type="button" onClick={del} disabled={!cur.id}>削除</button>
          {cur.finished ? (
            <>
              <span className="pill ok" title={`保存した日時：${SAVED_AT(cur.saved_at)}`}>★ 完成形</span>
              {!saved && <button type="button" className="primary" onClick={() => finish()} title="今の変更で完成形を保存し直します">完成形を更新</button>}
              {!saved && <button type="button" onClick={() => { const d = diagrams.find((x) => x.id === cur.id); if (d) open(d); }}>変更を取り消す</button>}
              <button type="button" onClick={() => finish(false)} title="完成形の印を外して「作業中」に戻します（図は消えません）">完成形から外す</button>
              <span className="muted small">{saved ? `${SAVED_AT(cur.saved_at)} に保存` : "変更はまだ保存していません"}</span>
            </>
          ) : (
            <>
              <button type="button" className="primary" onClick={() => finish()} title="この図を完成形として保存します。計算が増えても中身は変わらず、値が変わったときはお知らせします">★ 完成形として保存</button>
              {saveErr ? (
                <span className="small warn-text">保存できませんでした（{saveErr}）<button type="button" className="mini" onClick={retry}>もう一度</button></span>
              ) : (
                <span className="muted small">{!saved ? "保存中…" : cur.id ? "作業中（自動保存済み）" : "まだ保存していません（変更すると自動で保存します）"}</span>
              )}
            </>
          )}
          <div className="grow" />
          <div className="seg" role="group" aria-label="エネルギーの種類">
            <Glide />
            {(["G", "H", "E"] as const).map((q) => (
              <button key={q} type="button" className={spec.qty === q ? "on" : ""} onClick={() => edit((s) => ({ ...s, qty: q }))}>Δ{q}</button>
            ))}
          </div>
          <label className="small row-wrap" title="気体の標準状態（1 atm）から溶液の標準状態（1 M）への補正 RT ln(24.46)。化学種の数が基準と違う状態にだけ効く">
            <input type="checkbox" checked={spec.std1M} disabled={spec.qty !== "G"}
              onChange={(e) => edit((s) => ({ ...s, std1M: e.target.checked }))} />1 M 補正
          </label>
          <label className="small row-wrap" title="各状態の化学種の最終構造を、段の上か下の空いているほうに描きます">
            <input type="checkbox" checked={spec.structs !== false} onChange={(e) => edit((s) => ({ ...s, structs: e.target.checked }))} />構造を表示
          </label>
          <label className="small row-wrap" title="炭素についた水素も描く（N–H・O–H・金属ヒドリドはいつも描きます）">
            <input type="checkbox" checked={!!spec.showH} disabled={spec.structs === false} onChange={(e) => edit((s) => ({ ...s, showH: e.target.checked }))} />C–H も描く
          </label>
          <label className="small row-wrap" title="各段の下の名前（状態のラベル）をまとめて隠します。エネルギーの数値は残ります。名前は消えないので、チェックを入れ直せば戻ります">
            <input type="checkbox" checked={!spec.hideLabels} onChange={(e) => edit((s) => { const t = { ...s }; if (e.target.checked) delete t.hideLabels; else t.hideLabels = true; return t; })} />名前を表示
          </label>
          <label className="small row-wrap" title="その段で変わらず待っているだけの分子（基質・外れた配位子など）を、名前の下に「＋他 n 分子」とまとめて出します。図の中でクリックすると名前が出ます">
            <input type="checkbox" checked={!spec.hideRest} disabled={!!spec.hideLabels} onChange={(e) => edit((s) => { const t = { ...s }; if (e.target.checked) delete t.hideRest; else t.hideRest = true; return t; })} />他の分子
          </label>
          <button type="button" onClick={exportJson} title="図の定義（どの計算をどう足すか）を保存。別のパソコンやブラウザ版で読み込めます">定義を保存</button>
          <label className="filebtn" title="保存した図の定義を読み込む">
            定義を読み込む
            <input type="file" accept="application/json,.json" onChange={(e) => { const f = e.target.files?.[0]; if (f) importJson(f); e.target.value = ""; }} />
          </label>
        </div>
        <div className="pad col">
          <label className="small row-wrap">図のタイトル
            <input value={cur.title} onChange={(e) => edit((s) => s, e.target.value)} style={{ flex: "1 1 300px" }} />
          </label>
          {computeErr && <div className="note note-err" style={{ margin: 0 }}>図の値を計算できませんでした：{computeErr}</div>}
          {!res && !computeErr && <div className="muted small">計算中…</div>}
          {cur.finished && saved && fresh && (diff.length > 0 ? (
            <div className="snap-warn small">
              <div><strong>完成形として保存したとき（{SAVED_AT(cur.saved_at)}）から値が変わっています。</strong>計算の再実行や log の取り直しで、同じ名前の計算の値が変わったためです。</div>
              <ul>{diff.map((d, k) => <li key={k}>{d}</li>)}</ul>
              <button type="button" onClick={() => finish()}>今の値で保存し直す</button>
            </div>
          ) : (
            <div className="muted small">完成形として保存したときの値と同じです。</div>
          ))}
          {res && (
            <DiagramFrame res={res} svgRef={svgRef} fname={fname} views={spec.states.map((x) => x.views)} showH={!!spec.showH} structs={spec.structs !== false}
              rows={spec.rows} onRows={(n) => edit((s) => ({ ...s, rows: n }))}>
              {({ width, height, rows, view }) => (
              <EnergyDiagram ref={svgRef} width={width} height={height} rows={rows} view={view} res={res} title={cur.title} structs={spec.structs !== false} showH={!!spec.showH} labels={!spec.hideLabels} rest={spec.hideRest || spec.hideLabels ? undefined : spec.states.map((x) => ({ hide: x.hide || [], open: !!x.restOpen }))}
            onRest={(i) => setState(i, (x) => { if (x.restOpen) delete x.restOpen; else x.restOpen = true; })}
            views={spec.states.map((x) => x.views)} offsets={spec.states.map((x) => x.offset)}
            onView={(i, key, v) => setState(i, (x) => { const vs = { ...(x.views || {}) }; if (v) vs[key] = v; else delete vs[key]; x.views = vs; if (!Object.keys(vs).length) delete x.views; })}
            onOffset={(i, o) => setState(i, (x) => { if (o) x.offset = o; else delete x.offset; })} />
              )}
            </DiagramFrame>
          )}
          {res && spec.structs !== false && res.states.some((x) => x.structures?.length) && (
            <div className="muted small">構造は、ドラッグで回転 ・ Shift＋ドラッグで移動 ・ ダブルクリックで元の向きと位置に戻ります。</div>
          )}
          {res && (
            <div className="muted small">
              単位 kcal/mol ・ 基準：{spec.states[0]?.label || "1 行目"} ・ 各状態は化学種の和
              {res.std1M && res.corr ? ` ・ 1 M 補正 ${res.corr.toFixed(2)} kcal/mol × (化学種の数 − 基準の数)、${res.T} K` : ""}
            </div>
          )}
        </div>
        <div className="table-wrap">
          <table className="states">
            <thead>
              <tr>
                <th>状態（図のラベル）</th>
                <th>使う計算（足し算）</th>
                <th className="num">{spec.qty} / Hartree</th>
                <th className="num">{res?.label}</th>
                <th>虚振動</th>
                <th><span className="sr">並べ替え</span></th>
              </tr>
            </thead>
            <tbody>
              {spec.states.map((s, i) => {
                const r = res?.states[i];
                return (
                  <tr key={i}>
                    <td>
                      <input aria-label={`状態 ${i + 1} のラベル`} value={s.label} onChange={(e) => setState(i, (x) => { x.label = e.target.value; })} style={{ width: "100%", minWidth: 180 }} />
                      {spec.structs !== false && (s.views || s.offset) && (
                        <div className="molctl">
                          <button type="button" className="mini" onClick={() => setState(i, (x) => { delete x.views; delete x.offset; })}>構造の向き・位置を元に戻す</button>
                        </div>
                      )}
                    </td>
                    <td>
                      <div className="chips">
                        {s.calcs.map((k, ci) => {
                          const it = r?.items[ci];
                          const ch = byKey[k];
                          return (
                            <span key={k + ci} className="chip">
                              {ch ? <a href="#" className="mono" onClick={(e) => { e.preventDefault(); onOpenCalc(ch.id); }}>{ch.name}</a>
                                : <span className="mono warn-text">{k}</span>}
                              {it && it.status && it.status !== "normal" && <span className={`pill tiny ${STATUS[it.status]?.cls}`}>{statusLabel(it.status)}</span>}
                              {spec.structs !== false && (
                                <label className="molchk" title="この化学種の構造を図に載せる">
                                  <input type="checkbox" checked={s.struct !== "" && !(s.hide || []).includes(k) && (!s.struct || s.struct === k)}
                                    onChange={(e) => setState(i, (x) => {
                                      if (x.struct !== undefined) { const only = x.struct; x.hide = x.calcs.filter((c) => only === "" || c !== only); delete x.struct; }
                                      const h = new Set(x.hide || []);
                                      if (e.target.checked) h.delete(k); else h.add(k);
                                      x.hide = [...h];
                                      if (!x.hide.length) delete x.hide;
                                    })} />構造
                                </label>
                              )}
                              <button type="button" className="x" aria-label={`${ch?.name || k} を外す`}
                                onClick={() => setState(i, (x) => { x.calcs.splice(ci, 1); })}>×</button>
                            </span>
                          );
                        })}
                        <select aria-label="計算を足す" value="" onChange={(e) => e.target.value && setState(i, (x) => { x.calcs.push(e.target.value); })}>
                          <option value="">＋ 計算を足す</option>
                          {groupsOfChoices.map(([g, cs]) => (
                            <optgroup key={g} label={g}>
                              {cs.map((c) => (
                                <option key={c.key} value={c.key}>
                                  {c.name}（{c.formula}・{c.charge}・{MULT[c.mult] || c.mult}・{c.basis}{c.has_g ? "" : "・freqなし"}{c.status !== "normal" ? "・" + statusLabel(c.status) : ""}）
                                </option>
                              ))}
                            </optgroup>
                          ))}
                        </select>
                      </div>
                      {r && r.missing.length > 0 && <div className="small warn-text">{r.missing.join("、")}</div>}
                    </td>
                    <td className="num mono small">{minus(r?.sum, 6)}</td>
                    <td className="num mono">{kcal(r?.rel)}</td>
                    <td className="small" style={{ whiteSpace: "nowrap" }}>
                      {r?.items.map((it) => (it.n_imag === null || it.n_imag === undefined ? "—" : it.n_imag === 1 && it.lowest_freq ? `1（${minus(Math.round(it.lowest_freq))}）` : String(it.n_imag))).join(" / ")}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 2 }}>
                      <button type="button" className="mini" aria-label="上へ" onClick={() => move(i, -1)} disabled={i === 0}>↑</button>
                      <button type="button" className="mini" aria-label="下へ" onClick={() => move(i, 1)} disabled={i === spec.states.length - 1}>↓</button>
                      <button type="button" className="mini" aria-label="この状態を消す" onClick={() => edit((x) => { x.states.splice(i, 1); return x; })}>×</button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="pad col">
          <div className="row-wrap">
            <button type="button" onClick={() => edit((s) => { s.states.push({ label: `状態 ${s.states.length + 1}`, calcs: [...(s.states[s.states.length - 1]?.calcs || [])] }); return s; })}>状態を追加</button>
            <span className="muted small">1 行目が基準（0.0）。TS（虚振動 1 本）の段は赤で描きます。ラベルの「 + 」は図で改行されます。</span>
          </div>
        </div>
      </section>
      <div className="todo-side">
        <section className="card">
          <div className="card-head">
            <h2>保存した図（完成形）</h2>
            <span className="muted small">計算が増えても中身は変わりません</span>
          </div>
          {finishedList.length === 0 ? (
            <p className="pad muted small" style={{ paddingTop: 10 }}>
              まだありません。図を開いて「★ 完成形として保存」を押すと、ここに並びます。
              下の「自動で見つけた反応」は新しい計算に合わせて変わりますが、保存した図は変わりません。
            </p>
          ) : (
            <>
              <FinishedCheckView check={check} onOpenAuto={openAutoByKey} />
              <ul className="saved-list">
                {finishedList.map((d) => (
                  <li key={d.id} className={d.id === cur.id ? "on" : ""}>
                    <button type="button" className="linklike" onClick={() => pick(d.id)}>★ {d.title}</button>
                    {checkBadge(checkOf(d.id))}
                    <span className="muted small">{d.spec.states.length} 段 ・ {SAVED_AT(d.saved_at)} 保存</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
        <section className="card" data-tour="cmp-auto">
          <div className="card-head">
            <h2>自動で見つけた反応</h2>
            <span className="muted small">原子の数がそろう計算の組み合わせを探しました</span>
          </div>
          {auto === null && <p className="pad muted small" style={{ paddingTop: 10 }}>計算の組み合わせを探しています…（計算の数が多いと十数秒かかります）</p>}
          {autoErr && <p className="pad warn-text small" style={{ paddingTop: 10 }}>探す途中でエラーになりました：{autoErr}</p>}
          {auto !== null && !autoErr && autoDiagrams.length === 0 && <p className="pad muted small" style={{ paddingTop: 10 }}>同じ条件で原子数がそろう組み合わせは見つかりませんでした。</p>}
          {nScreen > 0 && <p className="pad muted small" style={{ paddingTop: 10 }}>出発状態 → TS だけの反応（スクリーニング）{nScreen} 件は「スクリーニング」タブの表にまとめています。</p>}
          {autoDiagrams.map((a, i) => (
            <AutoSystemCard key={a.key || i} a={a} onOpen={openAuto} onFeedback={sendFeedback} />
          ))}
          <FeedbackList hidden={hiddenAuto} feedback={feedback} onUndo={undoFeedback} />
        </section>
        <section className="card">
          <div className="card-head">
            <h2>条件チェック</h2>
            <span className="pill ok">{nOk}項目 OK</span>
            {nWarn > 0 && <span className="pill part">注意 {nWarn}</span>}
          </div>
          {res?.checks.map((c, i) => (
            <div className="bad" key={i} style={{ flexDirection: "row", gap: 10, alignItems: "flex-start" }}>
              <span className={`pill ${c.ok === true ? "ok" : c.ok === false ? "part" : "fchk"}`} style={{ marginLeft: 0 }}>
                {c.ok === true ? "OK" : c.ok === false ? "注意" : "メモ"}
              </span>
              <div className="col" style={{ padding: 0, gap: 2 }}>
                <span>{c.label}</span>
                <span className="small muted">{c.detail}</span>
              </div>
            </div>
          ))}
        </section>
        <section className="card">
          <div className="card-head">
            <h2>スピン状態の比較</h2>
            <span className="muted small">同じ組成・電荷・条件で、構造がいちばん近い 2 つのスピン状態（一重項と三重項など）</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>分子</th><th>低スピン</th><th>高スピン</th><th className="num">高スピン − 低スピン</th></tr>
              </thead>
              <tbody>
                {spin.map((p, i) => (
                  <tr key={i}>
                    <td className="small">{p.group}<div className="muted">電荷 {p.charge}・{p.basis}</div></td>
                    <td className="small">
                      <a href="#" className="mono" onClick={(e) => { e.preventDefault(); onOpenCalc(p.low.id); }}>{p.low.name}</a>
                      <div><span className={`pill tiny ${STATUS[p.low.status]?.cls}`} style={{ marginLeft: 0 }}>{statusLabel(p.low.status)}</span>
                        <span className="muted"> {MULT[p.low.mult] || `多重度${p.low.mult}`}{s2Text(p.low)}</span></div>
                    </td>
                    <td className="small">
                      <a href="#" className="mono" onClick={(e) => { e.preventDefault(); onOpenCalc(p.high.id); }}>{p.high.name}</a>
                      <div><span className={`pill tiny ${STATUS[p.high.status]?.cls}`} style={{ marginLeft: 0 }}>{statusLabel(p.high.status)}</span>
                        <span className="muted"> {MULT[p.high.mult] || `多重度${p.high.mult}`}{s2Text(p.high)}</span></div>
                    </td>
                    <td className={`num mono ${p.provisional || p.differs ? "warn-text" : ""}`}>{p.provisional ? "暫定 " : ""}ΔE {kcal(p.delta)} kcal/mol
                      {p.delta_g !== null && p.delta_g !== undefined && <div>ΔG {kcal(p.delta_g)} kcal/mol</div>}
                      {p.differs && <div className="small" title="2 つの構造で、結合している原子の組が違います。同じ組成の別の異性体を比べているかもしれません">結合のつながり方が違う</div>}</td>
                  </tr>
                ))}
                {spin.length === 0 && <tr><td colSpan={4} className="muted small">同じ条件でスピン状態の違う組はまだありません</td></tr>}
              </tbody>
            </table>
          </div>
          <p className="pad muted small" style={{ paddingTop: 8 }}>正の値なら低スピンのほうが安定です。ΔE は電子エネルギーの差で、両方に freq があれば ΔG も出します。正常終了していない計算は最後の SCF エネルギーで比べ、「暫定」と表示します。〈S²〉は消去前 → 消去後の値です。低スピンが一重項で 0 から大きくずれるときは開殻一重項（broken symmetry）で、E には三重項が混ざっています。</p>
        </section>
      </div>
    </div>
  );
}
