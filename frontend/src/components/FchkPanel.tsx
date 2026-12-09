import { useEffect, useState } from "react";
import { api, FchkInfo, FchkResult } from "../api";
import { bytes } from "../format";

/** ORCA の計算を .fchk に変換する欄（orca_2mkl → Multiwfn）。ブラウザ版はコマンドの表示だけ。 */
export default function FchkPanel({ calcId }: { calcId: number }) {
  const [info, setInfo] = useState<FchkInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<FchkResult | null>(null);
  const [showSet, setShowSet] = useState(false);
  const [paths, setPaths] = useState({ orca_2mkl_path: "", multiwfn_path: "", fchk_out_dir: "" });
  const [err, setErr] = useState<string | null>(null);

  const load = () => api.fchkInfo(calcId).then(setInfo).catch((e) => setErr(String(e.message || e)));
  useEffect(() => {
    setInfo(null);
    setRes(null);
    setErr(null);
    load();
    api.settings().then((s) => setPaths({ orca_2mkl_path: s.orca_2mkl_path || "", multiwfn_path: s.multiwfn_path || "", fchk_out_dir: s.fchk_out_dir || "" })).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calcId]);

  if (err) return null;
  if (!info) return null;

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
    await api.saveSettings(paths);
    setShowSet(false);
    await load();
  };

  return (
    <section className="pad">
      <div className="label">.fchk に変換（GaussView で開く用）</div>
      <p className="small muted">
        {info.name}.molden.input から {info.name}.fchk を作ります（計算ノートの中で変換するので Multiwfn は不要）。
        .gbw しかないときは orca_2mkl で .molden.input を作ってから変換します。計算フォルダには何も書きません。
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
      ) : (
        <div className="small">
          <p className="muted">
            ブラウザ版では変換できません。ローカル版の計算ノート（keisan-note.bat）で開くと、ボタン1つで変換できます。
            .gbw しかないときは、SQUID で <code className="mono">{info.commands.squid}</code> を実行して {info.name}.molden.input を取ってきてください。
          </p>
        </div>
      )}
    </section>
  );
}
