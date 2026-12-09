import { useEffect, useRef, useState } from "react";
import App from "../App";
import { canPickDirectory, lastHandle, openFolder, Progress } from "./host";

// ブラウザ版の入口：フォルダを選ぶ → ブラウザの中で読み込む → いつもの画面
export default function WebBoot() {
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [prog, setProg] = useState<Progress | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [last, setLast] = useState<FileSystemDirectoryHandle | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    lastHandle().then(setLast);
  }, []);

  const run = async (src: { handle?: FileSystemDirectoryHandle; files?: File[] }) => {
    setBusy(true);
    setErr(null);
    try {
      await openFolder(src, setProg);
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
          <div className="boot-prog" role="status">
            <div>{prog?.phase || "準備中…"}{prog?.n ? `（${(prog.i ?? 0) + 1} / ${prog.n}）` : ""}</div>
            {prog?.path && <div className="mono small muted">{prog.path}</div>}
            <div className="muted small">初回は Python の準備に数十秒かかります。2回目からは変わったファイルだけ読み直します。</div>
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
        {err && <div className="note note-err" style={{ margin: "12px 0 0" }}>読み込めませんでした：{err}</div>}
        <p className="muted small boot-foot">
          ソースコード：<a href="https://github.com/Sakyooooo/keisan-note" target="_blank" rel="noreferrer">github.com/Sakyooooo/keisan-note</a>
          ・ Python は <a href="https://pyodide.org/" target="_blank" rel="noreferrer">Pyodide</a> でブラウザ内実行
        </p>
      </div>
    </div>
  );
}
