import { useEffect, useState } from "react";
import { api, FchkInfo, FchkResult } from "../api";
import { bytes } from "../format";
import { IS_WEB, moldenToFchk } from "../web/host";

/** ORCA の計算を .fchk に変換する欄。ローカル版は保存先フォルダに書き、ブラウザ版はブラウザの中で変換してダウンロードする。 */
export default function FchkPanel({ calcId }: { calcId: number }) {
  const [info, setInfo] = useState<FchkInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<FchkResult | null>(null);
  const [showSet, setShowSet] = useState(false);
  const [paths, setPaths] = useState({ orca_2mkl_path: "", multiwfn_path: "", fchk_out_dir: "" });
  const [err, setErr] = useState<string | null>(null);

  const load = () => api.fchkInfo(calcId).then(setInfo).catch((e) => setErr(String(e.message || e)));
  useEffect(() => {
    load();
    api.settings().then((s) => setPaths({ orca_2mkl_path: s.orca_2mkl_path || "", multiwfn_path: s.multiwfn_path || "", fchk_out_dir: s.fchk_out_dir || "" })).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calcId]);

  const [webBusy, setWebBusy] = useState<string | null>(null);
  if (err) return <section className="pad small warn-text">.fchk への変換の情報を読めませんでした：{err}</section>;
  if (!info) return null;

  /** ブラウザ版：molden をこのブラウザの中で .fchk にして、ダウンロードする（計算フォルダには書かない） */
  const runWeb = async () => {
    if (!info.molden) return;
    setRes(null);
    setWebBusy("準備中…");
    try {
      const t0 = Date.now();
      const r = await moldenToFchk(info.molden.id, info.name, info.charge ?? null, setWebBusy);
      const blob = new Blob([r.data], { type: "application/octet-stream" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${info.name}.fchk`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      const sec = Math.round((Date.now() - t0) / 100) / 10;
      setRes({ ok: true, message: `${info.name}.fchk を作ってダウンロードしました（${bytes(r.data.length)}、${sec} 秒）。${r.note || ""}` });
    } catch (e) {
      setRes({ ok: false, message: "変換できませんでした：" + String((e as Error).message || e) });
    } finally {
      setWebBusy(null);
    }
  };

  const src = info.molden || info.gbw;
  const t = info.tools;
  const needMkl = !info.molden;
  const canConvert = !!info.builtin || !!t?.multiwfn;
  const ready = info.local && !!src && canConvert && (!needMkl || !!t?.orca_2mkl);

  const run = async () => {
    setBusy(true);
    setRes(null);
    try {
      setRes(await api.fchkRun(calcId));
      await load();
    } catch (e) {
      setRes({ ok: false, message: String((e as Error).message || e) });
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    try {
      await api.saveSettings(paths);
      setShowSet(false);
      await load();
    } catch (e) {
      alert("設定を保存できませんでした：" + String((e as Error).message || e));
    }
  };

  return (
    <section className="pad">
      <div className="label">.fchk に変換（GaussView で開く用）</div>
      <p className="small muted">
        {info.name}.molden.input から {info.name}.fchk を作ります（計算ノートの中で変換するので Multiwfn は不要）。
        {IS_WEB ? "" : ".gbw しかないときは orca_2mkl で .molden.input を作ってから変換します。"}計算フォルダには何も書きません。
      </p>
      <div className="small">
        元のファイル：
        {src ? (
          <span className="mono">
            {src.name} <span className="muted">{bytes(src.size)}</span>
          </span>
        ) : (
          <span className="warn-text">
            .gbw も .molden.input も手元にありません。SQUID で <code className="mono">{info.commands.squid}</code> を実行して{" "}
            {info.name}.molden.input を取ってきてください（.gbw より小さく、そのまま変換できます）。
          </span>
        )}
      </div>

      {info.local ? (
        <>
          <div className="small">
            {needMkl && src && (
              <span className={t?.orca_2mkl ? "" : "warn-text"}>orca_2mkl {t?.orca_2mkl ? "✓ " : "が見つかりません "}</span>
            )}
            {!canConvert && <span className="warn-text">変換の部品（IOData）が入っていません。keisan-note.bat で起動し直すと入ります </span>}
            <button type="button" className="mini" onClick={() => setShowSet(!showSet)}>ツールの場所・保存先</button>
          </div>
          {needMkl && src && !t?.orca_2mkl && (
            <p className="small muted">
              PC に ORCA がなくても大丈夫です。SQUID で <code className="mono">{info.commands.squid}</code>{" "}
              を実行し、できた {info.name}.molden.input をこのフォルダに取ってくれば変換できます（.gbw は取ってこなくてよい）。
              ジョブの .sh で orca の行の後に同じ行を書いておくと、毎回自動で作られます。
            </p>
          )}
          {showSet && (
            <div className="small fchk-set">
              <label>
                orca_2mkl.exe
                <input value={paths.orca_2mkl_path} placeholder={t?.orca_2mkl || "自動で探す"} onChange={(e) => setPaths({ ...paths, orca_2mkl_path: e.target.value })} />
              </label>
              <label title="なくてよい。計算ノートの中での変換に失敗したときだけ使う">
                Multiwfn（任意）
                <input value={paths.multiwfn_path} placeholder={t?.multiwfn || "自動で探す"} onChange={(e) => setPaths({ ...paths, multiwfn_path: e.target.value })} />
              </label>
              <label>
                保存先フォルダ
                <input value={paths.fchk_out_dir} placeholder={info.out_dir} onChange={(e) => setPaths({ ...paths, fchk_out_dir: e.target.value })} />
              </label>
              <button type="button" onClick={save}>保存</button>
            </div>
          )}
          <div className="row-wrap">
            <button type="button" disabled={!ready || busy} onClick={run}>
              {busy ? "変換中…" : info.existing ? ".fchk を作り直す" : ".fchk に変換"}
            </button>
            <button type="button" onClick={() => api.fchkOpen()}>保存先を開く</button>
            <span className="muted small mono">{info.out_dir}</span>
          </div>
          {info.existing && !res && <p className="small">変換済み：<span className="mono">{info.existing}</span></p>}
          {res && (
            <div className={`note ${res.ok ? "" : "note-err"}`}>
              {res.message}
              {res.path && <div className="mono small">{res.path}</div>}
              {res.log && !res.ok && <pre className="msg">{res.log}</pre>}
            </div>
          )}
        </>
      ) : IS_WEB ? (
        <div className="small col" style={{ padding: 0, gap: 6 }}>
          {info.molden ? (
            <p className="muted">
              このブラウザの中で変換して、できた {info.name}.fchk をダウンロードします（ファイルはどこにも送りません）。
              初回は変換の部品（約 15 MB）を読み込むので少し時間がかかります。
            </p>
          ) : (
            <p className="muted">
              ブラウザ版は .gbw からは変換できません。SQUID で <code className="mono">{info.commands.squid}</code> を実行して{" "}
              {info.name}.molden.input を取ってきて、フォルダを読み直してください。
            </p>
          )}
          <div className="row-wrap">
            <button type="button" disabled={!info.molden || !!webBusy} onClick={runWeb}>
              {webBusy ? "変換中…" : ".fchk に変換してダウンロード"}
            </button>
            {webBusy && <span className="muted small">{webBusy}</span>}
          </div>
          {res && <div className={`note ${res.ok ? "" : "note-err"}`}>{res.message}</div>}
        </div>
      ) : (
        <div className="small">
          <p className="muted">
            .gbw しかないときは、SQUID で <code className="mono">{info.commands.squid}</code> を実行して {info.name}.molden.input を取ってきてください。
          </p>
        </div>
      )}
    </section>
  );
}
