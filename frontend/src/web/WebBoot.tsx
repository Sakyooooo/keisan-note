import { useEffect, useRef, useState } from "react";
import App from "../App";
import { canPickDirectory, lastHandle, openFolder, Progress, warmUp } from "./host";

// 進み具合（pct）と、次の知らせが来るまでに進んでよい上限（cap）から、なめらかに動く値を作る。
// 何秒も知らせが来ない段階（Python の起動など）でも、止まって見えないようにゆっくり進める。
function useSmooth(pct: number, cap: number) {
  const [v, setV] = useState(pct);
  const since = useRef(Date.now());
  useEffect(() => {
    since.current = Date.now();
    setV((old) => Math.max(old > pct + 0.5 ? pct : old, pct));
    if (cap <= pct) return;
    const t = setInterval(() => {
      const k = 1 - Math.exp(-(Date.now() - since.current) / 6000);
      setV(pct + (cap - pct) * k);
    }, 100);
    return () => clearInterval(t);
  }, [pct, cap]);
  return Math.min(100, v);
}

function Bar({ value, thin }: { value: number; thin?: boolean }) {
  return (
    <div className={`pbar${thin ? " thin" : ""}`} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value)}>
      <div className="pbar-fill" style={{ width: `${value}%` }} />
    </div>
  );
}

// ブラウザ版の入口：フォルダを選ぶ → ブラウザの中で読み込む → いつもの画面
export default function WebBoot() {
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [prog, setProg] = useState<Progress | null>(null);
  const [bootP, setBootP] = useState<Progress>({ stage: "boot", phase: "Python を準備中…", pct: 0, cap: 5 });
  const [bootErr, setBootErr] = useState<string | null>(null);
  const [warmBefore, setWarmBefore] = useState(false); // フォルダを選ぶ前に準備が終わっていたか
  const [t0, setT0] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [err, setErr] = useState<string | null>(null);
  const [last, setLast] = useState<FileSystemDirectoryHandle | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const onProg = (p: Progress) => {
    if (p.stage === "boot") setBootP(p);
    else setProg(p);
  };

  useEffect(() => {
    lastHandle().then(setLast);
    // 画面を開いたらすぐ Python の準備を始める（フォルダを選んでいる間に進む）
    warmUp(onProg).catch((e) => setBootErr(String((e as Error).message || e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, [busy]);

  const bootDone = !!bootP.done;
  const bootV = useSmooth(bootP.pct ?? 0, bootP.cap ?? 0);
  const scanV = useSmooth(prog?.pct ?? 0, prog?.cap ?? 0);
  const overall = warmBefore ? scanV : bootDone ? 50 + scanV / 2 : bootV / 2;

  const run = async (src: { handle?: FileSystemDirectoryHandle; files?: File[] }) => {
    setBusy(true);
    setErr(null);
    setProg(null);
    setWarmBefore(bootDone);
    setT0(Date.now());
    setNow(Date.now());
    try {
      await openFolder(src, onProg);
      setReady(true);
    } catch (e) {
      setErr(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  };

  const pick = async () => {
    try {
      const h = await (window as any).showDirectoryPicker({ id: "keisan-note", mode: "read" });
      run({ handle: h });
    } catch (e) {
      if ((e as Error).name !== "AbortError") setErr(String(e));
    }
  };

  const reopen = async () => {
    if (!last) return;
    const ok = (await (last as any).requestPermission({ mode: "read" })) === "granted";
    if (ok) run({ handle: last });
  };

  if (ready) return <App />;

  return (
    <div className="boot">
      <div className="card boot-card">
        <h1>計算ノート</h1>
        <p>Gaussian 16・ORCA の計算フォルダ（.com / .log / .sh / .fchk / .cub、ORCA の .inp / .out / .hess など）を読み込んで、系譜・自動要約・3D 構造・エネルギー図・SQUID から取ってくるファイルを一覧します。</p>
        <ul className="boot-points">
          <li>ファイルは<strong>このブラウザの中で読むだけ</strong>で、どこにも送信しません。</li>
          <li>フォルダには何も書き込みません（読み取り専用で開きます）。</li>
          <li>索引・メモ・エネルギー図はこのブラウザ（IndexedDB）に保存されます。</li>
        </ul>
        {busy ? (
          <div className="boot-prog" role="status" aria-live="polite">
            <div className="boot-prog-head">
              <strong>{!bootDone ? bootP.phase : prog?.phase || "フォルダの中を確認中…"}</strong>
              <span className="mono">{Math.floor(overall)}%</span>
            </div>
            <Bar value={overall} />
            <ol className="boot-steps">
              {!warmBefore && <li className={bootDone ? "done" : "on"}>Python の準備{!bootDone && "（初回だけ・約 15 MB）"}</li>}
              <li className={!bootDone ? "" : (prog?.pct ?? 0) >= 90 ? "done" : "on"}>
                ファイルの読み込み{prog?.n ? `（${Math.min((prog.i ?? 0) + 1, prog.n)} / ${prog.n}）` : ""}
              </li>
              <li className={(prog?.pct ?? 0) >= 90 ? "on" : ""}>計算のまとめ</li>
            </ol>
            {bootDone && prog?.path && <div className="mono small muted ellipsis">{prog.path}</div>}
            <div className="muted small">
              経過 {Math.max(0, Math.round((now - t0) / 1000))} 秒。初回は Python の準備に数十秒かかります。2回目からはすぐ開き、変わったファイルだけ読み直します。
            </div>
          </div>
        ) : (
          <div className="row-wrap">
            {canPickDirectory ? (
              <>
                <button type="button" className="primary" onClick={pick}>フォルダを選ぶ</button>
                {last && <button type="button" onClick={reopen}>前回のフォルダ（{last.name}）を開く</button>}
              </>
            ) : (
              <>
                <button type="button" className="primary" onClick={() => inputRef.current?.click()}>フォルダを選ぶ</button>
                <span className="muted small">Chrome か Edge だと、次回からフォルダを選び直さずに開けます。</span>
              </>
            )}
            <input ref={inputRef} type="file" style={{ display: "none" }} multiple
              {...({ webkitdirectory: "", directory: "" } as any)}
              onChange={(e) => e.target.files && run({ files: Array.from(e.target.files) })} />
          </div>
        )}
        {!busy && (
          <div className="boot-warm small" aria-live="polite">
            {bootErr ? (
              <span className="muted">Python の準備に失敗しました（フォルダを選ぶともう一度試します）：{bootErr}</span>
            ) : bootDone ? (
              <span className="muted">✓ 準備ができました。フォルダを選ぶと読み込みを始めます。</span>
            ) : (
              <>
                <div className="boot-warm-row"><span className="muted">{bootP.phase}（初回だけ。フォルダを選んでいる間に進めます）</span><span className="mono muted">{Math.floor(bootV)}%</span></div>
                <Bar value={bootV} thin />
              </>
            )}
          </div>
        )}
        {err && <div className="note note-err" style={{ margin: "12px 0 0" }}>読み込めませんでした：{err}</div>}
        <p className="muted small boot-foot">
          ソースコード：<a href="https://github.com/Sakyooooo/keisan-note" target="_blank" rel="noreferrer">github.com/Sakyooooo/keisan-note</a>
          ・ Python は <a href="https://pyodide.org/" target="_blank" rel="noreferrer">Pyodide</a> でブラウザ内実行
        </p>
      </div>
    </div>
  );
}
