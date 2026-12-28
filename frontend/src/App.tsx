import { useCallback, useEffect, useRef, useState } from "react";
import { api, DiagramSpec, FolderData, Group, GroupDetail, OrbitalCalc, Status } from "./api";
import { bytes, dateFromEpoch } from "./format";
import DetailPanel from "./components/DetailPanel";
import LineagePanel from "./components/LineagePanel";
import FolderPanel from "./components/FolderPanel";
import TodoPage from "./components/TodoPage";
import ComparePage from "./components/ComparePage";
import ScreeningPage from "./components/ScreeningPage";
import Tour, { TOUR_KEY, TOUR_STEPS } from "./components/Tour";
import { Glide, Loading, RefreshMark } from "./components/motion";
import LabelEdit, { MarkDot } from "./components/LabelEdit";
import { labelId, useLabels } from "./labels";
import { useAutoSave } from "./autosave";
import { webNotice } from "./web/host";

const VIEWS = ["lineage", "todo", "compare", "screen"] as const;
type View = (typeof VIEWS)[number];

function readHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  return {
    view: VIEWS.find((v) => v === h.get("v")) || "lineage",
    group: h.get("g") ? Number(h.get("g")) : null,
    calc: h.get("c") ? Number(h.get("c")) : null,
    folder: h.get("f"),
  };
}

/** 左の一覧：フォルダごとの分子（グループ）の数・計算の数・軌道のある計算の数 */
function foldersOf(groups: Group[]) {
  const m = new Map<string, { dir: string; n: number; calcs: number; orb: number }>();
  groups.forEach((g) => {
    const d = g.folder ?? "";
    const f = m.get(d) || { dir: d, n: 0, calcs: 0, orb: 0 };
    f.n++;
    f.calcs += g.n;
    f.orb += g.n_orb || 0;
    m.set(d, f);
  });
  return [...m.values()].sort((a, b) => a.dir.localeCompare(b.dir, "ja"));
}

export default function App() {
  const init = readHash();
  const [status, setStatus] = useState<Status | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);
  const [view, setView] = useState<View>(init.view);
  // スクリーニングの表から「図」で開く反応（比較タブに渡す）
  const [incoming, setIncoming] = useState<{ title: string; spec: DiagramSpec } | null>(null);
  const [groupId, setGroupId] = useState<number | null>(init.group);
  const [gd, setGd] = useState<GroupDetail | null>(null);
  const [calcId, setCalcId] = useState<number | null>(init.calc);
  const [scanning, setScanning] = useState<string | null>(null); // 再スキャン中に、ボタンに出す文字
  // 再スキャンや、グループ・系譜の変更で計算が変わるたびに増やす番号。開いている画面は、これが変わったら値を読み直す
  const [rev, setRev] = useState(0);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<{ id: number; display_name: string; group_id: number; status: string }[] | null>(null);
  const note = useAutoSave("", (text) => api.saveNote("folder", "root", text));
  const [noteReady, setNoteReady] = useState(false); // 前に書いたメモを読むまでは書けないようにする（知らずに上書きしないため）
  const [notice, setNotice] = useState<string | null>(null);
  const [orbs, setOrbs] = useState<OrbitalCalc[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [tour, setTour] = useState(false);
  // 真ん中に一覧を出しているフォルダと、その中で系譜を開いている分子
  const [folder, setFolder] = useState<string | null>(init.folder);
  const { labels, save: saveLabel } = useLabels();
  const [fdata, setFdata] = useState<FolderData | null>(null);
  const [floading, setFloading] = useState(false);
  const [openG, setOpenG] = useState<number | null>(init.group);
  // フォルダの「比較」から開いたとき：そのフォルダで作れる図だけを提案する
  const [compareDir, setCompareDir] = useState<string | null>(null);

  // 続けて別のものを開いたとき、あとから返ってきた前の結果で上書きしないための番号
  const reqG = useRef(0);
  const reqF = useRef(0);
  const fail = (e: unknown) => setErr(String((e as Error)?.message || e));

  const loadFolder = useCallback(async (dir: string) => {
    const n = ++reqF.current;
    setFloading(true);
    try {
      const d = await api.folder(dir);
      if (n === reqF.current) setFdata(d);
    } catch (e) {
      fail(e);
    } finally {
      if (n === reqF.current) setFloading(false);
    }
  }, []);

  const loadGroup = useCallback(async (id: number) => {
    const n = ++reqG.current;
    try {
      const d = await api.group(id);
      if (n === reqG.current) setGd(d);
    } catch (e) {
      fail(e);
    }
  }, []);

  const loadAll = useCallback(async (preferGroup?: number | null) => {
    try {
      const [s, gs, os] = await Promise.all([api.status(), api.groups(), api.orbitals()]);
      setStatus(s);
      setOrbs(os);
      setGroups(gs);
      const has = (id: number | null | undefined) => gs.some((g) => g.id === id);
      const want = preferGroup ?? groupId;
      const gid = has(want) ? want! : gs.slice().sort((a, b) => b.n - a.n)[0]?.id ?? null;
      setGroupId(gid);
      setOpenG((o) => (o === null ? null : has(preferGroup) ? preferGroup! : has(o) ? o : null));
      if (gid !== null) await loadGroup(gid);
      // フォルダ：今のフォルダがまだあればそれ、なければ開いている分子のフォルダ
      const dirs = new Set(gs.map((g) => g.folder ?? ""));
      const dir = folder !== null && dirs.has(folder) ? folder : gs.find((g) => g.id === gid)?.folder ?? [...dirs].sort()[0] ?? null;
      setFolder(dir);
      if (dir !== null) await loadFolder(dir);
      setErr(null);
    } catch (e) {
      fail(e);
    }
  }, [groupId, folder, loadFolder, loadGroup]);
  /** 計算が変わったあと：一覧を読み直し、開いている画面にも読み直してもらう */
  const reload = async (preferGroup?: number | null) => {
    setRev((n) => n + 1);
    await loadAll(preferGroup);
  };

  useEffect(() => {
    loadAll(init.group);
    api.notes("folder").then((ns) => {
      note.load(ns.find((n) => n.target_id === "root")?.text || "");
      setNoteReady(true);
    }).catch(fail);
    return webNotice(setNotice);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const p = new URLSearchParams();
    p.set("v", view);
    if (folder !== null) p.set("f", folder);
    if (openG !== null) p.set("g", String(openG));
    if (calcId !== null) p.set("c", String(calcId));
    history.replaceState(null, "", "#" + p.toString());
  }, [view, openG, calcId, folder]);

  const pickFolder = async (dir: string) => {
    setView("lineage");
    if (dir !== folder) {
      setFolder(dir);
      setOpenG(null);
      setCalcId(null);
      setFdata(null);
    }
    await loadFolder(dir);
  };

  // フォルダの一覧で分子の行を押す：系譜を開く・閉じる
  const toggleGroup = async (id: number) => {
    if (openG === id) {
      setOpenG(null);
      return;
    }
    setOpenG(id);
    setGroupId(id);
    await loadGroup(id);
  };

  const openCalc = async (id: number, gid?: number) => {
    setView("lineage");
    setCalcId(id);
    let g = gid;
    if (g === undefined) {
      try {
        g = (await api.calc(id)).group_id;
      } catch {
        return; // 詳細の欄に「表示できませんでした」と出る
      }
    }
    // その計算の分子があるフォルダを開き、系譜を広げる
    const dir = groups.find((x) => x.id === g)?.folder;
    if (dir !== undefined && dir !== folder) {
      setFolder(dir);
      loadFolder(dir);
    }
    setOpenG(g);
    if (g !== groupId || !gd) {
      setGroupId(g);
      await loadGroup(g);
    }
  };

  const rescan = async () => {
    setScanning("スキャン中…");
    try {
      const r = await api.rescan((i, n) => setScanning(`スキャン中… ${i} / ${n}`));
      if (!r.ok) throw new Error(r.message || "再スキャンできませんでした");
      await reload();
    } catch (e) {
      setErr("再スキャンできませんでした。前に読み込んだ内容を表示しています：" + String((e as Error)?.message || e));
    } finally {
      setScanning(null);
    }
  };

  useEffect(() => {
    if (!q.trim()) {
      setHits(null);
      return;
    }
    let live = true;
    const t = setTimeout(() => api.search(q.trim()).then((h) => live && setHits(h)).catch(fail), 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [q]);

  // 初めて開いたときだけ、使い方ガイドを出す（データが表示されてから）
  useEffect(() => {
    if (!status) return;
    let seen = false;
    try {
      seen = !!localStorage.getItem(TOUR_KEY);
    } catch {
      seen = true;
    }
    if (seen) return;
    const t = setTimeout(() => {
      setView("lineage");
      setTour(true);
    }, 500);
    return () => clearTimeout(t);
  }, [status]);

  const startTour = () => {
    setView("lineage");
    setTimeout(() => setTour(true), 50);
  };

  const todo = status?.todo;
  return (
    <div className="app">
      <header className="top">
        <div className="brand">計算ノート</div>
        <div className="root mono" title="読み取り専用で開いています">{status?.root || "…"}</div>
        {status && (
          <div className="muted small">
            {status.n_files}ファイル ・ {bytes(status.total_size)} ・ log {status.exts[".log"] || 0}件{status.exts[".inp"] ? ` ・ ORCA 入力 ${status.exts[".inp"]}件` : ""}
            {status.last_scan && ` ・ 最終スキャン ${dateFromEpoch(status.last_scan.finished_at)}（${status.last_scan.n_parsed} 件を読み直し・${status.last_scan.elapsed_s} 秒）`}
          </div>
        )}
        <div className="grow" />
        <nav className="tabs" aria-label="画面">
          <Glide />
          <button type="button" className={view === "lineage" ? "on" : ""} onClick={() => setView("lineage")}>系譜</button>
          <button type="button" data-tour="todo" className={view === "todo" ? "on" : ""} onClick={() => setView("todo")}>
            要対応{todo ? `（${todo.squid_log + todo.incomplete + todo.error}）` : ""}
          </button>
          <button type="button" data-tour="compare" className={view === "compare" ? "on" : ""} onClick={() => { setCompareDir(null); setView("compare"); }}>比較</button>
          <button type="button" data-tour="screen" className={view === "screen" ? "on" : ""} onClick={() => setView("screen")}>スクリーニング</button>
        </nav>
        <div className="search" data-tour="search">
          <label htmlFor="q" className="small muted">検索</label>
          <input id="q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="計算名・汎関数・基底・メモ・組成式" />
          {hits && (
            <ul className="hits card">
              {hits.length === 0 && <li className="muted small" style={{ padding: "6px 10px" }}>見つかりません</li>}
              {hits.map((h) => (
                <li key={h.id}>
                  <button type="button" onClick={() => { setQ(""); openCalc(h.id, h.group_id); }}>
                    <span className="mono">{h.display_name}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <button type="button" data-tour="rescan" onClick={rescan} disabled={!!scanning}><RefreshMark turning={!!scanning} />{scanning || "再スキャン"}</button>
        <button type="button" data-tour="help" className="help-btn" onClick={startTour} title="使い方をもう一度見る">使い方</button>
      </header>
      {err && <div className="note note-err row-wrap">{err}<span className="grow" /><button type="button" className="mini" onClick={() => setErr(null)}>閉じる</button></div>}
      {notice && <div className="note note-warn">{notice}</div>}
      {status && status.parse_errors.length > 0 && (
        <div className="note note-warn">
          読めなかったファイルが {status.parse_errors.length} 件：
          {status.parse_errors.slice(0, 5).map((p) => `${p.path}（${p.parse_error}）`).join("、")}
        </div>
      )}
      <div className="body">
        <nav className="side" aria-label="分子グループ" data-tour="side">
          <Glide of=".side-dir.on" rail />
          <div className="side-label">フォルダ</div>
          {foldersOf(groups).map((f) => {
            const l = labels[labelId.dir(f.dir)];
            const orig = f.dir || "（直下）";
            return (
              <div key={"d:" + f.dir} className={`side-item side-dir ${f.dir === folder && view === "lineage" ? "on" : ""}`}>
                <a href="#" className="side-dir-link"
                  title={`${l?.name ? l.name + "：" : ""}${f.dir || "（読み込んだフォルダの直下）"}：分子 ${f.n} ・ 計算 ${f.calcs}`}
                  onClick={(e) => { e.preventDefault(); pickFolder(f.dir); }}>
                  <span className="side-dir-name">
                    <MarkDot mark={l?.mark} />
                    {l?.name ? <>{l.name}<span className="mono muted orig">{orig}</span></> : orig}
                    {f.orb ? <span className="pill orb tiny" title={`軌道（cube）がある計算 ${f.orb} 件`}>軌道</span> : null}
                  </span>
                  <span className="mono muted small" title={`分子 ${f.n} ・ 計算 ${f.calcs}`}>{f.n}</span>
                </a>
                <LabelEdit value={l} original={orig} what="フォルダ" onSave={(v) => saveLabel(labelId.dir(f.dir), v)} />
              </div>
            );
          })}
          {orbs.length > 0 && (
            <>
              <div className="side-label">軌道（HOMO・LUMO の cube）</div>
              {orbs.map((o) => (
                <a key={o.id} href="#" className={`side-item ${o.id === calcId && view === "lineage" ? "on" : ""}`}
                  title={`${o.group_name || ""} ／ ${o.display_name}`}
                  onClick={(e) => { e.preventDefault(); openCalc(o.id, o.group_id); }}>
                  <span className="mono small">{o.display_name}</span>
                  <span className="pill orb tiny">{o.orbitals.join("・")}</span>
                </a>
              ))}
            </>
          )}
          <div className="side-label">要対応</div>
          {todo && (
            <>
              <a href="#" className="side-item" onClick={(e) => { e.preventDefault(); setView("todo"); }}>
                <span>SQUIDから取得</span><span className="pill fchk">{todo.squid_log}</span>
              </a>
              <a href="#" className="side-item" onClick={(e) => { e.preventDefault(); setView("todo"); }}>
                <span>未完了</span><span className="pill part">{todo.incomplete}</span>
              </a>
              <a href="#" className="side-item" onClick={(e) => { e.preventDefault(); setView("todo"); }}>
                <span>エラー終了</span><span className="pill err">{todo.error}</span>
              </a>
              <a href="#" className="side-item" onClick={(e) => { e.preventDefault(); setView("todo"); }}>
                <span>整理候補</span><span className="pill nolog">{todo.cleanup}</span>
              </a>
            </>
          )}
          <div className="side-label">フォルダのメモ {note.state.error && <span className="warn-text">保存できませんでした</span>}</div>
          <textarea className="folder-note" rows={4} value={note.value} placeholder={noteReady ? "フォルダ全体のメモ" : "読み込み中…"} disabled={!noteReady} title={note.state.error || undefined}
            onChange={(e) => note.setValue(e.target.value)} onBlur={note.flush} />
        </nav>
        <main className="main">
          <div key={view} className="view-in">
          {view === "todo" ? (
            <TodoPage onOpenCalc={(id) => openCalc(id)} rev={rev} />
          ) : view === "compare" ? (
            <ComparePage onOpenCalc={(id) => openCalc(id)} rev={rev} incoming={incoming} onIncomingUsed={() => setIncoming(null)}
              folder={compareDir} folderName={compareDir !== null ? labels[labelId.dir(compareDir)]?.name : undefined}
              onClearFolder={() => setCompareDir(null)} />
          ) : view === "screen" ? (
            <ScreeningPage onOpenCalc={(id) => openCalc(id)} rev={rev}
              onDiagram={(a) => { setIncoming({ title: a.title, spec: structuredClone(a.spec) }); setView("compare"); }} />
          ) : (
            <div className="split">
              {folder !== null ? (
                <FolderPanel data={fdata} loading={floading} openId={openG} gd={gd} selected={calcId}
                  onToggle={toggleGroup} onSelect={(id) => setCalcId(id)} onChanged={(g) => reload(g ?? groupId)}
                  onCompare={() => { setCompareDir(folder); setView("compare"); }}
                  labels={labels} onLabel={saveLabel} />
              ) : gd ? (
                <LineagePanel key={gd.group.id + ":" + gd.group.name} data={gd} selected={calcId} onSelect={(id) => setCalcId(id)}
                  onChanged={(g) => reload(g ?? groupId)} />
              ) : (
                <section className="card lineage" data-tour="lineage"><Loading /></section>
              )}
              {calcId !== null ? (
                <DetailPanel calcId={calcId} rev={rev} groups={groups} onSelect={(id, g) => openCalc(id, g)}
                  onChanged={(g) => reload(g ?? groupId)} />
              ) : (
                <aside className="card detail" data-tour="detail">
                  <p className="pad muted">{folder !== null ? "真ん中の一覧で分子を開き、計算を選ぶと" : "左の表から計算を選ぶと"}、3D構造・自動要約・値・ファイルが表示されます。</p>
                </aside>
              )}
            </div>
          )}
          </div>
        </main>
      </div>
      {tour && <Tour steps={TOUR_STEPS} onView={setView} onClose={() => { setTour(false); setView("lineage"); }} />}
    </div>
  );
}
