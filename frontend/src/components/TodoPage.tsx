import { useEffect, useMemo, useRef, useState } from "react";
import { api, Todo } from "../api";
import { STATUS, statusLabel } from "../format";
import { IS_WEB, folderLabel } from "../web/host";
import { Loading } from "./motion";

function scpLines(items: { name: string; dir: string }[], host: string, workdir: string, root: string) {
  const h = host || "[SQUIDのホスト]";
  const w = (workdir || "[作業ディレクトリ]").replace(/\/+$/, "");
  const win = /^[A-Za-z]:\\/.test(root) || root.includes("\\");
  return items
    .map((it) => {
      // Windows では最後に \ を付けない（"…\" だと、\" が引用符の打ち消しと読まれて、コマンドプロンプトで失敗する）
      const dest = win
        ? root.replace(/[\\/]+$/, "") + (it.dir ? "\\" + it.dir.replace(/\//g, "\\") : "")
        : root.replace(/\/+$/, "") + (it.dir ? "/" + it.dir : "") + "/";
      return `scp "${h}:${w}/${it.name}" "${dest}"`;
    })
    .join("\n");
}

export default function TodoPage({ onOpenCalc, rev }: { onOpenCalc: (id: number) => void; rev: number }) {
  const [t, setT] = useState<Todo | null>(null);
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const [withFchk, setWithFchk] = useState(false);
  const [withGen, setWithGen] = useState(false);
  const [host, setHost] = useState("");
  const [workdir, setWorkdir] = useState("");
  const [localRoot, setLocalRoot] = useState("");
  const [copied, setCopied] = useState(false);
  const [savedSettings, setSavedSettings] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const filled = useRef(false); // 設定の欄に、保存してある値を入れたか（再スキャンのあと、入力中の値を消さないため）

  useEffect(() => {
    let live = true;
    api.todo().then((x) => {
      if (!live) return;
      setT(x);
      setErr(null);
      if (!filled.current) {
        filled.current = true;
        setHost(x.squid.host);
        setWorkdir(x.squid.workdir);
        setLocalRoot(x.local_root || "");
      }
      setChecked((old) => Object.fromEntries(x.squid.items.map((i) => {
        const k = `${i.dir}/${i.name}`;
        return [k, old[k] ?? i.kind === "log"];
      })));
    }).catch((e) => live && setErr(String((e as Error)?.message || e)));
    return () => {
      live = false;
    };
  }, [rev]);

  const visible = useMemo(
    () => (t ? t.squid.items.filter((i) => i.kind === "log" || (withFchk && i.kind === "fchk") || (withGen && i.kind === "generated_com")) : []),
    [t, withFchk, withGen]
  );
  if (err && !t) return <p className="pad warn-text">読み込めませんでした：{err}</p>;
  if (!t) return <Loading lines={4} />;
  const selected = visible.filter((i) => checked[`${i.dir}/${i.name}`]);
  const cmd = scpLines(selected, host, workdir, localRoot || (IS_WEB ? `[手元の ${folderLabel()} フォルダ]` : t.root));
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(cmd);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = cmd;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  const saveSettings = async () => {
    try {
      await api.saveSettings({ squid_host: host, squid_workdir: workdir, local_root: localRoot });
      setSavedSettings(true);
      setTimeout(() => setSavedSettings(false), 1500);
    } catch (e) {
      alert("保存できませんでした：" + String((e as Error)?.message || e));
    }
  };
  const cnt = t.squid.counts;

  return (
    <div className="todo">
      <section className="card todo-main">
        <div className="card-head">
          <h1>SQUIDから取ってくるファイル</h1>
          <span className="pill fchk">log {cnt.log || 0}件（必須）</span>
          <span className="pill nolog">fchk {cnt.fchk || 0}件（任意・大容量）</span>
          <span className="pill nolog">生成された .com {cnt.generated_com || 0}件</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th><span className="sr">選択</span></th>
                <th>ファイル</th>
                <th>置き場所</th>
                <th>理由</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((f) => {
                const k = `${f.dir}/${f.name}`;
                return (
                  <tr key={k}>
                    <td>
                      <input type="checkbox" aria-label={`${f.name} を取得`} checked={!!checked[k]}
                        onChange={(e) => setChecked({ ...checked, [k]: e.target.checked })} />
                    </td>
                    <td className="mono small nowrap">
                      {f.calc_id ? (
                        <a href="#" onClick={(e) => { e.preventDefault(); onOpenCalc(f.calc_id!); }}>{f.name}</a>
                      ) : f.name}
                    </td>
                    <td className="mono small muted nowrap">{f.dir ? f.dir + "/" : "ルート"}</td>
                    <td className="small">{f.why}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="pad col">
          <div className="row-wrap">
            <div className="label">取得コマンド（チェックした {selected.length} 件・コピー用）</div>
            <div className="grow" />
            <label className="small row-wrap"><input type="checkbox" checked={withFchk} onChange={(e) => setWithFchk(e.target.checked)} />fchk も表示</label>
            <label className="small row-wrap"><input type="checkbox" checked={withGen} onChange={(e) => setWithGen(e.target.checked)} />生成 .com も表示</label>
            <button type="button" onClick={copy}>{copied ? "コピーしました" : "コピー"}</button>
          </div>
          <pre className="cmd">{cmd || "（チェックしたファイルがありません）"}</pre>
          <div className="row-wrap small">
            <span className="field">
              <label htmlFor="host">SQUIDのホスト</label>
              <input id="host" value={host} onChange={(e) => setHost(e.target.value)} placeholder="例：ユーザー名@SQUIDのログインホスト" style={{ width: 300 }} />
            </span>
            <span className="field">
              <label htmlFor="wd">作業ディレクトリ</label>
              <input id="wd" value={workdir} onChange={(e) => setWorkdir(e.target.value)} placeholder="例：/sqfs/work/グループ/ユーザー名/DFT" style={{ width: 260 }} />
            </span>
            {IS_WEB && (
              <span className="field">
                <label htmlFor="lr">手元のフォルダ</label>
                <input id="lr" value={localRoot} onChange={(e) => setLocalRoot(e.target.value)} placeholder="例：C:\Users\…\DFT" style={{ width: 260 }} />
              </span>
            )}
            <button type="button" onClick={saveSettings}>{savedSettings ? "保存しました" : "保存"}</button>
          </div>
          <p className="muted small">PowerShell やコマンドプロンプトに貼り付けて実行します。手元の置き場所は、その計算の .com があるフォルダです。</p>
        </div>
      </section>
      <div className="todo-side">
        <section className="card">
          <div className="card-head">
            <h2>未完了・エラー終了</h2>
            <span className="pill part">{t.bad.length}件</span>
          </div>
          {t.bad.map((b) => {
            const st = STATUS[b.status];
            return (
              <div className="bad" key={b.id}>
                <div className="row-wrap">
                  <a href="#" className="mono" onClick={(e) => { e.preventDefault(); onOpenCalc(b.id); }}>{b.name}</a>
                  <span className={`pill ${st.cls}`}>{statusLabel(b.status, b.error_link)}</span>
                  <span className="muted small mono">{b.dir || "ルート"}/</span>
                </div>
                <div className="small">{b.hint}</div>
              </div>
            );
          })}
        </section>
        <section className="card">
          <div className="card-head">
            <h2>整理候補</h2>
            <span className="muted small">今は表示のみ。将来ここから整理を実行（提案 → 承認 → 実行）</span>
          </div>
          <ul className="cleanup">
            {t.cleanup.map((c, i) => (
              <li key={i}>
                {c.title}
                {c.detail && <div className="muted small mono">{c.detail}</div>}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
