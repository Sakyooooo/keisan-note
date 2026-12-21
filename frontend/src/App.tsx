import { useCallback, useEffect, useState } from "react";
import { api, DiagramSpec, Group, GroupDetail, OrbitalCalc, Status } from "./api";
import { bytes, dateFromEpoch } from "./format";
import DetailPanel from "./components/DetailPanel";
import LineagePanel from "./components/LineagePanel";
import TodoPage from "./components/TodoPage";
import ComparePage from "./components/ComparePage";
import ScreeningPage from "./components/ScreeningPage";
import Tour, { TOUR_KEY, TOUR_STEPS } from "./components/Tour";

type View = "lineage" | "todo" | "compare" | "screen";

function readHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  return {
    view: (h.get("v") as View) || "lineage",
    group: h.get("g") ? Number(h.get("g")) : null,
    calc: h.get("c") ? Number(h.get("c")) : null,
  };
}

/** 左の一覧用に、グループをフォルダごとにまとめる。フォルダが1つだけなら見出しなし（dir=null）で並べる */
function groupsByFolder(groups: Group[]): [string | null, Group[]][] {
  const m = new Map<string, Group[]>();
  groups.forEach((g) => {
    const d = g.folder ?? "";
    if (!m.has(d)) m.set(d, []);
    m.get(d)!.push(g);
  });
  if (m.size <= 1) return [[null, groups]];
  return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0], "ja"));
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
  const [scanning, setScanning] = useState(false);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<{ id: number; display_name: string; group_id: number; status: string }[]>([]);
  const [folderNote, setFolderNote] = useState("");
  const [orbs, setOrbs] = useState<OrbitalCalc[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [tour, setTour] = useState(false);
  // 左の「分子」一覧で開いているフォルダ（ブラウザに覚えておく）
  const [openDirs, setOpenDirs] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(localStorage.getItem("keisan-note-open-folders") || "[]"));
    } catch {
      return new Set();
    }
  });
  const toggleDir = (d: string) =>
    setOpenDirs((cur) => {
      const n = new Set(cur);
      if (n.has(d)) n.delete(d);
      else n.add(d);
      localStorage.setItem("keisan-note-open-folders", JSON.stringify([...n]));
      return n;
    });

  const loadAll = useCallback(async (preferGroup?: number | null) => {
    try {
      const [s, gs, os] = await Promise.all([api.status(), api.groups(), api.orbitals()]);
      setStatus(s);
      setOrbs(os);
      setGroups(gs);
      const want = preferGroup ?? groupId;
      const gid = gs.find((g) => g.id === want)?.id ?? gs.slice().sort((a, b) => b.n - a.n)[0]?.id ?? null;
      setGroupId(gid);
      if (gid !== null) setGd(await api.group(gid));
      setErr(null);
    } catch (e) {
      setErr(String(e));
    }
  }, [groupId]);

  useEffect(() => {
    loadAll(init.group);
    api.notes("folder").then((ns) => setFolderNote(ns.find((n) => n.target_id === "root")?.text || ""));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const p = new URLSearchParams();
    p.set("v", view);
    if (groupId !== null) p.set("g", String(groupId));
    if (calcId !== null) p.set("c", String(calcId));
    history.replaceState(null, "", "#" + p.toString());
  }, [view, groupId, calcId]);

  const pickGroup = async (id: number) => {
    setView("lineage");
    setGroupId(id);
    setCalcId(null);
    setGd(await api.group(id));
  };

  const openCalc = async (id: number, gid?: number) => {
    setView("lineage");
    setCalcId(id);
    let g = gid;
    if (g === undefined) {
      const c = await api.calc(id);
      g = c.group_id;
    }
    if (g !== groupId || !gd) {
      setGroupId(g);
      setGd(await api.group(g));
    }
  };

  const rescan = async () => {
    setScanning(true);
    try {
      await api.rescan();
      await loadAll();
    } finally {
      setScanning(false);
    }
  };

  useEffect(() => {
    if (!q.trim()) {
      setHits([]);
      return;
    }
    const t = setTimeout(() => api.search(q.trim()).then(setHits), 200);
    return () => clearTimeout(t);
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
            {status.last_scan && ` ・ 最終スキャン ${dateFromEpoch(status.last_scan.finished_at)}（${status.last_scan.elapsed_s} 秒）`}
          </div>
        )}
        <div className="grow" />
        <nav className="tabs" aria-label="画面">
          <button type="button" className={view === "lineage" ? "on" : ""} onClick={() => setView("lineage")}>系譜</button>
          <button type="button" data-tour="todo" className={view === "todo" ? "on" : ""} onClick={() => setView("todo")}>
            要対応{todo ? `（${todo.squid_log + todo.incomplete + todo.error}）` : ""}
          </button>
          <button type="button" data-tour="compare" className={view === "compare" ? "on" : ""} onClick={() => setView("compare")}>比較</button>
          <button type="button" className={view === "screen" ? "on" : ""} onClick={() => setView("screen")}>スクリーニング</button>
          <button type="button" disabled title="Phase 2 で実装">スキャン</button>
        </nav>
        <div className="search" data-tour="search">
          <label htmlFor="q" className="small muted">検索</label>
          <input id="q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="計算名・汎関数・基底・メモ・組成式" />
          {hits.length > 0 && (
            <ul className="hits card">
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
        <button type="button" data-tour="rescan" onClick={rescan} disabled={scanning}>{scanning ? "スキャン中…" : "再スキャン"}</button>
        <button type="button" data-tour="help" className="help-btn" onClick={startTour} title="使い方をもう一度見る">使い方</button>
      </header>
      {err && <div className="note note-err">サーバーに接続できません：{err}。keisan-note が動いているか確認してください。</div>}
      {status && status.parse_errors.length > 0 && (
        <div className="note note-warn">
          読めなかったファイルが {status.parse_errors.length} 件：
          {status.parse_errors.slice(0, 5).map((p) => `${p.path}（${p.parse_error}）`).join("、")}
        </div>
      )}
      <div className="body">
        <nav className="side" aria-label="分子グループ" data-tour="side">
          <div className="side-label">分子</div>
          {groupsByFolder(groups).map(([dir, gs]) => {
            const item = (g: Group) => (
              <a key={g.id} href="#" className={`side-item ${dir !== null ? "in-dir" : ""} ${g.id === groupId && view === "lineage" ? "on" : ""}`}
                onClick={(e) => { e.preventDefault(); pickGroup(g.id); }}>
                <span>
                  {g.name}
                  {!g.confirmed && <span className="auto" title={`自動推定：${g.rule}`}>推定</span>}
                  {g.n_orb ? <span className="pill orb tiny" title={`軌道（cube）がある計算 ${g.n_orb} 件`}>軌道</span> : null}
                </span>
                <span className="mono muted small">{g.n}</span>
              </a>
            );
            if (dir === null) return gs.map(item);
            const hasCur = gs.some((g) => g.id === groupId);
            const open = openDirs.has(dir) || (hasCur && view === "lineage");
            const nCalc = gs.reduce((a, g) => a + g.n, 0);
            return (
              <div key={"d:" + dir}>
                <a href="#" className={`side-item side-dir ${hasCur && !open ? "on" : ""}`} aria-expanded={open} title={dir || "（読み込んだフォルダの直下）"}
                  onClick={(e) => { e.preventDefault(); toggleDir(dir); }}>
                  <span><span className="dir-caret">{open ? "▾" : "▸"}</span>{dir || "（直下）"}</span>
                  <span className="mono muted small" title={`${gs.length} グループ ・ 計算 ${nCalc} 件`}>{gs.length}</span>
                </a>
                {open && gs.map(item)}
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
          <div className="side-label">フォルダのメモ</div>
          <textarea className="folder-note" rows={4} value={folderNote} placeholder="フォルダ全体のメモ"
            onChange={(e) => setFolderNote(e.target.value)} onBlur={() => api.saveNote("folder", "root", folderNote)} />
        </nav>
        <main className="main">
          {view === "todo" ? (
            <TodoPage onOpenCalc={(id) => openCalc(id)} />
          ) : view === "compare" ? (
            <ComparePage onOpenCalc={(id) => openCalc(id)} incoming={incoming} onIncomingUsed={() => setIncoming(null)} />
          ) : view === "screen" ? (
            <ScreeningPage onOpenCalc={(id) => openCalc(id)}
              onDiagram={(a) => { setIncoming({ title: a.title, spec: structuredClone(a.spec) }); setView("compare"); }} />
          ) : (
            <div className="split">
              {gd ? (
                <LineagePanel key={gd.group.id + ":" + gd.group.name} data={gd} selected={calcId} onSelect={(id) => setCalcId(id)}
                  onChanged={(g) => loadAll(g ?? groupId)} />
              ) : (
                <section className="card lineage" data-tour="lineage"><p className="pad muted">読み込み中…</p></section>
              )}
              {calcId !== null ? (
                <DetailPanel calcId={calcId} groups={groups} onSelect={(id, g) => openCalc(id, g)}
                  onChanged={(g) => loadAll(g ?? groupId)} />
              ) : (
                <aside className="card detail" data-tour="detail">
                  <p className="pad muted">左の表から計算を選ぶと、3D構造・自動要約・値・ファイルが表示されます。</p>
                </aside>
              )}
            </div>
          )}
        </main>
      </div>
      {tour && <Tour steps={TOUR_STEPS} onClose={() => setTour(false)} />}
    </div>
  );
}
